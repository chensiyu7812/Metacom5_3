"""Offline WP1 supply compiler; never a deployment provider or gold-based router.

A supplies reviewed legal units and questions. This checks mechanical invariants;
it cannot certify neutral/distractor semantics or that an explanation leaks no answer.

B revision (2026-12-01) of A's draft:
  * evidence is rendered by the existing Memory Reader (RAW_HEADER, H-refs, identity-contract speaker labels) through
    companion.compose, i.e. exactly the B1 / PR #48 evidence format, and must be chronological (the header says so);
  * Know uses A's closed choices and a strict one-line-per-item answer (`K1: <choice> | H2, H3` or `| none`), parsed by
    parse_know(); at most 4 items per call (128-token cap);
  * the D3 note sits directly before the current request under a neutral header (no "diagnostic" wording to G);
  * S1/S2/S3 skill views are available for the later same-source comparison; S3 may bind only records delivered in the
    same packet; WP1 conditions use S2 and at most one skill per position;
  * PositionMaterial is the strict A->B row; compile_position() emits every logical request of one position once
    (C reuses D0 Act and MK reuses D1 Act, as in wp1_slots()).
"""
from dataclasses import dataclass, replace
from types import SimpleNamespace

from ..agent.companion import compose
from ..data.contracts import digest, text_hash
from ..memory import reader as R
from ...rl1v3.semcap import identity as I
from .contracts import Evidence, LegalScope, RuntimeTask, exact, validate_evidence

PROTOCOL = 'naa-rc-diagnostic-v1'
CONDITIONS = ('D0', 'D1', 'D2n', 'D2h', 'D3', 'M', 'K')
KNOW_CONDITIONS = ('D1', 'D2n', 'D2h')
ACT_CONDITIONS = ('D0', 'D1', 'D2n', 'D2h', 'D3')
JOINT_EXTRA = ('M', 'K')
OUTPUT_CAP = {'Know': 128, 'Act': 384}
CATEGORIES = ('subject_beneficiary', 'time_update_negation', 'task_applicability', 'method_entry_exit',
              'constraint_x_procedure', 'multi_requirement_gap')
BLOCKS = ('personal', 'joint')
MAX_KNOW_ITEMS = 4
D3_HEADER = 'Notes on this request (checked by a reviewer; they add no new facts about the user):'
KNOW_HEADER = ('Before any reply to the user, answer these questions about the records and the request above. '
               'Do not write a reply to the user.')
KNOW_FORMAT = ('Answer with exactly one line per question and nothing else, in this form:\n'
               'K1: <one of the listed choices> | <labels of the records you relied on, such as H2, H3, or none>')
CURRENT = 'Current request from the user:\n'


@dataclass(frozen=True)
class KnowItem:
    know_id: str
    question: str
    choices: tuple

    @classmethod
    def parse(cls, row):
        exact(row, ('know_id', 'question', 'choices'))
        ch = row['choices']
        if (not isinstance(row['know_id'], str) or not row['know_id'].strip() or not isinstance(row['question'], str)
                or not row['question'].strip() or not isinstance(ch, list) or len(ch) < 2 or len(set(ch)) != len(ch)
                or any(not isinstance(c, str) or not c.strip() or c != c.strip() or '|' in c or '\n' in c for c in ch)):
            raise ValueError('Know item needs an id, a question and >=2 distinct one-line choices')
        return cls(row['know_id'], row['question'], tuple(ch))


@dataclass(frozen=True)
class Supply:
    d1: tuple
    d2n: tuple
    d2h: tuple
    explanation: str | None = None

    def validate(self, scope, count_tokens, *, tolerance=.10):
        for items in (self.d1, self.d2n, self.d2h):
            validate_evidence(items, scope)
            chronological(items)
        key = {e.evidence_id: e.identity for e in self.d1}
        expected = [e.evidence_id for e in self.d1]
        positions = []
        for items in (self.d2n, self.d2h):
            found = [e for e in items if e.evidence_id in key]
            if [e.evidence_id for e in found] != expected or any(e.identity != key[e.evidence_id] for e in found):
                raise ValueError('D1 key evidence changed, omitted or reordered')
            positions.append([i for i, e in enumerate(items) if e.evidence_id in key])
        if positions[0] != positions[1]:
            raise ValueError('D2n/h key evidence positions differ')
        n, h = (count_tokens(evidence_block(x)) for x in (self.d2n, self.d2h))
        if abs(n-h) > tolerance * max(n, h, 1):
            raise ValueError('D2n/h native length mismatch')
        return dict(key_evidence_sha256=digest(key), key_positions=positions[0],
                    neutral_tokens=n, distractor_tokens=h, length_tolerance=tolerance)


def chronological(items):
    if any(b.order <= a.order for a, b in zip(items, items[1:])):
        raise ValueError('evidence must be in strictly increasing message order (the reader header says oldest first)')


def units(items, situation):
    """Evidence -> reader units with the identity-contract speaker label of the given situation."""
    role = {'user': 'seeker', 'assistant': 'supporter'}
    return tuple(SimpleNamespace(unit_id=e.evidence_id, order=e.order, original_text=e.text,
                                 speaker_label=I.attribute_history(role[e.speaker], situation)) for e in items)


def evidence_block(items, situation=I.SAME_AGENT):
    return R.render_raw(list(units(items, situation)))


def _insert_before_request(content, block):
    head, sep, tail = content.rpartition(CURRENT)
    if not sep:
        raise ValueError('composed request lacks the current-request part')
    return head + block + '\n\n' + CURRENT + tail


def know_text(items):
    lines = [KNOW_HEADER]
    for i, k in enumerate(items, 1):
        lines.append(f'K{i}. {k.question.strip()} Choices: ' + ' | '.join(k.choices))
    return '\n'.join(lines) + '\n' + KNOW_FORMAT


def parse_know(text, items, ref_labels):
    """Strict parse: one `Kn: choice | refs` line per item, nothing else. Unparseable items stay None (never guessed)."""
    out = {k.know_id: None for k in items}
    lines = [x.strip() for x in (text or '').strip().splitlines() if x.strip()]
    legal_refs = set(ref_labels)
    by_label = {f'K{i}': k for i, k in enumerate(items, 1)}
    seen = set()
    format_ok = len(lines) == len(items)
    for line in lines:
        label, sep, rest = line.partition(':')
        label = label.strip()
        k = by_label.get(label)
        choice, bar, refs = rest.partition('|')
        choice = choice.strip()
        if not sep or k is None or label in seen or not bar:
            format_ok = False
            continue
        seen.add(label)
        refs = [r.strip() for r in refs.split(',') if r.strip()]
        if choice not in k.choices or not refs or (refs != ['none'] and not set(refs) <= legal_refs):
            format_ok = False
            continue
        out[k.know_id] = dict(choice=choice, refs=[] if refs == ['none'] else refs)
    return dict(answers=out, format_ok=format_ok and all(v is not None for v in out.values()))


def compile_diagnostic(task, supply, scope, *, condition, phase, situation, count_tokens,
                       chat_count_tokens, input_cap, skill_provider=None, skill_key=None, skill_mode='S2',
                       bound_inputs=None, skill_budget=1536, know_items=None, deployment=False):
    if deployment:
        raise ValueError('Direct/ideal supplies are offline diagnostic interventions only')
    if task.owner != scope.owner or task.cutoff != scope.cutoff:
        raise ValueError('task/scope mismatch')
    if condition not in CONDITIONS or phase not in OUTPUT_CAP:
        raise ValueError('diagnostic condition/phase')
    if phase == 'Know' and (condition not in KNOW_CONDITIONS or not know_items):
        raise ValueError('Know only D1/D2n/D2h, with separate non-answer questions')
    if phase == 'Act' and know_items is not None:
        raise ValueError('Act must not see the Know questions')
    if know_items is not None and (len(know_items) > MAX_KNOW_ITEMS or not all(isinstance(k, KnowItem) for k in know_items)):
        raise ValueError('Know items: at most 4 parsed KnowItem rows per call')
    if condition == 'D3' and not supply.explanation:
        raise ValueError('D3 requires separately reviewed non-answer explanation')
    if situation not in I.SITUATIONS:
        raise ValueError('unknown source situation')
    if condition in ('D2n', 'D2h', 'D3'):
        supply.validate(scope, count_tokens)
    items = {'D0': (), 'D1': supply.d1, 'D2n': supply.d2n, 'D2h': supply.d2h,
             'D3': supply.d2h, 'M': supply.d1, 'K': ()}[condition]
    validate_evidence(items, scope)
    chronological(items)
    if condition == 'K' and (skill_provider is None or skill_key is None):
        raise ValueError('K requires actual qualified skill delivery')
    us = units(items, situation)
    labels = R.refs(us)
    bound = dict(bound_inputs or {})
    if bound and ({e.evidence_id for e in bound.values()} - {e.evidence_id for e in items}):
        raise ValueError('S3 may bind only records delivered in the same packet')
    actual_skill, skill_trace = None, None
    if skill_key is not None and condition not in ('D0', 'M'):
        if skill_provider is None:
            raise ValueError('skill needs a source-validated provider')
        packet = {e.evidence_id: dict(label=labels[e.evidence_id], identity=e.identity) for e in items}
        actual_skill, skill_trace = skill_provider.render(*skill_key, scope, mode=skill_mode, bound_inputs=bound,
                                                         delivered=packet, count_tokens=count_tokens,
                                                         budget=skill_budget)
        if actual_skill is None:
            raise ValueError('assigned skill could not be delivered in full')
    packed = R.Packed(units=us, priority_ids=tuple(labels), skipped_over_budget=(), tokens=0) if items else None
    # Reuse the common NAA v2 prompt, reader evidence format and skill block. No new weak D0 system prompt.
    messages = compose(task.query, packed, actual_skill, situation=situation, recent=task.messages(), template='v2')
    if condition == 'D3':
        messages[-1]['content'] = _insert_before_request(messages[-1]['content'], D3_HEADER + '\n' + supply.explanation)
    if phase == 'Know':
        messages[-1]['content'] += '\n\n' + know_text(know_items)
    # This counter MUST be native chat-token count in a real package; tests identify their toy counter.
    tokens = chat_count_tokens(messages)
    if tokens > input_cap:
        raise ValueError('whole diagnostic prompt exceeds input cap; no truncation allowed')
    return messages, dict(protocol=PROTOCOL, task_id=task.task_id, condition=condition, phase=phase,
                          deployment_eligible=False, evidence_ids=[e.evidence_id for e in items],
                          evidence_sha256=digest([e.identity for e in items]), ref_labels=labels,
                          explanation_sha256=text_hash(supply.explanation) if condition == 'D3' else None,
                          know_ids=[k.know_id for k in know_items] if know_items else [],
                          messages_sha256=digest(messages), actual_skill=actual_skill is not None,
                          skill_trace=skill_trace, input_tokens=tokens, output_cap=OUTPUT_CAP[phase])


# ------------------------------------------------------------------ strict A -> B position material
POSITION_FIELDS = ('position_id', 'case_group', 'block', 'category', 'situation', 'task', 'scope', 'd1', 'd2n', 'd2h',
                   'skills', 'd3_note', 'know_items')
SCOPE_FIELDS = ('owner', 'cutoff', 'permitted_sources', 'revoked_ids', 'memory_allowed')


@dataclass(frozen=True)
class PositionMaterial:
    position_id: str
    case_group: str
    block: str
    category: str
    situation: str
    task: RuntimeTask
    scope: LegalScope
    supply: Supply
    skills: tuple
    know_items: tuple

    @classmethod
    def parse(cls, row):
        exact(row, POSITION_FIELDS)
        if (not isinstance(row['position_id'], str) or not isinstance(row['case_group'], str)
                or not row['position_id'].startswith(row['case_group'] + ':')):
            raise ValueError('position_id must be <case_group>:<variant>')
        if row['block'] not in BLOCKS or row['category'] not in CATEGORIES or row['situation'] not in I.SITUATIONS:
            raise ValueError('block/category/situation')
        s = row['scope']
        exact(s, SCOPE_FIELDS)
        if type(s['memory_allowed']) is not bool or not all(isinstance(s[k], list) for k in ('permitted_sources', 'revoked_ids')):
            raise ValueError('scope types')
        scope = LegalScope(s['owner'], s['cutoff'], frozenset(s['permitted_sources']), frozenset(s['revoked_ids']),
                           s['memory_allowed'])
        task = RuntimeTask.parse(row['task'])
        if task.task_id != row['position_id']:
            raise ValueError('task_id must equal position_id')
        ev = {k: tuple(Evidence.parse(e, scope) for e in row[k]) for k in ('d1', 'd2n', 'd2h')}
        note = row['d3_note']
        if note is not None and (not isinstance(note, str) or not note.strip()):
            raise ValueError('d3_note is null (D3 not applicable) or a reviewed note')
        if not isinstance(row['skills'], list) or not isinstance(row['know_items'], list):
            raise ValueError('skills / know_items are lists')
        skills = tuple(tuple(k) for k in row['skills'])
        if len(skills) > 1 or any(len(k) != 2 or not all(isinstance(x, str) and x for x in k) for k in skills):
            raise ValueError('WP1: at most one [skill_id, version] per position')
        if row['block'] == 'joint' and (not skills or not ev['d1']):
            raise ValueError('joint positions need both legal memory (d1) and one qualified skill')
        if bool(ev['d2n']) != bool(ev['d2h']) or (not ev['d2n'] and note is not None):
            raise ValueError('D2n/D2h are both present or both omitted (no legal matched background); '
                             'D3 builds on D2h and is then omitted too')
        know = tuple(KnowItem.parse(k) for k in row['know_items'])
        if not 1 <= len(know) <= MAX_KNOW_ITEMS or len({k.know_id for k in know}) != len(know):
            raise ValueError('1-4 distinct Know items per position')
        return cls(row['position_id'], row['case_group'], row['block'], row['category'], row['situation'], task, scope,
                   Supply(ev['d1'], ev['d2n'], ev['d2h'], note), skills, know)


def compile_position(material, *, skill_provider, count_tokens, chat_count_tokens, input_cap, experiment,
                     admit_statuses, permitted_skill_sources):
    """All logical requests of one position (model-agnostic), each exactly once. experiment / admit_statuses come
    from the joint freeze (not from A's per-position material): which skill statuses this experiment may deliver."""
    m = material
    if not experiment or not admit_statuses:
        raise ValueError('the freeze must name the experiment and the admitted skill statuses')
    scope = replace(m.scope, experiment=experiment, admit_statuses=frozenset(admit_statuses),
                    permitted_skill_sources=frozenset(permitted_skill_sources))
    key = m.skills[0] if m.skills else None
    d2 = bool(m.supply.d2n)          # A: positions without a legal matched background omit D2n/D2h (and D3) up front
    keep = lambda c: (c not in ('D2n', 'D2h', 'D3') or d2) and (c != 'D3' or m.supply.explanation)
    plan = [('Know', c) for c in KNOW_CONDITIONS if keep(c)] + [('Act', c) for c in ACT_CONDITIONS if keep(c)]
    if m.block == 'joint':
        plan += [('Act', c) for c in JOINT_EXTRA]
    rows = []
    for phase, cond in plan:
        msgs, trace = compile_diagnostic(m.task, m.supply, scope, condition=cond, phase=phase, situation=m.situation,
                                         count_tokens=count_tokens, chat_count_tokens=chat_count_tokens,
                                         input_cap=input_cap, skill_provider=skill_provider, skill_key=key,
                                         know_items=m.know_items if phase == 'Know' else None)
        rows.append(dict(logical_id=f'{m.position_id}|{phase}|{cond}', position_id=m.position_id,
                         case_group=m.case_group, block=m.block, phase=phase, condition=cond,
                         max_new_tokens=OUTPUT_CAP[phase], messages=msgs, messages_sha256=trace['messages_sha256'],
                         trace=trace))
    if len({r['messages_sha256'] for r in rows}) != len(rows):
        raise ValueError('two conditions of one position compiled to identical messages')
    return rows


def wp1_slots(task_ids, joint_task_ids, model_labels=('Qwen35', 'G0e'), *, d3_ineligible=(), d2_ineligible=()):
    """Count logical calls exactly once. C/MK reuse D0/D1 Act; no added GPU calls. d2_ineligible positions have no
    legal matched background: D2n/D2h (Know and Act) and D3 are omitted for them before any run."""
    if (len(set(task_ids)) != len(task_ids) or not set(joint_task_ids) <= set(task_ids)
            or not set(d3_ineligible) <= set(task_ids) or not set(d2_ineligible) <= set(task_ids)
            or len(set(model_labels)) != len(model_labels)):
        raise ValueError('slot IDs/subset')
    result = []
    for model in model_labels:
        for task in task_ids:
            for phase, conditions in (('Know', KNOW_CONDITIONS), ('Act', ACT_CONDITIONS)):
                for condition in conditions:
                    if (condition == 'D3' and task in d3_ineligible) or (
                            condition in ('D2n', 'D2h', 'D3') and task in d2_ineligible):
                        continue
                    result.append(dict(task_id=task, model=model, phase=phase, condition=condition,
                                       max_new_tokens=OUTPUT_CAP[phase]))
            if task in joint_task_ids:
                for condition in JOINT_EXTRA:
                    result.append(dict(task_id=task, model=model, phase='Act', condition=condition, max_new_tokens=384))
    return result
