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
