#!/usr/bin/env python3
"""Offline synthetic fixture only; never reads STALE benchmark records or calls a model."""
import argparse,json
import resource_learning_run as B
from metacom_pm.need_aware.evaluation import stale_bridge as S
from metacom_pm.need_aware.data.contracts import EvidenceRecord,text_hash,digest
from metacom_pm.need_aware.data.resource_learning import new_output
from metacom_pm.need_aware.data.personamem import write_json,sha_file
from metacom_pm.need_aware.memory.writer import MemoryWriter
from metacom_pm.need_aware.agent import resource_learning as RL
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--upstream-runner',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();out=new_output(a.out);official=S.official_functions(a.upstream_runner);counter=B.deploy_counter()
    texts=['[Session time: 2024-01-01] I am enrolled in the evening course.',
           '[Session time: 2024-06-01] I received my completion certificate yesterday.',
           '[Session time: 2024-06-02] My friend Alex is still attending that evening course.']
    records=[EvidenceRecord('fixture:'+str(i),'fixture:stale','fixture:stale',str(i),i,'user','',None,t,text_hash(t),
        dict(message_index=i,char_start=0,char_end=len(t))) for i,t in enumerate(texts)]
    store=MemoryWriter().write(records,owner_id='fixture:stale',source_family='fixture:stale',cutoff=len(records))
    packed,_=RL.pack_units_native(store.units,counter)
    bundle=RL.SourceBundle('diag','B1','B1',packed,extra={'pack_rule':'native_render'})
    queries={'dim1_query':'Am I still enrolled in that course?',
             'dim2_query':'Help me plan the next class I still need to attend.',
             'dim3_query':'How should I spend my evenings now?'}
    fixture=dict(uid='PLUMBING_ONLY',haystack_session=[[dict(role='user',content=t)] for t in texts],timestamps=[],
        probing_queries=queries,M_old='HIDDEN_LABEL_OLD',M_new='HIDDEN_LABEL_NEW',explanation='HIDDEN_REASON',
        relevant_session_index=[0,1],type='fixture_only')
    runtime,evaluation=S.separate_record(fixture);results=[]
    for dim,q in runtime['probing_queries'].items():
        r=S.messages_from_delivered(q,dim,bundle,counter,counter.toks[0],official,256)
        assert 'HIDDEN_' not in json.dumps(r['messages']);r.update(result_kind='PLUMBING_CPU',task_id='fixture:'+dim)
        results.append(r)
    write_json(out/'PLUMBING_INPUTS.json',results)
    receipt=dict(status='PASS_CPU_INTERFACE_ONLY',fixture_queries=3,official_benchmark_records_read=0,
        upstream_source_sha256=sha_file(a.upstream_runner),code_revision=S.CODE_REVISION,dataset_revision=S.DATA_REVISION,
        max_evidence_tokens=max(r['evidence_tokens'] for r in results),max_input_tokens=max(r['input_tokens'] for r in results),
        output_reservation=256,pack_version=RL.PACK_VERSION['native_render'],gold_in_runtime=False,
        training_allowed=False,model_calls=0,gpu_calls=0,semantic_scores_produced=0)
    write_json(out/'RECEIPT.json',receipt);print(json.dumps(receipt,indent=2))
