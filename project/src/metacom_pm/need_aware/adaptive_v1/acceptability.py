"""Acceptability-quotient decision model (AQD): minimal, CPU-testable reference implementation of the journal-B
mathematical candidate (docs .../journal_b_20261211/MATH_CANDIDATES_ZH.md). Research code: NOT wired into the agent,
no model call, no training run. torch only.

Objects (all finite, small):
  s in S              discrete user condition (product of fields, e.g. need x constraint x readiness), index 0..|S|-1
  a in A              behaviour family (ordinary_direct, clarify_one, listen_reflect, practical_steps, ...)
  Acc(s, a) in {0,1}  acceptability of behaviour a under condition s (A's judgement; unknown = masked)
  kappa(s) = {a : Acc(s, a) = 1}   the decision-relevant quotient of s
  q(s | o)            calibrated state posterior from the visible observation o (Assessment)
  P_acc(a | o) = sum_s q(s|o) Acc(s, a)   probability that behaviour a is acceptable
Decision (0/1 unacceptability cost, clarification cost c_q):
  a*(o) = argmax_a P_acc(a | o);  clarify iff  1 - max_a P_acc(a | o) > c_q  (= EVPI > c_q when every s has an
  acceptable behaviour) and clarify is offered.
Learning:
  L_state  = sum_k (alpha + beta * w_k(o)) * CE(q_k(.|o), s*_k)    w_k(o): stop-gradient, observation-only weights
  L_accept = sum_{a: label known} BCE(P_acc(a|o), y(o, a))           set-valued supervision, unknown masked
  L        = L_state + lam * L_accept
Properties checked on CPU in scripts/.../b/math_checks.py and tests/test_nac_b_math.py.
"""
from __future__ import annotations

import itertools


def _t():
    import torch
    return torch


# ------------------------------------------------------------------ conditions as products of fields
def product_space(field_sizes):
    """All conditions as tuples of field values, in a fixed order; returns (list_of_tuples, index_of)."""
    states = list(itertools.product(*[range(n) for n in field_sizes]))
    return states, {s: i for i, s in enumerate(states)}


def field_marginals(q, states, field_sizes):
    """q: (..., |S|) -> list over fields of (..., n_k) marginals."""
    torch = _t()
    out = []
    for k, n in enumerate(field_sizes):
        m = torch.zeros(q.shape[:-1] + (n,), dtype=q.dtype)
        for i, s in enumerate(states):
            m[..., s[k]] += q[..., i]
        out.append(m)
    return out


def factorized_posterior(field_probs, states):
    """Product of per-field distributions (list of (..., n_k)) -> (..., |S|). Independence is a modelling choice."""
    torch = _t()
    cols = []
    for s in states:
        v = field_probs[0][..., s[0]]
        for k in range(1, len(s)):
            v = v * field_probs[k][..., s[k]]
        cols.append(v)
    return torch.stack(cols, -1)


# ------------------------------------------------------------------ quotient and decision
def quotient(acc):
    """acc: (|S|, |A|) 0/1 tensor -> list class id per state (states with the same acceptable set share a class).
    Only defined for a COMPLETE binary table: an unknown entry (nan) or an imputed 0.5 is refused, because int()
    would silently merge 'unknown' into the 'unacceptable' class (A/B review 2026-12-11)."""
    keys, cls = {}, []
    for row in acc.tolist():
        if any(not (x == 0 or x == 1) for x in row):
            raise ValueError('quotient needs a complete 0/1 acceptability table; use p_accept_bounds for unknown entries')
        k = tuple(int(x) for x in row)
        cls.append(keys.setdefault(k, len(keys)))
    return cls


def p_accept_bounds(q, acc):
    """acc entries 1 / 0 / nan (unknown). -> (lower, upper): lower counts only states known to accept a, upper adds the
    states whose entry is unknown. Conditional on q and on the known entries being right; 0.5 imputation is a modelling
    convention, not a calibrated value."""
    torch = _t()
    known1 = torch.nan_to_num(acc, nan=0.0)
    unk = torch.isnan(acc).to(q.dtype)
    lo = q @ known1
    return lo, lo + q @ unk


def p_accept(q, acc):
    """q (..., |S|), acc (|S|, |A|) in [0,1] -> (..., |A|): P(a acceptable | o) under q."""
    return q @ acc


def bayes_action(pa, *, c_clarify=None, clarify=None):
    """pa (|A|,) acceptability probabilities -> dict(action, clarify, evpi_bound, best_p).
    Clarify iff 1 - max_a P_acc(a) > c_clarify and a clarify behaviour exists; the clarify behaviour itself must be
    the chosen action then (it is an action whose own acceptability is modelled like any other)."""
    best = int(pa.argmax())
    risk = 1.0 - float(pa[best])
    if clarify is not None and c_clarify is not None and risk > c_clarify and best != clarify:
        return dict(action=clarify, clarify=True, residual_risk=risk, best_p=float(pa[best]))
    return dict(action=best, clarify=best == clarify, residual_risk=risk, best_p=float(pa[best]))


def evsi(q, acc, channel):
    """Expected value of SAMPLE information of one concrete question under 0/1 unacceptability cost.
    channel (|S|, |R|): P(answer r | state s), rows sum to 1 (no-answer / wrong answer are answers too).
    EVSI = R(q) - sum_r P(r) R(q | r),  R(b) = min_a E_b[1 - Acc(s, a)].  Assumes the question only updates belief about
    the same latent state (no change of state, actions or loss by asking). 0 <= EVSI <= EVPI."""
    risk = lambda b: float((1.0 - p_accept(b, acc)).min())
    pr = q @ channel                                     # P(r)
    out = risk(q)
    for r in range(channel.shape[1]):
        if float(pr[r]) > 0:
            post = q * channel[:, r] / pr[r]
            out -= float(pr[r]) * risk(post)
    return out


def decide(pa, *, clarify=None, clarify_acceptable=False, evsi_value=None, question_cost=0.0, low=None):
    """Policy decision with an explicit question model: a clarify action is chosen only if it is offered, itself
    acceptable, and its EVSI exceeds its cost. Without an answer model (evsi_value None) no question is forced; a low
    best probability is reported as possible candidate-space insufficiency, not as a reason to ask."""
    torch = _t()
    idx = [a for a in range(len(pa)) if a != clarify]
    best = max(idx, key=lambda a: float(pa[a]))
    ask = (clarify is not None and clarify_acceptable and evsi_value is not None and evsi_value > question_cost)
    return dict(action=clarify if ask else best, clarify=bool(ask), best_p=float(pa[best]),
                candidate_space_insufficient=bool(low is not None and float(pa[best]) < low))


def evpi(q, acc):
    """Expected value of perfect information under 0/1 unacceptability cost:
    min_a E_q[1 - Acc(s,a)] - E_q[min_a (1 - Acc(s,a))]."""
    torch = _t()
    pa = p_accept(q, acc)
    act_now = 1.0 - pa.max(-1).values
    informed = (q * (1.0 - acc.max(-1).values)).sum(-1)
    return act_now - informed


# ------------------------------------------------------------------ losses
def acceptability_loss(pa, labels, *, eps=1e-6):
    """Set-valued supervision: labels (..., |A|) in {1 acceptable, 0 unacceptable, -1 unknown}; unknown -> no gradient.
    Mean BCE over KNOWN cells. Never needs a single 'best' behaviour."""
    torch = _t()
    known = labels >= 0
    if not bool(known.any()):
        return pa.sum() * 0.0
    p = pa.clamp(eps, 1 - eps)
    y = labels.clamp(min=0).to(p.dtype)
    bce = -(y * p.log() + (1 - y) * (1 - p).log())
    return bce[known].mean()


def single_best_pair_loss(v, chosen, *, margin=0.0):
    """Baseline: one chosen behaviour per context, every other behaviour treated as rejected (what a single-label pair
    reader does). v (N, |A|) values, chosen (N,) indices."""
    torch = _t()
    vc = v.gather(1, chosen[:, None])
    mask = torch.ones_like(v, dtype=torch.bool).scatter_(1, chosen[:, None], False)
    return torch.nn.functional.softplus(margin - (vc - v))[mask].mean()


def set_pair_loss(v, labels, *, margin=0.0):
    """Bipartite pairs acceptable > unacceptable only (unknown and acceptable-vs-acceptable unconstrained)."""
    torch = _t()
    terms = []
    for i in range(v.shape[0]):
        A = (labels[i] == 1).nonzero().flatten(); U = (labels[i] == 0).nonzero().flatten()
        if len(A) and len(U):
            d = v[i, A][:, None] - v[i, U][None, :]
            terms.append(torch.nn.functional.softplus(margin - d).flatten())
    return torch.cat(terms).mean() if terms else v.sum() * 0.0


def state_loss(field_logits, targets, *, weights=None, alpha=1.0, beta=0.0):
    """sum_k (alpha + beta w_k(o)) CE(field_k). weights: list of (N,) tensors that depend on the OBSERVATION only
    (they are detached here: a weight that reads the true label would tilt the minimiser, see math_checks)."""
    torch = _t()
    total = 0.0
    for k, (lg, y) in enumerate(zip(field_logits, targets)):
        ce = torch.nn.functional.cross_entropy(lg, y, reduction='none')
        w = alpha + (beta * weights[k].detach() if weights is not None else 0.0)
        total = total + (w * ce).mean()
    return total


def decision_weights(field_probs, states, acc, field_sizes):
    """Observation-only decision sensitivity of field k at o: max over behaviours of the total-variation change of
    P_acc when field k's marginal is replaced by each point mass, under the current (detached) posterior.
    Depends on (o, model) only, never on the true label."""
    torch = _t()
    fp = [p.detach() for p in field_probs]
    base = p_accept(factorized_posterior(fp, states), acc)
    out = []
    for k, n in enumerate(field_sizes):
        worst = torch.zeros(base.shape[:-1], dtype=base.dtype)
        for v in range(n):
            alt = list(fp)
            pm = torch.zeros_like(fp[k]); pm[..., v] = 1.0
            alt[k] = pm
            d = (p_accept(factorized_posterior(alt, states), acc) - base).abs().max(-1).values
            worst = torch.maximum(worst, d)
        out.append(worst)
    return out
