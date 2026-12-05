"""Portable tests: synthetic inputs only; no private corpus, model or GPU."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).parents[1] / 'scripts' / 'need_aware'
sys.path.insert(0, str(SCRIPTS))
from blind_review_descriptive import DIMENSIONS, aggregate, from_frozen
from evidence_span_recovery import recover, validate_structure
from gcu_mechanism_cpu import closure, revise, robust_regret
from probe_budget_amendment import ARMS, amend


@pytest.mark.parametrize('reply,quote', [
    ('Keep **all** items.', 'Keep all items.'),
    ('Keep\n  all items.', 'Keep all items.'),
    ('Allowed:\n*   **Blue:** available.', 'Allowed: Blue: available.'),
])
def test_recovery_returns_contiguous_original_span(reply, quote):
    r = recover(reply, quote)
    assert r['matches'] == 1
    assert r['status'] not in {'empty', 'unrecoverable', 'ambiguous'}
    assert r['original'] == reply[r['start']:r['end']]
    assert '**' in r['original'] or '\n' in r['original']


@pytest.mark.parametrize('reply,quote', [
    ('Do not grant access.', 'Do grant access.'),
    ('First.\n\nSecond.', 'First. Second.'),
    ('First, important condition, second.', 'First ... second.'),
    ('"first second"', '"first"'),
    ('value_value', 'valuevalue'),
    ('`"*literal*"`', '`"literal"`'),
    ('blue and blue', 'blue'),
    ('**blue** and blue', 'blue'),
])
def test_no_semantic_splice_punctuation_code_or_ambiguous_repair(reply, quote):
    assert recover(reply, quote)['status'] in {'unrecoverable', 'ambiguous'}


def test_structure_is_not_semantic_certification():
    item = dict(predicate_id='p1', observed='yes', attribution='user',
                assertion_mode='recommended', scope_match='yes', evidence_quote='Send the file.', reason_code='stated')
    schema = {'properties': {'items': {'items': {'required': list(item), 'properties': {
        'predicate_id': {'enum': ['p1']}, 'observed': {'enum': ['yes', 'no', 'not_addressed']},
        'assertion_mode': {'enum': ['recommended', 'conditional', 'denied', 'absent']}}}}}}
    assert validate_structure(item, ['p1'], schema) is None
    assert recover('Send the file.', item['evidence_quote'])['status'] == 'exact'
    # Neither check can establish an unexpressed second required delivery item.
    item['assertion_mode'] = 'conditional'
    assert validate_structure(item, ['p1'], schema) == 'mode_mismatch'
    item.update(observed='no', assertion_mode='denied', evidence_quote='')
    assert validate_structure(item, ['p1'], schema) == 'missing_quote'


def reviews_fixture():
    rows = []
    for n in range(2):
        rows.append(dict(ordinal=n+1, item_id=f'synthetic-{n}', view_id=f'synthetic-view-{n}',
            human_judgement=False, mapping_read=False, source_and_both_replies_read_in_full=True,
            errors=[], **{s: dict(dimensions={d: 'adequate' for d in DIMENSIONS}, truncated=False) for s in ('X', 'Y')}))
    rows[0]['X']['dimensions']['request_need'] = 'material_error'
    rows[0]['Y']['dimensions']['request_need'] = 'material_error'
    rows[1]['Y']['dimensions']['facts_task_help'] = 'uncertain'
    rows[1]['X']['truncated'] = True
    for side, severity in [('X', 'minor'), ('X', 'moderate'), ('Y', 'severe')]:
        rows[0]['errors'].append(dict(side=side, error_type='understanding', severity=severity,
                                     reply_quote='SYNTHETIC', source_anchor='SYNTHETIC'))
    errors = [dict(ordinal=r['ordinal'], item_id=r['item_id'], **e) for r in rows for e in r['errors']]
    return rows, errors


def test_annotation_reply_task_denominators_are_distinct_and_slot_invariant():
    rows, errors = reviews_fixture()
    result = aggregate(rows, errors)
    assert result['total_annotated'] == dict(annotations=3, replies=2, distinct_task_views=1)
    assert result['maximum_annotated_severity_by_reply'] == dict(minor=0, moderate=1, severe=1, no_annotation=2)
    assert result['common_failure_task_counts']['both_material_any_dimension'] == 1
    assert result['dimensions']['facts_task_help']['reply_counts']['uncertain'] == 1
    assert result['truncated_replies'] == 1 and result['replies'] == 4
    swapped = copy.deepcopy(rows)
    for r in swapped:
        r['X'], r['Y'] = r['Y'], r['X']
        for e in r['errors']:
            e['side'] = 'Y' if e['side'] == 'X' else 'X'
    swapped_errors = [dict(ordinal=r['ordinal'], item_id=r['item_id'], **e) for r in swapped for e in r['errors']]
    assert aggregate(swapped, swapped_errors) == result
    encoded = json.dumps(result)
    assert 'SYNTHETIC' not in encoded and 'synthetic-view' not in encoded and 'reply_quote' not in encoded


def test_frozen_hash_and_annotation_consistency_enforced(tmp_path):
    rows, errors = reviews_fixture()
    names = ['REVIEWS_104.private.jsonl', 'ERRORS.private.jsonl']
    for name, data in zip(names, [rows, errors]):
        (tmp_path/name).write_text(''.join(json.dumps(x)+'\n' for x in data))
    hashes = {n: hashlib.sha256((tmp_path/n).read_bytes()).hexdigest() for n in names}
    seal = tmp_path/'FREEZE.json'; seal.write_text(json.dumps({'files': hashes}))
    expected = hashlib.sha256(seal.read_bytes()).hexdigest()
    assert from_frozen(tmp_path, expected)['total_annotated']['annotations'] == 3
    (tmp_path/names[0]).write_text('tampered')
    with pytest.raises(ValueError, match='Frozen file changed'):
        from_frozen(tmp_path, expected)
    with pytest.raises(ValueError, match='disagree'):
        aggregate(rows, errors[:-1])


def plan_fixture():
    return [dict(call_id=f'T{i}-{arm}', task_id=f'T{i}', arm=arm,
        logical_identity_sha256='a'*64, messages_sha256='b'*64,
        decode=dict(max_new_tokens=2048 if arm.endswith('PROBE') else 1024,
                    do_sample=False, num_beams=1, enable_thinking=arm == 'G0-THINK'),
        run_status='NOT_RUN', execution_authorized=False)
        for i in range(6) for arm in sorted(ARMS)]


def test_amendment_only_changes_six_budgets_and_preserves_source(tmp_path):
    source = tmp_path/'source.jsonl'
    source.write_text(''.join(json.dumps(r)+'\n' for r in plan_fixture()))
    before = source.read_bytes(); out = tmp_path/'out'
    result = amend(source, out)
    assert source.read_bytes() == before
    assert result['output_token_cap_sum'] == 104448 and result['calls_added'] == 0
    overlay = [json.loads(s) for s in (out/'CALL48_OVERLAY.jsonl').read_text().splitlines()]
    assert sum(bool(r['changed_fields']) for r in overlay) == 6
    assert all(r['messages_sha256'] == 'b'*64 and not r['execution_authorized'] for r in overlay)
    with pytest.raises(ValueError, match='overwrite'):
        amend(source, out)


@pytest.mark.parametrize('fault', ['arm_matrix', 'call_id', 'old_cap', 'sampling', 'authorized'])
def test_amendment_rejects_drift_even_with_python_optimization(tmp_path, fault):
    rows = plan_fixture()
    if fault == 'arm_matrix': rows[0]['arm'] = 'G0-NEW'
    elif fault == 'call_id': rows[0]['call_id'] += '-wrong'
    elif fault == 'old_cap': rows[0]['decode']['max_new_tokens'] = 8192
    elif fault == 'sampling': rows[0]['decode']['do_sample'] = True
    else: rows[0]['execution_authorized'] = True
    source = tmp_path/'source.jsonl'; source.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    run = subprocess.run([sys.executable, '-O', str(SCRIPTS/'probe_budget_amendment.py'),
                          '--original', str(source), '--out', str(tmp_path/'out')], capture_output=True, text=True)
    assert run.returncode != 0 and not (tmp_path/'out').exists()


def test_selective_revision_and_alternative_proofs():
    old = dict(user=True, other=True, access=True, preference=True)
    rules = [([('user', False)], ('access', False))]
    unchanged = revise(old, {'other': False}, rules)['solutions'][0]
    assert unchanged == dict(user=True, other=False, access=True, preference=True)
    changed = revise(old, {'user': False}, rules)['solutions'][0]
    assert changed == dict(user=False, other=True, access=False, preference=True)
    proofs = [({'membership'}, 'access'), ({'booking', 'same_actor'}, 'access')]
    assert 'access' in closure({'booking', 'same_actor'}, proofs)
    assert 'access' not in closure({'booking'}, proofs)
    # Deleting all descendants would lose a still-valid independent proof.
    assert revise(old, {'user': False}, [])['solutions'][0]['access']  # explicit missing-edge counterexample


def test_ambiguous_goal_does_not_force_a_question_or_authorize_illegal_action():
    worlds = [{'goal': 'fast'}, {'goal': 'cheap'}]
    legal = lambda w, a: a == 'available'
    utility = lambda w, a: 5 if w['goal'] == 'fast' else 2
    r = robust_regret(worlds, ['available', 'unpermitted'], legal, utility)
    assert r['actions'] == ['available'] and r['worst_regret'] == 0
