#!/usr/bin/env python3
"""Publish aggregate/hash-only reports from the private learning delivery."""
import argparse,json,shutil
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,verify,seal,file_sha,digest


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--evo-card',type=Path,required=True);a=p.parse_args();root=a.root;out=a.out;out.mkdir(parents=True,exist_ok=True)
 def read(path):return json.loads((root/path).read_text())
 def publish(name,obj): (out/name).write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
 rows=readl(root/'for_b_mixed_final_v2/fit.private.jsonl');masks=readl(root/'for_b_mixed_final_v2/field_masks.private.jsonl');mask_by={m['fit_id']:m for m in masks};summary=read('for_b_mixed_final_v2/SUMMARY.json');native=read('native_audit_final_v2/NATIVE_CAPABILITIES.json')
 for cap,v in native['capabilities'].items():
  selected=[r for r in rows if cap in r['origin']['capabilities']]
  v['field_status_counts']=dict(Counter(x['status'] for r in selected for x in mask_by[r['fit_id']]['fields'].values()))
  v['sources_share_by_objective']={s:n/len(selected) for s,n in v['sources'].items()}
  v['consumer_status']='AUXILIARY_OR_NATIVE_TASK; see ROLE_TASK_CONTRACT, no joint online acceptance'
 summary['supervision_origin_counts']=dict(Counter(r['origin'].get('target_origin',r['origin'].get('contract',r['origin'].get('origin_type','unspecified'))) for r in rows))
 summary['training_fit_sha256']=file_sha(root/'for_b_mixed_final_v2/fit.private.jsonl');summary['canonical_package']='for_b_mixed_final_v2';summary['prior_drafts_superseded']=['for_b_mixed_r1','for_b_mixed_r2','for_b_mixed_r3','for_b_mixed_r4','for_b_mixed_final']
 publish('TRAINING_SUMMARY.json',summary);publish('CAPABILITY_SUPPLY.json',native)
 sources=read('source_scan_r1/SOURCE_SCAN.json');new=readl(root/'additional_cases_r3.private.jsonl')
 for src,item in sources['sources'].items():
  s='ESCA/ESConv' if src=='ESCA' else src
  actual=[r for r in rows if r['origin'].get('source_dataset')==s]
  reviewed=[c for c in new if c['source']['dataset']==s]
  item['actual_canonical_targets']=len(actual);item['canonical_source_families']=len({r['family_id'] for r in actual})
  item['new_AI_prefix_reviews']=sum(c['variant_kind']=='native' for c in reviewed)
  item['new_controlled_contexts']=sum(c['variant_kind']=='controlled' for c in reviewed)
  item['reviewer_humans']=0
  item['new_review_state_unknowns']=sum(s['kind']=='unknown' for c in reviewed for s in c['supervision'].get('states',[]))
  item['supervision_origin_counts']=dict(Counter(r['origin'].get('target_origin',r['origin'].get('contract',r['origin'].get('origin_type','unspecified'))) for r in actual))
  item['source_semantic_reject_count']=None
  item['reject_count_note']='No whole-source semantic pass/reject adjudication; physical admission/exclusion and native unknown labels reported separately, unreviewed is not rejected'
 evo=json.loads(a.evo_card.read_text());sources['sources']['EvoEmo'].update(raw_source_metadata=evo['public_repository'],reported_paper_counts=evo['formal_paper']['reported_counts'],metadata_sha256=file_sha(a.evo_card),raw_evaluation_content_opened=False,reason='Recovered pinned v1.0.0 identity: 18 users, 401 sessions, 1427 QA,125 summary,34 generation. Old cross-fitting/exposure is not a current NAC fit release; preserve formal/outcome-used material. No new independent corpus from EvoEmo aliases.')
 sources['sources']['PersonaMem-v2'].update(recovered_qualified_mcq=96,recovered_synthetic_personas=96,actual_main_training_rows=0,native_context=native['qualified_long_context'],remaining_blocker='96 original templates repaired in separate candidate, all full histories exceed 12000; B context policy needed. 17 forget and8 third-party are MCQ-only.')
 sources['sources']['IF-RLVR']=dict(raw_records=95373,qualified_native_objects=128,canonical_targets=128,operation_families=3,constraint_ids=4,origin='deterministic native operations; no model-written gold',protected_exact_query_hits=0)
 sources['sources']['PrefEval-Gpref']=dict(raw_official_train=820,conservative_families=810,protected_or_ambiguous=252,duplicate_records=6,dev_families=113,explicit_fit_conflicts_excluded=4,qualified_fit=445,canonical_targets=445,nonterminal_punctuation_risk_flag=399,targets='unchanged released synthetic responses; not complete natural-help semantic certification')
 sources['native_supply']=read('for_b_native_supply_r1/SUMMARY.json');sources['lineage_audit']=summary['audit'];sources['version']='nac-all-source-scan-v2-final'
 publish('SOURCE_SUPPLY.json',sources)
 for src,dst in [('shortcuts_final/SHORTCUTS.json','SHORTCUTS.json'),('dev_rerun_r1/REPRODUCTION.json','DEV_REPRODUCTION.json'),('dev_interface_r3/CONTRACT.json','EVALUATION_CONTRACT.json'),('native_probe_r2/SUMMARY.json','NATIVE_CONSUMPTION.json'),('native_audit_final_v2/SAMPLING_PROPOSAL.json','SAMPLING_PROPOSAL.json'),('MIXED_FINAL_V2_NATIVE_PLAN.json','B_NATIVE_PLAN.json')]:publish(dst,read(src))
 packages=['for_b_mixed_final_v2','for_b_native_supply_r1','history_recovery_r1','condition_groups_r2','dev_interface_r3']
 manifest={}
 for package in packages:
  m=verify(root/package);manifest[package]=dict(manifest_sha256=file_sha(root/package/'manifest.json'),local_path=str(root/package),files={f:{k:v[k] for k in ['sha256','bytes','rows','audience']} for f,v in m['files'].items()})
 # Native audit and acceptance are new explicit audience exports, never access through A_only.
 selected={}
 for r in rows:
  key=(r['origin'].get('task',r['task_type']),r['origin'].get('source_dataset'))
  if key not in selected:selected[key]=r
 samples=list(selected.values());accept=root/'for_b_acceptance_r2';accept.mkdir(exist_ok=False)
 put(accept/'fit.private.jsonl',samples,lines=True);put(accept/'field_masks.private.jsonl',[mask_by[r['fit_id']] for r in samples],lines=True)
 probes=readl(root/'native_probe_r2/native_probe.private.jsonl')[:8];put(accept/'native_probe.private.jsonl',probes,lines=True)
 put(accept/'ACCEPTANCE_REQUEST.json',dict(status='AWAITING_B_INDEPENDENT_SEMANTIC_REVIEW',auxiliary_objects=len(samples),native_interface_probes=len(probes),requested_checks=['Source field meaning and target sufficiency','Field omission means no loss, unknown is categorical not negative','Host-owned IDs supplied before reference','T5 distinction among dependency/prerequisite/satisfaction/acceptability','Native full-target sparsity not certified by parser success','Same frozen B prompt, native IDs, parser and actual consumer','Approve or reject each task scope, then version and jointly freeze contract'],human_reviewer_claim=False))
 m=seal(accept,metadata=dict(b_acceptance='PENDING'),audiences={f.name:'B_training_interface_acceptance' for f in accept.iterdir()});manifest[accept.name]=dict(manifest_sha256=file_sha(accept/'manifest.json'),local_path=str(accept),files=m['files'])
 for package in ['native_audit_final_v2','native_probe_r2']:
  paths=[f for f in (root/package).iterdir() if f.is_file()];audience='B_training_interface_probe' if package.startswith('native_probe') else 'B_training_auxiliary_scope_only'
  manifest[package]=dict(local_path=str(root/package),files={f.name:dict(sha256=file_sha(f),bytes=f.stat().st_size,audience=audience) for f in paths})
 publish('ARTIFACT_MANIFEST_PUBLIC.json',manifest)
 put(root/'CURRENT_DELIVERY_V2.json',dict(canonical_training_package='for_b_mixed_final_v2',training_fit_sha256=summary['training_fit_sha256'],status='A_CPU_DELIVERED_B_ROLE_FREEZE_AND_INDEPENDENT_ACCEPTANCE_PENDING',native_supply='for_b_native_supply_r1',dev_interface='dev_interface_r3',acceptance='for_b_acceptance_r2',supersedes=summary['prior_drafts_superseded'],training_authorized=False))
 print(json.dumps(dict(rows=len(rows),families=summary['families'],acceptance_objects=len(samples),public_reports=len(list(out.iterdir())))))
if __name__=='__main__':main()
