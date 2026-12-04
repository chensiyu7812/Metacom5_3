"""NAA PR77 M0: conditional-relation likelihood diagnostic (2-cell two-sided / 4-cell joint-applicability groups).

Diagnostic only: no optimizer step, never a model, never a behaviour evaluation. Per group the SAME two frozen candidate texts
(y+, y-) are teacher-forced under every cell's normal messages (2 cells x 2 = 4 forwards, 4 cells x 2 = 8 forwards); the score is
the existing reader score s(x, y) = mean target-token log p (training._reply_logp, native encoder, turn end counted).

    d_c = s(x_c, y+) - s(x_c, y-)
    two-sided:  delta = d_1 - d_0; strict reversal needs d_1 > 0 and d_0 < 0 (delta > 0 alone is not enough)
    four-cell:  e_on = d_11 - d_10, e_off = d_01 - d_00, I = e_on - e_off
    L_loc  = mean_{eligible c} softplus(m - sigma_c d_c)
    L_dir  = mean_e max(0, gamma_e - tau_e (d_i - d_j))^2
    L_inv  = mean_e max(0, |d_i - d_j| - eps_e)^2
    L_edge = mean over the edge TYPES present in the group (not zero-filled)

Everything here is pure and works on python floats or torch tensors (so the GPU probe and the CPU mock share one formula).
`two_pass_coefficients` gives dL/ds for the exact two-pass gradient (no_grad scores -> coefficients -> sum_k c_k s_k backward),
which equals the joint-graph gradient when the scores are recomputed deterministically with the same weights."""
from __future__ import annotations

import hashlib
import json
import math

GROUP_PROTOCOL = 'naa-pr77-m0-relation-group-v1'
KINDS = {'two_sided': 2, 'four_cell': 4}
FOUR_CELL_ORDER = ('11', '10', '01', '00')        # (gate W, factor F); e_on uses W=1, e_off uses W=0
TWO_SIDED_ORDER = ('1', '0')
DEFAULTS = dict(margin=.5, gamma=1., epsilon=.25)
CANDIDATE_ORIGINS = {'actual_model_output', 'revision', 'human_written', 'constructed_source_grounded'}


class GroupError(ValueError):
    pass


def textsha(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def _need(ok, why):
    if not ok:
        raise GroupError(why)


def validate_group(g):
    """Fail-closed structural check of one frozen group (A's material). Returns the cell keys in canonical order."""
    _need(g.get('protocol') == GROUP_PROTOCOL, 'group protocol')
    for k in ('group_id', 'kind', 'source_family', 'owner_id', 'split', 'cells', 'candidates', 'source_ids'):
        _need(k in g, f'missing {k}')
    _need(g['kind'] in KINDS, 'kind')
    order = FOUR_CELL_ORDER if g['kind'] == 'four_cell' else TWO_SIDED_ORDER
    cells = g['cells']
    _need(len(cells) == KINDS[g['kind']], 'cell count')
    keys = [c['cell'] for c in cells]
    _need(sorted(keys) == sorted(order), f'cells must be exactly {order}')
    _need(len({c['cell_id'] for c in cells}) == len(cells), 'duplicate cell_id')
    for c in cells:
        _need(c.get('local_sign') in (-1, 1) or c.get('local_mask') == 0, 'local_sign must be +-1 when the cell is eligible')
        _need(c.get('local_mask') in (0, 1), 'local_mask')
        _need(isinstance(c.get('messages'), list) and c['messages'], 'cell messages')
        _need(c.get('messages_sha256') == hashlib.sha256(json.dumps(c['messages'], ensure_ascii=False, sort_keys=True)
                                                         .encode()).hexdigest(), 'cell messages sha')
    cand = g['candidates']
    for side in ('pos', 'neg'):
        _need(side in cand and isinstance(cand[side].get('text'), str) and cand[side]['text'].strip(), f'candidate {side}')
        _need(cand[side].get('sha256') == textsha(cand[side]['text']), f'candidate {side} sha')
        _need(cand[side].get('origin') in CANDIDATE_ORIGINS, f'candidate {side} origin')
    _need(cand['pos']['sha256'] != cand['neg']['sha256'], 'identical candidates')
    blob = json.dumps([c['messages'] for c in cells], ensure_ascii=False)
    for side in ('pos', 'neg'):                      # labels / candidates never enter the normal generation input
        _need(cand[side]['text'] not in blob, f'candidate {side} text appears inside a cell input')
    for k in ('relation', 'local_sign', 'edges', 'gold', 'label'):
        _need(f'"{k}"' not in blob, f'reference field {k} inside a cell input')
    idx = {k: i for i, k in enumerate(keys)}
    for e in g.get('edges', []):
        _need(e.get('type') in ('dir', 'inv'), 'edge type')
        _need(e.get('i') in idx and e.get('j') in idx and e['i'] != e['j'], 'edge cells')
        if e['type'] == 'dir':
            _need(e.get('tau') in (-1, 1) and float(e.get('gamma', DEFAULTS['gamma'])) > 0, 'dir edge tau/gamma')
        else:
            _need(float(e.get('epsilon', DEFAULTS['epsilon'])) > 0, 'inv edge epsilon')
        _need(bool(e.get('rationale')), 'edge rationale')
    return [k for k in order]


def validate_groups(groups, forbidden_families=(), forbidden_owners=()):
    """Set-level checks: unique group ids, one split per family/owner, no forbidden family/owner, no candidate reuse across
    groups of different splits, every group valid."""
    seen, fam_split, own_split, cand_split = set(), {}, {}, {}
    for g in groups:
        validate_group(g)
        _need(g['group_id'] not in seen, f'duplicate group {g["group_id"]}'); seen.add(g['group_id'])
        _need(g['source_family'] not in set(forbidden_families), f'forbidden family {g["source_family"]}')
        _need(g['owner_id'] not in set(forbidden_owners), f'forbidden owner {g["owner_id"]}')
        for m, key in ((fam_split, g['source_family']), (own_split, g['owner_id'])):
            _need(m.setdefault(key, g['split']) == g['split'], f'{key} crosses splits')
        for side in ('pos', 'neg'):
            s = g['candidates'][side]['sha256']
            _need(cand_split.setdefault(s, g['split']) == g['split'], 'candidate text crosses splits')
    return dict(groups=len(groups), by_kind={k: sum(g['kind'] == k for g in groups) for k in KINDS},
                forwards=sum(2 * KINDS[g['kind']] for g in groups))


# ----------------------------------------------------------------------------------------------------- formulas (pure)
def _is_t(x):
    return hasattr(x, 'detach')


def _softplus(x):
    if _is_t(x):
        import torch.nn.functional as F
        return F.softplus(x)
    return math.log1p(math.exp(-abs(x))) + max(x, 0.)


def _relu(x):
    if _is_t(x):
        return x.clamp(min=0)
    return max(x, 0.)


def _abs(x):
    return x.abs() if _is_t(x) else abs(x)


def _mean(xs):
    xs = list(xs)
    if not xs:
        return None
    tot = xs[0]
    for x in xs[1:]:
        tot = tot + x
    return tot / len(xs)


def cell_margins(scores):
    """scores: {cell: (s_pos, s_neg)} -> {cell: d}."""
    return {c: sp - sn for c, (sp, sn) in scores.items()}


def relation_stats(kind, d):
    f = (lambda x: float(x.detach()) if _is_t(x) else float(x))
    if kind == 'two_sided':
        d1, d0 = f(d['1']), f(d['0'])
        return dict(d1=d1, d0=d0, delta=d1 - d0, strict_reversal=d1 > 0 > d0)
    d11, d10, d01, d00 = (f(d[k]) for k in FOUR_CELL_ORDER)
    e_on, e_off = d11 - d10, d01 - d00
    return dict(d11=d11, d10=d10, d01=d01, d00=d00, e_on=e_on, e_off=e_off, interaction=e_on - e_off,
                signs=dict((k, f(d[k]) > 0) for k in FOUR_CELL_ORDER))


def group_losses(g, d, margin=DEFAULTS['margin']):
    """-> dict(loc, dir, inv, edge, coverage). None where a term has no eligible element (masked, never zero-filled)."""
    loc = _mean(_softplus(margin - c['local_sign'] * d[c['cell']]) for c in g['cells'] if c['local_mask'] == 1)
    dirs, invs = [], []
    for e in g.get('edges', []):
        diff = d[e['i']] - d[e['j']]
        if e['type'] == 'dir':
            dirs.append(_relu(float(e.get('gamma', DEFAULTS['gamma'])) - e['tau'] * diff) ** 2)
        else:
            invs.append(_relu(_abs(diff) - float(e.get('epsilon', DEFAULTS['epsilon']))) ** 2)
    ldir, linv = _mean(dirs), _mean(invs)
    edge = _mean([x for x in (ldir, linv) if x is not None])
    return dict(loc=loc, dir=ldir, inv=linv, edge=edge,
                coverage=dict(local_cells=sum(c['local_mask'] == 1 for c in g['cells']), dir_edges=len(dirs), inv_edges=len(invs)))


def rel_objective(losses, *, lam=.1, alpha=.25, c=1., arm='REL'):
    """Auxiliary part of LOCAL / REL (the SFT term is added by the caller). None when the arm has no eligible term."""
    loc, edge = losses['loc'], losses['edge']
    if arm == 'LOCAL':
        return None if loc is None else lam * loc
    if arm != 'REL':
        raise ValueError(arm)
    if edge is None:            # no valid edge gradient -> REL is not enabled for this group (contract s4)
        return None if loc is None else lam * loc
    return lam * (alpha * c * edge if loc is None else (1 - alpha) * loc + alpha * c * edge)


def two_pass_coefficients(g, scores, *, margin=DEFAULTS['margin'], lam=.1, alpha=.25, c=1., arm='REL'):
    """Exact dL_aux/ds for every (cell, side) score, computed on detached leaves (pass 1). Pass 2 recomputes each score with
    grad and backpropagates sum_k coef_k * s_k; identical to the joint graph when pass 2 is deterministic."""
    import torch
    leaves = {(cell, side): torch.tensor(float(v), dtype=torch.float64, requires_grad=True)
              for cell, pair in scores.items() for side, v in zip(('pos', 'neg'), pair)}
    d = {cell: leaves[(cell, 'pos')] - leaves[(cell, 'neg')] for cell in scores}
    obj = rel_objective(group_losses(g, d, margin), lam=lam, alpha=alpha, c=c, arm=arm)
    if obj is None:
        return {k: 0. for k in leaves}
    obj.backward()
    return {k: float(v.grad) if v.grad is not None else 0. for k, v in leaves.items()}


# ----------------------------------------------------------------------------------------------------------- budget
def m0_budget(groups_lengths, *, adapters=2, grad_terms=2, steady_tok_s=1484., per_forward_s=1., load_s=40., first_step_s=171.,
              save_s=0., equivalence_groups=4):
    """Conservative GPU-second plan for M0 on the A6000, using the existing check-reader receipt shape:
    expected = load + first-step + (fwd tokens x (1 + backward passes: local, edge)) / steady + per-forward overhead;
    upper = tokens at steady/4 + 1 s per forward; worst = 1.25 x upper + 300; cap = worst rounded up to 100 s.
    groups_lengths: list of per-group lists of native sequence lengths (one per teacher-forced forward)."""
    fwd = sum(len(x) for x in groups_lengths) * adapters
    toks = sum(sum(x) for x in groups_lengths) * adapters
    eq_fwd = sum(len(x) for x in groups_lengths[:equivalence_groups]) * 2        # joint graph + two-pass recompute
    eq_toks = sum(sum(x) for x in groups_lengths[:equivalence_groups]) * 2
    work = (toks * (1 + grad_terms) + eq_toks * 2)
    expected = load_s + first_step_s + work / steady_tok_s + (fwd + eq_fwd) * per_forward_s * .25 + save_s
    upper = load_s + first_step_s + work / (steady_tok_s / 4) + (fwd + eq_fwd) * per_forward_s + save_s
    worst = 1.25 * upper + 300
    return dict(forwards=fwd, equivalence_forwards=eq_fwd, tokens=toks, expected_s=round(expected), upper_s=round(upper),
                worst_s=round(worst), cap_s=int(math.ceil(worst / 100.) * 100))
