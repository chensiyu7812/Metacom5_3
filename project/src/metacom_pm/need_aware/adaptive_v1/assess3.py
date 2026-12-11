"""Assessment a3 + relation judgment (NAC v1.2 integration, B1 F01/F02/F03/F04 and B2). a1/a2 (assessment.py) are
untouched: sealed E1 / GEVAL requests replay byte-identically.

What a3 changes, each tied to a reproduced root cause:
  F01 time  recent turns carry the HOST's native message order (the same axis as history records and live turns);
            a turn without a host order gets order None ('unknown'), never a negative or display number. Order
            comparisons that involve an unknown order stay unknown (revision r2: unresolved), they are not guessed.
  F02 identity  R/H/NOW are display aliases only. Every citable unit carries its real source_id / live event id, so a
            claim cited from a recent turn is written back with an id the next turn can locate. Dedupe happens only
            on the SAME event id (one event delivered twice keeps one identity); the same words said at another time
            are a different event and are kept (recorded as same_text_distinct_events).
  F03 source role  speaker labels and source roles come from the host source situation (semcap identity:
            same agent / imported human supporter / unknown supporter), never 'assistant (you, earlier)' by default.
            A claim about 'the assistant' sourced from a turn that is not this agent's is re-attributed to that speaker.
  F04 feedback  FEEDBACK names the object it reacts to (an earlier reply, optionally a quote of the part reacted to)
            or says 'unknown'; it is never applied to every earlier suggestion by default.
Partial supervision: the request lists the sections to report (SECTIONS); the runtime asks for all of them, a training
view may ask only for the supervised ones (ROLE_TASK_CONTRACT). Host checks identity / labels / quotes / order /
permission only -- never that an interpretation is true.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re

from ...rl1v3.semcap import identity as I
from ..data.contracts import digest
from . import contracts as C
from . import state as S

ASSESS3_VERSION = 'nac-assessment-a3.1'   # a3.1 (5.3): a CONSTRAINT line enters the hard 'must respect' notes only
                                          # when bound to the current user's own words; else dropped + reason
RELATE_VERSION = 'nac-relate-v1'
SECTIONS = ('GOAL', 'NEED', 'CLAIM', 'CONSTRAINT', 'AFFECT', 'READINESS', 'UNKNOWN', 'FEEDBACK')
KINDS3 = ('goal', 'situation', 'fact', 'event', 'plan', 'tried', 'result', 'constraint', 'preference', 'feeling',
          'appraisal', 'need', 'interaction', 'relation', 'change', 'reaction')
VALIDITY_IN = ('active', 'historical', 'local_exception', 'unresolved')
ROLE_OF = {I.SAME_AGENT: 'same_agent', I.IMPORTED_HUMAN: 'imported_human_supporter',
           I.UNKNOWN_SOURCE: 'unknown_supporter', I.EXTERNAL_CASE: 'external'}
ASSISTANT_WORDS = ('assistant', 'the assistant', 'you', 'companion', 'the companion', 'ai', 'the ai', 'supporter',
                   'the supporter')

SYSTEM = ('You assess the current situation for an AI companion before it answers. You do not answer the user. Read '
          'the recent turns, the quoted earlier records and the current request, then write only lines in the format '
          'below, nothing else. The note is for the companion and is never shown to the user.')
RULES = (
    'How to judge:\n'
    '- Infer the user\'s current task from the visible request and recent dialogue.\n'
    '- Separate what is observed or reported from your interpretation; keep unknown when the evidence does not '
    'decide.\n'
    '- Attribute every statement to the person who said it (the speaker label in brackets). Earlier supporter turns '
    'that are not yours are not your actions, advice or promises.\n'
    '- Emotions, appraisals, requested interaction style and support needs are different things.\n'
    '- An assistant suggestion is not user acceptance; an intention is not completion; a reported change is not a '
    'causal effect.\n'
    '- Do not erase persistent information because the current turn omits it. Distinguish a correction, a change over '
    'time, a temporary exception and a withdrawn request.\n'
    '- Message numbers are positions in the conversation, not dates; the same words at another time are another '
    'event.\n'
    '- A reaction (FEEDBACK) is about one earlier reply or one part of it; name it, or write unknown.\n'
    '- Ordinary conversation and practical tasks need not be turned into emotional support.')


def _ws(s):
    return ' '.join(str(s).split())


def source_role(is_current_user, situation):
    if situation == I.EXTERNAL_CASE:
        return 'external'
    if is_current_user:
        return 'current_user'
    return ROLE_OF.get(situation, 'unknown_supporter')


def speaker_label(is_user, situation):
    if situation in I.SPEAKER_LABELS:
        return I.attribute_history('seeker' if is_user else 'supporter', situation)
    return 'current user' if is_user else I.ROLE_LABEL[I.UNKNOWN_SOURCE]


@dataclass(frozen=True)
class SourceUnit:
    """A visible recent turn as a citable event. unit_id = the host's event id (history source_id / live turn id) or,
    when the host has none, an observation-local alias with order None (native=False)."""
    unit_id: str
    order: object
    original_text: str
    is_current_user: bool
    speaker_label: str
    source_role: str
    native: bool

    @property
    def original_text_sha256(self):
        return hashlib.sha256(self.original_text.encode()).hexdigest()


def unit_role(u, situation):
    return getattr(u, 'source_role', None) or source_role(u.is_current_user, getattr(u, 'situation', None) or situation)


def recent_units(ctx, delivered=()):
    """ctx.recent (+ ctx.recent_ids from the host: [{'source_id', 'order'}] aligned with ctx.recent) ->
    (SourceUnits, receipt). Same event id as a delivered record -> one identity; same text, other id -> both kept."""
    situation = ctx.dialogue_situation or ctx.situation
    ids = getattr(ctx, 'recent_ids', None)
    have = {u.unit_id for u in delivered}
    by_text = {}
    for u in delivered:
        by_text.setdefault((_ws(u.original_text), bool(u.is_current_user)), []).append(u.unit_id)
    out = []
    rec = dict(recent_turns=len(ctx.recent or []), native=0, alias=0, same_event_delivered=[],
               same_text_distinct_events=[])
    for i, m in enumerate(ctx.recent or []):
        if m.get('role') not in ('user', 'assistant'):
            continue
        hid = ids[i] if ids and i < len(ids) else None
        user = m['role'] == 'user'
        if hid and hid.get('source_id'):
            uid, native = hid['source_id'], True
            order = hid.get('order') if type(hid.get('order')) is int else None
            if uid in have:
                rec['same_event_delivered'].append(uid)
                continue
        else:
            uid, native, order = f'obs:{ctx.task_id}:recent:{i}', False, None
        txt = m.get('content') or ''
        for other in by_text.get((_ws(txt), user), []):
            rec['same_text_distinct_events'].append([other, uid])
        out.append(SourceUnit(unit_id=uid, order=order, original_text=txt, is_current_user=user,
                              speaker_label=speaker_label(user, situation), source_role=source_role(user, situation),
                              native=native))
        rec['native' if native else 'alias'] += 1
    return out, rec


@dataclass
class Observation3:
    phase: str
    task_id: str
    owner_id: str
    query: str
    recent: list
    units: list
    refs: dict
    situation: str
    sections: tuple = SECTIONS
    scope_sha: str = ''
    dedupe: dict = field(default_factory=dict)

    @property
    def all_refs(self):
        r = dict(self.refs)
        for i, u in enumerate(self.recent):
            r[u.unit_id] = f'R{i + 1}'
        return r

    def identity(self):
        return dict(version=ASSESS3_VERSION, phase=self.phase, task_id=self.task_id, owner_id=self.owner_id,
                    query_sha256=hashlib.sha256(self.query.encode()).hexdigest(), situation=self.situation,
                    sections=list(self.sections),
                    recent=[(u.unit_id, u.order, u.source_role, u.original_text_sha256) for u in self.recent],
                    units=sorted((u.unit_id, self.refs.get(u.unit_id), u.order, u.original_text_sha256,
                                  int(bool(u.is_current_user))) for u in self.units),
                    scope_sha=self.scope_sha)

    def sha(self):
        return digest(self.identity())


def observe(ctx, units, refs, *, phase='post_retrieval', sections=SECTIONS):
    bad = [s for s in sections if s not in SECTIONS]
    if bad or not sections:
        raise ValueError('assessment sections: ' + ','.join(bad))
    rec, dedupe = recent_units(ctx, units)
    return Observation3(phase=phase, task_id=ctx.task_id, owner_id=ctx.owner_id, query=ctx.query, recent=rec,
                        units=list(units), refs=dict(refs), situation=ctx.dialogue_situation or ctx.situation,
                        sections=tuple(sections), scope_sha=digest(ctx.scope or {}), dedupe=dedupe)


def recent_block(obs):
    if not obs.recent:
        return 'No recent turns.'
    lines = ['Recent turns of this conversation (oldest first):']
    for i, u in enumerate(obs.recent):
        pos = f'message {u.order}; ' if u.order is not None else ''
        lines.append(f'[R{i + 1}] ({pos}{u.speaker_label}) {_ws(u.original_text)}')
    return '\n'.join(lines)


_FMT = dict(
    GOAL='GOAL: <what the user wants now, short>',
    NEED='NEED: <ordinary|emotional_listening|cognitive_analysis|practical_help|continuity|mixed|unknown> | '
         '<explicit|inferred> | <short reason>   (none, one or several lines)',
    CLAIM='CLAIM: <who> | <kind>: <topic> | <value, short> | <explicit|report|inferred|unknown> | '
          '<turn|session|window: <which window>|topic|persistent|unknown> | <active|historical|local_exception|unresolved> | '
          '<label> "<exact quote>"',
    CONSTRAINT='CONSTRAINT: <a real-world limit any help must respect> | <label> "<exact quote>"',
    AFFECT='AFFECT: <short, or unknown>',
    READINESS='READINESS: <short, or unknown>',
    UNKNOWN='UNKNOWN: <a missing detail that matters for helping now>',
    FEEDBACK='FEEDBACK: <accept|reject|correct|update|report_result|unknown> | <label of the earlier reply it reacts to> '
             '"<quote of the part reacted to>" or unknown | <label> "<exact quote of the reaction>"')


def format_text(sections=SECTIONS):
    """Line formats of the requested sections. CLAIM-specific text (cap, kinds, who, assertion kinds) only when CLAIM
    is requested (a FEEDBACK-only request must not describe lines it may not write); with CLAIM the text is unchanged."""
    claim = 'CLAIM' in sections
    head = 'Report only these line types: ' + ', '.join(sections) + ('. Lines (at most 8 CLAIM lines):' if claim else '. Lines:')
    rules = ('Rules: <label> is H<n> (quoted record), R<n> (recent turn) or NOW (current request); the quote must be '
             'copied exactly from that record (it may be left out to cite the whole record).')
    if claim:
        rules += (' <kind> is one of ' + ', '.join(KINDS3) + '. <who> is "user" only when the user speaks about themself; '
                  'otherwise name the person. explicit = stated now by the user; report = reported by the user earlier; '
                  'inferred = your guess; unknown = unclear. Write UNKNOWN instead of guessing.')
    return '\n'.join([head] + [_FMT[s] for s in sections] + [rules])


def messages(obs, records_text, *, system_prompt=None):
    user = '\n\n'.join([recent_block(obs), records_text or 'No earlier conversation records are provided.',
                        'Current request (label NOW):\n' + obs.query, RULES, format_text(obs.sections)])
    return [dict(role='system', content=(system_prompt + '\n\n' if system_prompt else '') + SYSTEM),
            dict(role='user', content=user)]


# ------------------------------------------------------------------ parse (host binding; strict)
_LINE = re.compile(r'^\s*(?:[-*]\s*)?(GOAL|NEED|CLAIM|CONSTRAINT|AFFECT|READINESS|UNKNOWN|FEEDBACK)\s*:\s*(.*)$', re.I)
_CITE3 = re.compile(r'^\s*(H\d+|R\d+|NOW)\b\s*[:,]?\s*(?:["“”「『](.*?)["“”」』])?\s*$')


def cite(txt):
    m = _CITE3.match(txt or '')
    return (m.group(1), m.group(2)) if m else (None, None)


def bind(label, quote, by_label, query):
    """-> (unit or 'NOW' or None, span or None, status). quote None -> the whole record (status bound_record)."""
    if label == 'NOW':
        if quote is None:
            return 'NOW', None, 'bound_record'
        q, hay = _ws(quote), _ws(query)
        return ('NOW', dict(start=hay.find(q), end=hay.find(q) + len(q)), 'bound') if q and q in hay else (None, None, 'quote_not_found')
    u = by_label.get(label)
    if u is None:
        return None, None, 'unknown_label'
    if quote is None:
        return u, None, 'bound_record'
    q, hay = _ws(quote), _ws(u.original_text)
    if not q or q not in hay:
        return None, None, 'quote_not_found'
    i = hay.find(q)
    return u, dict(start=i, end=i + len(q), text_sha256=u.original_text_sha256), 'bound'


def kind3(attr):
    k = _ws(attr).split(':', 1)[0].strip().lower()
    return k if ':' in attr and k in KINDS3 else None


@dataclass
class Envelope3:
    observation_sha: str
    state: dict
    receipt: dict

    def require(self, obs):
        if obs.sha() != self.observation_sha:
            raise StaleAssessment3('a3 envelope bound to %s consumed under %s' % (self.observation_sha[:12], obs.sha()[:12]))
        return self.state


class StaleAssessment3(RuntimeError):
    pass


def parse(text, obs, *, finish_reason='eos', model_id='unknown'):
    """Strict a3 parse bound to one observation -> Envelope3 (state row in nac-state-v13)."""
    sha = obs.sha()
    refs = obs.all_refs
    units = list(obs.units) + list(obs.recent)
    by_label = {refs[u.unit_id]: u for u in units if u.unit_id in refs}
    fast = dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[],
                gaps=[], unknowns=[])
    claims, feedback, issues, dropped, need_reasons = [], [], [], [], []
    recognised = 0
    allowed = set(obs.sections)
    for raw in (text or '').splitlines():
        if not raw.strip():
            continue
        m = _LINE.match(raw)
        if not m:
            issues.append('unrecognised_line'); continue
        kind, body = m.group(1).upper(), m.group(2).strip()
        if kind not in allowed:
            issues.append('section_not_requested:' + kind); continue
        recognised += 1
        parts = [p.strip() for p in body.split('|')]
        if kind in ('GOAL', 'AFFECT', 'READINESS'):
            fast[kind.lower()] = _ws(body)[:200] or 'unknown'
        elif kind == 'UNKNOWN':
            if body:
                fast['gaps'].append(_ws(body)[:200])
        elif kind == 'NEED':
            lab = _ws(parts[0]).lower()
            if lab == 'clarify':                      # a Policy action, never a user need (a2 fix kept)
                dropped.append(('need', 'policy_only_clarify')); continue
            if lab not in C.NEEDS:
                issues.append('need_not_in_enum'); continue
            if lab not in fast['need'] and len(fast['need']) < S.MAX_NEEDS:
                fast['need'].append(lab)
                st = parts[1].lower() if len(parts) > 1 and parts[1].lower() in ('explicit', 'inferred') else 'inferred'
                need_reasons.append([lab, st, (parts[2] if len(parts) > 2 else '')[:200]])
        elif kind == 'CONSTRAINT':
            lab, q = cite(parts[-1]) if len(parts) > 1 else (None, None)
            u, _, st = bind(lab, q, by_label, obs.query) if lab else (None, None, 'no_citation')
            if u is None:
                dropped.append(('constraint', st)); continue
            if u != 'NOW' and not getattr(u, 'is_current_user', False):
                # a limit quoted from a supporter / third-party record is not the user's constraint: never promoted
                # to a hard 'must respect' note (5.3); kept in the receipt, not silently lost
                dropped.append(('constraint', 'not_user_words')); continue
            fast['constraints'].append(_ws(parts[0])[:200])
        elif kind == 'FEEDBACK':
            feedback.append(_feedback(parts, by_label, obs, issues))
        elif kind == 'CLAIM':
            c = _claim(parts, by_label, obs, issues, dropped, len(claims))
            if c is not None:
                claims.append(c)
    for c in claims:
        if c['validity'] == 'unresolved' or c['assertion_kind'] == 'unknown':
            fast['unknowns'].append(f"{c['subject']} {c['attribute']}")
    status = 'fallback_raw' if not recognised or finish_reason != 'eos' else 'partial' if issues else 'ok'
    if status == 'fallback_raw':
        claims, feedback, fast = [], [], dict(fast, need=[], constraints=[], gaps=[], unknowns=[])
    row = dict(schema_version=C.STATE_SCHEMA_V13, task_id=obs.task_id, observation_sha=sha, fast=fast, slow_refs=[],
               claims=claims, source_status=dict(bound=sum(bool(c['source_ids']) for c in claims),
                                                 unbound=sum(not c['source_ids'] for c in claims)),
               parser_status=status, model_id=model_id, version=ASSESS3_VERSION)
    C.validate_state(row, delivered_ids=[u.unit_id for u in units])
    rec = dict(version=ASSESS3_VERSION, recognised_lines=recognised, issues=issues, dropped=[list(x) for x in dropped],
               need_reasons=need_reasons if status != 'fallback_raw' else [], feedback=feedback,
               finish_reason=finish_reason, sections=list(obs.sections), dedupe=obs.dedupe)
    return Envelope3(observation_sha=sha, state=row, receipt=rec)


def _claim(parts, by_label, obs, issues, dropped, n):
    if len(parts) != 7:
        issues.append('claim_field_count'); return None
    who, attr, value, ak, scope, validity, cite_txt = parts
    ak, validity = ak.lower(), validity.lower()
    window = None
    sc = scope.lower().strip()
    if sc.startswith('window'):
        window = dict(text=_ws(scope.split(':', 1)[1])[:80] if ':' in scope else 'unspecified', basis='user_words')
        sc = 'window'
    if ak not in C.ASSERTION_KINDS or sc not in C.SCOPES_V13 or validity not in VALIDITY_IN:
        issues.append('claim_enum'); return None
    if not (attr and value and who):
        issues.append('claim_empty'); return None
    lab, q = cite(cite_txt)
    if lab is None:
        dropped.append(('claim', 'no_citation')); issues.append('claim_dropped_no_citation'); return None
    u, span, st = bind(lab, q, by_label, obs.query)
    if u is None:
        dropped.append(('claim', st)); issues.append('claim_dropped_' + st); return None
    subject = S._subject(who)
    rel, note = [], None
    if u == 'NOW':
        ids, order, basis, role = [], None, 'native', 'current_user'
        rel.append(dict(kind='current_request'))
        if ak in ('explicit', 'report'):
            ak = 'explicit'
    else:
        ids, order = [u.unit_id], u.order
        basis = 'native' if order is not None else 'unknown'
        role = unit_role(u, obs.situation)
        if subject == 'user' and not u.is_current_user and ak in ('explicit', 'report'):
            ak, note = 'inferred', 'source_not_said_by_user'
        if subject.lower() in ASSISTANT_WORDS and role != 'same_agent' and not u.is_current_user:
            rel.append(dict(kind='subject_rebound', said=subject, reason='speaker is not this agent'))
            subject = u.speaker_label                           # F03: another supporter's words stay theirs
    c = dict(claim_id=f'c{n + 1}', subject=subject, attribute=_ws(attr)[:120], value=_ws(value)[:200],
             assertion_kind=ak, source_ids=ids, report_order=order, scope=sc, validity=validity, relations=rel,
             order_basis=basis, source_role=role)
    if window:
        c['window'] = window
    k = kind3(attr)
    if k:
        c['kind'] = k
    if span:
        c['span'] = span
        c['quote'] = _ws(q)[:300]
    if note:
        c['relations'].append(dict(kind='downgraded', reason=note))
    return c


def _feedback(parts, by_label, obs, issues):
    """FEEDBACK: kind | target | reaction. Legacy two-field form -> target unknown (never 'all earlier help')."""
    fk = parts[0].lower() if parts else 'unknown'
    fk = fk if fk in C.FEEDBACK else 'unknown'
    tgt_txt = parts[1] if len(parts) == 3 else 'unknown'
    re_txt = parts[-1] if len(parts) >= 2 else ''
    lab, q = cite(re_txt)
    ru, _, rst = bind(lab, q, by_label, obs.query) if lab else (None, None, 'no_citation')
    reaction_ok = ru == 'NOW' or (ru is not None and ru.is_current_user)
    target = dict(status='unknown')
    if _ws(tgt_txt).lower() not in ('unknown', ''):
        tl, tq = cite(tgt_txt)
        tu, tspan, tst = bind(tl, tq, by_label, obs.query) if tl else (None, None, 'no_citation')
        if tu is None or tu == 'NOW' or tu.is_current_user:
            target = dict(status='unbound', reason=tst if tu is None else 'target_is_not_an_earlier_reply')
            issues.append('feedback_target_unbound')
        else:
            target = dict(status='bound' if tspan else 'bound_record', unit_id=tu.unit_id,
                          source_role=unit_role(tu, obs.situation), quote=_ws(tq)[:300] if tq else None)
    return dict(kind=fk, bind=rst if reaction_ok else ('not_user_words' if ru is not None else rst),
                source_ids=(['NOW'] if ru == 'NOW' else [ru.unit_id]) if reaction_ok else [], target=target)


# ------------------------------------------------------------------ relation judgment (Revision proposals)
REL_SYSTEM = ('You compare new statements with notes already kept about a conversation. You do not answer the user. '
              'Write only REL lines, nothing else.')
REL_FORMAT = ('For each pair below write one line:\n'
              'REL: C<n> | S<m> | <same_or_refine|correction|temporal_change|local_exception|coexist|retract|unresolved|'
              'unrelated> | <confidence 0-1>\n'
              'same_or_refine = same proposition, more detail; correction = the user says the kept note was wrong; '
              'temporal_change = it was true, now it changed; local_exception = only for now / a narrower window, the '
              'kept note still holds; coexist = both hold (different occasion or several values); retract = the user '
              'withdraws a request or permission; unresolved = the evidence does not decide; unrelated = different '
              'person, event or proposition.')


def relate_pairs(new_claims, old_claims, *, max_pairs=6):
    """Host candidate pairs (the model may only judge pairs offered here): same subject, old note still in force,
    both bound to evidence, values differ. Most recent old notes first."""
    live = [c for c in old_claims if c['validity'] in ('active', 'local_exception', 'unresolved')]
    live.sort(key=lambda c: (c.get('report_order') is None, -(c.get('report_order') or 0)))
    out = []
    for i, n in enumerate(new_claims):
        for o in live:
            if S._ws(o['subject']).lower() != S._ws(n['subject']).lower():
                continue
            if S._ws(o['value']).lower() == S._ws(n['value']).lower():
                continue
            out.append((i, o['claim_id']))
            if len(out) >= max_pairs:
                return out
    return out


def relate_messages(obs, records_text, pairs, new_claims, old_claims, refs):
    """Local labels: C<n> = new statement n (this turn), S<m> = kept note m. Internal claim ids never appear."""
    olds = {c['claim_id']: c for c in old_claims}
    s_lab, c_lab = {}, {}
    for i, oid in pairs:
        c_lab.setdefault(i, f'C{len(c_lab) + 1}')
        s_lab.setdefault(oid, f'S{len(s_lab) + 1}')
    show = lambda c: (f"{c['subject']} | {c['attribute']} | {c['value']}"
                      + (' [' + ', '.join(refs.get(s, 'earlier record') for s in c['source_ids']) + ']' if c['source_ids'] else
                         ' [NOW]' if any(r.get('kind') == 'current_request' for r in c['relations']) else ''))
    lines = ['Kept notes:'] + [f'{lab}: {show(olds[oid])} ({olds[oid]["validity"]})' for oid, lab in s_lab.items()]
    lines += ['New statements from this turn:'] + [f'{lab}: {show(new_claims[i])}' for i, lab in c_lab.items()]
    lines += ['Pairs to judge: ' + ', '.join(f'{c_lab[i]}-{s_lab[o]}' for i, o in pairs)]
    user = '\n\n'.join([recent_block(obs), records_text or 'No earlier conversation records are provided.',
                        'Current request (label NOW):\n' + obs.query, '\n'.join(lines), REL_FORMAT])
    return [dict(role='system', content=REL_SYSTEM), dict(role='user', content=user)], dict(C=c_lab, S=s_lab)


_REL = re.compile(r'^\s*(?:[-*]\s*)?REL\s*:\s*C(\d+)\s*\|\s*S(\d+)\s*\|\s*([a-z_]+)\s*(?:\|\s*([0-9.]+))?\s*$', re.I)


def parse_relate(text, pairs, labels):
    """-> (judgments, receipt). Only offered pairs are accepted; one judgment per pair (first wins)."""
    from . import revision as REV
    c_rev = {int(v[1:]): k for k, v in labels['C'].items()}
    s_rev = {int(v[1:]): k for k, v in labels['S'].items()}
    offered = set(pairs)
    out, issues, seen = [], [], set()
    for raw in (text or '').splitlines():
        if not raw.strip():
            continue
        m = _REL.match(raw)
        if not m:
            issues.append('unrecognised_line'); continue
        i, o, rel = c_rev.get(int(m.group(1))), s_rev.get(int(m.group(2))), m.group(3).lower()
        if i is None or o is None or (i, o) not in offered:
            issues.append('pair_not_offered'); continue
        if rel not in REV.RELATIONS:
            issues.append('relation_not_in_enum'); continue
        if (i, o) in seen:
            issues.append('duplicate_pair'); continue
        seen.add((i, o))
        p = float(m.group(4)) if m.group(4) else None
        out.append(dict(new=i, old=o, relation=rel, p=p if p is None or 0 <= p <= 1 else None))
    return out, dict(version=RELATE_VERSION, offered=len(pairs), judged=len(out), unjudged=len(offered - seen),
                     issues=issues)
