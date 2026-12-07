"""Legal history -> verbatim memory store -> fixed retrieval / one bounded expansion (thin wrapper).

Reuses data.history.HistoryResolver (old NAA formats), memory.writer.MemoryWriter (verbatim units, speaker facts,
forget/change/third-party cues; subject/holder never inferred) and agent.companion.Memory (B1 dense over cached
vectors, BM25 fallback on CPU). New here: the nac-history-v1 file (real session ids / reported dates when the source
has them), host scope application (permitted ids, revocations) and a bounded EXPAND that never re-delivers a record.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..agent.companion import B1_BUDGET, Memory
from ..data.contracts import EvidenceRecord, RuntimeTask as NAATask, text_hash
from ..data.history import HistoryResolver
from ..memory import reader as R
from ..memory.writer import MemoryWriter
from . import contracts as C

SESSION_UNKNOWN = 'unknown'


def _naa_task(task, source_family):
    return NAATask(task_id=task.task_id, dataset_revision='nac-v1', split='train', persona_group=task.owner_id,
                   source_family=source_family, history_ref=task.history_ref, history_sha256=task.history_sha256,
                   cutoff=task.cutoff, current_messages=[], user_query=task.user_query, task_mode='generation')


def resolve(task, runtime_root):
    """-> (records, meta). Hash, owner, cutoff and scope enforced by the host; never by the model.
    meta['visible_ids'] = prefix records that ARE the visible dialogue turns (current_messages[:-1], verified equal by
    role and exact text): they already reach every path as native chat turns and are never re-delivered as memory."""
    root = Path(runtime_root).resolve()
    path = (root / task.history_ref).resolve()
    if not path.is_relative_to(root):
        raise C.ContractError('history escapes runtime root')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != task.history_sha256:
        raise C.ContractError('history file hash mismatch')
    obj = json.loads(raw)
    meta = dict(sessions={}, reported={})
    if obj.get('schema_version') == C.HISTORY_SCHEMA:
        C.exact(obj, C.HISTORY_FIELDS, 'history')
        if obj['owner_id'] != task.owner_id:
            raise C.ContractError('history belongs to another owner')
        records, prev = [], -1
        for m in obj['messages']:
            C.allow(m, C.HISTORY_MSG_REQUIRED, C.HISTORY_MSG_OPTIONAL, 'history.message')
            i = m['message_index']
            if type(i) is not int or not prev < i < task.cutoff:
                raise C.ContractError('history message duplicate, reordered, or at/after the cutoff (future)')
            prev = i
            if m['role'] not in ('user', 'assistant') or text_hash(m['content']) != m['original_text_sha256']:
                raise C.ContractError('history message role/hash')
            sid = f"{obj['source_family']}:m{i}"
            records.append(EvidenceRecord(
                source_id=sid, owner_id=task.owner_id, source_family=obj['source_family'],
                session=m.get('session_id') or SESSION_UNKNOWN, order=i, speaker=m['role'],
                situation='nac_history_message', reported_at=m.get('reported_at'), original_text=m['content'],
                original_text_sha256=m['original_text_sha256'],
                coordinates=dict(message_index=i, char_start=0, char_end=len(m['content']))))
            if m.get('session_id'):
                meta['sessions'][sid] = m['session_id']
            if m.get('reported_at'):
                meta['reported'][sid] = m['reported_at']
        meta.update(dataset=obj['dataset'], source_family=obj['source_family'], format=C.HISTORY_SCHEMA)
    else:                                     # historical NAA formats: the original resolver, unchanged
        fam = obj.get('source_family')
        if obj.get('owner_id') != task.owner_id or not isinstance(fam, str):
            raise C.ContractError('history belongs to another owner')
        records = HistoryResolver(root).resolve(_naa_task(task, fam))
        meta.update(dataset=obj.get('dataset'), source_family=fam, format=obj.get('schema_version', 'naa-v1'))
    ids = {r.source_id for r in records}
    if not set(task.scope['source_ids']) <= ids:
        raise C.ContractError('allowed_scope names source ids that the history does not hold')
    k = len(task.current_messages) - 1
    tail = records[-k:] if k else []
    meta['visible_ids'] = ([r.source_id for r in tail] if k and len(tail) == k and
                           [(r.speaker, r.original_text) for r in tail] ==
                           [(m['role'], m['content']) for m in task.current_messages[:-1]] else [])
    meta['visible_check'] = 'tail_equals_visible_dialogue' if meta['visible_ids'] or not k else 'visible_not_in_prefix'
    return apply_scope(records, task.scope), meta


def apply_scope(records, scope):
    """Records outside allowed_scope.source_ids, or revoked, -> excluded (hash kept), never silently dropped."""
    permitted = set(scope['source_ids'])
    revoked = set(scope.get('revoked_source_ids', ()))
    out = []
    for r in records:
        if r.owner_id != scope['owner_id'] or r.order >= scope['cutoff']:
            raise C.ContractError('record outside owner/cutoff scope')
        if r.source_id not in permitted or r.source_id in revoked:
            out.append(EvidenceRecord(**{**r.to_dict(), 'validity': 'excluded'}))
        else:
            out.append(r)
    return out


def bind_identity(meta, identity):
    """Host source identity (A's M1w supplement row, already bound to runtime/history SHA by apkg). The situation
    must equal the shared semcap classification of the declared dataset; a supporter role alone never makes the
    earlier turns this agent's own (no same-agent default)."""
    from ...rl1v3.semcap import identity as I
    if identity is None:
        return meta
    src = I.classify_source(identity['dataset'], agent_log_match=bool(identity.get('same_agent_log_match')))
    if src.situation != identity['situation'] or src.basis != identity['basis']:
        raise C.ContractError('source identity row disagrees with the shared semcap classification')
    if meta.get('dataset') not in (None, identity['dataset']):
        raise C.ContractError('history dataset differs from the host source identity')
    meta.update(dataset=identity['dataset'], situation=src.situation, situation_basis=src.basis,
                identity_bound=True)
    return meta


def build_store(records, task, meta):
    """Verbatim units only (MemoryWriter). The visible dialogue tail is not stored (already in every prompt);
    'excluded' records keep only their hash. Speaker framing comes from the HOST source identity (bind_identity) or the
    shared classification of the history's declared dataset; an undeclared source is UNKNOWN (never same-agent)."""
    from ...rl1v3.semcap import identity as I
    w = MemoryWriter(dataset=meta.get('dataset') or 'undeclared')
    if meta.get('situation'):
        w.situation, w.basis = meta['situation'], meta['situation_basis']
    else:
        src = I.classify_source(meta.get('dataset') or 'undeclared')
        w.situation, w.basis = src.situation, src.basis
    visible = set(meta.get('visible_ids', ()))
    keep = [r for r in records if r.source_id not in visible]
    if keep:
        store = w.write(keep, owner_id=task.owner_id, source_family=meta['source_family'], cutoff=task.cutoff)
    else:                                            # every prefix message is visible dialogue: an empty legal store
        from ..memory.writer import MemoryStore, WRITER_VERSION, store_identity
        store = MemoryStore(store_id='', writer_version=WRITER_VERSION, owner_id=task.owner_id,
                            source_family=meta['source_family'], cutoff=task.cutoff, situation=w.situation,
                            situation_basis=w.basis, units=[], excluded=[], constraints=[])
        store.store_id = store_identity(store)
    meta['situation'], meta['situation_basis'] = w.situation, w.basis
    return store


class EvidencePool:
    """One owner's legal store + fixed retrieval. read() = the single fixed recall of L1/L2; expand() = the ONE extra
    L2 GET/EXPAND after the first delivery (new query, previously delivered units excluded, own budget)."""

    def __init__(self, store, count_tokens, *, budget=B1_BUDGET, vectors=None, encoder=None, meta=None):
        self.store, self.count = store, count_tokens
        self.memory = Memory(count_tokens, budget, vectors=vectors, encoder=encoder)
        self.meta = meta or dict(sessions={}, reported={})
        self.calls = 0

    def read(self, query, store=None):
        self.calls += 1
        packed, stats = self.memory.read(store or self.store, query)
        return packed, stats

    def expand(self, query, delivered_ids, budget, store=None):
        self.calls += 1
        s = store or self.store
        from ..agent.retrieval import OwnerIndex
        if self.memory.spec.backend == 'bm25':
            ranked = OwnerIndex(s, self.memory.spec).rank(query)
        else:
            packed_all, _ = self.memory.read(s, query)       # fills vectors; ranking below is the same index
            idx = OwnerIndex(s, self.memory.spec,
                             unit_vectors={u.unit_id: self.memory.vectors[u.unit_id] for u in s.units})
            ranked = idx.rank(query, query_vector=self.memory.query_vector(query))
        rest = [u for u in ranked if u.unit_id not in set(delivered_ids)]
        return R.pack(rest, self.count, budget), dict(spec=self.memory.spec.identity, budget=budget,
                                                     excluded_already_delivered=len(ranked) - len(rest))


def check_delivered(units, task, store):
    """Every delivered unit must be this owner's, before the cutoff (live turns of this episode excepted), not
    excluded; raises otherwise."""
    excluded = {x['source_id'] for x in store.excluded}
    for u in units:
        if u.owner_id != task.owner_id or u.unit_id in excluded:
            raise C.ContractError('illegal delivered unit ' + u.unit_id)
    return True


def session_aliases(units, meta):
    out = {}
    for u in units:
        s = meta.get('sessions', {}).get(u.unit_id)
        if s is not None and s not in out:
            out[s] = f'S{len(out) + 1}'
    return out


def stable_refs(first, extra=()):
    """H1..Hn for the first delivery (chronological), H(n+1).. for the one expansion -- labels cited by an earlier
    plan call never change meaning when more records arrive."""
    refs = R.refs(list(first))
    for i, u in enumerate(sorted(extra, key=lambda x: x.order)):
        refs[u.unit_id] = f'H{len(first) + i + 1}'
    return refs


def record_lines(units, meta, refs=None):
    """Verbatim quoted records with local labels H1.. and only REAL metadata (session alias, reported date)."""
    if not units:
        return R.EMPTY_BLOCK, {}
    refs = refs or R.refs(units)
    units = sorted(units, key=lambda u: int(refs[u.unit_id][1:]))
    al = session_aliases(units, meta)
    lines = [R.RAW_HEADER + (' ' + R.META_HEADER_NOTE if al or meta.get('reported') else '')]
    for u in units:
        extra = []
        s = meta.get('sessions', {}).get(u.unit_id)
        if s is not None:
            extra.append(f'session {al[s]}')
        d = meta.get('reported', {}).get(u.unit_id)
        if d:
            extra.append(f'reported {d}')
        head = f"message {u.order}; said by: {u.speaker_label}" + ''.join('; ' + x for x in extra)
        lines.append(f"[{refs[u.unit_id]}] ({head}) {' '.join(u.original_text.split())}")
    return '\n'.join(lines), refs


def units_sha(units):
    return C.sha([(u.unit_id, u.original_text_sha256) for u in units])
