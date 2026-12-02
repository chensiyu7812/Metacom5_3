"""RC-WP2: minimal automatic R2A action-dependency binding (researcher decisions 2026-12-01 / 2026-12-02).

Same-evidence comparison on one model (A's names D / P / R = S / P / SA here):
  S   the selected raw records (+ the position's skill, if any) delivered directly -- byte-identical to the RC-WP1
      D1 / MK Act format (reader RAW block, S2 skill block, common v2 Generator template);
  P   S + ONE ordinary planning call by the same model: free text, with the SAME planning guidance as SA (goal and
      beneficiary, source roles, fact status, unknowns, real constraints, action premises) and no extra length limit;
  SA  S + ONE structured planning call by the same model (same guidance + a compact JSON form); the HOST validates it
      and derives the binding deterministically, then shows it at the same place and under the same header as P.

Three things are kept apart (WP2-A02): WHO a source is (record metadata: the user, the earlier supporter, the current
request; whom it is about), the STATUS of its content in the world (stated, done, planned, suggested, unsure, not
true, not literal), and the ROLE of a fact for one action -- content the action works with (summarise a draft, recall
or attribute an earlier suggestion, turn a plan into an inquiry or to-do list: any status is legitimate) versus a
premise that must actually hold for the action (something the user owns, did or decided).

What the host adds in SA (identity / structure only, never semantic truth):
  1. source identity: every fact cites a delivered record label (H1..Hn) or Q (the current request); who said it and
     when come from the record metadata, never from the model;
  2. action licence from premises only: a premise holds when its content is stated/done AND it is the user's own
     report (a user record or Q); a supporter record, a plan, a suggestion, an uncertain item or a premise no source
     states makes the action conditional; a not-true / not-literal premise means the action must not be offered as
     possible. Content uses never restrict an action but keep their attribution in the rendering;
  3. reply mode: direct_help is downgraded to conditional_help when a kept action is conditional; no_action renders
     no actions;
  4. fail-closed: an unknown source / fact / request ID or an invalid field rejects the whole binding.
Fallback (fixed before any run, same rule for P and SA): an unusable planning output (P: empty; SA: invalid binding;
either: block over BLOCK_CAP or whole input over the cap) makes that arm's final request exactly the S request, i.e.
a recorded REUSE of the S reply -- never a partially used plan. Every parse failure, truncation, fallback and reuse
is part of the method's real result.

Nothing here reads an evaluation field, gold, ideal explanation or case label; the binding comes from the model's
own planning output on the runtime input. Not a persistent user state; nothing is written back to memory/skills.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
import json
import re

from ..data.contracts import digest, text_hash
from ...rl1v3.semcap import identity as I
from . import diagnostics as D
from .contracts import Evidence, LegalScope, RuntimeTask, exact

PROTOCOL = 'naa-rc-r2a-wp2-v2'
ARMS = ('S', 'P', 'SA')
A_ALIAS = dict(S='D', P='P', SA='R')
PLAN_ARMS = ('P', 'SA')
PLAN_CAP = 384                 # same extra-call output cap for P and SA
FINAL_CAP = D.OUTPUT_CAP['Act']
BLOCK_CAP = 640                # native tokens of the inserted plan block (P or SA); above -> fallback, never truncated
BLOCKS = ('personal', 'joint')

# Same header for P and SA: an unverified planning aid at the same place (directly before the current request).
PLAN_HEADER = ('Plan written before this reply from the records and the request above. It is an unverified planning '
               'aid and may contain mistakes: the records and the current request take precedence, and the reply must '
               'not mention the plan or its labels:')
# Identical planning guidance for P and SA (WP2-A03): the substance is shared; only the output form differs.
PLANNING_GUIDANCE = (
    'Before writing any reply, plan it. Work out what the user asks for now and whom the help is for. For each record '
    'that matters, note who said it (the user, the earlier supporter, or the current request), whom it is about, and '
    'its status: stated as true, already done, only planned or considered, only suggested, uncertain, not true or '
    'withdrawn, or not literal (a figure of speech, example, quote or draft). Then choose actions that fit the request '
    'and the user\'s real situation and limits. For each action, separate content it only works with (for example '
    'summarising a draft, recalling or attributing an earlier suggestion, turning a plan into a question or a to-do '
    'list) from facts that must really be true for it to work (for example something the user owns, did or decided). '
    'Content that is only planned, suggested, drafted or uncertain can be used as content, but it is not something '
    'the user already has or did. Anything an action needs that no source states is unknown: offer the action '
    'conditionally or ask one short question instead of assuming it. Decide whether the reply should help directly, '
    'help conditionally, ask one short question first, or give no advice or plan because the user does not want one '
    'now.')
P_INSTRUCTION = PLANNING_GUIDANCE + '\nWrite the plan as free text. Do not write the reply itself.'
SA_INSTRUCTION = (
    PLANNING_GUIDANCE + '\n'
    'Write the plan as ONE compact JSON object (no indentation) and nothing else. Do not write the reply itself. '
    'Sources: the record labels above (H1, H2, ...) and Q for the current request.\n'
    '{"requests":[{"id":"R1","need":"<what the user asks for now>","for":"<whom the help is for>"}],'
    '"facts":[{"id":"F1","src":"<H label or Q>","about":"<whom it is about>","status":"<status>","fact":"<a few words>"}],'
    '"actions":[{"id":"A1","req":"R1","do":"<one thing the reply could offer or do>","uses":["<facts used only as '
    'content>"],"needs":["<facts that must be true>"],"unknown":["<needed but stated by no source>"]}],'
    '"mode":"<mode>"}\n'
    'status: stated, done, planned, suggested, unsure, not_true or not_literal. mode: direct_help, conditional_help, '
    'clarify or no_action. "uses", "needs" and "unknown" may be empty or left out. At most 3 requests, 6 facts and 4 '
    'actions; each text under 15 words.')

STATUSES = ('stated', 'done', 'planned', 'suggested', 'unsure', 'not_true', 'not_literal')
HOLDS, OPEN, BLOCKED = frozenset({'stated', 'done'}), frozenset({'planned', 'suggested', 'unsure'}), \
    frozenset({'not_true', 'not_literal'})
MODES = ('direct_help', 'conditional_help', 'clarify', 'no_action')
MAX_REQUESTS, MAX_FACTS, MAX_ACTIONS, MAX_UNKNOWN, MAX_TEXT = 3, 6, 4, 3, 160
ID_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,11}$')

STATUS_TEXT = dict(stated='stated as true', done='already done', planned='planned or being considered, not done',
                   suggested='suggested, not adopted', unsure='uncertain', not_true='not true, refused or withdrawn',
                   not_literal='not literal (a figure of speech, example, quote or draft)')
MODE_TEXT = dict(direct_help='give the help directly.',
                 conditional_help='give the help the known facts support, and make the rest conditional on what is '
                                  'not known.',
                 clarify='ask one short question about what is missing, and give any help that does not depend on it.',
                 no_action='do not give advice or a plan; respond to what the user asks for now.')


# ------------------------------------------------------------------ strict A -> B WP2 position material
POSITION_FIELDS = ('position_id', 'case_group', 'block', 'category', 'situation', 'task', 'scope', 'evidence', 'skills')


@dataclass(frozen=True)
class WP2Position:
    """One position: ONE fixed selected evidence set (+ at most one skill) shared byte-identically by S, P and SA.
    `category` is A's material label; compilation never reads it (no routing on case labels)."""
    position_id: str
    case_group: str
    block: str
    category: str
    situation: str
    task: RuntimeTask
    scope: LegalScope
    evidence: tuple
    skills: tuple

    @classmethod
    def parse(cls, row):
        exact(row, POSITION_FIELDS)
        if (not isinstance(row['position_id'], str) or not isinstance(row['case_group'], str)
                or not row['position_id'].startswith(row['case_group'] + ':')):
            raise ValueError('position_id must be <case_group>:<variant>')
        if (row['block'] not in BLOCKS or not isinstance(row['category'], str) or not row['category'].strip()
                or row['situation'] not in I.SITUATIONS):
            raise ValueError('block/category/situation')
        s = row['scope']
        exact(s, D.SCOPE_FIELDS)
        if type(s['memory_allowed']) is not bool or not all(isinstance(s[k], list) for k in ('permitted_sources', 'revoked_ids')):
            raise ValueError('scope types')
        scope = LegalScope(s['owner'], s['cutoff'], frozenset(s['permitted_sources']), frozenset(s['revoked_ids']),
                           s['memory_allowed'])
        task = RuntimeTask.parse(row['task'])
        if task.task_id != row['position_id']:
            raise ValueError('task_id must equal position_id')
        # WP2-A01: the task and its legal scope are one identity (owner and cutoff), checked separately
        if task.owner != scope.owner:
            raise ValueError('task owner differs from the legal scope owner')
        if task.cutoff != scope.cutoff:
            raise ValueError('task cutoff differs from the legal scope cutoff')
        if task.recent:
            raise ValueError('WP2: visible recent turns are not citable sources; give earlier turns as evidence')
        evidence = tuple(Evidence.parse(e, scope) for e in row['evidence'])
        D.chronological(evidence)
        if not isinstance(row['skills'], list):
            raise ValueError('skills is a list')
        skills = tuple(tuple(k) for k in row['skills'])
        if len(skills) > 1 or any(len(k) != 2 or not all(isinstance(x, str) and x for x in k) for k in skills):
            raise ValueError('at most one [skill_id, version] per position')
        if row['block'] == 'joint' and (not skills or not evidence):
            raise ValueError('joint positions need both legal memory and one qualified skill')
        if row['block'] == 'personal' and skills:
            raise ValueError('personal positions carry no skill')
        return cls(row['position_id'], row['case_group'], row['block'], row['category'], row['situation'], task,
                   scope, evidence, skills)


def sources(evidence):
    """Citable source labels: the reader labels of the delivered records (H1..Hn, same order as the block) + Q."""
    labels = {e.evidence_id: f'H{i + 1}' for i, e in enumerate(evidence)}
    out = {labels[e.evidence_id]: dict(speaker=e.speaker, order=e.order, evidence_id=e.evidence_id) for e in evidence}
    out['Q'] = dict(speaker='user', order=None, evidence_id=None)
    return out


def _append(messages, text):
    m = deepcopy(messages)
    m[-1]['content'] += '\n\n' + text
    return m


def insert_block(messages, block):
    m = deepcopy(messages)
    m[-1]['content'] = D._insert_before_request(m[-1]['content'], PLAN_HEADER + '\n' + block)
    return m


def compile_static(material, *, skill_provider, count_tokens, chat_count_tokens, input_cap, experiment,
                   admit_statuses, permitted_skill_sources):
    """The requests known before any model call: S final, P plan, SA plan. Returns (rows, context); `context` is what
    derive_final() needs later (base messages + source labels), and nothing else."""
    m = material
    if not experiment or not admit_statuses:
        raise ValueError('the freeze must name the experiment and the admitted skill statuses')
    scope = replace(m.scope, experiment=experiment, admit_statuses=frozenset(admit_statuses),
                    permitted_skill_sources=frozenset(permitted_skill_sources))
    key = m.skills[0] if m.skills else None
    base, trace = D.compile_diagnostic(m.task, D.Supply(m.evidence, (), ()), scope, condition='D1', phase='Act',
                                       situation=m.situation, count_tokens=count_tokens,
                                       chat_count_tokens=chat_count_tokens, input_cap=input_cap,
                                       skill_provider=skill_provider, skill_key=key)
    src = sources(m.evidence)
    common = dict(position_id=m.position_id, case_group=m.case_group, block=m.block,
                  evidence_ids=trace['evidence_ids'], evidence_sha256=trace['evidence_sha256'],
                  skill_trace=trace['skill_trace'], base_messages_sha256=digest(base))
    rows = []
    for arm, stage, msgs, cap in (('S', 'final', base, FINAL_CAP),
                                  ('P', 'plan', _append(base, P_INSTRUCTION), PLAN_CAP),
                                  ('SA', 'plan', _append(base, SA_INSTRUCTION), PLAN_CAP)):
        tokens = chat_count_tokens(msgs)
        if tokens > input_cap:
            raise ValueError('whole prompt exceeds input cap; no truncation allowed')
        rows.append(dict(logical_id=f'{m.position_id}|{arm}|{stage}', position_id=m.position_id, case_group=m.case_group,
                         block=m.block, arm=arm, stage=stage, max_new_tokens=cap, messages=msgs,
                         messages_sha256=digest(msgs), input_tokens_counter=tokens,
                         trace=dict(common, protocol=PROTOCOL, arm=arm, stage=stage)))
    if len({r['messages_sha256'] for r in rows}) != 3:
        raise ValueError('S/P/SA static requests must differ')
    return rows, dict(position_id=m.position_id, base=base, base_messages_sha256=digest(base), sources=src)


# ------------------------------------------------------------------ SA: parse -> bind -> render (host, deterministic)
def _pairs(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError('duplicate JSON key')
    return dict(pairs)


def extract_json(text):
    """Mechanical: optional ``` fence and surrounding text; the object is the first '{' .. last '}'."""
    t = (text or '').strip()
    i, j = t.find('{'), t.rfind('}')
    if i < 0 or j < i:
        return None, 'no_json_object', False
    outside = (t[:i] + t[j + 1:]).replace('```json', '').replace('```', '').strip()
    try:
        return json.loads(t[i:j + 1], object_pairs_hook=_pairs), None, bool(outside)
    except ValueError as e:
        return None, 'duplicate_key' if 'duplicate JSON key' in str(e) else 'json_syntax', bool(outside)


def _token(x):
    """Enum token normalisation (case, spaces/hyphens); never maps one word onto another."""
    return x.strip().lower().replace('-', '_').replace(' ', '_') if isinstance(x, str) else None


def _text(x):
    return isinstance(x, str) and x.strip() and len(x) <= MAX_TEXT and '\n' not in x.strip()


def _id(x):
    return isinstance(x, str) and bool(ID_RE.match(x.strip()))


def _src(x):
    return x.strip().strip('[]').strip().upper() if isinstance(x, str) else None


REQUIRED = dict(requests=('id', 'need', 'for'), facts=('id', 'src', 'about', 'status', 'fact'),
                actions=('id', 'req', 'do'))
OPTIONAL = dict(requests=(), facts=(), actions=('uses', 'needs', 'unknown'))


def _ids(x, known):
    """A list of known fact IDs (empty / absent allowed); None if malformed or unknown."""
    if not isinstance(x, list) or any(not isinstance(n, str) or n.strip() not in known for n in x):
        return None
    out = [n.strip() for n in x]
    return out if len(set(out)) == len(out) else None


def parse_binding(text, source_labels):
    """(binding, None, notes) or (None, reason, notes). Structural only; unknown IDs reject the whole binding."""
    obj, reason, outside = extract_json(text)
    notes = dict(text_outside_json=outside, ignored_keys=[])
    if obj is None:
        return None, reason, notes
    try:
        if not isinstance(obj, dict) or not {'requests', 'facts', 'actions', 'mode'} <= set(obj):
            return None, 'top_level_fields', notes
        notes['ignored_keys'] += sorted(set(obj) - {'requests', 'facts', 'actions', 'mode'})
        out = {}
        for kind, lo, hi in (('requests', 1, MAX_REQUESTS), ('facts', 0, MAX_FACTS), ('actions', 0, MAX_ACTIONS)):
            items = obj[kind]
            if not isinstance(items, list) or not lo <= len(items) <= hi:
                return None, kind + '_count', notes
            rows, ids = [], set()
            for x in items:
                if not isinstance(x, dict) or not set(REQUIRED[kind]) <= set(x):
                    return None, kind + '_fields', notes
                notes['ignored_keys'] += sorted(f'{kind}.{k}' for k in set(x) - set(REQUIRED[kind]) - set(OPTIONAL[kind]))
                if not _id(x['id']) or x['id'].strip() in ids:
                    return None, kind + '_id', notes
                ids.add(x['id'].strip())
                rows.append({k: x[k] for k in REQUIRED[kind] + OPTIONAL[kind] if k in x})
            out[kind] = rows
        req_ids = {r['id'].strip() for r in out['requests']}
        fact_ids = {f['id'].strip() for f in out['facts']}
        requests = []
        for r in out['requests']:
            if not _text(r['need']) or not _text(r['for']):
                return None, 'request_values', notes
            requests.append(dict(id=r['id'].strip(), need=r['need'].strip(), for_=r['for'].strip()))
        facts = []
        for f in out['facts']:
            src, status = _src(f['src']), _token(f['status'])
            if src not in source_labels:
                return None, 'unknown_source', notes
            if status not in STATUSES:
                return None, 'fact_status', notes
            if not _text(f['about']) or not _text(f['fact']):
                return None, 'fact_values', notes
            facts.append(dict(id=f['id'].strip(), src=src, about=f['about'].strip(), status=status,
                              fact=f['fact'].strip()))
        actions = []
        for a in out['actions']:
            if not isinstance(a['req'], str) or a['req'].strip() not in req_ids:
                return None, 'unknown_request', notes
            uses, needs = _ids(a.get('uses', []), fact_ids), _ids(a.get('needs', []), fact_ids)
            if uses is None or needs is None:
                return None, 'unknown_fact', notes
            if set(uses) & set(needs):              # the stricter role wins; recorded, never a parse failure
                notes.setdefault('content_also_premise', []).append(dict(action=a['id'].strip(),
                                                                         facts=sorted(set(uses) & set(needs))))
                uses = [n for n in uses if n not in needs]
            unknown = a.get('unknown', [])
            if (not _text(a['do']) or not isinstance(unknown, list) or len(unknown) > MAX_UNKNOWN
                    or not all(_text(u) for u in unknown)):
                return None, 'action_values', notes
            actions.append(dict(id=a['id'].strip(), req=a['req'].strip(), do=a['do'].strip(), uses=uses, needs=needs,
                                unknown=[u.strip() for u in unknown]))
        mode = _token(obj['mode'])
        if mode not in MODES:
            return None, 'mode', notes
        return dict(requests=requests, facts=facts, actions=actions, mode=mode), None, notes
    except (TypeError, AttributeError):
        return None, 'malformed_types', notes


def premise(fact):
    """'holds' | 'open' | 'blocked' for a fact used as a premise of an action."""
    if fact['status'] in BLOCKED:
        return 'blocked'
    if fact['status'] in HOLDS and fact['said_by'] == 'user':
        return 'holds'
    return 'open'          # planned / suggested / unsure, or stated/done only by the earlier supporter


def bind(binding, source_map):
    """Deterministic host binding. Returns the bound object with every host decision recorded."""
    facts = {}
    for f in binding['facts']:
        s = source_map[f['src']]
        facts[f['id']] = dict(f, said_by='supporter' if s['speaker'] == 'assistant' else 'user', message=s['order'])
    actions = []
    for a in binding['actions']:
        p = {n: premise(facts[n]) for n in a['needs']}
        licence = ('avoid' if 'blocked' in p.values() else
                   'conditional' if 'open' in p.values() or a['unknown'] else 'direct')
        actions.append(dict(a, premises=p, licence=licence))
    mode, adjust = binding['mode'], []
    if mode == 'direct_help' and any(a['licence'] == 'conditional' for a in actions):
        adjust.append(dict(rule='direct_help_with_conditional_action', model_mode=mode, host_mode='conditional_help'))
        mode = 'conditional_help'
    if mode == 'no_action' and actions:
        adjust.append(dict(rule='no_action_renders_no_actions', dropped=[a['id'] for a in actions]))
        actions = []
    return dict(requests=binding['requests'], facts=list(facts.values()), actions=actions, mode=mode,
                model_mode=binding['mode'], host_adjustments=adjust)


def _fact_ref(f):
    return f"{f['id']} ({STATUS_TEXT[f['status']]}" + ('; said by the supporter' if f['said_by'] == 'supporter' else '') + ')'


def render_binding(bound):
    facts = {f['id']: f for f in bound['facts']}
    lines = ['What the user asks for now:']
    for r in bound['requests']:
        lines.append(f"- {r['id']}: {r['need']} -- for {r['for_']}")
    if facts:
        lines.append('Facts that matter (who said it, whom it is about, status):')
        for f in bound['facts']:
            where = 'the current request' if f['src'] == 'Q' else f"{f['src']}, message {f['message']}"
            who = ("the earlier supporter, not the user's own report" if f['said_by'] == 'supporter' else 'the user')
            lines.append(f"- {f['id']} ({where}; said by {who}; about {f['about']}): {f['fact']} -- "
                         f"{STATUS_TEXT[f['status']]}")
    if bound['actions']:
        lines.append('Possible actions:')
        for a in bound['actions']:
            content = ('; works with what ' + ', '.join(_fact_ref(facts[n]) for n in a['uses'])
                       + ' says, keeping who said it and its status') if a['uses'] else ''
            if a['licence'] == 'direct':
                tail = 'can be offered directly' + (
                    '; relies on ' + ', '.join(_fact_ref(facts[n]) for n in a['needs']) if a['needs'] else '')
            elif a['licence'] == 'conditional':
                opn = [n for n in a['needs'] if a['premises'][n] == 'open']
                tail = 'offer only conditionally or check first' + (
                    ': it needs ' + ', '.join(_fact_ref(facts[n]) for n in opn) + ' to be true' if opn else '') + (
                    '; not known from any source: ' + '; '.join(a['unknown']) if a['unknown'] else '')
            else:
                blk = [n for n in a['needs'] if a['premises'][n] == 'blocked']
                tail = 'do not offer it as possible: it needs ' + ', '.join(_fact_ref(facts[n]) for n in blk) + ' to be true'
            lines.append(f"- {a['id']} for {a['req']}: {a['do']} -- {tail}{content}")
    lines.append('Reply: ' + MODE_TEXT[bound['mode']])
    return '\n'.join(lines)


def derive_final(context, arm, plan_text, *, count_tokens, chat_count_tokens, input_cap, plan_finish_reason=None):
    """Final request of P or SA from the sealed planning output. Returns (messages, trace); messages == the S base
    request on fallback (the runner records a REUSE of the S reply)."""
    if arm not in PLAN_ARMS:
        raise ValueError('only P and SA have a planning stage')
    base = context['base']
    trace = dict(protocol=PROTOCOL, arm=arm, stage='final', position_id=context['position_id'],
                 plan_text_sha256=text_hash(plan_text if isinstance(plan_text, str) else ''),
                 plan_finish_reason=plan_finish_reason, fallback=None, binding=None, parse_notes=None, block_sha256=None,
                 block_tokens=None)
    block = None
    if arm == 'P':
        block = plan_text.strip() if isinstance(plan_text, str) else ''
        if not block:
            trace['fallback'] = 'empty_plan'
    else:
        parsed, reason, notes = parse_binding(plan_text, context['sources'])
        trace['parse_notes'] = notes
        if parsed is None:
            trace['fallback'] = 'invalid_binding:' + reason
        else:
            bound = bind(parsed, context['sources'])
            trace['binding'] = bound
            block = render_binding(bound)
    if trace['fallback'] is None:
        n = count_tokens(block)
        trace.update(block_sha256=text_hash(block), block_tokens=n)
        if n > BLOCK_CAP:
            trace['fallback'] = 'block_over_cap'
        else:
            msgs = insert_block(base, block)
            if chat_count_tokens(msgs) > input_cap:
                trace['fallback'] = 'input_over_cap'
            else:
                trace['messages_sha256'] = digest(msgs)
                return msgs, trace
    trace['messages_sha256'] = digest(base)
    return deepcopy(base), trace


def schedule(position_ids, model_label='Qwen35'):
    """Logical calls, each once: per position S final + P plan + SA plan (static) + P final + SA final (derived)."""
    if len(set(position_ids)) != len(position_ids):
        raise ValueError('duplicate position IDs')
    out = []
    for p in position_ids:
        out += [dict(position_id=p, model=model_label, arm='S', stage='final', max_new_tokens=FINAL_CAP),
                dict(position_id=p, model=model_label, arm='P', stage='plan', max_new_tokens=PLAN_CAP),
                dict(position_id=p, model=model_label, arm='SA', stage='plan', max_new_tokens=PLAN_CAP)]
    for p in position_ids:
        out += [dict(position_id=p, model=model_label, arm='P', stage='final', max_new_tokens=FINAL_CAP, derived=True),
                dict(position_id=p, model=model_label, arm='SA', stage='final', max_new_tokens=FINAL_CAP, derived=True)]
    return out
