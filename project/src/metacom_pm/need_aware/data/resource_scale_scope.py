"""Seal fixed screening scopes using B's sole native-render packer and cached retrieval.

No new inference, encoder load, split, request or target generation. A completed
first500 package never depends on a manifest for the remaining 4,500 rows.
"""
from collections import Counter,defaultdict
from pathlib import Path
import json,time

from .contracts import load_runtime,digest
from .personamem import sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output
from .resource_scale import material
from .resource_scale_screen import verify_package
from ..agent import resource_learning as RL
from ..agent.retrieval import EmbeddingCache,OwnerIndex,RetrievalSpec,query_text
from ..memory.writer import StoreCache,WRITER_VERSION
from ..runtime.requests import physical_identity

VERSION='naa-g1-scoped-native-material-v1'


def scope_ids(prepared,scope):
    if scope not in ('first500','all'):raise ValueError('fixed scope only')
    order=json.loads((Path(prepared)/'ORDER.json').read_text())
    if len(order)!=5000 or len(set(order))!=5000:raise ValueError('unexpected frozen candidate order')
    return order[:500] if scope=='first500' else order


def validate_scope(summary,rows,expected,parent_sha):
    if summary['prepared_manifest_sha256']!=parent_sha:raise ValueError('scope belongs to another source package')
    if summary.get('pack_version')!=RL.PACK_VERSION['native_render']:raise ValueError('B unified native pack version required')
    if summary.get('ordered_task_ids_sha256')!=digest(expected):raise ValueError('wrong fixed scope/order')
    ids=[r['task_id'] for r in rows]
    if ids!=expected:raise ValueError('sealed material must contain exactly the selected fixed scope')


def build(prepared,query_cache,reuse_caches,out,counter,scope='first500',old_retrieval=None):
    start=time.monotonic();prepared=Path(prepared);verify_package(prepared);out=new_output(out)
    order=scope_ids(prepared,scope);wanted=set(order);rank={t:i for i,t in enumerate(order)}
    tasks={t.task_id:t for t in load_runtime(prepared/'runtime/tasks.natural.jsonl') if t.task_id in wanted}
    mcqs={t.task_id:t for t in load_runtime(prepared/'runtime/tasks.mcq.jsonl') if t.task_id in wanted}
    gold={r['task_id']:r for r in jsonl(prepared/'evaluation/screen_gold.private.jsonl') if r['task_id'] in wanted}
    queries={r['task_id']:r for r in jsonl(query_cache) if r['task_id'] in wanted}
    if set(queries)!=wanted:raise ValueError('query vectors missing from fixed scope')
    for tid in order:
        if queries[tid]['query_sha256']!=digest(query_text(tasks[tid])):raise ValueError('query cache differs')
    smap={r['task_id']:r['store_id'] for r in jsonl(prepared/'store_root'/f'task_stores.{WRITER_VERSION}.jsonl')}
    stores=StoreCache(prepared/'store_root/stores');spec=RetrievalSpec(backend='dense',unit_filter='all')
    caches=[EmbeddingCache(p,spec.dense_model) for p in reuse_caches]
    old={k:{r['task_id']:r for r in jsonl(prepared/f'materials/{k}.private.jsonl') if r['task_id'] in wanted} for k in ('C','Cn')}
    if old_retrieval:old['R']={r['task_id']:r for r in jsonl(old_retrieval) if r['task_id'] in wanted}
    requests={(r['task_id'],r['arm'].split(':')[-1]):r for r in jsonl(prepared/'screen/requests.all.private.jsonl') if r['task_id'] in wanted}
    grouped=defaultdict(list)
    for tid in order:grouped[smap[tid]].append(tid)
    output={k:[] for k in ('C','Cn','R')};reuse=[];changed=Counter();counter_native=counter.toks[0];matched=0
    with (out/'completed.partial.private.jsonl').open('x') as partial:
        for sid,tids in grouped.items():
            store=stores.get(sid);vectors=None;origin=None
            for cache in caches:
                vectors=cache.load(store)
                if vectors is not None:origin=cache.path_for(store);break
            if vectors is None:raise ValueError('missing already-computed owner embedding: '+store.owner_id)
            reuse.append(dict(store_id=sid,path=str(origin),sha256=sha_file(origin),tasks=len(tids)))
            index=OwnerIndex(store,spec,unit_vectors=vectors)
            for tid in tids:
                task=tasks[tid];g=gold[tid];refs=[x['source_id'] for x in g['source_spans']]
                for label,arm in [('C','C'),('Cn','Cn'),('R','B1')]:
                    bundle=RL.provide('diag',arm,task,store,count_tokens=counter,
                        direct_ids=refs if arm in ('C','Cn') else None,
                        dense_all=index if arm=='B1' else None,query_vector=queries[tid]['vector'] if arm=='B1' else None,
                        pack_rule='native_render')
                    row=material(task,store,bundle,g['official_reply'],refs,counter_native,g['family_id'])
                    row.update(condition=label,pack_version=RL.PACK_VERSION['native_render'],screen_scope=scope)
                    if label=='R':row.update(retrieval_arm='B1',ranking_used_reference_or_options=False,
                        query_sha256=queries[tid]['query_sha256'])
                    if not row['reference_complete']:row.update(original_target_allowed=False,status='MISSING_REFERENCE_OFFICIAL_REPLY_WITHHELD')
                    output[label].append(row);partial.write(json.dumps(row,ensure_ascii=False)+'\n')
                    if tid in old.get(label,{}) and row['source_ids']!=old[label][tid]['source_ids']:changed[label]+=1
                # Preserve original approved request bytes; verify B screen arms reproduce physical input.
                for arm in ('N','C'):
                    b=RL.provide('screen',arm,mcqs[tid],store,count_tokens=counter,direct_ids=refs if arm=='C' else None)
                    messages=RL.render(mcqs[tid],store,b,RL.MCQ);ids=counter_native.chat_ids(messages);r=requests[tid,arm]
                    if physical_identity(r['g_id'],messages,ids,r['decode'])!=r['request_sha256']:
                        raise ValueError('B screen input differs from frozen request: '+tid+' '+arm)
                    matched+=1
            partial.flush()
            write_json(out/'PROGRESS.json',dict(owners=len(reuse),tasks=len(output['R']),cpu_wall_seconds=round(time.monotonic()-start,1)))
    for key,rows in output.items():
        rows.sort(key=lambda r:rank[r['task_id']]);write_jsonl(out/(key+'.private.jsonl'),rows)
    write_json(out/'ORDER.json',order);write_jsonl(out/'CACHE_REUSE.private.jsonl',reuse)
    summary=dict(schema=VERSION,screen_scope=scope,rows=len(order),pack_version=RL.PACK_VERSION['native_render'],
        prepared_manifest_sha256=sha_file(prepared/'MANIFEST.json'),ordered_task_ids_sha256=digest(order),
        material_files={k:k+'.private.jsonl' for k in output},
        frozen_screen_requests_byte_equivalent=matched,old_request_files_changed=False,
        changed_source_sets_vs_prior_A=dict(changed),cache_only_owners=len(reuse),new_embeddings=0,
        input_statistics={k:dict(rows=len(rs),evidence_max=max(r['native_evidence_tokens'] for r in rs),
            sequence_max=max(r['native']['max_sequence_tokens'] for r in rs),
            near8k=sum(r['native_evidence_tokens']>=8192*.95 for r in rs),
            reference_complete=sum(r['reference_complete'] for r in rs),target_withheld=sum(not r['original_target_allowed'] for r in rs)) for k,rs in output.items()},
        cpu_wall_seconds=round(time.monotonic()-start,1),gpu_calls=0,generator_calls=0,model_downloads=0,training_admitted=0)
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(artifacts={p.name:sha_file(p) for p in out.iterdir() if p.is_file()}))
    return summary
