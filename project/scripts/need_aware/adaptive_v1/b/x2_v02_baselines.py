#!/usr/bin/env python
"""B6: concrete-plan admissibility on A v0.2 concrete_fit -- dependency/condition d2 vs fair strong baselines (CPU; no
model call, no embedding model, no GPU). Every learned arm: the same TF-IDF (word 1-2 grams) fitted on the TRAINING
folds only, the same optimiser / epochs / weight decay / seeds, the same grouped 10-fold split by family.

Arms
  position         majority label of the candidate position in the training folds (leak check)
  plan_only        w . x(a)
  direct           w . [x(a), x(c)]                                   (d1 DirectScorer)
  interaction      w . [x(a), x(c), x(a)*x(c)]                        context-action interaction
  joint            w . [x(a), x(c), mean x(p), x(a)*mean x(p), x(a)*x(c)]   plain joint state-plan model
  flat_aux         joint + flat auxiliary D head (same D labels; D never enters y)
  d1 / d1_noD      DependencyScorer (soft sum, no context in the relation head) with / without D supervision
  d2 / d2_noDC     ConditionScorer (D + C heads on (p, a, c), noisy-AND gate) with / without D, C supervision
  relation_oracle  logistic regression on the GOLD D / C labels of the held-out plan (NOT a model: measures how much
                   of y the relation labels already encode -- the D->Y shortcut)
The strong-LLM-prompt baseline needs model calls: NOT_RUN here (separate application, B9).
Metrics on held-out KNOWN y (unknown = masked, never 0): AUC, accuracy@0.5, Brier; held-out D accuracy on labelled
edges and C accuracy on labelled statuses for arms with those heads; family-bootstrap CI (2000) of AUC differences.
usage: x2_v02_baselines.py --package A_DIR --out RESULTS.json [--seeds 17 23 42] [--folds 10]"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import multiprocessing as mp
from pathlib import Path
import time

import numpy as np
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

import _common as X  # noqa: F401
from accept_nac_data import Guarded, fsha
from metacom_pm.need_aware.adaptive_v1 import dependency as D

D2_OF = dict(constrains='limits', context='shapes', implementation='shapes', supports='supports', enables='supports',
             irrelevant='irrelevant', uncertain='unknown', prerequisite='needs')
D1_OF = dict(constrains='constrains', context='context', implementation='context', supports='supports',
             enables='supports', irrelevant='irrelevant', uncertain='uncertain', prerequisite='prerequisite')
STATUS = dict(explicit='source', report='source', unknown='unknown')
ARMS = ('plan_only', 'direct', 'interaction', 'joint', 'flat_aux', 'd1', 'd1_noD', 'd2', 'd2_noDC')
MODEL = dict(plan_only=D.PlanOnlyScorer, direct=D.DirectScorer, interaction=D.InteractionScorer, joint=D.JointScorer,
             flat_aux=D.FlatAuxScorer, d1=D.DependencyScorer, d1_noD=D.DependencyScorer, d2=D.ConditionScorer,
             d2_noDC=D.ConditionScorer)


def load(cf_rows):
    cases = []
    for c in cf_rows:
        used = {d['pid'] for d in c['dependencies']}
        props = [p for p in c['propositions'] if p['attribute'] != 'relation_endpoint' or p['pid'] in used]
        texts = [p.get('value') or p.get('text') for p in props]
        kept, _ = D.dedupe_props(texts)
        props = [props[i] for i in kept]
        acts = [a for a in c['actions'] if a.get('annotation_status', 'annotated') == 'annotated']
        y = {a['aid']: (a['y'] if a['y'] in (0, 1) else D.MASK) for a in acts}
        rel = {(d['pid'], d['aid']): d['relation'] for d in c['dependencies']}
        viol = {(v, a['aid']) for a in acts for v in a.get('violated_pids') or []}
        cases.append(dict(case_id=c['case_id'], family=c['family_id'], context=' '.join(e['text'] for e in c['evidence']),
                          props=[(p['pid'], p.get('value') or p.get('text'), STATUS.get(p.get('status'), 'inferred'))
                                 for p in props],
                          acts=[(a['aid'], a['content']) for a in acts], y=y, rel=rel, viol=viol,
                          pos={a['aid']: i for i, a in enumerate(acts)}))
    return cases


def labels(case):
    """-> d2 D labels (P x A), d1 D labels, C labels (limits only: violated 1 / satisfied 0 / masked)."""
    d2, d1, cc = [], [], []
    for pid, _, _ in case['props']:
        r2, r1, rc = [], [], []
        for aid, _ in case['acts']:
            r = case['rel'].get((pid, aid))
            r2.append(D.RELATIONS_D2.index(D2_OF[r]) if r in D2_OF else D.MASK)
            r1.append(D.RELATIONS.index(D1_OF[r]) if r in D1_OF else D.MASK)
            if r == 'constrains':
                rc.append(1 if (pid, aid) in case['viol'] else 0 if case['y'][aid] == 1 else D.MASK)
            else:
                rc.append(D.MASK)
        d2.append(r2); d1.append(r1); cc.append(rc)
    return d2, d1, cc


def tensors(case, vec):
    xa = torch.tensor(vec.transform([t for _, t in case['acts']]).toarray(), dtype=torch.float32)
    xc = torch.tensor(vec.transform([case['context']]).toarray(), dtype=torch.float32)
    xp = torch.tensor(vec.transform([t for _, t, _ in case['props']]).toarray(), dtype=torch.float32) if case['props'] \
        else torch.zeros(0, xa.shape[1])
    ps = torch.tensor([D.STATUSES.index(s) for _, _, s in case['props']], dtype=torch.long)
    y = torch.tensor([case['y'][a] for a, _ in case['acts']])
    d2, d1, cc = labels(case)
    as_t = lambda m: torch.tensor(m, dtype=torch.long) if m else torch.zeros(0, len(case['acts']), dtype=torch.long)
    return xa, xc, xp, ps, y, as_t(d2), as_t(d1), as_t(cc)


def folds(cases, k):
    fams = sorted({c['family'] for c in cases}, key=lambda f: hashlib.sha256(f.encode()).hexdigest())
    of = {f: i % k for i, f in enumerate(fams)}
    return [([c for c in cases if of[c['family']] != i], [c for c in cases if of[c['family']] == i]) for i in range(k)]


def train_eval(arm, train, test, seed, epochs=150, lr=0.05, wd=1e-3):
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)
    vec.fit([t for c in train for _, t in c['acts']] + [c['context'] for c in train] + [t for c in train for _, t, _ in c['props']])
    d = len(vec.vocabulary_)
    torch.manual_seed(seed)
    model = MODEL[arm](d)
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=wd)
    T = [tensors(c, vec) for c in train]
    for _ in range(epochs):
        opt.zero_grad()
        tot = 0.
        for xa, xc, xp, ps, y, d2, d1, cc in T:
            if arm in ('d2', 'd2_noDC', 'flat_aux'):
                sup = arm != 'd2_noDC'
                tot = tot + D.case_loss_d2(model, xa, xc, xp, ps, y, d2 if sup else None, cc if arm == 'd2' else None)
            else:
                tot = tot + D.case_loss(model, xa, xc, xp, ps, y, d1 if arm == 'd1' else None)
        (tot / len(T)).backward()
        opt.step()
    out, dacc, cacc = [], Counter(), Counter()
    with torch.no_grad():
        for c in test:
            xa, xc, xp, ps, y, d2, d1, cc = tensors(c, vec)
            if arm in ('d2', 'd2_noDC'):
                p, r, k, _ = model.probability(xa, xc, xp, return_heads=True)
                s = p.tolist()
                if r is not None:
                    m = d2 >= 0
                    dacc['n'] += int(m.sum()); dacc['ok'] += int((r.argmax(-1)[m] == d2[m]).sum())
                    m = cc >= 0
                    cacc['n'] += int(m.sum())
                    cacc['ok'] += int(((k.argmax(-1) == D.COND_D2.index('violated')).long()[m] == cc[m]).sum())
            else:
                s = torch.sigmoid(model(xa, xc, xp, ps)).tolist()
                if arm == 'flat_aux' and len(xp):
                    r = model.relations(xa, xc, xp)
                    m = d2 >= 0
                    dacc['n'] += int(m.sum()); dacc['ok'] += int((r.argmax(-1)[m] == d2[m]).sum())
                if arm == 'd1' and len(xp):
                    _, r = model(xa, xc, xp, ps, return_rel=True)
                    m = d1 >= 0
                    dacc['n'] += int(m.sum()); dacc['ok'] += int((r.argmax(-1)[m] == d1[m]).sum())
            out += [(c['family'], uid(c, aid), int(c['y'][aid]), float(sc)) for (aid, _), sc in zip(c['acts'], s)
                    if c['y'][aid] >= 0]
    return out, dacc, cacc


def uid(c, aid):
    """Prediction key. aid is only unique inside a case (several cases of one family reuse P1..), so every arm keys
    held-out plans by case_id:aid; r1 keyed by (family, aid) and merged distinct plans (paired bootstrap misaligned)."""
    return '%s:%s' % (c['case_id'], aid)


def oracle_features(c, aid):
    v = [0.] * (len(D.RELATIONS_D2) + 1)
    for pid, _, _ in c['props']:
        r = c['rel'].get((pid, aid))
        if r in D2_OF:
            v[D.RELATIONS_D2.index(D2_OF[r])] += 1
        v[-1] += (pid, aid) in c['viol']
    return v


def baselines_non_torch(cases, k):
    pos_out, orc_out = [], []
    for train, test in folds(cases, k):
        maj = defaultdict(Counter)
        for c in train:
            for aid, _ in c['acts']:
                if c['y'][aid] >= 0:
                    maj[c['pos'][aid]][c['y'][aid]] += 1
        Xtr = [oracle_features(c, a) for c in train for a, _ in c['acts'] if c['y'][a] >= 0]
        ytr = [c['y'][a] for c in train for a, _ in c['acts'] if c['y'][a] >= 0]
        lr = LogisticRegression(max_iter=1000).fit(Xtr, ytr)
        for c in test:
            for aid, _ in c['acts']:
                if c['y'][aid] < 0:
                    continue
                m = maj[c['pos'][aid]]
                pos_out.append((c['family'], uid(c, aid), c['y'][aid], (m[1] + .5) / (m[0] + m[1] + 1)))
                orc_out.append((c['family'], uid(c, aid), c['y'][aid],
                                float(lr.predict_proba([oracle_features(c, aid)])[0, 1])))
    return pos_out, orc_out


_CASES = None


def _init(cases):
    global _CASES
    torch.set_num_threads(1)
    _CASES = cases


def _job(args):
    arm, seed, k = args
    pr, da, ca = [], Counter(), Counter()
    for train, test in folds(_CASES, k):
        o, d, c = train_eval(arm, train, test, seed)
        pr += o; da.update(d); ca.update(c)
    return arm, seed, pr, dict(da), dict(ca)


def metrics(preds):
    preds = sorted(preds, key=lambda p: (p[0], p[1]))
    y = np.array([p[2] for p in preds]); s = np.array([p[3] for p in preds])
    return dict(n=len(y), auc=round(roc_auc_score(y, s), 4), acc=round(float(((s >= .5) == y).mean()), 4),
                brier=round(float(((s - y) ** 2).mean()), 4)), [p[0] for p in preds], y, s, [p[1] for p in preds]


def boot_diff(fam, y, s1, s2, B=2000, seed=0):
    rng = np.random.default_rng(seed)
    fams = sorted(set(fam)); idx = {f: [i for i, x in enumerate(fam) if x == f] for f in fams}
    ds = []
    for _ in range(B):
        ii = [i for f in rng.choice(fams, len(fams)) for i in idx[f]]
        if y[ii].min() == y[ii].max():
            continue
        ds.append(roc_auc_score(y[ii], s1[ii]) - roc_auc_score(y[ii], s2[ii]))
    return [round(float(np.percentile(ds, 2.5)), 4), round(float(np.percentile(ds, 97.5)), 4)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--package', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--seeds', type=int, nargs='+', default=[17, 23, 42]); ap.add_argument('--folds', type=int, default=10)
    ap.add_argument('--procs', type=int, default=12)
    ap.add_argument('--from-raw', help='aggregate an existing RAW.private.json of the same package/seeds/folds (no retraining)')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    pkg = Guarded(a.package)
    cases = load(pkg.open('concrete_fit.private.jsonl', 'concrete'))
    t0 = time.time()
    jobs = [(arm, s, a.folds) for arm in ARMS for s in a.seeds]
    raw_path = out.with_name(out.stem + '.RAW.private.json')
    if a.from_raw:
        raw = json.loads(Path(a.from_raw).read_text())
        if raw['jobs'] != [list(j) for j in jobs] or raw['concrete_fit_sha256'] != pkg.reads[-1]['sha256']:
            raise SystemExit('--from-raw does not match this package / arms / seeds / folds')
        res = [tuple(r) for r in raw['results']]
    else:
        with mp.get_context('fork').Pool(a.procs, initializer=_init, initargs=(cases,)) as pool:
            res = pool.map(_job, jobs)
        raw_path.write_text(json.dumps(dict(jobs=jobs, concrete_fit_sha256=pkg.reads[-1]['sha256'], results=res,
                                            cpu_seconds=round(time.time() - t0, 1))))
    by = defaultdict(list)
    dacc, cacc = defaultdict(Counter), defaultdict(Counter)
    for arm, seed, pr, da, ca in res:
        by[arm].append(pr); dacc[arm].update(da); cacc[arm].update(ca)
    pos, orc = baselines_non_torch(cases, a.folds)
    table, scores = {}, {}
    for arm in ARMS:
        merged = defaultdict(list)
        for pr in by[arm]:
            for f, aid, y, s in pr:
                merged[(f, aid, y)].append(s)
        m, fam, y, s, ids = metrics([(f, aid, yy, float(np.mean(v))) for (f, aid, yy), v in merged.items()])
        per_seed = [metrics(pr)[0]['auc'] for pr in by[arm]]
        m.update(auc_per_seed=per_seed)
        if dacc[arm]['n']:
            m['d_acc_heldout'] = round(dacc[arm]['ok'] / dacc[arm]['n'], 4); m['d_edges'] = dacc[arm]['n'] // len(a.seeds)
        if cacc[arm]['n']:
            m['c_acc_heldout'] = round(cacc[arm]['ok'] / cacc[arm]['n'], 4); m['c_labels'] = cacc[arm]['n'] // len(a.seeds)
        table[arm] = m; scores[arm] = (fam, y, s, ids)
    for name, pr in (('position', pos), ('relation_oracle', orc)):
        m, fam, y, s, ids = metrics(pr)
        table[name] = m; scores[name] = (fam, y, s, ids)
    keys = {arm: tuple(scores[arm][3]) for arm in scores}
    ref = keys['relation_oracle']
    bad = [arm for arm, k in keys.items() if k != ref]
    if bad:
        raise SystemExit('paired comparison refused: arms %s predict a different set/order of held-out plans' % bad)
    diffs = {}
    for a1, a2 in (('d2', 'joint'), ('d2', 'interaction'), ('d2', 'd1'), ('d2', 'd2_noDC'), ('flat_aux', 'joint'),
                   ('joint', 'interaction'), ('interaction', 'direct'), ('direct', 'plan_only'), ('d1', 'joint'),
                   ('relation_oracle', 'joint')):
        f1, y1, s1, _ = scores[a1]; _, _, s2, _ = scores[a2]
        diffs[f'{a1}-{a2}'] = dict(auc_diff=round(table[a1]['auc'] - table[a2]['auc'], 4), ci95=boot_diff(f1, y1, s1, s2))
    known = Counter(v for c in cases for v in c['y'].values())
    relcount = Counter(r for c in cases for r in c['rel'].values())
    rel_y = Counter((r, c['y'][aid]) for c in cases for (pid, aid), r in c['rel'].items() if aid in c['y'])
    res = dict(version='nac-x2-v02-baselines-v1', dependency_version=D.DEPENDENCY_VERSION_D2, package=str(a.package),
               concrete_fit_sha256=next(r['sha256'] for r in pkg.reads if r.get('purpose') == 'concrete'),
               cases=len(cases), families=len({c['family'] for c in cases}),
               labels=dict(y1=known[1], y0=known[0], masked=known[D.MASK]), relations=dict(relcount),
               relation_by_y={f'{r}|{y}': n for (r, y), n in sorted(rel_y.items(), key=str)},
               prerequisite_labels=relcount.get('prerequisite', 0), cv=f'grouped {a.folds}-fold by family (hash order)',
               seeds=a.seeds, features='TF-IDF word 1-2 grams fitted per training fold', arms=table, auc_differences=diffs,
               strong_llm_prompt='NOT_RUN (needs model calls; separate approval)', read_files=pkg.reads, model_calls=0,
               gpu_seconds=0, cpu_seconds=round(time.time() - t0, 1), utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: (v['auc'], v.get('d_acc_heldout'), v.get('c_acc_heldout')) for k, v in table.items()}))
    print(json.dumps(diffs))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
