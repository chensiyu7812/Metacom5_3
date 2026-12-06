"""Portable statistical/identity checks; no experiment data or model calls."""
import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('g0g1_frozen_paired', SCRIPTS / 'g0g1_frozen_paired.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_unknown_and_partial_are_not_wrong_or_forced_winners():
    assert m.category('uncertain', 'adequate') == 'unknown_or_not_applicable'
    assert m.category('partial_or_minor', 'partial_or_minor') == 'both_partial'
    assert m.category('material_error', 'partial_or_minor') == 'improved'
    assert m.category('adequate', 'partial_or_minor') == 'regressed'
    assert m.category('material_error', 'material_error') == 'both_material_error'


def test_shared_views_are_averaged_before_families():
    observed = [('s', 'shared', 1), ('s', 'shared', 1), ('s', 'independent', -1)]
    result = m.family_stats(observed, 100, 3)
    assert result['mean'] == 0  # independent-view average would incorrectly be 1/3
    assert result['families_total'] == result['families_evaluable'] == 2
    assert result['families_positive'] == result['families_negative'] == 1
    assert result == m.family_stats(observed, 100, 3)


def test_unknown_does_not_become_a_negative_and_strata_stay_fixed():
    result = m.family_stats([('a', 'u', None), ('a', 'a', 1), ('b', 'b', -1)], 100, 7)
    assert result['families_total'] == 3
    assert result['families_evaluable'] == 2
    assert result['ci95'] == [0, 0]  # each nonempty stratum has only one family
    assert m.family_stats([('a', 'u', None)], 10, 7)['mean'] is None


def test_no_release_means_no_map_access(tmp_path):
    handoff = tmp_path / 'handoff'
    handoff.mkdir()
    p = handoff / 'B_V21_G0G1_UNBLIND_FOR_A.json'
    p.write_text('{}')
    with pytest.raises(ValueError, match='Hash mismatch'):
        m.load_verified(handoff, tmp_path, {'bindings': {'handoff_sha256': 'wrong'}})


def test_aggregate_counts_annotations_separately_from_replies():
    dims = {d: 'adequate' for d in m.DIMENSIONS}
    def model(errors):
        return {'dimensions': dict(dims), 'annotations': errors, 'truncated': False,
                'severe_observed_error': False}
    e = {'error_type': 'understanding', 'severity': 'moderate'}
    rows = [{'family': 'family', 'source': 'ESConv',
             'models': {'G0': model([e, e]), 'G1': model([])}}]
    result = m.summarize(rows, {'bootstrap_replicates': 10, 'bootstrap_seed': 1})
    assert result['errors']['G0']['all']['annotations'] == 2
    assert result['errors']['G0']['all']['replies'] == 1
    assert result['error_type_presence']['understanding']['counts']['removed'] == 1
    assert result['any_material_dimension']['counts']['neither_present'] == 1
    assert 'family' not in str(result.keys())
