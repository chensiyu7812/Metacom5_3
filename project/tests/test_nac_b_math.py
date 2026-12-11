"""Journal-B math audit / candidate properties (CPU, exact or small numeric). Mirrors scripts/.../b/math_checks.py
C1-C9; the synthetic learning experiment is not a test (it is a reported mechanism demonstration)."""
import sys
from pathlib import Path

import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
import math_checks as MC  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import acceptability as AQ  # noqa: E402


def test_change_third_term_is_implied_acts_on_contrast_only_and_admits_non_reversal():
    r = MC.c1_change_third_term(n=20000)
    assert r['implied_violations'] == 0 and r['third_zero_but_margins_violated'] > 0
    assert r['grad_wrt_condition_independent_mean_max_abs'] == 0.0
    cx = r['non_reversal_counterexample']
    assert cx['third'] < 1e-12 and cx['first_two'] > 0 and not cx['reversal']
    assert r['oriented_grad_opposite_sign_points'] == 0


def test_identification_needs_counterfactual_anchors_not_the_change_term():
    v = MC.c2_identification()['variants']
    assert v['obs_pairs']['test_correct'] == 0 and all(t['tie'] for t in v['obs_pairs']['test'])
    assert v['obs_plus_cf_pairs']['test_correct'] == 2
    assert v['obs_plus_cf_pairs_plus_change']['test_correct'] == 2
    assert v['obs_plus_cf_pairs_plus_change']['w_listen_minus_practical'] == pytest.approx(
        v['obs_plus_cf_pairs']['w_listen_minus_practical'], abs=1e-3)
    assert v['obs_pairs_plus_change_only_lam1']['test_correct'] < 2


def test_equality_keep_penalises_legitimate_shift_and_accepts_consistent_error():
    r = MC.c3_keep()
    assert r['legitimate_change_penalised']['equality_keep_loss'] > 0 == r['legitimate_change_penalised']['set_keep_loss']
    assert r['jointly_wrong_unpenalised']['equality_keep_loss'] == 0


def test_pair_loss_is_shift_invariant_so_absolute_threshold_is_unidentified():
    r = MC.c4_shift_invariance()
    assert r['pair_loss_original'] == pytest.approx(r['pair_loss_shifted'])
    assert r['fraction_above_zero_original'] != r['fraction_above_zero_shifted']


def test_implemented_family_weighting_is_length_weighted_and_per_step():
    r = MC.c5_family_weighting()
    assert r['implemented_family_shares_equal_per_token_loss'] == {'F1': pytest.approx(8 / 9, abs=1e-3), 'F2': pytest.approx(1 / 9, abs=1e-3)}
    assert r['one_skill_row_share_in_step_with_15_reply_rows'] == pytest.approx(0.5)


def test_behaviour_labels_move_state_mass_only_between_quotient_classes():
    r = MC.c6_quotient_gradient()
    assert r['classes'][0] == r['classes'][1] != r['classes'][2]
    assert r['within_class_grad_difference'] == 0.0 and r['across_class_grad_difference'] > 0


def test_label_dependent_weights_tilt_observation_weights_do_not():
    r = MC.c7_weight_tilt()
    assert r['minimiser_constant_weight'] == pytest.approx(0.2, abs=1e-3)
    assert r['minimiser_observation_weight'] == pytest.approx(0.2, abs=1e-3)
    assert r['minimiser_label_dependent_weight'] == pytest.approx(r['closed_form_tilt'], abs=1e-3)


def test_single_field_interventions_miss_an_interaction():
    r = MC.c8_interaction()
    assert set(r['single_field_error_decisions'].values()) == {r['decision']}
    assert r['joint_error_decision'] != r['decision'] and r['decision_unacceptable_after_joint_error']
    assert r['observation_weights_at_point_mass'] == [0.0, 0.0]


def test_evpi_clarify_rule():
    c = MC.c9_evpi()['cases']
    assert c['certain']['evpi'] == 0 and not c['certain']['decision']['clarify']
    assert c['split_shared_acceptable']['evpi'] == 0 and not c['split_shared_acceptable']['decision']['clarify']
    assert c['split_disjoint']['evpi'] == pytest.approx(c['split_disjoint']['one_minus_max_p'])
    assert c['split_disjoint']['evpi'] > 0.3
    assert c['split_disjoint']['decision']['clarify']


def test_acceptability_loss_masks_unknown_and_decision_weights_ignore_labels():
    pa = torch.tensor([[0.9, 0.2, 0.5]], dtype=torch.float64, requires_grad=True)
    AQ.acceptability_loss(pa, torch.tensor([[1, 0, -1]])).backward()
    assert pa.grad[0, 2] == 0 and pa.grad[0, 0] < 0 < pa.grad[0, 1]
    states, _ = AQ.product_space((2, 2))
    acc = torch.tensor([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0], [0.0, 1.0]], dtype=torch.float64)
    fp = [torch.tensor([0.5, 0.5], dtype=torch.float64), torch.tensor([0.7, 0.3], dtype=torch.float64)]
    w1 = AQ.decision_weights(fp, states, acc, (2, 2))
    w2 = AQ.decision_weights(fp, states, acc, (2, 2))          # no label argument exists: same observation -> same w
    assert all(torch.equal(a, b) for a, b in zip(w1, w2))
