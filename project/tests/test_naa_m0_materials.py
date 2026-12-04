"""Portable M0 preparation checks; no private sources, tokenizer or model."""
import copy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts/need_aware'))
from m0_materials import make_cell, score_diagnostics, validate_group
from mixed_supervision_prepare import textsha


def group(four=False):
    records = [dict(original_text='Fictional rule: both conditions are required.',
                    original_text_sha256=textsha('Fictional rule: both conditions are required.'))]
    v = dict(view_id='fixture', owner_id='fixture', source_family='fixture', records=records)
    factors = [(0, 0), (0, 1), (1, 0), (1, 1)] if four else [(0,), (1,)]
    cells = [make_cell(v, [{'role': 'user', 'content': str(f)}], ''.join(map(str, f)),
                      (1 if f == (1, 1) else -1) if four else (1 if f == (0,) else -1),
                      1, 'Explicit fictional source decision.', list(f) if four else None) for f in factors]
    return dict(split='M0-fit-diagnostic', g1_fit_eligible=False, cells=cells,
                candidates=[dict(candidate_id=c, output=c, output_sha256=textsha(c),
                                 origin='constructed_source_grounded') for c in ('yes', 'no')],
                edges=[])


def test_positive_delta_does_not_establish_reversal():
    g = group()
    result = score_diagnostics(g, {'0': [3, 0], '1': [1, 0]})
    assert result['d']['0'] - result['d']['1'] > 0
    assert result['local_sign_all_correct'] is False
    assert result['natural_behavior_result'] is None


def test_correct_four_cell_signs_do_not_imply_positive_interaction():
    g = group(True)
    result = score_diagnostics(g, {'00': [-10, 0], '01': [-2, 0], '10': [-2, 0], '11': [.5, 0]})
    assert result['local_sign_all_correct'] is True
    d = result['d']
    assert (d['11'] - d['10']) - (d['01'] - d['00']) < 0


def test_no_eligible_local_cells_is_unknown_not_success():
    g = group()
    for c in g['cells']:
        c['local_mask'] = 0
    result = score_diagnostics(g, {'0': [0, 0], '1': [0, 0]})
    assert result['eligible_local_cells'] == 0
    assert result['local_sign_all_correct'] is None


def test_masked_optional_actions_cannot_create_direction_edge():
    g = group(); g['cells'][1]['local_mask'] = 0
    g['edges'] = [dict(kind='direction', i='0', j='1', tau=1, gamma=1, semantic_reason_zh='invalid')]
    with pytest.raises(ValueError, match='Masked optional'):
        validate_group(g)


def test_closing_condition_invariance_is_independent_check():
    g = group(True)
    g['edges'] = [dict(kind='invariance', i='01', j='00', epsilon=.25, semantic_reason_zh='W is closed')]
    result = score_diagnostics(g, {'00': [-10, 0], '01': [-2, 0], '10': [-2, 0], '11': [.5, 0]})
    assert result['local_sign_all_correct']
    assert result['edges'][0]['passed'] is False


@pytest.mark.parametrize('fault', ['output', 'message', 'source', 'candidate_dup', 'cell_dup', 'fit', 'origin'])
def test_material_identity_tampering_is_rejected(fault):
    g = group()
    if fault == 'output': g['candidates'][0]['output'] += '!'
    elif fault == 'message': g['cells'][0]['normal_messages'][0]['content'] += '!'
    elif fault == 'source': g['cells'][0]['source_records'][0]['original_text'] += '!'
    elif fault == 'candidate_dup': g['candidates'][1] = copy.deepcopy(g['candidates'][0])
    elif fault == 'cell_dup': g['cells'][1]['cell_id'] = g['cells'][0]['cell_id']
    elif fault == 'fit': g['g1_fit_eligible'] = True
    elif fault == 'origin': g['candidates'][0]['origin'] = 'human_gold'
    with pytest.raises(ValueError): validate_group(g)


def test_incomplete_score_grid_is_rejected():
    with pytest.raises(ValueError, match='Complete group'):
        score_diagnostics(group(), {'0': [1, 0]})


@pytest.mark.parametrize('scores', [[float('nan'), 0], [float('inf'), 0], [0], [None, 0], [True, 0]])
def test_nonfinite_or_missing_scores_cannot_become_behavior_failures(scores):
    with pytest.raises(ValueError, match='Two finite'):
        score_diagnostics(group(), {'0': scores, '1': [1, 0]})


def test_incorrect_factorial_truth_table_is_rejected():
    g = group(True); g['cells'][0]['sigma'] = 1
    with pytest.raises(ValueError, match='truth table'):
        validate_group(g)
