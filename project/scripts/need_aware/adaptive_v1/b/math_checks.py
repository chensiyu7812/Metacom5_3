#!/usr/bin/env python
"""Journal-B mathematical audit and candidate checks (CPU only, no model call, no private data).

Every check is a small exact or numerical verification of a statement made in
docs/need_aware_agent_20261127/journal_b_20261211/{EXISTING_MATH_AUDIT_ZH.md, MATH_CANDIDATES_ZH.md}.
The synthetic experiment (S) is a mechanism demonstration under stated assumptions, NOT evidence about NAC data.
usage: math_checks.py --out MATH_CHECKS.json   (deterministic: seeds 17, 23, 42)"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import _common as X  # noqa: F401  (sys.path for metacom_pm)
from metacom_pm.need_aware.adaptive_v1 import acceptability as AQ
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.adaptive_v1 import policy_loss as PL

SEEDS = (17, 23, 42)


def torch():
    import torch as t
    return t


# ------------------------------------------------------------------ C1 change loss, third term
def c1_change_third_term(m=0.2, n=200000, seed=17):
    t = torch()
    g = t.Generator().manual_seed(seed)
    u, v = (t.rand(n, generator=g, dtype=t.float64) * 6 - 3) * m, (t.rand(n, generator=g, dtype=t.float64) * 6 - 3) * m
    first = t.relu(m - u) + t.relu(m - v)
    third = t.relu(2 * m - (u + v))
    implied_violations = int(((first == 0) & (third > 0)).sum())          # must be 0: first two zero => third zero
    third_zero_first_positive = int(((third == 0) & (first > 0)).sum())   # third alone does not imply the margins
    # raw coordinates: d(x) = mu + D/2, d(x') = mu - D/2, s = +1; third term depends on D only
    mu = (t.randn(2000, generator=g, dtype=t.float64)).requires_grad_()
    D = (t.randn(2000, generator=g, dtype=t.float64) * 0.1).requires_grad_()
    dx, dxp = mu + D / 2, mu - D / 2
    t.relu(2 * m - (dx - dxp)).sum().backward()
    grad_mu_abs_max = float(mu.grad.abs().max())
    # non-reversal counterexample: both anchors prefer the same action, third term is exactly zero
    mu0, D0 = 5 * m, 2 * m
    cx = dict(d_x=mu0 + D0 / 2, d_xp=mu0 - D0 / 2)
    cx['third'] = max(0.0, 2 * m - (cx['d_x'] - cx['d_xp']))
    cx['first_two'] = max(0.0, m - cx['d_x']) + max(0.0, m + cx['d_xp'])
    cx['reversal'] = (cx['d_x'] > 0) and (cx['d_xp'] < 0)
    # generator (oriented) form: gradient wrt (delta_x, delta_x') never has components of opposite sign
    a = (t.randn(5000, generator=g, dtype=t.float64) * m).requires_grad_()
    b = (t.randn(5000, generator=g, dtype=t.float64) * m).requires_grad_()
    PL.oriented_change(a, b, margin=m, eta=1.0).sum().backward()
    opposite = int(((a.grad > 0) & (b.grad < 0) | (a.grad < 0) & (b.grad > 0)).sum())
    positive = int(((a.grad > 0) | (b.grad > 0)).sum())
    return dict(samples=n, implied_violations=implied_violations, third_zero_but_margins_violated=third_zero_first_positive,
                grad_wrt_condition_independent_mean_max_abs=grad_mu_abs_max, non_reversal_counterexample=cx,
                oriented_grad_opposite_sign_points=opposite, oriented_grad_positive_points=positive,
                verdict='third term is implied by the two margins (same zero set); it is a hinge on the condition '
                        'contrast D only, never acts on mu, and alone is satisfied without any reversal; in the '
                        'oriented Generator form all three terms push each anchor delta up (no new direction)')


# ------------------------------------------------------------------ C2 identification: counterfactual DATA vs group LOSS
def c2_identification(seed=17, n=20, m=0.2):
    """features [c (true cause), z (spurious)], actions 0 practical / 1 listen; listen preferred iff c = 1.
    Observational training: c == z always. Counterfactual anchors flip c with z fixed."""
    X_obs = [[1.0, 1.0]] * n + [[0.0, 0.0]] * n
    X_cf = [[0.0, 1.0]] * n
    X_all = X_obs + X_cf
    obs_pairs = [(i, 1, 0, 1.0 if i < n else -1.0, f'f{i % n}') for i in range(2 * n)]
    cf_pairs = [(2 * n + k, 1, 0, -1.0, f'f{k}') for k in range(n)]
    change = [(k, 2 * n + k, 1, 0, 1.0, f'f{k}') for k in range(n)]
    test = [([1.0, 0.0], 1), ([0.0, 1.0], 0)]

    def acc(model):
        t = torch()
        out = []
        for x, want in test:
            v = model.all_values(t.tensor([x], dtype=t.float64))[0]
            d = float(v[1] - v[0])
            tie = abs(d) < 1e-3                       # numerically undecided: counted as NOT identified
            out.append(dict(x=x, d_listen_minus_practical=round(d, 4), tie=tie,
                            correct=(not tie) and ((d > 0) if want == 1 else (d < 0))))
        return out

    variants = dict(obs_pairs=dict(pairs=obs_pairs), obs_plus_cf_pairs=dict(pairs=obs_pairs + cf_pairs),
                    obs_plus_cf_pairs_plus_change=dict(pairs=obs_pairs + cf_pairs, change=change),
                    obs_pairs_plus_change_only=dict(pairs=obs_pairs, change=change),
                    obs_pairs_plus_change_only_lam1=dict(pairs=obs_pairs, change=change))
    res = {}
    for name, data in variants.items():
        cfg = dict(margin=m, lam_change=1.0) if name.endswith('_lam1') else dict(margin=m)
        model, info = PL.fit(X_all, 2, data, cfg=cfg, kind='linear', seed=seed, max_iter=500)
        W = model.W.detach()
        res[name] = dict(test=acc(model), test_correct=sum(r['correct'] for r in acc(model)),
                         w_listen_minus_practical=dict(c=round(float(W[1, 0] - W[0, 0]), 4), z=round(float(W[1, 1] - W[0, 1]), 4)),
                         final_loss=round(info['final_loss'], 6))
    return dict(variants=res, verdict='observational pairs leave c and z unidentified (tie); the same counterfactual '
                                      'anchors as ordinary (softplus) pair rows identify c; adding the change term on '
                                      'top changes nothing; the change term ALONE (hinge, margin m) is satisfied as soon '
                                      'as x\' clears m and did not identify c even at lam_change = 1: the identifying '
                                      'information is the counterfactual anchor, the hinge uses it only up to the margin')


# ------------------------------------------------------------------ C3 equality keep vs set keep
def c3_keep(eps=0.1):
    legit = dict(d_x=1.0, d_xtilde=-0.5, note='both behaviours acceptable at x and x~; the user condition legitimately '
                                             'moves the preference towards clarify')
    legit['equality_keep_loss'] = max(0.0, abs(legit['d_x'] - legit['d_xtilde']) - eps) ** 2
    legit['set_keep_loss'] = 0.0      # no unacceptable behaviour in either set -> nothing to enforce
    wrong = dict(d_x=-1.0, d_xtilde=-1.0, note='preferred behaviour a is ranked BELOW b at both anchors')
    wrong['equality_keep_loss'] = max(0.0, abs(wrong['d_x'] - wrong['d_xtilde']) - eps) ** 2
    return dict(legitimate_change_penalised=legit, jointly_wrong_unpenalised=wrong,
                verdict='equality keep is an invariance (consistency) constraint: it penalises legitimate preference '
                        'shifts inside the acceptable set and is satisfied by consistently wrong values; it fits only '
                        'informationally equivalent anchors (paraphrase / irrelevant memory)')


# ------------------------------------------------------------------ C4 pair loss shift invariance
def c4_shift_invariance(seed=17):
    t = torch()
    g = t.Generator().manual_seed(seed)
    V = t.randn(50, 4, generator=g, dtype=t.float64)
    shift = t.randn(50, 1, generator=g, dtype=t.float64) * 3
    pairs = [(i, a, b) for i in range(50) for a in range(4) for b in range(4) if a < b]
    lp = lambda W: float(sum(t.nn.functional.softplus(-(W[i, a] - W[i, b])) for i, a, b in pairs))
    thr = lambda W: float(((W > 0).double()).mean())
    return dict(pair_loss_original=round(lp(V), 9), pair_loss_shifted=round(lp(V + shift), 9),
                fraction_above_zero_original=thr(V), fraction_above_zero_shifted=thr(V + shift),
                verdict='pairwise losses identify V only up to a per-context shift g(o): an absolute acceptability '
                        'threshold (needed for clarify / no-acceptable-behaviour decisions) is not identified')


# ------------------------------------------------------------------ C5 family weighting as implemented
def c5_family_weighting():
    cfg = G.config('G-task')
    meta = {'f1-r1': dict(bucket='reply', family='F1', nll=True),
            **{f'f2-r{k}': dict(bucket='reply', family='F2', nll=True) for k in range(4)}}
    tok = {'f1-r1': 400, **{f'f2-r{k}': 50 for k in range(4)}}
    rows = [dict(example_id=i, _target_tokens=tok[i]) for i in meta]
    w, _, _ = G.step_coefficients(rows, meta, [], {}, cfg)
    share = lambda fam: sum(w[i] * tok[i] for i in meta if meta[i]['family'] == fam)   # gradient share at equal per-token loss
    fam_share = dict(F1=round(share('F1'), 4), F2=round(share('F2'), 4))
    # per-step bucket presence: one skill row next to 15 reply rows (distinct families)
    meta2 = {'s': dict(bucket='skill', family='S', nll=True), **{f'r{k}': dict(bucket='reply', family=f'R{k}', nll=True) for k in range(15)}}
    rows2 = [dict(example_id=i, _target_tokens=100) for i in meta2]
    w2, _, _ = G.step_coefficients(rows2, meta2, [], {}, cfg)
    skill_share = w2['s'] * 100 / sum(w2[i] * 100 for i in meta2)
    # exact family-equal alternative: per family token mean, then mean over families
    exact = {}
    for fam in ('F1', 'F2'):
        exact[fam] = 0.5
    return dict(implemented_family_shares_equal_per_token_loss=fam_share, intended_equal_shares=exact,
                one_skill_row_share_in_step_with_15_reply_rows=round(skill_share, 4), skill_row_fraction=round(1 / 16, 4),
                verdict='w_i = 1/n_f followed by a token-weighted denominator makes a family weigh in proportion to its '
                        'mean target length (F1 400 tok vs F2 50 tok -> 0.889 / 0.111, not 0.5 / 0.5); bucket '
                        'weights act per step, so a bucket present in a step takes its full lambda regardless of how '
                        'many rows it has (one skill row = 50% of a 16-row step)')


# ------------------------------------------------------------------ C6 behaviour supervision acts on the quotient only
def c6_quotient_gradient(seed=17):
    t = torch()
    states, _ = AQ.product_space((2, 2))
    acc = t.tensor([[1, 0, 0], [1, 0, 0], [0, 1, 1], [0, 0, 1]], dtype=t.float64)   # s0, s1 share kappa
    cls = AQ.quotient(acc)
    g = t.Generator().manual_seed(seed)
    q = t.softmax(t.randn(4, generator=g, dtype=t.float64), 0).detach().requires_grad_()
    labels = t.tensor([1, 0, -1])
    AQ.acceptability_loss(AQ.p_accept(q, acc), labels).backward()
    within = abs(float(q.grad[0] - q.grad[1]))
    across = abs(float(q.grad[0] - q.grad[2]))
    return dict(classes=cls, grad=q.grad.tolist(), within_class_grad_difference=within, across_class_grad_difference=across,
                verdict='dL_accept/dq(s) is constant inside each kappa class: behaviour labels can only move mass '
                        'between classes of states with different acceptable sets, never inside one')


# ------------------------------------------------------------------ C7 weighted proper scoring: observation-only vs label-dependent
def c7_weight_tilt(p=0.2, w_pos=4.0):
    qs = [k / 10000 for k in range(1, 10000)]
    risk = lambda q, w1, w0: p * w1 * -math.log(q) + (1 - p) * w0 * -math.log(1 - q)
    opt = lambda w1, w0: min(qs, key=lambda q: risk(q, w1, w0))
    return dict(true_p=p, minimiser_constant_weight=opt(1.0, 1.0), minimiser_observation_weight=opt(3.0, 3.0),
                minimiser_label_dependent_weight=opt(w_pos, 1.0), closed_form_tilt=round(w_pos * p / (w_pos * p + 1 - p), 4),
                verdict='a weight that depends only on the observation keeps the calibrated posterior; a weight that '
                        'reads the label (e.g. a judge that penalises missing an emotional need 4x) tilts it to '
                        'w p / (w p + 1 - p) -- over-predicting the costly field value (ordinary talk turned emotional)')


# ------------------------------------------------------------------ C8 field interaction
def c8_interaction():
    t = torch()
    # fields: need {0 practical, 1 listen}, constraint {0 none, 1 no_advice}; behaviours 0 practical_steps, 1 listen_reflect
    states, idx = AQ.product_space((2, 2))
    acc = t.tensor([[1.0 if (n == 0 and c == 0) else 0.0, 1.0 if (n == 1 or c == 1) else 0.0] for n, c in states],
                   dtype=t.float64)
    true = (1, 1)
    def choice(s):
        q = t.zeros(4, dtype=t.float64); q[idx[s]] = 1.0
        return int(AQ.p_accept(q, acc).argmax())
    base = choice(true)
    single = {'need_error': choice((0, 1)), 'constraint_error': choice((1, 0))}
    joint = choice((0, 0))
    fp = [t.tensor([0.0, 1.0], dtype=t.float64), t.tensor([0.0, 1.0], dtype=t.float64)]
    w = AQ.decision_weights(fp, states, acc, (2, 2))
    return dict(true_state=true, decision=base, single_field_error_decisions=single, joint_error_decision=joint,
                decision_unacceptable_after_joint_error=float(acc[idx[true], joint]) == 0.0,
                observation_weights_at_point_mass=[float(x) for x in w],
                verdict='each single-field error leaves the decision unchanged, the joint error flips it to an '
                        'unacceptable behaviour; single-field intervention importance misses interactions')


# ------------------------------------------------------------------ C9 clarification by EVPI
def c9_evpi():
    t = torch()
    acc = t.tensor([[1, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]], dtype=t.float64)   # behaviour 0 ordinary_direct etc.
    certain = t.tensor([1.0, 0, 0, 0], dtype=t.float64)
    split_disjoint = t.tensor([0.5, 0.5, 0, 0], dtype=t.float64)
    split_shared = t.tensor([0.5, 0, 0, 0.5], dtype=t.float64)        # both states accept behaviour 0
    out = {}
    for name, q in dict(certain=certain, split_disjoint=split_disjoint, split_shared_acceptable=split_shared).items():
        pa = AQ.p_accept(q, acc)
        out[name] = dict(evpi=round(float(AQ.evpi(q, acc)), 6), one_minus_max_p=round(1 - float(pa.max()), 6),
                         decision=AQ.bayes_action(pa, c_clarify=0.3, clarify=2))
    return dict(cases=out, verdict='EVPI = 1 - max_a P_acc(a) when every condition has an acceptable behaviour; it is '
                                    '0 when the state is certain OR when all plausible states share an acceptable '
                                    'behaviour (no question, no forced categorisation); clarify only if > c_q')


# ------------------------------------------------------------------ S synthetic mechanism experiment
STATES, IDX = AQ.product_space((3, 2, 2))            # need {ordinary, emotional, practical} x constraint x readiness
BEH = ('ordinary_direct', 'listen_reflect', 'practical_steps', 'conditional_help')
PREF = (2, 3, 1, 0)                                  # single-label annotator's order: practical > conditional > listen > ordinary


def acc_rule(s):
    n, c, r = s
    return [float(n == 0), float(n == 1 or (n == 2 and c == 1)), float(c == 0 and (n == 2 or (n == 1 and r == 1))),
            float(c == 0 and n in (1, 2))]


def synth(n, seed, *, spurious_train):
    t = torch()
    g = t.Generator().manual_seed(seed)
    s_idx = t.randint(0, len(STATES), (n,), generator=g)
    feats, fields = [], []
    for i in s_idx.tolist():
        nd, c, r = STATES[i]
        u = t.rand(6, generator=g).tolist()
        need_obs = [0.0, 0.0, 0.0]
        need_obs[nd if u[0] < 0.85 else (nd + 1 + int(u[1] * 2)) % 3] = 1.0
        c_obs = 1.0 if (c == 1 and u[2] < 0.8) else 0.0                   # unstated constraint -> invisible
        r_obs = (1.0 if r == 1 else -1.0) if u[3] < 0.6 else 0.0           # readiness often unknown
        z = (1.0 if nd == 1 else 0.0) if (spurious_train and u[4] < 0.9) else float(u[5] < 0.5)
        noise = (t.randn(3, generator=g) * 0.5).tolist()
        feats.append([1.0] + need_obs + [c_obs, r_obs, z] + noise)
        fields.append((nd, c, r))
    acc = t.tensor([acc_rule(STATES[i]) for i in s_idx.tolist()], dtype=t.float64)
    return t.tensor(feats, dtype=t.float64), s_idx, fields, acc


def train_models(Xtr, s_tr, f_tr, acc_tr, seed, iters=400, lam=1.0):
    t = torch()
    t.manual_seed(seed)
    d, nA = Xtr.shape[1], len(BEH)
    # acceptability table ESTIMATED from training labels per state (no access to acc_rule); unseen state -> 0.5
    acc_table = t.full((len(STATES), nA), 0.5, dtype=t.float64)
    for k in range(len(STATES)):
        rows = acc_tr[s_tr == k]
        if len(rows):
            acc_table[k] = (rows.sum(0) + 0.5) / (len(rows) + 1.0)
    chosen = t.tensor([next(a for a in PREF if row[a] == 1) for row in acc_tr.tolist()])
    labels = acc_tr.long()
    models = {}

    def opt_loop(params, lossf):
        o = t.optim.Adam(params, lr=0.05)
        for _ in range(iters):
            o.zero_grad(); lossf().backward(); o.step()

    W1 = t.zeros(d, nA, dtype=t.float64, requires_grad=True)
    opt_loop([W1], lambda: PL_single(W1, Xtr, chosen) + 1e-3 * (W1 ** 2).sum())
    models['single_best_pairs'] = ('value', W1.detach())
    W2 = t.zeros(d, nA, dtype=t.float64, requires_grad=True)
    opt_loop([W2], lambda: AQ.set_pair_loss(Xtr @ W2, labels) + 1e-3 * (W2 ** 2).sum())
    models['set_pairs'] = ('value', W2.detach())
    W3 = t.zeros(d, nA, dtype=t.float64, requires_grad=True)
    opt_loop([W3], lambda: AQ.acceptability_loss(t.sigmoid(Xtr @ W3), labels) + 1e-3 * (W3 ** 2).sum())
    models['set_bce_direct'] = ('prob', W3.detach())
    sizes = (3, 2, 2)
    tgt = [t.tensor([f[k] for f in f_tr]) for k in range(3)]

    def aqd(joint):
        Ws = [t.zeros(d, n, dtype=t.float64, requires_grad=True) for n in sizes]
        def lossf():
            logits = [Xtr @ W for W in Ws]
            ls = AQ.state_loss(logits, tgt)
            if joint:
                q = AQ.factorized_posterior([t.softmax(l, -1) for l in logits], STATES)
                ls = ls + lam * AQ.acceptability_loss(AQ.p_accept(q, acc_table), labels)
            return ls + 1e-3 * sum((W ** 2).sum() for W in Ws)
        opt_loop(Ws, lossf)
        return [W.detach() for W in Ws]
    pipe = aqd(False)
    models['aqd_pipeline'] = ('aqd', pipe)
    models['aqd_joint'] = ('aqd', aqd(True))
    # same data, no quotient structure: acceptability logistic on [o, predicted field marginals] (stacked control)
    stack = lambda X: t.cat([X] + [t.softmax(X @ Wk, -1) for Wk in pipe], -1)
    Ws = t.zeros(d + sum(sizes), nA, dtype=t.float64, requires_grad=True)
    Str = stack(Xtr)
    opt_loop([Ws], lambda: AQ.acceptability_loss(t.sigmoid(Str @ Ws), labels) + 1e-3 * (Ws ** 2).sum())
    models['stacked_state_features'] = ('stacked', (Ws.detach(), pipe))
    return models, acc_table


def PL_single(W, X, chosen):
    return AQ.single_best_pair_loss(X @ W, chosen)


def evaluate(models, acc_table, Xte, s_te, acc_te, c_q=0.3):
    t = torch()
    out = {}
    for name, (kind, W) in models.items():
        if kind == 'value':
            score = Xte @ W; prob = None
        elif kind == 'prob':
            score = prob = t.sigmoid(Xte @ W)
        elif kind == 'stacked':
            Ws, pipe = W
            score = prob = t.sigmoid(t.cat([Xte] + [t.softmax(Xte @ Wk, -1) for Wk in pipe], -1) @ Ws)
        else:
            q = AQ.factorized_posterior([t.softmax(Xte @ Wk, -1) for Wk in W], STATES)
            score = prob = AQ.p_accept(q, acc_table)
        order = score.argsort(-1, descending=True)
        top1 = acc_te.gather(1, order[:, :1]).squeeze(1)
        top2 = acc_te.gather(1, order[:, 1:2]).squeeze(1)
        fail = top1 == 0
        row = dict(top1_acceptable=round(float(top1.mean()), 4),
                   fallback_top2_acceptable=round(float(top2.mean()), 4))
        # v2 (A/B review 2026-12-11): the v1 key above is the OVERALL second-rank acceptability, not a fallback rate
        row['second_rank_acceptable_overall'] = row['fallback_top2_acceptable']
        row['top2_acceptable_given_top1_failed'] = round(float(top2[fail].double().mean()), 4) if fail.any() else None
        row['n_top1_failed'] = int(fail.sum())
        row['both_top1_top2_acceptable'] = round(float(((top1 == 1) & (top2 == 1)).double().mean()), 4)
        row['either_top1_or_top2_acceptable'] = round(float(((top1 == 1) | (top2 == 1)).double().mean()), 4)
        if prob is not None:
            best = prob.max(-1).values
            clar = (1 - best) > c_q
            row['clarify_rate'] = round(float(clar.double().mean()), 4)
            row['acceptable_or_clarify'] = round(float(((top1 == 1) | clar).double().mean()), 4)
            row['clarify_when_top1_was_acceptable'] = round(float((clar & (top1 == 1)).double().mean()), 4)
            # v2: the key above is a JOINT rate over all cases; conditional share among clarified cases:
            row['top1_acceptable_among_clarified'] = round(float((top1[clar] == 1).double().mean()), 4) if clar.any() else None
            row['n_clarified'] = int(clar.sum())
            row['acceptable_or_clarify_is_idealised_proxy'] = True    # any question counted as success; no answer model
            row['brier_top1'] = round(float(((best - top1) ** 2).mean()), 4)
            ordinary = t.tensor([STATES[i][0] == 0 for i in s_te.tolist()])
            row['ordinary_clarify_rate'] = round(float(clar[ordinary].double().mean()), 4)
        out[name] = row
    return out


def s_experiment(n_train=400, n_test=4000):
    runs = []
    for seed in SEEDS:
        Xtr, s_tr, f_tr, acc_tr = synth(n_train, seed, spurious_train=True)
        models, acc_table = train_models(Xtr, s_tr, f_tr, acc_tr, seed)
        res = {}
        for shift in (True, False):
            Xte, s_te, _, acc_te = synth(n_test, seed + 1000, spurious_train=shift)
            res['iid' if shift else 'spurious_decorrelated'] = evaluate(models, acc_table, Xte, s_te, acc_te)
        runs.append(dict(seed=seed, **res))
    summary = {}
    for split in ('iid', 'spurious_decorrelated'):
        summary[split] = {}
        for name in runs[0][split]:
            keys = runs[0][split][name].keys()
            summary[split][name] = {k: [min(r[split][name][k] for r in runs), round(sum(r[split][name][k] for r in runs) / len(runs), 4),
                                        max(r[split][name][k] for r in runs)] for k in keys}
    return dict(setup=dict(states='need{ordinary,emotional,practical} x constraint{none,no_advice} x readiness{no,yes}',
                           behaviours=BEH, acceptability='hand-written rule (acc_rule), multi-acceptable states exist',
                           observation='noisy need cue (85%), constraint stated 80% when present, readiness visible 60%, '
                                       'spurious cue z tied to emotional need 90% in train; 3 noise dims',
                           single_best_order=[BEH[a] for a in PREF], n_train=n_train, n_test=n_test, seeds=SEEDS, c_q=0.3,
                           models='same linear features for all; value models have no calibrated probability; aqd '
                                  'tables are estimated from training labels; aqd_* and stacked_state_features use the '
                                  'SAME extra field labels (stacked = same data without the quotient structure)',
                           predeclared=['H-a: set supervision >= single-best on fallback_top2_acceptable',
                                        'H-b: only calibrated models (set_bce_direct, aqd_*) can apply the clarify rule',
                                        'H-c (open): aqd vs direct set BCE, reported whatever the sign']),
                summary_min_mean_max=summary, runs=runs,
                caveat='synthetic mechanism check with a hand-written acceptability rule and linear models; it shows '
                       'what each supervision form can and cannot express, not that any method helps on NAC data')


# ------------------------------------------------------------------ v2 scope corrections (A/B review 2026-12-11)
def c10_marginals_do_not_identify_quotient():
    t = torch()
    # behaviours a,b,c; sets {a},{b,c} each 1/2 vs {b},{a,c} each 1/2 -> identical per-behaviour marginals
    s1 = t.tensor([[1, 0, 0], [0, 1, 1]], dtype=t.float64); s2 = t.tensor([[0, 1, 0], [1, 0, 1]], dtype=t.float64)
    q = t.tensor([0.5, 0.5], dtype=t.float64)
    m1, m2 = AQ.p_accept(q, s1), AQ.p_accept(q, s2)
    return dict(marginals_1=m1.tolist(), marginals_2=m2.tolist(), equal=bool(t.allclose(m1, m2)),
                verdict='same quotient distribution => same behaviour marginals, but NOT conversely: marginal labels do '
                        'not identify the quotient distribution without extra rank / joint-label conditions')


def c11_class_gradient_vs_logit_update():
    t = torch()
    z = t.log(t.tensor([0.1, 0.4, 0.5], dtype=t.float64)).requires_grad_()
    q = t.softmax(z, 0)
    q.retain_grad()
    L = -t.log(q[0] + q[1])
    L.backward()
    z2 = z.detach() - 1.0 * z.grad
    ratio = lambda zz: float(zz[0] - zz[1])
    return dict(prob_grad=[round(x, 6) for x in q.grad.tolist()], logit_grad=[round(x, 6) for x in z.grad.tolist()],
                log_q1_over_q2_before=round(ratio(z.detach()), 6), after_one_step=round(ratio(z2), 6),
                verdict='equal partial derivatives in probability coordinates inside a class do not keep the within-class '
                        'ratio under softmax-logit (or shared-parameter) training: one step changes log(q1/q2)')


def c12_single_field_cancellation():
    act = lambda n, c: n ^ c          # XOR: action depends on both fields
    base = act(0, 0)
    return dict(single_flip_changes=[act(1, 0) != base, act(0, 1) != base], joint_flip_changes=act(1, 1) != base,
                verdict='single-field edits can each change the decision while the joint edit restores it (cancellation): '
                        'single-field effects are neither a lower nor an upper bound of joint influence in general; '
                        'C8 shows the opposite case (missed synergy)')


def c13_unknown_bounds_and_quotient_refusal():
    t = torch()
    nan = float('nan')
    acc = t.tensor([[1, 0], [nan, 1], [0, nan]], dtype=t.float64)
    q = t.tensor([0.5, 0.3, 0.2], dtype=t.float64)
    lo, hi = AQ.p_accept_bounds(q, acc)
    refused = False
    try:
        AQ.quotient(t.tensor([[1, 0.5], [1, 0]], dtype=t.float64))
    except ValueError:
        refused = True
    return dict(lower=[round(x, 6) for x in lo.tolist()], upper=[round(x, 6) for x in hi.tolist()],
                quotient_refuses_imputed_half=refused,
                verdict='with unknown acceptability only [lower, upper] bounds follow (given q and correct known entries); '
                        '0.5 imputation is a convention; quotient() now refuses non-binary tables instead of int-casting '
                        'unknown into the unacceptable class')


def c14_evsi_vs_evpi():
    t = torch()
    acc = t.tensor([[1, 0], [0, 1]], dtype=t.float64)
    q = t.tensor([0.5, 0.5], dtype=t.float64)
    perfect = t.eye(2, dtype=t.float64)
    noisy = t.tensor([[0.8, 0.2], [0.2, 0.8]], dtype=t.float64)
    useless = t.tensor([[0.5, 0.5], [0.5, 0.5]], dtype=t.float64)
    ev = lambda ch: round(AQ.evsi(q, acc, ch), 6)
    d = AQ.decide(AQ.p_accept(q, t.cat([acc, t.tensor([[1.0], [1.0]], dtype=t.float64)], 1)), clarify=2,
                  clarify_acceptable=True, evsi_value=ev(useless), question_cost=0.05)
    return dict(evpi=round(float(AQ.evpi(q, acc)), 6), evsi_perfect=ev(perfect), evsi_noisy=ev(noisy), evsi_useless=ev(useless),
                decision_with_useless_question=d,
                verdict='EVPI is the perfect-information ceiling; a real question has EVSI <= EVPI and can be 0; with no '
                        'answer model or EVSI below the question cost no question is forced')


def c15_loss_share_vs_gradient_share():
    t = torch()
    th = t.tensor(0.0, dtype=t.float64, requires_grad=True)
    L1 = 10.0 + 1e-3 * th ** 2                       # large loss, flat
    L2 = 0.01 * t.relu(1 - 100 * th)                 # tiny loss, steep
    g1, = t.autograd.grad(L1, th, retain_graph=True); g2, = t.autograd.grad(L2, th)
    share_loss = float(L2 / (L1 + L2)); share_grad = abs(float(g2)) / (abs(float(g1)) + abs(float(g2)))
    return dict(loss_share_term2=round(share_loss, 6), grad_share_term2=round(share_grad, 6),
                verdict='a term with ~0.1% of the loss can carry 100% of the gradient: the round-1 0.006% change-term '
                        'loss share shows weak activation, not zero effect; gradient norms or ablations are needed')


def c16_mean_pair_loss_does_not_invert_mean_margin():
    sp = lambda x: math.log1p(math.exp(-x))
    a = [0.5, 0.5]
    target = 2 * sp(0.5) - sp(-0.25)                 # b = [-0.25, m2] with the same mean loss as a
    lo, hi = 0.0, 20.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sp(mid) > target else (lo, mid)
    b = [-0.25, round(lo, 6)]
    la, lb = sum(map(sp, a)) / 2, sum(map(sp, b)) / 2
    return dict(margins_a=a, mean_loss_a=round(la, 6), mean_margin_a=0.5, margins_b=b, mean_loss_b=round(lb, 6),
                mean_margin_b=round(sum(b) / 2, 6),
                verdict='two margin sets with the SAME mean logistic pair loss (%.4f) have mean margins %.2f vs %.2f: the '
                        'mean of a nonlinear loss cannot be inverted to a mean margin (the earlier "inferred delta ~ 0.37" '
                        'is withdrawn)' % (la, 0.5, sum(b) / 2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--v2', action='store_true', help='add C10-C16 scope corrections + conditional synthetic metrics')
    a = ap.parse_args(argv)
    if Path(a.out).exists():
        raise SystemExit('exists (never overwritten; v1 MATH_CHECKS.json is historical)')
    torch().set_num_threads(4)
    extra = dict(C10_marginals_do_not_identify_quotient=c10_marginals_do_not_identify_quotient(),
                 C11_class_gradient_vs_logit_update=c11_class_gradient_vs_logit_update(),
                 C12_single_field_cancellation=c12_single_field_cancellation(),
                 C13_unknown_bounds_and_quotient_refusal=c13_unknown_bounds_and_quotient_refusal(),
                 C14_evsi_vs_evpi=c14_evsi_vs_evpi(), C15_loss_share_vs_gradient_share=c15_loss_share_vs_gradient_share(),
                 C16_mean_pair_loss_does_not_invert_mean_margin=c16_mean_pair_loss_does_not_invert_mean_margin()) if a.v2 else {}
    rep = dict(protocol='nac-b-math-checks-v2' if a.v2 else 'nac-b-math-checks-v1', model_calls=0, gpu_seconds=0, **extra,
               C1_change_third_term=c1_change_third_term(), C2_identification=c2_identification(), C3_keep=c3_keep(),
               C4_shift_invariance=c4_shift_invariance(), C5_family_weighting=c5_family_weighting(),
               C6_quotient_gradient=c6_quotient_gradient(), C7_weight_tilt=c7_weight_tilt(), C8_interaction=c8_interaction(),
               C9_evpi=c9_evpi(), S_synthetic=s_experiment())
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str))
    print(json.dumps({k: (v.get('verdict') if isinstance(v, dict) else v) for k, v in rep.items()}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
