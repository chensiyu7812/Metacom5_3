#!/usr/bin/env python3
"""Reproducible inventory/candidate census of acquired sources, not label admission.

Protected TT/PRISM records are counted by identity only; their prefixes are not
materialized. Official benchmark content is not opened. All row-level output is
private. Missing counts remain null rather than a guessed zero.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import tarfile
import unicodedata

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl
from metacom_pm.need_aware.adaptive_v1_data.nac_sources import thoughttrace_views, prism_views


def normalize(text):
    return ' '.join(re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKC',text).lower()).split())


def norm_messages(messages):
    return [(r,normalize(t)) for r,t in messages]


def repair_personal_facts(archive, facts, out):
    import pyarrow.parquet as pq
    contexts=defaultdict(set); texts=defaultdict(set); windows=defaultdict(set)
    roots=set(); persona_roots=defaultdict(set); sessions=0; prefixes=0
    source_utterances=defaultdict(set)
    with tarfile.open(archive) as tf:
        for member in tf.getmembers():
            if '/msc_dialogue/session_' not in member.name or not member.name.endswith('/train.txt'):continue
            for raw in tf.extractfile(member):
                r=json.loads(raw);key=r['metadata']['initial_data_id'];roots.add(key);sessions+=1
                for persona in r['init_personas']:persona_roots[digest(persona)].add(key)
                for d in [r]+r['previous_dialogs']:
                    utterances=[normalize(m['text']) for m in d['dialog']]
                    prefixes+=len(utterances) if d is r else 0
                    for i,t in enumerate(utterances):
                        if len(t)<20:continue
                        contexts[t].add(key);texts[t].add(key);source_utterances[key].add(t)
                        # Joined contiguous context (never a fuzzy unique match).
                        for n in (2,3,4):
                            if i+n<=len(utterances):windows[' '.join(utterances[i:i+n])].add(key)
    links=[];rows=pq.read_table(facts).to_pylist()
    for i,r in enumerate(rows):
        c,t=normalize(r['context']),normalize(r['text'])
        hc=contexts.get(c,set())|windows.get(c,set());ht=texts.get(t,set())
        both=hc&ht
        hits=both if both else hc
        basis='joint_context_and_text' if both else 'normalized_context_or_contiguous_window'
        # Conflicting source evidence is not resolved by choosing the smaller set.
        conflict=bool(hc and ht and not both)
        status='conflicting' if conflict else 'unique_train_root' if len(hits)==1 else 'ambiguous' if hits else 'unresolved'
        links.append(dict(annotation_row=i,matched_train_roots=sorted(hits),status=status,basis=basis,
                          context_sha256=digest(c),text_sha256=digest(t),text_match_roots=len(ht)))
    put(out/'personal_facts_links.private.jsonl',links,lines=True)
    components={k:{k} for k in roots}
    # Persona equality closes conservatively across roots without identifying real people.
    parent={k:k for k in roots}
    def find(k):
        while parent[k]!=k:parent[k]=parent[parent[k]];k=parent[k]
        return k
    for ks in persona_roots.values():
        ks=sorted(ks)
        for k in ks[1:]:parent[find(k)]=find(ks[0])
    clusters=len({find(k) for k in roots})
    put(out/'msc_family_closure.private.jsonl',[dict(root=k,component=find(k)) for k in sorted(roots)],lines=True)
    return dict(raw_records=len(rows),status_counts=dict(Counter(r['status'] for r in links)),
                basis_counts=dict(Counter(r['basis'] for r in links if r['status']=='unique_train_root')),
                trained_rows=0,remaining_blocker='MSC original data terms and historical exposure closure; ambiguous links not assigned'),dict(
                raw_records=sessions,root_dialogues=len(roots),persona_signatures=len(persona_roots),
                conservative_persona_components=clusters,utterance_prefix_candidates=prefixes,
                fit_eligible=None,training_rows=0,protected_content_opened=False)


def repair_wildfeedback(base,out):
    originals=json.loads((base/'WildFeedback.user_preference.json').read_text())
    pairs=json.loads((base/'WildFeedback.wildfeedback.json').read_text())
    exact=defaultdict(set);suffix=defaultdict(set);invalid=0
    for r in originals:
        seq=[]
        for t in r['history']:
            if not isinstance(t.get('User'),str) or not isinstance(t.get('Agent'),str):invalid+=1;break
            seq.append(('user',normalize(t['User'])))
            exact[digest(seq)].add(str(r['original_idx']))
            # Candidate suffix linkage needs >= two turns and >=80 normalized characters.
            for start in range(0,len(seq)-1,2):
                sub=seq[start:]
                if len(sub)>=3 and sum(len(t) for _,t in sub)>=80:suffix[digest(sub)].add(str(r['original_idx']))
            seq.append(('assistant',normalize(t['Agent'])))
    links=[]
    for i,r in enumerate(pairs):
        seq=norm_messages([('user' if m['from']=='human' else 'assistant',m['value']) for m in r['conversations']])
        old=exact.get(digest(seq),set());new=suffix.get(digest(seq),set()) if not old else old
        links.append(dict(preference_row_index=i,original_idx=sorted(new),
            status='exact_prefix' if old else 'unique_suffix_candidate' if len(new)==1 else 'ambiguous_suffix' if new else 'unresolved',
            admission='NOT_AUTOMATIC: suffix requires source-family closure and feedback attribution review'))
    put(out/'wildfeedback_links.private.jsonl',links,lines=True)
    return dict(raw_records=len(pairs),preference_extraction_records=len(originals),
                original_dialogues=len({r['original_idx'] for r in originals}),
                linkage=dict(Counter(r['status'] for r in links)),invalid_history_segments=invalid,
                original_feedback_not_equal_author_extraction=True,rewritten_chosen_not_native_feedback=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--naa',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    n=a.naa/'20261211/nac_data_a';old=a.naa/'20261207';A=old/'nac_a_v1';B=old/'nac_v1/b'
    inventory=json.loads((n/'r0_extended/source_inventory.json').read_text())['sources']
    entries={x['source']:dict(x) for x in inventory};inputs={}
    for x in inventory:
        for f in x.get('files',[]):
            q=Path(f['local_path']);actual=file_sha(q)
            if actual!=f['sha256']:raise ValueError('source changed: '+str(q))
            inputs[str(q)]=actual
    splits=readl(n/'r0/split_manifest.private.jsonl')
    byid={sid:r for r in splits for sid in r['connected_ids']}
    candidates=[];summaries={}
    for src,filename in [('thoughttrace','ThoughtTrace.jsonl'),('prism','conversations.jsonl')]:
        counts=Counter();caps=Counter();owners=set();fit_owners=set();roots=set();fit_roots=set()
        path=n/'raw'/src/filename
        for row in readl(path):
            sid='thoughttrace:'+row['id'] if src=='thoughttrace' else 'prism:'+row['conversation_id']
            owner='thoughttrace:'+row['id'].split('_')[0] if src=='thoughttrace' else 'prism:'+row['user_id']
            alloc=byid[sid];counts[alloc['split']]+=1;roots.add(sid);owners.add(owner)
            if alloc['split']!='fit':continue
            fit_roots.add(sid);fit_owners.add(owner)
            views=thoughttrace_views(row) if src=='thoughttrace' else prism_views(row)[0]
            for v in views:
                counts['legal_fit_prefixes']+=1;caps['T1']+=1
                if len(v['messages'])>1:caps['T6_context_candidates']+=1
                if src=='prism':
                    rated=[x for x in v['candidates'] if isinstance(x.get('score'),(int,float))]
                    caps['T7_native_candidate_ratings']+=len(rated)
                    caps['T7_same_input_rated_sets']+=len(rated)>=2
                candidates.append(dict(source=src,source_id=sid,owner_id=owner,family_id=alloc['family_id'],
                    cutoff=v['cutoff'],locator=v['source_locator'],observation_sha256=v['observation_sha256'],
                    capability_candidates=['T1','T6'] if len(v['messages'])>1 else ['T1'],
                    review_status='unreviewed',prefix_length=len(v['messages'])))
        summaries[src]=dict(raw_records=len(roots),root_dialogues=len(roots),users=len(owners),
            fit_root_dialogues=len(fit_roots),fit_users=len(fit_owners),partition_counts=dict(counts),
            candidates=dict(caps),private_reason_reaction_input=False,
            prefix_model_text_scope='quoted observation only; no automatic response-target training rights')
    put(a.out/'prefix_candidates.private.jsonl',candidates,lines=True)
    # Existing ESConv train roots only; full source count comes from the pinned inventory.
    es=readl(A/'inventory_m0/esconv_train.private.jsonl')
    families=readl(A/'data_m1ab_dev_support/family_split.jsonl')
    allocated={sid:r for r in families for sid in r['connected_ids']}
    summaries['ESConv']=dict(raw_records=entries['ESConv']['units']['root_dialogues'],
        native_train_roots=len(es),allocated_fit_roots=sum(allocated.get(r['source_id'],{}).get('split')=='fit' for r in es),
        seeker_prefix_candidates=sum(m['speaker']=='seeker' for r in es for m in r['dialog']),
        feedback_annotations=sum(bool(m.get('annotation',{}).get('feedback')) for r in es for m in r['dialog']),
        supporter_strategy_annotations=sum(bool(m.get('annotation',{}).get('strategy')) for r in es for m in r['dialog']))
    esca_path=Path(entries['ESCA']['files'][0]['local_path']);esca=json.loads(esca_path.read_text())
    ann=esca_path.parent/'Annotation_full_file.py';inputs[str(ann)]=file_sha(ann)
    summaries['ESCA']=dict(raw_records=len(esca),source_family='ESConv',
        annotated_seeker_turns=sum(m['speaker']=='seeker' for r in esca for m in r['dialog']),
        native_state_field_counts=dict(Counter(k for r in esca for m in r['dialog'] for k in m
            if k in {'emotion_intensity','behavior','stage_of_change','reliability','response_competence','perceived_understandability','trust'})),
        future_window_risk=True,training_release='No native retrospective state promoted without prefix evidence review',
        annotation_code_sha256=file_sha(ann))
    cot=json.loads(Path(entries['ESCoT']['files'][0]['local_path']).read_text())
    summaries['ESCoT']=dict(raw_records=len(cot),root_ids=len({r['id'] for r in cot}),source_family='ESConv',
        cognitive_annotation_candidates=sum(bool(r.get('cot_data')) for r in cot),
        training_rows=0,reason='No explicit upstream data grant; cognition still requires prefix-grounding review')
    pf,msc=repair_personal_facts(old/'nac_a_m1_sources/msc_v0.1.tar.gz',
        n/'raw/personal_facts_msc/data/train-00000-of-00001.parquet',a.out)
    summaries['Personal Facts (MSC)']=pf;summaries['MSC']=msc
    summaries['WildFeedback']=repair_wildfeedback(old/'nac_a_m1_sources',a.out)
    pm=a.naa/'20261127/source/benchmark/text/train.csv';counts=Counter();personas=set()
    with pm.open() as f:
        for r in csv.DictReader(f):
            personas.add(r['persona_id']);counts['rows']+=1
            counts['updated_'+r['updated']]+=1;counts['who_'+r['who']]+=1;counts['pref_type_'+r['pref_type']]+=1
    summaries['PersonaMem-v2']=dict(raw_records=counts.pop('rows'),personas=len(personas),
        native_candidate_types=dict(counts),origin='synthetic_identity_and_history',
        training_rows=0,reason='Native train personas overlap prior validation; no automatic release from native split',
        profile_or_future_answer_used_as_input=False)
    # Hash already acquired files; protected benchmark rows are not opened to produce new labels.
    for src in ['MemCalib','ENPMR-Bench','FADO','MemAdapter']:
        ent=entries[src];summaries[src]=dict(pinned_units=ent.get('units'),
            usage=ent.get('training_status'),candidate_count=None if src=='ENPMR-Bench' else 0 if src in {'FADO','MemAdapter'} else 519,
            reason=ent.get('evidence') or ent.get('lawful_fallback') or ent.get('training_status'),
            new_independent_corpus=src not in {'FADO','MemAdapter'},benchmark_content_opened=False)
    # Every historical target is scanned as a candidate; only prior allowlisted rows are admitted elsewhere.
    for name,path in [('v0.1',n/'r2_v01/fit.private.jsonl'),('v0.2',a.naa/'20261211/nac_v12_a/v02_r2/fit.private.jsonl'),
                      ('R2-rev17',B/'train_r2_core_rev17/fit.private.jsonl')]:
        rows=readl(path);inputs[str(path)]=file_sha(path)
        summaries[name]=dict(raw_records=len(rows),families=len({r['family_id'] for r in rows}),
                             task_counts=dict(Counter(r['task_type'] for r in rows)),automatic_admission=False)
    # EvoEmo's already inventoried source metadata, no sealed evaluation answers.
    source_index=readl(A/'data_m1ab_dev_support/source_index.private.jsonl')
    ev=[r for r in source_index if 'evo' in str(r.get('dataset','')).lower()]
    summaries['EvoEmo']=dict(indexed_source_records=len(ev),source_index_sha256=file_sha(A/'data_m1ab_dev_support/source_index.private.jsonl'),
        dataset_labels=dict(Counter(r.get('dataset') for r in source_index)),
        training_rows=0,reason='No EvoEmo row admitted by current source-only reviewed subset; historical outcome-isolated qualifications needed')
    put(a.out/'SOURCE_SCAN.json',dict(version='nac-all-source-scan-v1',sources=summaries,
        counts_are_candidates_not_qualified=True,protected_gold_opened=False,model_calls=0,
        review_counts='joined to exact admitted rows by build_integration_learning.py; no count-based promotion'))
    put(a.out/'INPUT_HASHES.private.json',inputs)
    print(json.dumps({k:{q:v for q,v in r.items() if q in ['raw_records','root_dialogues','status_counts','linkage','indexed_source_records']} for k,r in summaries.items()},indent=2))


if __name__=='__main__':main()
