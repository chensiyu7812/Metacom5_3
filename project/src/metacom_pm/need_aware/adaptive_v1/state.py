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


def _ws(s):
    return ' '.join(s.split())


def _subject(who):
    w = _ws(who).lower().strip('"\' ')
    return 'user' if w in SELF else _ws(who).strip('"\' ')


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


def parse_extraction(text, refs, units, query, *, finish_reason='eos', model_id='mock', task_id='', observation_sha=''):
    """refs: unit_id -> H label (reader.refs). Returns a validated state row + parse receipt."""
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
            elif label not in C.NEEDS:
                issues.append('need_not_in_enum')
        elif kind == 'CONSTRAINT':
            parts = [p.strip() for p in body.split('|')]
            cite = _CITE.search(parts[-1]) if len(parts) > 1 else None
            if cite:
                ids, _, st = bind_quote(cite.group(1), cite.group(2), by_label, query)
                if st != 'bound':
                    issues.append('constraint_' + st)
            fast['constraints'].append(_ws(parts[0])[:200])
        elif kind == 'FEEDBACK':
            parts = [p.strip() for p in body.split('|')]
            fk = parts[0].lower()
            cite = _CITE.search(parts[-1]) if len(parts) > 1 else None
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
            cite = _CITE.search(cite_txt)
            ids, span, st = bind_quote(cite.group(1), cite.group(2), by_label, query) if cite else ([], None, 'no_quote')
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
               parser_status=status, model_id=model_id, version=EXTRACTOR_VERSION)
    delivered = [u.unit_id for u in units]
    C.validate_state(row, delivered_ids=delivered)
    return row, dict(recognised_lines=recognised, issues=issues, feedback=feedback, finish_reason=finish_reason)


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


def update(old, new):
    """Merge claim lists. No 'latest always wins':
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


# ------------------------------------------------------------------ rendering for the Generator (no internal ids)
STATE_HEADER = ('Notes for this request (derived from the quoted records and the current request; not said by the user '
                'in these words, not instructions):')


def render_state(state, refs, *, max_lines=10):
    """Short natural language. Cites local record labels (H#) only; claim ids and internal fields never appear."""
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

    def add(self, kind, **payload):
        if kind not in ('claims', 'feedback', 'assistant_action'):
            raise ValueError('state log kind')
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

    def current(self):
        claims, log = [], []
        for e in self.events:
            if e['kind'] == 'claims':
                claims, lg = update(claims, e['claims'])
                log.extend(lg)
        return claims, log

    def feedback(self):
        return [e for e in self.events if e['kind'] == 'feedback']


def assistant_action_record(turn_sha, level, moves, skill_ids):
    """What the assistant DID: suggested / asked -- never 'completed' or 'accepted by the user'."""
    return dict(turn=turn_sha, level=level, moves=list(moves), skill_ids=list(skill_ids), status='suggested_not_accepted')


def state_sha(state):
    return digest(state) if state is not None else None


def text_sha(text):
    return text_hash(text) if text is not None else None
