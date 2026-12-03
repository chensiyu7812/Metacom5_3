"""A's CPU exports for B's existing renderer/trainer and the 2026-12-02 amendment.

No inference. G0 Direct targets remain ungenerated until B has GPU authorization.
Long training inputs reuse the original WP3 packing + behavior.build, not a new reader.
"""
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from .contracts import RuntimeTask,digest,text_hash
from .runtime_isolation import VERSION as HISTORY_VERSION,validate as validate_history
from .resource_learning import jsonl,new_output,history_records
from .resource_learning_materialize import native_counts
from .resource_learning_diagnostics import cap_background
from .personamem import sha_file,write_json,write_jsonl,REVISION
from ..memory.writer import MemoryWriter
from ..memory import reader as R
from ..agent import arms_wp3 as W3,behavior as B
from ..runtime import models as M


def training_task(packet,query,root,task_id):
    if sha_file(packet['legal_history_file'])!=packet['legal_history_sha256']:raise ValueError('source changed')
    msgs,records=history_records(packet['legal_history_file'],packet['owner_id'].split(':')[1],packet['history_id'])
    obj=dict(schema_version=HISTORY_VERSION,owner_id=packet['owner_id'],source_family=packet['history_id'],
        source_history_sha256=packet['legal_history_sha256'],original_cutoff=len(msgs),messages=[dict(message_index=i,
        role=m['role'],content=m['content'],original_text_sha256=text_hash(m['content'])) for i,m in enumerate(msgs) if m['role'] in {'user','assistant'}])
    ref='histories/'+digest(obj)+'.json';path=Path(root)/ref
    if not path.exists():write_json(path,obj)
    task=RuntimeTask(task_id,REVISION,'train',packet['owner_id'],packet['history_id'],ref,sha_file(path),len(msgs),[],query,'generation',[])
    validate_history(obj,task)
    return task,records


def prepare_handoff(training_root,packet_root,census_root,tokenizer,out):
    out=new_output(out);training_root=Path(training_root)
    rows=jsonl(training_root/'training/training_fit.jsonl')+jsonl(training_root/'evaluation/training_tune_private.jsonl')
    packets={p['task_id']:p for p in jsonl(Path(packet_root)/'evaluation/training_candidates.private.jsonl')}
    splits=json.loads((Path(census_root)/'splits.json').read_text())
    gemma=M.NativeTokenizer(M.MODELS['G0e'])
    qcount=lambda text:len(tokenizer.encode(text,add_special_tokens=False))
    count=lambda text:max(qcount(text),gemma.count(text))
    writer=MemoryWriter();exports=[];queue=[];tasks=[];long_checks=[];evaluator=[]
    for original in rows:
        x=dict(original);negative=x.get('rejected');x['rejected']=[negative] if isinstance(negative,str) and negative else negative or []
        x['source_family']=x['family_id'];x['target_origin']='ESConv_original_human' if x['source_type']=='L3' else 'A_constructed_pair' if x['source_type']=='L2' else 'A_bounded_source_review'
        x['target_priority']='supplemental';x['g0_self_distilled']=False
        x['training_eligible']=False
        if x['source_type']=='L3':
            x['length_role']='short/no-memory supplemental; never counts as 8k interference evidence'
            # Direct here is the full unmodified legal prefix, with no added distractors.
            queue.append(dict(request_id=x['example_id']+'-g0-direct',example_id=x['example_id'],owner_id=x['owner_id'],
                target_id=x['example_id']+'-g0-direct',
                split=x['split'],source_type='L3',messages=x['messages'],messages_sha256=digest(x['messages']),
                source_ids=x['source_ids'],model='G0',status='NOT_RUN_UNAUTHORIZED',clean_context='original ESConv prefix only',
                required_check='source consistency, no invented personal facts, useful natural reply; source response is not expert gold'))
        else:
            p=packets[x['provenance']['source_task_id']]
            query=x['messages'][-1]['content'].split('\n\nCurrent request from the user:\n',1)[1]
            root=out/('runtime_fit' if x['split']=='fit' else 'evaluation/runtime_tune')
            task,records=training_task(p,query,root,x['example_id']);tasks.append((x['split'],task.to_dict()))
            store=writer.write(records,owner_id=task.persona_group,source_family=task.source_family,cutoff=task.cutoff)
            reference_ids=list(x['source_ids'])
            clean,_=W3.select('C',task,store,direct_ids=reference_ids,count_tokens=count)
            # Both L2 anchors receive the identical source bundle, despite different requests.
            packed,_=W3.select('Cn',replace(task,task_id=x['group_id']),store,direct_ids=reference_ids,count_tokens=count)
            packed,repair=cap_background(packed,set(reference_ids),count)
            messages=B.build('U0',task,store,packed,recall_suffix=True)[0]
            direct_messages=B.build('U0',task,store,clean,recall_suffix=True)[0]
            x['task_id']=task.task_id;x['messages']=messages;x['messages_sha256']=digest(messages)
            x['source_ids']=[u.unit_id for u in packed.units]
            x['reference_source_ids']=reference_ids;x['native']=native_counts(tokenizer,messages,x['chosen'],x['rejected'][0] if x['rejected'] else None)
            x['native_evidence_tokens']=count(R.render(list(packed.units),'raw'))
            x['length_role']='8k evidence candidate; full sequence includes wrapper/request/target'
            x['provenance']=dict(x['provenance'],long_context_policy='existing WP3 seeded same-owner Cn; actual native cap repair',
                source_packet_sha256=digest(p),all_delivered=[u.unit_id for u in packed.units],native_cap_repair=repair,
                long_evidence_sha256=digest(R.render(list(packed.units),'raw')),
                target_direct_evidence_sha256=digest(R.render(list(clean.units),'raw')))
            x['verification']=dict(x['verification'],direct_target_checked=True,
                long_context_semantic_recheck='PENDING; original target checks do not certify all added background')
            long_checks.append(dict(example_id=x['example_id'],split=x['split'],source_type=x['source_type'],
                native_evidence_tokens=x['native_evidence_tokens'],native=x['native'],semantic_status='PENDING_LONG_CONTEXT_REVIEW'))
            if x['source_type']=='L1':
                queue.append(dict(request_id=x['example_id']+'-g0-direct',example_id=x['example_id'],owner_id=x['owner_id'],
                    target_id=x['example_id']+'-g0-direct',task_id=task.task_id,
                    split=x['split'],source_type='L1',messages=direct_messages,messages_sha256=digest(direct_messages),
                    source_ids=reference_ids,model='G0',status='NOT_RUN_UNAUTHORIZED',
                    required_check='answer correctness AND support in actual Direct evidence before acceptance'))
        exports.append(x)
        evaluator.append(dict(example_id=x['example_id'],split=x['split'],source_type=x['source_type'],
            reviewed_reference_target=x['chosen'],reference_target_origin=x['target_origin'],
            direct_target_verification=x['verification'],accept_generated_target=False,
            reason='G0 generation and answer/source checks have not occurred'))
    for split in ('fit','tune'):
        prefix=out/('training' if split=='fit' else 'evaluation')
        write_jsonl(prefix/('training_fit.jsonl' if split=='fit' else 'training_tune_private.jsonl'),[x for x in exports if x['split']==split])
        root=out/('runtime_fit' if split=='fit' else 'evaluation/runtime_tune')
        write_jsonl(root/'tasks.jsonl',[t for s,t in tasks if s==split])
        write_jsonl(out/('generation' if split=='fit' else 'evaluation')/f'g0_direct_{split}_queue.jsonl',[x for x in queue if x['split']==split])
    write_jsonl(out/'evaluation/target_acceptance.private.jsonl',evaluator)
    write_jsonl(out/'review/long_context_recheck.jsonl',[dict(example_id=x['example_id'],messages=x['messages'],chosen=x['chosen'],
        rejected=x['rejected'],accepted='',reason='',reviewer='') for x in exports if x['source_type']!='L3'])
    write_jsonl(out/'length_checks.jsonl',long_checks)
    forbidden=sorted(set(splits['owners']['diag']+splits['owners']['select']+splits['owners']['tune']+splits['owners']['excluded']))
    (out/'forbidden_owners.txt').write_text('\n'.join(forbidden)+'\n')
    summary=dict(amendment='researcher 2026-12-02 five clarifications',fit_n=sum(x['split']=='fit' for x in exports),
        tune_n=sum(x['split']=='tune' for x in exports),source_counts={s:dict(Counter(x['target_origin'] for x in exports if x['split']==s)) for s in ('fit','tune')},
        g0_self_distilled_accepted=0,g0_queue_counts={s:dict(Counter(x['source_type'] for x in queue if x['split']==s)) for s in ('fit','tune')},
        long_evidence_n=len(long_checks),long_evidence_range=[min(x['native_evidence_tokens'] for x in long_checks),max(x['native_evidence_tokens'] for x in long_checks)],
        evidence_counter='max(Qwen35 native, Gemma4 native); identical to B deployment',
        at_least_95pct_8192_evidence_n=sum(x['native_evidence_tokens']>=.95*8192 for x in long_checks),
        long_sequence_range=[min(x['native']['max_sequence_tokens'] for x in long_checks),max(x['native']['max_sequence_tokens'] for x in long_checks)],
        long_context_semantically_ready=0,training_ready=False,
        blockers=['G0 preferred targets not generated/checked','long context labels need source review','fit total <1200','verified L2 groups <500'],
        training_max_sequence=12000,implicit_4096_fallback=False,training_required_evidence_budget=8192,
        smoke='B: approved 20-step smoke on real ~8k evidence sequences; may use gradient checkpointing; report measured OOM/VRAM/throughput; researcher decides if not fitting',
        dselect_reader_reporting=dict(G0='method:A',G1='method:E',G2='method:B',same_selector='S0',
            required=['strict format failure rate','finish_reason=length rate','actual output_tokens','64-token violations and missing metadata']),
        first_week_selector_reporting='B: S0/S1/S2 GPU batch throughput, batch size, candidate length distribution, warmup, cache state, elapsed seconds, GPU seconds, candidate/task denominators; estimate full test runtime from measured stages',
        model_calls=0,training_steps=0,paid_calls=0,formal_test_read=False)
    write_json(out/'HANDOFF_SUMMARY.json',summary)
    write_json(out/'data_manifest.json',dict(input_training_manifest_sha256=sha_file(training_root/'data_manifest.json'),
        authority_commit='a8852ac157f94f619dae5485e7b60eb0d3fbb936',shared_execution_sha=None,
        artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary
