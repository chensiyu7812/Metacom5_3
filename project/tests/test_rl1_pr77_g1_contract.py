"""PR77 boundaries using synthetic fixtures; no private paths or model calls."""
import copy
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))
from mixed_ai_admission import separate_checks, reviewed_record
from mixed_ai_final import validate_selection, recovery_actuals, validate_comparisons


def review(rid, kind='original_actual_model_output', normal=True):
    messages = [{'role': 'user', 'content': 'Synthetic normal prompt'}]
    return dict(review_id=rid, view_id='v', decision='accept', kind=kind,
                normal_messages=messages,
                actual_generation=dict(finish_reason='eos', generation_request=dict(
                    messages=messages if normal else [{'role': 'user', 'content': 'Synthetic guidance'}])))


def choice(rid, others=(), quality='equal'):
    return dict(human_judgement=False, reviewer='TEST AI', reviewed_at='TEST', selected=[dict(
        review_id=rid, reason_zh='Synthetic comparison, not research evidence', comparisons=[dict(
            other_review_id=o, selected_quality=quality, basis={
                k: 'Synthetic dimension comparison: ' + k for k in
                ('source_support', 'necessary_behavior', 'facts', 'completeness', 'actual_help')})
            for o in others])])


def test_quality_can_favor_existing_revision():
    reviews = {'a': review('a'), 'r': review('r', 'minimal_revision')}
    assert validate_selection(choice('r', ['a'], 'better'), reviews)['v']['review_id'] == 'r'
    with pytest.raises(ValueError, match='Equal quality'):
        validate_selection(choice('r', ['a']), reviews)


def test_normal_input_tie_wins_over_guided_but_not_better_quality():
    reviews = {'a': review('a'), 'h': review('h', normal=False)}
    with pytest.raises(ValueError, match='Equal quality'):
        validate_selection(choice('h', ['a']), reviews)
    validate_selection(choice('h', ['a'], 'better'), reviews)
    validate_selection(choice('a', ['h']), reviews)


def test_all_eligible_views_and_alternatives_are_accounted():
    reviews = {'a': review('a'), 'b': review('b')}
    with pytest.raises(ValueError, match='all eligible alternatives'):
        validate_selection(choice('a'), reviews)
    reviews['b']['view_id'] = 'v2'
    with pytest.raises(ValueError, match='Do not trim'):
        validate_selection(choice('a'), reviews)


def test_null_is_not_a_substantive_quality_comparison():
    c = choice('a', ['b'])
    c['selected'][0]['comparisons'][0]['basis']['facts'] = None
    with pytest.raises(ValueError, match='Compare source'):
        validate_selection(c, {'a': review('a'), 'b': review('b')})


def test_new_checks_cannot_be_one_reason_copied_three_times():
    checks = {k: {'status': 'pass', 'basis': 'Same reason'} for k in
              ('source', 'behavior', 'facts', 'completeness')}
    with pytest.raises(ValueError, match='reuse one rationale'):
        separate_checks(checks)
    for k in checks:
        checks[k]['basis'] = 'Synthetic independent evidence for ' + k
    assert separate_checks(checks) == checks


def test_recovery_review_cannot_use_historical_rationale_fallback():
    with pytest.raises(ValueError, match='separate authored checks'):
        reviewed_record('test', {}, {}, {'output': 'Synthetic', 'max_new_tokens': 1024},
                        {'decision': 'accept', 'reason': 'One reason'})


def test_all_70_accounted_does_not_require_70_successes():
    reqs = [dict(request_sha256=str(i)) for i in range(70)]
    mapping = [dict(new_request_sha256=str(i), recovery_id='r' + str(i),
                    category='TEST', old_request_sha256='old' + str(i),
                    view_id='v' + str(i), arm='guide:H0') for i in range(70)]
    actual = {'0': dict(view_id='v0', arm='guide:H0:L1024', max_new_tokens=1024,
                        finish_reason='length', output_sha256='out0', output_tokens=1024)}
    def fake_rows(path):
        return mapping if path.name.startswith('B_LENGTH') else (reqs[:50] if '50' in path.name else reqs[50:])
    with patch('mixed_ai_final.verify_inventory'), patch('mixed_ai_final.rows', side_effect=fake_rows), \
            patch('mixed_ai_final.actual_outputs', return_value=(actual, {r['request_sha256']: r for r in reqs}, {'0': 1, '1': 1})):
        recovered, selected = recovery_actuals('/unused', ['synthetic'])
    assert len(selected) == 70
    assert selected['0']['execution_status'] == 'completed'
    assert recovered['0']['finish_reason'] == 'length'
    assert selected['1']['execution_status'] == 'failed'
    assert sum(r['execution_status'] == 'not_executed' for r in selected.values()) == 68
    originals = {'old' + str(i): {'output_sha256': 'original' + str(i)} for i in range(70)}
    comparisons = [dict(recovery_id='r' + str(i), category='TEST', old_request_sha256='old' + str(i),
        old_output_sha256='original' + str(i), new_request_sha256=str(i),
        new_output_sha256='out0' if i == 0 else None, actual_new_tokens=1024 if i == 0 else None,
        actual_new_stop='length' if i == 0 else selected[str(i)]['execution_status'],
        original_key_behavior='unknown', new_task_complete='unknown', error_changes=['unknown'],
        human_judgement=False, reviewer='TEST AI', reviewed_at='TEST', reason_zh='Synthetic evidence only',
        reliable_natural_target=False) for i in range(70)]
    validate_comparisons(comparisons, selected, originals, recovered)
    bad = copy.deepcopy(comparisons)
    bad[1]['reliable_natural_target'] = True
    with pytest.raises(ValueError, match='Missing/failed'):
        validate_comparisons(bad, selected, originals, recovered)
