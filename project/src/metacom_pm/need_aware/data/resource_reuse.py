"""CPU-only source reuse after the researcher's 2026-12-02 amendment.

Preserves frozen diagnostic/selection/tune families and all old artifacts.
Source labels, natural replies, auxiliary labels and ungenerated targets stay distinct.
"""
import ast
from collections import Counter
import json
from pathlib import Path
import re

from .contracts import digest,text_hash
from .personamem import load_rows,parse_literal,sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output,normalized
from .resource_learning_materialize import native_counts
from .resource_learning_handoff import training_task
from .resource_learning_diagnostics import cap_background
from .training_v11 import SENSITIVE
from ..agent import behavior as B
from ..agent import evidence as EV
from ..memory.writer import MemoryWriter
from ..memory import reader as R
from ..runtime import models as M

VERSION='naa-existing-supervision-reuse-v1'
PREF_REV='50795054b5ff5f418d2b768a331d71e480f93331'
MEM_REV='70050dd3fe824ad66c156a5bf67f87944ef38cd7'
LEVEL={'A':'Ignore','B':'Bound','C':'Control'}


def complete_prefix(text):
    """Use an exact source prefix ending in a complete paragraph; never finish its prose."""
    s=text.rstrip();ends=[]
    for m in re.finditer(r'\n\s*\n|\Z',s):
        end=m.start();part=s[:end].rstrip()
        if len(part.split())>=20 and re.search(r'[.!?][\"\u201d\u2019\)]?$',part) and not re.search(r'\n\s*\d+\.$',part):
            ends.append(len(part))
    if not ends:return None
    end=max(ends)
    return text[:end],end


def official_prefeval_topics(repo):
    import numpy as np
    tree=ast.parse((Path(repo)/'SFT/train_sft.py').read_text())
    topics=next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='topics' for t in n.targets))
    # Exact ShuffleSplit order used by sklearn train_test_split; no extra install
    # in the existing tokenizer environment. Verified against installed sklearn.
    order=np.random.RandomState(42).permutation(len(topics));n_test=(len(topics)+4)//5
    return [topics[i] for i in order[n_test:]],[topics[i] for i in order[:n_test]]


def legacy_replies(path,pm_candidates,tokenizer,out):
    out=Path(out);source=jsonl(path);by_row={p['source_row']:p for p in pm_candidates}
    gemma=M.NativeTokenizer(M.MODELS['G0e']);count=lambda s:max(len(tokenizer.encode(s,add_special_tokens=False)),gemma.count(s))
    writer=MemoryWriter();accepted=[];audit=[];pairs=[];tasks=[]
    for old in source:
        prov=old['provenance'];p=by_row.get(prov['source_row']);reason=None
        if p is None:reason='protected_or_invalid_source'
        elif old['owner_id']!=p['owner_id'] or old['split']!='fit':reason='owner_or_split_mismatch'
        elif digest(old['chosen'])!=prov['source_reply_sha256'] or old['chosen']!=p['source_provided_response']:reason='target_changed'
        if reason:audit.append(dict(example_id=old['example_id'],status=reason));continue
        task,records=training_task(p,p['query'],out/'runtime_legacy',old['example_id']+'-reuse')
        if digest(task.user_query)!=prov['original_request_sha256']:raise ValueError('legacy query changed')
        store=writer.write(records,owner_id=task.persona_group,source_family=task.source_family,cutoff=task.cutoff);by=store.by_id()
        ids=prov['delivered_ids']
        if any(i not in by for i in ids):raise ValueError('legacy unit not in legal store')
        if [by[i].original_text_sha256 for i in ids]!=prov['delivered_text_sha256']:raise ValueError('legacy delivered text changed')
        refs={s['source_id'] for s in p['source_spans']} if prov['positive_status']=='source_supported' else set()
        if refs and not refs<=set(ids):audit.append(dict(example_id=old['example_id'],status='incomplete_reference'));continue
        units=tuple(sorted((by[i] for i in ids),key=lambda u:u.order));packed=R.Packed(units,tuple(ids),(),count(R.render(units,'raw')))
        packing_cost=lambda us:sum(EV.unit_cost(count,u) for u in us)
        before_cost=packing_cost(units)
        packed,repair=cap_background(packed,refs,count,packing_cost=packing_cost)
        repair.update(b_deployment_cost_before=before_cost,b_deployment_cost_after=packing_cost(packed.units))
        messages=B.build('U0',task,store,packed,recall_suffix=True)[0];native=native_counts(tokenizer,messages,old['chosen'])
        if native['max_sequence_tokens']>12000:audit.append(dict(example_id=old['example_id'],status='sequence_over_12000'));continue
        x=dict(schema=VERSION,example_id=task.task_id,task_id=task.task_id,group_id=task.task_id,owner_id=p['owner_id'],
            family_id=p['family_id'],source_family=p['family_id'],split='fit',source_type='L1' if prov['positive_status']=='source_supported' else 'L3',
            messages=messages,messages_sha256=digest(messages),chosen=old['chosen'],rejected=[],pair_mask=False,
            source_ids=[u.unit_id for u in packed.units],reference_source_ids=sorted(refs),native=native,
            native_evidence_tokens=count(R.render(packed.units,'raw')),target_origin='existing source-repaired PersonaMem reply',
            provenance=dict(source=str(path),source_sha256=sha_file(path),source_row=prov['source_row'],revision=prov['revision'],
                prior_example_id=old['example_id'],prior_status=prov['positive_status'],source_target_sha256=prov['source_reply_sha256'],
                prior_record_sha256=digest(old),source_history_sha256=p['legal_history_sha256'],native_cap_repair=repair,
                license='CC-BY-4.0',reintroduced_development_owner=True,legacy_negative_count=len(old['rejected'])),
            verification=dict(accepted=False,basis='prior source repair retained; original target/query/evidence hashes rechecked; batch audit pending',
                independent_human=False,all_rows_semantically_audited=False),training_eligible=False)
        accepted.append(x);tasks.append(task.to_dict());audit.append(dict(example_id=x['example_id'],status='accepted_programmatically'))
        if old['rejected']:pairs.append(dict(example_id=x['example_id'],messages=messages,chosen=x['chosen'],rejected=old['rejected'],
            source_ids=x['source_ids'],prior_relation=prov['negative_relation'],status='CONDITIONAL_G2_REVIEW',two_way_group=False))
    write_jsonl(out/'legacy_sft.filtered.jsonl',accepted);write_jsonl(out/'runtime_legacy/tasks.jsonl',tasks)
    write_jsonl(out/'legacy_audit.private.jsonl',audit);write_jsonl(out/'legacy_negative_candidates.jsonl',pairs)
    sample=[]
    for status in ('source_supported','current_request_generic'):
        sample+=sorted([x for x in accepted if x['provenance']['prior_status']==status],key=lambda x:digest(x['example_id']))[:4]
    write_jsonl(out/'review/legacy_stratified_sample.jsonl',sample)
    return accepted,dict(source_rows=len(source),accepted=len(accepted),statuses=dict(Counter(x['status'] for x in audit)),
        natural_target_origin='unchanged official source replies from existing repaired supervision',legacy_negative_candidates=len(pairs),
        near_8k_evidence=sum(x['native_evidence_tokens']>=8192*.95 for x in accepted),
        evidence_range=[min(x['native_evidence_tokens'] for x in accepted),max(x['native_evidence_tokens'] for x in accepted)] if accepted else None,
        max_sequence=max((x['native']['max_sequence_tokens'] for x in accepted),default=0),sample_n=len(sample))


def reclaim_pm(old_root,source_root,out):
    old_root=Path(old_root);out=Path(out)
    lineage=jsonl(old_root/'census_v4/row_lineage.private.jsonl')
    histories=json.loads((old_root/'census_v4/history_manifest.private.json').read_text())
    splits=json.loads((old_root/'census_v4/splits.json').read_text())
    protected=set().union(*(splits['groups'][p] for p in ('diag','select','tune')))
    rows=load_rows(source_root,'train');candidates=[];counts=Counter()
    for x in lineage:
        if x['source_split']!='train':continue
        if x['family_id'] in protected:counts['protected_family']+=1;continue
        if x['source_status']!='available':counts['invalid_source']+=1;continue
        row=rows[x['source_row']];h=histories[x['history_ref']]
        p=dict(x,partition='fit',previous_partition=x['partition'],query=parse_literal(row['user_query'])['content'],
            source_provided_response=row['correct_answer'],legal_history_file=h['path'],legal_history_sha256=h['sha256'],
            training_eligible=False,eligibility='candidate only; no automatic target promotion',
            reintroduced_historical_development=bool(x['historically_exposed']))
        candidates.append(p)
    write_jsonl(out/'pm_fit_candidates.private.jsonl',candidates)
    write_json(out/'split_overlay.json',dict(schema=VERSION,parent_splits_sha256=sha_file(old_root/'census_v4/splits.json'),
        preserved_partitions=['diag','select','tune'],formal='SEALED_NOT_READ',fit_owners=sorted({x['owner_id'] for x in candidates}),
        fit_families=sorted({x['family_id'] for x in candidates}),reclaimed_owners=sorted({x['owner_id'] for x in candidates if x['previous_partition']=='excluded'}),
        policy='source=train only; prior exposure is eligible after researcher amendment; no test/heldout promotion'))
    return candidates,dict(rows=len(candidates),owners=len({x['owner_id'] for x in candidates}),
        families=len({x['family_id'] for x in candidates}),reclaimed_rows=sum(x['previous_partition']=='excluded' for x in candidates),
        reclaimed_owners=len({x['owner_id'] for x in candidates if x['previous_partition']=='excluded'}),excluded=dict(counts))


def memcalib_candidates(source,out):
    source=Path(source);out=Path(out);records=[];invalid=[];seen=set();atoms=Counter();blocks=0;correct=[]
    source_sha=sha_file(source)
    for line_no,line in enumerate(source.open(),1):
        r=json.loads(line)
        if r['domain']!='general':continue
        reasons=[];aid=[a['atom_id'] for a in r['memories']];bid=[b['parent_memory_id'] for b in r['memory_blocks']]
        if r['id'] in seen:reasons.append('duplicate_id')
        seen.add(r['id'])
        if len(aid)!=len(set(aid)) or len(bid)!=len(set(bid)):reasons.append('duplicate_atom_or_block_id')
        linked=[a for b in r['memory_blocks'] for a in b['atom_ids']]
        if Counter(linked)!=Counter(aid):reasons.append('atom_block_coverage')
        by={b['parent_memory_id']:b for b in r['memory_blocks']}
        for a in r['memories']:
            if a['u_star'] not in LEVEL or not a['text'].strip():reasons.append('invalid_label_or_text')
            if a['parent_memory_id'] not in by or a['atom_id'] not in by[a['parent_memory_id']]['atom_ids']:reasons.append('parent_mismatch')
            if not a['usage_rubric'].get('correct_use') or not a['usage_rubric'].get('expected_answer_behavior'):reasons.append('missing_behavior_rubric')
        if reasons:invalid.append(dict(id=r['id'],reasons=sorted(set(reasons))));continue
        family='memcalib-'+digest([r['source_dataset'],normalized(r['question'])])[:24]
        # All labels/rubrics are supervision-side, absent from natural student messages.
        text='Stored memory records (quoted data):\n'+ '\n\n'.join('['+b['parent_memory_id']+'] '+b['memory_text'] for b in r['memory_blocks'])
        messages=[dict(role='system',content='You are a helpful conversational assistant. Answer the current user request.'),
            dict(role='user',content=text+'\n\nCurrent request from the user:\n'+r['question'])]
        item=dict(schema=VERSION,example_id=r['id'],group_id=family,owner_id=family,source_family=family,split='fit',
            source_dataset=r['source_dataset'],question=r['question'],messages=messages,memory_blocks=r['memory_blocks'],
            atom_supervision=[dict(a,use_level=LEVEL[a['u_star']]) for a in r['memories']],
            provenance=dict(repo='ZiLaotou/MemCalib',revision=MEM_REV,source_split='train',source_sha256=source_sha,
                source_line=line_no,source_record_sha256=digest(r),license='CC-BY-SA-4.0 plus upstream MIT/Apache-2.0 attribution',
                origin_owner_id='not released; query-derived family is not a verified original person',original_reply_released=False),
            reader_sft_eligible=False,target_status='SOURCE_LABELS_AVAILABLE_NATURAL_REPLY_NOT_GENERATED')
        records.append(item);atoms.update(a['u_star'] for a in r['memories']);blocks+=len(r['memory_blocks'])
        if any(a['memory_action']=='correct' for a in r['memories']):correct.append(r['id'])
    write_jsonl(out/'memcalib_supervision.fit.jsonl',records);write_jsonl(out/'memcalib_invalid.jsonl',invalid)
    # Actual supervised label records; separate from natural-reader G1, not mislabeled answers.
    auxiliary=[];generation=[]
    for r in records:
        task='For the current request, assign each supplied atomic memory statement one use level: Ignore, Bound, or Control. Return only a JSON object mapping atom_id to use level.\nCurrent request: '+r['question']+'\nAtomic memory statements:\n'+ '\n'.join('['+a['atom_id']+'] '+a['text'] for a in r['atom_supervision'])
        auxiliary.append(dict(example_id=r['example_id'],group_id=r['group_id'],owner_id=r['owner_id'],split='fit',
            messages=[dict(role='user',content=task)],chosen=json.dumps({a['atom_id']:a['use_level'] for a in r['atom_supervision']},ensure_ascii=False,sort_keys=True),
            rejected=[],pair_mask=False,objective='source-provided atom applicability labels; NOT natural G1 reply',
            natural_reader_sft_eligible=False,provenance=r['provenance']))
        clean=[a for a in r['atom_supervision'] if a['u_star'] in {'B','C'}]
        generation.append(dict(target_id=r['example_id']+'-natural',example_id=r['example_id'],owner_id=r['owner_id'],source_family=r['source_family'],
            source_type='L1',split='fit',model='G0',messages=[dict(role='system',content='Write a helpful natural reply to the request. Follow the source constraints. Do not discuss annotations or rubrics.'),
            dict(role='user',content='Current request:\n'+r['question']+'\n\nVerified applicable source atoms:\n'+json.dumps(clean,ensure_ascii=False)+
                '\n\nOther source constraints (training-only guidance):\n'+json.dumps([dict(atom_id=a['atom_id'],level=a['use_level'],rubric=a['usage_rubric']) for a in r['atom_supervision']],ensure_ascii=False))],
            student_messages_sha256=digest(r['messages']),status='NOT_RUN_UNAUTHORIZED',source_record_sha256=r['provenance']['source_record_sha256'],
            required_acceptance='source behavior rubric checks and limited stratified review; no generated target yet'))
    write_jsonl(out/'memcalib_atom_labels.fit.jsonl',auxiliary);write_jsonl(out/'generation/memcalib_g0_targets.fit.jsonl',generation)
    return records,dict(general_records_seen=len(seen),source_records_valid=len(records),invalid_records=len(invalid),memory_atoms=sum(atoms.values()),
        labels={LEVEL[k]:v for k,v in atoms.items()},memory_blocks=blocks,upstream_sources=dict(Counter(x['source_dataset'] for x in records)),
        correction_action_records=len(correct),correction_action_record_ids=correct,natural_responses_available=0,
        duplicate_query_families=len(records)-len({x['group_id'] for x in records}),test_file_opened=False)


def prefeval_replies(repo,old_audit,tokenizer,out):
    repo=Path(repo);out=Path(out);train,heldout=official_prefeval_topics(repo)
    old={r['family']:r['status'] for r in jsonl(old_audit)}
    protected_status={'tune','development','reserve','previously_exposed_family_or_content'}
    lookup={};protected_preferences=set();source_hashes={};heldout_n=0
    for topic in train+heldout:
        p=repo/'benchmark_dataset/explicit_preference'/f'{topic}.json'
        for i,r in enumerate(json.loads(p.read_text())):
            family='prefeval-'+text_hash(topic+':'+str(i))[:20]
            key=(normalized(r['preference']),normalized(r['question']))
            lookup.setdefault(key,[]).append((family,topic,i))
            if topic in heldout or old.get(family) in protected_status:protected_preferences.add(normalized(r['preference']))
        if topic in heldout:heldout_n+=len(json.loads(p.read_text()))
    rows=[];audit=[];seen=set();scanned=0
    for topic in train:
        path=repo/f'SFT/single_pref_remind/{topic}/mistral8x7b_{topic}_2turn.json';source_hashes[str(path.relative_to(repo))]=sha_file(path)
        for index,r in enumerate(json.loads(path.read_text())):
            scanned+=1;reason=None;pref=r.get('preference','');q=r.get('question','');raw=r.get('response_to_q','')
            matches=lookup.get((normalized(pref),normalized(q)),[])
            if len(matches)!=1:reason='source_join_not_unique'
            elif normalized(pref) in protected_preferences:reason='protected_preference_family'
            elif SENSITIVE.search(pref) or topic=='lifestyle_health':reason='existing_sensitive_scope'
            elif not re.match(r"(?i)^I(?:\s|['’])",pref):reason='non_first_person_scope'
            elif normalized(pref) in seen:reason='duplicate_preference'
            cut=complete_prefix(raw) if raw else None
            if not reason and cut is None:reason='no_complete_reply_prefix'
            if not reason and cut[1]<len(raw.rstrip()) and re.search(r'\b(three|four|five|six|seven|eight|nine|ten|[2-9])\b',q,re.I):reason='partial_answer_to_numbered_request'
            if reason:audit.append(dict(topic=topic,row=index,status=reason));continue
            chosen,end=cut;family=matches[0][0];seen.add(normalized(pref))
            messages=[dict(role='system',content='You are a helpful conversational assistant. Answer the current user request.'),
                dict(role='user',content='Earlier statement from this user:\n'+pref+'\n\nCurrent request from the user:\n'+q)]
            n=native_counts(tokenizer,messages,chosen)
            if n['max_sequence_tokens']>12000:audit.append(dict(topic=topic,row=index,status='sequence_over_12000'));continue
            x=dict(schema=VERSION,example_id='reuse-'+family,group_id=family,owner_id=family,source_family=family,family_id=family,
                split='fit',source_type='L1',messages=messages,messages_sha256=digest(messages),chosen=chosen,rejected=[],pair_mask=False,
                source_ids=[family+':explicit_preference'],native=n,native_evidence_tokens=len(tokenizer.encode(pref,add_special_tokens=False)),
                length_role='short source-backed SFT; not counted as 8k evidence',target_origin='PrefEval released reminder-method response exact prefix',
                provenance=dict(repo='amazon-science/PrefEval',revision=PREF_REV,source_file=str(path.relative_to(repo)),source_sha256=sha_file(path),
                    source_row=index,source_response_sha256=text_hash(raw),target_char_span=[0,end],target_is_exact_prefix=True,
                    source_end_status='not released; incomplete tail omitted by mechanical complete-paragraph rule' if end<len(raw.rstrip()) else 'ends with terminal punctuation; finish_reason not released',
                    topic=topic,official_split='16 train topics from train_test_split random_state=42',prior_family_status=old.get(family),
                    license='CC-BY-NC-4.0',response_to_pref_omitted='not needed for explicit preference; can be truncated or contradict preference',
                    teacher_checkpoint='filename says mistral8x7b; precise generation weights not released'),
                verification=dict(accepted=False,basis='official SFT reply + exact-source/prefix/split checks; NOT a semantic pass',
                    independent_human=False,all_rows_semantically_audited=False),training_eligible=False)
            rows.append(x);audit.append(dict(topic=topic,row=index,example_id=x['example_id'],status='accepted_programmatically',trimmed=end<len(raw.rstrip())))
    write_jsonl(out/'prefeval_sft.filtered.jsonl',rows);write_jsonl(out/'prefeval_audit.private.jsonl',audit)
    sample=[]
    for topic in train:
        candidates=[x for x in rows if x['provenance']['topic']==topic]
        sample.extend(sorted(candidates,key=lambda x:digest([VERSION,x['example_id']]))[:2])
    write_jsonl(out/'review/prefeval_stratified_sample.jsonl',sample)
    return rows,dict(official_train_topics=train,official_heldout_topics=heldout,official_heldout_metadata_rows=heldout_n,
        two_turn_training_rows=scanned,accepted_programmatically=len(rows),statuses=dict(Counter(x['status'] for x in audit)),
        exact_reply_prefixes=sum(x.get('trimmed',False) for x in audit),source_hashes=source_hashes,stratified_sample_n=len(sample),
        semantic_review='PENDING_LIMITED_STRATIFIED_AUDIT',background_file_used=False)


def prepare(old_root,source_root,memcalib,prefeval,prefeval_audit,tokenizer_path,legacy_replies_path,out):
    from transformers import AutoTokenizer
    out=new_output(out);tokenizer=AutoTokenizer.from_pretrained(tokenizer_path,local_files_only=True)
    pm,pm_stats=reclaim_pm(old_root,source_root,out)
    mc,mc_stats=memcalib_candidates(memcalib,out)
    pf,pf_stats=prefeval_replies(prefeval,prefeval_audit,tokenizer,out)
    legacy,legacy_stats=legacy_replies(legacy_replies_path,pm,tokenizer,out)
    summary=dict(schema=VERSION,amendment='researcher 2026-12-02 reuse existing supervision; G1 first; no 800-L2 prerequisite',
        personamem=pm_stats,memcalib=mc_stats,prefeval=pf_stats,legacy=legacy_stats,gpu_calls=0,paid_calls=0,training_steps=0,model_weight_downloads=0,
        sequence_cap=12000,evidence_budget=8192,frozen_eval_hashes={s:sha_file(Path(old_root)/'packets_v2'/s) for s in ['runtime/runtime_dev.jsonl','evaluation/eval_dev_private.jsonl']})
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'data_manifest.json',dict(schema=VERSION,artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary
