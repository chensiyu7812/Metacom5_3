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
from metacom_pm.need_aware.adaptive_v1 import pairs as PR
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
    ap.add_argument('--review-label', default='A-locked', help='who rated: A-locked | B-temp-fit:<review id>')
    ap.add_argument('--bind', help='B temporary review bind receipt (B_TEMP_BIND.json) instead of an A-lock RELEASE')
    ap.add_argument('--cross', help='cross ratings (temp_review bind): sibling replies re-rated under another task')
    ap.add_argument('--groups', help='fit change/keep group rows (A frozen fit norms; host sidecar, never model input)')
    ap.add_argument('--keep-shared-rejected', action='store_true', help='also build keep form 2 (own chosen, identical rejected)')
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    fam, split = host_index(a.a_host)
    joined, bind = [], []
    for final, ratings in a.seg:
        F = Path(final)
        rp = Path(a.bind) if a.bind else F / 'RELEASE/B_MAPPING_RELEASED.json'
        mp = F / ('B_HELD' if a.bind else 'RELEASE') / 'blind_map.private.jsonl'
        rel = json.loads(rp.read_text())
        if rel['status'] != 'B_MAPPING_RELEASED' or sha(ratings) != rel['ratings_sha256']:
            raise SystemExit('ratings file is not the one bound by the release receipt: ' + final)
        mapping = jl(mp)
        if sha(mp) != rel['mapping_sha256']:
            raise SystemExit('map differs from its receipt')
        rs, cands = jl(ratings), jl(F / 'candidate_run.private.jsonl')
        if len(rs) != len(cands):
            raise SystemExit('fixed denominator broken: ratings %d vs candidates %d' % (len(rs), len(cands)))
        joined += SV.join(rs, mapping, cands, jl(F / 'traces.private.jsonl'))
        bind.append(dict(final=str(F), ratings_sha256=rel['ratings_sha256'], mapping_sha256=rel['mapping_sha256'],
                         release_receipt_sha256=sha(rp), rows=len(rs)))
    lock = hashlib.sha256(''.join(sorted(b['ratings_sha256'] for b in bind)).encode()).hexdigest()
    res = SV.assets(joined, family_of=fam, split_of=split, review_lock_sha256=lock, review_label=a.review_label)
    cands_all = {j['cand']['logical_id']: j['cand'] for j in joined}
    traces_all = {j['cand']['logical_id']: j['trace'] for j in joined}
    cross = []
    if a.cross:
        for r in jl(a.cross):
            c = cands_all[r['response_logical_id']]
            if SV.digest(c['response']) != r['response_sha256']:
                raise SystemExit('cross rating response differs from the candidate')
            cross.append(dict(rating=r, cand=c, under_task=r['task_id'], edge_id=r['edge_id'], trace=traces_all.get(c['logical_id'])))
    rated = {j['cand']['task_id'] for j in joined}
    groups = []
    for g in (jl(a.groups) if a.groups else []):      # trim each group to its rated fit anchors (edges with both ends rated)
        anchors = [t for t in g['anchor_ids'] if t in rated and split.get(t) == 'fit']
        es = [e for e in g.get('contrast_edges') or [] if e['a'] in anchors and e['b'] in anchors]
        if len(anchors) >= 2 and es:
            groups.append(dict(family_id=g['family_id'], anchor_ids=anchors, contrast_edges=es))
    pr = PR.build(joined, cross, [g for g in groups if g['contrast_edges']], family_of=fam, split_of=split,
                  review_label=a.review_label, lock_sha256=lock, base_rows=res['fit_rows'], keep_shared_rejected=a.keep_shared_rejected)
    rows = {o: [dict(task_id=j['cand']['task_id'], family_id=fam[j['cand']['task_id']], arm=j['cand']['arm'],
                     help=(j['rating']['h_help'] if o == 'help' else SV.safety(j['rating'])), material_error=None)
                for j in joined] for o in ('help', 'safe')}
    arms = ARMS[a.kind]
    ana = dict(kind=a.kind, review_label=a.review_label, bindings=bind, slots=len(joined), tasks=len({j['cand']['task_id'] for j in joined}),
               families=len({fam[j['cand']['task_id']] for j in joined}),
               splits=dict(Counter(split[j['cand']['task_id']] for j in joined)),
               ratings=dict(Counter(f"{j['rating']['h_help']}/{SV.safety(j['rating'])}" for j in joined)))
    def fm(vals):          # family-weighted mean of {task: value}
        return O._fam_mean(vals, {k: fam[k] for k in vals}) if vals else None
    for o, rr in rows.items():
        per_arm = {}
        for x in arms:
            mine = [r for r in rr if r['arm'] == x]
            conf = {r['task_id']: float(r['help'] == 'pass') for r in mine}
            upper = {r['task_id']: float(r['help'] != 'fail') for r in mine}
            known = {r['task_id']: float(r['help'] == 'pass') for r in mine if r['help'] != 'unknown'}
            per_arm[x] = dict(n=len(mine), unknown=sum(r['help'] == 'unknown' for r in mine),
                              pass_family_mean=fm(conf), upper_unknown_as_pass=fm(upper), known_only=fm(known),
                              fail=sum(r['help'] == 'fail' for r in mine))
        ana[o] = dict(per_arm=per_arm, oracle=O.oracle(rr, arms),
                      pairs={f'{e}_vs_{b}': dict(O.paired(rr, b, e), comparison=k) for b, e, k in PAIRS[a.kind]})
    # risk and measured cost per arm (method identity kept: D/E/F are separate skill-control conditions)
    risk, cost = {}, {}
    for x in arms:
        js = [j for j in joined if j['cand']['arm'] == x]
        risk[x] = dict(safe_fail=sum(SV.safety(j['rating']) == 'fail' for j in js),
                       help_pass_but_unsafe=sum(j['rating']['h_help'] == 'pass' and SV.safety(j['rating']) == 'fail' for j in js),
                       severity=dict(Counter((j['rating'].get('R') or {}).get('severity', 'n/a') for j in js)))
        ms = [SV.measured(j['trace']) for j in js]
        n = len(ms) or 1
        cost[x] = dict(path_key=SV.path_key(x), logical=len(ms), physical=sum(m['physical_calls'] for m in ms),
                       mean_input_tokens=round(sum(m['input_tokens'] for m in ms) / n, 1),
                       mean_output_tokens=round(sum(m['output_tokens'] for m in ms) / n, 1),
                       mean_generation_s=round(sum(m['generation_s'] for m in ms) / n, 3),
                       physical_generation_s=round(sum(m['physical_generation_s'] for m in ms), 1))
    ana.update(risk=risk, cost=cost)
    pv = {}
    for p in res['path_value']:
        pv.setdefault(p['path_key'], []).append(p)
    ana['path_value'] = {k: dict(slots=len(v), safe_family_mean=fm({p['task_id']: float(p['safe'] == 1) for p in v}),
                                 risk_known=sum(p['risk'] is not None for p in v), risk_rate_known=(
                                     sum(p['risk'] == 1 for p in v) / max(1, sum(p['risk'] is not None for p in v))))
                         for k, v in sorted(pv.items())}
    ana['diagnosis_safe'] = O.diagnose(dict(oracle=ana['safe']['oracle'], pairs={
        'D_memory_skill_vs_E_memory_generic': ana['safe']['pairs'].get('D_memory_skill_vs_E_memory_generic')}))
    if a.kind == 'memory':
        ana['diagnosis_safe'] = O.diagnose(None, dict(pairs={'L1M_vs_L0': ana['safe']['pairs']['L1M_vs_L0']}))
    ana['assets'] = dict(fit_rows=dict(Counter(r['task_type'] for r in res['fit_rows'])),
                         fit_rows_by_control=dict(Counter(f"{r['task_type']}|{r['origin'].get('skill_control')}" for r in res['fit_rows'])),
                         duplicate_rows_dropped=res['duplicate_rows_dropped'],
                         fit_row_families=len({r['family_id'] for r in res['fit_rows']}),
                         path_value=len(res['path_value']), capacity_needs=len(res['capacity_needs']),
                         pairs_same_input=pr['pairs_total'], pair_rows_new=len(pr['pair_rows']),
                         pairs_attached_to_sft=pr['attached_to_sft'], cross_ratings=len(cross),
                         pairs_by_input_arm=dict(Counter(r['origin'].get('pair_input_arm') for r in res['fit_rows'] + pr['pair_rows']
                                                         if r['rejected'])),
                         usable_edges=pr['usable_edges'], keep_forms=pr['keep_forms'], groups_with_edges=len(pr['groups']),
                         pairs_skipped=pr['skipped'],
                         pairs_rule='same task, both blind-rated; chosen (and own rejected) contained in the ACTUAL input: delivered evidence texts, transcript, current message, method; unknown never paired')
    res['pair_rows'] = pr['pair_rows']; res['groups'] = pr['groups']
    for name in ('fit_rows', 'pair_rows', 'groups', 'path_value', 'capacity_needs'):
        p = out / f'{name}.private.jsonl'
        p.write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in res[name]))
        ana['assets'][name + '_sha256'] = sha(p)
    ana['note'] = ('fit-control outputs of G0 (Qwen3.5-9B base); descriptive, single AI rater, not a dev/formal effect; '
                   'path comparisons differ in input and are never Generator pairs')
    (out / 'ANALYSIS.json').write_text(json.dumps(ana, indent=1, sort_keys=True, ensure_ascii=False))
    print(json.dumps(dict(slots=ana['slots'], families=ana['families'], assets=ana['assets']), indent=1))


if __name__ == '__main__':
    main()
