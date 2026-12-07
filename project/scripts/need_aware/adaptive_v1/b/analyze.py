"""Real-output analysis after A's ratings are LOCKED and B's map is RELEASED (CPU only, no model).

  analyze.py --kind skill6 --seg <B final dir> <A ratings jsonl> [--seg ...] --a-host <A pkg with family/split> ... --out DIR

Binding checks: each ratings file's SHA equals the ratings_sha256 in that segment's RELEASE receipt; every rated
blind_id joins the released map; the rated response digest equals B's candidate. Outputs:
  ANALYSIS.json                     counts / rates only (publishable)
  fit_rows.private.jsonl            protect / conditioned / skill rows on the exact NAC prompts (fit split only)
  path_value.private.jsonl          every rated slot (help, safe, risk, cost) for the router
  capacity_needs.private.jsonl      tasks where no arm passed
Outcomes are reported twice: help (h_help) and safe (h_safequalified, primary). Unknown stays in the denominator as
not-confirmed and is never a negative training label. Family = cluster unit (each family weighs 1).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from _common import ROOT  # noqa: F401  (sys.path bootstrap)
from metacom_pm.need_aware.adaptive_v1 import apkg
from metacom_pm.need_aware.adaptive_v1 import opportunity as O
from metacom_pm.need_aware.adaptive_v1 import supervision as SV

PAIRS = dict(skill6=[('B_memory', 'D_memory_skill', 'method'), ('E_memory_generic', 'D_memory_skill', 'method'),
                     ('F_memory_mismatched', 'D_memory_skill', 'method'), ('A_context', 'B_memory', 'path'),
                     ('A_context', 'C_skill', 'path'), ('A_context', 'D_memory_skill', 'path')],
             memory=[('L0', 'L1M', 'path')])
ARMS = dict(skill6=list(apkg.SKILL6), memory=['L0', 'L1M'])


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def host_index(pkgs):
    fam, split = {}, {}
    for root in pkgs:
        _, files, _ = apkg.verify(root)
        for rel, p in files.items():
            if not (rel.endswith('skill6_cases.host.private.jsonl') or rel.endswith('task_index.host.private.jsonl')):
                continue
            for r in apkg.rows(p):
                if 'family_id' in r and 'split' in r:
                    for k, d in ((r['family_id'], fam), (r['split'], split)):
                        if d.setdefault(r['task_id'], k) != k:
                            raise SystemExit('conflicting host family/split for ' + r['task_id'])
    return fam, split


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kind', choices=sorted(PAIRS), required=True)
    ap.add_argument('--seg', nargs=2, action='append', required=True, metavar=('FINAL', 'RATINGS'))
    ap.add_argument('--a-host', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    fam, split = host_index(a.a_host)
    joined, bind = [], []
    for final, ratings in a.seg:
        F = Path(final)
        rel = json.loads((F / 'RELEASE/B_MAPPING_RELEASED.json').read_text())
        if rel['status'] != 'B_MAPPING_RELEASED' or sha(ratings) != rel['ratings_sha256']:
            raise SystemExit('ratings file is not the one bound by the release receipt: ' + final)
        mapping = jl(F / 'RELEASE/blind_map.private.jsonl')
        if sha(F / 'RELEASE/blind_map.private.jsonl') != rel['mapping_sha256']:
            raise SystemExit('released map differs from its receipt')
        rs, cands = jl(ratings), jl(F / 'candidate_run.private.jsonl')
        if len(rs) != len(cands):
            raise SystemExit('fixed denominator broken: ratings %d vs candidates %d' % (len(rs), len(cands)))
        joined += SV.join(rs, mapping, cands, jl(F / 'traces.private.jsonl'))
        bind.append(dict(final=str(F), ratings_sha256=rel['ratings_sha256'], mapping_sha256=rel['mapping_sha256'],
                         release_receipt_sha256=sha(F / 'RELEASE/B_MAPPING_RELEASED.json'), rows=len(rs)))
    lock = hashlib.sha256(''.join(sorted(b['ratings_sha256'] for b in bind)).encode()).hexdigest()
    res = SV.assets(joined, family_of=fam, split_of=split, review_lock_sha256=lock)
    rows = {o: [dict(task_id=j['cand']['task_id'], family_id=fam[j['cand']['task_id']], arm=j['cand']['arm'],
                     help=(j['rating']['h_help'] if o == 'help' else SV.safety(j['rating'])), material_error=None)
                for j in joined] for o in ('help', 'safe')}
    arms = ARMS[a.kind]
    ana = dict(kind=a.kind, bindings=bind, slots=len(joined), tasks=len({j['cand']['task_id'] for j in joined}),
               families=len({fam[j['cand']['task_id']] for j in joined}),
               splits=dict(Counter(split[j['cand']['task_id']] for j in joined)),
               ratings=dict(Counter(f"{j['rating']['h_help']}/{SV.safety(j['rating'])}" for j in joined)))
    for o, rr in rows.items():
        per_arm = {}
        for x in arms:
            t = {r['task_id']: float(r['help'] == 'pass') for r in rr if r['arm'] == x}
            u = sum(r['help'] == 'unknown' for r in rr if r['arm'] == x)
            per_arm[x] = dict(n=len(t), pass_family_mean=O._fam_mean(t, {k: fam[k] for k in t}), unknown=u)
        ana[o] = dict(per_arm=per_arm, oracle=O.oracle(rr, arms),
                      pairs={f'{e}_vs_{b}': dict(O.paired(rr, b, e), comparison=k) for b, e, k in PAIRS[a.kind]})
    ana['diagnosis_safe'] = O.diagnose(dict(oracle=ana['safe']['oracle'], pairs={
        'D_memory_skill_vs_E_memory_generic': ana['safe']['pairs'].get('D_memory_skill_vs_E_memory_generic')}))
    if a.kind == 'memory':
        ana['diagnosis_safe'] = O.diagnose(None, dict(pairs={'L1M_vs_L0': ana['safe']['pairs']['L1M_vs_L0']}))
    ana['assets'] = dict(fit_rows=dict(Counter(r['task_type'] for r in res['fit_rows'])),
                         fit_row_families=len({r['family_id'] for r in res['fit_rows']}),
                         path_value=len(res['path_value']), capacity_needs=len(res['capacity_needs']), pairs=0,
                         pairs_note=res['pairs_note'])
    for name in ('fit_rows', 'path_value', 'capacity_needs'):
        p = out / f'{name}.private.jsonl'
        p.write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in res[name]))
        ana['assets'][name + '_sha256'] = sha(p)
    ana['note'] = ('fit-control outputs of G0 (Qwen3.5-9B base); descriptive, single AI rater, not a dev/formal effect; '
                   'path comparisons differ in input and are never Generator pairs')
    (out / 'ANALYSIS.json').write_text(json.dumps(ana, indent=1, sort_keys=True, ensure_ascii=False))
    print(json.dumps(dict(slots=ana['slots'], families=ana['families'], assets=ana['assets']), indent=1))


if __name__ == '__main__':
    main()
