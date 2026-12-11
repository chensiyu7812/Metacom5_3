"""accept_v12int_roles: the role/semantic acceptance checks catch what they claim to catch (synthetic rows only)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))

import accept_v12int_roles as R  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import assess3 as A3, policy as PO  # noqa: E402
from metacom_pm.rl1v3.semcap import identity as I  # noqa: E402


def _row(fid, sys_msg, user, chosen, task='semantic'):
    return dict(fit_id=fid, task_type=task, family_id='f-' + fid,
                messages=[dict(role='system', content=sys_msg), dict(role='user', content=user)], chosen=chosen)


def test_prompt_identity_is_byte_exact():
    # a3 kept the a2 system message, so the system message alone cannot tell them apart (probes() compares the user)
    assert R.prompt_identity(A3.SYSTEM) == 'shared:a2|a3.assess'
    assert R.prompt_identity(PO.SYSTEM) == 'runtime:policy.judge'
    assert R.prompt_identity('caller rules\n\n' + PO.SYSTEM) == 'runtime:policy.judge+prefix'
    assert R.prompt_identity(A3.SYSTEM + ' ').startswith('A_own:')          # one extra byte is another prompt


def test_mask_semantics_flags_loss_on_unlabeled_and_masked_field_in_target():
    rows = [_row('a', 'x', 'u', json.dumps(dict(label='acceptable', reason='r')))]
    good = {'a': dict(task='plan.acceptability', fields=dict(label=dict(status='annotated', loss=True),
                                                            reason=dict(status='unknown_absent', loss=True)))}
    assert R.mask_semantics(rows, good)['inconsistent'] == {}
    bad = {'a': dict(task='plan.acceptability', fields=dict(label=dict(status='annotated', loss=True),
                                                           reason=dict(status='unlabeled', loss=False)))}
    m = R.mask_semantics(rows, bad)
    assert m['no_loss_field_present_in_target'] == {'plan.acceptability': 1}
    worse = {'a': dict(task='plan.acceptability', fields=dict(label=dict(status='unlabeled', loss=True)))}
    assert R.mask_semantics(rows, worse)['inconsistent'] == {'unlabeled/loss=True': 1}


def _cap(fid, task, aid, chosen, actor='assistant'):
    user = R.CAP_PREFIX + '.\n' + json.dumps(dict(evidence=[dict(evidence_id='E0', role='user', text='t')], task=task,
                                                  objects=dict(candidate=dict(aid=aid, actor=actor, text='p'),
                                                               proposition=dict(pid='s', text='q')),
                                                  requested_fields=['label']))
    return _row(fid, R.CAP_PREFIX + ' ...', user, json.dumps(chosen))


def test_shortcut_table_exposes_deterministic_dependency_to_label():
    rows, masks = [], {}
    for i in range(6):
        d, y = ('constrains', 'unacceptable') if i % 2 else ('enables', 'acceptable')
        rows += [_cap('d%d' % i, 'plan.dependency', 'p%d' % i, dict(label=d)),
                 _cap('y%d' % i, 'plan.acceptability', 'p%d' % i, dict(label=y))]
        masks['d%d' % i] = dict(task='plan.dependency', fields={})
        masks['y%d' % i] = dict(task='plan.acceptability', fields={})
    s = R.shortcuts(rows, masks)
    assert s['dependency_to_label'] == {'has_constrains': {'unacceptable': 3}, 'supports_or_shapes_only': {'acceptable': 3}}
    assert s['limits_and_acceptable'] == 0


def test_probe_built_by_current_a3_matches_and_legacy_label_counts_as_f03():
    turns = [('I need a plan', True), ('Here is one', False)]
    units = [A3.SourceUnit(unit_id='u%d' % i, order=None, original_text=t, is_current_user=u,
                           speaker_label=A3.speaker_label(u, I.UNKNOWN_SOURCE),
                           source_role=A3.source_role(u, I.UNKNOWN_SOURCE), native=False)
             for i, (t, u) in enumerate(turns)]
    obs = A3.Observation3(phase='post_retrieval', task_id='p', owner_id='o', query='shorter please', recent=units,
                          units=[], refs={}, situation=I.UNKNOWN_SOURCE, sections=('GOAL',))
    msgs = A3.messages(obs, None)
    good = dict(fit_id='p1', family_id='f', messages=msgs, chosen='GOAL: a shorter plan')
    out = R.probes([good])
    assert out['checks']['user_bytes_equal_current_a3'] == 1 and out['f03_assistant_you_earlier'] == 0
    assert out['checks']['rules_line_current_a3'] == 1 and out['checks']['rules_line_not_legacy_a2'] == 1
    legacy = json.loads(json.dumps(good))
    sup = A3.speaker_label(False, I.UNKNOWN_SOURCE)
    legacy['messages'][1]['content'] = legacy['messages'][1]['content'].replace('(%s)' % sup, '(assistant (you, earlier))')
    out = R.probes([legacy])
    assert out['checks']['user_bytes_differ_current_a3'] == 1 and out['f03_assistant_you_earlier'] == 1
