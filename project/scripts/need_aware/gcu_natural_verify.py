"""Native frozen NLI and conservative local checks on actual generated candidates.

No references, hand-labelled graph, new candidate generation or probability-as-
psychology interpretation. Unknown remains a separate status throughout.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import time
from evidence_span_recovery import recover
from gcu_mechanism_cpu import closure

LABELS = ('contradiction','entailment','neutral')

def dump(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')

def parse_actual(text):
    """Retain complete JSON claims from a truncated prefix; never complete a claim."""
    def partition(items):
        is_edge=lambda x:isinstance(x,dict) and 'from' in x and 'to' in x and 'type' in x and 'statement' not in x
        return dict(claims=[x for x in items if not is_edge(x)],relations=[x for x in items if is_edge(x)])
    original=text
    if text.lstrip().startswith('```'):
        text=text.lstrip().split('\n',1)[1] if '\n' in text.lstrip() else ''
        if text.rstrip().endswith('```'):text=text.rstrip()[:-3].rstrip()
    try:
        x=json.loads(text)
        if isinstance(x,list):
            return partition(x),'claim_array_not_requested_schema'
        if not isinstance(x,dict): raise ValueError('not an object')
        return x, 'strict_json' if original==text else 'fenced_json_not_requested_format'
    except (ValueError,TypeError):
        def complete_items(pos):
            items=[];decoder=json.JSONDecoder()
            while True:
                while pos<len(text) and text[pos] in ' \t\n\r,':pos+=1
                try:item,end=decoder.raw_decode(text,pos)
                except ValueError:break
                if not isinstance(item,dict):break
                items.append(item);pos=end
            return items
        if text.lstrip().startswith('['):
            return partition(complete_items(text.index('[')+1)),'complete_item_prefix_only'
        found={}
        for key in ('claims','relations'):
            match=re.search(r'"'+key+r'"\s*:\s*\[',text)
            if match:found[key]=complete_items(match.end())
        if not found:return dict(claims=[],relations=[]),'unparsed'
        return dict(claims=found.get('claims',[]),relations=found.get('relations',[])),'complete_item_prefix_only'

def evidence_for(item,sources):
    result=[]
    for e in item.get('evidence',[]):
        if not isinstance(e,dict):continue
        ref=e.get('source_ref');q=e.get('quote')
        loc=recover(sources[ref]['text'],q) if ref in sources else {'status':'unknown_source'}
        result.append(dict(source_ref=ref,quote=q,location=loc))
    valid=bool(result) and all('start' in e['location'] for e in result)
    return result,valid

def blocks_for(refs,sources,hypothesis,tokenizer,limit=512):
    """Pack full records only. Every skipped overlength record is explicit."""
    blocks=[];omitted=[];current=[]
    def render(ids):
        return '\n'.join(f"{r} is a statement by the {'current user' if sources[r]['speaker']=='user' else 'earlier supporter'}: {sources[r]['text']}" for r in ids)
    def length(ids):
        return len(tokenizer(' '.join(render(ids).split()),' '.join(hypothesis.split()),
                             truncation=False)['input_ids'])
    for ref in dict.fromkeys(refs):
        if ref not in sources:continue
        if length([ref])>limit:
            omitted.append(ref);continue
        if current and length(current+[ref])>limit:
            blocks.append(dict(refs=current,premise=render(current),tokens=length(current)))
            current=[]
        current.append(ref)
    if current:blocks.append(dict(refs=current,premise=render(current),tokens=length(current)))
    return blocks,omitted

def native_status(cited,all_visible,location_ok,epistemic):
    if epistemic=='unknown':return 'unknown'
    if not location_ok:return 'unresolved_evidence_location'
    a={r['label'] for r in cited};b={r['label'] for r in all_visible}
    if ('entailment' in a and 'contradiction' in b) or ('contradiction' in a and 'entailment' in b):
        return 'unresolved_support_conflict'
    if 'entailment' in a:return 'supported'
    if 'contradiction' in a:return 'contradicted_by_cited_evidence'
    return 'plausible_unverified' if epistemic=='inferred' else 'unresolved_neutral'

def direct_speaker_conflict(claim,evidence,sources):
    """Only direct unquoted first-person evidence, never arbitrary role inference."""
    subject=claim.get('subject')
    wanted={'user':'user','supporter':'assistant'}.get(subject)
    if wanted is None or not evidence:return False
    for e in evidence:
        if 'start' not in e['location']:return False
        source=sources[e['source_ref']];q=e['location']['original'].strip()
        if source['speaker']==wanted:return False
        if not re.match(r"^(?:I\b|I'm\b|I’m\b|I've\b|I’ve\b|My\b)",q,re.I):return False
        if re.search(r'\b(you|your|said|says|told|quote)\b|["“”]',source['text'],re.I):return False
    return True

def relation_hypothesis(edge,claims):
    a,b=claims[edge['from']]['statement'],claims[edge['to']]['statement']
    templates={
      'supports':f'The fact that {a} supports the interpretation that {b}',
      'conflicts':f'The statements "{a}" and "{b}" conflict in the same circumstances.',
      'requires':f'For it to be true that {b}, it is necessary that {a}',
      'limits':f'The fact that {a} limits when or how it is possible that {b}',
      'alternative':f'The possibilities "{a}" and "{b}" are alternatives.',
      'revises':f'The newer information "{a}" replaces "{b}" as the current status.'}
    return templates.get(edge.get('type'))

def local_gcu(flat,edges,sources):
    """No Boolean world completion; unverified edges cannot propagate changes."""
    result=copy.deepcopy(flat);by={c['claim']['id']:c for c in result};events=[];active=[]
    for key,c in by.items():
        if direct_speaker_conflict(c['claim'],c['evidence'],sources):
            old=c['status'];c['status']='unresolved_speaker_binding'
            events.append(dict(claim=key,before=old,after=c['status'],reason='direct_source_speaker_mismatch'))
    for edge in edges:
        e=edge['relation'];a=by.get(e.get('from'));b=by.get(e.get('to'))
        if not a or not b or edge['status']!='supported':continue
        # Equality only licenses a narrow local connection, not entity resolution.
        sa,sb=a['claim'].get('subject'),b['claim'].get('subject')
        if sa not in ('user','supporter') or sa!=sb:
            edge['gcu_use']='unresolved_subject_scope';continue
        if any('unknown' in str(x['claim'].get('condition','unknown')).lower() for x in (a,b)):
            edge['gcu_use']='unresolved_condition_scope';continue
        if e['type']=='revises':
            # Keep a past statement as past. Source order alone is not event time.
            if re.search(r'past|earlier|before|histor',str(b['claim'].get('time','')),re.I):
                edge['gcu_use']='historical_claim_preserved';continue
            ordered=[sources[z['source_ref']]['text'] for z in edge['evidence'] if z['source_ref'] in sources]
            explicit_time=any(re.search(r'\b(now|new|latest|no longer|past)\b',t,re.I) for t in ordered)
            if a['status']=='supported' and explicit_time and b['status']=='unresolved_support_conflict':
                old=b['status'];b['status']='superseded_for_current_use'
                events.append(dict(claim=e['to'],before=old,after=b['status'],reason='generated_verified_temporal_revision'))
                edge['gcu_use']='applied_current_use_revision'
            else:edge['gcu_use']='unresolved_temporal_scope'
        elif e['type']=='requires':
            # Required condition is not the same as mere support. No inference of
            # falsity from neutral; mark a local dependency conflict as unresolved.
            if a['claim'].get('time')!=b['claim'].get('time'):
                edge['gcu_use']='unresolved_time_scope';continue
            active.append(([e['from']],e['to']));edge['gcu_use']='verified_local_dependency'
        else:edge['gcu_use']='retained_relation_not_truth_implication'
    roots={k for k,c in by.items() if c['status'] in ('unresolved_speaker_binding','contradicted_by_cited_evidence')}
    affected=closure(roots,active)
    for key in sorted(affected-roots):
        c=by[key]
        if c['status']=='supported':
            # An independent located proof survives an alternate-path failure.
            continue
        if c['status'] not in ('unknown','superseded_for_current_use'):
            old=c['status'];c['status']='unresolved_dependency'
            events.append(dict(claim=key,before=old,after=c['status'],reason='verified_dependency_affected'))
    return result,events,edges

def run(root):
    started=time.monotonic();g=json.loads((root/'generation/GENERATION_SUMMARY.json').read_text())
    if (root/'generation/Q4_SUMMARY.json').exists():
        g['wall_seconds']+=json.loads((root/'generation/Q4_SUMMARY.json').read_text())['wall_seconds']
    remaining=7200-g['wall_seconds']-10
    if remaining<=0:raise RuntimeError('CPU model wall budget exhausted')
    signal.alarm(int(remaining))
    os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',TOKENIZERS_PARALLELISM='false')
    import torch
    from metacom_pm.v1_5_support_need_bakeoff import FrozenSupportNeedNLIScorer,FrozenSupportNeedNLISpec
    torch.set_num_threads(4);torch.set_num_interop_threads(1)
    spec=FrozenSupportNeedNLISpec(candidate_id='gcu-native-nli',model_id='cross-encoder/nli-deberta-v3-base',
       revision='6c749ce3425cd33b46d187e45b92bbf96ee12ec7',
       snapshot_tree_sha256='731feaa9d5ac050259901848250bbea33ac9adb3016427f37101bab0dc3ce37d',max_length=512)
    scorer=FrozenSupportNeedNLIScorer.load(spec,device='cpu',batch_size=4)
    out=root/'verification';out.mkdir(exist_ok=False)
    dump(out/'NLI_BINDING.json',scorer.binding.model_dump(mode='json'))
    rows=[json.loads(x) for x in (root/'INPUTS12.private.jsonl').read_text().splitlines()]
    forward=0;cache={};records=[]
    def score(blocks,hyp):
        nonlocal forward
        unknown=[b for b in blocks if (b['premise'],hyp) not in cache]
        for start in range(0,len(unknown),4):
            bs=unknown[start:start+4]
            probs=scorer.score([b['premise'] for b in bs],[hyp]*len(bs));forward+=len(bs)
            for b,pr in zip(bs,probs):
                cache[b['premise'],hyp]=dict(label=LABELS[int(pr.argmax())],probabilities=pr.tolist())
        return [dict(**b,**cache[b['premise'],hyp]) for b in blocks]
    for i,row in enumerate(rows,1):
        path=root/f'generation/{i:02d}.OUTPUT.private.json'
        if not path.exists():
            records.append(dict(ordinal=i,task_id=row['task_id'],status='not_completed',RAW=[],FLAT=[],GCU=[]));continue
        raw=json.loads(path.read_text());parsed,parse_status=parse_actual(raw['text'])
        sources={s['source_ref']:s for s in row['sources']}
        sources['CURRENT_QUERY']=dict(speaker='user',text=row['current_query'])
        flat=[];claims={};edges=[];invalid=[]
        actual_claims=parsed.get('claims',[])
        actual_relations=parsed.get('relations',[])
        if not isinstance(actual_claims,list):invalid.append(actual_claims);actual_claims=[]
        if not isinstance(actual_relations,list):invalid.append(actual_relations);actual_relations=[]
        for claim in actual_claims:
            if not isinstance(claim,dict) or not isinstance(claim.get('statement'),str) or not isinstance(claim.get('id'),str) or not claim['id'] or claim['id'] in claims:
                invalid.append(claim);continue
            claims[claim['id']]=claim
            ev,ok=evidence_for(claim,sources);hyp=claim['statement']
            cited,skip1=blocks_for([e['source_ref'] for e in ev],sources,hyp,scorer.tokenizer)
            full,skip2=blocks_for(list(sources),sources,hyp,scorer.tokenizer)
            cs,fs=score(cited,hyp),score(full,hyp)
            status=native_status(cs,fs,ok,claim.get('epistemic_status'))
            if skip1 or skip2:status='unresolved_capacity'
            flat.append(dict(claim=claim,status=status,evidence=ev,located=ok,cited_nli=cs,visible_nli=fs,omitted_records=skip1+skip2))
        for rel in actual_relations:
            if not isinstance(rel,dict) or rel.get('from') not in claims or rel.get('to') not in claims:
                invalid.append(rel);continue
            hyp=relation_hypothesis(rel,claims);ev,ok=evidence_for(rel,sources)
            if hyp:
                blocks,skipped=blocks_for([e['source_ref'] for e in ev],sources,hyp,scorer.tokenizer)
                ns=score(blocks,hyp);status=native_status(ns,ns,ok,'source_determined')
                if skipped:status='unresolved_capacity'
            else:ns=[];status='unknown';skipped=[]
            edges.append(dict(relation=rel,hypothesis=hyp,evidence=ev,nli=ns,status=status,omitted_records=skipped))
        gcu,events,edges=local_gcu(flat,edges,sources)
        record=dict(ordinal=i,task_id=row['task_id'],status='processed',parse_status=parse_status,
                    RAW=parsed,FLAT=flat,GCU=gcu,relations=edges,changes=events,invalid_items=invalid,
                    automatic_only=True,reference_read=False)
        dump(out/f'{i:02d}.RESULT.private.json',record);records.append(record)
        print(json.dumps(dict(ordinal=i,claims=len(flat),relations=len(edges),changes=len(events),nli_pairs=forward)),flush=True)
    wall=time.monotonic()-started
    dump(out/'SUMMARY.json',dict(planned=12,processed=sum(r['status']=='processed' for r in records),
        candidates=sum(len(r['FLAT']) for r in records),relations=sum(len(r.get('relations',[])) for r in records),
        gcu_changes=sum(len(r.get('changes',[])) for r in records),nli_pairs=forward,
        nli_wall_seconds=wall,total_cpu_model_wall_seconds=g['wall_seconds']+wall,
        token_truncation=False,reference_read=False,unknown_is_false=False))
    signal.alarm(0)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    run(p.parse_args().root)
