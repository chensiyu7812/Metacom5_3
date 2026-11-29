#!/usr/bin/env python3
"""One immutable final reply-supervision build; actual B1 and train-only Direct kept distinct."""
import argparse,json,os
from pathlib import Path
from collections import Counter,defaultdict
from functools import lru_cache
from metacom_pm.need_aware.data.contracts import RuntimeTask,digest
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.data.personamem import write_json,write_jsonl,sha_file
from metacom_pm.need_aware.memory.writer import MemoryWriter,write_for_task
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.agent import behavior
from metacom_pm.need_aware.runtime.models import NativeTokenizer,QWEN35
from metacom_pm.need_aware.evaluation.system_v2 import quantiles

VERSION='naa-official-reply-final-source-repair-v1'
# Existing reviewed replies whose own content is generic despite source alignment.
OLD_GENERIC={'pm2-train-08868-generation','pm2-train-06733-generation','pm2-train-04670-generation'}
OLD_ALIGNED={'pm2-train-16861-generation','pm2-train-05819-generation','pm2-train-00919-generation'}
# Preserve old decisions in their original file; this final pass narrows these assertions.
OLD_WEAK={'pm2-train-05385-generation','pm2-train-11024-generation','pm2-train-11726-generation'}


def run(a):
    os.umask(0o077);root=Path(a.repair);original=Path(a.original);out=root/'release'
    if out.exists():raise FileExistsError('single final repair already built')
    candidates=jsonl(root/'evaluation/CANDIDATES.private.jsonl')
    allocation=json.loads((original/'ALLOCATION.json').read_text());allowed=allocation['original_split']
    reviews={};inputs={}
    for name in ('review50','support96'):
        p=original/name/'ANNOTATIONS.private.jsonl';inputs[str(p)]=sha_file(p)
        for r in jsonl(p):
            status=r['positive_support'];tid=r['task_id']
            status={'current_request_supported_generic_reply':'current_request_generic','supported_candidate':'source_supported'}.get(status,status)
            if tid in OLD_GENERIC:status='current_request_generic'
            if tid in OLD_WEAK:status='official_weak'
            reviews[tid]={**r,'positive_support':status,'history_dependent_content':status=='source_supported' and tid not in OLD_ALIGNED,
                'annotation_source':str(p),'annotation_file_sha256':sha_file(p),'inherited_review':True,
                'final_pass_note':'Original semantic audit reused; actual source delivery repaired. Generic alignment not counted as historical dependence; three overstrong personal assertions held weak.'}
    p=root/'evaluation/ANNOTATIONS.private.jsonl';inputs[str(p)]=sha_file(p)
    for r in jsonl(p):reviews[r['task_id']]={**r,'annotation_source':str(p),'annotation_file_sha256':sha_file(p),'inherited_review':False}
    resolver=HistoryResolver(a.runtime);writer=MemoryWriter();native=NativeTokenizer(QWEN35)
    count=lru_cache(maxsize=12000)(native.count)
    @lru_cache(maxsize=4)
    def get_store(task_json):return write_for_task(resolver,writer,RuntimeTask.from_dict(json.loads(task_json)))
    rows=defaultdict(list);audits=[];counts=Counter();before=defaultdict(Counter);after=defaultdict(Counter);token_rows=[]
    owner_before=defaultdict(set);owner_after=defaultdict(set)
    oldeligible={r['example_id'] for split in ('fit','tune') for r in jsonl(original/f'joint_release/supervision/{split}.private.jsonl')}
    for c in candidates:
        t=RuntimeTask.from_dict(c['runtime_task']);part=c['split'];tid=t.task_id
        if t.persona_group not in allowed[part]:raise ValueError('owner split changed')
        owner_before[part].add(t.persona_group);before[part][c['category']['pref_type']]+=1
        if sha_file(c['b1_file'])!=c['b1_sha256']:raise ValueError('actual frozen B1 changed')
        supply=json.loads(Path(c['b1_file']).read_text())
        if supply['task_sha256']!=c['old_task_sha256']:raise ValueError('B1 identity changed')
        b1=set(supply['trace']['delivered_ids']);direct={s['source_id'] for s in c['direct_spans']}
        review=reviews.get(tid);status=review['positive_support'] if review else 'unreviewed_official_weak_candidate'
        admit=bool(review and status in ('source_supported','current_request_generic') and part in ('fit','tune'))
        reason=status if part!='development' else 'development_owner_never_training'
        audit=dict(task_id=tid,owner=t.persona_group,history_family=t.source_family,split=part,category=c['category'],
            source_row=c['source_row'],source_revision=c['source_revision'],positive_sha256=digest(c['positive']),negatives_sha256=digest(c['negatives']),
            support_status=status,review=review,source_support_not_unique_truth=True,direct_status=c['direct_status'],direct_is_not_semantic_label=True,
            actual_b1_sha256=c['b1_sha256'],b1_ids=sorted(b1),direct_ids=sorted(direct),b1_covers_direct=bool(direct) and direct<=b1,
            missing_direct_in_b1=sorted(direct-b1),b1_input_tokens=supply['input_tokens'],admitted=False,reason=reason,
            previous_candidate_eligible=tid in oldeligible,history_dependent_content=review.get('history_dependent_content',False) if review else False,
            pair_negative_indices=[])
        if admit:
            store=get_store(json.dumps(t.to_dict(),sort_keys=True));by=store.by_id()
            mandatory=set(review['checked_source_ids'])|direct
            if not mandatory<=set(by):raise ValueError('review uses nonlegal source')
            for s in c['direct_spans']:
                u=by[s['source_id']]
                if u.coordinates!=s['coordinates'] or u.original_text_sha256!=s['original_text_sha256']:raise ValueError('Direct source coordinate/hash changed')
            # All original Direct and checked source turns, plus one adjacent message each side.
            orders={by[k].order+j for k in mandatory for j in (-1,0,1)}
            mandatory|={u.unit_id for u in store.units if u.order in orders}
            priority=[by[k] for k in sorted(mandatory,key=lambda k:by[k].order)]
            priority += [by[k] for k in supply['trace']['delivered_ids'] if k not in mandatory]
            packed=R.pack(priority,count,8192)
            delivered={u.unit_id for u in packed.units}
            if not mandatory<=delivered:
                admit=False;audit['reason']='mandatory_source_context_exceeds_8192_no_truncation'
            else:
                messages,trace=behavior.build('U0',t,store,packed,recall_suffix=False)
                positive_tokens=native.count(c['positive'])+1
                prompt_tokens=len(native.chat_ids(messages))
                pairs=review.get('pair_negative_indices',[])[:1] # fixed one relation, no loss search
                if any(i not in range(3) or c['negatives'][i]==c['positive'] for i in pairs):raise ValueError('invalid negative')
                negative_tokens=native.count(c['negatives'][pairs[0]])+1 if pairs else 0
                if prompt_tokens+max(positive_tokens,negative_tokens)>12000:
                    admit=False;audit['reason']='native_sequence_over_capacity_no_truncation'
                else:
                    inputrow=dict(task_id=tid,messages=messages,source_records=[u.to_dict() for u in packed.units],
                        input_tokens=prompt_tokens,evidence_tokens=packed.tokens,supply='train_only_Direct_context_plus_actual_B1',
                        actual_b1_sha256=c['b1_sha256'],actual_b1_ids=sorted(b1),mandatory_source_ids=sorted(mandatory),
                        training_only=True,deployable_direct=False,task_sha256=digest(t.to_dict()))
                    target=out/'training_inputs'/f'{tid}.json';write_json(target,inputrow)
                    row=dict(example_id=tid,group_id=tid,owner_id=t.persona_group,history_family=t.source_family,split=part,
                        messages=messages,chosen=c['positive'],rejected=[c['negatives'][i] for i in pairs],
                        provenance=dict(schema=VERSION,plumbing=False,source_row=c['source_row'],revision=t.dataset_revision,
                            history_sha256=t.history_sha256,source_reply_sha256=digest(c['positive']),source_negative_sha256=digest(c['negatives']),
                            original_request_sha256=digest(t.user_query),runtime_sha256=sha_file(target),
                            delivered_ids=trace['delivered_ids'],delivered_text_sha256=[u.original_text_sha256 for u in packed.units],
                            positive_status=status,history_dependent_content=audit['history_dependent_content'],negative_indices=pairs,
                            negative_relation='reviewed dataset-relative provenance/permission relation; not absolute harm or falsehood',
                            renderer=behavior.BEHAVIOR_VERSION,recall_suffix=False,class_weight=1.,
                            supply='train_only_Direct_context_plus_actual_B1',inference_uses_B1_without_Direct=True,
                            annotation_sha256=digest(review),training_authorized=False))
                    rows[part].append(row);audit.update(admitted=True,pair_negative_indices=pairs,training_input_sha256=sha_file(target),
                        delivered_ids=trace['delivered_ids'],mandatory_source_ids=sorted(mandatory),b1_ids_retained=len(delivered&b1))
                    after[part][c['category']['pref_type']]+=1;owner_after[part].add(t.persona_group)
                    token_rows.append(dict(task_id=tid,split=part,prompt_tokens=prompt_tokens,evidence_tokens=packed.tokens,
                        chosen_tokens=positive_tokens,rejected_tokens=negative_tokens,sequence_tokens=prompt_tokens+max(positive_tokens,negative_tokens)))
        counts[part+':'+audit['reason']]+=1;audits.append(audit)
    from metacom_pm.need_aware.runtime.training import validate_reply,group_order
    forbidden=set(allowed['development'])|set(allocation['wp3_owners'])|set(allocation['wp4_reserve_owners'])
    for part in ('fit','tune'):
        rows[part]=group_order(rows[part],20261129)
        validate_reply(rows[part],forbidden_owners=forbidden)
        write_jsonl(out/f'supervision/{part}.private.jsonl',rows[part])
    if {r['owner_id'] for r in rows['fit']}&{r['owner_id'] for r in rows['tune']}:raise ValueError('fit/tune owner overlap')
    write_jsonl(out/'audit/SOURCE_AUDIT.private.jsonl',audits);write_jsonl(out/'audit/TOKEN_LENGTHS.private.jsonl',token_rows)
    reviewed=[x for x in audits if x['admitted'] and not x['previous_candidate_eligible']]
    # Fixed source audit subset of newly admitted items, not an output-based quality selection.
    sample=[]
    for status in ('source_supported','current_request_generic'):
        sample.extend(sorted([x for x in reviewed if x['support_status']==status],key=lambda r:digest(['new-admission-audit',r['task_id']]))[:4])
    write_jsonl(out/'audit/NEW_ADMISSION_SAMPLE.private.jsonl',sample)
    summary=dict(protocol=VERSION,official_candidates=len(candidates),original_owner_split={k:len(v) for k,v in allowed.items()},
        before_categories={k:dict(v) for k,v in before.items()},after_categories={k:dict(v) for k,v in after.items()},
        before_owners={k:len(v) for k,v in owner_before.items()},after_owners={k:len(v) for k,v in owner_after.items()},
        positives={k:len(v) for k,v in rows.items()},
        history_supported={part:sum(x['admitted'] and x['split']==part and x['support_status']=='source_supported' for x in audits) for part in ('fit','tune')},
        history_dependent={part:sum(x['admitted'] and x['split']==part and x['history_dependent_content'] for x in audits) for part in ('fit','tune')},
        credible_ranking_rows={k:sum(bool(x['rejected']) for x in v) for k,v in rows.items()},
        restored_from_old_supply_mask=len([x for x in reviewed if x['review']['inherited_review']]),newly_reviewed_candidates=60,
        disposition_counts=dict(counts),native_token_lengths={part:{key:quantiles([x[key] for x in token_rows if x['split']==part]) for key in ('prompt_tokens','evidence_tokens','chosen_tokens','sequence_tokens')} for part in ('fit','tune')},
        max_sequence_tokens=max((x['sequence_tokens'] for x in token_rows),default=0),
        actual_b1_direct_full_coverage=sum(x['b1_covers_direct'] for x in audits),
        source_review_methods='existing 50+96 and one new fixed 60 source review, same Codex A; no independent human validation',
        ordinary_positive_vs_pair_fairness='same messages, positives, order seed 20261129 and unit weights; candidate ranking one checked negative maximum; no training executed',
        token_identity=dict(model=QWEN35.model_id,revision=QWEN35.revision,files={f:sha_file(Path(QWEN35.path)/f) for f in ('tokenizer.json','tokenizer_config.json','chat_template.jinja') if (Path(QWEN35.path)/f).exists()}),
        no_hidden_persona=True,no_gold_in_inputs=True,old_assets_modified=False,source_inputs_sha256=inputs)
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'TRAINING_DISPOSITION.json',dict(protocol=VERSION,authorized=False,U3='stopped_this_round',
        U2='materials_retained_no_training_resource_request_this_round',
        reason='Source-supported signal improves after legal context delivery, but few owner-clustered examples and sparse ranking concentrate on generic/attribution/permission cases. No credible budgeted general-memory behavior effect test follows from this small reviewed set. Prioritize full Agent run; no third rebuild.',
        positives=summary['positives'],history_dependent=summary['history_dependent'],ranking=summary['credible_ranking_rows'],
        old_U2U3_application='superseded_not_executable',training_runs=0))
    write_json(out/'FREEZE.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()},authorized=False))
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('repair','original','runtime'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
