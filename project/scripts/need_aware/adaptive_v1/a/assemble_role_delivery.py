#!/usr/bin/env python3
"""Select exact B-built admitted rows and sealed replay; no prompt or mask edits."""
import argparse,json
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,seal,file_sha,digest,verify

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--old',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();o=a.root
 protected=set(json.loads((o/'b9_audit_r1/new_protected_families.private.json').read_text()));roles=[];lineage=[]
 for folder in ('meaning_reviewed_r2','meaning_parents_r2'):
  p=o/folder/'admitted_role_tasks.private.jsonl';rs=readl(p)
  for r in rs:
   assert r['family_id'] not in protected
   lineage.append(dict(row_id=r['row_id'],row_sha256=digest(r),source_file=str(p),source_sha256=file_sha(p),meaning_receipt_sha256=file_sha(p.parent/'MEANING_RECEIPT.json')))
  roles+=rs
 assert len({r['row_id'] for r in roles})==len(roles)
 assert len({digest([r['task_key'],r['messages'],r['target'],r['spans']]) for r in roles})==len(roles)
 verify(a.old);original=readl(a.old/'fit.private.jsonl');ledger=readl(o/'parent_recovery_r1/original_use_ledger.private.jsonl')
 replay_ids={x['fit_id'] for x in ledger if x['category']=='generator_replay_protect'}
 replay=[r for r in original if r['fit_id'] in replay_ids];assert not protected&{r['family_id'] for r in replay}
 sources={r['fit_id']:r for r in readl(o/'parent_recovery_r1/for_b_parent_sources/fit.private.jsonl')};admitted_by_case=defaultdict(list)
 for r in roles:
  if r['source'].get('a_fit_id') in sources:admitted_by_case[r['source']['case_id']].append(r)
 oldidx={r['fit_id']:r for r in original}
 for l in ledger:
  old=oldidx[l['fit_id']];task=old['origin'].get('task','');ids=[]
  for rr in admitted_by_case[l['parent_case_id']]:
   src=sources[rr['source']['a_fit_id']];target=json.loads(src['chosen'])
   if task=='feedback.attribution' and rr['task_key']=='assess.feedback':ids.append(rr['row_id'])
   elif task.startswith('state_attribution.') and rr['task_key']=='assess.state':
    prop=json.loads(old['messages'][-1]['content'])['objects']['candidate_proposition']
    if target['states'][0]['proposition']==prop:ids.append(rr['row_id'])
   elif task=='state.goal_extraction' and rr['task_key']=='assess.state' and target['states'][0]['kind']=='goal':ids.append(rr['row_id'])
  l['admitted_role_row_ids']=ids;l['conversion_scope']='Only fields in exact B token mask; original event/time/interpretation objectives remain auxiliary.' if ids else 'No current-role conversion admitted.'
 a.out.mkdir(exist_ok=False)
 for name,data in [('role_tasks.private.jsonl',roles),('role_lineage.private.jsonl',lineage),('replay_fit.private.jsonl',replay),('original_use_ledger.private.jsonl',ledger)]:put(a.out/name,data,lines=True)
 forbidden=protected
 # New selections already inherited the prior full guard; this additional list protects B's new heldout.
 (a.out/'additional_forbidden.private.txt').write_text('\n'.join(sorted(forbidden))+'\n')
 report=dict(status='A_PARTIAL_FIELDS_ADMITTED_B_INDEPENDENT_ACCEPTANCE_PENDING',role_rows=len(roles),role_families=len({r['family_id'] for r in roles}),
  tasks=dict(Counter(r['task_key'] for r in roles)),replay_rows=len(replay),replay_families=len({r['family_id'] for r in replay}),
  original_rows=len(ledger),original_rows_with_partial_conversion=sum(bool(x['admitted_role_row_ids']) for x in ledger),
  original_use_categories=dict(Counter(x['category'] for x in ledger)),
  B_contract_digest='7c12f38e5206e53daa6009f250aab9cd79d195caaa351fcc46df42367ba86c72',
  B_compiler_commit='1502f5402ce1dda0a4f8cc15e315f00353c01bee',policy_rows_admitted=0,
  training=False,model_calls=0,old_seal_sha256=file_sha(a.old/'manifest.json'),
  old_fit_sha256=file_sha(a.old/'fit.private.jsonl'),new_heldout_overlap=0,
  blocked=['independent D/C/Y compiler input handling','inferred assertion preservation','factual retraction semantics','B independent reader/semantic signoff','native ranking consumer'])
 put(a.out/'DELIVERY.json',report);seal(a.out,metadata=report,audiences={p.name:'B_training' for p in a.out.iterdir()});print(json.dumps(report,indent=2))
if __name__=='__main__':main()
