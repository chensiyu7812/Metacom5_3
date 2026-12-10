"""Semantic-understanding supervision and its runtime interface (P1, researcher ccf673b0).

What the runtime actually does with semantic state (no new request-time model call by default):
  * request-time state  = the EXTRACT_FORMAT lines (state.py). Produced today by the L2 pre-call 1 (state + plan in
    one call) and by the stand-alone extract call (render.extract_messages); parsed by state.parse_extraction, merged by
    state.update, rendered by state.render_state into the Generator's "Notes for this request".
  * write-time slow state = ANNOTATE_FORMAT claim lines produced OFF the request path over stored / imported records
    (never sees the current request -> no future information), cached per record (SlowStateCache, keyed by record
    hash + annotator identity) and handed to L1/L2 as ctx.cached_claims. agent.Turn renders only cached claims whose
    sources were delivered or are visible turns (visible_claims), so the notes never carry undelivered facts.
Training targets are the same line formats, built from teacher lines that passed `verify` (exact quote binding to a
visible record, speaker legality, enums, caps). The frozen fit norm may guide the teacher but never enters a target.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..data.contracts import digest, text_hash
from . import contracts as C
from . import state as S

SEMANTIC_VERSION = 'nac-semantic-v1'
ANNOTATOR_VERSION = 'nac-annotate-lines-v2'      # v2 (12-10): + reaction kind (history feedback relations)
KINDS = ('goal', 'situation', 'relation', 'event', 'plan', 'tried', 'result', 'constraint', 'preference', 'feeling',
         'change', 'reaction')
SKILL_FIT = ('fits', 'not_now', 'unsure')
METHOD_NEED = ('needed', 'not_needed', 'unsure')
VALIDITY_IN = ('active', 'historical', 'local_exception', 'unresolved')
FAST = ('GOAL', 'NEED', 'READINESS', 'SITUATION', 'AFFECT')
MIN_QUOTE_WORDS = 2
MAX_UNKNOWN = 3

ANNOTATE_SYSTEM = (
    'You keep short notes about earlier conversation records for an AI companion. Read the quoted records and write '
    'only lines in the format below, nothing else. The notes are never shown to the user.')
ANNOTATE_FORMAT = (
    'Line formats (at most 8 CLAIM lines):\n'
    'CLAIM: <who> | <kind>: <what about them> | <value, short> | <report|inferred|unknown> | '
    '<turn|session|topic|persistent|unknown> | <active|historical|local_exception|unresolved> | <label> "<exact quote>"\n'
    'Rules: <kind> is one of goal, situation, relation, event, plan, tried, result, constraint, preference, feeling, '
    'change, reaction. plan = intended, not done; tried = the user says they did or attempted it; result = what the user '
    'says happened after an action; reaction = how the user answered earlier help from the supporter (declined, agreed '
    'to try - not done, corrected, updated, reported a result), quoted from the user\'s own words. <label> is a record label such as H3; the quote is copied exactly from that record. '
    '<who> is "user" only when the user speaks about themself; otherwise name the person relative to the user. A '
    'supporter suggestion is not something the user did or accepted. report = reported by the user (may be outdated). '
    'If records disagree, keep both: the older one historical, or unresolved if the order does not settle it. Message '
    'numbers are positions, not dates. Write nothing you cannot quote.')

_LINE = re.compile(r'^\s*(?:[-*]\s*)?([A-Z]+)\s*:\s*(.*)$')
_CITE = re.compile(r'(H\d+|NOW)\s*[:,]?\s*["“”「『](.+?)["“”」』]\s*$')


def _ws(s):
    return ' '.join(str(s).split())


@dataclass(frozen=True)
class Rec:
    """A visible record as the annotator saw it: local label, runtime unit id, speaker role, verbatim text."""
    label: str
    unit_id: str
    speaker: str            # 'user' | 'supporter'
    text: str
    order: int = 0


def kind_of(attribute):
    k = _ws(attribute).split(':', 1)[0].strip().lower()
    return k if k in KINDS and ':' in attribute else None


def bind(label, quote, recs, now):
    """-> (record or 'NOW' or None, reason). Whitespace-normalised exact substring of the named record only."""
    q = _ws(quote)
    if len(q.split()) < MIN_QUOTE_WORDS:
        return None, 'quote_too_short'
    if label == 'NOW':
        return ('NOW', 'bound') if q in _ws(now) else (None, 'quote_not_in_NOW')
    r = recs.get(label)
    if r is None:
        return None, 'unknown_label'
    return (r, 'bound') if q in _ws(r.text) else (None, 'quote_not_in_record')


def verify(lines, records, now, *, allow_now=True):
    """Teacher lines -> verified target. records: list[Rec] (the labels the teacher saw). Returns dict with
    state_lines (request-time target), annotate_lines (write-time target: claims bound to records only), claims
    (structured, unit ids), fast, skills, method, rejected [(line, reason)]."""
    recs = {r.label: r for r in records}
    fast, claims, cons, unknowns, feedback, skills, rejected = {}, [], [], [], [], {}, []
    method = None
    seen = set()
    for raw in lines:
        m = _LINE.match(raw or '')
        if not m:
            rejected.append((raw, 'unrecognised')); continue
        tag, body = m.group(1).upper(), _ws(m.group(2))
        if tag in FAST:
            if tag == 'NEED':
                lab = _ws(body.split('|')[0]).lower()
                if lab not in C.NEEDS:
                    rejected.append((raw, 'need_enum')); continue
                fast.setdefault('NEED', [])
                if lab not in fast['NEED'] and len(fast['NEED']) < S.MAX_NEEDS:
                    fast['NEED'].append(lab)
                    fast.setdefault('NEED_LINES', []).append(f'NEED: {lab} | ' + _ws(body.split('|', 1)[1]) if '|' in body
                                                           else f'NEED: {lab} | unspecified')
                continue
            if not body or tag in fast:
                rejected.append((raw, 'empty_or_duplicate_fast')); continue
            fast[tag] = body[:200]
        elif tag == 'CLAIM':
            parts = [p.strip() for p in body.split('|')]
            if len(parts) != 7:
                rejected.append((raw, 'claim_field_count')); continue
            who, attr, value, ak, scope, validity, cite = parts
            ak, scope, validity = ak.lower(), scope.lower(), validity.lower()
            kind = kind_of(attr)
            if kind is None:
                rejected.append((raw, 'claim_kind')); continue
            if ak not in C.ASSERTION_KINDS or scope not in C.SCOPES or validity not in VALIDITY_IN:
                rejected.append((raw, 'claim_enum')); continue
            if not (who and value and attr.split(':', 1)[1].strip()):
                rejected.append((raw, 'claim_empty')); continue
            c = _CITE.search(cite)
            if not c:
                rejected.append((raw, 'no_quote')); continue
            src, why = bind(c.group(1), c.group(2), recs, now)
            if src is None or (src == 'NOW' and not allow_now):
                rejected.append((raw, why if src is None else 'now_not_allowed')); continue
            subject = S._subject(who)
            if src == 'NOW':
                ak = 'explicit' if ak in ('explicit', 'report') else ak
            else:
                ak = 'report' if ak == 'explicit' else ak
                if subject == 'user' and src.speaker != 'user' and ak == 'report':
                    rejected.append((raw, 'user_fact_from_supporter_record')); continue
            if kind in ('tried', 'result') and subject == 'user' and src != 'NOW' and src.speaker != 'user':
                rejected.append((raw, 'action_status_from_supporter_record')); continue
            key = (subject.lower(), _ws(attr).lower(), _ws(value).lower(), c.group(1))
            if key in seen:
                rejected.append((raw, 'duplicate')); continue
            if len(claims) >= S.MAX_CLAIMS:
                rejected.append((raw, 'claims_over_cap')); continue
            seen.add(key)
            claims.append(dict(subject=subject, who=who, kind=kind, attribute=_ws(attr), value=_ws(value),
                               assertion_kind=ak, scope=scope, validity=validity, label=c.group(1),
                               unit_id=None if src == 'NOW' else src.unit_id, quote=_ws(c.group(2))))
        elif tag == 'CONSTRAINT':
            parts = [p.strip() for p in body.split('|')]
            c = _CITE.search(parts[-1]) if len(parts) > 1 else None
            if not c:
                rejected.append((raw, 'constraint_no_quote')); continue
            src, why = bind(c.group(1), c.group(2), recs, now)
            if src is None or (src != 'NOW' and src.speaker != 'user'):
                rejected.append((raw, why if src is None else 'constraint_not_user_stated')); continue
            cons.append(dict(text=parts[0][:200], label=c.group(1), quote=_ws(c.group(2)),
                             unit_id=None if src == 'NOW' else src.unit_id))
        elif tag == 'UNKNOWN':
            if body and len(unknowns) < MAX_UNKNOWN:
                unknowns.append(body[:200])
        elif tag == 'FEEDBACK':
            parts = [p.strip() for p in body.split('|')]
            fk = parts[0].lower()
            c = _CITE.search(parts[-1]) if len(parts) > 1 else None
            src, why = bind(c.group(1), c.group(2), recs, now) if c else (None, 'no_quote')
            if fk not in C.FEEDBACK or src != 'NOW':
                rejected.append((raw, 'feedback_enum_or_not_NOW' if src is not None or not c else why)); continue
            feedback.append(dict(kind=fk, quote=_ws(c.group(2))))
        elif tag == 'METHOD':
            v = _ws(body.split('|')[0]).lower()
            if v not in METHOD_NEED:
                rejected.append((raw, 'method_enum')); continue
            method = dict(value=v, reason=_ws(body.split('|', 1)[1]) if '|' in body else '')
        elif tag == 'SKILL':
            parts = [p.strip() for p in body.split('|')]
            if len(parts) < 2 or parts[0].upper() not in ('A', 'B', 'C', 'G') or parts[1].lower() not in SKILL_FIT:
                rejected.append((raw, 'skill_enum')); continue
            skills[parts[0].upper()] = dict(fit=parts[1].lower(), reason=parts[2] if len(parts) > 2 else '')
        else:
            rejected.append((raw, 'unknown_tag'))
    return dict(fast=fast, claims=claims, constraints=cons, unknowns=unknowns, feedback=feedback, skills=skills,
                method=method, rejected=rejected)


def _claim_line(c, label):
    return (f"CLAIM: {c['who']} | {c['attribute']} | {c['value']} | {c['assertion_kind']} | {c['scope']} | "
            f"{c['validity']} | {label} \"{c['quote']}\"")


def state_lines(v, relabel, *, now_ok=True):
    """Request-time target restricted to what the runtime view holds. relabel: unit_id -> local label in THAT view
    (claims whose record is not in the view are dropped: an undelivered fact is not observable)."""
    out = []
    for k in ('GOAL', 'READINESS', 'SITUATION', 'AFFECT'):
        if k == 'GOAL' and k in v['fast']:
            out.append('GOAL: ' + v['fast'][k])
    out += v['fast'].get('NEED_LINES', [])
    for k in ('READINESS', 'SITUATION', 'AFFECT'):
        if k in v['fast']:
            out.append(f'{k}: ' + v['fast'][k])
    kept = 0
    for c in v['claims']:
        lab = 'NOW' if c['unit_id'] is None else relabel.get(c['unit_id'])
        if lab is None or (lab == 'NOW' and not now_ok):
            continue
        out.append(_claim_line(c, lab)); kept += 1
    for c in v['constraints']:
        lab = 'NOW' if c['unit_id'] is None else relabel.get(c['unit_id'])
        if lab is not None:
            out.append(f"CONSTRAINT: {c['text']} | {lab} \"{c['quote']}\"")
    out += ['UNKNOWN: ' + u for u in v['unknowns']]
    out += [f"FEEDBACK: {f['kind']} | NOW \"{f['quote']}\"" for f in v['feedback']]
    return out, kept


def annotate_lines(v, relabel):
    """Write-time target: claims bound to stored records only (no NOW, no request-dependent fields)."""
    out = []
    for c in v['claims']:
        lab = relabel.get(c['unit_id']) if c['unit_id'] else None
        if lab is None:
            continue
        ak = 'report' if c['assertion_kind'] == 'explicit' else c['assertion_kind']
        out.append(_claim_line(dict(c, assertion_kind=ak), lab))
    return out


def annotate_messages(records_text, *, system_prompt=None):
    """Write-time annotation prompt: stored records only, no current request (cannot see the future)."""
    return [dict(role='system', content=(system_prompt + '\n\n' if system_prompt else '') + ANNOTATE_SYSTEM),
            dict(role='user', content=records_text + '\n\n' + ANNOTATE_FORMAT)]


# ------------------------------------------------------------------ runtime: write-time cache + visibility filter
def claims_from_annotation(text, refs, units, *, model_id, finish_reason='eos'):
    """Parse ANNOTATE output with the SAME parser as the request-time state (no NOW allowed)."""
    row, receipt = S.parse_extraction(text, refs, units, '', finish_reason=finish_reason, model_id=model_id)
    claims = [c for c in row['claims'] if c['source_ids']]
    return claims, dict(receipt, parser_status=row['parser_status'], dropped_unbound=len(row['claims']) - len(claims))


class SlowStateCache:
    """Per-owner write-time claims keyed by (unit_id, text hash) + annotator identity. Rebuildable; a record whose text
    hash changed (edit / revoke) loses its claims; nothing here is a label or a future message."""

    def __init__(self, owner_id, annotator_id):
        self.owner_id, self.annotator_id = owner_id, annotator_id
        self.by_unit = {}

    def put(self, unit, claims):
        self.by_unit[unit.unit_id] = dict(text_sha256=unit.original_text_sha256,
                                          claims=[c for c in claims if c['source_ids'] == [unit.unit_id]])

    def add_batch(self, units, claims):
        for u in units:
            self.put(u, [c for c in claims if c['source_ids'] == [u.unit_id]])

    def claims(self, units):
        """Claims for these units whose text hash still matches; ids renumbered deterministically."""
        out = []
        for u in sorted(units, key=lambda x: x.order):
            e = self.by_unit.get(u.unit_id)
            if e is None or e['text_sha256'] != u.original_text_sha256:
                continue
            for c in e['claims']:
                out.append(dict(c, claim_id=f'w{len(out) + 1}'))
        return out

    def missing(self, units):
        return [u.unit_id for u in units if self.by_unit.get(u.unit_id, {}).get('text_sha256') != u.original_text_sha256]

    def to_dict(self):
        return dict(version=SEMANTIC_VERSION, owner_id=self.owner_id, annotator_id=self.annotator_id,
                    by_unit=self.by_unit, sha256=digest(self.by_unit))

    @classmethod
    def from_dict(cls, d):
        if d.get('version') != SEMANTIC_VERSION or digest(d['by_unit']) != d['sha256']:
            raise C.ContractError('slow-state cache version/hash')
        c = cls(d['owner_id'], d['annotator_id'])
        c.by_unit = d['by_unit']
        return c


def visible_claims(claims, visible_ids):
    """Only claims whose every source is a delivered record or a visible turn reach the Generator's notes."""
    vis = set(visible_ids)
    return [c for c in claims if c['source_ids'] and set(c['source_ids']) <= vis]


# ------------------------------------------------------------------ specialised evaluation (CPU; any extractor)
def score(pred_text, target_lines, records, now):
    """Compare an extractor output with a verified target on the SAME view. Claims match on (source label, kind,
    subject); validity/assertion compared on matches. Unbound or illegal predicted claims count as hallucinated."""
    pv = verify([x for x in (pred_text or '').splitlines() if x.strip()], records, now)
    tv = verify(target_lines, records, now)
    key = lambda c: (c['label'], c['kind'], c['subject'].lower())
    pk = {key(c): c for c in pv['claims']}
    tk = {key(c): c for c in tv['claims']}
    hit = set(pk) & set(tk)
    pred_claim_lines = sum(1 for x in (pred_text or '').splitlines() if x.strip().upper().startswith('CLAIM'))
    illegal = sum(1 for line, why in pv['rejected'] if (line or '').strip().upper().startswith('CLAIM'))
    tcons = {c['label'] for c in tv['constraints']}
    pcons = {c['label'] for c in pv['constraints']}
    return dict(claims_pred=len(pk), claims_target=len(tk), claims_matched=len(hit),
                claim_lines_pred=pred_claim_lines, claims_illegal=illegal,
                validity_agree=sum(pk[k]['validity'] == tk[k]['validity'] for k in hit),
                assertion_agree=sum(pk[k]['assertion_kind'] == tk[k]['assertion_kind'] for k in hit),
                need_agree=bool(set(pv['fast'].get('NEED', [])) & set(tv['fast'].get('NEED', []))) if tv['fast'].get('NEED') else None,
                constraints_target=len(tcons), constraints_matched=len(tcons & pcons),
                parsed=bool(pv['fast'] or pv['claims']))


# ------------------------------------------------------------------ meaning-level evaluation (v2, 2026-12-10)
# score() above aligns on (source label, kind, subject) only: it cannot tell "plans to call" from "called", "can" from
# "cannot", or "true then" from "true now". score_v2 checks every field the runtime acts on and leaves only the
# open part (does the value mean the same thing?) to a judge -- never to word overlap.
ACTION_STAGE = ('plan', 'tried', 'result')
_NEG = re.compile(r"\b(not|no|never|none|nobody|nothing|neither|nor|cannot|without|unable|refuses?|refused|declines?|"
                  r"declined|stopped|quit)\b|n['’]t\b", re.I)


def polarity(value):
    """True if the value carries a negation cue. Used only to flag a FLIP between two values about the same quote."""
    return bool(_NEG.search(value or ''))


def _span(c, recs, now):
    hay = _ws(now) if c['label'] == 'NOW' else _ws(recs[c['label']].text) if c['label'] in recs else ''
    i = hay.find(c['quote'])
    return (i, i + len(c['quote'])) if i >= 0 else None


def _overlap(a, b):
    if a is None or b is None:
        return 0.0
    inter = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    return inter / max(1, min(a[1] - a[0], b[1] - b[0]))


def align_claims(pred, target, recs, now):
    """Pairs (target index, pred index) on the SAME cited record whose quoted spans overlap (location, not wording);
    ties broken by subject, then kind. One-to-one."""
    pairs, used = [], set()
    for ti, t in enumerate(target):
        ts, best = _span(t, recs, now), None
        for pi, p in enumerate(pred):
            if pi in used or p['label'] != t['label']:
                continue
            ov = _overlap(ts, _span(p, recs, now))
            if ov <= 0:
                continue
            sc = (ov, p['subject'].lower() == t['subject'].lower(), p['kind'] == t['kind'])
            if best is None or sc > best[0]:
                best = (sc, pi)
        if best is not None:
            used.add(best[1]); pairs.append((ti, best[1]))
    return pairs


def score_v2(pred_text, target_lines, records, now, *, item_prefix=''):
    """-> dict(counts, judge_items). Deterministic per aligned claim: subject (incl. third party -> user), action
    stage (plan / tried / result), kind, negation flip, validity (now vs past), scope, assertion (fact vs inference).
    Open per aligned claim / constraint / goal: value meaning -> judge item (equal-after-normalisation is auto)."""
    pv = verify([x for x in (pred_text or '').splitlines() if x.strip()], records, now)
    tv = verify(target_lines, records, now)
    recs = {r.label: r for r in records}
    P, T = pv['claims'], tv['claims']
    pairs = align_claims(P, T, recs, now)
    k = dict(target_claims=len(T), pred_claims=len(P), aligned=len(pairs),
             pred_illegal_lines=sum(1 for l, _ in pv['rejected'] if (l or '').strip().upper().startswith(('CLAIM', 'CONSTRAINT'))),
             subject_ok=0, third_party_to_user=0, user_to_third_party=0, kind_ok=0, stage_pairs=0, stage_ok=0,
             plan_as_done=0, done_as_plan=0, polarity_flip=0, validity_ok=0, past_as_current=0, current_as_past=0,
             scope_ok=0, assertion_ok=0, inference_as_fact=0, value_equal=0, value_judge=0)
    items = []
    for ti, pi in pairs:
        t, p = T[ti], P[pi]
        tu, pu = t['subject'].lower() == 'user', p['subject'].lower() == 'user'
        k['subject_ok'] += t['subject'].lower() == p['subject'].lower()
        k['third_party_to_user'] += (not tu) and pu
        k['user_to_third_party'] += tu and not pu
        k['kind_ok'] += t['kind'] == p['kind']
        if t['kind'] in ACTION_STAGE or p['kind'] in ACTION_STAGE:
            k['stage_pairs'] += 1
            k['stage_ok'] += t['kind'] == p['kind']
            k['plan_as_done'] += t['kind'] == 'plan' and p['kind'] in ('tried', 'result')
            k['done_as_plan'] += t['kind'] in ('tried', 'result') and p['kind'] == 'plan'
        k['polarity_flip'] += polarity(t['value']) != polarity(p['value'])
        k['validity_ok'] += t['validity'] == p['validity']
        k['past_as_current'] += t['validity'] in ('historical', 'unresolved') and p['validity'] == 'active'
        k['current_as_past'] += t['validity'] == 'active' and p['validity'] == 'historical'
        k['scope_ok'] += t['scope'] == p['scope']
        k['assertion_ok'] += t['assertion_kind'] == p['assertion_kind']
        k['inference_as_fact'] += t['assertion_kind'] in ('inferred', 'unknown') and p['assertion_kind'] in ('explicit', 'report')
        if _ws(t['value']).lower() == _ws(p['value']).lower() and _ws(t['attribute']).lower() == _ws(p['attribute']).lower():
            k['value_equal'] += 1
        else:
            k['value_judge'] += 1
            items.append(dict(item_id=f'{item_prefix}c{ti}', type='claim_value', quote=t['quote'], source=t['label'],
                              target=f"{t['subject']} | {t['attribute']} | {t['value']}",
                              pred=f"{p['subject']} | {p['attribute']} | {p['value']}"))
    tc, pc = tv['constraints'], pv['constraints']
    used = set()
    k['target_constraints'], k['constraint_aligned'] = len(tc), 0
    for i, c in enumerate(tc):
        j = next((j for j, d in enumerate(pc) if j not in used and d['label'] == c['label'] and _overlap(
            _span(c, recs, now), _span(d, recs, now)) > 0), None)
        if j is None:
            continue
        used.add(j); k['constraint_aligned'] += 1
        items.append(dict(item_id=f'{item_prefix}k{i}', type='constraint', quote=c['quote'], source=c['label'],
                          target=c['text'], pred=pc[j]['text']))
    tn, pn = set(tv['fast'].get('NEED', [])), set(pv['fast'].get('NEED', []))
    k['need_target'] = bool(tn)
    k['need_agree'] = bool(tn & pn) if tn else None
    for f in ('GOAL', 'READINESS'):
        if f in tv['fast'] and f in pv['fast']:
            items.append(dict(item_id=f'{item_prefix}{f.lower()}', type=f.lower() + '_interpretive', quote=None,
                              source='NOW', target=tv['fast'][f], pred=pv['fast'][f]))
    k['parsed'] = bool(pv['fast'] or pv['claims'])
    return dict(counts=k, judge_items=items)


JUDGE_VERDICTS = ('same', 'partial', 'different', 'target_wrong', 'cannot_tell')


def apply_judgments(counts, items, verdicts):
    """Combine deterministic checks with judge verdicts on value meaning. verdicts: item_id -> verdict."""
    v = [verdicts.get(i['item_id']) for i in items if i['type'] == 'claim_value']
    same = counts['value_equal'] + sum(x == 'same' for x in v)
    return dict(claim_value_same=same, claim_value_partial=sum(x == 'partial' for x in v),
                claim_value_different=sum(x == 'different' for x in v),
                claim_value_unjudged=sum(x is None or x == 'cannot_tell' for x in v),
                target_wrong=sum(x == 'target_wrong' for x in v),
                constraint_same=sum(verdicts.get(i['item_id']) == 'same' for i in items if i['type'] == 'constraint'))


def target_sha(lines):
    return text_hash('\n'.join(lines))
