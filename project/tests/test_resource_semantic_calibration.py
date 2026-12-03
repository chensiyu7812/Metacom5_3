"""Check denominator/identity/blinding mistakes, not semantic model capability."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('calibration', Path(__file__).parents[1] / 'scripts/need_aware/resource_semantic_calibration.py')
CAL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CAL)


def fixture(tmp_path):
    root = tmp_path / 'review'
    root.mkdir()
    reviews, forms, keys = [], [], []
    for i in range(60):
        bid = f'cal-{i+1:03d}'
        target = f'Original {i}'
        reviews.append(dict(blind_id=bid, original_response=target,
            target_sha256=hashlib.sha256(target.encode()).hexdigest(),
            pair_original_validity='valid' if i < 2 else 'unknown', confirmed_errors=[]))
        forms.append(dict(blind_id=bid, current_request='Help?', original_response=target,
            inputs={'input_1': [{'role': 'user', 'content': 'One'}], 'input_2': [{'role': 'user', 'content': 'Two'}]}))
        keys.append(dict(blind_id=bid, task_id=f'task-{i}'))
    CAL.write_rows(root / 'ORIGINAL_REVIEW.private.jsonl', reviews)
    CAL.write_rows(root / 'BLIND_INPUT.jsonl', forms)
    CAL.write_json(root / 'MANIFEST.json', dict(stage1_model_conclusions_not_read_before_seal=True,
        original_target_only=True, files={p.name: CAL.sha(p) for p in root.iterdir()}))
    key = tmp_path / 'key.jsonl'
    CAL.write_rows(key, keys)
    return root, key, reviews


def test_missing_outputs_remain_in_retention_denominator(tmp_path):
    root, key, reviews = fixture(tmp_path)
    merged = tmp_path / 'merged.jsonl'
    CAL.write_rows(merged, [dict(example_id='task-0', revised=False, disposition='restore', target_sha256=reviews[0]['target_sha256'])])
    report = CAL.original_comparison(root, key, merged, tmp_path / 'out')
    assert report['original_retention']['numerator'] == 1
    assert report['original_retention']['denominator'] == 2
    assert report['missing_model_records'] == 59
    assert not report['stage2_ready']


def test_original_scores_cannot_apply_to_repaired_or_changed_targets(tmp_path):
    root, key, reviews = fixture(tmp_path)
    merged = tmp_path / 'merged.jsonl'
    CAL.write_rows(merged, [dict(example_id='task-0', revised=True, disposition='repaired', target_sha256=reviews[0]['target_sha256'])])
    with pytest.raises(ValueError, match='identity mismatch'):
        CAL.original_comparison(root, key, merged, tmp_path / 'out')


def test_repair_forms_contain_no_old_scores_or_model_verdicts(tmp_path):
    root, key, _ = fixture(tmp_path)
    targets = tmp_path / 'targets.jsonl'
    CAL.write_rows(targets, [dict(example_id='task-0', target='A changed answer', repair_kind='repair')])
    report = CAL.prepare_repairs(root, key, targets, tmp_path / 'out')
    form = CAL.rows(tmp_path / 'out/REPAIR_BLIND.private.jsonl')[0]
    assert form['proposed_response'] == 'A changed answer'
    assert 'original_response' not in form and 'model_verdict' not in form
    assert form['same_target_valid_under_both'] is None
    assert report['actual_repair_successes'] == 'PENDING_NEW_BLIND_REVIEW'
    assert json.loads((tmp_path / 'out/MANIFEST.json').read_text())['tasks_not_having_revised_text'] == 59


def test_sealed_labels_and_duplicate_results_cannot_change_silently(tmp_path):
    root, _, _ = fixture(tmp_path)
    with (root / 'ORIGINAL_REVIEW.private.jsonl').open('a') as f:
        f.write('{}\n')
    with pytest.raises(ValueError, match='sealed file changed'):
        CAL.sealed(root)
    with pytest.raises(ValueError, match='duplicate'):
        CAL.unique([{'id': 'x'}, {'id': 'x'}], 'id')
