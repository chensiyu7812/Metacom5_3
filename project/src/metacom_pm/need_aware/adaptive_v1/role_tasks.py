"""NAC role-task contract and A -> runtime task compiler (v1.2 integration B3; F07).

F07: A's v0.2 tasks ask for JSON over E#/H# evidence ids; the runtime roles read SHORT LINES over host-labelled objects
(R<n> recent turns, NOW the current request, S<m> kept notes, P<n> candidate plans, C<n>/S<m> relation pairs). A model
trained on the first and run on the second learns a task it never performs. Here every training row is rendered by
the SAME builder the runtime calls (assess3.messages / assess3.relate_messages / policy.messages), its target is
written in the runtime line format, and it must round-trip through the runtime parser AND consumer to exactly the
annotation it came from (roundtrip()). A keeps annotating semantics in its own JSON; B compiles; nobody hand-writes a
training prompt that the runtime does not send.

Partial supervision is explicit. A target is a sequence of parts (text, field, supervised):
  - a part is supervised only if every decision it encodes was annotated by A (or follows from A's annotation by a
    rule listed in ROLE_TASK_CONTRACT[...]['b_maps']);
  - an unannotated field is written as parse-valid FILLER and masked (context for later tokens, never a label);
  - a token that only encodes an unannotated decision is masked (policy: the FITS keyword = "no more DEP lines for
    this plan", while A's dependency coverage is partial);
  - the end-of-turn token is supervised only when the row's coverage is complete (else the model would learn to stop
    after the annotated subset).
token_mask() turns character spans into a per-token mask on the exact body ids native_encoder trains (same tokenizer
call), conservatively: a token is supervised only if all its characters are.

Host identity (F01-F03): every A evidence item becomes a host event (unit_id '<case>:<evidence_id>', native order = its
position in A's visible prefix, oldest first); the last item is the current request (NOW). The model sees local
labels next to their objects; the host maps them back. Who wrote the supporter turns (source situation) is a contract
field A must supply; v0.2 rows carry none, so they compile under UNKNOWN_SOURCE and the row says so."""
from __future__ import annotations

from collections import Counter
import json
import re

from ...rl1v3.semcap import identity as I
from ..data.contracts import digest
from . import agent as AG
from . import assess3 as A3
from . import contracts as C
from . import policy as PO
from . import revision as REV
from . import slowstate as SS

ROLE_TASK_VERSION = 'nac-role-task-v3'
CONTRACT_VERSION = 'nac-role-task-contract-v3'   # v2 7c12f38e is frozen in the B9-D1 plan; v3 = A semantic regression
# v2 (researcher 12-11 §4; v1 digest 7d1d904d stays frozen, never edited):
#   4.1 A 'addition' no longer maps to same_or_refine (that asserts the SAME proposition refined); a plain 'addition'
#       carries NO relation supervision (masked) and is scored by host outcome only; A addition subtypes map exactly.
#   4.2 relation claims no longer default subject=user / attribute 'statement' / scope=session: unknown stays unknown.
#   4.3 C 'satisfied' is never derived from y=1; C comes only from A's independent annotation, else masked.
#   4.4 A situation, native order and closed feedback kind are consumed when supplied; open feedback semantics kept.
SITUATION_A2R = dict(same_agent=I.SAME_AGENT, imported_human=I.IMPORTED_HUMAN, imported_human_supporter=I.IMPORTED_HUMAN,
                     unknown=I.UNKNOWN_SOURCE, unknown_supporter=I.UNKNOWN_SOURCE, external=I.EXTERNAL_CASE,
                     external_case=I.EXTERNAL_CASE)
FEEDBACK_KINDS_CLOSED = ('accept', 'reject', 'correct', 'update', 'report_result', 'unknown')
STATUS_A2R = dict(met='satisfied', satisfied='satisfied', not_met='violated', violated='violated', unknown='unknown')
STATE_SECTIONS = ('GOAL', 'CLAIM', 'CONSTRAINT', 'UNKNOWN')
FEEDBACK_SECTIONS = ('FEEDBACK',)

# B maps of A annotation -> runtime enums. Each is a documented rule; anything not mapped is masked filler.
KIND_A2R = dict(goal='goal', constraint='constraint', self_report='situation', history='event', fact='fact',
                preference='preference', appraisal='appraisal', interaction='interaction', emotion='feeling',
                need_hypothesis='need')
SCOPE_A2R = {'this conversation and current task; not persistent identity': 'session'}
PERSON_WORDS = frozenset('wife husband partner friend brother sister mother father mom dad parents parent professor '
                         'supervisor boss manager girlfriend boyfriend son daughter child children teacher colleague '
                         'roommate coworker doctor therapist'.split())
# A's own fine->coarse map (state_action_v02.py @ 9ca0dde7, line 189), kept verbatim.
RELATION_A2R = dict(same_meaning='same_or_refine', explicit_correction='correction',
                    temporal_change='temporal_change', local_exception='local_exception', coexistence='coexist',
                    withdrawal='retract', unresolved='unresolved', unrelated='unrelated',
                    # v2 (4.1): addition subtypes A may supply; a plain 'addition' is NOT here (no relation supervision)
                    addition_independent='unrelated', addition_refinement='same_or_refine',
                    addition_coexisting='coexist', addition_undetermined='unresolved')
UNSUPERVISED_RELATIONS = ('addition',)       # kept as rows; relation masked; scored by host outcome (non-destructive)
# A's feedback labels are open-vocabulary; a label maps only when ALL of it is one runtime kind. First match wins.
FEEDBACK_RULES = (
    ('correct', re.compile(r'^(corrected|correction)_|_correction$')),
    ('reject', re.compile(r'^(disagreement_with_|boundary_disagreement$|rejected_|dissatisfaction_with_)')),
    ('accept', re.compile(r'^(general_agreement|agreement_and_gratitude|agreement_and_action_request|'
                          r'agreement_with_(interpretation|market_hypothesis|self_appraisal)|confirmed_[a-z_]+)$')),
)
DEP_A2R = dict(supports='supports', enables='supports', context='shapes', implementation='shapes',
               irrelevant='irrelevant', uncertain='unknown', unknown='unknown', constrains='limits',
               # v3 (A independent D/C/Y, nac-independent-dcy-v1): A annotates directly in the runtime vocabulary;
               # v2 silently dropped needs / limits / shapes (100 of 138 edges in the 20 Policy source cases)
               needs='needs', limits='limits', shapes='shapes')
RUNTIME_Y = ('yes', 'no', 'conditional')     # A runtime_y with y_source=independent_review (v3)


class Refused(ValueError):
    """A source row that cannot be compiled faithfully (reason in the message)."""


def _ws(s):
    return ' '.join(str(s).split())


def _clean(s, n=None):
    """Field text: one line, no field separator (the runtime splits on '|')."""
    s = _ws(s).replace('|', '/')
    return s if n is None else s[:n]


def feedback_kind(label):
    for kind, rx in FEEDBACK_RULES:
        if rx.search(label or ''):
            return kind
    return None


# ------------------------------------------------------------------ targets with field spans
class Target:
    def __init__(self):
        self.parts = []

    def add(self, text, field='syntax', supervised=True):
        if text:
            self.parts.append((text, field, bool(supervised)))
        return self

    @property
    def text(self):
        return ''.join(p[0] for p in self.parts)

    def spans(self):
        out, i = [], 0
        for t, f, s in self.parts:
            out.append(dict(start=i, end=i + len(t), field=f, supervised=s))
            i += len(t)
        return out


def field_counts(spans):
    c = Counter()
    for s in spans:
        c[(s['field'], 'supervised' if s['supervised'] else 'masked')] += 1
    return {f'{f}:{k}': n for (f, k), n in sorted(c.items())}


# ------------------------------------------------------------------ evidence -> host observation
def situation_of(*sources):
    """A-supplied source situation (case or row level) -> runtime constant, else UNKNOWN_SOURCE (never same-agent
    by default). -> (situation, supplied: bool)."""
    for src in sources:
        v = (src or {}).get('situation') or (src or {}).get('source_situation')
        if isinstance(v, str) and v.strip().lower() in SITUATION_A2R:
            return SITUATION_A2R[v.strip().lower()], True
        if v in SITUATION_A2R.values():
            return v, True
    return I.UNKNOWN_SOURCE, False


def context(row_id, case_id, evidence, situation, *, sections=A3.SECTIONS):
    """A evidence (visible prefix, oldest first; last item = the current user request) -> (ctx, obs, eid -> label,
    eid -> unit_id). The observation is built by the runtime's own observe()."""
    if not evidence or evidence[-1].get('role') != 'user':
        raise Refused('the last evidence item is not the current user request')
    recent, ids = [], []
    for i, e in enumerate(evidence[:-1]):
        if e.get('role') not in ('user', 'assistant'):
            raise Refused('evidence role %r' % e.get('role'))
        recent.append(dict(role=e['role'], content=e['text']))
        # native order: A's own message position when supplied (int), else the position in the visible prefix
        ids.append(dict(source_id=f"{case_id}:{e['evidence_id']}", order=e['order'] if type(e.get('order')) is int else i))
    ctx = AG.Context(task_id=row_id, owner_id=f'a-case:{case_id}', query=evidence[-1]['text'], recent=recent,
                     situation=situation, count_tokens=lambda s: len(str(s).split()), dialogue_situation=situation,
                     recent_ids=ids)
    obs = A3.observe(ctx, [], {}, sections=sections)
    refs = obs.all_refs
    label, unit = {}, {}
    for e in evidence[:-1]:
        uid = f"{case_id}:{e['evidence_id']}"
        if uid not in refs:
            raise Refused('evidence %s has no host label' % e['evidence_id'])
        label[e['evidence_id']], unit[e['evidence_id']] = refs[uid], uid
    last = evidence[-1]['evidence_id']
    label[last], unit[last] = 'NOW', 'NOW'
    return ctx, obs, label, unit


def _roles(evidence):
    return {e['evidence_id']: e['role'] for e in evidence}


def _pick_cite(refs, roles, last):
    """One citation per line: the latest USER evidence among A's refs (NOW first), else the latest ref."""
    refs = [r for r in refs if r in roles]
    if not refs:
        return None
    if last in refs:
        return last
    users = [r for r in refs if roles[r] == 'user']
    order = {e: i for i, e in enumerate(roles)}
    pool = users or refs
    return max(pool, key=lambda r: order[r])


def _who(subject):
    s = _ws(subject).lower()
    if s == 'current user':
        return 'user', True
    if s in ('assistant', 'the assistant'):          # v3: an annotated assistant subject is kept, never the user
        return 'assistant', True
    if s in PERSON_WORDS:
        return s, True
    return 'user', False                         # descriptive / mixed subjects: masked filler


def _row(task_key, row_id, family_id, source, messages, target, *, coverage, situation, obs=None, labels=None,
         expect=None, extra=None):
    spans = target.spans()
    r = dict(schema_version=ROLE_TASK_VERSION, contract_version=CONTRACT_VERSION, task_key=task_key,
             role=ROLE_TASK_CONTRACT[task_key]['role'], request_kind=ROLE_TASK_CONTRACT[task_key]['request_kind'],
             row_id=row_id, family_id=family_id, source=source, situation=situation,
             situation_basis='A_supplied' if source.get('situation_supplied') else 'not_supplied_unknown_source',
             messages=messages, target=target.text, spans=spans, coverage=coverage,
             terminal_supervised=coverage == 'complete', field_counts=field_counts(spans),
             observation_identity=obs.identity() if obs is not None else None, labels=labels or {}, expect=expect or {})
    if extra:
        r.update(extra)
    return r


# ------------------------------------------------------------------ assess.state  (A: X1_state)
def compile_state(fit_row, *, situation=None):
    u = json.loads(fit_row['messages'][-1]['content'])
    situation, sit_supplied = (situation, True) if situation else situation_of(u, fit_row.get('origin'))
    ch = json.loads(fit_row['chosen'])
    case_id = fit_row['origin']['case_id']
    ev = u['evidence']
    ctx, obs, label, unit = context(fit_row['fit_id'], case_id, ev, situation, sections=STATE_SECTIONS)
    roles, last = _roles(ev), ev[-1]['evidence_id']
    lines = {k: [] for k in STATE_SECTIONS}
    expect = dict(goal=None, claims=[], constraints=[], gaps=[])
    goal_seen = False
    for s in ch['states']:
        if s.get('annotation_status') not in (None, 'annotated'):
            continue
        kind, epi, prop = s['kind'], s['epistemic'], _clean(s['proposition'])
        if kind == 'unknown':
            t = Target().add('UNKNOWN: ', 'keyword').add(prop, 'unknown.text')
            lines['UNKNOWN'].append(t)
            expect['gaps'].append(prop[:200])
            continue
        if kind == 'goal' and not goal_seen and epi != 'inferred':   # v3: an inferred goal keeps its status as a CLAIM
            goal_seen = True
            lines['GOAL'].append(Target().add('GOAL: ', 'keyword').add(prop, 'goal.text'))
            expect['goal'] = prop[:200]
            continue
        cite = _pick_cite(s.get('evidence_refs') or [], roles, last)
        if cite is None:
            raise Refused('state without a citable evidence ref')
        if kind == 'constraint':
            t = Target().add('CONSTRAINT: ', 'keyword').add(prop, 'constraint.text').add(' | ').add(label[cite],
                                                                                                    'constraint.cite')
            lines['CONSTRAINT'].append(t)
            expect['constraints'].append(prop[:200])
            continue
        rk = KIND_A2R.get(kind)
        if rk is None:
            raise Refused('state kind %r has no runtime kind' % kind)
        who, who_sup = _who(s.get('subject', ''))
        user_said = roles[cite] == 'user'
        if epi == 'unknown':
            ak = 'unknown'
        elif epi == 'inferred':                       # v3: A's inferred status is kept (never upgraded by citation)
            ak = 'inferred'
        elif who == 'user' and not user_said:
            ak = 'inferred'
        else:
            ak = 'explicit' if cite == last else 'report'
        scope = SCOPE_A2R.get(_ws(s.get('scope', '')))
        t = Target().add('CLAIM: ', 'keyword').add(who, 'claim.who', who_sup).add(' | ').add(rk, 'claim.kind')
        t.add(': ').add('unspecified', 'claim.topic', False).add(' | ').add(prop, 'claim.value').add(' | ')
        t.add(ak, 'claim.assertion').add(' | ').add(scope or 'unknown', 'claim.scope', scope is not None).add(' | ')
        t.add('active', 'claim.validity', False).add(' | ').add(label[cite], 'claim.cite')
        lines['CLAIM'].append(t)
        expect['claims'].append(dict(subject=who if who_sup else None, kind=rk, value=prop[:200], assertion=ak,
                                     unit=unit[cite], scope=scope))
    tgt = Target()
    first = True
    for sec in STATE_SECTIONS:
        for t in lines[sec]:
            if not first:
                tgt.add('\n', 'sep')
            tgt.parts.extend(t.parts)
            first = False
    if first:
        raise Refused('no annotated state line')
    msgs = A3.messages(obs, None)
    src = _source(fit_row, 'X1_state', sit_supplied)
    return _row('assess.state', 'rt:' + fit_row['fit_id'], fit_row['family_id'], src, msgs, tgt, coverage='partial',
                situation=situation, obs=obs, labels=dict(evidence=label), expect=expect), (ctx, obs)


def _source(fit_row, task, situation_supplied=False):
    return dict(a_fit_id=fit_row['fit_id'], a_task=task, case_id=fit_row['origin'].get('case_id'),
                variant_kind=fit_row['origin'].get('variant_kind'), a_origin_type=fit_row['origin'].get('origin_type'),
                situation_supplied=situation_supplied)


# ------------------------------------------------------------------ assess.feedback  (A: X1_feedback)
def compile_feedback(fit_row, *, situation=None):
    u = json.loads(fit_row['messages'][-1]['content'])
    situation, sit_supplied = (situation, True) if situation else situation_of(u, fit_row.get('origin'))
    ch = json.loads(fit_row['chosen'])
    ev = u['evidence']
    case_id = fit_row['origin']['case_id']
    if u['query'].get('reaction_ref') != ev[-1]['evidence_id']:
        raise Refused('the reaction is not the current request')
    ctx, obs, label, unit = context(fit_row['fit_id'], case_id, ev, situation, sections=FEEDBACK_SECTIONS)
    roles = _roles(ev)
    closed = ch.get('kind') if ch.get('kind') in FEEDBACK_KINDS_CLOSED else None
    kind, kind_basis = (closed, 'a_closed_kind') if closed else (feedback_kind(ch.get('label')), 'b_whole_label_rule')
    if kind is None:
        kind_basis = 'masked_open_label'
    targets = ch.get('target_refs') or []
    if not targets:
        raise Refused('feedback without a target')
    tgt, expect = Target(), []
    for i, t in enumerate(targets):
        if roles.get(t) != 'assistant':
            raise Refused('feedback target %s is not an earlier reply' % t)
        if i:
            tgt.add('\n', 'sep')
        tgt.add('FEEDBACK: ', 'keyword').add(kind or 'unknown', 'feedback.kind', kind is not None).add(' | ')
        tgt.add(label[t], 'feedback.target').add(' | ').add('NOW', 'feedback.reaction')
        expect.append(dict(kind=kind, unit=unit[t]))
    # open semantics are KEPT (not trained into the closed kind): label, interpretation, causal / time fields
    src = dict(_source(fit_row, 'X1_feedback', sit_supplied), a_label=ch.get('label'), runtime_kind=kind,
               kind_basis=kind_basis, a_open=dict(label=ch.get('label'), interpretation=ch.get('interpretation'),
                                                  causal_effect_observed=ch.get('causal_effect_observed'),
                                                  time_scope=ch.get('time_scope')),
               a_candidate_target_refs_dropped=len(u['query'].get('candidate_target_refs') or []))
    return _row('assess.feedback', 'rt:' + fit_row['fit_id'], fit_row['family_id'], src, A3.messages(obs, None), tgt,
                coverage='partial', situation=situation, obs=obs, labels=dict(evidence=label),
                expect=dict(feedback=expect, open_label=ch.get('label'), interpretation=ch.get('interpretation'))), (ctx, obs)


# ------------------------------------------------------------------ assess.relation  (A: X1_relation)
def _claim(cid, value, refs, roles, last, unit, order_of, *, subject=None, kind=None, scope=None, epistemic=None):
    """A relation endpoint as a host claim. v2 (4.2): subject / kind / scope come from A when supplied, else they
    stay unknown ('unknown' subject never counts as the same subject: revision G12); assertion kind = A's epistemic
    when supplied, else host-derived from the citation roles (recorded as such); order = native evidence order."""
    now = last in refs
    src = [unit[r] for r in refs if r != last and r in unit]
    users = [r for r in refs if roles.get(r) == 'user']
    ak = {'explicit': 'explicit', 'report': 'report', 'inferred': 'inferred', 'unknown': 'unknown'}.get(epistemic)
    basis = 'a_epistemic' if ak else 'host_from_citation_roles'
    ak = ak or ('explicit' if now else 'report' if users else 'inferred')
    order = None if now or not src else max(order_of[r] for r in refs if r != last and r in order_of)
    who = _who(subject)[0] if subject and _who(subject)[1] else 'unknown'
    rk = KIND_A2R.get(kind or '')
    c = dict(claim_id=cid, subject=who, attribute=f'{rk}: unspecified' if rk else 'unspecified', value=_clean(value, 200),
             assertion_kind=ak, source_ids=[] if now else src, report_order=order,
             scope=SCOPE_A2R.get(_ws(scope or '')) or 'unknown', validity='active',
             relations=[dict(kind='current_request')] if now else [], order_basis='native',
             source_role='current_user' if (now or users) else 'unknown_supporter')
    return c, dict(subject='a' if who != 'unknown' else 'unknown', kind='a' if rk else 'unknown',
                   scope='a' if c['scope'] != 'unknown' else 'unknown', assertion=basis)


def compile_relation(fit_row, *, situation=None):
    u = json.loads(fit_row['messages'][-1]['content'])
    ch = json.loads(fit_row['chosen'])
    ev = u['evidence']
    case_id = fit_row['origin']['case_id']
    situation, sit_supplied = (situation, True) if situation else situation_of(u, fit_row.get('origin'))
    rel = RELATION_A2R.get(ch.get('label'))
    if rel is None and ch.get('label') not in UNSUPERVISED_RELATIONS:
        raise Refused('relation label %r has no runtime relation' % ch.get('label'))
    ctx, obs, label, unit = context(fit_row['fit_id'], case_id, ev, situation)
    roles, last = _roles(ev), ev[-1]['evidence_id']
    order_of = {e['evidence_id']: i for i, e in enumerate(ev)}
    q = u['query']
    old, old_basis = _claim('s_old', q['old_proposition'], ch.get('old_evidence_refs') or [], roles, last, unit, order_of,
                            subject=q.get('old_subject') or q.get('subject'), kind=q.get('old_kind') or q.get('kind'),
                            scope=q.get('old_scope'), epistemic=q.get('old_epistemic'))
    new, new_basis = _claim('c_new', q['new_proposition'], ch.get('new_evidence_refs') or [], roles, last, unit, order_of,
                            subject=q.get('new_subject') or q.get('subject'), kind=q.get('new_kind') or q.get('kind'),
                            scope=q.get('new_scope'), epistemic=q.get('new_epistemic'))
    if old['source_ids'] == [] and not old['relations']:
        raise Refused('old proposition has no evidence')
    pairs = [(0, old['claim_id'])]
    msgs, labs = A3.relate_messages(obs, None, pairs, [new], [old], obs.all_refs)
    sup = rel is not None
    # a plain A 'addition' has no faithful runtime relation: parse-valid masked filler, no supervised token (4.1)
    tgt = Target().add('REL: ', 'keyword', sup).add('C1 | S1', 'rel.pair', sup).add(' | ', 'syntax', sup)
    tgt.add(rel or 'unresolved', 'rel.relation', sup)
    src = dict(_source(fit_row, 'X1_relation', sit_supplied), a_label=ch.get('label'), confidence='not_annotated_omitted',
               a_scope_text=ch.get('scope'), a_time_basis=ch.get('time_basis'),
               claim_basis=dict(old=old_basis, new=new_basis))
    return _row('assess.relation', 'rt:' + fit_row['fit_id'], fit_row['family_id'], src, msgs, tgt,
                coverage='complete' if sup else 'none',
                situation=situation, obs=obs, labels=dict(evidence=label),
                expect=dict(relation=rel, a_label=ch.get('label'),
                            host_outcome='non_destructive' if ch.get('label') in UNSUPERVISED_RELATIONS else None,
                            pairs=[list(p) for p in pairs],
                            rel_labels=dict(C={str(k): v for k, v in labs['C'].items()}, S=dict(labs['S']))),
                extra=dict(claims=dict(old=[old], new=[new]))), (ctx, obs)


# ------------------------------------------------------------------ policy.judge  (A: concrete_fit = X2_applicability + X2_dependency)
def _prop_claim(p, roles, last, unit, order_of):
    kind = KIND_A2R.get(p['attribute'], p['attribute'])
    refs = [r for r in p.get('evidence') or [] if r in roles]
    now = last in refs
    src = [unit[r] for r in refs if r != last]
    who, _ = _who(p.get('subject_ref', ''))
    ak = {'explicit': 'explicit', 'report': 'report', 'unknown': 'unknown'}.get(p.get('status'), 'inferred')
    users = any(roles[r] == 'user' for r in refs)
    c = dict(claim_id=p['pid'], subject=who, attribute=kind, value=_clean(p.get('value') or p.get('text'), 200),
             assertion_kind=ak, source_ids=src, report_order=max((order_of[r] for r in refs if r != last), default=None),
             scope='session', validity='active', relations=[dict(kind='current_request')] if now else [],
             order_basis='native', source_role='current_user' if users else 'unknown_supporter', kind=kind)
    return c


INDEPENDENT_C_SOURCES = ('independent_review',)


def _status(dep, action):
    """C status of a needs/limits dependency from A's annotation only (v2, 4.3) -> (status, supervised, basis).
    violated iff A lists the proposition in violated_pids (a human label, but CO-ANNOTATED with y: basis
    'a_violated_pids_coannotated', never counted as independent C evidence); a per-prerequisite satisfaction is
    supervised only when A marks it satisfaction_source = independent_review; anything else is masked.
    y = 1 NEVER implies 'satisfied' (that would leak Y into C)."""
    # v3: an independently reviewed satisfaction comes FIRST (it is never derived from y or violated_pids)
    for pr in action.get('prerequisites') or []:
        if isinstance(pr, dict) and pr.get('pid') == dep['pid'] and pr.get('satisfaction') in STATUS_A2R \
                and pr.get('satisfaction_source') in INDEPENDENT_C_SOURCES:
            return STATUS_A2R[pr['satisfaction']], True, 'a_independent_review'
    if dep['pid'] in (action.get('violated_pids') or []):
        return 'violated', True, 'a_violated_pids_coannotated'
    for pr in action.get('prerequisites') or []:
        if isinstance(pr, dict) and pr.get('pid') == dep['pid'] and pr.get('satisfaction') in STATUS_A2R:
            return 'unknown', False, 'a_satisfaction_not_independent_masked'
    return 'unknown', False, 'not_annotated_masked'


def compile_policy(cf, *, situation=None):
    ev, case_id = cf['evidence'], cf['case_id']
    situation, sit_supplied = (situation, True) if situation else situation_of(cf)
    row_id = 'rt:cf:' + case_id
    ctx, obs, label, unit = context(row_id, case_id, ev, situation)
    roles, last = _roles(ev), ev[-1]['evidence_id']
    order_of = {e['evidence_id']: i for i, e in enumerate(ev)}
    used = {d['pid'] for d in cf['dependencies']}
    props = [p for p in cf['propositions'] if p.get('annotation_status', 'annotated') == 'annotated'
             and (p['attribute'] != 'relation_endpoint' or p['pid'] in used)]
    claims = [_prop_claim(p, roles, last, unit, order_of) for p in props]
    notes_text, s_labels, hard = PO.state_notes(claims, {}, obs.all_refs)
    s_of = {cid: s for s, cid in s_labels.items()}
    actions = [a for a in cf['actions'] if a.get('annotation_status', 'annotated') == 'annotated']
    cands = [(a['actor'], a['content']) for a in actions]
    if not cands:
        raise Refused('no candidate plan')
    msgs = PO.messages(PO.situation_note(situation), A3.recent_block(obs), notes_text, None, ctx.query, cands)
    tgt, expect, dropped, status_basis = Target(), {}, Counter(), Counter()
    by_aid = {}
    for d in cf['dependencies']:
        if d.get('annotation_status', 'annotated') == 'annotated':
            by_aid.setdefault(d['aid'], []).append(d)
    first = True
    for j, a in enumerate(actions, 1):
        pid = f'P{j}'
        deps = []
        for d in by_aid.get(a['aid'], []):
            rel = DEP_A2R.get(d['relation'])
            if rel is None:
                dropped['dep_relation_unmapped'] += 1; continue
            s = s_of.get(d['pid'])
            if s is None:
                dropped['dep_note_not_shown'] += 1; continue
            st, st_sup, basis = _status(d, a) if rel in PO.CONDITIONAL_DEPS else ('n/a', True, 'not_conditional')
            status_basis[basis] += 1
            deps.append((int(s[1:]), s, rel, st, st_sup))
        deps.sort()
        exp_deps = []
        for _, s, rel, st, st_sup in deps:
            if not first:
                tgt.add('\n', 'sep')
            first = False
            tgt.add('DEP ', 'keyword').add(pid + ': ', 'syntax').add(s, 'dep.ref').add(' | ').add(rel, 'dep.relation')
            tgt.add(' | ').add(st, 'dep.status', st_sup)
            exp_deps.append(dict(ref=s, relation=rel, status=st if st_sup else None))
        if a.get('runtime_y') in RUNTIME_Y and a.get('y_source') in INDEPENDENT_C_SOURCES:
            fits = a['runtime_y']                     # v3: A's independent Y incl. reviewed conditional (no mask)
        elif a.get('y') == 1:
            fits = 'yes'
        elif a.get('y') == 0:
            fits = 'no'
        elif a.get('unknown_type') == 'unobserved_prerequisite':
            fits = 'conditional'
        else:
            fits = None
        if not first:
            tgt.add('\n', 'sep')
        first = False
        # the FITS keyword only says "no more DEP lines for this plan" -- not annotated (A dependency coverage is partial)
        tgt.add('FITS', 'keyword.fits', False).add(' ' + pid + ': ', 'syntax')
        tgt.add(fits or 'conditional', 'fits.label', fits is not None).add(' | ')
        tgt.add(_clean(a.get('reason') or 'see notes', 200), 'fits.reason', bool(a.get('reason')))
        expect[pid] = dict(aid=a['aid'], fits=fits, deps=exp_deps, y=a.get('y'),
                           violated=[s_of[v] for v in a.get('violated_pids') or [] if v in s_of])
    src = dict(a_task='concrete_fit', case_id=case_id, a_protocol=cf.get('protocol'), variant_kind=cf.get('variant_kind'),
               candidate_pool_exhaustive=cf.get('candidate_pool_exhaustive'),
               unlabeled_is_irrelevant=cf.get('unlabeled_is_irrelevant'), situation_supplied=sit_supplied,
               prerequisite_annotations=sum(len(a.get('prerequisites') or []) for a in actions), dropped=dict(dropped),
               status_basis=dict(status_basis))
    return _row('policy.judge', row_id, cf['family_id'], src, msgs, tgt, coverage='partial', situation=situation, obs=obs,
                labels=dict(evidence=label, notes=s_labels),
                expect=dict(plans=expect, hard=sorted(hard)),
                extra=dict(candidates=[list(c) for c in cands], notes_labels=s_labels)), (ctx, obs)


# ------------------------------------------------------------------ round trip: runtime parser + consumer
def roundtrip(row, obs):
    """Parse the target with the runtime parser bound to the same observation, compare every SUPERVISED value with
    the annotation, and run the consumer. -> dict(ok, mismatches, parser, consumer). Format alignment only: never
    evidence of semantic capability."""
    k, mism, out = row['task_key'], [], {}
    if obs.sha() != digest(row['observation_identity']):
        mism.append('observation identity differs')
    if k in ('assess.state', 'assess.feedback'):
        env = A3.parse(row['target'], obs)
        st = env.state
        out['parser'] = dict(status=st['parser_status'], issues=env.receipt['issues'], dropped=env.receipt['dropped'])
        if st['parser_status'] != 'ok':
            mism.append('parser_status ' + st['parser_status'])
        if k == 'assess.state':
            e = row['expect']
            if e['goal'] is not None and st['fast']['goal'] != e['goal']:
                mism.append('goal')
            if st['fast']['constraints'] != e['constraints']:
                mism.append('constraints')
            if st['fast']['gaps'] != e['gaps']:
                mism.append('gaps')
            if len(st['claims']) != len(e['claims']):
                mism.append('claim count')
            for c, x in zip(st['claims'], e['claims']):
                got_unit = 'NOW' if any(r.get('kind') == 'current_request' for r in c['relations']) else (c['source_ids'] or [None])[0]
                for name, got, want in (('kind', c.get('kind'), x['kind']), ('value', c['value'], x['value']),
                                        ('assertion', c['assertion_kind'], x['assertion']), ('unit', got_unit, x['unit']),
                                        ('subject', c['subject'] if x['subject'] else None, x['subject']),
                                        ('scope', c['scope'] if x['scope'] else None, x['scope'])):
                    if got != want:
                        mism.append(f'claim {name}: {got!r} != {want!r}')
            notes = PO.state_notes(st['claims'], st['fast'], obs.all_refs)
            out['consumer'] = dict(validate_state='ok', notes=len(notes[1]), hard=len(notes[2]))
        else:
            fbs = env.receipt['feedback']
            want = row['expect']['feedback']
            if len(fbs) != len(want):
                mism.append('feedback count')
            acts = [dict(action_id=f'act:{u.unit_id}', reply_unit_id=u.unit_id, content=u.original_text)
                    for u in obs.recent if not u.is_current_user]
            now_unit = A3.SourceUnit(unit_id='NOW', order=None, original_text=obs.query, is_current_user=True,
                                     speaker_label='current user', source_role='current_user', native=True)
            reactions = []
            for fb, x in zip(fbs, want):
                if x['kind'] is not None and fb['kind'] != x['kind']:
                    mism.append(f"feedback kind {fb['kind']} != {x['kind']}")
                if fb['target'].get('unit_id') != x['unit'] or fb['target'].get('status') != 'bound_record':
                    mism.append('feedback target')
                if fb['source_ids'] != ['NOW']:
                    mism.append('feedback reaction not NOW')
                r = SS.reaction_v13(fb, now_unit, acts)
                if r is not None:
                    rr = r['relations'][0]
                    reactions.append(dict(kind=fb['kind'], target_status=rr['target_status'], targets=rr['targets']))
                    if rr['targets'] != [f"act:{x['unit']}"]:
                        mism.append('reaction target')
            out['consumer'] = dict(reactions=reactions, revision_kinds=sum(fb['kind'] in ('correct', 'update') for fb in fbs))
    elif k == 'assess.relation':
        e = row['expect']
        pairs = [tuple(p) for p in e['pairs']]
        labs = dict(C={int(k): v for k, v in e['rel_labels']['C'].items()}, S=dict(e['rel_labels']['S']))
        js, rec = A3.parse_relate(row['target'], pairs, labs)
        out['parser'] = rec
        if rec['issues'] or len(js) != 1 or (e['relation'] is not None and js[0]['relation'] != e['relation']):
            mism.append('relation parse')
        old, new = row['claims']['old'], row['claims']['new']
        units = [u.unit_id for u in obs.recent]
        merged, log = REV.revise_r2(old, new, js, delivered_ids=units)
        out['consumer'] = dict(log=[dict(op=x.get('op'), judged=x.get('judged'), guard=x.get('downgraded'))
                                    for x in log])
    elif k == 'policy.judge':
        cands = [tuple(c) for c in row['candidates']]
        plans, choice, rec = PO.parse(row['target'], row['notes_labels'], cands)
        out['parser'] = rec
        if rec['issues']:
            mism.append('policy issues: ' + ','.join(rec['issues']))
        for pid, x in row['expect']['plans'].items():
            p = plans.get(pid)
            if p is None:
                mism.append('plan missing ' + pid); continue
            if x['fits'] is not None and p['fits'] != x['fits']:
                mism.append(f"{pid} fits {p['fits']} != {x['fits']}")
            got = [(n['ref'], n['relation'], n['status']) for n in p['needs']]
            want = [(d['ref'], d['relation'], d['status']) for d in x['deps']]
            if [(g[0], g[1]) for g in got] != [(w[0], w[1]) for w in want] or any(
                    w[2] is not None and g[2] != w[2] for g, w in zip(got, want)):
                mism.append(pid + ' deps')
        dec = PO.gate(plans, choice, set(row['expect']['hard']))
        refused_y0 = [pid for pid, x in row['expect']['plans'].items() if x['y'] == 0]
        if any(pid not in dec['refused'] for pid in refused_y0):
            mism.append('gate admits an unacceptable plan')
        out['consumer'] = dict(mode=dec['mode'], plan_id=dec['plan_id'], refused=sorted(dec['refused']),
                               h1=sorted(p for p, w in dec['refused'].items() if w.startswith('H1')),
                               downgraded=sorted(dec['downgraded']))
    else:
        mism.append('unknown task key')
    out.update(ok=not mism, mismatches=mism)
    return out


# ------------------------------------------------------------------ token masks on the native body
def token_mask(tok, target_text, spans, *, terminal_supervised):
    """-> (body ids, per-token mask incl. the turn-end position, per-token field, straddling tokens: supervised
    characters lost because their token also covers a masked part). The body is tokenized exactly as
    native_encoder does (tok(text, add_special_tokens=False)); a token is supervised iff every character it covers is
    in a supervised span (a token straddling a masked part is masked)."""
    enc = tok(target_text, add_special_tokens=False, return_offsets_mapping=True)
    ids, offs = [int(x) for x in enc['input_ids']], enc['offset_mapping']
    sup = bytearray(len(target_text))
    fld = [None] * len(target_text)
    for s in spans:
        for i in range(s['start'], s['end']):
            sup[i] = 1 if s['supervised'] else 0
            fld[i] = s['field']
    mask, fields, straddled = [], [], 0
    for a, b in offs:
        a, b = int(a), int(b)
        ok = b > a and all(sup[a:b])
        straddled += int(b > a and not ok and any(sup[a:b]))
        mask.append(int(ok))
        lead = next((i for i in range(a, b) if not target_text[i].isspace()), a)   # field of the first visible char
        fields.append(fld[lead] if b > a else None)
    mask.append(int(bool(terminal_supervised)))
    fields.append('terminal')
    return ids, mask, fields, straddled


def encode_task(native, row, turn_end_id, context_limit):
    """One role-task row -> labels on the exact inference prompt (masked positions = -100). Raises on a body that
    differs from the plain tokenization, a control token in the body, or a sequence over the cap (no truncation)."""
    specials = set(native.tok.all_special_ids)
    prompt = native.chat_ids(row['messages'])
    ids, mask, fields, straddled = token_mask(native.tok, row['target'], row['spans'],
                                              terminal_supervised=row['terminal_supervised'])
    plain = [int(x) for x in native.tok(row['target'], add_special_tokens=False)['input_ids']]
    if ids != plain:
        raise C.ContractError(row['row_id'] + ': offset tokenization differs from the training body')
    if not ids or any(t in specials for t in ids):
        raise C.ContractError(row['row_id'] + ': body empty or contains a control token')
    body = ids + [turn_end_id]
    full = prompt + body
    if len(full) > context_limit:
        raise C.ContractError(row['row_id'] + ': sequence exceeds the cap; no truncation')
    labels = [-100] * len(prompt) + [t if m else -100 for t, m in zip(body, mask)]
    per_field = Counter(f for f, m in zip(fields, mask) if m)
    return dict(row_id=row['row_id'], task_key=row['task_key'], family_id=row['family_id'], input_ids=full,
                labels=labels, body_fields=fields, prompt_tokens=len(prompt), body_tokens=len(body),
                supervised_tokens=sum(mask), straddled_tokens=straddled, supervised_by_field=dict(per_field),
                masked_by_field=dict(Counter(f for f, m in zip(fields, mask) if not m)))


# ------------------------------------------------------------------ the contract (frozen with A; both sides receipt)
ROLE_TASK_CONTRACT = {
    'assess.state': dict(
        role='assessment', request_kind='assess', builder='assess3.messages(assess3.observe(ctx, [], {}, '
        'sections=STATE_SECTIONS), records_text=None)', sections=list(STATE_SECTIONS),
        output='a3 lines: GOAL / CLAIM / CONSTRAINT / UNKNOWN', parser='assess3.parse (strict, bound to the observation)',
        consumer='contracts.validate_state(nac-state-v13) -> policy.state_notes',
        a_sources=['v0.2 X1_state', 'capability-fields-v2 state_attribution.* / state.goal_extraction (same fields)'],
        a_fields_required=['states[].kind', 'states[].epistemic', 'states[].subject', 'states[].proposition',
                           'states[].evidence_refs', 'situation (who wrote supporter turns)'],
        supervised=['keyword (line type = A kind)', 'goal.text', 'claim.who (current user / a named person)',
                    'claim.kind', 'claim.value', 'claim.assertion', 'claim.scope (session only)', 'claim.cite',
                    'constraint.text', 'constraint.cite', 'unknown.text'],
        masked=['claim.topic (not annotated)', 'claim.validity (not annotated)', 'claim.scope (other A scope texts)',
                'claim.who (descriptive subjects)', 'terminal'],
        b_maps=dict(kind=KIND_A2R, scope=SCOPE_A2R, assertion='A inferred / unknown kept as given (v3); otherwise '
                    'explicit iff the cited event is the current request, report iff an earlier user turn, inferred iff '
                    'no user turn is cited for a user subject',
                    subject='current user -> user; assistant -> assistant (v3); named person words kept; others masked',
                    citation='the latest user evidence among A refs (NOW first); one citation per line (a3 format) -- '
                             'an object whose meaning needs several citations stays WITHHELD (interface gap, v3)',
                    first_goal='GOAL line (explicit goals only); later or inferred goals are CLAIM goal lines (v3)'),
        coverage='partial', evaluation='per line: kind, subject, epistemic, value, cited event vs A annotation; '
        'parser_status; line count (omission bias diagnostic)'),
    'assess.feedback': dict(
        role='assessment', request_kind='assess', builder='assess3.messages(observe(..., sections=FEEDBACK_SECTIONS))',
        sections=list(FEEDBACK_SECTIONS), output='FEEDBACK: <kind> | R<n> | NOW (one line per target)',
        parser='assess3.parse -> receipt.feedback', consumer='slowstate.reaction_v13 (accept/reject/report_result); '
        'correct/update -> revision path', a_sources=['v0.2 X1_feedback', 'capability-fields-v2 feedback.attribution'],
        a_fields_required=['kind (closed: accept|reject|correct|update|report_result|unknown)', 'label (open, kept)',
                           'interpretation (open, kept)', 'target_refs', 'reaction_ref == current request', 'situation'],
        supervised=['feedback.target (the reply reacted to)', 'feedback.reaction (NOW)',
                    'feedback.kind = A closed kind when supplied, else when the open label maps by FEEDBACK_RULES'],
        masked=['feedback.kind when neither a closed kind nor a whole-label rule applies', 'terminal'],
        kept_not_trained=['open label', 'interpretation', 'causal_effect_observed', 'time_scope (row source + expect)'],
        b_maps=dict(feedback_rules=[(k, rx.pattern) for k, rx in FEEDBACK_RULES], multi_target='one line per target'),
        prompt_differences=['A candidate_target_refs are not shown (the runtime does not give them)'],
        coverage='partial', evaluation='target attribution accuracy; kind accuracy on mapped labels'),
    'assess.relation': dict(
        role='assessment', request_kind='relate', builder='assess3.relate_messages(obs, None, pairs, new, old, refs)',
        output='REL: C1 | S1 | <relation>', parser='assess3.parse_relate (offered pairs only)',
        consumer='revision.revise_r2 (r2.1 guards G1-G12)', a_sources=['v0.2 X1_relation', 'case objects relations[]'],
        a_fields_required=['label (plain addition only with a subtype: addition_independent|addition_refinement|'
                           'addition_coexisting|addition_undetermined)', 'old_evidence_refs', 'new_evidence_refs',
                           'old/new proposition', 'old/new subject', 'old/new kind', 'old/new scope', 'old/new epistemic',
                           'time_basis'],
        supervised=['rel.pair', 'rel.relation (labels with a faithful runtime relation)'],
        masked=['every token of a plain addition row (no faithful runtime relation; scored by host outcome)'],
        b_maps=dict(relation=RELATION_A2R, unsupervised=list(UNSUPERVISED_RELATIONS),
                    endpoints='subject / kind / scope from A when supplied, else unknown / unspecified / unknown; '
                              'assertion from A epistemic, else host-derived from citation roles (recorded)',
                    confidence='not annotated -> omitted (G10 inactive for these rows)'),
        prompt_differences=['endpoint attribute "unspecified" and subject "unknown" when A gives none (never invented)'],
        coverage='complete (mapped label) | none (plain addition)',
        evaluation='relation accuracy on mapped labels; host outcome (destructive vs non-destructive) for all rows'),
    'policy.judge': dict(
        role='policy', request_kind='policy', builder='policy.messages(situation_note, recent_block, state_notes, '
        'None, query, candidates)', output='DEP P<n>: S<m> | <relation> | <status> ... FITS P<n>: <fits> | <reason>',
        parser='policy.parse(text, labels, candidates)', consumer='policy.gate (H1-H4)',
        a_sources=['v0.2 concrete_fit (= X2_applicability + X2_dependency, case level)',
                   'capability-fields-v2 plan.acceptability / plan.dependency'],
        a_fields_required=['actions[].actor/content/y/unknown_type/violated_pids/reason', 'dependencies[].relation',
                           'propositions[]', 'prerequisites (needs slot)', 'situation'],
        supervised=['dep.ref', 'dep.relation', 'dep.status (A violated_pids / A independently reviewed prerequisite satisfaction only)',
                    'fits.label', 'fits.reason'],
        masked=['keyword.fits (only encodes "no more DEP lines")', 'dep.status when not derivable',
                'fits.label when y is unknown without an unknown_type', 'CHOOSE (not annotated; not written)', 'terminal'],
        b_maps=dict(dep=DEP_A2R, fits='A runtime_y (yes|no|conditional) with y_source=independent_review (v3); else '
                    'y=1 yes, y=0 no, unknown+unobserved_prerequisite conditional',
                    status='A prerequisites[{pid, satisfaction, satisfaction_source=independent_review}] first (v3); '
                           'else violated iff pid in A violated_pids (co-annotated with y: not independent C evidence); '
                           'otherwise masked -- y=1 never implies satisfied'),
        gaps=['needs (prerequisite) has no A source: prerequisites[] is empty in every v0.2 action',
              'CHOOSE has no A source'],
        coverage='partial', evaluation='fits accuracy; dependency relation/status accuracy; gate refusal of y=0'),
    'generate.reply': dict(
        role='generator', request_kind='final', builder='pipeline.ComposedTurn.final_messages (render.final_messages)',
        output='the reply', parser=None, consumer='user', a_sources=['R2 reply rows (existing reader/fit path)'],
        supervised=['reply tokens (existing generator objective)'], masked=[], coverage='complete',
        evaluation='blind reply quality (A); not compiled by this bridge'),
}


def contract_digest():
    return digest(dict(version=CONTRACT_VERSION, tasks=ROLE_TASK_CONTRACT, row=ROLE_TASK_VERSION))
