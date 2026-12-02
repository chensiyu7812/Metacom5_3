#!/usr/bin/env python3
"""Bounded analysis checks: complete denominator, independent tabulation, reuse and reproducibility."""
from pathlib import Path
import csv,json,hashlib,tempfile,subprocess,sys,re
from collections import Counter
P=Path(__file__).resolve().parent
J=lambda p:json.loads(p.read_text())
read=lambda f:list(csv.DictReader((P/'data'/f).open()))
scores=read('primary_scores.csv');calls=read('logical_calls.csv');physical=read('physical_calls.csv');C=read('critical_constraints.csv')
assert len(scores)==144 and len(calls)==240 and len(physical)==220
by={(r['position'],r['method']):r for r in scores};assert len(by)==144
positions={r['position'] for r in scores};assert len(positions)==48 and len({r['family'] for r in scores})==24
checks={}
for row in scores:
 states=[row[k] for k in 'TFACU'];expected='fail' if 'fail' in states else 'unknown' if 'unknown' in states else 'pass';assert row['H']==expected
 clauses=[r['status'] for r in C if r['position']==row['position'] and r['method']==row['method']];assert clauses
 expectedC='fail' if 'fail' in clauses else 'unknown' if 'unknown' in clauses else 'pass';assert row['C']==expectedC
checks['H_and_all_C_clause_conjunctions']=True
summary=J(P/'tables/summary.json')
for r in summary['counts']:
 expected=Counter(x[r['axis']] for x in scores if x['method']==r['method'])
 assert all(r[k]==expected[k] for k in ['pass','fail','unknown','not_applicable','not_run'])
for effect in summary['effects']:
 new,base=effect['contrast'].split('-');transitions=Counter((by[pos,base]['H'],by[pos,new]['H']) for pos in positions)
 assert effect['fail_to_pass']==transitions['fail','pass'] and effect['pass_to_fail']==transitions['pass','fail']
 assert effect['net_confirmed_pass']==sum(by[pos,new]['H']=='pass' for pos in positions)-sum(by[pos,base]['H']=='pass' for pos in positions)
checks['independent_standard_library_counts_and_pairs']=True
lookup={r['logical_id']:r for r in calls};reuse=[r for r in calls if r['reused_from']];assert len(reuse)==20
for r in reuse:
 source=lookup[r['reused_from']];assert source['method']=='S' and r['method']=='SA' and source['output_sha256']==r['output_sha256']
 assert all(by[r['position_id'],'S'][k]==by[r['position_id'],'SA'][k] for k in ['H','T','F','A','C','U','core_errors'])
assert all(r['status']=='completed' for r in calls)
assert sum(r['stage']=='final' for r in calls)==144
assert sum(r['method']=='P' and r['stage']=='plan' and r['length_stop']=='True' for r in calls)==16
assert sum(r['method']=='SA' and r['stage']=='plan' and r['length_stop']=='True' for r in calls)==4
assert sum(r['stage']=='final' and r['length_stop']=='True' for r in calls)==0
checks['all_20_reused_rows_identical_scores_and_output_hashes']=True
checks['all_failures_truncation_and_complete_denominators_retained']=True
cost=J(P/'data/resource_provenance.json')
assert sum(int(r['input_tokens']) for r in physical)==cost['corrected_totals']['input_tokens']
assert sum(int(r['output_tokens']) for r in physical)==cost['corrected_totals']['output_tokens']
assert abs(sum(int(r['generation_ns']) for r in physical)/1e9-cost['corrected_totals']['generation_s'])<.001
checks['physical_ledger_totals_match_corrected_receipt']=True
with tempfile.TemporaryDirectory(prefix='rcwp2_recompute_') as tmp:
 for script in ['recompute.py','recompute_cost.py','recompute_mechanism.py']:
  subprocess.run([sys.executable,str(P/script),tmp],check=True,stdout=subprocess.DEVNULL)
 produced={f.name for f in Path(tmp).iterdir()};committed={f.name for f in (P/'tables').iterdir()}
 assert produced==committed,(produced,committed)
 for f in Path(tmp).iterdir():assert f.read_bytes()==(P/'tables'/f.name).read_bytes(),f.name
checks['all_statistical_mechanism_and_cost_tables_byte_reproduce']=True
missing=[]
for doc in P.glob('*.md'):
 for link in re.findall(r'\]\(([^)]+)\)',doc.read_text()):
  if '://' in link or link.startswith('#'):continue
  target=link.split('#')[0]
  if target and not (doc.parent/target).exists():missing.append((doc.name,target))
assert not missing,missing
checks['local_document_links_resolve']=True
checks['no_independent_human_review_claimed']=J(P/'PRIMARY_LOCK.json')['reviewer_kind']=='AI assisted; zero independent human reviews'
result=dict(protocol='naa-rcwp2-analysis-validation-v1',checks=checks,all_pass=all(checks.values()),primary_score_lock_sha256=J(P/'PRIMARY_LOCK.json')['ratings_sha256'],final_responses=144,logical_records=240,physical_calls=220,semantic_diagnosis_counts=dict(valid_SA=28,invalid_SA=20,truncated_P=16),scope='CPU analysis verification only; no model inference, no repaired plans, no primary rescoring')
(P/'VALIDATION.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False,indent=2))
