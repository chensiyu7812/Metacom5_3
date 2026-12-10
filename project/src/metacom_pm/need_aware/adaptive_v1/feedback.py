"""Historical feedback relations (instruction 8d777ae4, 2.3).

Runtime FEEDBACK stays NOW-only (state.EXTRACT_FORMAT). What the user said ABOUT EARLIER HELP inside stored history is a
separate object: a typed relation between a user record and the supporter block it answers, built from
  * the teacher's quote-verified FEEDBACK line (kind + exact user words, label H#),
  * the record structure (who spoke, order: the supporter block since the user's previous turn = the help reacted to),
  * the teacher's verified claims bound to the SAME user record (what was tried / the result / a stated limit / a plan),
  * later records (is the reaction still in force: a later opposite reaction or a reported result changes it).
Nothing is recovered by pattern matching alone; every field cites records, and `verify_relation` re-checks them.
A relation constrains the reply (e.g. do not re-offer declined help); it is not a reward and not a strategy label.
"""
from __future__ import annotations

from ..data.contracts import digest
from . import contracts as C

RELATION_VERSION = 'nac-history-feedback-v1'
KIND_TO_EFFECT = {
    'reject': 'declined',
    'accept': 'agreed_not_done',
    'correct': 'corrected',
    'update': 'updated',
    'report_result': 'reported_result',
    'unknown': 'unclear',
}
STILL = ('in_force', 'superseded_by_later_reaction', 'followed_by_result', 'unknown')
CONTENT_KINDS = ('tried', 'result', 'constraint', 'plan', 'preference', 'change', 'situation', 'feeling', 'goal',
                 'event', 'relation')


def _ws(s):
    return ' '.join(str(s).split())


def supporter_block(records, i):
    """The supporter turns the user is answering: the latest run of supporter records before record i, skipping the
    user's own immediately preceding messages (one user turn split over several records)."""
    j = i - 1
    while j >= 0 and records[j].speaker == 'user':
        j -= 1
    out = []
    while j >= 0 and records[j].speaker != 'user':
        out.append(records[j]); j -= 1
    return list(reversed(out))


def build_relation(fb, records, claims, *, case_id, task_id=None, group_id=None):
    """fb: dict(kind, label, quote) from a verified teacher FEEDBACK line with an H# source.
    records: list[semantic.Rec] in order. claims: the teacher's verified claims (semantic.verify(...)['claims']).
    -> relation dict (not yet verified) or None if the source is not a user record."""
    labels = [r.label for r in records]
    if fb['label'] not in labels:
        return None
    i = labels.index(fb['label'])
    src = records[i]
    if src.speaker != 'user':
        return None
    block = supporter_block(records, i)
    same = [c for c in claims if c['label'] == fb['label'] and c['kind'] in CONTENT_KINDS]
    content = dict(
        tried=[c['value'] for c in same if c['kind'] == 'tried'],
        result=[c['value'] for c in same if c['kind'] == 'result'],
        limits=[c['value'] for c in same if c['kind'] == 'constraint'],
        plans=[c['value'] for c in same if c['kind'] == 'plan'],
        corrections=[f"{c['attribute']}: {c['value']}" for c in same if c['kind'] in ('change', 'situation', 'preference',
                                                                                   'goal', 'relation')
                     and fb['kind'] in ('correct', 'update')],
        stance=[f"{c['attribute']}: {c['value']}" for c in same if c['kind'] in ('preference', 'feeling')
                and fb['kind'] in ('accept', 'reject')])
    scopes = sorted({c['scope'] for c in same if c['scope'] != 'unknown'})
    later = [r for r in records[i + 1:] if r.speaker == 'user']
    rel = dict(
        version=RELATION_VERSION, case_id=case_id, task_id=task_id, group_id=group_id,
        kind=fb['kind'] if fb['kind'] in C.FEEDBACK else 'unknown', effect=KIND_TO_EFFECT.get(fb['kind'], 'unclear'),
        source=dict(label=src.label, unit_id=src.unit_id, order=src.order, quote=_ws(fb['quote'])),
        target=dict(labels=[r.label for r in block], unit_ids=[r.unit_id for r in block],
                    resolution='supporter_block_since_previous_user_turn' if block else 'none_user_initiated'),
        content=content, scope=scopes[0] if len(scopes) == 1 else ('mixed' if scopes else 'unknown'),
        later_user_records=len(later), still=None, reply_constraint=None)
    return rel


def resolve_still(rels):
    """Within one case: a later reaction to an overlapping supporter block with a different effect supersedes; an
    accepted help followed by a later reported result is 'followed_by_result'. Otherwise in force (as of the last
    stored record -- the NOW request may still change it, which request-time FEEDBACK handles)."""
    rels = sorted(rels, key=lambda r: r['source']['order'])
    for a_i, a in enumerate(rels):
        a['still'] = 'in_force' if a['kind'] != 'unknown' else 'unknown'
        for b in rels[a_i + 1:]:
            if b['kind'] == 'report_result' and a['kind'] == 'accept':
                a['still'] = 'followed_by_result'
            elif set(a['target']['unit_ids']) & set(b['target']['unit_ids']) and b['effect'] != a['effect'] \
                    and b['kind'] in ('accept', 'reject', 'correct', 'update'):
                a['still'] = 'superseded_by_later_reaction'
        a['reply_constraint'] = reply_constraint(a)
    return rels


def reply_constraint(rel):
    """How a still-valid relation should shape the next reply (short natural language, local labels only)."""
    if rel['still'] not in ('in_force', 'followed_by_result'):
        return None
    t = '/'.join(rel['target']['labels']) or 'earlier'
    s = rel['source']['label']
    return {
        'reject': f'At {s} the user declined the help offered at {t}: do not offer it again unless they bring it up.',
        'accept': (f'At {s} the user agreed to try the help from {t}; they later reported what happened -- build on that.'
                   if rel['still'] == 'followed_by_result' else
                   f'At {s} the user agreed to try the help from {t}; it is not done unless they report it.'),
        'correct': f'At {s} the user corrected something said at {t}: use the corrected version.',
        'update': f'At {s} the user updated what they had said: use the update.',
        'report_result': f'At {s} the user reported what happened after trying something: build on that result.',
    }.get(rel['kind'])


def verify_relation(rel, records):
    """-> list of problems (empty = valid). Re-checks every field against the records."""
    p = []
    by = {r.label: r for r in records}
    src = by.get(rel['source']['label'])
    if src is None or src.unit_id != rel['source']['unit_id']:
        p.append('source_not_a_record')
    elif src.speaker != 'user':
        p.append('source_not_user')
    elif _ws(rel['source']['quote']) not in _ws(src.text) or len(rel['source']['quote'].split()) < 2:
        p.append('quote_not_in_source')
    if rel['kind'] not in C.FEEDBACK:
        p.append('kind_enum')
    for lab, uid in zip(rel['target']['labels'], rel['target']['unit_ids']):
        t = by.get(lab)
        if t is None or t.unit_id != uid:
            p.append('target_not_a_record')
        elif t.speaker == 'user':
            p.append('target_is_user')
        elif src is not None and t.order >= src.order:
            p.append('target_not_before_source')
    if rel['kind'] in ('accept', 'reject') and not rel['target']['labels']:
        p.append('accept_reject_without_offered_help')
    if rel['kind'] == 'report_result' and not (rel['content']['result'] or rel['content']['tried']):
        p.append('report_result_without_bound_result_claim')
    if rel['still'] not in STILL:
        p.append('still_enum')
    return p


def as_claim(rel, claim_id):
    """A verified, still-valid relation as a write-time state claim (kind 'reaction'), bound to the user record only.
    The Generator sees it through render_state as a short line; ids never reach the prompt."""
    what = (rel['content']['plans'] or rel['content']['result'] or rel['content']['tried'] or rel['content']['limits']
            or rel['content']['corrections'] or rel['content']['stance'] or [rel['source']['quote']])[0]
    return dict(claim_id=claim_id, subject='user', attribute=f"reaction: {rel['effect']} (to the supporter's earlier help)",
                value=_ws(what)[:200], assertion_kind='report', source_ids=[rel['source']['unit_id']],
                report_order=rel['source']['order'], scope='topic', validity='active',
                relations=[dict(kind='reacts_to', targets=rel['target']['unit_ids'], feedback=rel['kind'])],
                quote=rel['source']['quote'], kind='reaction')


EFFECT_WORDS = dict(declined='declined', agreed_not_done='agreed to try (not done)', corrected='corrected',
                    updated='updated', reported_result='reported a result')


def annotate_line(rel, label_of):
    """The write-time ANNOTATE target line for a usable relation (same CLAIM grammar, kind 'reaction')."""
    c = as_claim(rel, 'x')
    lab = label_of.get(rel['source']['unit_id'])
    if lab is None:
        return None
    return (f"CLAIM: user | reaction: {EFFECT_WORDS.get(rel['effect'], rel['effect'])} | {c['value']} | report | topic | "
            f"active | {lab} \"{rel['source']['quote']}\"")


def relation_id(rel):
    return 'hfb-' + digest(dict(c=rel['case_id'], s=rel['source'], k=rel['kind']))[:16]
