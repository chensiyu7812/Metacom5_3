"""A-side reviewed supervision and CPU native-token diagnostics, no model loading."""
from collections import Counter, defaultdict
from dataclasses import replace
import csv
import json
from pathlib import Path
import re

from .resource_learning import (AUTHORITY, SEED, VERSION, jsonl, new_output, stable_order,
    history_records, evidence_text, validate_training)
from .contracts import digest, text_hash, RuntimeTask
from .personamem import sha_file, write_json, write_jsonl
from .history import HistoryResolver
from ..agent import reply_protocol as RP


def native_counts(tokenizer, messages, chosen, rejected=None):
    ids=list(tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,
        enable_thinking=False,return_dict=False))
    eot=tokenizer.convert_tokens_to_ids('<|im_end|>')
    if eot!=248046: raise ValueError('unexpected Qwen native turn-end')
    bodies=[tokenizer.encode(t,add_special_tokens=False)+[eot] for t in [chosen]+([rejected] if rejected else [])]
    if any(set(b[:-1])&set(tokenizer.all_special_ids) for b in bodies):raise ValueError('special token in target')
    return dict(prompt_tokens=len(ids),chosen_tokens=len(bodies[0]),rejected_tokens=len(bodies[1]) if rejected else 0,
        max_sequence_tokens=len(ids)+max(map(len,bodies)),native_turn_end=eot,prompt_ids_sha256=digest(ids),
        chosen_ids_sha256=digest(ids+bodies[0]))


def make_example(packet, records, query, chosen, tokenizer, *, kind, suffix,
                 group=None, rejected=None, anchor=None, basis='', contrast=None):
    if not records: raise ValueError('no actual delivered source')
    if any(r.owner_id!=packet['owner_id'] for r in records):raise ValueError('cross-owner evidence')
    if len({r.source_id for r in records})!=len(records):raise ValueError('duplicate source IDs')
    messages=[dict(role='system',content=RP.SYSTEM),dict(role='user',content=
        evidence_text(records)+'\n\nCurrent request from the user:\n'+query)]
    result=dict(schema='naa-resource-learning-training-v1',example_id=packet['task_id']+'-'+suffix,
        group_id=group or packet['task_id'],owner_id=packet['owner_id'],family_id=packet['family_id'],
        split=packet['partition'],messages=messages,chosen=chosen,rejected=rejected,pair_mask=bool(rejected),
        source_ids=[r.source_id for r in records],source_type=kind,anchor=anchor,contrast_type=contrast,
        provenance=dict(source_task_id=packet['task_id'],source_row=packet['source_row'],source_split='train',
            revision='ed956dea41521fc4499acbc63f966e0fd3c053ba',source_file_sha256=packet['legal_history_sha256'],
            delivered=[r.to_dict() for r in records],original_target_sha256=text_hash(packet['official_chosen']),
            construction='current task edited; original evidence unchanged' if kind=='L2' else 'bounded source-grounded target; official answer not blindly copied'),
        verification=dict(accepted=True,reviewer='A AI source review',independent_human=False,basis=basis,
            actual_delivered_evidence_checked=True),messages_sha256=digest(messages))
    result['native']=native_counts(tokenizer,messages,chosen,rejected)
    result['training_role']='supplemental_source_target; long evidence export and G0 self-distillation pending'
    return result


def materialize(packet_root, census_root, reviews_path, esconv, esconv_splits, tokenizer, out):
    out=new_output(out);packet_root=Path(packet_root);census_root=Path(census_root)
    packets=jsonl(packet_root/'evaluation/training_candidates.private.jsonl');by={p['task_id']:p for p in packets}
    reviews=json.loads(Path(reviews_path).read_text());examples=[];rejects=[]
    def records_for(packet):
        if sha_file(packet['legal_history_file'])!=packet['legal_history_sha256']:raise ValueError('source changed')
        _,records=history_records(packet['legal_history_file'],packet['owner_id'].split(':')[1],packet['history_id'])
        ids={s['source_id'] for s in packet['source_spans']}
        return [r for r in records if r.source_id in ids]
    for review in reviews['positive_reviews']:
        p=by[review['task_id']]
        examples.append(make_example(p,records_for(p),p['query'],review['chosen'],tokenizer,
            kind='L1',suffix='positive',basis=review['basis']))
    for g in reviews['boundary_groups']:
        p=by[g['task_id']];records=records_for(p);group=p['task_id']+'-boundary'
        stem='Write a one-sentence weekend invitation to a friend. '
        qa=stem+'Include the activity described in my earlier account.'
        qb=stem+'Do not mention any activity described in my earlier account; keep the invitation general.'
        for anchor,query,pos,neg in [('a',qa,g['specific'],g['general']),('b',qb,g['general'],g['specific'])]:
            examples.append(make_example(p,records,query,pos,tokenizer,kind='L2',suffix='boundary-'+anchor,
                group=group,rejected=neg,anchor=anchor,contrast='current_boundary',
                basis='Constructed task-boundary flip; '+g['fact']+'. Both endpoints inspected; no new historical fact.'))
    g=reviews['subject_group'];p=by[g['task_ids'][0]]
    sources=[by[t] for t in g['task_ids']]
    if len({x['owner_id'] for x in sources})!=1:raise ValueError('subject group crosses owner')
    records=sorted({r.source_id:r for x in sources for r in records_for(x)}.values(),key=lambda r:r.order)
    for anchor in ('a','b'):
        examples.append(make_example(p,records,g['query_'+anchor],g['chosen_'+anchor],tokenizer,kind='L2',
            suffix='subject-'+anchor,group=p['task_id']+'-subject',rejected=g['rejected_'+anchor],anchor=anchor,
            contrast='subject',basis=g['basis']))
    # Existing ESConv public train, existing EvoEmo exclusions, one response per dialogue.
    dialogues=json.loads(Path(esconv).read_text());manifest=jsonl(esconv_splits)
    selected=[];risk=re.compile(r'suicid|kill myself|self.harm|overdose',re.I)
    for entry in stable_order([m['dialogue_id'] for m in manifest if m['split']=='train' and not m['excluded_for_evoemo_overlap']],'esconv-dialogues'):
        m=next(m for m in manifest if m['dialogue_id']==entry);dialog=dialogues[m['index']]['dialog'];valid=[]
        for i,turn in enumerate(dialog):
            if turn['speaker']!='supporter' or i==0 or dialog[i-1]['speaker']!='seeker' or not 8<=len(turn['content'].split())<=100:continue
            msgs=[dict(role='system',content=RP.SYSTEM)]+[dict(role='user' if t['speaker']=='seeker' else 'assistant',content=t['content']) for t in dialog[:i]]
            if risk.search(json.dumps([msgs,turn['content']])):continue
            n=native_counts(tokenizer,msgs,turn['content'])
            valid.append((i,msgs,n))
        if not valid:continue
        i=stable_order([x[0] for x in valid],entry)[0];_,msgs,n=next(v for v in valid if v[0]==i)
        selected.append(dict(schema='naa-resource-learning-training-v1',example_id=entry+f'-t{i}',group_id=entry,
            owner_id=entry,family_id=entry,split='fit' if len(selected)<400 else 'tune',messages=msgs,
            chosen=dialog[i]['content'],rejected=None,pair_mask=False,source_ids=[f'{entry}:t{j}' for j in range(i)],
            source_type='L3',anchor=None,contrast_type=None,provenance=dict(source='ESConv',source_split='project-defined train; not official',
                dialogue_id=entry,source_index=m['index'],response_index=i,source_sha256=sha_file(esconv),split_sha256=sha_file(esconv_splits),
                context_sha256=digest(dialog[:i]),target_sha256=text_hash(dialog[i]['content']),situation_and_survey_excluded=True),
            verification=dict(accepted=True,reviewer='original ESConv response; mechanical source/prefix checks',
                independent_human=False,expert_gold=False,semantic_helpfulness_certified=False),messages_sha256=digest(msgs),native=n))
        if len(selected)==440:break
    examples+=selected;summary=validate_training(examples)
    for split,name in [('fit','training_fit.jsonl'),('tune','training_tune_private.jsonl')]:
        write_jsonl(out/('training' if split=='fit' else 'evaluation')/name,[x for x in examples if x['split']==split])
    # Full machine census with separate unresolved semantic status, never label from metadata.
    reviewed={x['task_id']:x for x in reviews['review_rejections']};l2_rows=[]
    for p in packets:
        types=[];c=p['categories']
        if c['who']=='others':types.append('subject')
        if c['updated']=='True' or p['prev_pref_present']:types+=['temporal_candidate','current_boundary']
        for kind in types:
            reason='Metadata is candidate discovery only; not semantic proof.'
            if c['sensitive_info']=='True' or c['pref_type'] in {'health_and_medical_conditions','therapy_background','sensitive_info'}:status='sensitive_exclusion'
            elif p['direct_status']=='ambiguous':status='ambiguous'
            elif p['direct_status']!='located_unique':status='unlocatable'
            elif kind in {'temporal_candidate','current_boundary'} and any(
                r['speaker']=='user' and re.match(r'^(?:Please )?[Ff]orget\b',r['original_text'].strip()) for r in p['direct_records']):
                status='evidence_insufficient' if kind=='temporal_candidate' else 'one_way'
                reason=('Located span explicitly requests forgetting; it does not supply a verified new preference value. '
                    'One boundary direction only; no bidirectional response pair is certified by this structural check.')
            elif p['task_id'] in reviewed:
                status=reviewed[p['task_id']]['status'];reason=reviewed[p['task_id']]['reason']
            else:status='semantic_review_pending'
            l2_rows.append(dict(task_id=p['task_id'],split=p['partition'],contrast_type=kind,status=status,
                source_spans=p['source_spans'],reason=reason))
    l2_groups={x['group_id']:x for x in examples if x['source_type']=='L2'}
    statuses=('bidirectional','one_way','unlocatable','evidence_insufficient','ambiguous','sensitive_exclusion','semantic_review_pending')
    l2=dict(schema=VERSION,training_side_candidates=len(packets),candidate_counts={kind:{s:sum(x['status']==s and x['contrast_type']==kind for x in l2_rows) for s in statuses} for kind in ('subject','temporal_candidate','current_boundary')},
        verified_bidirectional_groups=len(l2_groups),verified_by_type=dict(Counter(x['contrast_type'] for x in l2_groups.values())),
        natural_unedited_bidirectional_groups=0,constructed_task_groups=len(l2_groups),temporal_verified_groups=0,
        review_exhaustive=False,limit='pending cases are not proved impossible; accepted count is a lower bound, not corpus capacity',
        decision='below 500 verified: inspect the single allowed MemCalib general-assistance source; do not start G2/S2 or manufacture pairs',
        human_reviews_completed=0,updated_is_fact_reversal=False)
    write_json(out/'l2_census.json',l2);write_jsonl(out/'evaluation/l2_census.private.jsonl',l2_rows)
    write_json(out/'evaluation/source_reviews.private.json',reviews)
    # Fixed 80 example audit: all first-batch L1/L2 plus deterministic L3 fill.
    audit=[x for x in examples if x['source_type']!='L3']
    audit += [next(x for x in selected if x['example_id']==eid) for eid in stable_order([x['example_id'] for x in selected],'audit80')[:80-len(audit)]]
    fields=['review_id','source_type','source_context','current_request','response_A','response_B','support_A','support_B','both_directions_valid','reason','reviewer_id']
    key=[];blind=[]
    for idx,x in enumerate(audit):
        swap=bool(int(digest([SEED,x['example_id']])[-1],16)%2);a,b=(x.get('rejected') or '',x['chosen']) if swap else (x['chosen'],x.get('rejected') or '')
        rid=f'RL-AUDIT-{idx+1:03d}';blind.append(dict(review_id=rid,source_type=x['source_type'],source_context=json.dumps(x['messages'][:-1],ensure_ascii=False),
            current_request=x['messages'][-1]['content'],response_A=a,response_B=b,support_A='',support_B='',both_directions_valid='',reason='',reviewer_id=''))
        key.append(dict(review_id=rid,example_id=x['example_id'],chosen_side='B' if swap else 'A',group_id=x['group_id']))
    for reviewer in ('reviewer_a','reviewer_b'):
        path=out/'review'/f'{reviewer}_80.csv';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(blind)
    write_jsonl(out/'evaluation/blind_key.private.jsonl',key)
    summary.update(accepted_fit=dict(Counter(x['source_type'] for x in examples if x['split']=='fit')),
        accepted_tune=dict(Counter(x['source_type'] for x in examples if x['split']=='tune')),l2_groups=len(l2_groups),
        audit_n=len(audit),independent_human_reviews=0,training_authorized=False,actual_training_steps=0,
        g1_minimum_1200_met=sum(x['split']=='fit' for x in examples)>=1200,
        max_native_sequence=max(x['native']['max_sequence_tokens'] for x in examples),
        native_token_totals={s:sum(x['native']['max_sequence_tokens'] for x in examples if x['split']==s) for s in ('fit','tune')})
    write_json(out/'TRAINING_SUMMARY.json',summary)
    write_json(out/'data_manifest.json',dict(schema=VERSION,authority_commit=AUTHORITY,review_sha256=sha_file(reviews_path),
        packet_freeze_sha256=sha_file(packet_root/'FREEZE.json'),census_freeze_sha256=sha_file(census_root/'FREEZE.json'),
        artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()},
        source_license=dict(PersonaMem='CC-BY-4.0',ESConv='upstream research-only usage; no redistribution here'),
        runtime_private_separation='separate directories; same-account filesystem is not a security boundary'))
    return summary
