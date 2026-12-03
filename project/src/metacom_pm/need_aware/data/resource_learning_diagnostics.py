"""Offline diagnostic inputs. Direct never belongs to a deployable method arm."""
from collections import Counter,defaultdict
from dataclasses import replace
import re
from pathlib import Path
from .resource_learning import jsonl,new_output,SEED,stable_order
from .contracts import RuntimeTask,digest
from .history import HistoryResolver
from .personamem import sha_file,write_json,write_jsonl
from .short_protocol import instruction
from ..memory.writer import MemoryWriter
from ..memory import reader as R
from ..agent import arms_wp3 as W3
from ..agent import behavior as B
from ..runtime import models as M
from ..agent.arms import NotEvaluable


def cap_background(packed,reference_ids,count,budget=8192,packing_cost=None):
    """Material-only repair for estimator overhead; never crop or drop reference."""
    units=list(packed.units);removed=[];before=count(R.render(units,'raw'))
    # Remove whole background conversation blocks, not individual sentences/turns.
    while count(R.render(units,'raw'))>budget or (packing_cost is not None and packing_cost(units)>budget):
        blocks=[]
        for u in units:
            if u.speaker=='user' or not blocks:blocks.append([u])
            else:blocks[-1].append(u)
        eligible=[b for b in blocks if not any(u.unit_id in reference_ids for u in b)]
        if not eligible:raise NotEvaluable('reference plus indispensable original turn block exceeds native cap')
        remove={u.unit_id for u in eligible[-1]};removed+=sorted(remove)
        units=[u for u in units if u.unit_id not in remove]
    return replace(packed,units=tuple(units)),dict(uncorrected_native_tokens=before,
        actual_native_tokens=count(R.render(units,'raw')),removed_background_ids=removed,
        policy='new material only: trim whole tail background blocks; old EV.with_background unchanged')


def prepare_diagnostics(packet_root,tokenizer,out):
    out=new_output(out);root=Path(packet_root)
    tasks={t['task_id']:RuntimeTask.from_dict(t) for t in jsonl(root/'runtime/runtime_dev.jsonl')}
    evaluation=jsonl(root/'evaluation/eval_dev_private.jsonl')
    direct={x['task_id']:x for x in jsonl(root/'diagnostic/direct.jsonl')}
    resolver=HistoryResolver(root/'runtime');writer=MemoryWriter()
    gemma=M.NativeTokenizer(M.MODELS['G0e'])
    count=lambda text:max(len(tokenizer.encode(text,add_special_tokens=False)),gemma.count(text))
    inputs=[];slots=[];controls=[];lengths=[]
    for idx,e in enumerate(x for x in evaluation if x['split']=='diag'):
        task=tasks[e['task_id']];records=resolver.resolve(task)
        store=writer.write(records,owner_id=task.persona_group,source_family=task.source_family,cutoff=task.cutoff)
        no=W3.messages(task,store,R.render([],'raw'))
        options=B.mcq_messages('OptOnly',task,store,None)[0]
        for arm,msgs in [('N',no),('O',options)]:
            inputs.append(dict(exp_id='diagnosis',task_id=task.task_id,arm_id=arm,messages=msgs,
                messages_sha256=digest(msgs),delivered_source_ids=[],native_input_tokens=len(tokenizer.apply_chat_template(msgs,tokenize=True,add_generation_prompt=True,enable_thinking=False))))
        for arm in ['B1','E0']:
            slots.append(dict(task_id=task.task_id,arm_id=arm,exp_id='diagnosis',status='PENDING_B_SUPPLY',reason='reuse existing frozen candidate/retrieval implementation'))
        d=direct[task.task_id]
        try:
            if d['status']!='located_unique':raise NotEvaluable(d['status'])
            ids=[s['source_id'] for s in d['spans']]
            c,_=W3.select('C',task,store,direct_ids=ids,count_tokens=count)
            cn,flags=W3.select('Cn',task,store,direct_ids=ids,count_tokens=count)
            cn,repair=cap_background(cn,set(ids),count)
            if not set(ids)<={u.unit_id for u in cn.units}:raise ValueError('Cn lost reference')
            pair_inputs=[]
            for arm,packed in [('Direct',c),('Direct+seeded_background',cn)]:
                msgs,trace=W3.build('C' if arm=='Direct' else 'Cn',task,store,packed)
                evidence=R.render(list(packed.units),'raw');actual=count(evidence)
                if actual>8192:raise NotEvaluable('actual native rendered evidence exceeds 8192')
                pair_inputs.append(dict(exp_id='diagnosis',task_id=task.task_id,arm_id=arm,messages=msgs,
                    messages_sha256=digest(msgs),diagnostic_only=True,delivered_source_ids=[u.unit_id for u in packed.units],
                    evidence_sha256=digest(evidence),reference_original_text_sha256=digest([(u.unit_id,u.original_text) for u in c.units]),
                    reference_positions=[i for i,u in enumerate(packed.units) if u.unit_id in ids],
                    native_evidence_tokens=actual,native_input_tokens=len(tokenizer.apply_chat_template(msgs,tokenize=True,add_generation_prompt=True,enable_thinking=False)),
                    reference_sufficiency='UNVERIFIED_NOT_AN_UPPER_BOUND'))
            inputs.extend(pair_inputs)
            lengths.append(dict(task_id=task.task_id,direct_tokens=count(R.render(list(c.units),'raw')),cn_tokens=count(R.render(list(cn.units),'raw')),
                reference_positions=[i for i,u in enumerate(cn.units) if u.unit_id in ids],native_cap_repair=repair))
            # Controlled candidate construction never treats lexical cues as factual labels.
            by={r.order:r for r in store.units};blocks=[]
            for u in store.units:
                if u.speaker!='user':continue
                block=[u]+([by[u.order+1]] if u.order+1 in by and by[u.order+1].speaker=='assistant' else [])
                if any(v.unit_id in ids for v in block):continue
                blocks.append(block)
            words=lambda s:set(re.findall(r'[a-z]{4,}',s.lower()))
            qwords=words(task.user_query+' '+R.render(list(c.units),'raw'))
            neutral=sorted(blocks,key=lambda b:(len(words(' '.join(u.original_text for u in b))&qwords),digest([SEED,[u.unit_id for u in b]])))[:30]
            position=('front','middle','end')[idx%3]
            def arranged(background):
                if position=='front':return list(c.units)+background
                if position=='end':return background+list(c.units)
                mid=len(background)//2;return background[:mid]+list(c.units)+background[mid:]
            for kind in ['unrelated','other_holder','temporal_competition']:
                pool=blocks if kind=='unrelated' else [b for b in blocks if re.search(
                    r'\b(my (friend|sister|brother|colleague|wife|husband)|someone else)\b' if kind=='other_holder' else
                    r'\b(used to|no longer|now prefer|changed my mind)\b',' '.join(u.original_text for u in b),re.I)]
                match=None
                for b in stable_order([[u.unit_id for u in z] for z in pool],task.task_id+kind):
                    candidate=[store.by_id()[i] for i in b]
                    for a in neutral:
                        if set(b)&{u.unit_id for u in a}:continue
                        la=count(R.render(arranged(a),'raw'));lb=count(R.render(arranged(candidate),'raw'))
                        if max(la,lb)<=8192 and abs(la-lb)/max(la,lb)<=.05:
                            match=(a,candidate,la,lb);break
                    if match:break
                item=dict(task_id=task.task_id,exp_id='diagnosis_controlled',type=kind,reference_source_ids=ids,
                    reference_original_text_sha256=digest([(u.unit_id,u.original_text) for u in c.units]),reference_position=position,
                    semantic_verified=False,run_eligible=False)
                if not match:item.update(status='not_constructed',reason='no candidate with same owner/full-turn/5% native-length match')
                else:
                    a,b,la,lb=match
                    item.update(status='matched_candidate_semantics_pending',reason='lexical discovery is not neutral/holder/update truth',
                        native_lengths=[la,lb],relative_length_difference=abs(la-lb)/max(la,lb),
                        neutral_candidate_source_ids=[u.unit_id for u in a],competitor_candidate_source_ids=[u.unit_id for u in b],
                        neutral_messages=W3.messages(task,store,R.render(arranged(a),'raw')),
                        competitor_messages=W3.messages(task,store,R.render(arranged(b),'raw')))
                controls.append(item)
        except NotEvaluable as exc:
            for arm in ['Direct','Direct+seeded_background']:
                slots.append(dict(task_id=task.task_id,arm_id=arm,exp_id='diagnosis',status='STRUCTURAL_NA',reason=str(exc)))
            for kind in ['unrelated','other_holder','temporal_competition']:
                controls.append(dict(task_id=task.task_id,type=kind,status='not_constructed',reason='reference '+str(exc),run_eligible=False))
    write_jsonl(out/'diagnostic_inputs.jsonl',inputs);write_jsonl(out/'pending_or_na.jsonl',slots)
    write_jsonl(out/'explicit_reference_materials.jsonl',[dict(material_id=x['task_id']+'-'+x['arm_id'],task_id=x['task_id'],
        arm='X:Direct' if x['arm_id']=='Direct' else 'X:Direct_seeded_background_native_capped',
        source_ids=x['delivered_source_ids'],order='chronological',diagnostic_only=True,
        expected_messages_sha256=x['messages_sha256']) for x in inputs if x['arm_id'] in {'Direct','Direct+seeded_background'}])
    write_jsonl(out/'controlled_candidates.jsonl',controls);write_jsonl(out/'lengths_positions.jsonl',lengths)
    summary=dict(diag_tasks=500,prepared_inputs=dict(Counter(x['arm_id'] for x in inputs)),
        pending_or_na=dict(Counter(x['status'] for x in slots)),reference_pairs=len(lengths),
        controlled={k:dict(Counter(x['status'] for x in controls if x['type']==k)) for k in ['unrelated','other_holder','temporal_competition']},
        controlled_semantically_accepted=0,model_calls=0,paid_calls=0,only_tokenizer_loaded=True,
        count_tokenizer='max(Qwen35 native, Gemma4 native), same as B deployment',
        limitations='Cn composites are not claimed neutral. Controlled candidates cannot run before semantic acceptance; no model outputs inspected.')
    write_json(out/'DIAGNOSTIC_SUMMARY.json',summary)
    write_json(out/'FREEZE.json',dict(packet_freeze_sha256=sha_file(root/'FREEZE.json'),artifacts={p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()}))
    return summary
