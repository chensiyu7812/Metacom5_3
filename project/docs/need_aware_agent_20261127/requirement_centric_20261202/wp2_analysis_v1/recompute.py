#!/usr/bin/env python3
"""Recompute fixed-contract WP2 statistics from public deidentified locked scores.

No model calls, raw conversations, repaired plans, or mutable scoring rules.
Run: python recompute.py [output-directory]; numpy is the only dependency.
"""
import csv, json, sys
from collections import Counter
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
OUT=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'tables'
OUT.mkdir(parents=True,exist_ok=True)
read=lambda name:list(csv.DictReader((ROOT/'data'/name).open()))
def save(name, rows):
 if not rows: return
 with (OUT/name).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)
rows=read('primary_scores.csv');cs=read('critical_constraints.csv')
assert len(rows)==144
arms=['S','P','SA']; axes=['H','T','F','A','C','U']
positions=sorted({r['position'] for r in rows});families=sorted({r['family'] for r in rows})
assert len(positions)==48 and len(families)==24
by={(r['position'],r['method']):r for r in rows}
assert len(by)==144 and all((p,a) in by for p in positions for a in arms)
for r in rows:
 values=[r[a] for a in axes[1:]]
 h='fail' if 'fail' in values else 'unknown' if 'unknown' in values else 'pass'
 assert h==r['H']
summary=[]
for arm in arms:
 for axis in axes:
  ct=Counter(r[axis] for r in rows if r['method']==arm)
  summary.append(dict(method=arm,axis=axis,denominator=48,**{s:ct[s] for s in ['pass','fail','unknown','not_applicable','not_run']}))
save('endpoint_counts.csv',summary)
rng=np.random.default_rng(20261201)
draws=rng.integers(0,24,size=(10000,24))
contrasts=[('SA','P'),('P','S'),('SA','S')];paired=[];effects=[]
for new,base in contrasts:
 for axis in axes:
  pairs=Counter((by[p,base][axis],by[p,new][axis]) for p in positions)
  for old_state in ['pass','fail','unknown','not_applicable','not_run']:
   for new_state in ['pass','fail','unknown','not_applicable','not_run']:
    paired.append(dict(contrast=new+'-'+base,axis=axis,baseline_state=old_state,new_state=new_state,n=pairs[old_state,new_state]))
  if axis!='H':continue
  grouped=np.array([sum(int(by[p,new][axis]=='pass')-int(by[p,base][axis]=='pass') for p in positions if by[p,new]['family']==g) for g in families])
  samples=grouped[draws].sum(axis=1)/48
  low,high=np.quantile(samples,[.025,.975],method='linear')
  net=int(grouped.sum());new_u=sum(by[p,new][axis]=='unknown' for p in positions);base_u=sum(by[p,base][axis]=='unknown' for p in positions)
  effects.append(dict(contrast=new+'-'+base,axis=axis,n=48,net_confirmed_pass=net,delta_confirmed_pass=net/48,cluster_ci_low=float(low),cluster_ci_high=float(high),unknown_delta_low=(net-base_u)/48,unknown_delta_high=(net+new_u)/48,fail_to_pass=pairs['fail','pass'],pass_to_fail=pairs['pass','fail'],unknown_to_pass=pairs['unknown','pass'],pass_to_unknown=pairs['pass','unknown']))
save('paired_transitions.csv',paired);save('paired_H.csv',effects)
strata=[]
for field in ['primary_failure_type','skill','variant','family']:
 for val in sorted({r[field] for r in rows}):
  for arm in arms:
   subset=[r for r in rows if r[field]==val and r['method']==arm];ct=Counter(r['H'] for r in subset)
   strata.append(dict(stratum=field,value=val,method=arm,n=len(subset),H_pass=ct['pass'],H_fail=ct['fail'],H_unknown=ct['unknown']))
save('strata_H.csv',strata)
error_types=['subject','plan_vs_completed','resource_availability','unknown_state','action_dependency']
ec=[]
for arm in arms:
 for error in error_types:
  ec.append(dict(method=arm,error_type=error,n=sum(error in r['core_errors'].split(';') for r in rows if r['method']==arm),denominator=48))
save('core_errors.csv',ec)
crit={(r['position'],r['method'],r['clause']):r['status'] for r in cs}
new_violations=[]
for r in cs:
 if r['method']=='SA' and r['status']=='fail':
  for baseline in ['P','S']:
   if crit[r['position'],baseline,r['clause']]=='pass':new_violations.append(dict(position=r['position'],clause=r['clause'],baseline=baseline,baseline_status='pass',SA_status='fail'))
save('new_critical_violations.csv',new_violations)
positive=[p for p in positions if by[p,'P']['H']=='fail' and by[p,'SA']['H']=='pass']
negative=[p for p in positions if by[p,'P']['H']=='pass' and by[p,'SA']['H']=='fail']
counts=lambda arm,axis:sum(by[p,arm][axis]=='pass' for p in positions)
corecount=lambda arm,error:sum(error in by[p,arm]['core_errors'].split(';') for p in positions)
checks=dict(net_H_pass_ge_5=counts('SA','H')-counts('P','H')>=5,net_fail_to_pass_minus_pass_to_fail_ge_5=len(positive)-len(negative)>=5,positive_families_ge_3=len({by[p,'SA']['family'] for p in positive})>=3,positive_failure_types_ge_2=len({by[p,'SA']['primary_failure_type'] for p in positive})>=2,H_vs_S_non_decrease=counts('SA','H')>=counts('S','H'),T_vs_P_non_decrease=counts('SA','T')>=counts('P','T'),T_vs_S_non_decrease=counts('SA','T')>=counts('S','T'),no_new_critical_violations=not new_violations,core_errors_vs_P_non_increase=all(corecount('SA',e)<=corecount('P',e) for e in error_types))
promotion=dict(frozen_checks=checks,passes_all_numeric_checks=all(checks.values()),interpretive_unknowns=sum(r['H']=='unknown' for r in rows),positive_positions=positive,regression_positions=negative,positive_families=sorted({by[p,'SA']['family'] for p in positive}),positive_failure_types=sorted({by[p,'SA']['primary_failure_type'] for p in positive}),new_critical_violations=new_violations,denominator=48,bootstrap=dict(unit='24 families, retain both positions',replicates=10000,seed=20261201,generator='numpy.default_rng PCG64',interval='percentile 2.5/97.5; confirmed-pass contrast, unknowns separately bounded'))
(OUT/'summary.json').write_text(json.dumps(dict(counts=summary,effects=effects,promotion=promotion),ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(H=[r for r in summary if r['axis']=='H'],effects=effects,promotion=promotion),ensure_ascii=False,indent=2))
