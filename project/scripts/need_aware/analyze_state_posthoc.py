#!/usr/bin/env python3
"""Recompute the limited 18-task STOP/rule extension; never rewrites old scores."""
import argparse,json,os
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.system_v2 import aggregate,paired

def jl(p):return [json.loads(x) for x in Path(p).read_text().splitlines() if x]
def run(a):
    os.umask(0o077);root=Path(a.root);out=Path(a.out)
    if out.exists():raise FileExistsError('new analysis revision required')
    packets=jl(root/'posthoc36_packets.private.jsonl');ratings=jl(root/'posthoc36_ratings.private.jsonl')
    assert len(packets)==len(ratings)==36
    tasks={x['task_id'] for x in packets};assert len(tasks)==18
    rr=jl(root/'posthoc_score/checks.private.jsonl')
    rr=[r for r in rr if r['task_id'] in tasks and r['arm'] in ('STOP','visible_rule','fixed_B1','base_self_select')]
    assert len(rr)==72 and all(x['reviewed'] for x in rr)
    old={r['cell_id']:r for r in jl(a.old_ratings)}
    combined={r['cell_id']:r for r in jl(root/'ratings_with_posthoc.private.jsonl')}
    assert all(combined[k]==v for k,v in old.items()),'old ratings changed'
    pair_rows=[]
    for p in packets:
        r=combined[p['cell_id']];same=p['identical_previous_rating_cell']
        assert r['reply_sha256']==p['reply_sha256'] and r['posthoc']
        if same:assert old[same]['reply_sha256']==p['reply_sha256']
        pair_rows.append(dict(pair_no=p['pair_no'],arm=p['arm'],reply_sha256=p['reply_sha256'],
            rating_sha256=digest(r),reused_exact_previous_rating=bool(same)))
    summary=dict(protocol='naa-posthoc-PM18-stop-rule-v1',posthoc=True,new_review_slots=36,
        distinct_changed_slots=sum(not p['identical_previous_rating_cell'] for p in packets),
        reused_exact_reply_slots=sum(bool(p['identical_previous_rating_cell']) for p in packets),
        old_ratings_unchanged=len(old),independent_human_review=False,
        counts=aggregate(rr),paired=[paired(rr,'PM60',a,b) for a,b in
         [('STOP','base_self_select'),('visible_rule','base_self_select'),('fixed_B1','STOP'),('fixed_B1','visible_rule')]],
        source_hashes={p.name:sha_file(p) for p in [root/'posthoc36_packets.private.jsonl',root/'posthoc36_ratings.private.jsonl',root/'posthoc_score/checks.private.jsonl',Path(a.old_ratings)]},
        conclusions_limits=['No new generation; old primary policy and blind60 unchanged.',
          'Same replies reuse the earlier single AI-assisted judgment, not a second reviewer.',
          'Reasonable generic help does not prove historical need was noticed; absence of a provable requirement is not proof memory never matters.',
          'Posthoc and small exposed sample; not confirmatory or equivalent-quality evidence.'])
    out.mkdir(parents=True);(out/'SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    (out/'reply_rating_provenance.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in pair_rows))
    print(json.dumps({k:summary[k] for k in ('new_review_slots','distinct_changed_slots','reused_exact_reply_slots')}))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('root','old-ratings','out'):p.add_argument('--'+key,required=True)
    run(p.parse_args())
