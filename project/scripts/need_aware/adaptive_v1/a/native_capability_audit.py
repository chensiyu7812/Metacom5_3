#!/usr/bin/env python3
"""CPU-only B native tokenizer accounting, sparse-field masks, and proposed task sampling."""
import argparse,json,sys,hashlib
from pathlib import Path
from collections import Counter,defaultdict


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--b-root',type=Path,required=True);p.add_argument('--fit',type=Path,required=True);p.add_argument('--reserve',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 sys.path[:0]=[str(a.b_root/'project/src'),str(a.b_root/'project/scripts/need_aware/adaptive_v1/b')]
 import _common as X
 from metacom_pm.need_aware.runtime import models as M,training as T
 native=M.NativeTokenizer(M.bind_inventory(M.MODELS['Qwen35'],X.INV));encoder=T.native_encoder(native,T.TURN_END['Qwen35'],12000)
 rows=[json.loads(x) for x in a.fit.read_text().splitlines()];res=[json.loads(x) for x in a.reserve.read_text().splitlines()];records=[];compatible=[]
 for group,rr in [('main',rows),('qualified_long_context',res)]:
  for r in rr:
   messages=r['messages'];template_repair=False
   try:prompt=native.chat_ids(messages)
   except Exception as exc:
    if group!='qualified_long_context' or 'System message must be at the beginning' not in str(exc):raise
    messages=[m for m in messages if m['role']=='system']+[m for m in messages if m['role']!='system']
    prompt=native.chat_ids(messages);template_repair=True
    updated=dict(r,messages=messages,origin=dict(r['origin'],original_messages_sha256=hashlib.sha256(json.dumps(r['messages'],sort_keys=True).encode()).hexdigest(),template_change='move task instruction system message to start; history/target untouched'))
    compatible.append(updated)
   body=native.tok(r['chosen'],add_special_tokens=False)['input_ids'];length=len(prompt)+len(body)+1
   caps=r['origin']['capabilities'];task=r['origin'].get('task',r['task_type'])
   primary='T3' if task=='revision.relation' or r['origin'].get('view')=='write_time_all_records' else ('T2' if 'T2' in caps else caps[0])
   if group=='main':
    enc=encoder(r['messages'],r['chosen']);assert list(enc.input_ids[:len(prompt)])==prompt and all(v==-100 for v in enc.labels[:len(prompt)])
   records.append(dict(fit_id=r['fit_id'],family_id=r['family_id'],group=group,task=task,capabilities=caps,primary_capability=primary,source=r['origin'].get('source_dataset',r['origin'].get('dataset')),input_tokens=len(prompt),target_tokens=len(body)+1,sequence_tokens=length,system_position_repair=template_repair,over_12000=length>12000))
 def stats(rs):
  return dict(rows=len(rs),families=len({r['family_id'] for r in rs}),input_tokens=sum(r['input_tokens'] for r in rs),target_tokens=sum(r['target_tokens'] for r in rs),sequence_min=min([r['sequence_tokens'] for r in rs],default=0),sequence_max=max([r['sequence_tokens'] for r in rs],default=0),over_cap=sum(r['over_12000'] for r in rs),original_template_rejections=sum(r['system_position_repair'] for r in rs),sources=dict(Counter(r['source'] for r in rs)))
 summary=dict(status='NATIVE_ENCODING_ONLY_NOT_ROLE_ALIGNMENT_OR_TRAINING',context_limit=12000,main=stats([r for r in records if r['group']=='main']),qualified_long_context=stats([r for r in records if r['group']!='main']),capabilities={c:stats([r for r in records if r['group']=='main' and c in r['capabilities']]) for c in ['T'+str(i) for i in range(1,9)]},input_hashes={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in [a.fit,a.reserve]},b_model_id=native.spec.g_id,epoch_basis=1,target_includes_native_turn_end=True,gpu_calls=0)
 main=[r for r in records if r['group']=='main'];counts=Counter((r['primary_capability'],r['family_id']) for r in main);families={c:len({r['family_id'] for r in main if r['primary_capability']==c}) for c in ['T'+str(i) for i in range(1,9)]}
 plan=[dict(fit_id=r['fit_id'],primary_capability=r['primary_capability'],weight=1/8/families[r['primary_capability']]/counts[r['primary_capability'],r['family_id']]) for r in main]
 assert abs(sum(r['weight'] for r in plan)-1)<1e-10
 a.out.mkdir(parents=True,exist_ok=False)
 for name,data in [('native_tokens.private.jsonl',records),('sampling_weights.private.jsonl',plan),('long_context_compatible.private.jsonl',compatible)]: (a.out/name).write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in data))
 (a.out/'NATIVE_CAPABILITIES.json').write_text(json.dumps(summary,indent=2)+'\n')
 (a.out/'SAMPLING_PROPOSAL.json').write_text(json.dumps(dict(status='PROPOSED_NOT_IMPLEMENTED_IN_B_OR_JOINTLY_FROZEN',capability_weights={c:1/8 for c in families},primary_families=families,within_capability='uniform family then uniform task objective within family',scope='one epoch audit only; B G-task uses different broad buckets; no budget authorization',specialist_tasks=['T1+T2+T3 Assessment auxiliary; native field-loss contract pending','T5 condition diagnostic; offline consumer only','T6 native/attributed feedback; rating targets are not reply SFT'],mixed='T1-T8 positive targets only; existing 3 reply pairs preserved, no new plan edges ranked'),indent=2)+'\n')
 print(json.dumps({k:summary[k] for k in ['main','qualified_long_context']},indent=2))
if __name__=='__main__':main()
