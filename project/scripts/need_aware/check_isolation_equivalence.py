#!/usr/bin/env python3
"""Re-render frozen payloads from new legal bytes, without retrieval/model/scoring reruns."""
import argparse,json
from pathlib import Path
from dataclasses import replace
from functools import lru_cache
from collections import Counter
from metacom_pm.need_aware.data.contracts import load_runtime,digest
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.memory.writer import MemoryWriter,write_for_task
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.agent import arms,arms_wp3,behavior,reply_protocol


def run(a):
    out=Path(a.out)
    if out.exists():raise FileExistsError(out)
    n27=Path(a.naa27);n28=Path(a.naa28);iso=Path(a.isolation)
    oldpaths=[n27/'artifacts/runtime/tasks.mcq.jsonl',n27/'artifacts/runtime/tasks.generation.jsonl',
        n27/'artifacts/training/runtime/tasks.jsonl',n28/'a_v11/wp3/runtime/tasks.mcq.jsonl',
        n28/'a_v11/wp3/bridge/runtime/tasks.mcq.jsonl',n28/'a_response/development_frozen/runtime/tasks.mcq.jsonl']
    old={t.task_id:t for p in oldpaths for t in load_runtime(p)}
    new={}
    for group in ('development','training','wp3','w40'):
        for p in (iso/group/'runtime').glob('tasks*.jsonl'):
            for t in load_runtime(p):new[(t.persona_group,t.source_family,t.cutoff)]=(p.parent,t)
    @lru_cache(maxsize=3)
    def store_for(tid):
        t=old[tid];root,nt=new[(t.persona_group,t.source_family,t.cutoff)]
        nt=replace(t,history_ref=nt.history_ref,history_sha256=nt.history_sha256)
        return nt,write_for_task(HistoryResolver(root),MemoryWriter(),nt)
    results={}
    sources={}
    configs=[('WP2',n27/'agent_b/manifests/wp2-exec-v2/requests.private.jsonl'),
        ('WP3',n28/'agent_b/manifests/wp3-v11/requests.private.jsonl'),
        ('W40',n28/'agent_b/manifests/w40-v11/requests.private.jsonl')]
    for stage,path in configs:
        counts=Counter();message_digests=[]
        for r in jsonl(path):
            counts['logical']+=1
            if r['status']=='not_evaluable':counts['structural_not_evaluable']+=1;continue
            t,store=store_for(r['task_id']);by=store.by_id();trace=r['trace'];ids=trace.get('delivered_ids',[])
            units=[by[x] for x in ids]
            if 'delivered_text_sha256' in trace and [u.original_text_sha256 for u in units]!=trace['delivered_text_sha256']:
                raise ValueError('historical text is not equal')
            packed=R.Packed(tuple(units),tuple(ids),(),trace.get('evidence_tokens',0))
            if stage=='WP2':msg,_=arms.build(r['arm'],t,store,packed)
            elif stage=='WP3':msg,_=arms_wp3.build(r['arm'],t,store,packed)
            else:msg,_=behavior.mcq_messages(r['arm'],t,store,packed)
            if msg!=r['messages']:raise ValueError('payload differs: '+stage+' '+t.task_id+' '+r['arm'])
            counts['payload_byte_equivalent']+=1;counts['delivered_records_checked']+=len(ids)
            message_digests.append(digest(msg))
        results[stage]={**dict(counts),'messages_digest':digest(message_digests)};sources[str(path)]=sha_file(path)
    # Existing 4000 actual B1 supplies also remain reconstructible without gold or Direct.
    root=n28/'a_response/supply';done=json.loads((root/'SUPPLY_DONE.json').read_text());counts=Counter()
    for name,h in done['runtime_manifest'].items():
        p=root/'runtime'/name
        if sha_file(p)!=h:raise ValueError('original B1 supply changed')
        s=json.loads(p.read_text());t,store=store_for(s['task_id']);by=store.by_id()
        units=[by[k] for k in s['trace']['delivered_ids']]
        evidence=R.render_raw(units);msgs=reply_protocol.messages(t,evidence)
        if evidence!=s['evidence'] or msgs!=s['messages']:raise ValueError('B1 payload differs')
        counts['payload_byte_equivalent']+=1
    results['training_B1']=dict(counts);sources[str(root/'SUPPLY_DONE.json')]=sha_file(root/'SUPPLY_DONE.json')
    report=dict(results=results,inputs=sources,model_calls=0,old_assets_modified=False,
        meaning='Same selected legal units, same original request/options, identical rendered message payload. New task/store/file identities are explicit. Retrieval ranking not rerun; old frozen selections are reused.')
    write_json(out,report);print(json.dumps(report))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for x in ('naa27','naa28','isolation','out'):p.add_argument('--'+x,required=True)
    run(p.parse_args())
