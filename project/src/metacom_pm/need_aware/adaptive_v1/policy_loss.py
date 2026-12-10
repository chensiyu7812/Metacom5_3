"""Conditioned value with change / keep structure (METHOD s5). torch, CPU or GPU, shape-agnostic.

d(x; a, b) = V(x, a) - V(x, b). With a reliable direction s in {+1, -1} for anchor x:
  L_pair   = softplus(-s d)                                 (unknown / acceptable alternatives: masked, never negatives)
  L_tie    = relu(|d| - tol)^2                              (confirmed equivalence within a tolerance)
  L_change = relu(m - s d(x)) + relu(m + s d(x')) + eta relu(2m - s (d(x) - d(x')))
             -- true reversal family x, x' sharing the comparable actions a, b; the third term is the shared group
                direction constraint (whether it adds anything beyond the two margins is an ablation, not a claim)
  L_keep   = relu(|d(x) - d(x~)| - eps)^2                   (irrelevant memory / paraphrase: same relative value)
  L        = L_pair + lam_c L_change + lam_p L_keep + lam_2 ||theta||^2, each term FAMILY-WEIGHTED (every family
             contributes equally, however many variants it has) and normalised by its own valid count (missing -> 0).
For the Generator the same terms are applied to delta = mean-token log-prob(chosen) - log-prob(rejected), each anchor
oriented chosen-minus-rejected (so s = +1 per anchor): L_change = relu(m-delta_x)+relu(m-delta_x')+eta relu(2m-delta_x-delta_x').
DPO (fixed reference, sequence log-probs) is a separate, explicitly named option -- a reference-free margin is never
called DPO.
"""
from __future__ import annotations

from collections import Counter

DEFAULTS = dict(lam_change=0.1, lam_keep=0.1, margin=0.2, eps=0.1, eta=1.0, l2=1e-3, tie_tol=0.1)


def _t():
    import torch
    return torch


def pair_loss(d, s):
    F = _t().nn.functional
    return F.softplus(-s * d)


def tie_loss(d, tol):
    torch = _t()
    return torch.relu(d.abs() - tol) ** 2


def change_loss(dx, dxp, s, *, margin, eta):
    torch = _t()
    return (torch.relu(margin - s * dx) + torch.relu(margin + s * dxp)
            + eta * torch.relu(2 * margin - s * (dx - dxp)))


def keep_loss(dx, dxt, *, eps):
    torch = _t()
    return torch.relu((dx - dxt).abs() - eps) ** 2


def oriented_change(delta_x, delta_xp, *, margin, eta):
    """Generator form: both anchors oriented chosen-minus-rejected (preferred behaviour flips between anchors)."""
    torch = _t()
    return torch.relu(margin - delta_x) + torch.relu(margin - delta_xp) + eta * torch.relu(2 * margin - delta_x - delta_xp)


def family_weights(families):
    """w_i = 1 / (rows of that family); sum over a family = 1. Returned as python floats in input order."""
    n = Counter(families)
    return [1.0 / n[f] for f in families]


def weighted_mean(values, weights):
    torch = _t()
    if not len(values):
        return None
    v = torch.stack(list(values)) if isinstance(values, (list, tuple)) else values
    w = torch.as_tensor(weights, dtype=v.dtype, device=v.device)
    return (v * w).sum() / w.sum()


def dpo_loss(lp_c, lp_r, ref_c, ref_r, *, beta):
    """-log sigmoid(beta [(lp_c - ref_c) - (lp_r - ref_r)]): SEQUENCE log-probs, reference = frozen G0 (no future)."""
    F = _t().nn.functional
    return -F.logsigmoid(beta * ((lp_c - ref_c) - (lp_r - ref_r)))


# ------------------------------------------------------------------ CPU value learner (pairs/groups over features)
class ValueModel:
    """V(x, a) = w_a . phi(x) + b_a  (linear, per-action heads) or a small shared MLP over [phi(x), onehot(a)]."""

    def __init__(self, n_features, n_actions, *, kind='linear', hidden=32, seed=17):
        torch = _t()
        g = torch.Generator().manual_seed(seed)
        self.kind, self.n_actions = kind, n_actions
        if kind == 'linear':
            self.W = torch.zeros(n_actions, n_features, dtype=torch.float64, requires_grad=True)
            self.b = torch.zeros(n_actions, dtype=torch.float64, requires_grad=True)
            self.params = [self.W, self.b]
        elif kind == 'mlp':
            s1 = (1.0 / (n_features + n_actions)) ** .5
            self.W1 = (torch.randn(n_features + n_actions, hidden, generator=g, dtype=torch.float64) * s1).requires_grad_()
            self.b1 = torch.zeros(hidden, dtype=torch.float64, requires_grad=True)
            self.W2 = (torch.randn(hidden, 1, generator=g, dtype=torch.float64) * (1 / hidden) ** .5).requires_grad_()
            self.params = [self.W1, self.b1, self.W2]
        else:
            raise ValueError('kind')

    def value(self, X, A):
        torch = _t()
        X = torch.as_tensor(X, dtype=torch.float64)
        A = torch.as_tensor(A, dtype=torch.long)
        if self.kind == 'linear':
            return (X * self.W[A]).sum(-1) + self.b[A]
        oh = torch.nn.functional.one_hot(A, self.n_actions).double()
        h = torch.tanh(torch.cat([X, oh], -1) @ self.W1 + self.b1)
        return (h @ self.W2).squeeze(-1)

    def all_values(self, X):
        torch = _t()
        X = torch.as_tensor(X, dtype=torch.float64)
        n = X.shape[0]
        return torch.stack([self.value(X, torch.full((n,), a, dtype=torch.long)) for a in range(self.n_actions)], -1)

    def reg(self):
        return sum((p ** 2).sum() for p in self.params if p.dim() > 1)

    def state(self):
        return {k: v.detach().tolist() for k, v in self.__dict__.items() if hasattr(v, 'detach')}


def objective(model, X, data, cfg):
    """data: pairs [(i, a, b, s, family)], ties [(i, a, b, family)], change [(i, j, a, b, s, family)],
    keep [(i, j, a, b, family)]. Each term family-weighted and normalised by its own count; returns (loss, parts)."""
    torch = _t()
    parts = {}
    terms = []

    def d(idx, a, b):
        return model.value(X[idx], a) - model.value(X[idx], b)

    if data.get('pairs'):
        i, a, b, s, f = zip(*data['pairs'])
        v = pair_loss(d(list(i), list(a), list(b)), torch.tensor(s, dtype=torch.float64))
        parts['pair'] = weighted_mean(v, family_weights(f)); terms.append(parts['pair'])
    if data.get('ties'):
        i, a, b, f = zip(*data['ties'])
        v = tie_loss(d(list(i), list(a), list(b)), cfg['tie_tol'])
        parts['tie'] = weighted_mean(v, family_weights(f)); terms.append(parts['tie'])
    if data.get('change'):
        i, j, a, b, s, f = zip(*data['change'])
        v = change_loss(d(list(i), list(a), list(b)), d(list(j), list(a), list(b)),
                        torch.tensor(s, dtype=torch.float64), margin=cfg['margin'], eta=cfg['eta'])
        parts['change'] = weighted_mean(v, family_weights(f)); terms.append(cfg['lam_change'] * parts['change'])
    if data.get('keep'):
        i, j, a, b, f = zip(*data['keep'])
        v = keep_loss(d(list(i), list(a), list(b)), d(list(j), list(a), list(b)), eps=cfg['eps'])
        parts['keep'] = weighted_mean(v, family_weights(f)); terms.append(cfg['lam_keep'] * parts['keep'])
    reg = cfg['l2'] * model.reg()
    loss = sum(terms) + reg if terms else reg
    return loss, {k: float(v) for k, v in parts.items()}


def fit(X, n_actions, data, *, cfg=None, kind='linear', seed=17, max_iter=200, variant='both'):
    """variant: pair | change | keep | both (same data/features; ablations drop terms, never rows)."""
    torch = _t()
    cfg = dict(DEFAULTS, **(cfg or {}))
    use = dict(data)
    if variant in ('pair', 'keep'):
        use['change'] = []
    if variant in ('pair', 'change'):
        use['keep'] = []
    torch.manual_seed(seed)
    model = ValueModel(len(X[0]), n_actions, kind=kind, seed=seed)
    Xt = torch.as_tensor(X, dtype=torch.float64)
    opt = torch.optim.LBFGS(model.params, max_iter=max_iter, line_search_fn='strong_wolfe')
    hist = []

    def closure():
        opt.zero_grad()
        loss, parts = objective(model, Xt, use, cfg)
        loss.backward()
        hist.append(dict(loss=float(loss), **parts))
        return loss

    opt.step(closure)
    loss, parts = objective(model, Xt, use, cfg)
    return model, dict(variant=variant, kind=kind, cfg=cfg, seed=seed, evaluations=len(hist), final_loss=float(loss),
                       parts=parts, counts={k: len(v) for k, v in use.items()})


def grouped_folds(families, k, seed=17):
    """Cross-validation folds by family (no family on both sides)."""
    import hashlib
    fams = sorted(set(families), key=lambda f: hashlib.sha256(f'{seed}|{f}'.encode()).hexdigest())
    fold_of = {f: i % k for i, f in enumerate(fams)}
    return [[i for i, f in enumerate(families) if fold_of[f] == j] for j in range(k)]


def pair_accuracy(model, X, pairs):
    torch = _t()
    if not pairs:
        return None
    i, a, b, s, _ = zip(*pairs)
    Xt = torch.as_tensor(X, dtype=torch.float64)
    with torch.no_grad():
        d = model.value(Xt[list(i)], list(a)) - model.value(Xt[list(i)], list(b))
    return float(((d * torch.tensor(s, dtype=torch.float64)) > 0).double().mean())


def group_accuracy(model, X, change, keep, *, eps):
    """Change: both anchors ordered correctly; keep: |d(x)-d(x~)| <= eps and same sign."""
    torch = _t()
    Xt = torch.as_tensor(X, dtype=torch.float64)
    out = {}
    with torch.no_grad():
        if change:
            i, j, a, b, s, _ = zip(*change)
            dx = model.value(Xt[list(i)], list(a)) - model.value(Xt[list(i)], list(b))
            dj = model.value(Xt[list(j)], list(a)) - model.value(Xt[list(j)], list(b))
            st = torch.tensor(s, dtype=torch.float64)
            out['change_both_correct'] = float(((st * dx > 0) & (-st * dj > 0)).double().mean())
        if keep:
            i, j, a, b, _ = zip(*keep)
            dx = model.value(Xt[list(i)], list(a)) - model.value(Xt[list(i)], list(b))
            dj = model.value(Xt[list(j)], list(a)) - model.value(Xt[list(j)], list(b))
            out['keep_within_eps'] = float((((dx - dj).abs() <= eps) & (torch.sign(dx) == torch.sign(dj))).double().mean())
    return out
