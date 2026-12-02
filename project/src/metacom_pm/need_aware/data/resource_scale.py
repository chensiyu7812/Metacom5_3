"""Finite G1 scale-up: existing fit sources, shared B runtime, CPU preparation.

N/C screening contains MCQ options, while every natural training input uses a
generation RuntimeTask with no options. Official answers and screen gold live in
an A-only evaluation directory. A candidate is never an admitted training row.
"""
from collections import Counter,defaultdict
from dataclasses import replace
import json
from pathlib import Path
import time
import shutil

from .contracts import digest,RuntimeTask
from .personamem import load_rows,parse_literal,sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output,normalized,stable_order,SPECIAL
from .resource_learning_handoff import training_task
from .resource_learning_materialize import native_counts
from ..evaluation.mcq import make_options
from ..agent import resource_learning as RL
from ..memory.writer import MemoryWriter,StoreCache,WRITER_VERSION
from ..memory import reader as R
from ..runtime import models as M,requests as Q

VERSION='naa-g1-scale-fit-v1'
SEED=20261202
RULES=dict(version=VERSION,seed=SEED,candidates=5000,first_stage=500,
    source='PersonaMem-v2 source=train; legal fit overlay; frozen diag/select/tune excluded',
    eligibility=['eligible MCQ','located_unique reference','sensitive_info=False','no special tokens in target',
        'exact source query/answer/location identity','Direct full-render budget <=8192','natural sequence <=12000'],
    order='stable SHA-256 family order; round-robin one row/family each round; stable row order; no prior predictions',
    deduplicate=['family_id','normalized query','snippet_hash'],
    screening='same four options and order, G0 N versus C; strict 64-token protocol; no gold in requests',
    priority='C correct and N valid-but-wrong; neither format failure nor missing output is an N reasoning error',
    caveat='N/C contrast is a selection signal, not sufficient-evidence gold',
    g1_condition_assignment='hash(base task, fixed seed) modulo 10: C 0-1, Cn 2-5, R 6-9',
    memory_target_base_tasks=2500,supplement_max_fraction=0.2,
    missing_retrieval_reference='official target withheld, no invisible-personal-fact target or automatic fallback',
    gclean='same base task, source reply, row order, base/LoRA/update count; clean C input; actual tokens reported',
    source_audit='first 500: fixed 3 per (who,pref_type) stratum; no exhaustive human certification',
    full_3524_natural_generation='PAUSED_BY_RESEARCHER; preserve files; do not execute',
    gpu_screening_authorized=False,training_authorized=False,formal_test_opened=False)


def ordered_candidates(rows,protected_families):
    groups=defaultdict(list);excluded=Counter();seen=set()
    for p in sorted(rows,key=lambda x:x['source_row']):
        reason=None
        if p['source_split']!='train' or p['partition']!='fit':reason='not_fit_train'
        elif p['family_id'] in protected_families:reason='protected_family'
        elif p['source_status']!='available':reason='invalid_history'
        elif p['mcq_eligibility']!='eligible':reason='mcq_invalid'
        elif p['direct_status']!='located_unique':reason='unlocated_source'
        elif p['categories']['sensitive_info']!='False':reason='source_sensitive_flag'
        elif SPECIAL.search(p['source_provided_response']):reason='target_special_tokens'
        key=(p['family_id'],normalized(p['query']),p['snippet_hash'])
        if not reason and key in seen:reason='duplicate_source_query'
        if reason:excluded[reason]+=1;continue
        seen.add(key);groups[p['family_id']].append(p)
    for f in groups:groups[f]=sorted(groups[f],key=lambda p:digest([SEED,'scale-row',p['source_row']]))
    families=stable_order(list(groups),'scale-family');ordered=[]
    for i in range(max(map(len,groups.values()),default=0)):
        ordered.extend(groups[f][i] for f in families if i<len(groups[f]))
    return ordered,dict(excluded)


def condition(task_id):
    n=int(digest([SEED,'g1-condition',task_id])[:16],16)%10
    return 'C' if n<2 else 'Cn' if n<6 else 'R'


def material(task,store,bundle,target,reference_ids,native,family):
    messages=RL.render(task,store,bundle,RL.NATURAL)
    # RuntimeTask generation mode forbids options independently of this check.
    if task.task_mode!='generation' or task.options:raise ValueError('options in natural student input')
    n=native_counts(native.tok,messages,target)
    refs=set(reference_ids);ids=set(bundle.delivered_ids());complete=refs<=ids
    return dict(schema=VERSION,task_id=task.task_id,base_task_id=task.task_id,owner_id=task.persona_group,
        source_family=family,split='fit',condition=bundle.arm,source_ids=bundle.delivered_ids(),
        reference_source_ids=sorted(refs),reference_present=len(refs&ids),reference_required=len(refs),
        reference_complete=complete,original_target_allowed=complete and n['max_sequence_tokens']<=12000,
        messages=messages,messages_sha256=digest(messages),native=n,
        native_evidence_tokens=bundle.packed.tokens,trace=RL.trace(bundle,reader_id='G0',protocol=RL.NATURAL),
        training_eligible=False,status='PENDING_NC_AND_BOUNDED_SOURCE_AUDIT')


def prepare(candidates,source_root,frozen_splits,inventory,out,limit=5000,shard_index=0,shard_count=1):
    t0=time.monotonic();out=new_output(out)
    splits=json.loads(Path(frozen_splits).read_text())['groups']
    protected=set().union(*(splits[x] for x in ('diag','select','tune')))
    ordered,excluded=ordered_candidates(jsonl(candidates),protected)
    if not 0<=shard_index<shard_count or not 1<=limit<=5000:raise ValueError('invalid bounded shard/limit')
    ranks={p['source_row']:i for i,p in enumerate(ordered[:limit])}
    selected=[p for p in ordered[:limit] if int(digest(p['history_id'])[:8],16)%shard_count==shard_index]
    native=M.NativeTokenizer(M.MODELS['Qwen35']);gemma=M.NativeTokenizer(M.MODELS['G0e'])
    memo={}
    def count(text):
        if text not in memo:memo[text]=max(native.count(text),gemma.count(text))
        return memo[text]
    spec=M.bind_inventory(M.MODELS['Qwen35'],inventory);decode=spec.decode(64)
    versions=dict(scale=VERSION,rl=RL.RL_VERSION,budget=RL.PACK_VERSION['native_render'],request=Q.REQUEST_VERSION,protocol=RL.MCQ)
    source=load_rows(source_root,'train');writer=MemoryWriter();cache=StoreCache(out/'store_root/stores')
    histories={};chosen=[];tasks=[];naturals=[];gold=[];direct=[];mapping=[];failed=[]
    hashes={};counts=defaultdict(list);ready=Counter();physical={}
    names=['screen/requests.all.private.jsonl','screen/requests.first500.private.jsonl','screen/requests.remaining.private.jsonl',
        'materials/C.private.jsonl','materials/Cn.private.jsonl']
    files={}
    for name in names:
        path=out/name;path.parent.mkdir(parents=True,exist_ok=True);files[name]=path.open('w')
    def emit(name,row):files[name].write(json.dumps(row,ensure_ascii=False)+'\n')
    try:
        for p in selected:
            h=p['history_id'];row=source[p['source_row']]
            if row['correct_answer']!=p['source_provided_response'] or parse_literal(row['user_query'])['content']!=p['query']:
                raise ValueError('official source row identity changed')
            tid=f'g1fit-train-{p["source_row"]:05d}'
            if h not in histories:
                template,records=training_task(p,p['query'],out/'runtime',tid)
                store=writer.write(records,owner_id=template.persona_group,source_family=template.source_family,cutoff=template.cutoff)
                cache.put(store);histories[h]=(template,store)
            template,store=histories[h];natural=replace(template,task_id=tid,user_query=p['query'])
            options,answer=make_options(row['correct_answer'],parse_literal(row['incorrect_answers']),f'{SEED}|{VERSION}|{tid}')
            task=replace(natural,task_mode='mcq',options=options)
            refs=[s['source_id'] for s in p['source_spans']];by=store.by_id()
            if any(s['source_id'] not in by or by[s['source_id']].original_text_sha256!=s['original_text_sha256'] for s in p['source_spans']):
                raise ValueError('reference source hash/legality changed')
            try:
                c=RL.provide('diag','C',natural,store,count_tokens=count,direct_ids=refs)
                cn=RL.provide('diag','Cn',natural,store,count_tokens=count,direct_ids=refs)
                mats={k:material(natural,store,b,p['source_provided_response'],refs,native,p['family_id']) for k,b in [('C',c),('Cn',cn)]}
                if any(x['native']['max_sequence_tokens']>12000 for x in mats.values()):raise ValueError('natural sequence exceeds 12000')
            except (ValueError,RL.NotEvaluable) as exc:
                failed.append(dict(source_row=p['source_row'],reason=str(exc)));continue
            rank=ranks[p['source_row']];chosen.append(dict(p,base_task_id=tid,screen_rank=rank,g1_condition=condition(tid)))
            tasks.append(task.to_dict());naturals.append(natural.to_dict());mapping.append(dict(task_id=tid,store_id=store.store_id))
            gold.append(dict(task_id=tid,screen_rank=rank,owner_id=p['owner_id'],family_id=p['family_id'],gold_choice_id=answer,
                official_reply=row['correct_answer'],official_reply_sha256=digest(row['correct_answer']),source_row=p['source_row'],
                source_split='train',source_history_sha256=p['legal_history_sha256'],source_spans=p['source_spans'],categories=p['categories'],
                source_record_sha256=digest(row),screening_signal_not_gold=True))
            direct.append(dict(task_id=tid,source_ids=refs))
            for k,m in mats.items():
                emit('materials/'+k+'.private.jsonl',m);counts[k+'_evidence'].append(m['native_evidence_tokens'])
                counts[k+'_sequence'].append(m['native']['max_sequence_tokens'])
            for arm in ('N','C'):
                bundle=RL.provide('diag',arm,task,store,count_tokens=count,direct_ids=refs if arm=='C' else None)
                msgs=RL.render(task,store,bundle,RL.MCQ);ids=native.chat_ids(msgs)
                request=Q.make(task,'diag:'+arm,spec,msgs,ids,decode,RL.trace(bundle,reader_id='G0',protocol=RL.MCQ),M.capacity(ids,decode),versions)
                if request['status']!='ready':raise ValueError('screen request exceeds native context capacity')
                key=request['request_sha256']
                if key in physical:request['duplicate_of']=physical[key]
                else:physical[key]=request['logical_id']
                emit('screen/requests.all.private.jsonl',request)
                emit('screen/requests.first500.private.jsonl' if rank<500 else 'screen/requests.remaining.private.jsonl',request)
                counts['screen_'+arm].append(len(ids));ready[arm]+=1
            if len(chosen)%500==0:print(json.dumps(dict(prepared=len(chosen),elapsed_s=round(time.monotonic()-t0,1))),flush=True)
    finally:
        for f in files.values():f.close()
    write_jsonl(out/'runtime/tasks.mcq.jsonl',tasks);write_jsonl(out/'runtime/tasks.natural.jsonl',naturals)
    write_jsonl(out/'runtime/direct.jsonl',direct);write_jsonl(out/'store_root'/f'task_stores.{WRITER_VERSION}.jsonl',mapping)
    write_jsonl(out/'evaluation/screen_gold.private.jsonl',gold);write_jsonl(out/'evaluation/candidates.private.jsonl',chosen)
    write_jsonl(out/'evaluation/preflight_exclusions.private.jsonl',failed)
    order=[p['base_task_id'] for p in chosen];write_json(out/'ORDER.json',order)
    write_json(out/'RULES.json',dict(RULES,candidates=limit,actual_first_stage=min(500,len(chosen)),
        shard_index=shard_index,shard_count=shard_count,
        source_candidates_sha256=sha_file(candidates),frozen_splits_sha256=sha_file(frozen_splits),
        order_sha256=digest(order),rl_version=RL.RL_VERSION,budget_policy=RL.PACK_VERSION['native_render']))
    def stats(xs):
        xs=sorted(xs);return dict(n=len(xs),total=sum(xs),min=min(xs,default=0),max=max(xs,default=0),p50=xs[len(xs)//2] if xs else None,p95=xs[min(len(xs)-1,int(len(xs)*.95))] if xs else None)
    sample=[];strata=defaultdict(list)
    for p in chosen[:500]:strata[(p['categories']['who'],p['categories']['pref_type'])].append(p)
    for key,ps in sorted(strata.items()):sample+=sorted(ps,key=lambda p:digest(['scale-audit',p['base_task_id']]))[:3]
    write_jsonl(out/'evaluation/stratified_source_sample.private.jsonl',sample)
    summary=dict(schema=VERSION,selected=len(chosen),eligible_pool=len(ordered),excluded=excluded,native_preflight_exclusions=len(failed),
        owners=len({p['owner_id'] for p in chosen}),families=len({p['family_id'] for p in chosen}),
        category_counts=dict(Counter(p['categories']['who']+':'+p['categories']['pref_type'] for p in chosen)),
        first_stage=len(chosen[:500]),screen_logical_requests=sum(ready.values()),screen_physical_unique=len(physical),
        token_statistics={k:stats(v) for k,v in counts.items()},screen_output_cap=sum(ready.values())*64,
        first500_input_tokens=sum(counts['screen_N'][:500])+sum(counts['screen_C'][:500]),first500_output_cap=min(500,len(chosen))*2*64,
        source_sample=len(sample),g1_condition_counts=dict(Counter(p['g1_condition'] for p in chosen)),
        actual_screen_outputs=0,admitted_memory_training_records=0,gpu_calls=0,training_steps=0,formal_test_opened=False,
        cpu_seconds=round(time.monotonic()-t0,1),pending='B screening budget/approval and observed N/C outputs; CPU preparation is not capability evidence')
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(schema=VERSION,executable=False,
        artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary


def merge_shards(shards,out):
    """Merge CPU workers by frozen source rank, never by completion or model output."""
    out=new_output(out);shards=[Path(p) for p in shards]
    rules=[json.loads((p/'RULES.json').read_text()) for p in shards]
    if {r['shard_index'] for r in rules}!=set(range(len(shards))) or any(r['shard_count']!=len(shards) for r in rules):
        raise ValueError('incomplete shard set')
    for key in ('version','seed','candidates','source_candidates_sha256','frozen_splits_sha256'):
        if len({r[key] for r in rules})!=1:raise ValueError('shards differ: '+key)
    for p in shards:
        for rel,h in json.loads((p/'MANIFEST.json').read_text())['artifacts'].items():
            if sha_file(p/rel)!=h:raise ValueError('unsealed shard artifact: '+rel)
    def combine(rel):return [r for p in shards for r in jsonl(p/rel)]
    candidates=sorted(combine('evaluation/candidates.private.jsonl'),key=lambda r:r['screen_rank'])
    order=[r['base_task_id'] for r in candidates];rank={tid:i for i,tid in enumerate(order)}
    if len(rank)!=len(order):raise ValueError('duplicate task across shards')
    targets=combine('evaluation/screen_gold.private.jsonl')
    for r in candidates:r['screen_rank']=rank[r['base_task_id']]
    for r in targets:r['screen_rank']=rank[r['task_id']]
    write_jsonl(out/'evaluation/candidates.private.jsonl',candidates)
    write_jsonl(out/'evaluation/screen_gold.private.jsonl',sorted(targets,key=lambda r:rank[r['task_id']]))
    write_jsonl(out/'evaluation/preflight_exclusions.private.jsonl',combine('evaluation/preflight_exclusions.private.jsonl'))
    for rel in ['runtime/tasks.mcq.jsonl','runtime/tasks.natural.jsonl','runtime/direct.jsonl',
                f'store_root/task_stores.{WRITER_VERSION}.jsonl','materials/C.private.jsonl','materials/Cn.private.jsonl']:
        write_jsonl(out/rel,sorted(combine(rel),key=lambda r:rank[r['task_id']]))
    for p in shards:
        for subdir in ('runtime/histories','store_root/stores'):
            for src in (p/subdir).rglob('*'):
                if not src.is_file():continue
                dst=out/src.relative_to(p);dst.parent.mkdir(parents=True,exist_ok=True)
                if dst.exists():
                    if sha_file(src)!=sha_file(dst):raise ValueError('history/store bytes differ across shards')
                else:shutil.copyfile(src,dst)
    requests=sorted(combine('screen/requests.all.private.jsonl'),key=lambda r:(rank[r['task_id']],r['arm']!='diag:N'))
    for r in requests:r.pop('duplicate_of',None)
    unique=Q.deduplicate(requests);first=set(order[:500])
    write_jsonl(out/'screen/requests.all.private.jsonl',requests)
    write_jsonl(out/'screen/requests.first500.private.jsonl',[r for r in requests if r['task_id'] in first])
    write_jsonl(out/'screen/requests.remaining.private.jsonl',[r for r in requests if r['task_id'] not in first])
    sample=[];strata=defaultdict(list)
    for p in candidates[:500]:strata[(p['categories']['who'],p['categories']['pref_type'])].append(p)
    for key,ps in sorted(strata.items()):sample+=sorted(ps,key=lambda p:digest(['scale-audit',p['base_task_id']]))[:3]
    write_jsonl(out/'evaluation/stratified_source_sample.private.jsonl',sample);write_json(out/'ORDER.json',order)
    r=dict(rules[0]);r.pop('shard_index');r.pop('shard_count');r['order_sha256']=digest(order);r['actual_first_stage']=min(500,len(order))
    write_json(out/'RULES.json',r)
    summary=dict(schema=VERSION,selected=len(order),owners=len({p['owner_id'] for p in candidates}),
        families=len({p['family_id'] for p in candidates}),category_counts=dict(Counter(p['categories']['who']+':'+p['categories']['pref_type'] for p in candidates)),
        screening=unique,screen_input_tokens=sum(len(r['input_ids']) for r in requests),screen_output_cap=len(requests)*64,
        first500_tasks=len(first),first500_input_tokens=sum(len(r['input_ids']) for r in requests if r['task_id'] in first),
        first500_output_cap=len(first)*2*64,source_sample=len(sample),actual_screen_outputs=0,admitted_memory_training_records=0,
        shards=[dict(path=str(p),manifest_sha256=sha_file(p/'MANIFEST.json')) for p in shards],gpu_calls=0,training_steps=0,formal_test_opened=False)
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(schema=VERSION,executable=False,artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary
