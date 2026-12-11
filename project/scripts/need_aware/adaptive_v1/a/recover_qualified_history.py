#!/usr/bin/env python3
"""Rebind already accepted IF/PersonaMem/Gpref fit objects without altering targets."""
import argparse,json
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,file_sha,digest,seal


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--naa',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--verifiable-manifest',type=Path,required=True);a=p.parse_args()
 v=a.naa/'20261206/verifiable_training_v1/results';g=a.naa/'20261206/gpref_v1/build_final'
 manifest=json.loads(a.verifiable_manifest.read_text());checks=[]
 # Byte verification only, including sealed sidecars; evaluation text is never parsed.
 for r in manifest['items']:
  path=Path(r['local_path']);assert file_sha(path)==r['sha256'],path
  checks.append(dict(path=str(path),sha256=r['sha256']))
 for r in json.loads((g/'ARTIFACT_MANIFEST.json').read_text())['artifacts']:
  path=Path(r['path']);assert file_sha(path)==r['sha256'],path
  checks.append(dict(path=str(path),sha256=r['sha256']))
 rows=[];reserve=[];masks=[]
 def emit(fid,family,owner,task,messages,target,source,caps,origin,typ='semantic',long=False):
  r=dict(fit_id=fid,family_id=family,group_id=family,task_id=task,task_type=typ,split='fit',messages=messages,chosen=target,rejected=[],pair_mask=False,reference_evidence_ids=[],quality_review_id='accepted-20261206-native-scope',train_only_authorization='qualified fit target only; no new model authority',origin=dict(owner_id=owner,dataset=source,capabilities=caps,**origin))
  (reserve if long else rows).append(r)
  masks.append(dict(fit_id=fid,fields={'complete_native_target':dict(status='annotated',loss=True)},supervised_fields=['complete_native_target'],scope='native task only; no missing semantic field is inferred',input_sha256=digest(messages),target_sha256=digest(target)))
 for r in readl(v/'IF_SUPERVISION.private.jsonl'):
  emit('nac-if-'+str(r['source_row']),r['source_family'],r['source_family'],'if-train-'+str(r['source_row']),r['messages'],r['target'],'IF-RLVR',['T8'],dict(source_row=r['source_row'],instruction_id=r['instruction_id'],target_origin=r['target_origin'],source_file_sha256=file_sha(v/'IF_SUPERVISION.private.jsonl'),native_deterministic=True),typ='protect')
 pm_runtime={r['task_id']:r for r in readl(v/'PM_RUNTIME.private.jsonl')};pm=readl(v/'PM_SUPERVISION.private.jsonl')
 for r in pm:
  emit('nac-pm-'+digest(r['task_id'])[:24],r['family_id'],r['owner_id'],r['task_id'],pm_runtime[r['task_id']]['messages'],r['target'],'PersonaMem-v2',['T4'],dict(source_row=r['source_row'],categories=r['categories'],target_origin='synthetic_persona_native_mcq',source_file_sha256=file_sha(v/'PM_SUPERVISION.private.jsonl'),training_status='FULL_HISTORY_CONTEXT_BUDGET_REQUIRES_B_DECISION'),long=True)
 allocated={r['family'] for r in readl(g/'FAMILY_ALLOCATION_FROZEN.jsonl') if r['disposition']=='fit'}
 protected=set((g/'FORBIDDEN_FAMILIES.txt').read_text().splitlines())
 for r in readl(g/'Gpref.fit.private.jsonl'):
  assert r['source_family'] in allocated and r['source_family'] not in protected and r['split']=='fit'
  emit('nac-gpref-'+r['example_id'],r['source_family'],r['owner_id'],r['example_id'],r['messages'],r['chosen'],'PrefEval-Gpref',['T7'],dict(source_file_sha256=file_sha(g/'Gpref.fit.private.jsonl'),source_parent_id=r['example_id'],target_origin=r['target_origin'],provenance=r['provenance'],qualification='original standard SFT scope; native incomplete/factual-risk targets, not verified natural-help gold',original_target_unchanged=True),typ='response')
 a.out.mkdir(parents=True,exist_ok=False)
 for name,data in [('fit',rows),('long_context_qualified',reserve),('field_masks',masks)]:put(a.out/(name+'.private.jsonl'),data,lines=True)
 put(a.out/'INPUT_HASHES.private.json',checks)
 summary=dict(rows=len(rows),source_counts=dict(Counter(r['origin']['dataset'] for r in rows)),long_context_qualified=len(reserve),persona_categories={k:dict(Counter(str(r['categories'][k]) for r in pm)) for k in pm[0]['categories']},source_hashes_verified=len(checks),gpu_calls=0,independent_human_reviews=0)
 put(a.out/'SUMMARY.json',summary);seal(a.out,metadata=summary,audiences={f.name:'B_training' for f in a.out.iterdir() if f.is_file()});print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
