"""NAC v1.2 integration B5: capability-mixed objective (F09) and plan-level edges as ordinary endpoints (F10)."""
from types import SimpleNamespace

import pytest
import torch

from metacom_pm.need_aware.adaptive_v1 import capability_train as CT
from metacom_pm.need_aware.runtime import lora as LORA

V = 23


class Tiny(torch.nn.Module):
    def __init__(self):
        super().__init__()
        g = torch.Generator().manual_seed(0)
        self.embed_tokens = torch.nn.Embedding(V, 8)
        self.q_proj = torch.nn.Linear(8, 8)
        self.v_proj = torch.nn.Linear(8, 8)
        self.lm_head = torch.nn.Linear(8, V)
        for p in self.parameters():
            torch.nn.init.normal_(p, std=.5, generator=g)

    def forward(self, input_ids, logits_to_keep=None, **kw):
        h = self.embed_tokens(input_ids)
        h = h + torch.tanh(self.q_proj(h)) + torch.cumsum(self.v_proj(h), 1) / torch.arange(1, h.shape[1] + 1).view(1, -1, 1)
        lg = self.lm_head(h)
        return SimpleNamespace(logits=lg[:, -logits_to_keep:] if logits_to_keep else lg)


def model():
    m = Tiny()
    LORA.apply(m, suffixes=('q_proj', 'v_proj'), r=2, alpha=4, seed=17)
    with torch.no_grad():
        for n, p in m.named_parameters():
            if 'lora_B' in n:
                p.normal_(std=.3, generator=torch.Generator().manual_seed(3))
    return m


class NoGuard:
    def check(self):
        pass

    def elapsed(self):
        return 0.


def items():
    out = []
    for f in range(4):
        out.append(CT.item(f'pol{f}', 'policy.judge', f'fam{f}', 120, {'fits.label': 3, 'fits.reason': 40, 'syntax': 77},
                           {'fits.label:supervised': 3}))
        out.append(CT.item(f'rel{f}', 'assess.relation', f'fam{f}', 13, {'rel.relation': 3, 'syntax': 10}))
        if f < 2:                                   # families of unequal size inside a task
            out.append(CT.item(f'pol{f}b', 'policy.judge', f'fam{f}', 90))
    return out


def test_cap_coefficients_are_the_target_objective():
    its = items()
    c = CT.coefficients(its, 'C-cap', {'policy.judge': 2.0, 'assess.relation': 1.0})
    assert sum(c.values()) == pytest.approx(1.0)
    pol = sum(v for k, v in c.items() if k.startswith('pol'))
    assert pol == pytest.approx(2 / 3)                           # lambda_k / Lambda, whatever the token counts
    assert c['pol0'] == c['pol0b'] == pytest.approx(2 / 3 / 4 / 2)   # E_family then E_view
    assert c['pol2'] == pytest.approx(2 / 3 / 4)
    assert c['rel0'] == c['rel3']                                # 13-token rows are not down-weighted


def test_pool_is_ordinary_token_weighting_and_missing_lambda_refused():
    its = items()
    c = CT.coefficients(its, 'C-pool')
    assert c['pol2'] / c['rel2'] == pytest.approx(120 / 13)
    with pytest.raises(ValueError):
        CT.coefficients(its, 'C-cap', {'policy.judge': 1.0})


def test_sampler_covers_every_row_once_per_epoch():
    its = items()
    steps = CT.pack(its, 4, 17, 2)
    for ep in steps:
        assert sorted(i for st in ep for i in st) == sorted(it['item_id'] for it in its)


def test_legacy_g_task_shows_length_weighting_and_packing_dependence():
    its = items()
    steps = CT.pack(its, 5, 5, 6)          # families of 3 and 2 rows share steps differently per epoch
    leg = CT.legacy_g_task_weights(its, steps)
    acc = CT.accounting(its, steps, CT.coefficients(its, 'C-cap', {'policy.judge': 1., 'assess.relation': 1.}), 'C-cap')
    assert acc['tasks']['policy.judge']['objective_share'] == pytest.approx(.5)
    assert leg['task_share']['policy.judge'] > .85                # one 'semantic' bucket: share follows tokens
    assert leg['corr_weight_vs_tokens'] > .5
    assert leg['same_row_weight_ratio_across_epochs']['max'] > 1.0   # same row, other packing, other weight
    assert acc['tasks']['policy.judge']['effective_label_units'] == {'fits.label:supervised': 12}


def masked_row(rid, task, fam, body, mask, fields):
    prompt = [1, 5, 7, 9]
    ids = prompt + body
    labels = [-100] * len(prompt) + [t if m else -100 for t, m in zip(body, mask)]
    return dict(row_id=rid, task_key=task, family_id=fam, input_ids=ids, labels=labels, prompt_tokens=len(prompt),
                body_fields=fields)


def test_masked_positions_carry_no_loss():
    m = model()
    a = masked_row('r', 'policy.judge', 'f', [3, 4, 6, 0], [1, 0, 1, 1], ['dep.ref', 'keyword.fits', 'fits.label', 'terminal'])
    b = dict(a, input_ids=a['input_ids'][:5] + [11] + a['input_ids'][6:])   # change ONLY the masked target token
    b['labels'] = a['labels'][:5] + [-100] + a['labels'][6:]
    na, fa = CT.masked_token_nll(m, a, 'cpu')
    assert fa == ['dep.ref', 'fits.label', 'terminal'] and na.numel() == 3
    nb, _ = CT.masked_token_nll(m, b, 'cpu')
    assert float(na[0]) == pytest.approx(float(nb[0]))           # the position before the masked token is unchanged
    full = torch.log_softmax(m(input_ids=torch.tensor([a['input_ids']])).logits[0, 3:-1].float(), -1)
    want = -full[[0, 2, 3], [3, 6, 0]]
    assert torch.allclose(na, want, atol=1e-5)


def test_field_group_row_loss_is_equal_mix_of_group_means():
    nll = torch.tensor([1., 3., 5., 7.])
    fields = ['fits.label', 'fits.reason', 'fits.reason', 'syntax']
    assert float(CT.row_loss(nll, fields)) == pytest.approx(4.0)
    assert float(CT.row_loss(nll, fields, 'field_group')) == pytest.approx((1 + 4 + 7) / 3)


def rows():
    return [masked_row('p1', 'policy.judge', 'f1', [3, 4, 6, 0], [1, 0, 1, 1], ['dep.ref', 'keyword.fits', 'fits.label', 'terminal']),
            masked_row('p2', 'policy.judge', 'f2', [8, 4, 2, 0], [1, 1, 1, 0], ['dep.ref', 'dep.relation', 'fits.label', 'terminal']),
            masked_row('r1', 'assess.relation', 'f1', [12, 13, 0], [1, 1, 1], ['rel.pair', 'rel.relation', 'terminal'])]


def _grads(m):
    return torch.cat([p.grad.flatten() for _, p in LORA.trainable(m)])


def test_step_gradient_is_sum_of_task_gradients_and_epoch_mean_is_packing_free():
    rs = rows()
    its = [CT.item(r['row_id'], r['task_key'], r['family_id'], sum(x != -100 for x in r['labels'])) for r in rs]
    coef = CT.coefficients(its, 'C-cap', {'policy.judge': 1., 'assess.relation': 1.})
    cfg = CT.config('C-cap')
    m = model()
    params = [p for _, p in LORA.trainable(m)]
    total, parts = CT.accumulate_cap_step(m, rs, coef, cfg, scale=1, params=params, guard=NoGuard(), device='cpu')
    g_all = _grads(m).clone()
    assert set(parts['tasks']) == {'policy.judge', 'assess.relation'} and len(parts['task_grad_cosine']) == 1
    norms = []
    for task in ('assess.relation', 'policy.judge'):
        for p in params:
            p.grad = None
        sub = [r for r in rs if r['task_key'] == task]
        CT.accumulate_cap_step(m, sub, coef, dict(cfg, task_grad_diagnostics=False), scale=1, params=params,
                               guard=NoGuard(), device='cpu')
        norms.append((task, _grads(m).clone()))
    assert torch.allclose(norms[0][1] + norms[1][1], g_all, atol=1e-6)
    assert parts['tasks']['policy.judge']['grad_norm'] == pytest.approx(float(norms[1][1].norm()), rel=1e-5)
    # epoch mean of S * sum_{step} c_i loss_i equals sum_i c_i loss_i for ANY packing
    vals = {}
    for packing in ([[0, 1], [2]], [[0], [1, 2]], [[0, 1, 2]]):
        S = len(packing)
        tot = 0.
        for st in packing:
            for p in params:
                p.grad = None
            t, _ = CT.accumulate_cap_step(m, [rs[i] for i in st], coef, dict(cfg, task_grad_diagnostics=False), scale=S,
                                          params=params, guard=NoGuard(), device='cpu')
            tot += t
        vals[str(packing)] = tot / S
    assert max(vals.values()) == pytest.approx(min(vals.values()), rel=1e-6) == pytest.approx(total, rel=1e-6)


def test_train_capability_runs_and_logs_tasks():
    rs = rows()
    its = [CT.item(r['row_id'], r['task_key'], r['family_id'], 3) for r in rs]
    coef = CT.coefficients(its, 'C-cap', {'policy.judge': 1., 'assess.relation': 1.})
    cfg = CT.config('C-cap', epochs=2)
    steps = CT.pack(its, 2, 17, 2)
    by = {r['row_id']: r for r in rs}
    enc = [[[by[i] for i in st] for st in ep] for ep in steps]
    m = model()
    out = CT.train_capability(m, enc, coef, cfg, guard=NoGuard(), max_steps=sum(len(ep) for ep in enc), smoke_steps=10 ** 6)
    assert out['complete'] and out['realised']['all_finite'] and out['realised']['zero_update_steps'] == 0
    assert set(out['tasks']) == {'policy.judge', 'assess.relation'}
    assert out['tasks']['assess.relation']['coef_sum'] == pytest.approx(out['scale'] * .5 * 2)   # lambda share x epochs


def test_from_reply_supervises_every_body_token():
    enc = SimpleNamespace(input_ids=(1, 5, 3, 4, 0), labels=(-100, -100, 3, 4, 0), prompt_tokens=2, target_tokens=3)
    r = CT.from_reply('x', 'reply', 'f', enc)
    assert r['body_fields'] == ['reply', 'reply', 'terminal']
    nll, fields = CT.masked_token_nll(model(), r, 'cpu')
    assert nll.numel() == 3


def test_plan_edges_are_two_ordinary_endpoints_and_both_ends_metric():
    import json
    fit = [dict(fit_id=f'x{i}', origin=dict(case_id=c), messages=[dict(role='user', content=json.dumps(dict(query=dict(plan_id='e1'))))])
           for i, c in enumerate(('B', 'A'))]
    pol = [dict(row_id='rt:cf:B', source=dict(case_id='B'), expect=dict(plans=dict(P1=dict(aid='e1', fits='yes')))),
           dict(row_id='rt:cf:A', source=dict(case_id='A'), expect=dict(plans=dict(P2=dict(aid='e1', fits='no'))))]
    edges = [dict(edge_id='PE1', before_fit_id='x0', after_fit_id='x1', before_y=1, after_y=0, effect='invalidated')]
    t = CT.edge_targets(edges, fit, pol)
    assert t[0]['carried'] and t[0]['kind'] == 'change' and t[0]['after'] == dict(row_id='rt:cf:A', plan='P2', fits='no')
    m = CT.edge_metrics(t, {('rt:cf:B', 'P1'): 'yes', ('rt:cf:A', 'P2'): 'yes'})
    assert m['change'] == dict(edges=1, both=0, before=1, after=0, missing=0, both_rate=0.0)
