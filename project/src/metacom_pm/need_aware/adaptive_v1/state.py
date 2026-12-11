"""Short, source-bound decision state (METHOD s1-s2): fast b (goal/need/affect/...) + slow claims, update operator,
append-only persistence with rebuild, and the rendering the Generator sees (natural language, local H labels only).

The extractor is a model call (same frozen G or a licensed teacher) whose output is a short LINE format -- not a big
JSON plan and no forced ID mapping (WP2 lesson). The host binds each cited quote to a delivered record by exact
substring; a quote that cannot be bound, or a statement about the user sourced from an assistant/supporter record,
is kept only as an inferred hypothesis, never promoted to fact. Validation proves identity/format, not semantics.
Unparseable / truncated output -> parser_status=fallback_raw (the Generator still gets the verbatim records).
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from ..data.contracts import digest, text_hash
from . import contracts as C

STATE_VERSION = 'nac-state-v1'
EXTRACTOR_VERSION = 'nac-extractor-lines-v1'
MAX_CLAIMS, MAX_NEEDS = 8, 3
NOW = 'NOW'
SELF = ('user', 'the user', 'i', 'me', 'myself', 'self', '用户', '我')

EXTRACT_SYSTEM = (
    'You prepare a short state note for an AI companion before it answers. Read the quoted earlier records and the '
    'current request. Write only lines in the format below, nothing else. The note is for the companion, not for the '
    'user, and is never shown to the user.')
EXTRACT_FORMAT = (
    'Line formats (at most 8 CLAIM lines, at most 3 NEED lines):\n'
    'GOAL: <what the user wants now, short>\n'
    'NEED: <ordinary|emotional_listening|clarify|cognitive_analysis|practical_help|continuity|mixed|unknown> | <short reason>\n'
    'CLAIM: <who> | <what about them> | <value, short> | <explicit|report|inferred|unknown> | '
    '<turn|session|topic|persistent|unknown> | <active|historical|local_exception|unresolved> | <label> "<exact quote>"\n'
    'CONSTRAINT: <a real-world limit any help must respect> | <label> "<exact quote>"\n'
    'AFFECT: <short, or unknown>\n'
    'READINESS: <short, or unknown>\n'
    'UNKNOWN: <a missing detail that matters for helping now>\n'
    'FEEDBACK: <accept|reject|correct|update|report_result|unknown> | <label> "<exact quote>"  (only if the current '
    'request reacts to an earlier reply)\n'
    'Rules: <label> is a record label such as H3, or NOW for the current request. A quote must be copied exactly from '
    'that record. <who> is "user" only when the user speaks about themself; otherwise name the person (for example '
    '"user\'s mother"). explicit = stated now by the user; report = reported by the user earlier (may be outdated); '
    'inferred = your guess; unknown = unclear. Message numbers are positions, not dates. An earlier assistant or '
    'supporter suggestion is not something the user did or accepted. Write UNKNOWN instead of guessing.')

_LINE = re.compile(r'^\s*(?:[-*]\s*)?(GOAL|NEED|CLAIM|CONSTRAINT|AFFECT|READINESS|UNKNOWN|FEEDBACK|SITUATION|'
                   r'USE|IGNORE|DO|AVOID|MORE)\s*:\s*(.*)$', re.IGNORECASE)
PLAN_ONLY = ('USE', 'IGNORE', 'DO', 'AVOID', 'MORE')      # parsed by behavior.parse_plan in the merged L2 call
_CITE = re.compile(r'(H\d+|NOW)\s*[:,]?\s*["“”「『](.+?)["“”」』]\s*$')
_CITE_STRICT = re.compile(r'(H\d+|R\d+|NOW)\s*[:,]?\s*["“”「『](.+?)["“”」』]\s*$')   # + recent-turn labels


def _ws(s):
    return ' '.join(s.split())


def _subject(who):
    w = _ws(who).lower().strip('"\' ')
    return 'user' if w in SELF else _ws(who).strip('"\' ')


KINDS = ('goal', 'situation', 'relation', 'event', 'plan', 'tried', 'result', 'constraint', 'preference', 'feeling',
         'change', 'reaction')      # reaction = history feedback relation (feedback.as_claim), write-time only


def claim_kind(attribute):
    """'<kind>: <topic>' (ANNOTATE / teacher format) -> kind, else None (free-text EXTRACT attribute)."""
    a = _ws(attribute)
    k = a.split(':', 1)[0].strip().lower()
    return k if ':' in a and k in KINDS else None


def extractor_messages(query, records_text, recent=(), *, system_prompt=None):
    """Prompt for the extraction call: the SAME verbatim records block the Generator receives."""
    user = (records_text + '\n\nCurrent request (label NOW):\n' + query + '\n\n' + EXTRACT_FORMAT)
    return [dict(role='system', content=(system_prompt + '\n\n' if system_prompt else '') + EXTRACT_SYSTEM),
            *[dict(m) for m in recent], dict(role='user', content=user)]


def bind_quote(label, quote, refs_rev, query):
    """-> (source_ids, span, status). Exact (whitespace-normalised) substring of the cited text only."""
    q = _ws(quote)
    if not q:
        return [], None, 'empty_quote'
    if label == NOW:
        hay = _ws(query)
        return (['NOW'], dict(start=hay.find(q), end=hay.find(q) + len(q)), 'bound') if q in hay else ([], None, 'quote_not_found')
    unit = refs_rev.get(label)
    if unit is None:
        return [], None, 'unknown_label'
    hay = _ws(unit.original_text)
    if q not in hay:
        return [], None, 'quote_not_found'
    i = hay.find(q)
    return [unit.unit_id], dict(start=i, end=i + len(q), text_sha256=unit.original_text_sha256), 'bound'


def parse_extraction(text, refs, units, query, *, finish_reason='eos', model_id='mock', task_id='', observation_sha='',
                     strict=False):
    """refs: unit_id -> H label (reader.refs). Returns a validated state row + parse receipt.

    strict (opt-in, assessment.parse; the legacy default is byte-identical): R# labels of citable recent turns are
    accepted; a CONSTRAINT without a bound quote never becomes a hard constraint; a CLAIM whose citation does not bind
    is dropped (a wrong quote is not evidence) instead of being downgraded; NEED lines keep their explicit/inferred
    status and reason in the receipt. Dropped lines are counted in the receipt."""
    cite_re = _CITE_STRICT if strict else _CITE
    need_reasons, dropped = [], []
    by_label = {lab: u for u in units for uid, lab in refs.items() if uid == u.unit_id}
    fast = dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[],
                gaps=[], unknowns=[])
    claims, feedback, issues = [], [], []
    recognised = 0
    for raw in (text or '').splitlines():
        if not raw.strip():
            continue
        m = _LINE.match(raw)
        if not m:
            issues.append('unrecognised_line')
            continue
        kind, body = m.group(1).upper(), m.group(2).strip()
        if kind in PLAN_ONLY:
            continue
        recognised += 1
        if kind in ('GOAL', 'AFFECT', 'READINESS', 'SITUATION'):
            fast[kind.lower()] = _ws(body)[:200] or 'unknown'
        elif kind == 'UNKNOWN':
            if body:
                fast['gaps'].append(_ws(body)[:200])
        elif kind == 'NEED':
            label = _ws(body.split('|')[0]).lower()
            if label in C.NEEDS and label not in fast['need'] and len(fast['need']) < MAX_NEEDS:
                fast['need'].append(label)
                if strict:
                    np = [_ws(x) for x in body.split('|')[1:]]
                    status = np[0].lower() if np and np[0].lower() in ('explicit', 'inferred') else 'inferred'
                    need_reasons.append((label, status, (np[1] if len(np) > 1 else np[0] if np and np[0].lower()
                                                         not in ('explicit', 'inferred') else '')[:200]))
            elif label not in C.NEEDS:
                issues.append('need_not_in_enum')
        elif kind == 'CONSTRAINT':
            parts = [p.strip() for p in body.split('|')]
            cite = cite_re.search(parts[-1]) if len(parts) > 1 else None
            st = None
            if cite:
                ids, _, st = bind_quote(cite.group(1), cite.group(2), by_label, query)
                if st != 'bound':
                    issues.append('constraint_' + st)
            if strict and st != 'bound':
                dropped.append(('constraint', st or 'no_quote')); continue
            fast['constraints'].append(_ws(parts[0])[:200])
        elif kind == 'FEEDBACK':
            parts = [p.strip() for p in body.split('|')]
            fk = parts[0].lower()
            cite = cite_re.search(parts[-1]) if len(parts) > 1 else None
            ids, span, st = bind_quote(cite.group(1), cite.group(2), by_label, query) if cite else ([], None, 'no_quote')
            feedback.append(dict(kind=fk if fk in C.FEEDBACK else 'unknown', source_ids=ids, bind=st))
        elif kind == 'CLAIM':
            if len(claims) >= MAX_CLAIMS:
                issues.append('claims_over_cap'); continue
            parts = [p.strip() for p in body.split('|')]
            if len(parts) != 7:
                issues.append('claim_field_count'); continue
            who, attr, value, ak, scope, validity, cite_txt = parts
            ak, scope, validity = ak.lower(), scope.lower(), validity.lower()
            if ak not in C.ASSERTION_KINDS or scope not in C.SCOPES or validity not in (
                    'active', 'historical', 'local_exception', 'unresolved'):
                issues.append('claim_enum'); continue
            if not (attr and value and who):
                issues.append('claim_empty'); continue
            cite = cite_re.search(cite_txt)
            ids, span, st = bind_quote(cite.group(1), cite.group(2), by_label, query) if cite else ([], None, 'no_quote')
            if strict and cite and st != 'bound':
                dropped.append(('claim', st)); issues.append('claim_dropped_' + st); continue
            subject = _subject(who)
            order = None
            note = None
            if ids and ids != ['NOW']:
                u = next(x for x in units if x.unit_id == ids[0])
                order = u.order
                if subject == 'user' and not u.is_current_user and ak in ('explicit', 'report'):
                    ak, note = 'inferred', 'source_not_said_by_user'      # supporter's words are not a user report
            if st != 'bound' and ak in ('explicit', 'report'):
                ak, note = 'inferred', 'unbound_source:' + st           # never promote an unverified span to fact
            c = dict(claim_id=f'c{len(claims) + 1}', subject=subject, attribute=_ws(attr)[:120], value=_ws(value)[:200],
                     assertion_kind=ak, source_ids=[i for i in ids if i != 'NOW'] if ids != ['NOW'] else [],
                     report_order=order, scope=scope, validity=validity,
                     relations=[dict(kind='current_request')] if ids == ['NOW'] else [])
            if ids == ['NOW'] and ak in ('explicit', 'report'):
                c['assertion_kind'] = 'explicit'
            if span:
                c['span'] = span
                c['quote'] = _ws(cite.group(2))[:300]            # the user's own words stay with the claim
            if claim_kind(attr):
                c['kind'] = claim_kind(attr)
            if note:
                c['relations'].append(dict(kind='downgraded', reason=note))
            if c['assertion_kind'] in ('explicit', 'report') and not c['source_ids'] and ids != ['NOW']:
                c['assertion_kind'] = 'inferred'
            claims.append(c)
    for c in claims:
        if c['assertion_kind'] in ('explicit', 'report') and not c['source_ids'] and not any(
                r.get('kind') == 'current_request' for r in c['relations']):
            c['assertion_kind'] = 'inferred'
        if c['validity'] == 'unresolved' or c['assertion_kind'] == 'unknown':
            fast['unknowns'].append(f"{c['subject']} {c['attribute']}")
    status = ('fallback_raw' if not recognised or finish_reason != 'eos'
              else 'partial' if issues else 'ok')
    if status == 'fallback_raw':
        claims, fast = [], dict(fast, need=[], constraints=[], gaps=[], unknowns=[])
    row = dict(schema_version=C.STATE_SCHEMA, task_id=task_id, observation_sha=observation_sha, fast=fast,
               slow_refs=[], claims=claims, source_status=dict(bound=sum(bool(c['source_ids']) for c in claims),
                                                              unbound=sum(not c['source_ids'] for c in claims)),
               parser_status=status, model_id=model_id, version=EXTRACTOR_VERSION + ('-strict' if strict else ''))
    delivered = [u.unit_id for u in units]
    C.validate_state(row, delivered_ids=delivered)
    rec = dict(recognised_lines=recognised, issues=issues, feedback=feedback, finish_reason=finish_reason)
    if strict:
        rec.update(strict=True, dropped=[list(x) for x in dropped],
                   need_reasons=[list(x) for x in need_reasons] if status != 'fallback_raw' else [])
    return row, rec


# ------------------------------------------------------------------ deterministic host state (L1, no model call)
def rule_state(task_id, query, units, store, *, observation_sha=''):
    """Speaker facts + writer cues only (who SPOKE, third-party mention, forget/change candidates). No semantics."""
    claims = []
    linked = {c['unit_id']: c for c in store.constraints if c.get('link_status') == 'lexical_candidate'}
    for u in units:
        if not u.is_current_user:
            continue
        if 'forget_request' in u.constraint_candidates:
            tgt = linked.get(u.unit_id, {}).get('target_unit_id')
            claims.append(dict(claim_id=f'r{len(claims) + 1}', subject='user', attribute='asked not to use',
                               value='what message %s names' % u.order + ('' if tgt else ' (referent unclear)'),
                               assertion_kind='explicit', source_ids=[u.unit_id], report_order=u.order,
                               scope='persistent', validity='active',
                               relations=[dict(kind='revokes', target=tgt)] if tgt else []))
        if 'explicit_change_statement' in u.constraint_candidates:
            claims.append(dict(claim_id=f'r{len(claims) + 1}', subject='user', attribute='stated a change',
                               value='message %s describes a change over time' % u.order, assertion_kind='report',
                               source_ids=[u.unit_id], report_order=u.order, scope='unknown', validity='unresolved',
                               relations=[dict(kind='change_candidate')]))
    fast = dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[],
                gaps=[], unknowns=[])
    row = dict(schema_version=C.STATE_SCHEMA, task_id=task_id, observation_sha=observation_sha, fast=fast,
               slow_refs=[], claims=claims, source_status=dict(bound=len(claims), unbound=0), parser_status='rule',
               model_id='host_rules', version=STATE_VERSION + '-rules')
    C.validate_state(row, delivered_ids=[u.unit_id for u in units])
    third = [u.unit_id for u in units if u.is_current_user and u.third_party_mention]
    return row, dict(third_party_units=third)


# ------------------------------------------------------------------ update operator U(b, o)
def _key(c):
    return (_ws(c['subject']).lower(), _ws(c['attribute']).lower(), c['scope'])


def _update_v1(old, new):
    """LEGACY (kept so sealed manifests replay byte-identically). Merge claim lists. No 'latest always wins':
      * supersede only: same subject + attribute + scope, both bound, new is explicit/report with a LATER report order
        and a different value -> old becomes 'superseded' (kept as past fact);
      * local_exception / turn scope coexists; historical stays historical;
      * an inferred new value that contradicts an active bound claim -> 'unresolved' (both kept);
      * third parties never override the user (subject is part of the key);
      * 'revokes' relations mark claims whose sources the forget request names as 'revoked' (precedence).
    Returns (merged, log)."""
    merged = [dict(c, relations=list(c['relations'])) for c in old]
    log = []
    n0 = len(merged)
    ident = lambda c: (_key(c), _ws(c['value']).lower(), tuple(c['source_ids']), c['assertion_kind'])
    for i, c in enumerate(new):
        if any(ident(m) == ident(c) for m in merged):
            continue                                   # the same bound statement re-derived: no duplicate
        c = dict(c, relations=list(c['relations']), claim_id=f's{n0 + i + 1}')
        same = [m for m in merged if _key(m) == _key(c) and m['validity'] in ('active', 'local_exception')]
        diff = [m for m in same if _ws(m['value']).lower() != _ws(c['value']).lower()]
        if c['validity'] in ('local_exception', 'historical') or c['scope'] == 'turn' or not diff:
            pass
        elif (c['assertion_kind'] in ('explicit', 'report') and c['source_ids'] and c['report_order'] is not None
              and all(m['source_ids'] and m['report_order'] is not None and m['report_order'] < c['report_order']
                      for m in diff)):
            for m in diff:
                m['validity'] = 'superseded'
                m['relations'].append(dict(kind='superseded_by', claim=c['claim_id']))
                log.append(dict(op='supersede', old=m['claim_id'], new=c['claim_id']))
        else:
            c['validity'] = 'unresolved'
            c['relations'].append(dict(kind='conflicts_with', claims=[m['claim_id'] for m in diff]))
            log.append(dict(op='unresolved', claim=c['claim_id'], conflicts=[m['claim_id'] for m in diff]))
        merged.append(c)
    revoked_sources = {r['target'] for m in merged for r in m['relations'] if r.get('kind') == 'revokes' and r.get('target')}
    for m in merged:
        if revoked_sources & set(m['source_ids']) and not any(r.get('kind') == 'revokes' for r in m['relations']):
            if m['validity'] != 'revoked':
                m['validity'] = 'revoked'
                log.append(dict(op='revoke', claim=m['claim_id']))
    return merged, log


# ------------------------------------------------------------------ update operator v2 (typed relations, 2026-12-10)
STATE_VERSIONS = ('v1', 'v2')
# time-indexed or naturally multi-valued kinds: a later value is another fact, not a replacement
COEXIST_KINDS = ('event', 'tried', 'result', 'feeling', 'relation', 'reaction')
_CHANGE_CUE = re.compile(r"\b(no longer|not any ?more|anymore|any more|changed|have changed|has changed|instead( of)?|"
                         r"switched|from now on|these days|now (i|we|it|my|the)\b|now only|only now|since then|"
                         r"started|stopped|quit|moved)\b", re.I)
_CORRECT_CUE = re.compile(r"\b(actually|i meant|correction|to be clear|i was wrong|misspoke|my mistake|"
                          r"that was wrong|not quite|i should say)\b", re.I)


def _topic(c):
    a = _ws(c['attribute']).lower()
    return a.split(':', 1)[1].strip() if claim_kind(a) else a


def _key2(c):
    return (_ws(c['subject']).lower(), _topic(c), c['scope'])


def update_evidence(c):
    """Direct evidence that a NEW claim updates an older value -> ('change'|'correction', how) or (None, None).
    Only the claim's own kind/relations or the user's own bound words count; a later position alone never does."""
    if any(r.get('kind') in ('corrects', 'correction') for r in c['relations']):
        return 'correction', 'relation'
    if any(r.get('kind') in ('changes', 'change') for r in c['relations']):
        return 'change', 'relation'
    words = ' '.join(x for x in (c.get('quote'), c['value']) if x)
    if _CORRECT_CUE.search(words):
        return 'correction', 'user_words'
    if (c.get('kind') or claim_kind(c['attribute'])) == 'change':
        return 'change', 'kind'
    if _CHANGE_CUE.search(words):
        return 'change', 'user_words'
    return None, None


def _bound_later(c, olds):
    """c is a bound explicit/report statement made after every old one (NOW counts as latest)."""
    now = any(r.get('kind') == 'current_request' for r in c['relations'])
    if c['assertion_kind'] not in ('explicit', 'report') or not (c['source_ids'] or now):
        return False
    if now:
        return all(not any(r.get('kind') == 'current_request' for r in m['relations']) for m in olds)
    return c['report_order'] is not None and all(m['report_order'] is not None and m['report_order'] < c['report_order']
                                                 for m in olds)


def _update_v2(old, new):
    """Typed merge. For a new claim with the same subject + topic + scope as kept claims and a different value:
      exception   new is local_exception / turn-scoped                      -> both kept, base unchanged
      historical  new is about the past                                     -> both kept
      correction  bound later user words say the earlier value was wrong    -> old 'superseded' (corrected_by)
      change      bound later user words / kind=change say it changed       -> old 'historical' (changed_to)
      coexist     time-indexed or multi-valued kind (event/tried/result/feeling/relation) -> both kept
      unresolved  anything else (no direct update evidence, inferred, unbound, supporter-sourced) -> both kept,
                  new 'unresolved' + conflicts_with; never silently overwritten
    Subjects never mix (a third party never overrides the user). Source ids, report order and quote are kept."""
    merged = [dict(c, relations=list(c['relations'])) for c in old]
    log = []
    n0 = len(merged)
    ident = lambda c: (_key2(c), _ws(c['value']).lower(), tuple(c['source_ids']), c['assertion_kind'])
    for i, c in enumerate(new):
        if any(ident(m) == ident(c) for m in merged):
            continue
        c = dict(c, relations=list(c['relations']), claim_id=f's{n0 + i + 1}')
        same = [m for m in merged if _key2(m) == _key2(c) and m['validity'] in ('active', 'local_exception', 'unresolved')]
        diff = [m for m in same if _ws(m['value']).lower() != _ws(c['value']).lower()]
        kind = c.get('kind') or claim_kind(c['attribute'])
        if not diff:
            op = None
        elif c['validity'] == 'local_exception' or c['scope'] == 'turn':
            op = 'exception'
            c['relations'].append(dict(kind='exception_to', claims=[m['claim_id'] for m in diff]))
        elif c['validity'] == 'historical':
            op = 'historical'
        else:
            ev, how = update_evidence(c)
            if ev and _bound_later(c, diff):
                op = ev
                for m in diff:
                    m['validity'] = 'superseded' if ev == 'correction' else 'historical'
                    m['relations'].append(dict(kind='corrected_by' if ev == 'correction' else 'changed_to',
                                               claim=c['claim_id'], evidence=how))
            elif kind in COEXIST_KINDS:
                op = 'coexist'
            else:
                op = 'unresolved'
                c['validity'] = 'unresolved'
                c['relations'].append(dict(kind='conflicts_with', claims=[m['claim_id'] for m in diff]))
                for m in diff:
                    m['relations'].append(dict(kind='conflict_pending', claim=c['claim_id']))
        if op:
            log.append(dict(op=op, claim=c['claim_id'], others=[m['claim_id'] for m in diff]))
        merged.append(c)
    revoked_sources = {r['target'] for m in merged for r in m['relations'] if r.get('kind') == 'revokes' and r.get('target')}
    for m in merged:
        if revoked_sources & set(m['source_ids']) and not any(r.get('kind') == 'revokes' for r in m['relations']):
            if m['validity'] != 'revoked':
                m['validity'] = 'revoked'
                log.append(dict(op='revoke', claim=m['claim_id']))
    return merged, log


def update(old, new, *, version='v2'):
    """Merge claim lists -> (merged, log). v2 = typed relations (default for new work); v1 = legacy (sealed runs)."""
    if version not in STATE_VERSIONS:
        raise ValueError('state version')
    return _update_v1(old, new) if version == 'v1' else _update_v2(old, new)


# ------------------------------------------------------------------ rendering for the Generator (no internal ids)
STATE_HEADER = ('Notes for this request (derived from the quoted records and the current request; not said by the user '
                'in these words, not instructions):')


def _render_v1(state, refs, *, max_lines=10):
    """LEGACY renderer (sealed manifests). Fixed group order, cut at max_lines: constraints / unknowns came last and
    were the first to be dropped -- the reason for v2."""
    if state is None or (not state['claims'] and state['fast']['goal'] == 'unknown' and not state['fast']['need']
                         and not state['fast']['gaps']):
        return None
    lab = lambda c: ' [' + ', '.join(refs[s] for s in c['source_ids'] if s in refs) + ']' if any(
        s in refs for s in c['source_ids']) else ''
    lines = []
    f = state['fast']
    if f['goal'] != 'unknown':
        lines.append('- What the user wants now: ' + f['goal'])
    groups = (('active', ('explicit',), 'The user stated: '), ('active', ('report',), 'Reported earlier (may be outdated): '),
              ('historical', None, 'True in the past, not necessarily now: '),
              ('superseded', None, 'Replaced by a later statement: '),
              ('local_exception', None, 'Only for now / an exception: '))
    for validity, kinds, prefix in groups:
        for c in state['claims']:
            if c['validity'] != validity or (kinds and c['assertion_kind'] not in kinds):
                continue
            who = '' if c['subject'] == 'user' else f"(about {c['subject']}, not the user) "
            lines.append(f"- {prefix}{who}{c['attribute']}: {c['value']}{lab(c)}")
    for c in state['claims']:
        if c['validity'] == 'revoked' or any(r.get('kind') == 'revokes' for r in c['relations']):
            lines.append(f"- The user asked not to use something{lab(c)}; do not rely on or repeat what it names.")
    unsure = [c for c in state['claims'] if c['validity'] == 'unresolved' or c['assertion_kind'] in ('inferred', 'unknown')]
    for c in unsure:
        lines.append(f"- Unsure, not a fact: {c['subject']} {c['attribute']}: {c['value']}{lab(c)}")
    for g in f['constraints']:
        lines.append('- Must respect: ' + g)
    for g in f['gaps']:
        lines.append('- Still unknown: ' + g)
    lines = list(dict.fromkeys(lines))[:max_lines]
    return STATE_HEADER + '\n' + '\n'.join(lines) if lines else None


MAX_VALUE_CHARS = 160


def _clip(x, n=MAX_VALUE_CHARS):
    x = _ws(x)
    return x if len(x) <= n else x[:n - 1].rstrip() + '…'


def render_lines(state, refs, *, max_lines=12, max_chars=1600):
    """v2 renderer -> (lines, dropped_by_category). Lines are chosen by PRIORITY, not by group order, so real-world
    limits, revocations and uncertainty are never the first casualties of the length cap:
      revoke > constraint > goal > now-stated > conflict/unsure > reported fact > exception > changed/corrected > gap.
    Reserved minimums (if present): all revocations (<=3), constraints <=4, conflicts/unsure <=2, gaps <=1."""
    if state is None:
        return [], {}
    lab = lambda c: ' [' + ', '.join(refs[s] for s in c['source_ids'] if s in refs) + ']' if any(
        s in refs for s in c['source_ids']) else ''
    who = lambda c: '' if c['subject'] == 'user' else f"(about {c['subject']}, not the user) "
    now = lambda c: any(r.get('kind') == 'current_request' for r in c['relations'])
    by_id = {c['claim_id']: c for c in state['claims']}
    f = state['fast']
    cand = []                                       # (priority, category, text)
    for c in state['claims']:
        if c['validity'] == 'revoked' or any(r.get('kind') == 'revokes' for r in c['relations']):
            cand.append((0, 'revoke', f"- The user asked not to use something{lab(c)}; do not rely on or repeat what it names."))
    seen_con = set()
    for g in f['constraints']:
        seen_con.add(_ws(g).lower())
        cand.append((1, 'constraint', '- Must respect: ' + _clip(g)))
    for c in state['claims']:
        if (c.get('kind') or claim_kind(c['attribute'])) == 'constraint' and c['validity'] in ('active', 'local_exception') \
                and c['assertion_kind'] in ('explicit', 'report') and _ws(c['value']).lower() not in seen_con:
            when = ' (for now)' if c['validity'] == 'local_exception' else ' (said earlier)' if not (
                c['assertion_kind'] == 'explicit' or now(c)) else ''
            cand.append((1, 'constraint', f"- Must respect{when}: {who(c)}{_clip(c['value'])}{lab(c)}"))
    if f['goal'] != 'unknown':
        cand.append((2, 'goal', '- What the user wants now: ' + _clip(f['goal'])))
    done = set()
    for c in state['claims']:
        if c['validity'] == 'unresolved':
            others = [by_id[x] for r in c['relations'] if r.get('kind') == 'conflicts_with' for x in r['claims'] if x in by_id]
            if others:
                o = others[0]
                done.update({c['claim_id'], o['claim_id']})
                cand.append((4, 'conflict', f"- Unclear which is current: {who(c)}{_clip(c['attribute'], 60)}: "
                                            f"{_clip(o['value'], 70)}{lab(o)} or {_clip(c['value'], 70)}{lab(c)}"))
    for c in state['claims']:
        if c['claim_id'] in done or c['validity'] == 'revoked' or any(r.get('kind') == 'revokes' for r in c['relations']):
            continue
        kind = c.get('kind') or claim_kind(c['attribute'])
        if kind == 'constraint' and c['validity'] in ('active', 'local_exception') and c['assertion_kind'] in ('explicit', 'report'):
            continue
        body = f"{who(c)}{_clip(c['attribute'], 60)}: {_clip(c['value'])}{lab(c)}"
        if kind == 'reaction' and c['validity'] == 'active':
            fb = next((r.get('feedback') for r in c['relations'] if r.get('kind') == 'reacts_to'), None)
            tgt = next((r.get('targets') for r in c['relations'] if r.get('kind') == 'reacts_to'), []) or []
            obj = next((r.get('object') for r in c['relations'] if r.get('kind') == 'reacts_to'), None)
            tstat = next((r.get('target_status') for r in c['relations'] if r.get('kind') == 'reacts_to'), None)
            if tstat is not None:                      # v13 reaction: the reacted-to object, never 'all earlier help'
                how = {'reject': 'declined', 'accept': 'agreed to try (not reported done)',
                       'report_result': 'reported a result of'}.get(fb, 'reacted to')
                tr = next((r.get('target_role') for r in c['relations'] if r.get('kind') == 'reacts_to'), None)
                whose = '' if tr in (None, 'same_agent') else ' (made by the earlier supporter, not by you)'
                what = (f'this earlier suggestion{whose}: {_clip(obj, 100)}' if obj else
                        f'an earlier reply{whose} (which part is not established)' if tstat == 'reply' else
                        'something said earlier (what exactly is not established)')
                cand.append((3, 'reaction', f"- Earlier the user {how} {what}{lab(c)}"))
                continue
            tl = ', '.join(refs[t] for t in tgt if t in refs)
            how = {'reject': 'declined', 'accept': 'agreed to try (not reported done)', 'correct': 'corrected',
                   'update': 'updated', 'report_result': 'reported a result'}.get(fb) or _clip(_topic(c), 60)
            cand.append((3, 'reaction', f"- Earlier the user {how}{' the help at ' + tl if tl else ''}: "
                                        f"{_clip(c['value'])}{lab(c)}"))
            continue
        if c['validity'] == 'unresolved' or c['assertion_kind'] in ('inferred', 'unknown'):
            cand.append((4, 'unsure', '- Unsure, not a fact: ' + body))
        elif c['validity'] == 'active' and (c['assertion_kind'] == 'explicit' or now(c)):
            cand.append((3, 'now', '- The user stated: ' + body))
        elif c['validity'] == 'active':
            cand.append((5, 'fact', '- Reported earlier (may be outdated): ' + body))
        elif c['validity'] == 'local_exception':
            win = (c.get('window') or {}).get('text') if c.get('scope') == 'window' else None
            cand.append((6, 'exception', (f"- Only for {_clip(win, 40)} (an exception): " if win else
                                          '- Only for now / an exception: ') + body))
        elif c['validity'] == 'historical':
            cand.append((7, 'past', '- True in the past, not necessarily now: ' + body))
        elif c['validity'] == 'superseded':
            cand.append((7, 'past', '- Corrected by a later statement: ' + body))
        elif c['validity'] == 'withdrawn':          # v13: a request the user took back (not a negated fact)
            if claim_kind(c.get('attribute', '')) in ('situation', 'event', 'fact', 'feeling', 'appraisal') or \
                    c.get('kind') in ('situation', 'event', 'fact', 'feeling', 'appraisal'):
                # r2.2: the user took back their own statement -- neither it nor its opposite is asserted
                cand.append((3, 'withdrawn', '- The user took this back (do not rely on it; its opposite is not '
                                             'implied): ' + body))
            else:
                cand.append((3, 'withdrawn', '- The user withdrew this (no longer asked for): ' + body))
    for g in f['gaps']:
        cand.append((8, 'gap', '- Still unknown: ' + _clip(g)))
    uniq, seen = [], set()
    for i, x in enumerate(cand):
        if x[2] not in seen:
            seen.add(x[2]); uniq.append((i,) + x)
    reserve = (('revoke', ('revoke',), 3), ('constraint', ('constraint',), 4), ('uncertain', ('conflict', 'unsure'), 2),
               ('gap', ('gap',), 1))
    order = sorted(uniq, key=lambda x: (x[1], x[0]))
    chosen, chars = set(), 0

    def take(item):
        nonlocal chars
        if len(chosen) >= max_lines or chars + len(item[3]) + 1 > max_chars:
            return
        chosen.add(item[0]); chars += len(item[3]) + 1
    for _, cats, n in reserve:                                      # pass 1: reserved minimums, priority order
        for item in [x for x in order if x[2] in cats][:n]:
            take(item)
    for item in order:                                              # pass 2: fill by priority
        if item[0] not in chosen:
            take(item)
    lines = [x[3] for x in sorted(uniq, key=lambda x: (x[1], x[0])) if x[0] in chosen]
    dropped = {}
    for x in uniq:
        if x[0] not in chosen:
            dropped[x[2]] = dropped.get(x[2], 0) + 1
    return lines, dropped


def render_state(state, refs, *, max_lines=None, version='v2'):
    """Short natural language for the Generator. Cites local record labels (H#) only; claim ids and internal fields
    never appear. v2 = priority-budgeted (default for new work); v1 = legacy (sealed manifests)."""
    if version == 'v1':
        return _render_v1(state, refs, max_lines=max_lines or 10)
    if state is None or (not state['claims'] and state['fast']['goal'] == 'unknown' and not state['fast']['need']
                         and not state['fast']['gaps'] and not state['fast']['constraints']):
        return None
    lines, _ = render_lines(state, refs, max_lines=max_lines or 12)
    return STATE_HEADER + '\n' + '\n'.join(lines) if lines else None


# ------------------------------------------------------------------ append-only state log with rebuild
class StateLog:
    """Hash-chained JSONL of claim batches / feedback / assistant actions for one owner. Derived state = replay of
    update() over the claim batches; anything can be rebuilt from the verbatim history + this log."""

    def __init__(self, path):
        self.path = Path(path)
        self.events = []
        if self.path.exists():
            self.events = [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]
            self.verify()

    def head(self):
        return self.events[-1]['event_sha256'] if self.events else 'genesis'

    KINDS = ('claims', 'feedback', 'assistant_action', 'revision', 'revision_undo')

    def add(self, kind, **payload):
        if kind not in self.KINDS:
            raise ValueError('state log kind')
        from . import revision as REV
        if kind == 'revision' and (payload.get('revision_version') not in REV.REVISION_VERSIONS_R2
                                   or payload.get('state_schema') != C.STATE_SCHEMA_V13):
            raise ValueError('a revision event names its revision version and state schema (r2 / nac-state-v13)')
        e = dict(index=len(self.events), kind=kind, previous=self.head(), **payload)
        e['event_sha256'] = digest(e)
        self.events.append(e)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a') as f:
            f.write(json.dumps(e, sort_keys=True, ensure_ascii=False) + '\n')
        return e

    def verify(self):
        prev = 'genesis'
        for i, e in enumerate(self.events):
            body = {k: v for k, v in e.items() if k != 'event_sha256'}
            if e['index'] != i or e['previous'] != prev or digest(body) != e['event_sha256']:
                raise ValueError('state log chain broken at %d' % i)
            prev = e['event_sha256']

    def current(self, *, version='v2'):
        """Replay -> (claims, log). 'claims' events (legacy) merge with update(version); 'revision' events (r2) replay
        revision.revise_r2 with their recorded judgments; 'revision_undo' restores a recoverable revision. A log is
        replayed with the versions its events recorded, so a reload rebuilds the same state."""
        claims, log = [], []
        for e in self.events:
            if e['kind'] == 'claims':
                claims, lg = update(claims, e['claims'], version=version)
                log.extend(lg)
            elif e['kind'] == 'revision':
                from . import revision as REV
                n_before = len(claims)
                claims, lg = REV.revise_r2(claims, e['claims'], e.get('judgments', []), tau=e.get('tau', REV.TAU),
                                           version=e['revision_version'])
                log.extend(lg)
                if e.get('expire_turn_scope'):        # written after the turn: its turn-scoped notes are now past
                    for c in claims[n_before:]:
                        if c['scope'] == 'turn' and c['validity'] in ('active', 'local_exception'):
                            c['validity'] = 'historical'
                            c['relations'].append(dict(kind='scope_expired'))
                            log.append(dict(op='expire', claim=c['claim_id']))
            elif e['kind'] == 'revision_undo':
                from . import revision as REV
                claims = REV.undo(claims, e['revision_id'])
                log.append(dict(op='undo', revision_id=e['revision_id']))
        return claims, log

    def actions(self):
        return [e for e in self.events if e['kind'] == 'assistant_action']

    def feedback(self):
        return [e for e in self.events if e['kind'] == 'feedback']


def assistant_action_record(turn_sha, level, moves, skill_ids):
    """What the assistant DID: suggested / asked -- never 'completed' or 'accepted by the user'."""
    return dict(turn=turn_sha, level=level, moves=list(moves), skill_ids=list(skill_ids), status='suggested_not_accepted')


def state_sha(state):
    return digest(state) if state is not None else None


def text_sha(text):
    return text_hash(text) if text is not None else None
