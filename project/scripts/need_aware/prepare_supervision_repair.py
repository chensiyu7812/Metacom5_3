#!/usr/bin/env python3
"""One final source-grounded supervision pass; no advice-template admission gate."""
import argparse,json,os
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.data.contracts import load_runtime,digest
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.response_data import jsonl,sources
from metacom_pm.need_aware.data.personamem import write_json,write_jsonl,sha_file,parse_literal


def run(a):
    os.umask(0o077);root=Path(a.original);out=Path(a.out);iso=Path(a.isolated)
    if out.exists():raise FileExistsError('single immutable repair pass')
    allocation=json.loads((root/'ALLOCATION.json').read_text())
    original,prov,source=sources(a.source,a.training)
    tasks={t.task_id:t for t in load_runtime(iso/'runtime/tasks.jsonl')}
    splits={o:k for k,v in allocation['original_split'].items() for o in v}
    done=json.loads((root/'supply/SUPPLY_DONE.json').read_text())
    candidates=[];groups=defaultdict(list)
    for old in original:
        t=tasks[old.task_id];r=source[t.task_id];part=splits[t.persona_group]
        cat={k:r[k] for k in ('who','pref_type','updated','sensitive_info')}
        c=dict(task_id=t.task_id,owner=t.persona_group,history_family=t.source_family,split=part,
            source_row=prov[t.task_id]['source_row'],source_revision=t.dataset_revision,category=cat,
            original_request=t.user_query,positive=r['correct_answer'],negatives=parse_literal(r['incorrect_answers']),
            direct_status=prov[t.task_id]['direct_status'],direct_spans=prov[t.task_id]['verified_spans'],
            runtime_task=t.to_dict(),old_task_sha256=digest(old.to_dict()),
            b1_file=str(root/'supply/runtime'/f'{t.task_id}.json'),
            b1_sha256=done['runtime_manifest'][f'{t.task_id}.json'],
            support_status='unreviewed_official_weak_candidate',training_allowed=False,
            not_unique_truth=True,negative_default='unknown_or_reasonable_alternative')
        candidates.append(c)
        if part in ('fit','tune') and c['direct_status']=='located_unique':groups[(part,cat['pref_type'])].append(c)
    selected=[]
    for (part,cat),rr in sorted(groups.items()):
        selected.extend(sorted(rr,key=lambda c:digest(['final-supervision-review-20261129',c['task_id']]))[:(8 if part=='fit' else 2)])
    resolver=HistoryResolver(iso/'runtime');packets=[]
    for i,c in enumerate(selected):
        t=tasks[c['task_id']];rr=resolver.resolve(t);by={r.source_id:r for r in rr}
        ids={s['source_id'] for s in c['direct_spans']}
        for s in c['direct_spans']:
            r=by[s['source_id']]
            if r.coordinates!=s['coordinates'] or r.original_text_sha256!=s['original_text_sha256']:raise ValueError('Direct locator mismatch')
        orders={by[k].order+j for k in ids for j in (-1,0,1)}
        records=[r.to_dict() for r in rr if r.order in orders]
        if sha_file(c['b1_file'])!=c['b1_sha256']:raise ValueError('B1 frozen supply changed')
        supply=json.loads(Path(c['b1_file']).read_text())
        if supply['task_sha256']!=c['old_task_sha256']:raise ValueError('B1 source task identity')
        for e in supply['evidence_records']:
            r=by[e['source_id']]
            if r.original_text_sha256!=e['original_text_sha256'] or r.original_text!=e['original_text']:raise ValueError('B1 legal content changed')
        packets.append(dict(index=i,**c,records=records,direct_ids=sorted(ids),
            b1_source_ids=supply['trace']['delivered_ids'],
            b1_covers_direct=ids<=set(supply['trace']['delivered_ids']),
            review_scope='Located original dialogue plus immediate context, full legal history available for targeted checks; no hidden profile.',
            legal_history_root=str(iso/'runtime')))
    write_jsonl(out/'evaluation/CANDIDATES.private.jsonl',candidates)
    write_jsonl(out/'evaluation/REVIEW_PACKETS.private.jsonl',packets)
    write_json(out/'evaluation/SELECTION.json',dict(seed='final-supervision-review-20261129',
        selection='hash order within fit/tune and original pref_type among located_unique; 8 fit + 2 tune per category; no output/answer screening',
        task_ids=[r['task_id'] for r in packets],counts=dict(Counter(x['split'] for x in packets)),
        category_counts=dict(Counter(x['category']['pref_type'] for x in packets)),
        status='fixed before annotation; bounded source review, not population prevalence',
        original_allocation_sha256=sha_file(root/'ALLOCATION.json'),
        original_official_candidates_sha256=sha_file(root/'official_source/CANDIDATES.private.jsonl'),
        all_4000_retained=True,old_advice_screen_not_used=True))
    print(json.dumps({'candidates':len(candidates),'sample':len(packets),'categories':dict(Counter(x['category']['pref_type'] for x in packets))}))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('original','isolated','source','training','out'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
