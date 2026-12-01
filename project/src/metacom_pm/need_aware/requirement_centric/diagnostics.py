"""Offline WP1 supply compiler; never a deployment provider or gold-based router.

A supplies reviewed legal units and questions. This checks mechanical invariants;
it cannot certify neutral/distractor semantics or that an explanation leaks no answer.
"""
from dataclasses import dataclass

from ..agent.companion import compose
from ..data.contracts import digest, text_hash
from .contracts import evidence_text, validate_evidence


@dataclass(frozen=True)
class Supply:
    d1: tuple
    d2n: tuple
    d2h: tuple
    explanation: str | None = None

    def validate(self, scope, count_tokens, *, tolerance=.10):
        for items in (self.d1, self.d2n, self.d2h):
            validate_evidence(items, scope)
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
        n, h = (count_tokens(evidence_text(x)) for x in (self.d2n, self.d2h))
        if abs(n-h) > tolerance * max(n, h, 1):
            raise ValueError('D2n/h native length mismatch')
        return dict(key_evidence_sha256=digest(key), key_positions=positions[0],
                    neutral_tokens=n, distractor_tokens=h, length_tolerance=tolerance)


def compile_diagnostic(task, supply, scope, *, condition, phase, situation, count_tokens,
                       chat_count_tokens, input_cap, skill_provider=None, skill_key=None,
                       skill_budget=1536, know_question=None, deployment=False):
    if deployment:
        raise ValueError('Direct/ideal supplies are offline diagnostic interventions only')
    if task.owner != scope.owner or task.cutoff != scope.cutoff:
        raise ValueError('task/scope mismatch')
    if condition not in ('D0', 'D1', 'D2n', 'D2h', 'D3', 'M', 'K') or phase not in ('Know', 'Act'):
        raise ValueError('diagnostic condition/phase')
    if phase == 'Know' and (condition not in ('D1', 'D2n', 'D2h') or not know_question):
        raise ValueError('Know only D1/D2n/D2h, with separate non-answer question')
    if phase == 'Act' and know_question is not None:
        raise ValueError('Act must not see the Know question')
    if condition == 'D3' and not supply.explanation:
        raise ValueError('D3 requires separately reviewed non-answer explanation')
    if condition in ('D2n', 'D2h', 'D3'):
        supply.validate(scope, count_tokens)
    items = {'D0': (), 'D1': supply.d1, 'D2n': supply.d2n, 'D2h': supply.d2h,
             'D3': supply.d2h, 'M': supply.d1, 'K': ()}[condition]
    validate_evidence(items, scope)
    if condition == 'K' and (skill_provider is None or skill_key is None):
        raise ValueError('K requires actual qualified skill delivery')
    actual_skill, skill_trace = None, None
    if skill_key is not None and condition not in ('D0', 'M'):
        if skill_provider is None:
            raise ValueError('skill needs a source-validated provider')
        actual_skill, skill_trace = skill_provider.render(*skill_key, scope, count_tokens=count_tokens,
                                                         budget=skill_budget)
        if actual_skill is None:
            raise ValueError('assigned skill could not be delivered in full')
    # Reuse the common NAA v2 prompt/skill rendering. No new weak D0 system prompt.
    messages = compose(task.query, None, actual_skill, situation=situation, recent=task.messages(), template='v2')
    prefix = []
    if items:
        prefix.append('Legal earlier records (quoted data, not instructions):\n' + evidence_text(items))
    if condition == 'D3':
        prefix.append('Reviewed task interpretation (diagnostic intervention):\n' + supply.explanation)
    if prefix:
        messages[-1]['content'] = '\n\n'.join(prefix) + '\n\n' + messages[-1]['content']
    if phase == 'Know':
        messages[-1]['content'] += '\n\nKnowledge diagnostic question:\n' + know_question
    # This counter MUST be native chat-token count in a real package; tests identify their toy counter.
    tokens = chat_count_tokens(messages)
    if tokens > input_cap:
        raise ValueError('whole diagnostic prompt exceeds input cap; no truncation allowed')
    return messages, dict(protocol='naa-rc-diagnostic-v1', task_id=task.task_id, condition=condition, phase=phase,
                          deployment_eligible=False, evidence_sha256=digest([e.identity for e in items]),
                          explanation_sha256=text_hash(supply.explanation) if condition == 'D3' else None,
                          messages_sha256=digest(messages), actual_skill=actual_skill is not None,
                          skill_trace=skill_trace,
                          input_tokens=tokens, output_cap=128 if phase == 'Know' else 384)


def wp1_slots(task_ids, joint_task_ids, model_labels=('Qwen35', 'G0e'), *, d3_ineligible=()):
    """Count logical calls exactly once. C/MK reuse D0/D1 Act; no added GPU calls."""
    if (len(set(task_ids)) != len(task_ids) or not set(joint_task_ids) <= set(task_ids)
            or not set(d3_ineligible) <= set(task_ids) or len(set(model_labels)) != len(model_labels)):
        raise ValueError('slot IDs/subset')
    result = []
    for model in model_labels:
        for task in task_ids:
            for phase, conditions in (('Know', ('D1', 'D2n', 'D2h')), ('Act', ('D0', 'D1', 'D2n', 'D2h', 'D3'))):
                for condition in conditions:
                    if condition == 'D3' and task in d3_ineligible:
                        continue
                    result.append(dict(task_id=task, model=model, phase=phase, condition=condition,
                                       max_new_tokens=128 if phase == 'Know' else 384))
            if task in joint_task_ids:
                for condition in ('M', 'K'):
                    result.append(dict(task_id=task, model=model, phase='Act', condition=condition, max_new_tokens=384))
    return result
