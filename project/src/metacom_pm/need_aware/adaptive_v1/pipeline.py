"""Composed run path nac-pipeline-v13 (NAC v1.2 integration B2): one replayable turn in which Observation / Host,
Assessment, Memory-Revision, PM (fixed resource recall), Support Skill, Behavior Policy, Generator and Feedback each
do their own job. Legacy Turn (agent.py) is untouched; this is a new versioned path with its own identity.

  host       legal recent turns with event ids + native order (F01/F02), source situation (F03), scope, budget
  PM         the EXISTING fixed legal recall (memory B1 read and/or skill select), no new router (fixed first)
  assess     a3 call: full user understanding (goal, needs, claims, constraints, affect, unknowns, feedback + target)
  relate     a3 relation call, only for HOST-offered pairs (same subject, old note in force) and only if the budget allows
  revision   r2 (host guards; destructive revisions recoverable); unjudged new claims are added, never assumed related
  policy     concrete plans with conditions (satisfied / violated / unknown) and a choice; host gate H1-H4
  final      Generator: the SAME legal verbatim records, the rendered state, the method and the decided plan
  feedback   next turn's a3 FEEDBACK -> reaction on the reacted-to action (slowstate.reaction_v13)
Each call kind has a ROLE (assessment / policy / generator) so a run can bind base or adapter per role (F08).
Budget: one counter of pre-generation calls against the task's max_pre_calls; a stage that does not fit is SKIPPED
and recorded (relate is dropped before policy). Mock outputs prove plumbing only, never semantic ability.

Conditions (researcher 12-11 §5.1; recorded in trace()['mechanism'], never mixed):
  bounded         (default) the task's own max_pre_calls, strictly; skipped stages are recorded. A turn whose relate was
                  needed (host-offered pairs) but skipped is mechanism.complete = False: it is NOT evidence of the full
                  state-revision mechanism.
  full_mechanism  every enabled pre-stage (assess, relate when pairs exist, policy) may run; calls beyond the task's
                  budget are counted as budget_extension. Any real model call it adds needs its own approval."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import time

from ...rl1v3.semcap import identity as I
from ..agent import companion as CMP
from ..data.contracts import digest
from . import applicability as AP
from . import assess3 as A3
from . import assessment as AS
from . import contracts as C
from . import evidence as EV
from . import policy as PO
from . import render as RD
from . import revision as REV
from . import skills as K
from . import slowstate as SL
from . import state as S

PIPELINE_VERSION = 'nac-pipeline-v13'
CONDITIONS = ('bounded', 'full_mechanism')
ROLE_OF_KIND = dict(assess='assessment', relate='assessment', policy='policy', final='generator')
PRE_KINDS = ('assess', 'relate', 'policy')


@dataclass(frozen=True)
class PipelineConfig:
    memory: bool = True
    skill: bool = True
    assess: bool = True
    relate: bool = True
    policy: bool = True
    sections: tuple = A3.SECTIONS
    tau: float = REV.TAU
    scorer_mode: str = 'record'
    memory_budget: int = CMP.B1_BUDGET
    skill_budget: int = 1200
    assess_max_new_tokens: int = 512
    relate_max_new_tokens: int = 160
    policy_max_new_tokens: int = 384
    final_max_new_tokens: int = 1024
    condition: str = 'bounded'

    def identity(self):
        d = dict(asdict(self), version=PIPELINE_VERSION, sections=list(self.sections))
        if d['condition'] == 'bounded':          # the default keeps the pre-5.1 identity (sealed traces replay unchanged)
            del d['condition']
        return digest(d)


def memory_query(ctx):
    return '\n'.join([m['content'] for m in ctx.recent if m['role'] == 'user'] + [ctx.query])


class ComposedTurn:
    """Same request/feed protocol as agent.Turn (run.replay drives either)."""

    def __init__(self, ctx, cfg=PipelineConfig(), *, prior_claims=(), actions=(), scorer=None):
        self.ctx, self.cfg, self.scorer = ctx, cfg, scorer
        self.prior = [dict(c) for c in prior_claims]
        self.actions = list(actions)
        self.t0 = time.perf_counter_ns()
        self.calls, self.host_calls, self.fallbacks, self.retrieval_calls = [], [], [], 0
        if cfg.condition not in CONDITIONS:
            raise ValueError('pipeline condition %r' % cfg.condition)
        task_max = int(ctx.max_pre_calls)
        n_pre = sum((cfg.assess, cfg.relate, cfg.policy))
        eff = task_max if cfg.condition == 'bounded' else max(task_max, n_pre)
        self.budget = dict(max_pre_calls=eff, task_max_pre_calls=task_max, condition=cfg.condition, pre_calls=0,
                           skipped=[])
        self.env = self.obs = self.pairs = self.rel_labels = None
        self.judgments, self.relate_receipt, self.revision_log = [], None, []
        self.plans, self.choice, self.policy_receipt, self.decision, self.notes = {}, None, None, None, None
        self.claims = list(self.prior)
        self.fast = dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown',
                         constraints=[], gaps=[], unknowns=[])
        self.new_claims, self.feedback = [], []
        self.reply = self.finish_reason = None
        self._resources()
        self.stage = self._next_stage('assess')

    # ---------------------------------------------------------------- PM: fixed legal recall (unchanged resources)
    def _resources(self):
        ctx, cfg = self.ctx, self.cfg
        units = []
        if cfg.memory and ctx.pool is not None and ctx.store is not None and ctx.store.units:
            packed, _ = ctx.pool.read(memory_query(ctx), ctx.store)
            self.retrieval_calls += 1
            units = list(packed.units)
        self.skill = self.skill_trace = None
        if cfg.skill and ctx.library is not None:
            self.skill, self.skill_trace = K.select(ctx.library, K.skill_query(ctx.query, ctx.recent), ctx.scope,
                                                    available_ids=ctx.available_skill_ids,
                                                    count_tokens=ctx.count_tokens, budget=cfg.skill_budget)
            self.retrieval_calls += 1
        self.withheld = AP.revoked_units(units, dict(claims=self.prior))
        self.units = [u for u in units if u not in self.withheld]
        self.refs = EV.stable_refs(self.units)
        self.records_text = EV.record_lines(self.units, ctx.meta, self.refs)[0] if self.units else None

    # ---------------------------------------------------------------- budget (one counter for every pre-call)
    def _fits(self, extra=0):
        return self.budget['pre_calls'] + 1 + extra <= self.budget['max_pre_calls']

    def _next_stage(self, want):
        cfg = self.cfg
        order = ['assess', 'relate', 'policy', 'final']
        for st in order[order.index(want):]:
            if st == 'final':
                return 'final'
            if st == 'assess' and not cfg.assess:
                continue
            if st == 'relate' and not (cfg.relate and self.pairs):
                continue
            if st == 'policy' and not cfg.policy:
                continue
            reserve = 1 if (st == 'relate' and cfg.policy) else 0       # relate never displaces the policy call
            if self._fits(reserve):
                return st
            self.budget['skipped'].append(st)
            self.fallbacks.append(f'{st}_skipped_budget')
        return 'final'

    # ---------------------------------------------------------------- requests
    def next_request(self):
        ctx, cfg = self.ctx, self.cfg
        if self.stage == 'assess':
            self.obs = A3.observe(ctx, self.units, self.refs, sections=cfg.sections)
            return dict(kind='assess', role='assessment', messages=A3.messages(self.obs, self.records_text),
                        max_new_tokens=cfg.assess_max_new_tokens)
        if self.stage == 'relate':
            msgs, self.rel_labels = A3.relate_messages(self.obs, self.records_text, self.pairs, self.new_claims,
                                                       self.prior, self.obs.all_refs)
            return dict(kind='relate', role='assessment', messages=msgs, max_new_tokens=cfg.relate_max_new_tokens)
        if self.stage == 'policy':
            obs = self.obs or A3.observe(ctx, self.units, self.refs, sections=cfg.sections)
            self.notes = PO.state_notes(self.claims, self.fast, obs.all_refs)
            note = PO.situation_note(ctx.dialogue_situation or ctx.situation)
            msgs = PO.messages(note, A3.recent_block(obs), self.notes[0],
                               RD.skill_block(self.skill) if self.skill else None, ctx.query)
            return dict(kind='policy', role='policy', messages=msgs, max_new_tokens=cfg.policy_max_new_tokens)
        if self.stage == 'final':
            return dict(kind='final', role='generator', messages=self.final_messages(),
                        max_new_tokens=cfg.final_max_new_tokens)
        return None

    def state_row(self):
        return dict(schema_version=C.STATE_SCHEMA_V13, task_id=self.ctx.task_id, observation_sha=self.obs.sha() if self.obs else '',
                    fast=self.fast, slow_refs=[c['claim_id'] for c in self.prior], claims=self.claims,
                    source_status={}, parser_status=(self.env.state['parser_status'] if self.env else 'none'),
                    model_id=(self.env.state['model_id'] if self.env else 'none'), version=PIPELINE_VERSION)

    def plan_text(self):
        if self.decision is None:
            return None
        return PO.render_decision(self.decision, self.plans)

    def final_messages(self):
        ctx = self.ctx
        refs = self.obs.all_refs if self.obs else self.refs
        state_text = S.render_state(self.state_row(), refs)
        return RD.final_messages(ctx.situation, ctx.recent, ctx.query, state_text=state_text,
                                 records_text=self.records_text, skill=self.skill, plan_text=self.plan_text(),
                                 guidance=None if self.decision else 'Respond to the current request.',
                                 dialogue_situation=ctx.dialogue_situation)

    # ---------------------------------------------------------------- feed
    def feed(self, kind, result):
        req = self.next_request()
        if req is None or req['kind'] != kind:
            raise ValueError(f'unexpected {kind} result at stage {self.stage}')
        self.calls.append(dict(kind=kind, role=ROLE_OF_KIND[kind], messages_sha256=digest(req['messages']),
                               **{k: result.get(k) for k in ('request_sha256', 'g_id', 'finish_reason', 'input_tokens',
                                                             'output_tokens', 'generation_ns', 'first_token_latency_ns',
                                                             'input_ids_sha256', 'attempt_id', 'reused_exact')}))
        if kind in PRE_KINDS:
            self.budget['pre_calls'] += 1
        if kind == 'assess':
            self.env = A3.parse(result.get('text'), self.obs, finish_reason=result.get('finish_reason'),
                                model_id=result.get('g_id') or 'unknown')
            if self.env.state['parser_status'] == 'fallback_raw':
                self.fallbacks.append('assessment_unusable_state_unchanged')
            else:
                self.new_claims = list(self.env.state['claims'])
                self.fast = self.env.state['fast']
                self.feedback = list(self.env.receipt['feedback'])
                self.pairs = A3.relate_pairs(self.new_claims, self.prior)
            self.stage = self._next_stage('relate')
            if self.stage != 'relate':
                self._revise()
        elif kind == 'relate':
            self.judgments, self.relate_receipt = A3.parse_relate(result.get('text'), self.pairs, self.rel_labels)
            self._revise()
            self.stage = self._next_stage('policy')
        elif kind == 'policy':
            self.plans, self.choice, self.policy_receipt = PO.parse(result.get('text'), self.notes[1])
            scores = self.scorer(self) if self.scorer else None
            self.decision = PO.gate(self.plans, self.choice, self.notes[2], scorer=scores, scorer_mode=self.cfg.scorer_mode)
            if self.decision['fallback']:
                self.fallbacks.append('policy_choice_refused')
            self.stage = 'final'
        elif kind == 'final':
            self.reply, self.finish_reason = result.get('text') or '', result.get('finish_reason')
            self.stage = 'done'

    def _revise(self):
        if self.env is None or self.env.state['parser_status'] == 'fallback_raw':
            return
        self.claims, self.revision_log = REV.revise_r2(self.prior, self.new_claims, self.judgments, tau=self.cfg.tau)

    # ---------------------------------------------------------------- outputs (agent.Turn-compatible)
    def model_calls(self):
        return len(self.calls)

    def cost(self, *, control_calls=0, route_ns=0):
        tin = sum(c['input_tokens'] or 0 for c in self.calls)
        tout = sum(c['output_tokens'] or 0 for c in self.calls)
        gen = sum(c['generation_ns'] or 0 for c in self.calls)
        final = next((c for c in self.calls if c['kind'] == 'final'), None)
        pre = sum(c['generation_ns'] or 0 for c in self.calls if c['kind'] != 'final')
        first = (route_ns + pre + (final.get('first_token_latency_ns') or final.get('generation_ns') or 0)) if final else None
        return dict(control_calls=control_calls, model_calls=len(self.calls), retrieval_calls=self.retrieval_calls,
                    input_tokens=tin, output_tokens=tout,
                    first_effective_ms=round(first / 1e6, 3) if first is not None else None,
                    total_ms=round((route_ns + gen) / 1e6, 3))

    def plan_row(self, route_features_sha=''):
        return dict(version=PIPELINE_VERSION, decision=_public_decision(self.decision),
                    model_call_count=sum(c['kind'] in PRE_KINDS for c in self.calls), fallbacks=list(self.fallbacks))

    def consumption(self):
        """High-impact state and the decided plan must reach the Generator's text (presence is necessary, not
        sufficient). Returns the receipt the trace keeps."""
        txt = '\n'.join(m['content'] for m in self.final_messages())
        chk = AS.consumption_check(self.state_row(), txt)
        p = (self.decision or {}).get('plan')
        chk['plan_present'] = None if not p else S._ws(p['content']).lower()[:40] in txt.lower()
        return chk

    def mechanism(self):
        """Which stages actually ran under which budget condition (5.1). complete = assessment parsed, relate ran
        whenever the host offered pairs, and policy ran."""
        kinds = [c['kind'] for c in self.calls]
        relate_needed = bool(self.pairs)
        ran = dict(assess='assess' in kinds, relate='relate' in kinds, policy='policy' in kinds)
        complete = (ran['assess'] and (ran['relate'] or not relate_needed) and ran['policy']
                    and not (self.env and self.env.state['parser_status'] == 'fallback_raw'))
        used = sum(k in PRE_KINDS for k in kinds)
        return dict(condition=self.budget['condition'], task_max_pre_calls=self.budget['task_max_pre_calls'],
                    effective_max_pre_calls=self.budget['max_pre_calls'],
                    budget_extension=max(0, used - self.budget['task_max_pre_calls']), relate_needed=relate_needed,
                    stages_ran=ran, skipped=list(self.budget['skipped']), revision_applied=bool(self.revision_log),
                    complete=bool(complete))

    def trace(self):
        units = self.units
        return dict(version=PIPELINE_VERSION, config=self.cfg.identity(), fallbacks=list(self.fallbacks),
                    budget=dict(self.budget), mechanism=self.mechanism(), roles=[dict(kind=c['kind'], role=c['role'], g_id=c.get('g_id'))
                                                     for c in self.calls],
                    delivered_ids=[u.unit_id for u in units], delivered_hashes=[u.original_text_sha256 for u in units],
                    withheld_revoked=[u.unit_id for u in self.withheld], evidence_sha=EV.units_sha(units),
                    skill=self.skill_trace, skill_sha=digest(self.skill) if self.skill else None,
                    state_sha=S.state_sha(self.state_row()), plan_sha=digest(self.decision) if self.decision else None,
                    observation=dict(sha=self.obs.sha(), recent=[(u.unit_id, u.order, u.source_role) for u in self.obs.recent],
                                     dedupe=self.obs.dedupe) if self.obs else None,
                    assessment=self.env.receipt if self.env else None, relate=self.relate_receipt,
                    revision_log=self.revision_log, policy=self.policy_receipt,
                    decision=_public_decision(self.decision), calls=self.calls,
                    consumption=self.consumption() if self.stage in ('final', 'done') else None)


def _public_decision(d):
    if d is None:
        return None
    return dict(mode=d['mode'], plan_id=d['plan_id'], refused=d['refused'], downgraded=d['downgraded'],
                fallback=d['fallback'], question=d['question'], scorer_mode=d['scorer_mode'])


def run_turn(turn, generate):
    """generate: callable(messages, kind=, max_new_tokens=, role=) or dict role -> callable (per-role binding)."""
    while True:
        req = turn.next_request()
        if req is None:
            return turn
        fn = generate[req['role']] if isinstance(generate, dict) else generate
        c0 = time.perf_counter_ns()
        res = fn(req['messages'], kind=req['kind'], max_new_tokens=req['max_new_tokens'])
        turn.host_calls.append(dict(kind=req['kind'], issue_ns=c0 - turn.t0, wall_ns=time.perf_counter_ns() - c0))
        turn.feed(req['kind'], res)


# ------------------------------------------------------------------ live agent: write-back -> StateLog -> reload
class ComposedAgent:
    """Multi-turn: history (hash-chained) + StateLog (revision events r2 / nac-state-v13) + action log. Every turn
    reads the state by REPLAYING the log, so a restart rebuilds exactly the same state."""

    def __init__(self, history, generate, *, statelog, pool=None, library=None, scope=None, available_skill_ids=None,
                 count_tokens, cfg=PipelineConfig(), recent_turns=2, meta=None, max_pre_calls=2, scorer=None):
        self.h, self.generate, self.log, self.pool, self.library = history, generate, statelog, pool, library
        self.scope, self.available, self.count, self.cfg = scope or {}, available_skill_ids, count_tokens, cfg
        self.k, self.meta, self.max_pre_calls, self.scorer = recent_turns, meta or dict(sessions={}, reported={}), max_pre_calls, scorer

    def context(self, query, task_id=None):
        from . import agent as AG
        h = self.h
        visible_live = max(len(h.turns) - (self.k or 0), 0)
        recent_ids = [dict(source_id=h.live_id(i), order=h.offset + i) for i in range(visible_live, len(h.turns))]
        store = h.store(visible_live) if self.pool is not None else None
        meta = dict(self.meta, visible_ids=list(self.meta.get('visible_ids', [])) + [x['source_id'] for x in recent_ids])
        return AG.Context(task_id=task_id or f'{h.owner_id}:turn{len(h.turns) // 2}', owner_id=h.owner_id, query=query,
                          recent=h.recent(self.k), situation=h.situation, count_tokens=self.count, store=store,
                          pool=self.pool, meta=meta, library=self.library, scope=self.scope,
                          available_skill_ids=self.available, dialogue_situation=I.SAME_AGENT, recent_ids=recent_ids,
                          max_pre_calls=self.max_pre_calls)

    def step(self, query, *, task_id=None):
        h = self.h
        prior, _ = self.log.current()
        actions = [dict(action_id=e['action_id'], content=e['content'], reply_unit_id=e['reply_unit_id'])
                   for e in self.log.actions() if e.get('action_id')]
        ctx = self.context(query, task_id)
        turn = run_turn(ComposedTurn(ctx, self.cfg, prior_claims=prior, actions=actions, scorer=self.scorer),
                        self.generate)
        u = h.add('user', query)
        a = h.add('assistant', turn.reply, pipeline=PIPELINE_VERSION)
        reload = (CMP.reload_check(h.path, owner_id=h.owner_id, base=h.base, expect_head=h.head(), new_turns=[u, a],
                                   source_family=h.source_family, live_id=h.live_id) if h.path else None)
        live = {x.unit_id: x for x in h.live_units()}
        uu = live[h.live_id(u['index'])]
        new = []
        for c in turn.new_claims:                    # NOW -> the stored user turn (same words, now a past report)
            if any(r.get('kind') == 'current_request' for r in c['relations']):
                c = dict(c, source_ids=[uu.unit_id], report_order=uu.order, order_basis='native',
                         assertion_kind='report' if c['assertion_kind'] == 'explicit' else c['assertion_kind'],
                         relations=[r for r in c['relations'] if r.get('kind') != 'current_request']
                         + [dict(kind='written_from_turn')])
            new.append(c)
        reactions = [r for r in (SL.reaction_v13(fb, uu, actions) for fb in turn.feedback) if r]
        ev = None
        if new or reactions:
            ev = self.log.add('revision', turn=a['turn_sha256'], bound_turn=u['turn_sha256'], claims=new + reactions,
                              judgments=turn.judgments, tau=self.cfg.tau, revision_version=REV.REVISION_VERSION_R2,
                              state_schema=C.STATE_SCHEMA_V13, expire_turn_scope=True)
        for fb in turn.feedback:
            self.log.add('feedback', turn=u['turn_sha256'], feedback_kind=fb['kind'], target=fb['target'],
                         bind=fb['bind'], source_ids=fb['source_ids'])
        d = turn.decision
        if d and d['plan'] is not None:
            self.log.add('assistant_action', turn=a['turn_sha256'], level=PIPELINE_VERSION, moves=[], skill_ids=
                         [turn.skill['skill_id']] if turn.skill else [], status='suggested_not_accepted',
                         action_id=f"act:{a['turn_sha256'][:12]}:{d['plan_id']}", content=d['plan']['content'],
                         actor=d['plan']['actor'], mode=d['mode'], reply_unit_id=h.live_id(a['index']))
        after, _ = self.log.current()
        fresh, _ = S.StateLog(self.log.path).current() if self.log.path else (after, None)
        trace = dict(turn.trace(), reload=reload, history_head=h.head(), statelog_head=self.log.head(),
                     revision_event=ev['event_sha256'] if ev else None, reactions=len(reactions),
                     state_after_sha=digest(after), reloaded_state_equal=digest(fresh) == digest(after),
                     cost=turn.cost())
        return dict(reply=turn.reply, trace=trace, turn=turn)


# ------------------------------------------------------------------ scripted MOCK generator (trajectories / tests)
class ScriptedGenerator:
    """Deterministic MOCK: per call kind, a list of texts consumed in order (or a callable(messages) -> text).
    Every output is labelled mock; it proves the host does not corrupt correct semantics, nothing more."""
    kind_result = 'mock'

    def __init__(self, script, g_id='mock-scripted'):
        self.script = {k: (list(v) if isinstance(v, (list, tuple)) else v) for k, v in script.items()}
        self.g_id, self.calls = g_id, []

    def __call__(self, messages, *, kind, max_new_tokens):
        self.calls.append(dict(kind=kind, messages_sha256=digest(messages)))
        src = self.script.get(kind, '')
        text = src(messages) if callable(src) else (src.pop(0) if src else '')
        n_in = sum(len(m['content'].split()) for m in messages)
        return dict(text=text, finish_reason='eos', input_tokens=n_in, output_tokens=len(text.split()),
                    generation_ns=1_000_000, first_token_latency_ns=100_000, g_id=self.g_id,
                    request_sha256='mockreq:' + digest(dict(m=messages, k=kind)), mock=True)
