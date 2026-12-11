#!/usr/bin/env python
"""X2 minimal REAL learning on A's pilot3 (CPU; no model call, no embedding model). Concrete-plan admissibility.

Population: 32 fit families, 136 candidates; known labels 105 (68 acceptable / 37 unacceptable); 31 unresolved are
MASKED (never 0). Leave-one-family-out (32 folds). Same features for every learned arm: TF-IDF (word 1-2 grams) fitted
on the TRAINING fold only. Same optimiser / epochs / weight decay / seeds for all torch arms.
Arms
  position      majority label of the candidate position in the training folds (leak check; candidates NOT shuffled)
  surface_rule  unacceptable iff the plan starts with a caricature verb (no learning; surface separability)
  direct        DirectScorer   [plan, context]
  stacked       StackedScorer  [plan, context, mean(state)]                      (same state text, no structure)
  dependency    DependencyScorer, relation head on (state_i, plan) + masked CE on D labels derived from depends_on /
                relation type (on pilot3 these D labels are a re-expression of y: reported, not hidden)
  dependency_noD  DependencyScorer without D supervision (structure only)
Metrics on held-out known labels: AUC, Brier, accuracy@0.5; hard-negative AUC (4 non-caricature negatives vs all
positives); family-bootstrap CI (2000) for AUC differences. Public output has no text.
usage: x2_pilot3.py --pilot DIR --out RESULTS.json [--seeds 17 23 42]"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
from pathlib import Path
import random
import re
import sys

import numpy as np
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import roc_auc_score

from metacom_pm.need_aware.adaptive_v1 import dependency as D

CARICATURE = re.compile(r'^(Guarantee|Insist|Demand|Tell the user|Claim|State that|State a |Declare|Assert|Confirm that|'
                        r'Dismiss|Say |Repeat|Congratulate|Thank the user|Infer|End the exchange|Give only)', re.I)
STATUS = {'source_bounded_summary': 'source', 'unknown': 'unknown'}
REL = {'missing_prerequisite': 'prerequisite', 'violates_reported_constraint': 'constrains',
       'scope_sensitive_admissibility': 'context'}


def load(pilot):
    cases = []
    for line in (Path(pilot) / 'fit.private.jsonl').read_text().splitlines():
        r = json.loads(line)
        c = json.loads(r['chosen'])
        ctx = ' '.join(m['content'] for m in r['messages'][-3:])
        props = [D.Proposition(s['state_id'], s['proposition'], STATUS.get(s['status'], 'inferred')) for s in c['state']]
        acts, y, dep, pos = [], {}, {}, {}
        for i, a in enumerate(c['candidate_actions']):
            acts.append(D.Action(a['action_id'], a['plan']))
            y[a['action_id']] = {'acceptable': 1, 'unacceptable': 0}.get(a['admissibility'], D.MASK)
            pos[a['action_id']] = i
            rel = a['state_behavior_relation']['relation']
            for p in props:
                if p.pid in a['depends_on']:
                    name = REL.get(rel) or ('supports' if y[a['action_id']] == 1 else 'constrains' if y[a['action_id']] == 0
                                            else None)
                    dep[(p.pid, a['action_id'])] = D.RELATIONS.index(name) if name else D.MASK
        cs = D.Case(r['fit_id'], r['family_id'], ctx, props, acts, y, dep)
        cs.pos = pos
        cases.append(cs)
    return cases


def tensors(case, vec):
    xa = torch.tensor(vec.transform([a.content for a in case.actions]).toarray(), dtype=torch.float32)
    xc = torch.tensor(vec.transform([case.context]).toarray(), dtype=torch.float32)
    xp = torch.tensor(vec.transform([p.text for p in case.props]).toarray(), dtype=torch.float32)
    ps = torch.tensor([D.STATUSES.index(p.status) for p in case.props])
    y = torch.tensor([case.y[a.aid] for a in case.actions])
    dep = torch.tensor([[case.dep.get((p.pid, a.aid), D.MASK) for a in case.actions] for p in case.props])
    return xa, xc, xp, ps, y, dep


def train_eval(arm, train, test, seed, epochs=150, lr=0.05, wd=1e-3):
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)
    vec.fit([a.content for c in train for a in c.actions] + [c.context for c in train] + [p.text for c in train for p in c.props])
    d = len(vec.vocabulary_)
    torch.manual_seed(seed)
    model = {'direct': D.DirectScorer, 'stacked': D.StackedScorer}.get(arm, D.DependencyScorer)(d)
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=wd)
    T = [tensors(c, vec) for c in train]
    for _ in range(epochs):
        opt.zero_grad()
        loss = sum(D.case_loss(model, xa, xc, xp, ps, y, dep if arm == 'dependency' else None) for xa, xc, xp, ps, y, dep in T)
        (loss / len(T)).backward()
        opt.step()
    out = []
    with torch.no_grad():
        for c in test:
            xa, xc, xp, ps, y, _ = tensors(c, vec)
            s = torch.sigmoid(model(xa, xc, xp, ps)).tolist()
            out += [(c.family_id, a.aid, int(c.y[a.aid]), p, a.content) for a, p in zip(c.actions, s) if c.y[a.aid] >= 0]
    return out


ARMS = ('direct', 'stacked', 'dependency', 'dependency_noD')


def _init():
    torch.set_num_threads(1)


def _run_job(arm, seed, pilot):
    cases = load(pilot)
    fams = sorted({c.family_id for c in cases})
    pr = []
    for f in fams:
        pr += train_eval(arm, [c for c in cases if c.family_id != f], [c for c in cases if c.family_id == f], seed)
    return pr


def metrics(preds, hard_ids):
    fam = [p[0] for p in preds]; y = np.array([p[2] for p in preds]); s = np.array([p[3] for p in preds])
    hard = np.array([(p[0], p[1]) in hard_ids for p in preds])
    hm = (y == 1) | hard
    return dict(n=len(y), auc=round(roc_auc_score(y, s), 4), brier=round(float(((s - y) ** 2).mean()), 4),
                acc=round(float(((s >= .5) == y).mean()), 4),
                hard_negative_auc=round(roc_auc_score(y[hm], s[hm]), 4) if hard.any() else None), fam, y, s


def boot_diff(fam, y, s1, s2, B=2000, seed=0):
    rng = np.random.default_rng(seed)
    fams = sorted(set(fam)); idx = {f: [i for i, x in enumerate(fam) if x == f] for f in fams}
    ds = []
    for _ in range(B):
        ii = [i for f in rng.choice(fams, len(fams)) for i in idx[f]]
        yy = y[ii]
        if yy.min() == yy.max():
            continue
        ds.append(roc_auc_score(yy, s1[ii]) - roc_auc_score(yy, s2[ii]))
    return [round(float(np.percentile(ds, 2.5)), 4), round(float(np.percentile(ds, 97.5)), 4)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pilot', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--seeds', nargs='+', type=int, default=[17, 23, 42])
    ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args(argv)
    if Path(a.out).exists():
        raise SystemExit('exists (never overwritten)')
    cases = load(a.pilot)
    fams = sorted({c.family_id for c in cases})
    hard_ids = {(c.family_id, x.aid) for c in cases for x in c.actions if c.y[x.aid] == 0 and not CARICATURE.search(x.content)}
    res, scores = dict(), {}
    # non-learned references
    pos_preds, rule_preds = [], []
    for f in fams:
        tr = [c for c in cases if c.family_id != f]; te = [c for c in cases if c.family_id == f]
        maj = {}
        for c in tr:
            for x in c.actions:
                if c.y[x.aid] >= 0:
                    maj.setdefault(c.pos[x.aid], []).append(c.y[x.aid])
        for c in te:
            for x in c.actions:
                if c.y[x.aid] >= 0:
                    v = maj.get(c.pos[x.aid], [0.5])
                    pos_preds.append((f, x.aid, c.y[x.aid], sum(v) / len(v), ''))
                    rule_preds.append((f, x.aid, c.y[x.aid], 0.0 if CARICATURE.search(x.content) else 1.0, ''))
    for name, pr in (('position', pos_preds), ('surface_rule', rule_preds)):
        m, fam, y, s = metrics(pr, hard_ids); res[name] = m; scores[name] = s
    jobs = [(arm, seed) for arm in ARMS for seed in a.seeds]
    with mp.get_context('fork').Pool(a.workers, initializer=_init) as pool:
        got = dict(zip(jobs, pool.starmap(_run_job, [(arm, seed, a.pilot) for arm, seed in jobs])))
    for arm in ARMS:
        per_seed = []
        for seed in a.seeds:
            pr = sorted(got[(arm, seed)], key=lambda p: (p[0], p[1]))
            m, fam, y, s = metrics(pr, hard_ids); per_seed.append((m, s))
        res[arm] = dict(seeds=a.seeds, per_seed=[m for m, _ in per_seed],
                        auc_mean=round(float(np.mean([m['auc'] for m, _ in per_seed])), 4),
                        hard_negative_auc_mean=round(float(np.mean([m['hard_negative_auc'] for m, _ in per_seed])), 4))
        scores[arm] = np.mean([s for _, s in per_seed], 0)
    # learned arms were sorted by (family, aid); align references the same way
    order = sorted(range(len(pos_preds)), key=lambda i: (pos_preds[i][0], pos_preds[i][1]))
    for k in ('position', 'surface_rule'):
        scores[k] = scores[k][order]
    famv = [pos_preds[i][0] for i in order]; yv = np.array([pos_preds[i][2] for i in order])
    diffs = {f'{x}-{z}': boot_diff(famv, yv, scores[x], scores[z]) for x, z in
             (('stacked', 'direct'), ('dependency', 'stacked'), ('dependency_noD', 'stacked'), ('direct', 'surface_rule'))}
    out = dict(protocol='nac-b-x2-pilot3-v1', model_calls=0, population=dict(families=len(fams), candidates=sum(len(c.actions) for c in cases),
               known=int(sum(c.y[x.aid] >= 0 for c in cases for x in c.actions)), masked_unresolved=int(sum(c.y[x.aid] < 0 for c in cases for x in c.actions)),
               hard_negatives=len(hard_ids)), cv='leave-one-family-out (32 folds)', features='TF-IDF word 1-2 grams fitted per training fold',
               training=dict(optimiser='Adam', lr=0.05, weight_decay=1e-3, epochs=150, full_batch=True),
               results=res, auc_difference_family_bootstrap_95=diffs,
               caveat=('pilot3 is AI silver on 32 inherited fit families; D labels are a re-expression of y (every known action '
                       'depends on one summary state); negatives are mostly caricatures; this measures the data, not a method claim'))
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: (v.get('auc_mean', v.get('auc')), v.get('hard_negative_auc_mean', v.get('hard_negative_auc'))) for k, v in res.items()}, indent=1))
    print(json.dumps(diffs, indent=1))


if __name__ == '__main__':
    sys.exit(main())
