#!/usr/bin/env python3
"""One fixed 50-row source-review packet from newly admitted official targets.

The complete delivered inputs are retained. Lexical background excerpts only aid
navigation; they do not produce semantic labels or certify target sufficiency.
"""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import re

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.resource_learning import jsonl,new_output
from metacom_pm.need_aware.data.resource_scale_screen import verify_package
from metacom_pm.need_aware.memory.writer import StoreCache,WRITER_VERSION

SEED='a-full-source-audit-20261203'
RULE=dict(seed=SEED,size=50,population='newly admitted PersonaMem official targets, excluding all first500 admitted example IDs',
    strata='main: (assigned C/Cn/R, pref_type), up to 3 per stratum; then up to 5 newly admitted boundary records',
    within_stratum='ascending SHA256(seed, example_id)',shortfall_fill='same hash order across remaining eligible population',
    no_resampling=True,not_a_population_quality_estimate=True,lexical_navigation_not_semantic_labels=True)
STOP=set('the a an and or to of in on for with your you i my me it is are be as that this those these can could would should may might have has had since given already enjoy love like from about by at into through over more some try feel feeling keep make do does not'.split())


def prepare(root,fit,out):
    root=Path(root);fit=Path(fit)
    for p in (fit,root/'first500_matched_fit_v1',root/'scale5000_v1'):verify_package(p)
    out=new_output(out);write_json(out/'RULE.json',RULE)
    old={r['example_id'] for r in jsonl(root/'first500_matched_fit_v1/G1.fit.jsonl')}
    rows=jsonl(fit/'G1.fit.jsonl');clean={r['example_id']:r for r in jsonl(fit/'Gclean.fit.jsonl')}
    candidates={r['base_task_id']:r for r in jsonl(root/'scale5000_v1/evaluation/candidates.private.jsonl')}
    pool=[r for r in rows if r['example_id'] not in old and r.get('target_origin')=='PersonaMem official correct reply verbatim']
    rank=lambda r:digest([SEED,r['example_id']])
    strata=defaultdict(list);boundaries=[]
    for row in pool:
        if row.get('supplement_role'):boundaries.append(row)
        else:strata[row['condition'],candidates[row['example_id']]['categories']['pref_type']].append(row)
    sample=[]
    for k,rs in sorted(strata.items()):sample+=sorted(rs,key=rank)[:3]
    sample+=sorted(boundaries,key=rank)[:5]
    chosen={r['example_id'] for r in sample}
    sample+=sorted([r for r in pool if r['example_id'] not in chosen],key=rank)[:max(0,50-len(sample))]
    sample=sample[:50];assert len(sample)==50
    smap={r['task_id']:r['store_id'] for r in jsonl(root/'scale5000_v1/store_root'/f'task_stores.{WRITER_VERSION}.jsonl')}
    stores=StoreCache(root/'scale5000_v1/store_root/stores');packet=[]
    for i,row in enumerate(sample):
        tid=row['example_id'];gc=clean[tid];candidate=candidates[tid]
        assert row['chosen']==gc['chosen'] and set(gc['source_ids'])<=set(row['source_ids'])
        by=stores.get(smap[tid]).by_id();cids=set(gc['source_ids'])
        def unit(uid):
            u=by[uid]
            return dict(source_id=uid,speaker=u.speaker,order=u.order,text=u.original_text)
        direct=[unit(uid) for uid in gc['source_ids']]
        background=[unit(uid) for uid in row['source_ids'] if uid not in cids]
        words=set(re.findall(r"[a-z]{3,}",row['chosen'].lower()))-STOP
        nav=sorted(background,key=lambda u:(-len(words&set(re.findall(r'[a-z]{3,}',u['text'].lower()))),u['order']))[:5]
        packet.append(dict(index=i,task_id=tid,screen_rank=candidate['screen_rank'],condition=row['condition'],
            supplement_role=row.get('supplement_role'),categories=candidate['categories'],query=candidate['query'],target=row['chosen'],
            actual_G1_messages=row['messages'],actual_Gclean_messages=gc['messages'],clean_units=direct,
            added_units=background,background_navigation=nav,source_ids=row['source_ids'],clean_source_ids=gc['source_ids'],
            G1_messages_sha256=digest(row['messages']),Gclean_messages_sha256=digest(gc['messages']),
            G1_native=row['native'],Gclean_native=gc['native']))
    write_jsonl(out/'SAMPLE.private.jsonl',packet)
    summary=dict(rule=RULE,eligible_new_official_records=len(pool),main_population=sum(map(len,strata.values())),boundary_population=len(boundaries),
        sample_rows=50,sample_main=sum(not r['supplement_role'] for r in packet),sample_boundary=sum(bool(r['supplement_role']) for r in packet),
        sample_conditions=dict(Counter(r['condition'] for r in packet)),
        sample_sha256=sha_file(out/'SAMPLE.private.jsonl'),compiled_manifest_sha256=sha_file(fit/'MANIFEST.json'),
        excluded_first500_manifest_sha256=sha_file(root/'first500_matched_fit_v1/MANIFEST.json'),
        targets_edited=0,semantic_decisions_made=False)
    write_json(out/'SAMPLING.json',summary)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('root','fit','out'):p.add_argument('--'+name,required=True)
    print(json.dumps(prepare(**vars(p.parse_args())),indent=2))
