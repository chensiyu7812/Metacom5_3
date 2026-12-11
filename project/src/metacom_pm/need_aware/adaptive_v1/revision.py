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


# ------------------------------------------------------------------ r2 (NAC v1.2 integration, F01 / F06), r1 above unchanged
# What r2 adds (each guard is a host check of identity / source / order / permission -- never of meaning):
#   order   claims compare on the HOST's native message order only; an unknown order (a3 alias, legacy negative
#           recent order) is not comparable -> a correction / change that depends on it stays unresolved (G7u)
#   G8      two claims that carry DIFFERENT event identities (event_ref, from the host or an annotation) are different
#           occasions: a revising judgment between them becomes coexist. Different source messages alone prove nothing
#           (two messages can describe one event), so without event_ref the relation model decides -- no host guarantee
#   G9      a statement about the user that the user did not say (supporter / other source) never revises a user claim
#   G10     a destructive judgment (correction / temporal_change / retract) below the confidence threshold -> unresolved
#   G11     retract applies to requests, plans, preferences, permissions and constraints; a fact is corrected, not
#           retracted -> unresolved
# Destructive operations are RECOVERABLE: the old claim keeps its prior validity in a 'revised' relation with a
# revision id; undo() restores it. Output claims validate as nac-state-v13 ('withdrawn' and 'window' are legal).
REVISION_VERSION_R2 = 'nac-revision-r2.2'   # r2.2: G11 -- the user may take back their OWN earlier statement
# (validity 'withdrawn' = endorsement withdrawn, provenance kept, the opposite is never asserted); a fact said by anyone
# else is still corrected, not retracted. r2.1:   # r2.1: G12 -- an unknown subject is neither the same nor a different
                                            # subject: only unrelated / unresolved / coexist pass, others -> unresolved
UNKNOWN_SUBJECTS = ('', 'unknown', 'unspecified', 'not known')
REVISION_VERSIONS_R2 = ('nac-revision-r2', 'nac-revision-r2.1', REVISION_VERSION_R2)   # a log replays with the version it recorded
TAU = 0.5
RETRACTABLE = ('goal', 'plan', 'preference', 'constraint', 'interaction', 'need')
REQUEST_WORDS = ('request', 'asked', 'ask', 'wants', 'want', 'permission', 'consent', 'allowed', 'plan', 'prefer')


def order_of(c):
    """-> ('now', None) | ('native', int) | ('unknown', None). Legacy a1 recent turns used negative orders: unknown."""
    if any(r.get('kind') == 'current_request' for r in c.get('relations', [])):
        return 'now', None
    o = c.get('report_order')
    if c.get('order_basis') == 'unknown' or o is None or (type(o) is int and o < 0):
        return 'unknown', None
    return 'native', o


def later_r2(new, old):
    """True / False / None (not comparable)."""
    bn, on = order_of(new)
    bo, oo = order_of(old)
    if bn == 'now':
        return bo != 'now'
    if bo == 'now':
        return False
    if bn == 'unknown' or bo == 'unknown':
        return None
    return on > oo


def _kind(c):
    return c.get('kind') or S.claim_kind(c.get('attribute', '')) or ''


def _user_said(c):
    if any(r.get('kind') == 'current_request' for r in c.get('relations', [])):
        return True
    role = c.get('source_role')
    return role == 'current_user' if role else c.get('assertion_kind') in ('explicit', 'report')


def guard_r2(old, new, rel, p=None, tau=TAU, version=REVISION_VERSION_R2):
    if rel not in RELATIONS:
        return 'unresolved', 'unknown relation label'
    if rel == 'unrelated':
        return rel, None
    if not _bound(new):
        return 'unresolved', 'G1 new claim not bound to visible evidence'
    if version != 'nac-revision-r2' and (_subj(old) in UNKNOWN_SUBJECTS or _subj(new) in UNKNOWN_SUBJECTS):
        if rel in ('unresolved', 'coexist'):
            return rel, None
        return 'unresolved', 'G12 subject identity not established: an unknown subject is never assumed the same'
    if _subj(old) and _subj(new) and _subj(old) != _subj(new):
        return 'unrelated', 'G2 different subjects never revise each other'
    if rel in REVISING + ('same_or_refine',) and _is_unknown(new):
        return 'unresolved', 'G6 unknown is not a negation and cannot revise a value'
    if rel in REVISING:
        e_old, e_new = old.get('event_ref'), new.get('event_ref')
        if e_old and e_new and e_old != e_new:
            return 'coexist', 'G8 claims bound to different event identities are different occasions'
        if new.get('assertion_kind') in ('inferred', 'unknown') and old.get('assertion_kind') in ('explicit', 'report'):
            return 'unresolved', 'G3 an inference cannot revise an explicit or reported claim'
        if _subj(new) in S.SELF and not _user_said(new):
            return 'unresolved', 'G9 a statement the user did not make cannot revise a user claim'
        if p is not None and p < tau:
            return 'unresolved', 'G10 destructive revision below the confidence threshold'
    if rel == 'local_exception' and new.get('scope') not in NARROW_SCOPES:
        return 'unresolved', 'G4 local exception needs a narrower scope than persistent'
    if rel == 'retract':
        if not (new.get('assertion_kind') in ('explicit', 'report') and _subj(new) in S.SELF and _user_said(new)):
            return 'unresolved', 'G5 retraction needs the user own bound words'
        attr = (old.get('attribute') or '').lower()
        if _kind(old) not in RETRACTABLE and not any(w in attr for w in REQUEST_WORDS):
            own = _subj(old) in S.SELF and _user_said(old)
            if version in ('nac-revision-r2', 'nac-revision-r2.1') or not own:
                return 'unresolved', 'G11 a fact is corrected, not retracted (only the user own statement can be taken back)'
    if rel in ('correction', 'temporal_change'):
        later = later_r2(new, old)
        if later is None:
            return 'unresolved', 'G7u order not comparable (unknown order is kept unknown)'
        if not later:
            return 'unresolved', 'G7 revision must be reported after the revised claim'
    return rel, None


def _v13(c):
    """Legacy claim dict -> v13 fields (order basis made explicit; negative legacy orders become unknown)."""
    c = dict(c, relations=list(c.get('relations', [])))
    b, o = order_of(c)
    if b == 'unknown':
        c['report_order'], c['order_basis'] = None, 'unknown'
    else:
        c.setdefault('order_basis', 'native')
    return c


def revise_r2(old_claims, new_claims, judgments, *, tau=TAU, delivered_ids=None, version=REVISION_VERSION_R2):
    """r2 revision -> (merged, log). Unjudged new claims are added; no relation is assumed. Deterministic."""
    from . import contracts as CT
    merged = [_v13(c) for c in old_claims]
    by_id = {c['claim_id']: c for c in merged}
    log, news = [], []
    used = set(by_id)
    for i, c in enumerate(new_claims):
        c = _v13(c)
        cid = c.get('claim_id')
        if not cid or cid in used:
            k = len(merged) + i + 1
            while f's{k}' in used:
                k += 1
            cid = f's{k}'
        used.add(cid)
        news.append(dict(c, claim_id=cid))
    for j in judgments:
        new, old = news[j['new']], by_id.get(j['old'])
        if old is None:
            log.append(dict(op='refused', new=new['claim_id'], old=j['old'], reason='unknown old claim id'))
            continue
        if version not in REVISION_VERSIONS_R2:
            raise ValueError('unknown revision version %r' % version)
        rel, why = guard_r2(old, new, j['relation'], j.get('p'), tau, version)
        rid = digest_ids(new['claim_id'], old['claim_id'], rel)
        entry = dict(op=rel, new=new['claim_id'], old=old['claim_id'], judged=j['relation'], p=j.get('p'),
                     revision_id=rid, version=version)
        if why:
            entry['downgraded'] = why
        mark = lambda op, after: old['relations'].append(dict(kind='revised', op=op, revision_id=rid, by=new['claim_id'],
                                                              prior_validity=old['validity'], after=after))
        if rel == 'same_or_refine':
            new['relations'].append(dict(kind='refines', claim=old['claim_id']))
        elif rel == 'correction':
            mark('correction', 'superseded'); old['validity'] = 'superseded'
            old['relations'].append(dict(kind='corrected_by', claim=new['claim_id']))
        elif rel == 'temporal_change':
            mark('temporal_change', 'historical'); old['validity'] = 'historical'
            old['relations'].append(dict(kind='changed_to', claim=new['claim_id']))
        elif rel == 'local_exception':
            new['validity'] = 'local_exception'
            new['relations'].append(dict(kind='exception_to', claims=[old['claim_id']]))
        elif rel == 'retract':
            after = 'revoked' if 'permission' in (old.get('attribute') or '').lower() else 'withdrawn'
            mark('retract', after); old['validity'] = after
            old['relations'].append(dict(kind='retracted_by', claim=new['claim_id'], old_kind=_kind(old)))
        elif rel == 'unresolved':
            if new.get('validity') in (None, 'active'):
                new['validity'] = 'unresolved'
            new['relations'].append(dict(kind='conflicts_with', claims=[old['claim_id']]))
            old['relations'].append(dict(kind='conflict_pending', claim=new['claim_id']))
        elif rel == 'coexist':
            new['relations'].append(dict(kind='coexists_with', claim=old['claim_id']))
        log.append(entry)
    merged.extend(news)
    for c in merged:
        CT.validate_claim(c, delivered_ids, schema=CT.STATE_SCHEMA_V13)
    return merged, log


def digest_ids(*xs):
    import hashlib
    return 'rv-' + hashlib.sha256('|'.join(map(str, xs)).encode()).hexdigest()[:16]


def undo(claims, revision_id):
    """Restore the claim a destructive revision changed (prior validity); the revising claim itself stays."""
    out, hit = [], 0
    for c in claims:
        c = dict(c, relations=list(c.get('relations', [])))
        marks = [r for r in c['relations'] if r.get('kind') == 'revised' and r.get('revision_id') == revision_id]
        if marks:
            m = marks[-1]
            c['validity'] = m['prior_validity']
            c['relations'] = [r for r in c['relations'] if r is not m and not (
                r.get('kind') in ('corrected_by', 'changed_to', 'retracted_by') and r.get('claim') == m['by'])]
            c['relations'].append(dict(kind='revision_undone', revision_id=revision_id))
            hit += 1
        out.append(c)
    if not hit:
        raise ValueError('no claim carries revision ' + revision_id)
    return out
