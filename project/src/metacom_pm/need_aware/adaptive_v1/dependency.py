"""State -> concrete-action dependency learning (NAC v1.2 B4, method candidate, version nac-dependency-d1).

Objects (all finite, per current task c):
  p_i  proposition with evidence, status (source | inferred | unknown), scope and time   -> Proposition
  a_j  concrete plan: family, actor, target/object, content, prerequisites, constraints   -> Action
  D_ij relation of p_i to a_j (NOT global importance of p_i):
         supports | constrains | prerequisite | context | irrelevant | uncertain
       label -1 = not annotated (masked; an unannotated edge is NOT 'irrelevant')
  y_j  admissibility 1 | 0, -1 = unknown/unresolved or unlabelled (masked; unknown is NOT 0)

Models (Policy-side consumers of Assessment output; no second understanding model):
  DirectScorer      s_j = w . [x(a_j), x(c)]                                  (same inputs, no state)
  StackedScorer     s_j = w . [x(a_j), x(c), mean_i x(p_i)]                   (same state, no structure)
  DependencyScorer  r_ij = softmax(R [x(p_i)*x(a_j), x(p_i), x(a_j)])          (relation head, CE on labelled D_ij)
                    s_j = b + u . x(a_j) + sum_i sum_k r_ijk * v[k, status_i]   (admissibility from relations)
All three are trained with masked BCE on known y; DependencyScorer adds lambda * masked CE on labelled D.
After a state revision the caller re-scores ALL candidates (full re-score); selective re-evaluation is out of scope
until dependency coverage and invalidation detection are shown reliable.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import torch
import torch.nn as nn
import torch.nn.functional as F

DEPENDENCY_VERSION = 'nac-dependency-d1'
RELATIONS = ('supports', 'constrains', 'prerequisite', 'context', 'irrelevant', 'uncertain')
STATUSES = ('source', 'inferred', 'unknown')
MASK = -1


@dataclass
class Proposition:
    pid: str
    text: str
    status: str = 'source'          # source | inferred | unknown
    scope: str = 'unknown'
    evidence: tuple = ()


@dataclass
class Action:
    aid: str
    content: str
    family: str = 'unknown'
    actor: str = 'unknown'          # assistant | user | third_party | unknown
    target: str = ''
    prerequisites: tuple = ()
    constraints: tuple = ()

    def text(self):
        return ' '.join(x for x in (self.content, self.target, ' '.join(self.prerequisites), ' '.join(self.constraints)) if x)


@dataclass
class Case:
    case_id: str
    family_id: str
    context: str
    props: list
    actions: list
    y: dict = field(default_factory=dict)        # aid -> 1 | 0 | -1
    dep: dict = field(default_factory=dict)      # (pid, aid) -> relation index | -1


def masked_bce(logits, y):
    """Known labels only; -1 (unknown / unlabelled) contributes no gradient. Mean over known (0 if none)."""
    m = y >= 0
    if not m.any():
        return logits.sum() * 0.0
    return F.binary_cross_entropy_with_logits(logits[m], y[m].float())


def masked_ce(logits, t):
    m = t >= 0
    if not m.any():
        return logits.sum() * 0.0
    return F.cross_entropy(logits[m], t[m])


class DirectScorer(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.lin = nn.Linear(2 * d, 1)

    def forward(self, xa, xc, xp, pstat):
        return self.lin(torch.cat([xa, xc.expand_as(xa)], -1)).squeeze(-1)


class StackedScorer(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.lin = nn.Linear(3 * d, 1)

    def forward(self, xa, xc, xp, pstat):
        mp = xp.mean(0, keepdim=True) if len(xp) else torch.zeros_like(xc)
        return self.lin(torch.cat([xa, xc.expand_as(xa), mp.expand_as(xa)], -1)).squeeze(-1)


class DependencyScorer(nn.Module):
    """Relation head over every (p_i, a_j) + admissibility read out from predicted relations and proposition status."""

    def __init__(self, d):
        super().__init__()
        self.rel = nn.Linear(3 * d, len(RELATIONS))
        self.v = nn.Parameter(torch.zeros(len(RELATIONS), len(STATUSES)))
        self.u = nn.Linear(d, 1)

    def relations(self, xa, xp):
        P, A = xp.shape[0], xa.shape[0]
        pa = xp[:, None, :] * xa[None, :, :]
        z = torch.cat([pa, xp[:, None, :].expand(P, A, -1), xa[None, :, :].expand(P, A, -1)], -1)
        return self.rel(z)                                                        # P x A x K

    def forward(self, xa, xc, xp, pstat, return_rel=False):
        r = self.relations(xa, xp) if len(xp) else xa.new_zeros(0, xa.shape[0], len(RELATIONS))
        w = r.softmax(-1)                                                         # P x A x K
        contrib = (w * self.v[:, pstat].T[:, None, :]).sum((0, 2)) if len(xp) else xa.new_zeros(xa.shape[0])
        s = self.u(xa).squeeze(-1) + contrib
        return (s, r) if return_rel else s


def case_loss(model, xa, xc, xp, pstat, y, dep=None, lam=1.0):
    """masked BCE on admissibility (+ lam * masked CE on labelled dependency edges for DependencyScorer)."""
    if isinstance(model, DependencyScorer):
        s, r = model(xa, xc, xp, pstat, return_rel=True)
        loss = masked_bce(s, y)
        if dep is not None and len(xp):
            loss = loss + lam * masked_ce(r.reshape(-1, len(RELATIONS)), dep.reshape(-1))
        return loss
    return masked_bce(model(xa, xc, xp, pstat), y)


def coverage(case):
    """Dependency coverage receipt: labelled / unlabelled / unknown-status prerequisites per action (no imputation)."""
    out = {}
    for a in case.actions:
        labs = [case.dep.get((p.pid, a.aid), MASK) for p in case.props]
        out[a.aid] = dict(labelled=sum(x >= 0 for x in labs), unlabelled=sum(x < 0 for x in labs),
                          unknown_prerequisites=sum(1 for p, x in zip(case.props, labs)
                                                    if x == RELATIONS.index('prerequisite') and p.status == 'unknown'))
    return out


# ================================================================== d2 (NAC v1.2 integration B6) -- d1 above unchanged
# Objects kept apart: z = propositions (state), D_ij = how p_i bears on plan a_j (a relation, not a truth value),
# C_ij = for needs / limits only: is that condition satisfied | violated | unknown NOW, Y_j = admissibility,
# H = help quality of the reply (not modelled here). d1 defects fixed:
#   (1) the relation head never saw the context x(c)            -> D and C heads read [p*a, p*c, a*c, p, a, c]
#   (2) a relation cannot say whether its condition holds        -> separate C head (masked CE on labelled status)
#   (3) the soft sum let a violated necessary condition be offset by supports
#                                                                -> noisy-AND gate: P(y=1) = sigma(base + soft) *
#                                                                   prod_i (1 - q_ij), q_ij = P(D in {needs, limits})
#                                                                   * P(C = violated); nothing multiplies it back up
#   (4) duplicate propositions changed the score                 -> propositions deduplicated by normalised text
#   (5) the prerequisite slot had no supervision source          -> 'needs' kept in the vocabulary, its CE is masked
#                                                                   when no label exists (reported, never imputed)
DEPENDENCY_VERSION_D2 = 'nac-dependency-d2'
RELATIONS_D2 = ('needs', 'limits', 'supports', 'shapes', 'irrelevant', 'unknown')     # == policy.DEPS
COND_D2 = ('satisfied', 'violated', 'unknown')
NECESSARY_D2 = (0, 1)                                                                  # needs, limits
SOFT_D2 = (2, 3)                                                                       # supports, shapes


def dedupe_props(texts):
    """-> (kept indices, original index -> kept position). Same normalised text = one proposition."""
    seen, kept, where = {}, [], []
    for i, t in enumerate(texts):
        k = ' '.join(str(t).lower().split())
        if k not in seen:
            seen[k] = len(kept)
            kept.append(i)
        where.append(seen[k])
    return kept, where


def _pac(xp, xa, xc):
    P, A = xp.shape[0], xa.shape[0]
    p = xp[:, None, :].expand(P, A, -1)
    a = xa[None, :, :].expand(P, A, -1)
    c = xc.reshape(1, 1, -1).expand(P, A, -1)
    return torch.cat([p * a, p * c, a * c, p, a, c], -1)


class PlanOnlyScorer(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.lin = nn.Linear(d, 1)

    def forward(self, xa, xc, xp, pstat):
        return self.lin(xa).squeeze(-1)


class InteractionScorer(nn.Module):
    """Context-action interaction (no state): s_j = w . [x(a_j), x(c), x(a_j) * x(c)]."""

    def __init__(self, d):
        super().__init__()
        self.lin = nn.Linear(3 * d, 1)

    def forward(self, xa, xc, xp, pstat):
        c = xc.expand_as(xa)
        return self.lin(torch.cat([xa, c, xa * c], -1)).squeeze(-1)


class JointScorer(nn.Module):
    """Plain joint state-plan model (no structure): [x(a), x(c), mean x(p), x(a)*mean x(p), x(a)*x(c)]."""

    def __init__(self, d):
        super().__init__()
        self.lin = nn.Linear(5 * d, 1)

    def forward(self, xa, xc, xp, pstat):
        c = xc.expand_as(xa)
        mp = (xp.mean(0, keepdim=True) if len(xp) else torch.zeros_like(xc)).expand_as(xa)
        return self.lin(torch.cat([xa, c, mp, xa * mp, xa * c], -1)).squeeze(-1)


class FlatAuxScorer(JointScorer):
    """Joint model + a FLAT auxiliary D head trained on the same labels; D never enters the admissibility score."""

    def __init__(self, d):
        super().__init__(d)
        self.aux = nn.Linear(6 * d, len(RELATIONS_D2))

    def relations(self, xa, xc, xp):
        return self.aux(_pac(xp, xa, xc))


class ConditionScorer(nn.Module):
    """d2: D head + C head on (p, a, c); admissibility = sigma(base(a, c) + soft) * noisy-AND over necessary
    conditions. forward returns a LOGIT of that probability (for masked BCE / ranking); probability() the value."""

    def __init__(self, d):
        super().__init__()
        self.rel = nn.Linear(6 * d, len(RELATIONS_D2))
        self.cond = nn.Linear(6 * d, len(COND_D2))
        self.base = nn.Linear(3 * d, 1)
        self.soft = nn.Parameter(torch.zeros(len(RELATIONS_D2)))

    def heads(self, xa, xc, xp):
        z = _pac(xp, xa, xc)
        return self.rel(z), self.cond(z)                                     # P x A x K, P x A x 3

    def probability(self, xa, xc, xp, pstat=None, return_heads=False):
        c = xc.expand_as(xa)
        base = self.base(torch.cat([xa, c, xa * c], -1)).squeeze(-1)
        if not len(xp):
            p = torch.sigmoid(base)
            return (p, None, None, None) if return_heads else p
        r, k = self.heads(xa, xc, xp)
        pr, pk = r.softmax(-1), k.softmax(-1)
        soft = (pr * self.soft).sum((0, 2))                                  # bounded per proposition (|soft_k|)
        q = pr[..., list(NECESSARY_D2)].sum(-1) * pk[..., COND_D2.index('violated')]   # P x A
        gate = torch.exp(torch.log1p(-q.clamp(max=1 - 1e-6)).sum(0))
        p = torch.sigmoid(base + soft) * gate
        return (p, r, k, q) if return_heads else p

    def forward(self, xa, xc, xp, pstat):
        p = self.probability(xa, xc, xp).clamp(1e-6, 1 - 1e-6)
        return torch.log(p) - torch.log1p(-p)


def case_loss_d2(model, xa, xc, xp, pstat, y, dep=None, cond=None, lam_d=1.0, lam_c=1.0):
    """Masked losses for the B6 arms. ConditionScorer: BCE on the gated probability + lam_d CE(D) + lam_c CE(C);
    FlatAuxScorer: BCE(joint score) + lam_d CE(D) on the flat head; others: BCE only. Unlabelled = -1 = no gradient."""
    if isinstance(model, ConditionScorer):
        p, r, k, _ = model.probability(xa, xc, xp, return_heads=True)
        m = y >= 0
        loss = F.binary_cross_entropy(p[m].clamp(1e-6, 1 - 1e-6), y[m].float()) if m.any() else p.sum() * 0.0
        if r is not None and dep is not None:
            loss = loss + lam_d * masked_ce(r.reshape(-1, len(RELATIONS_D2)), dep.reshape(-1))
        if k is not None and cond is not None:
            loss = loss + lam_c * masked_ce(k.reshape(-1, len(COND_D2)), cond.reshape(-1))
        return loss
    loss = masked_bce(model(xa, xc, xp, pstat), y)
    if isinstance(model, FlatAuxScorer) and dep is not None and len(xp):
        loss = loss + lam_d * masked_ce(model.relations(xa, xc, xp).reshape(-1, len(RELATIONS_D2)), dep.reshape(-1))
    return loss
