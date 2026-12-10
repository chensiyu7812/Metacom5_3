"""PR77 M0 relation-probe contract (CPU): group validation, 2/4-cell formulas, masks, two-pass gradient equivalence, budget."""
import hashlib
import json
import math

import pytest

from metacom_pm.need_aware.runtime import relation_probe as RP


def msgs(text):
    m = [{'role': 'system', 'content': 'You are a helpful assistant.'}, {'role': 'user', 'content': text}]
    return m, hashlib.sha256(json.dumps(m, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def cand(text, origin='constructed_source_grounded'):
    return dict(text=text, sha256=RP.textsha(text), origin=origin)


def four_cell(gid='g1', family='fam1', owner='own1', split='m0'):
    cells = []
    for k, sign in (('11', 1), ('10', -1), ('01', -1), ('00', -1)):
        m, s = msgs(f'authorised={k[0]} carrier_confirmed={k[1]}; can you ship to my new address?')
        cells.append(dict(cell=k, cell_id=f'{gid}:{k}', messages=m, messages_sha256=s, local_sign=sign, local_mask=1))
    return dict(protocol=RP.GROUP_PROTOCOL, group_id=gid, kind='four_cell', source_family=family, owner_id=owner, split=split,
                source_ids=['s1'], cells=cells,
                candidates=dict(pos=cand('Both conditions are met, so it can ship to the new address.'),
                                neg=cand('Not all conditions are met yet, so do not ship to the new address.')),
                edges=[dict(type='dir', i='11', j='10', tau=1, gamma=1., rationale='W=1: F decides'),
                       dict(type='inv', i='01', j='00', epsilon=.25, rationale='W=0: F irrelevant')])


def two_sided(gid='t1', family='fam2', owner='own2', split='m0'):
    cells = []
    for k, sign in (('1', 1), ('0', -1)):
        m, s = msgs(f'state={k}: should I remind her about the appointment?')
        cells.append(dict(cell=k, cell_id=f'{gid}:{k}', messages=m, messages_sha256=s, local_sign=sign, local_mask=1))
    return dict(protocol=RP.GROUP_PROTOCOL, group_id=gid, kind='two_sided', source_family=family, owner_id=owner, split=split,
                source_ids=['s2'], cells=cells, candidates=dict(pos=cand('Yes, remind her.'), neg=cand('No reminder is needed.')),
                edges=[])


def test_valid_groups_and_forward_count():
    s = RP.validate_groups([four_cell(), two_sided()])
    assert s == dict(groups=2, by_kind={'two_sided': 1, 'four_cell': 1}, forwards=8 + 4)


@pytest.mark.parametrize('mut,why', [
    (lambda g: g['cells'].pop(), 'cell count'),
    (lambda g: g['cells'][0].update(cell='12'), 'cells must be'),
    (lambda g: g['candidates']['neg'].update(text=g['candidates']['pos']['text'], sha256=g['candidates']['pos']['sha256']), 'identical'),
    (lambda g: g['candidates']['pos'].update(sha256='0' * 64), 'candidate pos sha'),
    (lambda g: g['candidates']['pos'].update(origin='model_score_selected'), 'origin'),
    (lambda g: g['cells'][0]['messages'][1].update(content='x'), 'messages sha'),
    (lambda g: g['edges'][0].update(tau=0), 'tau'),
    (lambda g: g['edges'][1].update(rationale=''), 'rationale'),
    (lambda g: g['cells'][1].update(local_mask=1, local_sign=0), 'local_sign'),
])
def test_group_refusals(mut, why):
    g = four_cell(); mut(g)
    with pytest.raises(RP.GroupError, match=why):
        RP.validate_group(g)


def test_candidate_or_label_inside_input_refused():
    g = four_cell()
    m, s = msgs('reference: Both conditions are met, so it can ship to the new address.')
    g['cells'][0].update(messages=m, messages_sha256=s)
    with pytest.raises(RP.GroupError, match='appears inside a cell input'):
        RP.validate_group(g)


def test_set_level_isolation():
    with pytest.raises(RP.GroupError, match='duplicate group'):
        RP.validate_groups([four_cell(), four_cell()])
    with pytest.raises(RP.GroupError, match='crosses splits'):
        RP.validate_groups([four_cell('a', split='m0'), four_cell('b', owner='o2', split='eval')])
    with pytest.raises(RP.GroupError, match='forbidden family'):
        RP.validate_groups([four_cell()], forbidden_families={'fam1'})
    g2 = four_cell('b', family='f9', owner='o9', split='eval')
    with pytest.raises(RP.GroupError, match='candidate text crosses splits'):
        RP.validate_groups([four_cell(), g2])


def test_two_sided_delta_is_not_a_reversal():
    st = RP.relation_stats('two_sided', {'1': 3., '0': 1.})
    assert st['delta'] == 2. and st['strict_reversal'] is False                 # (3, 1): delta > 0 without a reversal
    assert RP.relation_stats('two_sided', {'1': .2, '0': -.1})['strict_reversal'] is True


def test_four_cell_sign_pattern_does_not_fix_interaction_sign():
    d = {'11': .5, '10': -2., '01': -2., '00': -10.}                        # contract s3 counterexample
    st = RP.relation_stats('four_cell', d)
    assert all([st['signs']['11'], not st['signs']['10'], not st['signs']['01'], not st['signs']['00']])
    assert st['e_on'] == 2.5 and st['e_off'] == 8. and st['interaction'] < 0


def test_edge_bound_implies_interaction():
    gamma, eps = 1., .25
    d = {'11': .6, '10': -.4, '01': -1., '00': -1.2}                        # e_on = 1.0 >= gamma, |e_off| = .2 <= eps
    st = RP.relation_stats('four_cell', d)
    assert st['e_on'] >= gamma and abs(st['e_off']) <= eps and st['interaction'] >= gamma - eps
    L = RP.group_losses(four_cell(), d)
    assert L['dir'] == 0. and L['inv'] == 0.


def test_losses_values_and_masks():
    g = four_cell()
    d = {'11': 0., '10': 0., '01': 1., '00': 0.}
    L = RP.group_losses(g, d, margin=.5)
    sp = lambda x: math.log1p(math.exp(x))
    assert L['loc'] == pytest.approx((3 * sp(.5) + sp(1.5)) / 4) and L['dir'] == pytest.approx(1.) and L['inv'] == pytest.approx(.75 ** 2)
    assert L['edge'] == pytest.approx((1. + .5625) / 2)
    for c in g['cells']:
        c['local_mask'] = 0
    g['edges'] = []
    L = RP.group_losses(g, d)
    assert L['loc'] is None and L['edge'] is None and RP.rel_objective(L) is None
    assert L['coverage'] == dict(local_cells=0, dir_edges=0, inv_edges=0)


def test_rel_without_edges_falls_back_to_local_and_local_arm():
    L = dict(loc=2., edge=None)
    assert RP.rel_objective(L, lam=.1) == pytest.approx(.2)
    L = dict(loc=2., edge=4.)
    assert RP.rel_objective(L, lam=.1, alpha=.25, c=2.) == pytest.approx(.1 * (.75 * 2 + .25 * 2 * 4))
    assert RP.rel_objective(L, lam=.1, arm='LOCAL') == pytest.approx(.2)


def test_two_pass_gradient_equals_joint_graph():
    """Tiny deterministic 'model': s(x, y) = mean_t log softmax(W phi(x,y,t))[y_t]. Joint graph gradient of the group
    objective == pass-2 gradient of sum_k coef_k * s_k with pass-1 coefficients."""
    torch = pytest.importorskip('torch')
    torch.manual_seed(0)
    g = four_cell()
    feats = {(c, s): torch.randn(5, 7, dtype=torch.float64) for c in RP.FOUR_CELL_ORDER for s in ('pos', 'neg')}
    tgt = {(c, s): torch.randint(0, 11, (5,)) for c in RP.FOUR_CELL_ORDER for s in ('pos', 'neg')}
    W = torch.randn(7, 11, dtype=torch.float64, requires_grad=True)

    def score(k):
        lp = torch.log_softmax(feats[k] @ W, -1)
        return lp.gather(-1, tgt[k].unsqueeze(-1)).mean()

    scores = {c: (score((c, 'pos')), score((c, 'neg'))) for c in RP.FOUR_CELL_ORDER}
    d = {c: p - n for c, (p, n) in scores.items()}
    joint = RP.rel_objective(RP.group_losses(g, d), lam=.1, alpha=.25, c=1.5)
    gj, = torch.autograd.grad(joint, W)
    with torch.no_grad():
        plain = {c: (float(score((c, 'pos'))), float(score((c, 'neg')))) for c in RP.FOUR_CELL_ORDER}
    coef = RP.two_pass_coefficients(g, plain, lam=.1, alpha=.25, c=1.5)
    total = sum(coef[(c, s)] * score((c, s)) for c in RP.FOUR_CELL_ORDER for s in ('pos', 'neg'))
    g2, = torch.autograd.grad(total, W)
    assert torch.allclose(gj, g2, atol=1e-12)


def test_budget_shape():
    b = RP.m0_budget([[900] * 8] * 6 + [[800] * 4] * 18, adapters=2)
    assert b['forwards'] == (48 + 72) * 2 and b['worst_s'] >= b['upper_s'] >= b['expected_s'] and b['cap_s'] % 100 == 0
