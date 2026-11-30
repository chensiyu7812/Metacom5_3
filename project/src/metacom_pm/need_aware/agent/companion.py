"""Minimal end-to-end text companion chain (NAA; 2026-11-29 system execution decision, section 3).

  current request + recent dialogue -> need decision -> on-demand legal Memory / qualified support skill
  -> Generator reply -> append-only write-back -> real reload -> next turn reads the reloaded history

Only existing parts are wired; nothing here is a new model or research module:
  need decision   J06 visible-query rule (rl1v3.journal.joint_policies.visible_rule) kept as the rule reference;
                  fixed comparators STOP / MS / RS / MS_RS; base_self_select = ONE control call to the same
                  generator over the same request, recent dialogue and a gold-free capability catalog, parsed
                  strictly to a single legal action. Unknown / unavailable / failed -> conservative legal
                  fallback (fixed Memory when it exists), never a silent STOP; the call and its cost are recorded.
  memory          the frozen legal store (owner + cutoff only) + this episode's live turns. B1 = the WP3 fixed
                  ranking (dense BGE, all roles) and reader packing at the 8192 budget, with cached vectors;
                  only new live units are encoded (incremental). STOP never builds a store or embeds anything.
  view            U0 raw evidence by default (W4-0: no rule layer established an overall gain); U1 / U1+ optional.
  support skills  real source-bound procedure records (A's skills.private.jsonl: entry, procedure, stop
                  conditions). A skill is offered only when the chosen action asks for RS AND the task lists it
                  as legally available; lexical overlap is never treated as proof of applicability -- the
                  procedure's own entry/stop conditions are delivered verbatim and the reply decides.
  persistence     every turn is appended to a hash-chained file; after the reply the file is re-read, the chain
                  verified and the new records re-derived as memory units before `followup_ready` is emitted.
A learned PM or sequential RL is NOT part of this chain.
"""
from __future__ import annotations

import json
from pathlib import Path
import time

from ..data.contracts import EvidenceRecord, digest, text_hash
from ..memory import reader as R
from ..memory.writer import MemoryStore, MemoryWriter, store_identity
from ...rl1v3.journal.joint_policies import visible_rule
from ...rl1v3.journal.renderer import NOTES as RESOURCE_NOTES   # historical J06 resource note, reused verbatim
from ...rl1v3.semcap import identity as I
from . import arms as WP2
from . import behavior as B
from .retrieval import BGE_QUERY_PREFIX, OwnerIndex, RetrievalSpec

COMPANION_VERSION = 'naa-companion-v3'
ACTIONS = ('STOP', 'MS', 'RS', 'MS_RS')
ARMS = ACTIONS
FIXED = {'fixed_STOP': 'STOP', 'fixed_MS': 'MS', 'fixed_RS': 'RS', 'fixed_MS_RS': 'MS_RS',
         # v2 names kept as aliases (no result was ever produced with v2)
         'never_memory': 'STOP', 'always_memory': 'MS', 'always_memory_support': 'MS_RS'}
# Joint state experiment (A material_v4 / researcher 2026-11-30): the three state arms see the same rendered state
# (one production process) and make the same state-visible selector call; the RS component always comes from that
# call. State Only / State Fixed override ONLY the raw-memory component (off / on); State Adaptive keeps the choice.
# The original autonomous arm (base_self_select) keeps the old selector and reply conditions and never sees a state.
STATE_POLICIES = {'state_only': False, 'state_fixed': True, 'state_adaptive': None}
SELF_SELECT = ('base_self_select', *STATE_POLICIES)
STATE_HEADER = ('Maintained user state (source-bound entries from the user\'s own earlier messages; "unknown" entries '
                'are not facts; withdrawn entries must not be used or repeated; messages listed under unknown_coverage '
                'were not processed and may hold updates or withdrawals that are not represented here):')
NEED_POLICIES = ('visible_rule', 'base_self_select', *FIXED, *STATE_POLICIES)
VIEWS = ('U0', 'U1', 'U1+')
B1_SPEC = RetrievalSpec(backend='dense', unit_filter='all')     # == naa_wp3.B1_SPEC
B1_BUDGET = 8192
SKILL_HEADER = ('A support method that may help. Use it only if it fits what the user asks now; '
                'do not mention its name or source:')
CONTROL_VERSION = 'naa-self-select-v1'
CONTROL_SYSTEM = ('You are the resource selector of an AI companion. Before the companion replies to the user, '
                  'decide which stored resources it should read first. Reply with exactly one action name from '
                  'the list and nothing else.')
CONTROL_MAX_NEW_TOKENS = 8
STATE_CONTROL_VERSION = 'naa-state-select-v1'
STATE_CONTROL_NOTE = ('The companion will see the maintained user state below together with the current request. '
                      'Choose MS only when a good reply needs details from earlier conversations that this state and '
                      'the current conversation do not give.')

# ---- v2 (B, 2026-11-30, after PR #41). ONE common Generator template for EVERY compared method (the original
# autonomous arm included); the v1 strings above stay for replaying the earlier run. Evidence: G01 (current refusal
# violated), G02 (drafts / general questions personalised, withdrawn content repeated), G03 (old change stated as
# current), length stops before the core help.
GENERATOR_TEMPLATES = ('v1', 'v2')
GENERATOR_GUIDANCE_V2 = (
    'How to answer:\n'
    '1. Answer the current request first. If the user has refused or ruled something out, every suggestion must '
    'respect it.\n'
    '2. Apply the user\'s stated goals and constraints in the concrete advice itself.\n'
    '3. Keep people apart: what the user says about themself, about other people, whom the help is for, and text the '
    'user is drafting, translating or quoting (a draft is not a fact about the user).\n'
    '4. Earlier information may be outdated: present it as something said earlier unless the user confirms it now.\n'
    '5. If the user withdrew something or asked you to forget it, do not use it and do not repeat it, not even to say '
    'that you will forget it.\n'
    '6. Ask a short question only when an essential detail is missing. Answer a general question generally, without '
    'bringing in unrelated personal history.\n'
    '7. Be concise: give the core help completely, in about 200 words, before anything extra.')
STATE_HEADER_V2 = ('Key items kept from the user\'s earlier messages (message numbers show where each came from; UNSURE '
                   'items are not facts; WITHDRAWN topics must not be used or repeated; "not processed" ranges may hold '
                   'changes that are not shown):')
STATE_CONTROL_VERSION_V2 = 'naa-state-select-v2'
STATE_CONTROL_NOTE_V2 = ('The companion will also see the key items below, kept from earlier conversations. They are '
                         'brief. Choose MS when a good reply needs details from earlier conversations that neither these '
                         'items nor the current conversation give, for example when the request depends on the user\'s '
                         'own earlier situation, plans or people, or when a relevant item is too brief to act on. Choose '
                         'STOP or RS when the current conversation and these items are enough.')


# ------------------------------------------------------------------ history: frozen legal base + live turns
def live_writer():
    """Live turns are bound to this agent by its own deployment log -> SAME_AGENT host provenance."""
    w = MemoryWriter()
    src = I.classify_source('naa-live', agent_log_match=True)
    w.situation, w.basis = src.situation, src.basis
    return w


def _empty_store(owner_id, source_family):
    w = live_writer()
    s = MemoryStore(store_id='', writer_version='naa-live-empty', owner_id=owner_id, source_family=source_family,
                    cutoff=0, situation=w.situation, situation_basis=w.basis, units=[], excluded=[], constraints=[])
    s.store_id = store_identity(s)
    return s


class History:
    """Append-only, hash-chained live history of one user on top of an optional frozen legal base store.

    base: a MemoryStore from the legal resolver/writer (owner + cutoff only). Live turn i gets message order
    base.cutoff + i, so it can never collide with or precede a base record."""

    def __init__(self, owner_id, *, path=None, base=None, source_family='naa-live', live_id=None):
        if base is not None and base.owner_id != owner_id:
            raise ValueError('base store belongs to another owner')
        self.owner_id, self.source_family, self.base = owner_id, source_family, base
        self.live_id = live_id or (lambda i: f'{owner_id}:live:{i}')     # source id of live turn i
        self.path = Path(path) if path else None
        self.turns, self._stores = [], {}
        if self.path and self.path.exists():
            for line in self.path.read_text().splitlines():
                self.turns.append(json.loads(line))
            self.verify()

    @property
    def offset(self):
        return self.base.cutoff if self.base is not None else 0

    @property
    def situation(self):
        return self.base.situation if self.base is not None else live_writer().situation

    def head(self):
        return self.turns[-1]['turn_sha256'] if self.turns else 'genesis'

    def add(self, role, text, **meta):
        if role not in ('user', 'assistant') or not isinstance(text, str):
            raise ValueError('user/assistant text turns only')
        t = dict(index=len(self.turns), role=role, text=text, text_sha256=text_hash(text), previous=self.head(), **meta)
        t['turn_sha256'] = digest(t)
        self.turns.append(t)
        if self.path:
            with self.path.open('a') as f:
                f.write(json.dumps(t, sort_keys=True) + '\n')
                f.flush()
        return t

    def verify(self):
        prev = 'genesis'
        for i, t in enumerate(self.turns):
            body = {k: v for k, v in t.items() if k != 'turn_sha256'}
            if t['index'] != i or t['previous'] != prev or digest(body) != t['turn_sha256'] \
                    or text_hash(t['text']) != t['text_sha256']:
                raise ValueError('history chain broken at turn %d' % i)
            prev = t['turn_sha256']

    def records(self, upto=None):
        w = live_writer()
        return [EvidenceRecord(source_id=self.live_id(t['index']), owner_id=self.owner_id,
                               source_family=self.source_family, session='live', order=self.offset + t['index'],
                               speaker=t['role'], situation=w.situation, reported_at=t.get('reported_at'),
                               original_text=t['text'], original_text_sha256=t['text_sha256'],
                               coordinates=dict(message_index=self.offset + t['index'], char_start=0,
                                                char_end=len(t['text'])))
                for t in self.turns[:upto]]

    def live_units(self, upto=None):
        n = len(self.turns) if upto is None else upto
        if not n:
            return []
        recs = self.records(n)
        # live records start at the base cutoff; the writer's cutoff check is relative to message order
        return live_writer().write(recs, owner_id=self.owner_id, source_family=self.source_family,
                                   cutoff=self.offset + n).units

    def store(self, upto=None):
        """Base units + live units [0, upto). Memoised per length (append-only => incremental)."""
        n = len(self.turns) if upto is None else upto
        if n in self._stores:
            return self._stores[n]
        live = self.live_units(n)
        if self.base is None:
            s = (live_writer().write(self.records(n), owner_id=self.owner_id, source_family=self.source_family,
                                     cutoff=n) if n else _empty_store(self.owner_id, self.source_family))
        else:
            b = self.base
            s = MemoryStore(store_id='', writer_version=b.writer_version, owner_id=b.owner_id,
                            source_family=b.source_family, cutoff=b.cutoff + n, situation=b.situation,
                            situation_basis=b.situation_basis, units=list(b.units) + live,
                            excluded=list(b.excluded), constraints=list(b.constraints))
            s.store_id = store_identity(s)
        self._stores[n] = s
        return s

    def recent(self, k):
        return [dict(role=t['role'], content=t['text']) for t in self.turns[-k:]] if k else []


def reload_check(path, *, owner_id, base, expect_head, new_turns, source_family='naa-live', live_id=None):
    """Actual persistence evidence: re-read the file in a fresh object, verify the chain and that the new turns
    are present and derivable as legal memory units of this owner (source id, order, role, text hash)."""
    t0 = time.perf_counter_ns()
    fresh = History(owner_id, path=path, base=base, source_family=source_family, live_id=live_id)
    if fresh.head() != expect_head:
        raise ValueError('reloaded history head differs from the written head')
    units = {u.unit_id: u for u in fresh.live_units()}
    rows = []
    for t in new_turns:
        uid = fresh.live_id(t['index'])
        u = units.get(uid)
        if u is None or u.original_text_sha256 != t['text_sha256'] or u.order != fresh.offset + t['index']:
            raise ValueError('written turn is not readable as a memory record after reload')
        rows.append(dict(source_id=uid, order=u.order, role=u.speaker, text_sha256=u.original_text_sha256))
    return dict(file_sha256=text_hash(Path(path).read_text()), turns=len(fresh.turns), head=fresh.head(),
                new_records=rows, reload_ns=time.perf_counter_ns() - t0)


# ------------------------------------------------------------------ memory: B1 over the legal store
class Memory:
    """On-demand B1 reading. `vectors` (unit_id -> vector) are the frozen cache; units missing from it (live
    turns) are encoded once and kept (incremental). Without vectors or encoder it falls back to BM25 (CPU tests)."""

    def __init__(self, count_tokens, budget=B1_BUDGET, *, vectors=None, encoder=None, query_vectors=None, spec=None):
        self.count, self.budget, self.encoder = count_tokens, budget, encoder
        self.vectors = dict(vectors or {})
        self.query_vectors = dict(query_vectors or {})
        self.spec = spec or (B1_SPEC if (vectors is not None or encoder is not None)
                             else RetrievalSpec(backend='bm25', unit_filter='all'))
        self.encoded = 0

    def query_vector(self, query):
        if query not in self.query_vectors:
            if self.encoder is None:
                raise ValueError('query vector not frozen and no encoder available')
            self.query_vectors[query] = self.encoder.encode([BGE_QUERY_PREFIX + query])[0]
        return self.query_vectors[query]

    def read(self, store, query):
        t0 = time.perf_counter_ns()
        stats = dict(spec=self.spec.identity, budget=self.budget, units_indexed=len(store.units), encoded_now=0)
        if not store.units:
            packed = R.pack([], self.count, self.budget)
        elif self.spec.backend == 'bm25':
            packed = R.pack(OwnerIndex(store, self.spec).rank(query), self.count, self.budget)
        else:
            missing = [u for u in store.units if u.unit_id not in self.vectors]
            if missing:
                if self.encoder is None:
                    raise ValueError('units without frozen vectors and no encoder available')
                for u, v in zip(missing, self.encoder.encode([u.original_text for u in missing])):
                    self.vectors[u.unit_id] = v
                stats['encoded_now'] = len(missing); self.encoded += len(missing)
            idx = OwnerIndex(store, self.spec, unit_vectors={u.unit_id: self.vectors[u.unit_id] for u in store.units})
            packed = R.pack(idx.rank(query, query_vector=self.query_vector(query)), self.count, self.budget)
        stats['read_ns'] = time.perf_counter_ns() - t0
        return packed, stats


# ------------------------------------------------------------------ support skills
class SupportSkills:
    """Source-bound procedure records (A's skills.private.jsonl rows: candidate_id, reading_text, ...)."""

    def __init__(self, records):
        self.records = {}
        for r in records:
            sid = r.get('candidate_id') or r.get('skill_id')
            text = r.get('reading_text') or r.get('method_reading')
            if isinstance(text, str) and text.startswith('"'):
                text = json.loads(text)
            if not sid or not text:
                raise ValueError('skill record needs an id and its reading text')
            self.records[sid] = dict(r, skill_id=sid, reading_text=text)

    def catalog(self, available_ids):
        """Gold-free capability entries: the procedure's title line and its own entry condition."""
        out = []
        for sid in available_ids:
            lines = self.records[sid]['reading_text'].splitlines()
            enter = next((x for x in lines if x.startswith('Enter only when:')), '')
            out.append(dict(skill_id=sid, title=lines[0].strip(), enter=enter.strip()))
        return out

    def for_action(self, support, available_ids):
        """(skill or None, record). One legally available skill; lexical overlap is not an applicability proof."""
        if not support:
            return None, None
        avail = [s for s in available_ids if s in self.records]
        if not avail:
            return None, dict(requested=True, delivered=False, reason='no qualified skill legally available')
        if len(avail) > 1:
            raise ValueError('several available skills: a frozen ranking rule is required before use')
        rec = self.records[avail[0]]
        if rec.get('legally_available_independent_of_applicability') is False:
            return None, dict(requested=True, delivered=False, reason='skill not legally available')
        return rec, dict(requested=True, delivered=True, skill_id=rec['skill_id'],
                         applicability_basis=('action requested RS and the task lists this source-bound procedure as '
                                              'legally available; entry/stop conditions delivered verbatim; whether it '
                                              'applies is decided in the reply, not verified by keyword overlap'))


# ------------------------------------------------------------------ need decision
def catalog_text(memory_count, skills):
    lines = ['Available actions:', '- STOP: reply now, using only the current conversation.']
    legal = ['STOP']
    if memory_count:
        lines.append(f'- MS: first read records from earlier conversations with this user '
                     f'({memory_count} stored messages; their content is not shown here).')
        legal.append('MS')
    for s in skills:
        lines.append(f'- RS: first read a support method: "{s["title"]}". {s["enter"]}')
        legal.append('RS')
    if memory_count and skills:
        lines.append('- MS_RS: read both the earlier records and the support method.')
        legal.append('MS_RS')
    return '\n'.join(lines), tuple(legal)


def control_messages(query, recent, catalog, state_text=None, template='v1'):
    system = CONTROL_SYSTEM + '\n\n' + catalog
    if state_text is not None:
        note, header = (STATE_CONTROL_NOTE_V2, STATE_HEADER_V2) if template == 'v2' else (STATE_CONTROL_NOTE, STATE_HEADER)
        system += '\n\n' + note + '\n\n' + header + '\n' + state_text
    return [dict(role='system', content=system), *recent,
            dict(role='user', content='Current request from the user:\n' + query +
                 '\n\nWhich action should the companion take first? Answer with one action name only.')]


def parse_action(text, legal):
    """Strict: the whole output (whitespace and one trailing period stripped) must be one action name."""
    t = (text or '').strip()
    if t.endswith('.'):
        t = t[:-1].strip()
    if t not in ACTIONS:
        return None, 'unparseable'
    if t not in legal:
        return None, 'unavailable_action:' + t
    return t, None


def resolve(requested, *, memory_available, skill_available):
    """Actions under actual availability: a missing resource is recorded and dropped, never invented."""
    mem = requested in ('MS', 'MS_RS') and memory_available
    sup = requested in ('RS', 'MS_RS') and skill_available
    arm = 'MS_RS' if mem and sup else 'MS' if mem else 'RS' if sup else 'STOP'
    dropped = [x + ':unavailable' for x, want, ok in (('MS', requested in ('MS', 'MS_RS'), mem),
                                                       ('RS', requested in ('RS', 'MS_RS'), sup)) if want and not ok]
    return dict(requested=requested, arm=arm, memory=mem, support=sup, dropped=dropped)


CALL_KEYS = ('request_sha256', 'model_input_sha256', 'g_id', 'logical_id', 'input_tokens', 'output_tokens',
             'generation_ns', 'first_token_latency_ns', 'supervisor_ns', 'finish_reason', 'input_ids', 'decode')


def need_decision(policy, query, *, recent=(), memory_count=1, skills=(), control=None, self_select=None,
                  state_text=None, template='v1'):
    """Decision record. `control(messages) -> {'text', ...}` performs the one self-select call."""
    if policy not in NEED_POLICIES:
        raise ValueError('unknown need policy')
    t0 = time.perf_counter_ns()
    record = dict(policy=policy)
    if policy == 'visible_rule':
        requested = visible_rule(query)
    elif policy in FIXED:
        requested = FIXED[policy]
    else:
        if (policy in STATE_POLICIES) != (state_text is not None):
            raise ValueError('the state-aware selector needs the state text; the base selector must not see it')
        cat, legal = catalog_text(memory_count, skills)
        msgs = control_messages(query, list(recent), cat, state_text, template)
        record.update(control_version=(STATE_CONTROL_VERSION_V2 if template == 'v2' else STATE_CONTROL_VERSION)
                      if state_text is not None else CONTROL_VERSION, generator_template=template,
                      legal_actions=list(legal), control_messages=msgs, control_messages_sha256=digest(msgs))
        out, err = None, None
        try:
            if control is not None:
                out = control(msgs)
            elif self_select is not None:                     # legacy test hook: query -> text
                out = dict(text=self_select(query))
            else:
                raise ValueError('no control generator')
        except Exception as exc:                              # the call itself failed: recorded, conservative fallback
            if getattr(exc, 'scope', None) in ('global', 'global_safety', 'model'):
                raise                                         # budget / safety stops are never swallowed
            err = type(exc).__name__ + ': ' + str(exc)
        raw = out.get('text') if out else None
        action, why = parse_action(raw, legal) if err is None else (None, 'control_call_failed')
        fallback = 'MS' if 'MS' in legal else 'STOP'
        record.update(control_raw_output=raw, control_error=err,
                      control_call={k: out.get(k) for k in CALL_KEYS if k in out} if out else None,
                      parsed_action=action, parse_failure=why, fallback_used=action is None,
                      fallback_action=fallback if action is None else None)
        requested = action or fallback
    record['decision_ns'] = time.perf_counter_ns() - t0
    res = resolve(requested, memory_available=memory_count > 0, skill_available=bool(skills))
    forced = STATE_POLICIES.get(policy)
    if forced is not None:                       # raw-memory component only; the selector's RS choice is kept
        mem = forced and memory_count > 0
        res.update(memory=mem, memory_forced=forced,
                   arm='MS_RS' if mem and res['support'] else 'MS' if mem else 'RS' if res['support'] else 'STOP')
    record.update(res, controller_action=requested)
    return record


# ------------------------------------------------------------------ agent
def system_prompt(situation, template='v1'):
    """Shared by every arm: WP2 base prompt + source identity contract + the historical J06 resource note
    (+ the ONE common v2 guidance, identical for every compared method)."""
    if template not in GENERATOR_TEMPLATES:
        raise ValueError('unknown generator template')
    base = WP2.system_prompt(situation) + '\n\n' + RESOURCE_NOTES.strip()
    return base + '\n\n' + GENERATOR_GUIDANCE_V2 if template == 'v2' else base


def compose(query, packed, skill, *, situation, recent=(), view='U0', state_text=None, template='v1'):
    if view not in VIEWS:
        raise ValueError('unknown evidence view')
    header = STATE_HEADER_V2 if template == 'v2' else STATE_HEADER
    parts = [header + '\n' + state_text] if state_text is not None else []
    if packed is not None:
        units = list(packed.units)
        parts.append(R.render(units, 'raw') if view == 'U0' else
                     B.rule_view(units, query=query, plus=view == 'U1+')[0])
    if skill is not None:
        parts.append(SKILL_HEADER + '\n' + skill['reading_text'])
    parts.append('Current request from the user:\n' + query)
    return [dict(role='system', content=system_prompt(situation, template)), *recent,
            dict(role='user', content='\n\n'.join(parts))]


class CompanionAgent:
    def __init__(self, history, generator, memory, *, skills=None, available_skill_ids=None, policy='visible_rule',
                 recent_turns=2, view='U0', control=None, cutoff_coordinate=None, self_select=None, state_text=None,
                 state_sha256=None, template='v1'):
        self.history, self.generator, self.memory, self.skills = history, generator, memory, skills
        self.state_text, self.state_sha256 = state_text, state_sha256   # rendered valid_state (state arms only)
        if (policy in STATE_POLICIES) != (state_text is not None):
            raise ValueError('a user state is given to exactly the state arms')
        self.available = list(available_skill_ids if available_skill_ids is not None else
                              (skills.records if skills else []))
        if template not in GENERATOR_TEMPLATES:
            raise ValueError('unknown generator template')
        self.policy, self.recent, self.view, self.template = policy, recent_turns, view, template
        self.control, self.self_select = control, self_select
        self.cutoff_coordinate = cutoff_coordinate      # the task's own legal cutoff coordinate (telemetry only)

    def step(self, query, *, task_id=None):
        h = self.history
        t_start = time.perf_counter_ns()
        state_text = self.state_text
        state_seen = (dict(snapshot_sha256=self.state_sha256, rendered_sha256=text_hash(state_text),
                           rendered=state_text, chars=len(state_text)) if state_text is not None else None)
        t_state = time.perf_counter_ns()
        recent = h.recent(self.recent)
        n_live = len(h.turns)
        visible_live = max(n_live - (self.recent or 0), 0)      # recent turns are already in the prompt
        memory_count = (len(h.base.units) if h.base is not None else 0) + visible_live   # stored legal messages
        skills =self.skills.catalog([s for s in self.available if s in self.skills.records]) if self.skills else []
        decision = need_decision(self.policy, query, recent=recent, memory_count=memory_count, skills=skills,
                                 control=self.control, self_select=self.self_select,
                                 state_text=state_text, template=self.template)
        t_dec = time.perf_counter_ns()
        packed, mstats = None, None
        if decision['memory']:                                  # STOP never builds a store or embeds anything
            packed, mstats = self.memory.read(h.store(visible_live), query)
        t_mem = time.perf_counter_ns()
        if self.skills:
            skill, srec = self.skills.for_action(decision['support'], self.available)
        else:
            skill, srec = None, (dict(requested=True, delivered=False, reason='no skill library')
                                 if decision['support'] else None)
        msgs = compose(query, packed, skill, situation=h.situation, recent=recent, view=self.view, state_text=state_text,
                       template=self.template)
        t_cmp = time.perf_counter_ns()
        out = self.generator(msgs)
        t_gen = time.perf_counter_ns()
        reply = out['text']
        u = h.add('user', query)
        a = h.add('assistant', reply, generator=out.get('g_id'), request_sha256=out.get('request_sha256'))
        t_write = time.perf_counter_ns()
        reload = (reload_check(h.path, owner_id=h.owner_id, base=h.base, expect_head=h.head(), new_turns=[u, a],
                               source_family=h.source_family, live_id=h.live_id) if h.path else None)
        t_reload = time.perf_counter_ns()
        t_end = t_reload
        cut = h.offset + visible_live
        ttft = out.get('first_token_latency_ns')
        trace = dict(version=COMPANION_VERSION, view=self.view, generator_template=self.template, decision=decision, state=state_seen,
                     memory_ids=[x.unit_id for x in packed.units] if packed else [],
                     memory_hashes=[x.original_text_sha256 for x in packed.units] if packed else [],
                     evidence_tokens=packed.tokens if packed else 0, memory_stats=mstats,
                     skill=srec, skill_id=skill['skill_id'] if skill else None, messages_sha256=digest(msgs),
                     recent_messages=len(recent), user_turn=u['turn_sha256'], assistant_turn=a['turn_sha256'],
                     history_head=h.head(), reload=reload, generator_call={k: out.get(k) for k in CALL_KEYS if k in out},
                     timing_ns=dict(state_render=t_state - t_start, decision=t_dec - t_state, memory=t_mem - t_dec,
                                    skill_and_compose=t_cmp - t_mem, generation_wall=t_gen - t_cmp,
                                    write=t_write - t_gen, reload=t_reload - t_write,
                                    to_reply=t_gen - t_start, terminal_total=t_end - t_start,
                                    first_visible=(t_cmp - t_start) + ttft if ttft is not None else None))
        if task_id is not None:
            ev = lambda name, component, **kw: dict(task_id=task_id, event=name, component=component, **kw)
            events = [ev('need_understood', 'PM1', decision={k: decision[k] for k in (
                'policy', 'requested', 'arm', 'memory', 'support', 'dropped') if k in decision})]
            if state_seen is not None:
                events.append(ev('state_read', 'STATE', snapshot_sha256=state_seen['snapshot_sha256'],
                                 rendered_sha256=state_seen['rendered_sha256'], to_selector=True, to_generator=True))
            if decision['policy'] in SELF_SELECT:
                events.append(ev('control_decision', 'PM1', parsed_action=decision['parsed_action'],
                                 parse_failure=decision['parse_failure'], fallback_used=decision['fallback_used'],
                                 control_call=decision['control_call']))
            if packed is not None and packed.units:
                coord = self.cutoff_coordinate if self.cutoff_coordinate is not None and not n_live else cut
                events.append(ev('history_read', 'MS', owner=h.owner_id, cutoff=coord, message_cutoff=cut,
                                 source_ids=[x.unit_id for x in packed.units],
                                 source_hashes=[x.original_text_sha256 for x in packed.units],
                                 live_records_read=[x.unit_id for x in packed.units if x.order >= h.offset]))
            if skill is not None:
                events.append(ev('skill_read', 'RS', skill_id=skill['skill_id'],
                                 applicability_basis=srec['applicability_basis']))
            events.append(ev('reply_emitted', 'Generator', reply_sha256=text_hash(reply), g_id=out.get('g_id'),
                             request_sha256=out.get('request_sha256')))
            events.append(ev('history_appended', 'writer', reply_sha256=a['text_sha256'], history_head=h.head()))
            if reload is not None:
                events.append(ev('history_reloaded', 'writer', **{k: reload[k] for k in (
                    'file_sha256', 'turns', 'head', 'new_records')}))
                # emitted only after a real reload: the next turn reads exactly this verified file
                events.append(ev('followup_ready', 'PM2', history_head=reload['head'], verified_by='history_reloaded'))
            trace['events'] = events
        return dict(reply=reply, trace=trace, messages=msgs)


def run_episode(agent, user_turns, *, task_ids=None):
    """Scripted multi-turn episode -> per-turn records (the agent's history object advances in place)."""
    out = []
    for i, q in enumerate(user_turns):
        r = agent.step(q, task_id=task_ids[i] if task_ids else None)
        out.append(dict(turn=i, user=q, **{k: v for k, v in r.items() if k != 'messages'}))
    return out
