#!/usr/bin/env python3
"""Build private source graph, fixed reserves and input-only pilot queues.

Raw bytes are acquired separately at the pinned revisions in the protocol.
This is not a quality classifier, and emits no admitted training targets.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl, put, digest, file_sha, seal
from metacom_pm.need_aware.adaptive_v1_data.nac_sources import inventory, allocate_new, thoughttrace_views, prism_views
from metacom_pm.need_aware.adaptive_v1_data.families import normalized


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw',type=Path,required=True)
    p.add_argument('--legacy',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--seed',type=int,default=20261211)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=False)
    specs={'thoughttrace':('ThoughtTrace.jsonl','0420f3d8499e477098aac7771fe9c066f2340fb3'),
           'prism':('conversations.jsonl','18ab5cfb37456f4ec8cbc00212ce54cf7b1239f6')}
    all_index=[]; raw={}; summaries={}
    for src,(fn,rev) in specs.items():
        rows=readl(a.raw/src/fn); raw[src]=rows
        index,counts=inventory(src,rows,rev); all_index.extend(index)
        receipts=json.loads((a.raw/src/'download_receipt.json').read_text())
        claimed=next(r for r in receipts if r['file']==fn)
        if claimed['revision']!=rev or claimed['sha256']!=file_sha(a.raw/src/fn):
            raise ValueError('raw download identity mismatch')
        summaries[src]=dict(conversations=len(rows),users=len({r['owner_id'] for r in index}),
            counts=counts,files=receipts,origin='real_human_model_task_interaction',
            qualification='NOT_REVIEWED',model_response_training='HELD: provider terms not cleared per model',
            human_input_use='CC-BY-4.0; private research; attribution',
            rights_scope='first-user-turn human-only extraction allowed; candidate model targets not released')
    # Reconcile the actual previous host guard and current inherited input texts.
    # No protected test dialogue or blind model output is opened here.
    guard=a.legacy/'for_b_exclusions_m1s/forbidden_owners.private.txt'
    exposed=set(guard.read_text().splitlines())
    exposed.update('thoughttrace:user'+str(i) for i in range(1,5))
    exposed.update('prism:user'+str(i) for i in range(8))
    legacy_inputs=readl(a.legacy/'for_b_train_m1ac/reader_fit.private.jsonl')
    old_hashes=set()
    for row in legacy_inputs:
        for m in row['messages']:
            text=normalized(m['content'])
            if len(text)>=80:old_hashes.add('opening:'+digest(text))
    overlap=[]
    for row in all_index:
        if set(row['fingerprints']) & old_hashes:
            exposed.add(row['owner_id']);overlap.append(row['source_id'])
    allocation=allocate_new(all_index,exposed,seed=a.seed,test_count=400,dev_count=120,judge_count=120)
    sid_to_family={sid:r for r in allocation for sid in r['connected_ids']}
    for row in all_index:
        r=sid_to_family[row['source_id']];row['family_id']=r['family_id'];row['split']=r['split']
    put(a.out/'source_index.private.jsonl',all_index,lines=True)
    put(a.out/'split_manifest.private.jsonl',allocation,lines=True)
    put(a.out/'family_graph.private.jsonl',[dict(family_id=r['family_id'],sources=r['connected_ids'],owners=r['owner_ids']) for r in allocation],lines=True)
    all_queues=[]
    for src in specs:
        families=defaultdict(list)
        for r in all_index:
            if r['dataset']==src and r['split']=='fit' and (src!='prism' or r['conversation_type']=='unguided'):
                families[r['family_id']].append(r)
        order=sorted(families,key=lambda f:digest(['pilot',a.seed,src,f]))
        queue=[]
        for i,family in enumerate(order[:100]):
            chosen=min(families[family],key=lambda r:digest(['conversation',a.seed,r['source_id']]))
            row=raw[src][chosen['raw_row']]
            views=thoughttrace_views(row) if src=='thoughttrace' else prism_views(row)[0]
            if not views:raise ValueError('selected source has no legal first prompt')
            v={k:v for k,v in views[0].items() if k!='candidates'}
            queue.append(dict(pilot_id=f'{src}-{i:03d}',source=src,family_id=family,
                split='fit',sampling='uniform family; hash-random conversation; first request',
                source_row_sha256=chosen['content_sha256'],**v))
        put(a.out/f'{src}_pilot.private.jsonl',queue,lines=True);all_queues+=queue
        summaries[src]['pilot_sampling_frame']=len(families)
        summaries[src]['pilot_families']=len(queue)
        summaries[src]['split_conversations']=dict(Counter(r['split'] for r in all_index if r['dataset']==src))
    exposure=dict(legacy_guard_sha256=file_sha(guard),legacy_guard_keys=len(guard.read_text().splitlines()),
        inherited_fit_sha256=file_sha(a.legacy/'for_b_train_m1ac/reader_fit.private.jsonl'),
        exact_old_input_overlap_roots=overlap,prior_public_preview_owners=12,
        limitation='Prior design lists no comprehensive ThoughtTrace/PRISM preview log. Reserve is provisional, not certified unseen; do not open it for method development. Exact matching does not establish cross-platform human identity.',
        protected_contents_read=False)
    put(a.out/'exposure_reconciliation.json',exposure)
    put(a.out/'source_inventory.json',summaries)
    receipt=dict(stage='Data-R0',status='MATERIALIZED',source_families=len(allocation),
        splits=dict(Counter(r['split'] for r in allocation)),pilot_families=len(all_queues),
        semantic_reviews=0,training_rows=0,model_calls=0,seed=a.seed,
        split_frozen_before_semantic_review=True,formal_test_content_opened=False)
    put(a.out/'receipt.json',receipt);seal(a.out,metadata=receipt)
    print(json.dumps(receipt))


if __name__=='__main__':main()
