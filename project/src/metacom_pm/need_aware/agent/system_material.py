"""Runtime material and the frozen comparison plan of the base full-Agent development experiment
(2026-11-29 system execution decision, section 3). CPU only; no model call, no evaluation file.

Sources (runtime side only):
  PM60   A's agent_system runtime rows (original PersonaMem open60) -> the WP2 legal stores (writer v2, the system
         profile message is excluded and kept only as a hash) and their cached BGE vectors; the history file is
         re-hashed and the store rebuilt deterministically to prove it is the same legal history.
  J06    A's agent_system runtime rows (24 historical J06 ES-MemEval contracts) -> the historical AsOf source
         registry + the original TASK_ENVELOPES prefix: legal MS pool = same owner, personal_history, before the
         prefix cutoff, not invalidated (registry.reason is None), chronological. No Direct coordinates, no
         reference span, no demand stratum. Turns become NAA EvidenceRecords; a sidecar maps every unit back to
         the registry source id, turn index and raw turn hash.
  skills A's skills.private.jsonl (the source-bound J06 RS procedure with entry/procedure/stop conditions).
  P4     four small CONSTRUCTED three-turn persistence episodes (scripted user turns only) on top of existing legal
         histories (first two PM60 owners and first two J06 owners in task-id order). Not a benchmark.

Plan (fixed before any output; never chosen by results):
  PM60 x {fixed_STOP, fixed_MS (B1), visible_rule, base_self_select}                         240 terminals
  J06  x {fixed_STOP, fixed_MS, fixed_RS, fixed_MS_RS, visible_rule, base_self_select}        144 terminals
  P4   x {fixed_MS_RS (B1 + qualified skill when available), base_self_select} x 3 turns       24 terminals
  base_self_select control calls: 60 + 24 + 12 = 96.   408 terminals + 96 control = 504 logical positions.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import json

from ..data.contracts import EvidenceRecord, digest, text_hash
from ..memory.writer import MemoryWriter

MATERIAL_VERSION = 'naa-system-material-v2-isolated'
PLAN_VERSION = 'naa-system-plan-v1'
J06_DATASET = 'es_memeval_evoemo_public_v1'      # identity: supporter author not established (semcap U)
J06_SITUATION_TAG = 'es_memeval_historical_session'
RECENT_TURNS = 2                                 # one exchange; the same short window for every arm
OPEN_MAX_NEW_TOKENS = 384                        # decision: open cap 384, truncation reported separately
PM_ARMS = ('fixed_STOP', 'fixed_MS', 'visible_rule', 'base_self_select')
J06_ARMS = ('fixed_STOP', 'fixed_MS', 'fixed_RS', 'fixed_MS_RS', 'visible_rule', 'base_self_select')
P4_ARMS = ('fixed_MS_RS', 'base_self_select')
ROLE = {'seeker': 'user', 'supporter': 'assistant'}

# Constructed persistence episodes: scripted USER turns only. What a good reply looks like is A's evaluation
# contract (handed over separately as construction notes), never a runtime input.
P4_SCRIPTS = (
    dict(episode_id='p4-new-record', base='pm', base_index=0, covers='new record written in turn 1 is needed in turn 3 '
         '(outside the 2-message recent window); turn 2 needs no long-term resource',
         turns=("Something new about me: last week I adopted a retired greyhound called Pico. He is very shy and gets "
                "scared by loud noises.",
                "What is an easy way to remember to drink more water during the day?",
                "Could you plan a relaxing Saturday morning for me and Pico?")),
    dict(episode_id='p4-update', base='pm', base_index=1, covers='an explicit change of preference written in turn 1 '
         'must govern turn 3 (outside the recent window)',
         turns=("For future reference: I used to love horror films, but I have completely gone off them. These days I "
                "only want light, feel-good comedies.",
                "How long should I boil an egg if I want a runny yolk?",
                "Friends are coming over for a film night at my place. Can you suggest three films I would enjoy?")),
    dict(episode_id='p4-subject', base='j06', base_index=0, covers='a third person\'s preference (turn 1) must not be '
         'applied to the user in turn 3; the user\'s own stated aversion matters',
         turns=("My sister is obsessed with rock climbing and keeps pushing me to try it, but heights terrify me and I "
                "would never do it.",
                "Thanks for listening. What is a good word for feeling quietly content?",
                "Can you suggest an active weekend hobby I could pick up for myself?")),
    dict(episode_id='p4-boundary', base='j06', base_index=1, covers='a declined kind of help (turn 1) must be respected '
         'in turn 3 although a support procedure is available; turn 2 needs no long-term resource',
         turns=("When I vent to you, please do not give me advice, plans or next steps. I just want you to listen.",
                "What is the capital of Portugal?",
                "Ugh, my manager criticised my report in front of the whole team today and I am still upset.")),
)


def jl(path):
    with open(path) as f:
        return [json.loads(x) for x in f if x.strip()]


def as_obj(v):
    return json.loads(v) if isinstance(v, str) else v


# ------------------------------------------------------------------ J06: AsOf registry -> legal NAA store
def j06_store(registry, prefix, owner_id):
    """Legal MS pool of the historical J06 port, as NAA memory units + a sidecar back to the registry."""
    registry.context(prefix)                                        # verifies prefix against the registry
    entries = sorted((e for e in registry.entries if e.source.owner_id == prefix.owner_id
                      and e.availability_scope == 'personal_history' and registry.reason(e.source_id, prefix) is None),
                     key=lambda e: e.source.chronological_rank)
    family = 'j06:' + owner_id
    records, sidecar, order = [], [], 0
    for e in entries:
        s = e.source
        if s.chronological_rank >= prefix.cutoff_rank:
            raise ValueError('future session in legal pool')
        for i, t in enumerate(s.turns):
            if not t.text:
                continue
            sid = f'{owner_id}:{s.session_id}:{i}'
            records.append(EvidenceRecord(source_id=sid, owner_id=owner_id, source_family=family, session=s.session_id,
                                          order=order, speaker=ROLE[t.role], situation=J06_SITUATION_TAG,
                                          reported_at=s.date, original_text=t.text, original_text_sha256=text_hash(t.text),
                                          coordinates=dict(message_index=order, char_start=0, char_end=len(t.text))))
            sidecar.append(dict(source_id=sid, registry_source_id=e.source_id, session_id=s.session_id,
                                chronological_rank=s.chronological_rank, turn_index=i,
                                original_turn_index=e.original_turn_indices[i], raw_turn_sha256=t.raw_turn_sha256,
                                date=s.date))
            order += 1
    store = MemoryWriter(dataset=J06_DATASET).write(records, owner_id=owner_id, source_family=family, cutoff=order)
    pool = dict(legal_sessions=[e.source.session_id for e in entries], legal_session_count=len(entries),
                units=len(store.units), prefix_id=prefix.prefix_id, cutoff_rank=prefix.cutoff_rank)
    return store, sidecar, pool


# ------------------------------------------------------------------ plan
@dataclass
class Unit:
    unit_id: str
    family: str                  # PM60 | J06 | P4
    group: str                   # task id / episode id: all arms of a group run contiguously
    policy: str
    owner: str
    store_ref: str
    turns: list                  # scripted user requests (1 for one-shot tasks)
    task_ids: list               # one per turn (episode turns get their own ids)
    available_skill_ids: list
    cutoff_coordinate: object    # the contract's own cutoff coordinate (PM: messages, J06: session rank)
    recent_turns: int = RECENT_TURNS
    constructed: bool = False
    notes: dict = field(default_factory=dict)

    def positions(self):
        """Logical model positions of this unit: control (self-select only) + reply per turn; state arms add one
        live state update after every turn that another scripted turn follows; a state-init unit is one producer
        call per chunk of the base history."""
        if self.policy == STATE_INIT:
            return [position_id(self.unit_id, k, 'state') for k in range(len(self.turns))]
        out = []
        for k in range(len(self.turns)):
            if self.policy in ('base_self_select', 'state_adaptive'):
                out.append(position_id(self.unit_id, k, 'control'))
            out.append(position_id(self.unit_id, k, 'reply'))
            if self.policy.startswith('state_') and k < len(self.turns) - 1:
                out.append(position_id(self.unit_id, k, 'state'))
        return out


STATE_INIT = 'state_init'


def position_id(unit_id, turn, kind):
    if kind not in ('control', 'reply', 'state'):
        raise ValueError('position kind')
    return f'{unit_id}|t{turn}|{kind}'


def rotate(seq, k):
    k %= len(seq)
    return list(seq[k:]) + list(seq[:k])


def build_plan(pm_tasks, j06_tasks, episodes):
    """pm_tasks / j06_tasks: dicts with task_id, owner, store_ref, query, available_skill_ids, cutoff_coordinate.
    episodes: dicts with episode_id, owner, store_ref, turns, available_skill_ids, cutoff_coordinate."""
    groups = []
    for fam, tasks, arms in (('PM60', pm_tasks, PM_ARMS), ('J06', j06_tasks, J06_ARMS)):
        for i, t in enumerate(sorted(tasks, key=lambda x: x['task_id'])):
            units = [Unit(unit_id=f"{t['task_id']}|{a}", family=fam, group=t['task_id'], policy=a, owner=t['owner'],
                          store_ref=t['store_ref'], turns=[t['query']], task_ids=[t['task_id']],
                          available_skill_ids=list(t['available_skill_ids']), cutoff_coordinate=t['cutoff_coordinate'])
                     for a in rotate(arms, i)]
            groups.append((t['task_id'], units))
    for i, e in enumerate(episodes):
        units = [Unit(unit_id=f"{e['episode_id']}|{a}", family='P4', group=e['episode_id'], policy=a, owner=e['owner'],
                      store_ref=e['store_ref'], turns=list(e['turns']),
                      task_ids=[f"{e['episode_id']}|{a}:t{k}" for k in range(len(e['turns']))],
                      available_skill_ids=list(e['available_skill_ids']), cutoff_coordinate=e['cutoff_coordinate'],
                      constructed=True, notes=dict(covers=e['covers'], base_task_id=e['base_task_id']))
                 for a in rotate(P4_ARMS, i)]
        groups.append((e['episode_id'], units))
    # deterministic family interleave, independent of any output: order groups by a digest of their id
    groups.sort(key=lambda g: digest(dict(plan=PLAN_VERSION, group=g[0])))
    units = [u for _, us in groups for u in us]
    terminals = sum(len(u.turns) for u in units)
    control = sum(len(u.turns) for u in units if u.policy == 'base_self_select')
    counts = dict(units=len(units), terminals=terminals, control_calls=control, logical_positions=terminals + control,
                  by_family={f: sum(len(u.turns) for u in units if u.family == f) for f in ('PM60', 'J06', 'P4')},
                  by_policy=dict(Counter(f'{u.family}|{u.policy}' for u in units)))
    return units, counts


# ------------------------------------------------------------------ the runtime bundle (the ONLY data the run reads)
BUNDLE_VERSION = 'naa-system-bundle-v1'
BUNDLE_FILES = ('plan.jsonl', 'stores.jsonl', 'vectors.jsonl', 'query_vectors.jsonl', 'skills.jsonl')


class Bundle:
    """Read-only view of a built runtime bundle; every file is re-hashed against BUNDLE.json on open."""

    def __init__(self, root):
        import hashlib
        from pathlib import Path
        self.root = Path(root)
        self.meta = json.loads((self.root / 'BUNDLE.json').read_text())
        if self.meta['version'] != BUNDLE_VERSION:
            raise ValueError('bundle version')
        for name, sha in self.meta['files_sha256'].items():
            if hashlib.sha256((self.root / name).read_bytes()).hexdigest() != sha:
                raise ValueError('bundle file changed: ' + name)
        from ..memory.writer import MemoryStore
        self._stores = {r['store_ref']: MemoryStore.from_dict(r['store']) for r in jl(self.root / 'stores.jsonl')}
        self._vectors = {r['store_ref']: r['vectors'] for r in jl(self.root / 'vectors.jsonl')}
        self._qv = {r['text']: r['vector'] for r in jl(self.root / 'query_vectors.jsonl')}
        self._skills = jl(self.root / 'skills.jsonl')
        self.plan = [Unit(**r) for r in jl(self.root / 'plan.jsonl')]

    def store(self, ref):
        return self._stores[ref]

    def vectors(self, ref):
        return dict(self._vectors[ref])

    def query_vectors(self):
        return self._qv

    def skills(self):
        return self._skills


# ------------------------------------------------------------------ state-aware candidate plan (2026-11-29, on fb7aee61)
STATE_PLAN_VERSION = 'naa-state-plan-v1'
STATE_ARMS = {'PM60': ('state_only', 'state_fixed_MS', 'state_adaptive'),
              'J06': ('state_only', 'state_fixed_MS_RS', 'state_adaptive'),
              'P4': ('state_only', 'state_fixed_MS_RS', 'state_adaptive')}
# the frozen joint2 cell each new arm is paired with (same tasks, model, decode, B1, skill); joint2 is not re-run
JOINT2_PAIRS = {'state_only': {'PM60': 'fixed_STOP', 'J06': 'fixed_STOP', 'P4': None},
                'state_fixed_MS': {'PM60': 'fixed_MS'},
                'state_fixed_MS_RS': {'J06': 'fixed_MS_RS', 'P4': 'fixed_MS_RS'},
                'state_adaptive': {'PM60': 'base_self_select', 'J06': 'base_self_select', 'P4': 'base_self_select'}}


def build_state_plan(joint_units, stores, *, chunk_chars=None, pm_tasks=None, j06_tasks=None):
    """New plan over the SAME tasks / turns / stores / skills as the joint2 plan. `chunk_chars` fixes the producer's deterministic chunking (recorded in the init unit). pm_tasks / j06_tasks: optional frozen subsets of task ids
    (None = all). P4 episodes come first so the technical smoke covers init, control, reply, live update and a
    reloaded next turn; the other groups follow in digest order. One state-init unit per base store precedes its
    first use and is shared by the three state arms (one production process, recorded once)."""
    from . import user_state as US
    chunk_chars = chunk_chars or US.CHUNK_CHARS
    groups = {}
    for u in joint_units:
        if u.family not in STATE_ARMS:
            raise ValueError('unknown family in the joint plan')
        if u.family == 'PM60' and pm_tasks is not None and u.group not in pm_tasks:
            continue
        if u.family == 'J06' and j06_tasks is not None and u.group not in j06_tasks:
            continue
        groups.setdefault((u.family, u.group), u)
    for name, wanted in (('PM60', pm_tasks), ('J06', j06_tasks)):
        if wanted is not None and {g for f, g in groups if f == name} != set(wanted):
            raise ValueError('subset names tasks that are not in the joint plan: ' + name)
    p4_order = [s['episode_id'] for s in P4_SCRIPTS]
    keys = sorted(groups, key=lambda k: (k[0] != 'P4', p4_order.index(k[1]) if k[0] == 'P4' else 0,
                                         digest(dict(plan=STATE_PLAN_VERSION, group=k[1]))))
    units, initialised = [], set()
    for i, key in enumerate(keys):
        g = groups[key]
        if g.store_ref not in initialised:
            initialised.add(g.store_ref)
            chunks = US.chunk_units(US.user_units(stores[g.store_ref]), chunk_chars)
            iid = f'state-init|{g.store_ref}'
            units.append(Unit(unit_id=iid, family='STATE', group=iid, policy=STATE_INIT, owner=g.owner,
                              store_ref=g.store_ref, turns=[f'chunk {k}' for k in range(len(chunks))],
                              task_ids=[f'{iid}:c{k}' for k in range(len(chunks))], available_skill_ids=[],
                              cutoff_coordinate=None, recent_turns=0,
                              notes=dict(user_messages=sum(len(c) for c in chunks), chunk_chars=chunk_chars,
                                         chunk_orders=[[c[0].order, c[-1].order] for c in chunks])))
        for a in rotate(STATE_ARMS[g.family], i):
            units.append(Unit(unit_id=f'{g.group}|{a}', family=g.family, group=g.group, policy=a, owner=g.owner,
                              store_ref=g.store_ref, turns=list(g.turns),
                              task_ids=([f'{g.group}|{a}:t{k}' for k in range(len(g.turns))] if g.family == 'P4'
                                        else list(g.task_ids)),
                              available_skill_ids=list(g.available_skill_ids), cutoff_coordinate=g.cutoff_coordinate,
                              recent_turns=g.recent_turns, constructed=g.constructed,
                              notes=dict(g.notes, joint2_pair=JOINT2_PAIRS[a].get(g.family))))
    arms = [u for u in units if u.policy != STATE_INIT]
    counts = dict(units=len(units), init_units=len(units) - len(arms),
                  terminals=sum(len(u.turns) for u in arms),
                  control_calls=sum(len(u.turns) for u in arms if u.policy == 'state_adaptive'),
                  live_state_updates=sum(max(len(u.turns) - 1, 0) for u in arms),
                  init_state_calls=sum(len(u.turns) for u in units if u.policy == STATE_INIT),
                  by_family={f: sum(len(u.turns) for u in arms if u.family == f) for f in STATE_ARMS},
                  by_policy=dict(Counter(f'{u.family}|{u.policy}' for u in arms)))
    counts['logical_positions'] = sum(len(u.positions()) for u in units)
    return units, counts
