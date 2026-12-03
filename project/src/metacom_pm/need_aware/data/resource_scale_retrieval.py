"""Real B1 input construction, reusing existing CPU BGE and owner-only caches."""
from collections import Counter,defaultdict
from pathlib import Path
import json,time

from .contracts import load_runtime,digest
from .personamem import sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output
from .resource_scale import VERSION,material
from ..agent import resource_learning as RL
from ..agent.retrieval import BGEEncoder,EmbeddingCache,OwnerIndex,RetrievalSpec,query_text,BGE_QUERY_PREFIX
from ..memory.writer import StoreCache,WRITER_VERSION
from ..runtime import models as M


def build(prepared,encoder_path,reuse_caches,out,threads=2,query_cache=None):
    t0=time.monotonic();prepared=Path(prepared);out=new_output(out)
    tasks=load_runtime(prepared/'runtime/tasks.natural.jsonl');rank={t.task_id:i for i,t in enumerate(tasks)}
    targets={r['task_id']:r for r in jsonl(prepared/'evaluation/screen_gold.private.jsonl')}
    candidates={r['base_task_id']:r for r in jsonl(prepared/'evaluation/candidates.private.jsonl')}
    smap={r['task_id']:r['store_id'] for r in jsonl(prepared/'store_root'/f'task_stores.{WRITER_VERSION}.jsonl')}
    stores=StoreCache(prepared/'store_root/stores');spec=RetrievalSpec(backend='dense',unit_filter='all')
    caches=[EmbeddingCache(p,spec.dense_model) for p in reuse_caches]
    fresh=EmbeddingCache(out/'new_embeddings',spec.dense_model)
    encoder=BGEEncoder(encoder_path,threads=threads)
    texts=[query_text(t) for t in tasks]
    if query_cache:
        saved=jsonl(query_cache)
        if len(saved)!=len(tasks) or any(r['task_id']!=t.task_id or r['query_sha256']!=digest(s)
                for r,t,s in zip(saved,tasks,texts)):
            raise ValueError('query cache does not match the fixed ordered requests')
        queries=[r['vector'] for r in saved]
    else:queries=encoder.encode([BGE_QUERY_PREFIX+s for s in texts])
    write_jsonl(out/'query_vectors.private.jsonl',[dict(task_id=t.task_id,query_sha256=digest(s),vector=v) for t,s,v in zip(tasks,texts,queries)])
    qvec={t.task_id:v for t,v in zip(tasks,queries)}
    native=M.NativeTokenizer(M.MODELS['Qwen35']);gemma=M.NativeTokenizer(M.MODELS['G0e']);memo={}
    def count(text):
        if text not in memo:memo[text]=max(native.count(text),gemma.count(text))
        return memo[text]
    groups=defaultdict(list)
    for t in tasks:groups[smap[t.task_id]].append(t)
    output=[];reuse=[];counts=Counter()
    # Durable owner checkpoints survive the bounded CPU deadline; final files remain separately sealed.
    partial=(out/'R.completed.partial.private.jsonl').open('x')
    for sid,group in groups.items():
        store=stores.get(sid);vectors=None;origin=None
        for cache in caches:
            vectors=cache.load(store)
            if vectors is not None:origin=cache.path_for(store);counts['reused_owner_caches']+=1;break
        if vectors is None:
            vectors,_=fresh.get_or_build(store,store.units,encoder);origin=fresh.path_for(store);counts['new_owner_caches']+=1
        reuse.append(dict(store_id=sid,path=str(origin),sha256=sha_file(origin),tasks=len(group)))
        index=OwnerIndex(store,spec,unit_vectors=vectors)
        for task in group:
            # Only query/current visible messages and legal owner store enter retrieval.
            bundle=RL.provide('diag','B1',task,store,dense_all=index,query_vector=qvec[task.task_id],count_tokens=count)
            gold=targets[task.task_id];refs=[s['source_id'] for s in gold['source_spans']]
            row=material(task,store,bundle,gold['official_reply'],refs,native,gold['family_id'])
            row.update(condition='R',retrieval_arm='B1',retrieval_identity=spec.identity,
                query_sha256=digest(query_text(task)),ranking_used_reference_or_options=False)
            if not row['reference_complete']:
                row.update(original_target_allowed=False,status='MISSING_REFERENCE_OFFICIAL_REPLY_WITHHELD')
            output.append(row);counts['reference_complete' if row['reference_complete'] else 'reference_incomplete']+=1
            partial.write(json.dumps(row,ensure_ascii=False)+'\n')
        partial.flush()
        write_json(out/'PROGRESS.json',dict(owners=len(reuse),rows=len(output),elapsed_s=round(time.monotonic()-t0,1),counts=dict(counts)))
        if len(reuse)%100==0:print(json.dumps(dict(owners=len(reuse),rows=len(output),elapsed_s=round(time.monotonic()-t0,1))),flush=True)
    partial.close();output.sort(key=lambda r:rank[r['task_id']]);write_jsonl(out/'R.private.jsonl',output)
    write_jsonl(out/'CACHE_REUSE.private.jsonl',reuse)
    missing=[r['task_id'] for r in output if not r['original_target_allowed']]
    write_json(out/'TARGET_WITHHELD_IDS.json',missing)
    counts['assigned_R_withheld']=sum(candidates[r['task_id']]['g1_condition']=='R' and not r['original_target_allowed'] for r in output)
    ev=[r['native_evidence_tokens'] for r in output];seq=[r['native']['max_sequence_tokens'] for r in output]
    summary=dict(schema=VERSION,rows=len(output),retrieval='existing B1 dense all roles; NOT E0 reranking',
        counts=dict(counts),budget_policy=RL.PACK_VERSION['native_render'],evidence_max=max(ev,default=0),sequence_max=max(seq,default=0),
        near_8k=sum(x>=8192*.95 for x in ev),generator_calls=0,gpu_calls=0,model_weight_downloads=0,
        cpu_embedding_queries=0 if query_cache else len(tasks),reused_query_vectors=len(tasks) if query_cache else 0,
        query_cache_sha256=sha_file(query_cache) if query_cache else None,
        encoder_512_limit_hits=encoder.truncated,cpu_seconds=round(time.monotonic()-t0,1),
        prepared_manifest_sha256=sha_file(prepared/'MANIFEST.json'),original_targets_never_admitted_by_retrieval_alone=True)
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary
