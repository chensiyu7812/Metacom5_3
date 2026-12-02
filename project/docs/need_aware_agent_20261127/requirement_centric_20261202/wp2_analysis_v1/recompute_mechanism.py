#!/usr/bin/env python3
"""Summarize post-lock diagnoses without changing any primary rating."""
import csv,json,sys
from pathlib import Path
from collections import Counter
P=Path(__file__).resolve().parent;O=Path(sys.argv[1]) if len(sys.argv)>1 else P/'tables';O.mkdir(parents=True,exist_ok=True)
read=lambda f:list(csv.DictReader((P/'data'/f).open()))
valid=[json.loads(x) for x in (P/'data/valid_SA_diagnosis.jsonl').read_text().splitlines()]
invalid=read('invalid_SA_diagnosis.csv');trunc=read('P_truncated_diagnosis.csv');refs=read('unknown_fact_references.csv')
scores=read('primary_scores.csv');logical=read('logical_calls.csv');by={(r['position'],r['method']):r for r in scores}
assert len(valid)==28 and len(invalid)==20 and len(trunc)==16
assert {r['position'] for r in valid}.isdisjoint({r['position'] for r in invalid})
assert len({r['position'] for r in valid+invalid})==48
def effect(a,b):
 if a==b:return 'no_change'
 if 'unknown' in [a,b]:return 'uncertain'
 return 'repair' if a=='pass' else 'regression'
subsets=[]
sets={'SA_valid':[r['position'] for r in valid],'SA_invalid_fallback':[r['position'] for r in invalid],'P_truncated':[r['position'] for r in trunc]}
sets['P_not_truncated']=sorted({r['position'] for r in scores}-set(sets['P_truncated']))
for name,ps in sets.items():
 for m in ['S','P','SA']:
  ct=Counter(by[p,m]['H'] for p in ps)
  subsets.append(dict(subset=name,method=m,n=len(ps),H_pass=ct['pass'],H_fail=ct['fail'],H_unknown=ct['unknown']))
for r in valid:
 for m in ['S','P','SA']:assert r['H_'+m]==by[r['position'],m]['H']
 for m in ['S','P']:assert r['effect_vs_'+m]==effect(r['H_SA'],r['H_'+m])
for r in invalid+trunc:
 for m in ['S','P','SA']:assert r['H_'+m]==by[r['position'],m]['H']
unknown=[r for r in invalid if r['parser_first_reason']=='unknown_fact'];assert len(unknown)==9
assert {r['position'] for r in refs}=={r['position'] for r in unknown}
assert all(r['field']=='needs' and r['looks_like_F_id']=='False' for r in refs)
semantic={k:dict(Counter(r[k] for r in valid)) for k in ['fact_status','subject','action_dependencies','overall_binding']}
summary=dict(scope='post-hoc explanatory subsets; primary denominator remains 48',subsets=subsets,valid_semantics=semantic,valid_semantics_by_H={k:dict(Counter(r['H_SA'] for r in valid if r['overall_binding']==k)) for k in sorted(semantic['overall_binding'])},valid_transitions={m:dict(Counter(r['effect_vs_'+m] for r in valid)) for m in ['S','P']},invalid_transitions={m:dict(Counter(effect(r['H_SA'],r['H_'+m]) for r in invalid)) for m in ['S','P']},invalid_first_reason=dict(Counter(r['parser_first_reason'] for r in invalid)),invalid_length_stops=sum(r['length_stop']=='True' for r in invalid),unknown_fact_positions=9,unknown_fact_missing_references=len(refs),all_missing_references_are_natural_language_needs=True,unknown_fact_core_coherent=sum(r['core_direction']=='core_coherent' for r in unknown),P_trunc_interpretations=dict(Counter(r['interpretation'] for r in trunc)),correct_binding_final_fail=[r['position'] for r in valid if r['correct_binding_but_final_error']])
(O/'mechanism_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
with (O/'mechanism_subsets.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(subsets[0]),lineterminator="\n");w.writeheader();w.writerows(subsets)
print(json.dumps(summary,ensure_ascii=False,indent=2))
