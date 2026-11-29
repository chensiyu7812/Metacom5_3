#!/usr/bin/env python3
"""Score a future real seal with the frozen state policy; no polling or model call."""
import argparse,json,os
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.evaluation.state_seal import score,jl


def run(a):
    os.umask(0o077);out=Path(a.out)
    if out.exists():raise FileExistsError('new immutable score revision required')
    root=Path(a.material);seal=Path(a.sealed)
    result=score(root,seal,json.loads(Path(a.binding).read_text()),jl(a.ratings) if a.ratings else [],jl(a.state_reviews) if a.state_reviews else [],jl(a.target_reviews) if a.target_reviews else [])
    out.mkdir(parents=True)
    (out/'SUMMARY.json').write_text(json.dumps(result[0],ensure_ascii=False,indent=2)+'\n')
    for name,rows in zip(('reply_checks','writer_checks','state_checks'),result[1:]):
        (out/(name+'.private.jsonl')).write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))
    header=json.loads((seal/'EXPORT_SUMMARY.json').read_text())
    actual={x['cell_id']:x for x in jl(seal/header['files']['results']['path'])}
    for ref in jl(root/'evaluation/reused_original_results.private.jsonl'):
        actual[ref['cell_id']]=dict(ref['original'],cell_id=ref['cell_id'])
    units={x['unit_id']:x for x in jl(root/'runtime/tasks.private.jsonl')}
    specs={(x['task_id'],x['turn']):x for x in jl(root/'evaluation/tasks.private.jsonl')}
    blind=[];key=[]
    for pair in jl(root/'evaluation/human12_pairs.private.jsonl'):
        tid=pair['task_id'];unit=units[tid];sp=specs[(tid,0)]
        order=sorted(pair['arms'],key=lambda arm:digest([pair['pair_id'],arm,'blind-order']))
        for side,arm in zip(('X','Y'),order):
            cid=digest([tid,arm,0]);r=actual[cid];pid=digest([pair['pair_id'],side])
            blind.append(dict(packet_id=pid,pair_id=pair['pair_id'],side=side,current_request=unit['user_turns'][0],
                legal_history_file=str(root/'runtime'/unit['history_file']),legal_history_sha256=unit['history_sha256'],
                contract={k:sp[k] for k in ('task_specific_goal','requirements','prohibitions','personal_fact_references','allowed_alternatives','unknown_policy') if k in sp},
                status=r['status'],reply=r.get('output') if r['status']=='completed' else None,
                reviewer_id=None,review_status='unassigned_not_reviewed',no_independent_human_claim=True))
            key.append(dict(packet_id=pid,cell_id=cid,arm=arm,reply_sha256=text_hash(r['output']) if r['status']=='completed' else None))
    for name,rows in [('human24.blind.private.jsonl',blind),('human24.key.private.jsonl',key)]:
        (out/name).write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))
    print(json.dumps(dict(scored_positions=sum(v['planned'] for v in result[0]['cells'].values()),human_packets=len(blind))))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('material','sealed','binding','out'):p.add_argument('--'+k,required=True)
    for k in ('ratings','state-reviews','target-reviews'):p.add_argument('--'+k)
    run(p.parse_args())
