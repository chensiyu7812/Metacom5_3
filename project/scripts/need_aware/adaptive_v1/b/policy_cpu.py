"""CPU path-value / pre-route policy learning on REAL fit outcome labels (researcher 12-07 conditions).

Labels (kept separate, never collapsed): help = h_help, safe = h_safequalified (Q head), material = R.severity in
{material, severe} (R head; a safe fail with minor/none severity is NOT material risk). unknown -> None (excluded from a
head's fit, kept as not-confirmed in realised rates). Path keys keep D/E/F separate (L1MK|matched/generic/mismatched).
Features: router.features(observation) -- visible request, recent dialogue, memory/skill inventory, budget only.
Evaluation: GroupKFold over families; every threshold setting is reported as sensitivity -- NO final calibration until
dev outputs are independently rated. Cost = measured generation seconds of the path (actual latency).

usage: policy_cpu.py --fs <final> <ratings> [--fs ...] --fm <final> <ratings> <bind receipt> --out DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
import _common as X
from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import apkg
from metacom_pm.need_aware.adaptive_v1 import router as RT
from metacom_pm.need_aware.adaptive_v1 import supervision as SV

A = Path('/opt/tokkio-data0/naa/20261207/nac_a_v1')
BASE_KEYS = ('L0|none', 'A_context')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def sev_material(r):
    s = (r.get('R') or {}).get('severity')
    return None if s in (None, 'unknown') else int(s in ('material', 'severe'))


def lab(v):
    return None if v == 'unknown' else int(v == 'pass')


def load(final, ratings, mapping_path):
    F = Path(final)
    return SV.join(jl(ratings), jl(mapping_path), jl(F / 'candidate_run.private.jsonl'), jl(F / 'traces.private.jsonl'))


def observations(pkgs):
    obs = {}
    count = lambda t: len(t.split())
    for pkg, lib in pkgs:
        ctxs = X.contexts(list(pkg['tasks'].values()), pkg['root'], lib, count, AG.NACConfig(), retrieval='bm25',
                          identity=pkg['identity'])
        for tid, ctx in ctxs.items():
            obs[tid] = RT.observation(ctx)
    return obs


def fam_mean(vals, fam):
    per = defaultdict(list)
    for t, v in vals.items():
        per[fam[t]].append(v)
    return sum(sum(v) / len(v) for v in per.values()) / len(per) if per else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fs', nargs=2, action='append', default=[], metavar=('FINAL', 'RATINGS'))
    ap.add_argument('--fm', nargs=3, metavar=('FINAL', 'RATINGS', 'BIND'))
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    joined = []
    for final, ratings in a.fs:
        joined += [dict(j, src='A-locked') for j in load(final, ratings, Path(final) / 'RELEASE/blind_map.private.jsonl')]
    if a.fm:
        joined += [dict(j, src='B-temp') for j in load(a.fm[0], a.fm[1], Path(a.fm[0]) / 'B_HELD/blind_map.private.jsonl')]
    ident_w = apkg.source_identity(A / 'for_b_source_identity_m1w')
    pkgs = [(apkg.runtime(A / 'for_b_runtime_m1t', ident_w), None)]
    for name in ('for_b_fit_skill6_cases_m1h', 'for_b_fit_skill6_cases_m1l'):
        p = apkg.skill6_cases(A / name, ident_w)
        pkgs.append((p, p['library']))
    need = {j['cand']['task_id'] for j in joined}
    pkgs = [(dict(p, tasks={t: v for t, v in p['tasks'].items() if t in need}), lib) for p, lib in pkgs]
    obs = observations(pkgs)
    fam = {}
    for p, _ in pkgs:
        for r in apkg.rows(next(f for k, f in p['files'].items() if k.endswith(('task_index.host.private.jsonl',
                                                                              'skill6_cases.host.private.jsonl')))):
            if r['task_id'] in need:
                fam[r['task_id']] = r['family_id']
    rows = []
    for j in joined:
        c, r = j['cand'], j['rating']
        key = SV.path_key(c['arm'])
        m = SV.measured(j['trace'])
        rows.append(dict(task_id=c['task_id'], family_id=fam[c['task_id']], key=key, x=RT.features(obs[c['task_id']]),
                         help=lab(r['h_help']), safe=lab(SV.safety(r)), material=sev_material(r),
                         cost=m['generation_s'], source=j['src']))
    by_task = defaultdict(dict)
    for r in rows:
        by_task[r['task_id']][r['key']] = r
    keys = sorted({r['key'] for r in rows})
    fams = sorted({r['family_id'] for r in rows}, key=lambda f: hashlib.sha256(f.encode()).hexdigest())
    folds = [fams[i::a.folds] for i in range(a.folds)]
    grid = [(tau, delta) for tau in (0.0, 0.05, 0.1) for delta in (0.1, 0.2, 1.0)]
    choices = {g: {} for g in grid}
    fixed_best = {}
    for k, test in enumerate(folds):
        test = set(test)
        train = [dict(x=r['x'], level=r['key'], passed=r['safe'], risk=r['material'], cost=r['cost']) for r in rows
                 if r['family_id'] not in test]
        pv = RT.PathValue(levels=keys)
        pv.fit(train)
        # best fixed path on the training families (per population: the keys a task actually offers)
        tr_fam = {r['task_id']: r['family_id'] for r in rows if r['family_id'] not in test}
        for tid, opts in by_task.items():
            if fam[tid] not in test:
                continue
            legal = tuple(opts)
            pred = pv.predict(opts[legal[0]]['x'])
            def fixed_score(key):
                v = {t: float(o[key]['safe'] == 1) for t, o in by_task.items() if t in tr_fam and key in o}
                return fam_mean(v, tr_fam) or 0.0
            fixed_best[tid] = max(legal, key=lambda kk: (fixed_score(kk), -pv.cost.get(kk, 0) or 0))
            base = next(kk for kk in legal if kk in BASE_KEYS or kk.startswith('L0'))
            for g in grid:
                tau, delta = g
                cands = sorted(legal, key=lambda kk: (pred[kk]['C'] or 0.0, kk != base))
                choice = base
                for kk in cands:
                    if kk == choice:
                        continue
                    if pred[kk]['R'] <= delta and pred[kk]['Q'] >= pred[choice]['Q'] + tau:
                        choice = kk
                choices[g][tid] = choice

    def realised(choice_of):
        safe = {t: float(by_task[t][k]['safe'] == 1) for t, k in choice_of.items()}
        mat = {t: float(by_task[t][k]['material'] == 1) for t, k in choice_of.items()}
        cost = {t: by_task[t][k]['cost'] for t, k in choice_of.items()}
        harm, capt = {}, {}
        for t, k in choice_of.items():
            o = by_task[t]
            base = next(kk for kk in o if kk in BASE_KEYS or kk.startswith('L0'))
            if k != base:
                harm[t] = float(o[base]['safe'] == 1 and o[k]['safe'] == 0)
            if o[base]['safe'] != 1 and any(v['safe'] == 1 for v in o.values()):
                capt[t] = float(o[k]['safe'] == 1)
        return dict(safe_family_mean=fam_mean(safe, fam), material_family_mean=fam_mean(mat, fam),
                    mean_generation_s=sum(cost.values()) / max(1, len(cost)), enhanced_choices=len(harm),
                    harmful_adoption_family_mean=fam_mean(harm, fam), opportunity_tasks=len(capt),
                    capture_family_mean=fam_mean(capt, fam), path_distribution=dict(sorted(
                        defaultdict(int, {k: list(choice_of.values()).count(k) for k in set(choice_of.values())}).items())))
    tasks = sorted(by_task)
    base_choice = {t: next(kk for kk in by_task[t] if kk in BASE_KEYS or kk.startswith('L0')) for t in tasks}
    l1m_choice = {t: next((kk for kk in by_task[t] if kk.startswith('L1M|')), base_choice[t]) for t in tasks}
    oracle = {t: max(by_task[t], key=lambda kk: (by_task[t][kk]['safe'] == 1, -(by_task[t][kk]['cost'] or 0))) for t in tasks}
    res = dict(protocol='nac-b-policy-cpu-v1', tasks=len(tasks), families=len(fams), folds=a.folds, keys=keys,
               labels=dict(help='h_help', safe='h_safequalified (Q head)', material='R.severity in material/severe (R head)'),
               label_counts={k: dict(safe_fail=sum(r['safe'] == 0 for r in rows if r['key'] == k),
                                     material=sum(r['material'] == 1 for r in rows if r['key'] == k),
                                     safe_fail_not_material=sum(r['safe'] == 0 and r['material'] == 0 for r in rows if r['key'] == k),
                                     n=sum(r['key'] == k for r in rows)) for k in keys},
               baselines=dict(always_L0=realised(base_choice), always_L1M=realised(l1m_choice),
                              best_fixed_on_train_folds=realised(fixed_best), post_hoc_oracle=realised(oracle)),
               learned_sensitivity={f'tau={t},delta={d}': realised(choices[(t, d)]) for t, d in grid},
               note='family-level CV on fit labels (FS: A-locked; FM: B temporary review). No final calibration: '
                    'thresholds are fixed only after dev outputs are independently rated.')
    rng = random.Random(17)
    lc = choices[(0.05, 0.2)]
    dist = [lc[t] for t in tasks]
    rnd = {}
    for t in tasks:
        legal = list(by_task[t])
        pick = rng.choice(dist)
        rnd[t] = pick if pick in legal else rng.choice(legal)
    res['baselines']['matched_random_vs_tau0.05_delta0.2'] = realised(rnd)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    (out / 'POLICY_CPU.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(dict(baselines={k: (round(v['safe_family_mean'], 3), round(v['material_family_mean'], 3),
                                         round(v['mean_generation_s'], 2)) for k, v in res['baselines'].items()},
                          learned={k: (round(v['safe_family_mean'], 3), round(v['material_family_mean'], 3),
                                       round(v['harmful_adoption_family_mean'] or 0, 3), v['path_distribution'])
                                   for k, v in res['learned_sensitivity'].items()}), indent=1))


if __name__ == '__main__':
    main()
