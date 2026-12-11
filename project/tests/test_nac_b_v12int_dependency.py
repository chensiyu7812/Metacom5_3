"""NAC v1.2 integration B6: d2 condition model properties and d1 counterexamples (synthetic tensors)."""
import pytest
import torch

from metacom_pm.need_aware.adaptive_v1 import dependency as D

d = 4


def setup(seed=0):
    torch.manual_seed(seed)
    m = D.ConditionScorer(d)
    xa = torch.randn(2, d)
    xc = torch.randn(1, d)
    xp = torch.randn(3, d)
    return m, xa, xc, xp


def force(m, *, rel, violated):
    """Make the heads output a fixed relation / condition for every pair (bias-only)."""
    with torch.no_grad():
        m.rel.weight.zero_(); m.cond.weight.zero_()
        m.rel.bias.fill_(-20.); m.rel.bias[D.RELATIONS_D2.index(rel)] = 20.
        m.cond.bias.fill_(-20.); m.cond.bias[D.COND_D2.index('violated' if violated else 'satisfied')] = 20.


def test_violated_necessary_condition_cannot_be_offset_by_supports():
    m, xa, xc, xp = setup()
    with torch.no_grad():
        m.soft.fill_(0.); m.soft[D.RELATIONS_D2.index('supports')] = 50.          # huge support weight
    force(m, rel='supports', violated=False)
    p_support = m.probability(xa, xc, xp)
    assert bool((p_support > .99).all())
    # one more proposition that is a violated limit: the gate drives the score to ~0 whatever the supports
    xp2 = torch.cat([xp, torch.randn(1, d)])
    r0 = m.rel.bias.clone()

    def heads(xa_, xc_, xp_):
        z = D._pac(xp_, xa_, xc_)
        r, k = m.rel(z), m.cond(z)
        r[-1] = torch.tensor([-20., 20., -20., -20., -20., -20.])                  # last prop: limits
        k[-1] = torch.tensor([-20., 20., -20.])                                     # ... violated
        return r, k
    m.heads = heads
    p = m.probability(xa, xc, xp2)
    assert bool((p < 1e-5).all())                                                 # numeric floor of the q clamp
    assert torch.equal(m.rel.bias, r0)


def test_gate_is_monotone_in_violation_probability():
    m, xa, xc, xp = setup(1)
    vals = []
    for b in (-5., -1., 0., 1., 5.):
        with torch.no_grad():
            m.cond.bias.zero_(); m.cond.bias[D.COND_D2.index('violated')] = b
        vals.append(m.probability(xa, xc, xp))
    for lo, hi in zip(vals[1:], vals[:-1]):
        assert bool((lo <= hi + 1e-7).all())


def test_d2_reads_the_context_and_d1_cannot():
    m, xa, xc, xp = setup(2)
    xc2 = xc + 3.
    r1, _ = m.heads(xa, xc, xp)
    r2, _ = m.heads(xa, xc2, xp)
    assert not torch.allclose(r1, r2)
    d1 = D.DependencyScorer(d)
    ps = torch.zeros(3, dtype=torch.long)
    assert torch.allclose(d1(xa, xc, xp, ps), d1(xa, xc2, xp, ps))                 # d1 counterexample: blind to context


def test_d1_soft_sum_lets_supports_offset_a_violation():
    torch.manual_seed(3)
    d1 = D.DependencyScorer(d)
    xa, xc = torch.randn(1, d), torch.randn(1, d)
    with torch.no_grad():
        d1.rel.weight.zero_(); d1.rel.bias.fill_(-20.)
        d1.v.zero_()
        d1.v[D.RELATIONS.index('constrains')] = -2.
        d1.v[D.RELATIONS.index('supports')] = 1.
    ps = torch.zeros(1, dtype=torch.long)
    xp_v = torch.randn(1, d)

    def rel_for(kinds):
        def f(xa_, xp_):
            out = torch.full((xp_.shape[0], xa_.shape[0], len(D.RELATIONS)), -20.)
            for i, k in enumerate(kinds):
                out[i, :, D.RELATIONS.index(k)] = 20.
            return out
        return f
    d1.relations = rel_for(['constrains'])
    s_viol = d1(xa, xc, xp_v, ps)
    d1.relations = rel_for(['constrains', 'supports', 'supports', 'supports'])
    s_viol_sup = d1(xa, xc, torch.randn(4, d), torch.zeros(4, dtype=torch.long))
    assert float(s_viol_sup) > float(s_viol) + 2.5                                   # violation compensated (d1 defect)


def test_duplicates_change_d1_but_dedupe_removes_them():
    torch.manual_seed(4)
    d1 = D.DependencyScorer(d)
    xa, xc, xp = torch.randn(1, d), torch.randn(1, d), torch.randn(2, d)
    with torch.no_grad():
        d1.v.normal_()
    ps = torch.zeros(2, dtype=torch.long)
    dup = torch.cat([xp, xp[:1]])
    assert not torch.allclose(d1(xa, xc, xp, ps), d1(xa, xc, dup, torch.zeros(3, dtype=torch.long)))
    kept, where = D.dedupe_props(['Budget $800', 'Likes tea', '  budget   $800 '])
    assert kept == [0, 1] and where == [0, 1, 0]


def test_masked_labels_carry_no_gradient_and_needs_has_no_label_here():
    m, xa, xc, xp = setup(5)
    y = torch.tensor([D.MASK, D.MASK])
    dep = torch.full((3, 2), D.MASK)
    cond = torch.full((3, 2), D.MASK)
    loss = D.case_loss_d2(m, xa, xc, xp, torch.zeros(3, dtype=torch.long), y, dep, cond)
    loss.backward()
    assert float(loss) == 0.0 and all(p.grad is None or float(p.grad.abs().sum()) == 0. for p in m.parameters())
    assert D.RELATIONS_D2[0] == 'needs' and D.RELATIONS_D2 == ('needs', 'limits', 'supports', 'shapes', 'irrelevant', 'unknown')


@pytest.mark.parametrize('cls', [D.PlanOnlyScorer, D.InteractionScorer, D.JointScorer, D.FlatAuxScorer])
def test_baselines_shapes(cls):
    torch.manual_seed(6)
    m = cls(d)
    xa, xc, xp = torch.randn(3, d), torch.randn(1, d), torch.randn(2, d)
    assert m(xa, xc, xp, torch.zeros(2, dtype=torch.long)).shape == (3,)
    if cls is D.FlatAuxScorer:
        assert m.relations(xa, xc, xp).shape == (2, 3, len(D.RELATIONS_D2))
