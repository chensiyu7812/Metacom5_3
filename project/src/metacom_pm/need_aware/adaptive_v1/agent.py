"""NAC agent: L0 DIRECT / L1 CONDITIONED (M, K, MK) / L2 DELIBERATE, as ONE deterministic turn state machine.

`Turn` is replayable: given the same host context and the same model outputs it produces byte-identical requests, so
the in-process agent (demo, multi-turn write-back) and the staged batch runner (run.py: stage manifests through the
existing NAA runner/ledger/guards) execute exactly the same path logic.

  L0   no Memory, no Skill, no state, no extra model call (routing cost is still recorded by the caller).
  L1x  one fixed legal recall per resource class (M via the WP3 B1 path, K via the skill library) + host rule state
       + cached slow state + fixed short guidance; ONE final generation. No legal candidate -> legal fallback
       (L1MK->L1M/L1K->L0), recorded, never an invented resource.
  L2   pre-call 1 = state lines + plan lines (one call); at most ONE GET/EXPAND after the first delivery (memory
       expansion with a new query excluding delivered records, or a skill fetch); optional pre-call 2 reviews the
       plan only when something was added; final generation with the plan as short natural language.
Write-back (in-process only): user + assistant turns appended to the hash-chained live history, re-read from disk
(reload_check) before the next turn may read it; extracted claims / feedback / assistant action appended to the state
log (rebuildable). Assistant suggestions are logged as suggested, never as done or accepted. Claims bound to NOW are
re-bound to the stored user-turn record before they are logged (slowstate.rebind_turn_claims), so later turns can see
them when that record is visible. Write-time slow state (slowstate.SlowState: none / teacher / model) is built
offline by NACAgent.consolidate(), never inside a turn.
Timing (live agent): routing wall time already contains a synchronous routing call, so it is counted once; host phases
(routing, store/slow-state read, resources, each call, write-back) are measured on the host clock; first effective
reply = host time until the final request is issued + the generator's first-token latency of the final call (text
first token, not a voice response time).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import time

from ...rl1v3.semcap import identity as I
from ..agent import companion as CMP
from ..data.contracts import digest, text_hash
from . import applicability as AP
from . import assessment as AS
from . import behavior as B
from . import contracts as C
from . import evidence as EV
from . import render as RD
from . import semantic as SEM
from . import skills as K
from . import slowstate as SL
from . import state as S

AGENT_VERSION = 'nac-agent-v1'
NEEDS_M = {'L1M': True, 'L1K': False, 'L1MK': True, 'L2': True, 'L0': False}
NEEDS_K = {'L1M': False, 'L1K': True, 'L1MK': True, 'L2': True, 'L0': False}


@dataclass(frozen=True)
class NACConfig:
    memory_budget: int = CMP.B1_BUDGET
    expand_budget: int = 2048
    skill_budget: int = 1200
    plan_max_new_tokens: int = 640
    review_max_new_tokens: int = 384
    final_max_new_tokens: int = 1024
    route_max_new_tokens: int = 8
    l2_review: bool = True
    withhold_revoked: bool = True
    state_version: str = 'v2'          # state.update / render_state semantics; 'v1' = legacy (sealed manifests)
    # journal Assessment (PR120), opt-in; defaults keep every earlier identity unchanged:
    #   'post'        L1x: fixed delivered evidence -> ONE assessment call (assessment.py, strict, observation-bound)
    #                 -> final; state / evidence roles / skill query / guidance recomputed from it (E1 arm D1)
    #   'post_expand' L2: after the one EXPAND the review call re-assesses state + plan on the NEW observation
    assessment: str = 'none'
    assessment_version: str = 'a1'     # 'a2' = NAC v1.2 need/gap/unknown fixes (assessment.py); 'a1' keeps E1 identities
    assess_max_new_tokens: int = 512
    self_check: bool = False           # E1 arm D3: direct draft -> check-and-revise final, no state (compute control)

    def identity(self):
        d = dict(self.__dict__)
        if d['state_version'] == 'v1':     # legacy identity unchanged -> sealed manifests still verify
            d.pop('state_version')
        for k, v0 in (('assessment', 'none'), ('assessment_version', 'a1'), ('assess_max_new_tokens', 512), ('self_check', False)):
            if d.get(k) == v0:
                d.pop(k)
        return digest(d)


@dataclass
class Context:
    """Host side of one turn. Nothing here is a label, gold field or future message."""
    task_id: str
    owner_id: str
    query: str
    recent: list
    situation: str
    count_tokens: object
    store: object = None              # MemoryStore (legal prefix [+ live turns]) or None
    pool: object = None               # EvidencePool or None
    meta: dict = field(default_factory=lambda: dict(sessions={}, reported={}))
    library: object = None            # skills.CardLibrary / RCLibrary or None
    scope: dict = field(default_factory=dict)
    available_skill_ids: list = None
    cached_claims: list = field(default_factory=list)
    max_level: str = 'L2'
    observation_sha: str = ''
    forced: dict = field(default_factory=dict)   # diagnostic arms only: evidence_ids / skill_id / state / plan
    max_expansions: int = 1                       # runtime budget.max_evidence_expansions (0 or 1)
    dialogue_situation: str = None                # framing of the visible turns (default: the source situation)
    skill_gate: object = None                     # applicability.SkillGate or None (default: no veto, unchanged)
    # NAC v1.2 integration (a3 / pipeline only; legacy paths never read them):
    recent_ids: list = None                       # host identity of ctx.recent: [{'source_id', 'order'}] (F01/F02)
    max_pre_calls: int = 2                        # runtime budget.max_pre_calls (unified pre-call counter)


def memory_query(ctx):
    return '\n'.join([m['content'] for m in ctx.recent if m['role'] == 'user'] + [ctx.query])


def legal_level(level, ctx):
    """Downgrade to what actually exists; reasons recorded."""
    reasons = []
    order = C.LEVELS
    if order.index(level) > order.index(ctx.max_level) and not (level.startswith('L1') and ctx.max_level.startswith('L1')):
        reasons.append(f'budget_max_level:{ctx.max_level}'); level = ctx.max_level
    has_m = ctx.pool is not None and ctx.store is not None and bool(ctx.store.units)
    has_k = ctx.library is not None
    if level in ('L1M', 'L1MK') and not has_m:
        reasons.append('no_legal_memory'); level = 'L1K' if level == 'L1MK' else 'L0'
    if level in ('L1K', 'L1MK') and not has_k:
        reasons.append('no_skill_library'); level = 'L1M' if level == 'L1MK' else 'L0'
    return level, reasons


class Turn:
    def __init__(self, ctx, level, cfg=NACConfig()):
        if level not in C.LEVELS:
            raise ValueError('unknown level')
        self.ctx, self.cfg, self.requested = ctx, cfg, level
        self.level, self.fallbacks = legal_level(level, ctx)
        self.t0 = time.perf_counter_ns()
        self.calls, self.retrieval_calls = [], 0
        self.packed = self.extra = None
        self.skill = self.skill_trace = None
        self.state = self.plan = None
        self.plan_text = self.first_plan_raw = None
        self.extract_receipt = self.plan_receipt = None
        self.expansion = None
        self.reply = None
        self.forced_plan = False
        self.gate = None
        self.assess_env = self.assess_obs = self.draft = None
        self.roles, self.assess_skill = {}, None
        if cfg.assessment not in ('none', 'post', 'post_expand'):
            raise ValueError('assessment mode')
        if cfg.assessment_version not in AS.ASSESSMENT_VERSIONS:
            raise ValueError('assessment version')
        self.stage = 'resources'
        self.host_calls = []
        self._resources()
        self.resources_ns = time.perf_counter_ns() - self.t0

    # ------------------------------------------------------------------ deterministic resource stage
    def _resources(self):
        """Fixed legal recall per resource class; diagnostic arms may FORCE a resource (A-named legal evidence, a named
        skill text, a reviewed state, a written plan) -- legality is still enforced, and a forced resource replaces
        only its own class (e.g. skill6 D/E/F force the method while memory keeps the fixed B1 recall)."""
        ctx, cfg = self.ctx, self.cfg
        fz = dict(ctx.forced or {})
        bad = set(fz) - {'evidence_ids', 'skill_id', 'state', 'plan'}
        if bad:
            raise C.ContractError('forced resources: ' + ','.join(sorted(bad)))
        units = []
        if 'evidence_ids' in fz:
            by = ctx.store.by_id()
            excluded = {x['source_id'] for x in ctx.store.excluded}
            for i in fz['evidence_ids']:
                if i not in by or i in excluded:
                    raise C.ContractError('forced evidence is not a legal record of this task: ' + i)
            units = sorted((by[i] for i in fz['evidence_ids']), key=lambda u: u.order)
        elif NEEDS_M[self.level]:
            self.packed, self.mstats = ctx.pool.read(memory_query(ctx), ctx.store)
            self.retrieval_calls += 1
            units = list(self.packed.units)
            if not units and self.level == 'L1M':
                self.fallbacks.append('memory_recall_empty'); self.level = 'L0'
            elif not units and self.level == 'L1MK':
                self.fallbacks.append('memory_recall_empty'); self.level = 'L1K'
        if fz.get('skill_id'):
            if not NEEDS_K[self.level]:
                raise C.ContractError('a forced skill on a level without K')
            self.skill, self.skill_trace = ctx.library.render(fz['skill_id'], ctx.scope, count_tokens=ctx.count_tokens,
                                                              budget=cfg.skill_budget)
            if self.skill is None:
                raise C.ContractError('forced skill over budget (refused, not silently dropped)')
            self.skill_trace = dict(self.skill_trace, forced=True)
        elif NEEDS_K[self.level] and ctx.library is not None:     # L2 without a library simply has no method
            self.skill, self.skill_trace = K.select(
                ctx.library, K.skill_query(ctx.query, ctx.recent), ctx.scope, available_ids=ctx.available_skill_ids,
                count_tokens=ctx.count_tokens, budget=cfg.skill_budget)
            self.retrieval_calls += 1
            if self.skill is not None and ctx.skill_gate is not None:
                g0 = time.perf_counter_ns()
                self.gate = ctx.skill_gate.decide(ctx.query, self.skill['skill_id'])   # same visible text as training
                self.gate['ns'] = time.perf_counter_ns() - g0
                if not self.gate['apply']:
                    self.skill_trace = dict(self.skill_trace, gate_veto=True, gate_p=self.gate['p'])
                    self.skill = None
                    self.fallbacks.append('skill_gate_none')
            if self.skill is None and self.level == 'L1K':
                self.fallbacks.append('no_legal_skill_candidate'); self.level = 'L0'
            elif self.skill is None and self.level == 'L1MK':
                self.fallbacks.append('no_legal_skill_candidate'); self.level = 'L1M'
        if self.level == 'L0':
            self.packed, self.skill, units = None, None, []
        rule, self.rule_info = S.rule_state(ctx.task_id, ctx.query, units, ctx.store, observation_sha=ctx.observation_sha) \
            if units else (None, {})
        self.new_claims = list((rule or {}).get('claims', []))
        sv = cfg.state_version
        merged, _ = S.update(ctx.cached_claims or [], self.new_claims, version=sv)
        self.withheld = AP.revoked_units(units, dict(claims=merged)) if (cfg.withhold_revoked and 'evidence_ids' not in fz) else []
        self.units = [u for u in units if u not in self.withheld]
        # write-time slow state (semantic.SlowStateCache -> ctx.cached_claims): only claims bound to a delivered record
        # or a visible turn reach the notes; forget/revoke control claims always stay (precedence)
        visible = [u.unit_id for u in self.units] + list((ctx.meta or {}).get('visible_ids', []))
        cached = ctx.cached_claims or []
        vis = {id(c) for c in SEM.visible_claims(cached, visible)}
        shown = [c for c in cached if id(c) in vis or any(r.get('kind') == 'revokes' for r in c.get('relations', []))]
        self.cached_shown = (len(shown), len(cached))
        merged = S.update(shown, self.new_claims, version=sv)[0] if cached else merged
        self.refs = EV.stable_refs(self.units)
        self.records_text, _ = EV.record_lines(self.units, ctx.meta, self.refs) if self.units else (None, {})
        base_state = dict(schema_version=C.STATE_SCHEMA, task_id=ctx.task_id, observation_sha=ctx.observation_sha,
                          fast=dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown',
                                    constraints=[], gaps=[], unknowns=[]),
                          slow_refs=[c['claim_id'] for c in ctx.cached_claims or []], claims=merged,
                          source_status={}, parser_status='rule' if rule else 'none', model_id='host_rules',
                          version=S.STATE_VERSION)
        if fz.get('state') is not None:
            base_state = C.validate_state(dict(fz['state']), delivered_ids=[u.unit_id for u in self.units])
        self.state = base_state if self.level != 'L0' else None
        if fz.get('plan') is not None:
            self.plan, self.forced_plan = fz['plan'], True
            self.stage = 'final'
        else:
            self.stage = 'p1' if self.level == 'L2' else 'final'
        if cfg.assessment == 'post' and self.level in ('L1M', 'L1K', 'L1MK') and self.stage == 'final' \
                and fz.get('state') is None:
            self.stage = 'assess'
        elif cfg.self_check and self.stage == 'final' and not self.forced_plan:
            self.stage = 'draft'

    # ------------------------------------------------------------------ request / feed protocol
    def next_request(self):
        ctx, cfg = self.ctx, self.cfg
        if self.stage == 'assess':
            self.assess_obs = AS.observe(ctx, self.units, self.refs, 'post_retrieval')
            return dict(kind='assess', messages=AS.messages(self.assess_obs, self.records_text,
                                                            system_prompt=None), max_new_tokens=cfg.assess_max_new_tokens)
        if self.stage == 'draft':
            return dict(kind='draft', messages=self.final_messages(), max_new_tokens=cfg.final_max_new_tokens)
        if self.stage == 'final' and cfg.self_check and self.draft is not None:
            msgs = self.final_messages() + [dict(role='assistant', content=self.draft), dict(role='user', content=B.SELF_CHECK)]
            return dict(kind='final', messages=msgs, max_new_tokens=cfg.final_max_new_tokens)
        if self.stage == 'p1':
            msgs = RD.plan_messages(ctx.situation, ctx.recent, ctx.query, records_text=self.records_text or
                                    'No earlier conversation records are provided for this request.', skill=self.skill,
                                    state_text=S.render_state(self.state, self.refs, version=cfg.state_version),
                                    dialogue_situation=ctx.dialogue_situation)
            return dict(kind='plan', messages=msgs, max_new_tokens=cfg.plan_max_new_tokens)
        if self.stage == 'p2':
            extra_text = (EV.record_lines(list(self.extra.units), ctx.meta, self.refs)[0].split('\n', 1)[1]
                          if self.extra is not None and self.extra.units else None)
            msgs = RD.review_messages(ctx.situation, ctx.recent, ctx.query, records_text=self.records_text or
                                      'No earlier conversation records are provided for this request.',
                                      extra_text=extra_text, first_plan_text=self.first_plan_raw,
                                      skill=self.skill, dialogue_situation=ctx.dialogue_situation,
                                      reassess=cfg.assessment == 'post_expand')
            return dict(kind='review', messages=msgs, max_new_tokens=cfg.review_max_new_tokens)
        if self.stage == 'final':
            return dict(kind='final', messages=self.final_messages(), max_new_tokens=cfg.final_max_new_tokens)
        return None

    def final_messages(self):
        ctx = self.ctx
        ds = ctx.dialogue_situation
        if self.level == 'L0':
            return RD.l0_messages(ctx.situation, ctx.recent, ctx.query, dialogue_situation=ds)
        units = self.units + (list(self.extra.units) if self.extra is not None else [])
        records_text = EV.record_lines(units, ctx.meta, self.refs)[0] if units else None
        state_text = S.render_state(self.state, self.refs, version=self.cfg.state_version)
        avoid = AP.avoid_items(self.state)
        if self.assess_env is not None:
            # stale guard: the state is consumed only under the observation it was assessed on
            self.assess_env.require(AS.observe(ctx, units if self.assess_env.phase == 'post_expansion' else self.units,
                                               self.refs, self.assess_env.phase))
            state_text, _ = AS.render_v(self.cfg.assessment_version, self.state, self.assess_env.receipt, self.refs)
            g, _ = AS.guidance_v(self.cfg.assessment_version, self.state, self.assess_env.receipt)
            avoid = list(dict.fromkeys(g + avoid))[:8]
        elif self.cfg.assessment != 'none' and (ctx.forced or {}).get('state') is not None:
            # E1 D2 (oracle diagnostic): the verified state goes through the SAME a1 renderer / guidance as D1
            state_text, _ = AS.render_v(self.cfg.assessment_version, self.state, {}, self.refs)
            g, _ = AS.guidance_v(self.cfg.assessment_version, self.state, {})
            avoid = list(dict.fromkeys(g + avoid))[:8]
        if self.level == 'L2' or getattr(self, 'forced_plan', False):
            plan = dict(self.plan or dict(goal=None, use=[], ignore=[], do=[], avoid=[], unknown=[]))
            plan['avoid'] = list(dict.fromkeys(list(plan.get('avoid', [])) + avoid))[:6]
            return RD.final_messages(ctx.situation, ctx.recent, ctx.query, state_text=state_text,
                                     records_text=records_text, skill=self.skill, plan_text=B.render_plan(plan),
                                     dialogue_situation=ds)
        guidance = B.L1_GUIDANCE + ''.join('\n- ' + a for a in avoid)
        return RD.final_messages(ctx.situation, ctx.recent, ctx.query, state_text=state_text, records_text=records_text,
                                 skill=self.skill, guidance=guidance, dialogue_situation=ds)

    def feed(self, kind, result):
        """result: dict(text, finish_reason, input_tokens, output_tokens, generation_ns, ...) from the generator."""
        req = self.next_request()
        if req is None or req['kind'] != kind:
            raise ValueError(f'unexpected {kind} result at stage {self.stage}')
        self.calls.append(dict(kind=kind, messages_sha256=digest(req['messages']),
                               **{k: result.get(k) for k in ('request_sha256', 'g_id', 'finish_reason', 'input_tokens',
                                                             'output_tokens', 'generation_ns', 'first_token_latency_ns',
                                                             'input_ids_sha256', 'attempt_id', 'reused_exact')}))
        if kind == 'plan':
            self._after_plan(result)
        elif kind == 'assess':
            self._after_assess(result)
        elif kind == 'draft':
            self.draft = result.get('text') or ''
            self.draft_finish = result.get('finish_reason')
            self.stage = 'final'
        elif kind == 'review':
            if self.cfg.assessment == 'post_expand':
                self._reassess_after_expansion(result)
            plan, self.review_receipt = B.parse_plan(result.get('text'), self.refs, allow_more=False)
            if result.get('finish_reason') == 'eos' and not self.review_receipt['empty']:
                self.plan = dict(plan, goal=plan['goal'] or (self.plan or {}).get('goal'),
                                 unknown=plan['unknown'] or (self.plan or {}).get('unknown', []))
            self.stage = 'final'
        elif kind == 'final':
            self.reply = result.get('text') or ''
            self.finish_reason = result.get('finish_reason')
            self.stage = 'done'

    def _merge_assessed(self, env):
        st = env.state
        if st['parser_status'] == 'fallback_raw':
            self.fallbacks.append('assessment_unusable_fallback_to_records')
            return False
        self.new_claims += st['claims']
        merged, self.update_log = S.update(self.state['claims'], st['claims'], version=self.cfg.state_version)
        self.state = dict(st, claims=merged, slow_refs=self.state['slow_refs'])
        return True

    def _after_assess(self, result):
        ctx, cfg = self.ctx, self.cfg
        obs = AS.observe(ctx, self.units, self.refs, 'post_retrieval')
        env = AS.parse(result.get('text'), obs, finish_reason=result.get('finish_reason'),
                       model_id=result.get('g_id') or 'unknown')
        self.assess_env = env
        ok = self._merge_assessed(env)
        self.roles = AS.evidence_roles(self.state, self.units)
        fz = dict(ctx.forced or {})
        if ok and NEEDS_K[self.level] and ctx.library is not None and not fz.get('skill_id'):
            terms, used = AS.skill_query_terms(self.state)
            if terms:          # the assessed goal / needs re-query the library (legal scope + gate unchanged)
                q = K.skill_query(ctx.query, ctx.recent) + '\n' + terms
                sk, tr = K.select(ctx.library, q, ctx.scope, available_ids=ctx.available_skill_ids,
                                  count_tokens=ctx.count_tokens, budget=cfg.skill_budget)
                self.retrieval_calls += 1
                before = (self.skill or {}).get('skill_id')
                if sk is not None and ctx.skill_gate is not None and not ctx.skill_gate.decide(ctx.query, sk['skill_id'])['apply']:
                    sk = None
                self.skill, self.skill_trace = sk, dict(tr or {}, assessment_query=True)
                self.assess_skill = dict(before=before, after=(sk or {}).get('skill_id'), fields=used)
                if sk is None and self.level == 'L1K':
                    self.fallbacks.append('no_legal_skill_after_assessment'); self.level = 'L0'
                elif sk is None and self.level == 'L1MK':
                    self.fallbacks.append('no_legal_skill_after_assessment'); self.level = 'L1M'
        self.stage = 'draft' if cfg.self_check else 'final'

    def _reassess_after_expansion(self, result):
        """post_expand: new unit set -> new refs / observation -> state re-parsed (strict) on that observation ->
        new evidence roles. Without added records there is no new observation and no pseudo revision."""
        ctx = self.ctx
        added = list(self.extra.units) if self.extra is not None else []
        if not added:
            return
        obs = AS.observe(ctx, self.units + added, self.refs, 'post_expansion')
        env = AS.parse(result.get('text'), obs, finish_reason=result.get('finish_reason'),
                       model_id=result.get('g_id') or 'unknown')
        self.assess_env = env
        self._merge_assessed(env)
        self.roles = AS.evidence_roles(self.state, self.units + added)

    def _after_plan(self, result):
        ctx, cfg = self.ctx, self.cfg
        text = result.get('text') or ''
        self.first_plan_raw = text
        st, self.extract_receipt = S.parse_extraction(text, self.refs, self.units, ctx.query,
                                                      finish_reason=result.get('finish_reason'),
                                                      model_id=result.get('g_id') or 'unknown', task_id=ctx.task_id,
                                                      observation_sha=ctx.observation_sha)
        if (ctx.forced or {}).get('state') is not None:
            self.state_override = 'forced_state_kept'        # attribution C/D: the verified state is never re-extracted
        elif st['parser_status'] != 'fallback_raw':
            self.new_claims += st['claims']
            merged, self.update_log = S.update(self.state['claims'], st['claims'], version=cfg.state_version)
            self.state = dict(st, claims=merged, slow_refs=self.state['slow_refs'])
        plan, self.plan_receipt = B.parse_plan(text, self.refs, allow_more=True)
        self.plan = None if (self.plan_receipt['empty'] or result.get('finish_reason') != 'eos') else plan
        if self.plan is None:
            self.fallbacks.append('plan_unusable_fallback_to_records')
        more = (self.plan or {}).get('more') if ctx.max_expansions > 0 else None
        if more and more[0] == 'memory' and ctx.pool is not None and ctx.store is not None:
            q = (more[1] or '') + '\n' + ctx.query
            self.extra, info = ctx.pool.expand(q, [u.unit_id for u in self.units] +
                                               [u.unit_id for u in self.withheld], cfg.expand_budget, ctx.store)
            self.retrieval_calls += 1
            self.refs = EV.stable_refs(self.units, list(self.extra.units))
            self.expansion = dict(kind='memory', query_sha256=text_hash(q), added=[u.unit_id for u in self.extra.units],
                                  **info)
        elif more and more[0] == 'method' and ctx.library is not None and self.skill is None:
            self.skill, self.skill_trace = K.select(ctx.library, (more[1] or '') + '\n' + ctx.query, ctx.scope,
                                                    available_ids=ctx.available_skill_ids,
                                                    count_tokens=ctx.count_tokens, budget=cfg.skill_budget)
            self.retrieval_calls += 1
            vetoed = False
            if self.skill is not None and ctx.skill_gate is not None:   # same gate, same visible text as initial recall
                g0 = time.perf_counter_ns()
                self.gate = dict(ctx.skill_gate.decide(ctx.query, self.skill['skill_id']), stage='l2_method')
                self.gate['ns'] = time.perf_counter_ns() - g0
                if not self.gate['apply']:
                    self.skill_trace = dict(self.skill_trace, gate_veto=True, gate_p=self.gate['p'])
                    self.skill, vetoed = None, True
                    self.fallbacks.append('skill_gate_none_l2')
            self.expansion = dict(kind='method', delivered=self.skill is not None, **({'gate_veto': True} if vetoed else {}))
        added = self.expansion is not None and (self.expansion.get('added') or self.expansion.get('delivered'))
        self.stage = 'p2' if (added and cfg.l2_review) else 'final'

    def understanding_receipt(self):
        """The parse receipt of the call that produced this turn's state: the Assessment when one ran (post /
        post_expand), else the L2 plan extraction. (F04: feedback used to be read from extract_receipt only.)"""
        return self.assess_env.receipt if self.assess_env is not None else self.extract_receipt

    # ------------------------------------------------------------------ outputs
    def model_calls(self):
        return len(self.calls)

    def cost(self, *, control_calls=0, route_ns=0):
        total_in = sum(c['input_tokens'] or 0 for c in self.calls)
        total_out = sum(c['output_tokens'] or 0 for c in self.calls)
        gen = sum(c['generation_ns'] or 0 for c in self.calls)
        final = next((c for c in self.calls if c['kind'] == 'final'), None)
        pre = sum(c['generation_ns'] or 0 for c in self.calls if c['kind'] != 'final')
        first = (route_ns + pre + (final.get('first_token_latency_ns') or final.get('generation_ns') or 0)) if final else None
        return dict(control_calls=control_calls, model_calls=len(self.calls), retrieval_calls=self.retrieval_calls,
                    input_tokens=total_in, output_tokens=total_out,
                    first_effective_ms=round(first / 1e6, 3) if first is not None else None,
                    total_ms=round((route_ns + gen) / 1e6, 3))

    def host_timing(self):
        """Host clock, relative to the start of this turn (after routing). Calls are synchronous."""
        fin = next((h for h in self.host_calls if h['kind'] == 'final'), None)
        fcall = next((c for c in self.calls if c['kind'] == 'final'), None)
        ttft = (fcall or {}).get('first_token_latency_ns')
        ms = lambda x: round(x / 1e6, 3) if x is not None else None
        return dict(resources_ms=ms(self.resources_ns),
                    calls=[dict(kind=h['kind'], issue_ms=ms(h['issue_ns']), wall_ms=ms(h['wall_ns'])) for h in self.host_calls],
                    pre_final_calls_wall_ms=ms(sum(h['wall_ns'] for h in self.host_calls if h['kind'] != 'final')),
                    final_issue_ms=ms(fin['issue_ns']) if fin else None,
                    final_ttft_ms=ms(ttft), final_ttft_source='generator' if ttft is not None else None,
                    first_effective_ms=ms(fin['issue_ns'] + ttft) if fin and ttft is not None else None,
                    reply_done_ms=ms(fin['issue_ns'] + fin['wall_ns']) if fin else None)

    def plan_row(self, route_features_sha=''):
        return B.plan_row(self.ctx.task_id, self.level,
                          memory_refs=[u.unit_id for u in self.units] + ([u.unit_id for u in self.extra.units]
                                                                         if self.extra is not None else []),
                          skill_ids=[self.skill['skill_id']] if self.skill else [],
                          needs=(self.state or {}).get('fast', {}).get('need', []), plan=self.plan,
                          route_features_sha=route_features_sha, reason_codes=[f'requested:{self.requested}'],
                          legal=True, fallback_reason=';'.join(self.fallbacks) or None,
                          model_call_count=sum(c['kind'] in ('plan', 'review', 'assess') for c in self.calls))

    def trace(self):
        units = self.units + (list(self.extra.units) if self.extra is not None else [])
        return dict(version=AGENT_VERSION, config=self.cfg.identity(), requested_level=self.requested, level=self.level,
                    fallbacks=list(self.fallbacks), delivered_ids=[u.unit_id for u in units],
                    delivered_hashes=[u.original_text_sha256 for u in units],
                    withheld_revoked=[u.unit_id for u in self.withheld], evidence_sha=EV.units_sha(units),
                    skill=self.skill_trace, skill_sha=digest(self.skill) if self.skill else None,
                    state_sha=S.state_sha(self.state), plan_sha=digest(self.plan) if self.plan else None,
                    extract=self.extract_receipt, plan_parse=self.plan_receipt, expansion=self.expansion,
                    calls=self.calls,
                    **(dict(slow_state_shown=self.cached_shown[0], slow_state_cached=self.cached_shown[1])
                       if self.cached_shown[1] else {}),
                    **(dict(skill_gate=self.gate) if self.gate else {}),
                    **(dict(assessment=self.assessment_trace()) if self.assess_env is not None else {}),
                    **(dict(self_check=dict(draft_chars=len(self.draft), draft_finish=self.draft_finish))
                       if self.draft is not None else {}))

    def assessment_trace(self):
        """Which assessed fields reached which consumer (deterministic; recomputed, not accumulated)."""
        env = self.assess_env
        _, used_render = AS.render_v(self.cfg.assessment_version, self.state, env.receipt, self.refs)
        _, used_guid = AS.guidance_v(self.cfg.assessment_version, self.state, env.receipt)
        consumed = [dict(consumer='final_prompt_notes', fields=used_render),
                    dict(consumer='final_guidance', fields=used_guid)]
        if self.assess_skill:
            consumed.append(dict(consumer='skill_query', fields=self.assess_skill['fields'],
                                 skill_before=self.assess_skill['before'], skill_after=self.assess_skill['after']))
        f = (self.state or {}).get('fast', {})
        return dict(version=AS.ASSESSMENT_VERSION if self.cfg.assessment_version == 'a1' else AS.ASSESSMENT_VERSION_A2, phase=env.phase, observation_sha=env.observation_sha,
                    parser_status=env.state['parser_status'], issues=env.receipt.get('issues'),
                    dropped=env.receipt.get('dropped'), need_reasons=env.receipt.get('need_reasons'),
                    goal=f.get('goal'), need=f.get('need'), gaps=len(f.get('gaps', [])),
                    constraints=len(f.get('constraints', [])), claims=len((self.state or {}).get('claims', [])),
                    evidence_roles=dict(self.roles), consumed=consumed)


def run_turn(ctx, level, generate, cfg=NACConfig()):
    """In-process execution: generate(messages, kind=..., max_new_tokens=...) -> result dict."""
    t = Turn(ctx, level, cfg)
    while True:
        req = t.next_request()
        if req is None:
            return t
        c0 = time.perf_counter_ns()
        res = generate(req['messages'], kind=req['kind'], max_new_tokens=req['max_new_tokens'])
        t.host_calls.append(dict(kind=req['kind'], issue_ns=c0 - t.t0, wall_ns=time.perf_counter_ns() - c0))
        t.feed(req['kind'], res)


# ------------------------------------------------------------------ live agent with write-back / reload
class NACAgent:
    """Multi-turn text agent. history: companion.History (hash-chained, file-backed); statelog: state.StateLog."""

    def __init__(self, history, generate, *, pool=None, library=None, scope=None, available_skill_ids=None,
                 count_tokens, statelog=None, router=None, cfg=NACConfig(), recent_turns=2, meta=None, max_level='L2',
                 slow=None):
        self.h, self.generate, self.pool, self.library = history, generate, pool, library
        self.scope, self.available, self.count = scope or {}, available_skill_ids, count_tokens
        self.statelog, self.router, self.cfg, self.recent_k = statelog, router, cfg, recent_turns
        self.meta, self.max_level = meta or dict(sessions={}, reported={}), max_level
        self.slow = slow                        # slowstate.SlowState or None (= runtime claims only, as before)
        if slow is not None and slow.owner_id != history.owner_id:
            raise ValueError('slow state belongs to another owner')

    def consolidate(self):
        """Offline write-time annotation of every stored record without a current entry (after a session / between
        sessions). Never called inside step(); its cost is reported here, not in any turn."""
        if self.slow is None:
            return dict(mode=None, calls=0)
        units = list(self.h.store().units)
        rows = self.slow.consolidate(units)
        return dict(mode=self.slow.mode, calls=len(rows), units=sum(r['units'] for r in rows),
                    claims=sum(r['claims'] for r in rows), cache_sha=self.slow.sha(), total=self.slow.offline_cost())

    def step(self, query, *, level=None, task_id=None):
        h = self.h
        sv = self.cfg.state_version
        t_start = time.perf_counter_ns()
        recent = h.recent(self.recent_k)
        visible_live = max(len(h.turns) - (self.recent_k or 0), 0)
        recent_ids = [dict(source_id=h.live_id(i), order=h.offset + i) for i in range(visible_live, len(h.turns))]
        store = h.store(visible_live) if (self.pool is not None) else None
        s0 = time.perf_counter_ns()
        logged = self.statelog.current(version=sv)[0] if self.statelog else []
        cached, prov = SL.slow_claims(self.slow, logged, list(h.store().units), version=sv)
        state_read_ns = time.perf_counter_ns() - s0
        meta = dict(self.meta, visible_ids=list((self.meta or {}).get('visible_ids', []))
                    + [h.live_id(i) for i in range(visible_live, len(h.turns))])   # recent turns are in the dialogue
        ctx = Context(task_id=task_id or f'{h.owner_id}:turn{len(h.turns) // 2}', owner_id=h.owner_id, query=query,
                      recent=recent, situation=h.situation, count_tokens=self.count, store=store, pool=self.pool,
                      meta=meta, library=self.library, scope=self.scope,
                      available_skill_ids=self.available, cached_claims=cached, max_level=self.max_level,
                      dialogue_situation=I.SAME_AGENT,   # live turns are bound to this agent by its own log
                      recent_ids=recent_ids)
        route = dict(policy='fixed', level=level) if level else None
        route_ns, route_call_ns, control_calls = 0, None, 0
        if level is None:
            if self.router is None:
                raise ValueError('no level and no router')
            r0 = time.perf_counter_ns()
            route = self.router(ctx)
            route_ns = time.perf_counter_ns() - r0       # host wall; a synchronous routing call is already inside it
            route_call_ns = (route.get('call') or {}).get('generation_ns')
            control_calls = 1 if route.get('call') else 0
            level = route['level']
        turn = run_turn(ctx, level, self.generate, self.cfg)
        t_reply = time.perf_counter_ns()
        u = h.add('user', query)
        a = h.add('assistant', turn.reply, level=turn.level)
        reload = (CMP.reload_check(h.path, owner_id=h.owner_id, base=h.base, expect_head=h.head(), new_turns=[u, a],
                                   source_family=h.source_family, live_id=h.live_id) if h.path else None)
        written = None
        if self.statelog is not None:
            live = {x.unit_id: x for x in h.live_units()}
            uu = live[h.live_id(u['index'])]
            prev = u['index'] - 1
            target = live[h.live_id(prev)] if prev >= 0 and h.turns[prev]['role'] == 'assistant' else None
            claims, written = SL.rebind_turn_claims(turn.new_claims, uu)
            # F04: the understanding receipt of THIS turn, whichever call produced it (L2 plan extract or Assessment)
            fbs = (turn.understanding_receipt() or {}).get('feedback', [])
            reactions = [r for r in (SL.reaction_from_feedback(fb, uu, target) for fb in fbs) if r]
            written = dict(written, reactions=len(reactions), feedback_not_reaction=len(fbs) - len(reactions))
            if claims or reactions:
                self.statelog.add('claims', turn=a['turn_sha256'], claims=claims + reactions,
                                  bound_turn=u['turn_sha256'], binding=SL.SLOW_VERSION)
            for fb in fbs:
                self.statelog.add('feedback', turn=u['turn_sha256'], feedback_kind=fb['kind'],      # stays NOW-only
                                  **{k: v for k, v in fb.items() if k != 'kind'})
            self.statelog.add('assistant_action', **S.assistant_action_record(
                a['turn_sha256'], turn.level, [m for m, _ in (turn.plan or {}).get('do', [])],
                [turn.skill['skill_id']] if turn.skill else []))
        t_end = time.perf_counter_ns()
        ht = turn.host_timing()
        pre_turn = (turn.t0 - t_start) / 1e6
        ms = lambda x: round(x / 1e6, 3)
        host = dict(route_wall_ms=ms(route_ns), route_call_generation_ms=ms(route_call_ns) if route_call_ns else None,
                    state_read_ms=ms(state_read_ns), pre_turn_ms=round(pre_turn, 3), turn=ht,
                    first_effective_ms=round(pre_turn + ht['first_effective_ms'], 3)
                    if ht['first_effective_ms'] is not None else None,
                    reply_done_ms=ms(t_reply - t_start), writeback_ms=ms(t_end - t_reply), total_wall_ms=ms(t_end - t_start),
                    scope='host clock from step() entry; first_effective = final request issued + generator first-token '
                          'latency (text, not voice); route_call_generation_ms is inside route_wall_ms, not added')
        trace = dict(turn.trace(), route=route, cost=turn.cost(control_calls=control_calls, route_ns=route_ns),
                     host_timing=host, wall_ms=round((t_end - t_start) / 1e6, 3), reload=reload, history_head=h.head(),
                     plan_row=turn.plan_row(), followup_ready=reload is not None or h.path is None,
                     slow_state=dict(prov, cache_sha=self.slow.sha() if self.slow else None, written=written))
        return dict(reply=turn.reply, trace=trace)


# ------------------------------------------------------------------ deterministic MOCK generator (tests / receipts)
_REC = re.compile(r'^\[(H\d+)\] \((.*?)\) (.*)$')


class MockGenerator:
    """Deterministic stand-in. Every output is labelled MOCK and never a model result."""
    kind_result = 'mock'

    def __init__(self, *, more='memory', g_id='mock-g'):
        self.more, self.g_id, self.calls = more, g_id, []

    def __call__(self, messages, *, kind, max_new_tokens):
        self.calls.append(kind)
        user = messages[-1]['content']
        recs = [m.groups() for m in map(_REC.match, user.splitlines()) if m]
        query = ''
        for head in ('Current request from the user:\n', 'Current request (label NOW):\n', 'Current request from the user:\n'):
            if head in user:
                query = user.split(head, 1)[1].split('\n\n')[0].strip()
                break
        if kind == 'plan':
            lines = ['GOAL: ' + ' '.join(query.split()[:8]), 'NEED: practical_help | asks for help']
            for lab, head, body in recs[:2]:
                if 'current user' in head:
                    q = ' '.join(body.split()[:5])
                    lines.append(f'CLAIM: user | said earlier | {q} | report | topic | active | {lab} "{q}"')
            lines += ['DO: suggest | one concrete step', 'AVOID: treating old statements as current']
            lines.append(f'MORE: memory: {query.split()[0] if query.split() else "earlier"}' if self.more == 'memory'
                         and recs else 'MORE: none')
            text = '\n'.join(lines)
        elif kind == 'review':
            text = 'USE: the earlier records where they fit [H1]\nDO: suggest | adapted to what was said'
        elif kind == 'assess':            # Assessment (state lines only, same mock content as the plan's state lines)
            lines = ['GOAL: ' + ' '.join(query.split()[:8]), 'NEED: practical_help | inferred | asks for help']
            for lab, head, body in recs[:2]:
                if 'current user' in head:
                    q = ' '.join(body.split()[:5])
                    lines.append(f'CLAIM: user | said earlier | {q} | report | topic | active | {lab} "{q}"')
            text = '\n'.join(lines)
        elif kind == 'extract':
            text = 'GOAL: ' + ' '.join(query.split()[:8])
        elif kind == 'route':
            text = 'L1M' if any(w in query.lower() for w in ('last time', 'remember', 'before', '上次')) else 'L0'
        elif kind == 'annotate':          # write-time notes: one claim per current-user record, quoted from it
            out = []
            for lab, head, body in recs:
                w = body.split()
                if 'current user' in head and len(w) >= 3:
                    q = ' '.join(w[:3])
                    out.append(f'CLAIM: user | event: said | {q} | report | topic | active | {lab} "{q}"')
            text = '\n'.join(out[:8]) or 'NOTE: none'
        else:
            text = f'MOCK reply ({len(recs)} records seen): ' + ' '.join(query.split()[:10])
        n_in = sum(len(m['content'].split()) for m in messages)
        return dict(text=text, finish_reason='eos', input_tokens=n_in, output_tokens=len(text.split()),
                    generation_ns=1_000_000, first_token_latency_ns=100_000, g_id=self.g_id,
                    request_sha256='mockreq:' + digest(dict(m=messages, k=kind, n=max_new_tokens)), mock=True)
