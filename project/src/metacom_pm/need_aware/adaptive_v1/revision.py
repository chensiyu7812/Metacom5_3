"""Evidence-conditioned semantic relation + versioned local revision (NAC v1.2 B3, version nac-revision-r1).

Split of responsibility (MODULE_CONTRACT):
  model (Assessment)  judges the RELATION r between a new observation-bound proposition and an old one;
  host (Memory)       validates source / subject / epistemic status / permission and EXECUTES the revision;
                      it never invents a relation and never lets an unsupported judgment overwrite a fact.
State v1/v2 (state.update) are untouched and stay the baseline; this is a new version on the same claim dicts.

Relations (finite; pilot-revisable):
  same_or_refine   same proposition, new adds detail / restates          -> old kept, new linked 'refines'
  correction       the user says the earlier value was wrong              -> old 'superseded' (corrected_by)
  temporal_change  it was true, now it changed                           -> old 'historical' (changed_to)
  local_exception  narrower scope / time window; base still holds        -> both kept, new 'local_exception'
  coexist          both hold (multi-valued / different occasion)          -> both kept
  retract          the user withdraws a request or a permission           -> old 'withdrawn' (request) / 'revoked' (permission)
  unresolved       conflict the evidence does not decide                  -> both kept, 'conflicts_with'
  unrelated        different subject / event / proposition                -> no link (prevents wrong merges)

Host guards (each refusal is logged with a reason, the judgment is downgraded, never silently applied):
  G1 the new claim must be bound to visible evidence (source_ids or the current request)
  G2 different subjects never revise each other (a third party never overrides the user)
  G3 inferred / unknown new claims cannot correct / change / retract an explicit or reported old claim -> unresolved
  G4 a local exception must be narrower than persistent (turn / session / time window) else -> unresolved;
     it never rewrites the base and never becomes persistent
  G5 retract needs the user's own bound words; retracting a request does not create a persistent preference
  G6 an 'unknown' value is never a negation: it cannot supersede a value -> unresolved
  G7 correction / temporal_change need the new statement to be reported after every old one it revises
"""
from __future__ import annotations

from . import state as S

REVISION_VERSION = 'nac-revision-r1'
RELATIONS = ('same_or_refine', 'correction', 'temporal_change', 'local_exception', 'coexist', 'retract', 'unresolved',
             'unrelated')
REVISING = ('correction', 'temporal_change', 'retract')
NARROW_SCOPES = ('turn', 'session', 'window', 'topic')


def _subj(c):
    return S._ws(c.get('subject') or '').lower()


def _bound(c):
    return bool(c.get('source_ids')) or any(r.get('kind') == 'current_request' for r in c.get('relations', []))


def _is_unknown(c):
    return S._ws(str(c.get('value') or '')).lower() in ('', 'unknown', 'unclear', 'not known') or c.get('assertion_kind') == 'unknown'


def _later(new, old):
    now = any(r.get('kind') == 'current_request' for r in new.get('relations', []))
    old_now = any(r.get('kind') == 'current_request' for r in old.get('relations', []))
    if now:
        return not old_now
    a, b = new.get('report_order'), old.get('report_order')
    return a is not None and b is not None and a > b


def guard(old, new, rel):
    """-> (relation actually executed, reason or None). Pure; no mutation."""
    if rel not in RELATIONS:
        return 'unresolved', 'unknown relation label'
    if rel == 'unrelated':
        return rel, None
    if not _bound(new):
        return 'unresolved', 'G1 new claim not bound to visible evidence'
    if _subj(old) and _subj(new) and _subj(old) != _subj(new):
        return 'unrelated', 'G2 different subjects never revise each other'
    if rel in REVISING + ('same_or_refine',) and _is_unknown(new):
        return 'unresolved', 'G6 unknown is not a negation and cannot revise a value'
    if rel in REVISING and new.get('assertion_kind') in ('inferred', 'unknown') and \
            old.get('assertion_kind') in ('explicit', 'report'):
        return 'unresolved', 'G3 an inference cannot revise an explicit or reported claim'
    if rel == 'local_exception' and new.get('scope') not in NARROW_SCOPES:
        return 'unresolved', 'G4 local exception needs a narrower scope than persistent'
    if rel == 'retract' and not (new.get('assertion_kind') == 'explicit' and _subj(new) in S.SELF):
        return 'unresolved', 'G5 retraction needs the user own bound words'
    if rel in ('correction', 'temporal_change') and not _later(new, old):
        return 'unresolved', 'G7 revision must be reported after the revised claim'
    return rel, None


def revise(old_claims, new_claims, judgments):
    """old_claims: current claim dicts (state v2 shape); new_claims: claims parsed from the new observation;
    judgments: [{'new': i, 'old': claim_id, 'relation': r, 'p': confidence?}] from the relation model (Assessment).
    -> (merged claims, log). Deterministic given inputs (replayable from StateLog). Unjudged new claims are ADDED
    without touching old ones (no relation is assumed)."""
    merged = [dict(c, relations=list(c.get('relations', []))) for c in old_claims]
    by_id = {c['claim_id']: c for c in merged}
    log = []
    n0 = len(merged)
    news = []
    for i, c in enumerate(new_claims):
        c = dict(c, relations=list(c.get('relations', [])), claim_id=c.get('claim_id') or f's{n0 + i + 1}')
        news.append(c)
    for j in judgments:
        new, old = news[j['new']], by_id.get(j['old'])
        if old is None:
            log.append(dict(op='refused', new=new['claim_id'], old=j['old'], reason='unknown old claim id'))
            continue
        rel, why = guard(old, new, j['relation'])
        entry = dict(op=rel, new=new['claim_id'], old=old['claim_id'], judged=j['relation'], version=REVISION_VERSION)
        if why:
            entry['downgraded'] = why
        if rel == 'same_or_refine':
            new['relations'].append(dict(kind='refines', claim=old['claim_id']))
        elif rel == 'correction':
            old['validity'] = 'superseded'
            old['relations'].append(dict(kind='corrected_by', claim=new['claim_id']))
        elif rel == 'temporal_change':
            old['validity'] = 'historical'
            old['relations'].append(dict(kind='changed_to', claim=new['claim_id']))
        elif rel == 'local_exception':
            new['validity'] = 'local_exception'
            new['relations'].append(dict(kind='exception_to', claims=[old['claim_id']]))
        elif rel == 'retract':
            kind = S.claim_kind(old.get('attribute', '')) or ''
            old['validity'] = 'revoked' if 'permission' in (old.get('attribute') or '').lower() else 'withdrawn'
            old['relations'].append(dict(kind='retracted_by', claim=new['claim_id'], old_kind=kind))
        elif rel == 'unresolved':
            new['validity'] = 'unresolved' if new.get('validity') in (None, 'active') else new['validity']
            new['relations'].append(dict(kind='conflicts_with', claims=[old['claim_id']]))
            old['relations'].append(dict(kind='conflict_pending', claim=new['claim_id']))
        elif rel == 'coexist':
            new['relations'].append(dict(kind='coexists_with', claim=old['claim_id']))
        log.append(entry)
    merged.extend(news)
    return merged, log


def rule_relation(old, new):
    """Baseline relation judgment from the existing v2 operator's cues (subject + topic + scope + keyword cues).
    Kept only as the rule baseline the learned / prompted relation model is compared against."""
    if _subj(old) != _subj(new) or S._key2(old)[1] != S._key2(new)[1]:
        return 'unrelated'
    if S._ws(old['value']).lower() == S._ws(new['value']).lower():
        return 'same_or_refine'
    if new.get('validity') == 'local_exception' or new.get('scope') == 'turn':
        return 'local_exception'
    ev, _ = S.update_evidence(new)
    if ev == 'correction':
        return 'correction'
    if ev == 'change':
        return 'temporal_change'
    if (new.get('kind') or S.claim_kind(new['attribute'])) in S.COEXIST_KINDS:
        return 'coexist'
    return 'unresolved'
