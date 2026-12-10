#!/usr/bin/env python3
"""Explicitly post-unblind DS weight sensitivity; never replaces frozen results."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl, put, seal
from metacom_pm.need_aware.adaptive_v1_data.contrasts import linear_contrast

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--a',type=Path,required=True);p.add_argument('--joined',type=Path,required=True)
p.add_argument('--out',type=Path,required=True);a=p.parse_args()
ns=readl(a.a/'skill6_cases_m1o/norm.private.jsonl')
alias={r['source_family_id']:r['family_id'] for r in readl(a.a/'dev_eval_population_m1aa/population.private.jsonl')}
by=defaultdict(dict)
for r in readl(a.joined):
    if r['population'].startswith('DS'):
        by[r['task_id']][r['population'][3:]+':'+r['released_identity']['arm']]=r
coefs={'G-adapt-G-task context':{'G-adapt:A_context':1,'G-task:A_context':-1},
       **{g+' matched skill increment':{g+':D_memory_skill':1,g+':B_memory':-1}
          for g in ['G0','G-SFT','G-task','G-adapt']}}
result=dict(status='POST_UNBLIND_DESCRIPTIVE_WEIGHT_SENSITIVITY_NOT_REPLACEMENT',
    reason='DS has one ordinary-chat family. Existing equal-stratum default gives that family weight 0.2; bootstrap within a one-family stratum cannot estimate that stratum population variability.',contrasts={})
for name,coef in coefs.items():
    rows=[dict(task_id=n['task_id'],family_id=alias.get(n['family_id'],n['family_id']),source='ESConv',
        stratum='all_families',population='DS-unweighted-sensitivity',
        values={k:{'pass':1,'fail':0,'unknown':None}[by[n['task_id']][k]['h_safequalified']] for k in coef}) for n in ns]
    result['contrasts'][name]=linear_contrast(rows,coef,population='DS-unweighted-sensitivity',weights={'all_families':1})
a.out.mkdir(parents=True,exist_ok=False);put(a.out/'SUMMARY.json',result);seal(a.out,metadata={'scope':result['status']})
print(json.dumps(dict(status=result['status'],contrasts=len(coefs))))
