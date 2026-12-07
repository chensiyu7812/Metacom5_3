"""Expand original fit-side dialogue cutpoints without changing family allocation."""
from collections import Counter

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .build import SYSTEM


def native_fit_candidates(sources, natives, allocation):
    """Original assistant turns only. An annotation is a sampling tag, not gold."""
    partitions={r['family_id']:r['split'] for r in allocation}
    rows=[]
    for source in sources:
        if source['dataset']!='ESConv' or partitions[source['family_id']]!='fit':
            continue
        if source['exposure'] not in {'prior_fit','inherited_fit','verified_unexposed'}:
            raise ValueError('fit source exposure is unresolved')
        source_id=source['source_id'];native=natives[source_id];messages=native['messages']
        for i,message in enumerate(messages[:-1]):
            if i<4 or message['role']!='user' or not message['content'].strip():continue
            target=messages[i+1]
            if target['role']!='assistant' or not target['content'].strip():continue
            tid='nac-'+digest([source_id,i])[:24]
            rows.append(dict(candidate_id=tid+'-native',task_id=tid,family_id=source['family_id'],
                split='fit',messages=[dict(role='system',content=SYSTEM),*messages[:i+1]],
                response=target['content'],target_sha256=digest(target['content']),source_id=source_id,
                source_turn=i+1,prompt_source_turn=i,
                source_strategy=native['dialog'][i+1].get('annotation',{}),origin_type='native_human',
                source_only=True,semantic_admission='pending',exposure=source['exposure'],
                exposure_check=source.get('exposure_check'),source_prefix_sha256=digest(messages[:i+1]),
                source_content_sha256=source['content_sha256'],source_revision=source['revision'],
                sampling_scope='All nonempty user-to-assistant cutpoints after turn4 in already selected fit families; original single-turn replies unchanged.'))
    unique(rows,'candidate_id')
    return rows


def expand_fit_candidates(bundle,inventory,out):
    manifest=verify(bundle);verify(inventory)
    sources=readl(bundle/'source_index.private.jsonl')
    allocation=readl(bundle/'family_split.jsonl')
    natives=unique(readl(inventory/'esconv_train.private.jsonl'),'source_id')
    old=unique(readl(bundle/'native_candidates.private.jsonl'),'candidate_id')
    candidates=native_fit_candidates(sources,natives,allocation)
    added=[]
    for row in candidates:
        previous=old.get(row['candidate_id'])
        if previous is not None:
            for key in ('task_id','family_id','split','messages','response','source_id','source_turn'):
                if row[key]!=previous[key]:raise ValueError('existing candidate identity changed')
        else:old[row['candidate_id']]=row;added.append(row)
    audiences={}
    for rel,entry in manifest['files'].items():
        if rel=='receipt.json':continue
        audiences[rel]=entry['audience']
        if rel=='native_candidates.private.jsonl':put(out/rel,list(old.values()),lines=True)
        else:
            path=out/rel;path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            with path.open('xb') as stream:stream.write((bundle/rel).read_bytes())
            path.chmod(0o600)
    put(out/'added_fit_candidate_index.private.jsonl',[dict(candidate_id=r['candidate_id'],family_id=r['family_id'],
        source_id=r['source_id'],source_turn=r['source_turn'],source_strategy=r['source_strategy'],
        input_words=sum(len(m['content'].split()) for m in r['messages']),target_words=len(r['response'].split()),
        messages_sha256=digest(r['messages']),target_sha256=r['target_sha256']) for r in added],lines=True)
    receipt=dict(status='A_NATIVE_FIT_CANDIDATES_READY_FOR_REVIEW',parent_manifest_sha256=file_sha(bundle/'manifest.json'),
        inventory_manifest_sha256=file_sha(inventory/'manifest.json'),added_fit_candidates=len(added),
        candidate_pool_rows=len(old),newly_created_source_families=0,
        fit_source_families=len({r['family_id'] for r in candidates}),
        added_strategy_tags=dict(Counter(str(r['source_strategy'].get('strategy','unknown')) for r in added)),
        admitted_targets_added=0,model_calls=0,training_steps=0,formal_test_opened=False,
        family_split_changed=False,runtime_changed=False,quality_from_annotation=False)
    put(out/'receipt.json',receipt);audiences['receipt.json']='public_sanitized'
    seal(out,metadata=receipt,audiences=audiences)
    return receipt
