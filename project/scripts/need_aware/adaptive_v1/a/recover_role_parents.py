#!/usr/bin/env python3
"""Recover sealed parent cases and a total use ledger; preserve the3248-row seal."""
import argparse,json
from pathlib import Path
from collections import Counter,defaultdict
from copy import deepcopy
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,verify,digest,file_sha,seal
from metacom_pm.need_aware.adaptive_v1_data.role_closure import carriers,package

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--naa',type=Path,required=True);p.add_argument('--protected',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 old=a.naa/'20261211/nac_integration_learning_a';main=old/'for_b_mixed_final_v2';verify(main)
 original=readl(main/'fit.private.jsonl');assert len(original)==3248
 parents=readl(a.naa/'20261211/nac_v12_a/v02_r2/cases.private.jsonl')+readl(old/'additional_cases_r3.private.jsonl')
 byhash={digest(c):c for c in parents};protected=set(json.loads(a.protected.read_text()));linked=defaultdict(list);ledger=[];aux=[]
 for i,r in enumerate(original):
  o=r['origin'];h=(o.get('parent') or {}).get('case_sha256');parent=byhash.get(h)
  if h and not parent:raise ValueError('exact parent missing')
  if parent:linked[h].append(r['fit_id'])
  category='shared_auxiliary';reason='Preserve the previously qualified auxiliary objective and full exact source row.'
  if r['task_type'] in ('response','protect','skill','conditioned'):category='generator_replay_protect';reason='Retain original response/skill/protect qualification; not role supervision.'
  elif o.get('task')=='native_feedback.candidate_ratings':category='preference_consumer_required';reason='Native scores require same-input ranking consumer; no positive NLL.'
  elif parent:
   if o.get('task','').startswith(('plan.','revision.')):category='diagnostic_evaluation';reason='Legacy D/C/Y coannotation or relation-scope ambiguity requires independent review before role promotion.'
   else:category='runtime_role_candidate';reason='Exact case parent recovered; only B-compiled and independently checked partial fields may train.'
  if r['family_id'] in protected:category='diagnostic_evaluation';reason='Family in new B held-out27; exclude from all new training selections without changing old seal.'
  row=dict(fit_id=r['fit_id'],family_id=r['family_id'],category=category,reason=reason,
    original_file_sha256=file_sha(main/'fit.private.jsonl') if i==0 else None,
    original_row_index=i,original_row_sha256=digest(r),parent_case_id=parent['case_id'] if parent else None,
    parent_case_sha256=h,source_object_id=parent['case_id'] if parent else 'legacy:'+r['fit_id'])
  ledger.append(row)
  if not parent:aux.append(dict(object_id='legacy:'+r['fit_id'],family_id=r['family_id'],kind='complete_inherited_object',
    original_row=r,original_row_sha256=digest(r),semantic_reinterpretation=False,category=category))
 cases=[]
 for h,fids in linked.items():
  c=deepcopy(byhash[h]);c['original_parent_sha256']=h;c['original_fit_ids']=fids
  ds=c['source']['dataset'];c['situation']='imported_human' if ds.startswith('ESConv') or ds.startswith('ESCA') else 'external' if ds in ('thoughttrace','prism') else 'unknown'
  c['origin_identity']='controlled' if c['variant_kind']=='controlled' else 'human_roleplay' if c['situation']=='imported_human' else 'native_source'
  for i,e in enumerate(c['evidence']):e.update(order=i,order_basis='visible_prefix_order',source_id=c['source']['source_id']+':'+e['evidence_id'])
  cases.append(c)
 active=[c for c in cases if c['family_id'] not in protected]
 rows,disp=carriers(active)
 # Old plans and their exact legacy D/C/Y are retained in parent supervision,
 # never auto-promoted through the old circular labels.
 a.out.mkdir(exist_ok=False)
 report=package(a.out/'for_b_parent_sources',active,rows,disp)
 for name,data in [('original_use_ledger.private.jsonl',ledger),('parent_cases.private.jsonl',cases),('auxiliary_objects.private.jsonl',aux)]:put(a.out/name,data,lines=True)
 summary=dict(original_rows=3248,exact_parent_rows=sum(bool(x['parent_case_sha256']) for x in ledger),
  recovered_parent_cases=len(cases),complete_inherited_objects=len(aux),categories=dict(Counter(x['category'] for x in ledger)),
  new_B_holdout_excluded_rows=sum(r['family_id'] in protected for r in original),
  role_source_report=report,old_fit_sha256=file_sha(main/'fit.private.jsonl'),old_manifest_sha256=file_sha(main/'manifest.json'),
  old_seal_unchanged=True,unqualified_sources_not_promoted=['MSC','Personal Facts'],model_calls=0,
  classification_note='Runtime-role candidate is a conversion proposal, not semantic or B acceptance. Final admission is a separate receipt.')
 put(a.out/'USE_LEDGER_SUMMARY.json',summary);seal(a.out,metadata=summary)
 print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
