"""Slow semantic state for the live NAC agent (B2, 12-10): dialogue + feedback -> semantic state -> persistence/update
-> restart/reload -> retrieval/rendering -> behaviour.

Two sources of slow claims, never mixed for one record:
  write-time   offline annotation of STORED records (semantic.annotate_messages: no current request, cannot see the
               future), cached per record (unit id + text hash) by SlowStateCache. Mode decides who annotates:
                 none     raw baseline: no slow claims at all (request-time host rule state only)
                 teacher  verified teacher notes (diagnostic ceiling, NOT deployable); records without a teacher note
                          stay unannotated
                 model    the deployed annotator (any generate callable, kind='annotate') -- deployable
  runtime      claims the L2 plan call extracted during a turn. After write-back, claims bound to NOW are re-bound to
               the stored user-turn record (same words, now a past report); a turn-scoped claim expires to 'historical';
               a bound runtime FEEDBACK becomes a 'reaction' claim on the user record that reacts to the previous
               assistant turn. Runtime FEEDBACK itself stays NOW-only. A record that has write-time claims uses
               those (two readings of the same words are not a change of mind), except a runtime constraint /
               reaction the write-time reading has no claim of that kind for.
Annotation runs OFFLINE (consolidate(), after a session or between sessions); a turn never waits for it, so L1 keeps
one final generation. Offline calls, tokens and wall time are logged separately from turn latency.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..data.contracts import digest
from ..memory import reader as R
from . import contracts as C
from . import feedback as FB
from . import semantic as SEM
from . import state as S

SLOW_VERSION = 'nac-slow-state-v1'
SLOW_MODES = ('none', 'teacher', 'model')
WINDOW = 16                 # records per annotation call (write-time training views: p50 13, p90 21 records)
ANNOTATE_MAX_NEW_TOKENS = 640
GUARDED = ('constraint', 'reaction')      # never lost to a write-time reading that has no claim of that kind


def _ws(s):
    return ' '.join(str(s).split())


def _is_now(c):
    return any(r.get('kind') == 'current_request' for r in c.get('relations', []))


# ------------------------------------------------------------------ runtime claims after write-back
def rebind_turn_claims(claims, user_unit):
    """Claims of one finished turn -> claims bound to stored records. NOW-bound claims move to the stored user-turn
    record (the user's own words; 'explicit' becomes 'report'); turn-scoped ones expire to 'historical'. Claims that
    are neither bound to a record nor to NOW are dropped (nothing to quote later). Returns (claims, counts)."""
    out, n = [], dict(rebound_now=0, turn_scope_expired=0, dropped_unbound=0, kept_bound=0)
    for c in claims:
        if _is_now(c):
            c = dict(c, source_ids=[user_unit.unit_id], report_order=user_unit.order,
                     assertion_kind='report' if c['assertion_kind'] == 'explicit' else c['assertion_kind'],
                     relations=[r for r in c['relations'] if r.get('kind') != 'current_request']
                     + [dict(kind='written_from_turn')])
            if c.get('span'):
                c['span'] = dict(c['span'], text_sha256=user_unit.original_text_sha256)
            n['rebound_now'] += 1
        elif not c.get('source_ids'):
            n['dropped_unbound'] += 1
            continue
        else:
            n['kept_bound'] += 1
        if c['scope'] == 'turn' and c['validity'] in ('active', 'local_exception'):
            c = dict(c, validity='historical', relations=list(c['relations']) + [dict(kind='scope_expired')])
            n['turn_scope_expired'] += 1
        out.append(c)
    return out, n


def reaction_from_feedback(fb, user_unit, target_unit):
    """A bound runtime FEEDBACK (cites NOW) -> reaction claim on the stored user record, reacting to the assistant
    turn just before it. Unknown kinds and FEEDBACK without a target stay out (counted by the caller)."""
    if fb.get('bind') != 'bound' or fb.get('source_ids') != ['NOW'] or fb.get('kind') not in FB.KIND_TO_EFFECT \
            or fb['kind'] == 'unknown' or target_unit is None:
        return None
    effect = FB.KIND_TO_EFFECT[fb['kind']]
    return dict(claim_id='r1', subject='user', attribute=f"reaction: {effect} (to the supporter's earlier help)",
                value=_ws(user_unit.original_text)[:200], assertion_kind='report', source_ids=[user_unit.unit_id],
                report_order=user_unit.order, scope='topic', validity='active',
                relations=[dict(kind='reacts_to', targets=[target_unit.unit_id], feedback=fb['kind']),
                           dict(kind='written_from_turn')],
                kind='reaction')


# ------------------------------------------------------------------ write-time annotation (offline)
def records_text(units):
    """The exact write-time view the annotator was trained on (semantic_rows semantic_write)."""
    units = sorted(units, key=lambda u: u.order)
    labels = {u.unit_id: f'H{i + 1}' for i, u in enumerate(units)}
    txt = R.RAW_HEADER + '\n' + '\n'.join(
        f"[{labels[u.unit_id]}] (message {u.order}; said by: {u.speaker_label}) {_ws(u.original_text)}" for u in units)
    return txt, labels


class SlowState:
    """Write-time slow state of one owner: cache + mode + offline cost log, persisted as JSON next to the history."""

    def __init__(self, owner_id, mode, *, annotator=None, annotator_id=None, path=None, window=WINDOW,
                 max_new_tokens=ANNOTATE_MAX_NEW_TOKENS):
        if mode not in SLOW_MODES:
            raise ValueError('slow-state mode')
        self.owner_id, self.mode, self.annotator = owner_id, mode, annotator
        aid = annotator_id or (getattr(annotator, 'g_id', None) if annotator is not None else None) or mode
        self.cache = SEM.SlowStateCache(owner_id, aid)
        self.path = Path(path) if path else None
        self.window, self.max_new_tokens = window, max_new_tokens
        self.offline = []                      # one row per annotation call (never part of a turn's latency)
        if self.path and self.path.exists():
            self._load()

    # ---- persistence
    @classmethod
    def open(cls, path, owner_id, mode):
        """Read-only view of a persisted slow state (annotator id taken from the file; hash verified)."""
        d = json.loads(Path(path).read_text())
        return cls(owner_id, mode, annotator_id=d['cache']['annotator_id'], path=path)

    def to_dict(self):
        return dict(version=SLOW_VERSION, mode=self.mode, cache=self.cache.to_dict(), offline=self.offline)

    def save(self):
        if not self.path:
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + '.tmp')
        tmp.write_text(json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False))
        os.replace(tmp, self.path)
        return self.sha()

    def _load(self):
        d = json.loads(self.path.read_text())
        if d.get('version') != SLOW_VERSION or d.get('mode') != self.mode:
            raise C.ContractError('slow-state file version/mode differs from this agent')
        cache = SEM.SlowStateCache.from_dict(d['cache'])          # verifies the cache hash
        if cache.owner_id != self.owner_id or cache.annotator_id != self.cache.annotator_id:
            raise C.ContractError('slow-state file belongs to another owner/annotator')
        self.cache, self.offline = cache, list(d.get('offline', []))

    def sha(self):
        return digest(self.cache.by_unit)

    # ---- teacher notes (diagnostic ceiling)
    def put_teacher(self, units, claims_by_unit):
        if self.mode != 'teacher':
            raise ValueError('teacher notes only in teacher mode')
        for u in units:
            if u.unit_id in claims_by_unit:
                self.cache.put(u, claims_by_unit[u.unit_id])

    # ---- model annotation (offline)
    def consolidate(self, units):
        """Annotate stored records that have no (current-hash) write-time entry, in windows. Returns the cost rows of
        this pass. Teacher / none modes never call a model here."""
        rows = []
        if self.mode != 'model':
            return rows
        if self.annotator is None:
            raise ValueError('model-mode consolidation needs an annotator (a read-only open() cannot annotate)')
        todo = set(self.cache.missing(units))
        pending = [u for u in sorted(units, key=lambda x: x.order) if u.unit_id in todo]
        for i in range(0, len(pending), self.window):
            batch = pending[i:i + self.window]
            text, labels = records_text(batch)
            msgs = SEM.annotate_messages(text)
            t0 = time.perf_counter_ns()
            res = self.annotator(msgs, kind='annotate', max_new_tokens=self.max_new_tokens)
            wall = time.perf_counter_ns() - t0
            claims, rc = SEM.claims_from_annotation(res.get('text') or '', labels, batch,
                                                    model_id=res.get('g_id') or 'unknown',
                                                    finish_reason=res.get('finish_reason'))
            if rc['parser_status'] == 'fallback_raw':
                claims = []                    # unusable output: records stay annotated-empty, counted
            self.cache.add_batch(batch, claims)
            rows.append(dict(units=len(batch), claims=len(claims), parser_status=rc['parser_status'],
                             issues=rc.get('issues', []), dropped_unbound=rc.get('dropped_unbound', 0),
                             input_tokens=res.get('input_tokens'), output_tokens=res.get('output_tokens'),
                             generation_ns=res.get('generation_ns'),
                             host_wall_ns=res['host_wall_ns'] if 'host_wall_ns' in res else wall,   # None = replayed
                             finish_reason=res.get('finish_reason'), messages_sha256=digest(msgs),
                             request_sha256=res.get('request_sha256'), mock=bool(res.get('mock'))))
        self.offline.extend(rows)
        self.save()
        return rows

    # ---- read
    def claims(self, units):
        return [] if self.mode == 'none' else self.cache.claims(units)

    def annotated_ids(self, units):
        if self.mode == 'none':
            return set()
        miss = set(self.cache.missing(units))
        return {u.unit_id for u in units if u.unit_id not in miss}

    def offline_cost(self):
        rows = self.offline
        return dict(calls=len(rows), units=sum(r['units'] for r in rows),
                    input_tokens=sum(r['input_tokens'] or 0 for r in rows),
                    output_tokens=sum(r['output_tokens'] or 0 for r in rows),
                    generation_ms=round(sum(r['generation_ns'] or 0 for r in rows) / 1e6, 3),
                    host_wall_ms=round(sum(r['host_wall_ns'] or 0 for r in rows) / 1e6, 3))


def cache_path(root, owner_id, mode):
    safe = ''.join(ch if ch.isalnum() or ch in '-_.' else '_' for ch in owner_id)
    return Path(root) / f'{safe}.{mode}.slow.json'


def slow_claims(slow, statelog_claims, units, *, version='v2'):
    """Cached claims a turn may read: write-time claims of annotated records first, then runtime claims of records
    without a write-time entry. Control claims (revoke/forget) are always kept, and so is a runtime constraint /
    reaction whose record has no write-time claim of that kind. -> (claims, provenance counts)."""
    wt = slow.claims(units) if slow is not None else []
    done = slow.annotated_ids(units) if slow is not None else set()
    if slow is not None and slow.mode == 'none':
        return [], dict(write_time=0, runtime=0, runtime_shadowed=0, mode='none')
    kinds_of = {}
    for c in wt:
        for sid in c['source_ids']:
            kinds_of.setdefault(sid, set()).add(c.get('kind') or S.claim_kind(c['attribute']))
    rt, shadow, kept_guard = [], 0, 0
    for c in statelog_claims:
        ctl = any(r.get('kind') == 'revokes' for r in c.get('relations', []))
        if not ctl and c.get('source_ids') and set(c['source_ids']) <= done:
            k = c.get('kind') or S.claim_kind(c['attribute'])
            if k in GUARDED and not any(k in kinds_of.get(sid, ()) for sid in c['source_ids']):
                kept_guard += 1               # a stated limit / reaction the write-time view missed is not dropped
            else:
                shadow += 1
                continue
        rt.append(c)
    merged, _ = S.update(wt, rt, version=version) if wt else (rt, [])
    return merged, dict(write_time=len(wt), runtime=len(rt), runtime_shadowed=shadow, runtime_kept_guarded=kept_guard,
                        mode=slow.mode if slow is not None else 'runtime_only')


# ------------------------------------------------------------------ v13 reactions (NAC v1.2 integration, F04)
REACTION_KINDS = ('accept', 'reject', 'report_result')      # correct / update revise facts (CLAIM + REL), not reactions


def _overlap(a, b):
    wa, wb = set(_ws(a).lower().split()), set(_ws(b).lower().split())
    return len(wa & wb) / max(1, min(len(wa), len(wb)))


def reaction_v13(fb, user_unit, actions=()):
    """a3 FEEDBACK (reaction bound to NOW) -> reaction claim aimed at the object reacted to, or None.
    target = an earlier reply: the ONE logged action of that reply whose content the quoted part overlaps (or the
    reply's only action when nothing is quoted) -> status 'action', object = that action; several or none -> status
    'reply' (the reply, not every suggestion in it); target unknown / unbound -> 'unidentified'. A thank-you or a
    refusal is never spread over all earlier help."""
    if fb.get('kind') not in REACTION_KINDS or fb.get('source_ids') != ['NOW'] or fb.get('bind') not in ('bound', 'bound_record'):
        return None
    t = fb.get('target') or {}
    status, targets, obj, pick = 'unidentified', [], None, []
    if t.get('status') in ('bound', 'bound_record'):
        status, targets = 'reply', [t['unit_id']]
        acts = [a for a in actions if a.get('reply_unit_id') == t['unit_id']]
        if t.get('quote'):
            scored = [(a, _overlap(a.get('content') or '', t['quote'])) for a in acts]
            pick = [a for a, s in scored if s >= 0.5]
        elif len(acts) == 1:
            pick = acts
        if len(pick) == 1:
            status, targets, obj = 'action', [pick[0]['action_id']], pick[0].get('content')
    effect = FB.KIND_TO_EFFECT.get(fb['kind'], 'reaction')
    return dict(claim_id='r1', subject='user', attribute=f'reaction: {effect}', value=_ws(user_unit.original_text)[:200],
                assertion_kind='report', source_ids=[user_unit.unit_id], report_order=user_unit.order, scope='topic',
                validity='active', kind='reaction', order_basis='native', source_role='current_user',
                relations=[dict(kind='reacts_to', targets=targets, feedback=fb['kind'], target_status=status, object=obj,
                                target_role=t.get('source_role')),
                           dict(kind='written_from_turn')])
