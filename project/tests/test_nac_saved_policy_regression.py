"""Ensure the regression checker rejects semantically missing or masked labels."""
import copy
import importlib.util
import json
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/need_aware/adaptive_v1/a/audit_saved_policy_semantics.py'
spec = importlib.util.spec_from_file_location('saved_policy_audit', SCRIPT)
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


def fixture(tmp_path, change=None):
    text = 'DEP P1: S1 | needs | satisfied\nFITS P1: conditional | explicit condition'
    spans = []
    for word, field in [('needs', 'dep.relation'), ('satisfied', 'dep.status'), ('conditional', 'fits.label')]:
        start = text.index(word)
        spans.append(dict(start=start, end=start + len(word), field=field, supervised=True))
    source = dict(case_id='synthetic', actions=[dict(aid='a1', actor='assistant', content='offer conditional help', runtime_y='conditional')],
                  dependencies=[dict(aid='a1', pid='p1', relation='needs', independent_C='satisfied')])
    row = dict(source=dict(case_id='synthetic'), row_id='rt:synthetic', target=text,
               spans=spans, notes_labels={'S1': 'p1'}, candidates=[['assistant', 'offer conditional help']])
    parsed = {'P1': dict(fits='conditional', needs=[dict(ref='S1', relation='needs', status='satisfied')])}
    if change:
        change(source, row, parsed)
    source_path, compiled_path = tmp_path / 'source.jsonl', tmp_path / 'compiled.jsonl'
    source_path.write_text(json.dumps(source) + '\n')
    compiled_path.write_text(json.dumps(row) + '\n')
    return audit_module.audit(source_path, compiled_path, lambda *_: (copy.deepcopy(parsed), None, {}))[0]


def test_complete_labels_pass(tmp_path):
    assert fixture(tmp_path)['passed']


def test_printed_conditional_is_not_supervised_conditional(tmp_path):
    result = fixture(tmp_path, lambda _, row, __: row['spans'][-1].update(supervised=False))
    assert [e['kind'] for e in result['errors']] == ['Y_masked']


def test_dropped_dependency_fails_even_with_correct_y(tmp_path):
    result = fixture(tmp_path, lambda _, __, parsed: parsed['P1'].update(needs=[]))
    assert [e['kind'] for e in result['errors']] == ['D_edge_dropped']


def test_independent_c_must_have_training_mask(tmp_path):
    result = fixture(tmp_path, lambda _, row, __: row['spans'][1].update(supervised=False))
    assert [e['kind'] for e in result['errors']] == ['C_masked']


def test_dependency_must_have_training_mask(tmp_path):
    result = fixture(tmp_path, lambda _, row, __: row['spans'][0].update(supervised=False))
    assert [e['kind'] for e in result['errors']] == ['D_masked']
