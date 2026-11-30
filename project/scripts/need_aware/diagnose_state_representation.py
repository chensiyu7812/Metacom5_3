import json,collections
from diagnose_state_postmortem import *
from metacom_pm.need_aware.evaluation.state_joint_adapter import JointAdapter

def alias(raw):
 try:v=json.loads(raw)
 except json.JSONDecodeError:return raw,0
 n=0
 for o in v.get('operations',[]):
  if not isinstance(o,dict):continue
  e=o.get('entry',o)
  if not isinstance(e,dict):continue
  for ev in e.get('evidence',[]):
   if isinstance(ev,dict) and set(ev)=={'source_order','text'} and isinstance(ev['text'],str):ev['quote']=ev.pop('text');n+=1
 return json.dumps(v,ensure_ascii=False),n

def main():
 b=json.loads((BASE/'a_state/joint_final_v1/JOINT_STATE_BINDING.json').read_text());a=JointAdapter(BASE/'agent_b/state_joint_v4/bundle',RUN/'export',b);decode=bounded_decoder(a.native.count)
 rows=[];ops=[]
 for c in contexts()[0]:
  w=c['writer'];raw,ch=normalize(w['output'],'neutral_defaults',empty_previous=not c['previous']['entries']);raw,n=alias(raw)
  def test(raw):
   try:d=decode(raw,c['previous'],c['cutoff'],w['request_sha256'],c['delivered']);s=apply_delta(c['previous'],d,c['records'])
   except (ValueError,KeyError,TypeError,IndexError) as e:return dict(accepted=False,rejection=type(e).__name__+': '+str(e))
   return dict(accepted=True,entry_statuses=dict(collections.Counter(e['status'] for e in s['entries'])))
  rows.append(dict(index=c['index'],aliases=n,original_prestate=w['previous_sha256'],**test(raw)))
  for j,o in enumerate(c['ops']):
   raw,ch=normalize(json.dumps({'operations':[o['operation']]}),'neutral_defaults',empty_previous=not c['previous']['entries']);raw,n=alias(raw)
   ops.append(dict(proposal_id=f'W{c["index"]:02d}.O{j:02d}',aliases=n,**test(raw)))
 write_lines(OUT/'counterfactual/exact_text_alias88.jsonl',rows);write_lines(OUT/'counterfactual/exact_text_alias395.jsonl',ops)
 print(json.dumps(dict(calls_accepted=sum(r['accepted'] for r in rows),call_rejections=dict(collections.Counter(r.get('rejection') for r in rows if not r['accepted'])),isolated_ops_accepted=sum(r['accepted'] for r in ops),operation_rejections=dict(collections.Counter(r.get('rejection') for r in ops if not r['accepted'])))))

if __name__=="__main__":main()
