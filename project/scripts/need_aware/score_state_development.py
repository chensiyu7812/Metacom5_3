#!/usr/bin/env python3
"""Score a future real seal with the frozen state policy; no polling or model call."""
import argparse,json,os
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.evaluation.state_seal import score,jl
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating


def reuse_prior_ratings(material, old_ratings):
    old={r['cell_id']:r for r in old_ratings};specs={(s['task_id'],s['turn']):s for s in jl(material/'evaluation/tasks.private.jsonl')}
    cells={c['cell_id']:c for c in jl(material/'evaluation/cells.private.jsonl')};out=[]
    for ref in jl(material/'evaluation/reused_original_results.private.jsonl'):
        prior=old.get(ref['original_cell_id'])
        if prior is None:continue
        c=cells[ref['cell_id']];sp=specs[(c['task_id'],c['turn'])]
        required=[kind+':'+x['id'] for kind in ('personal_fact_references','requirements','prohibitions') for x in sp.get(kind,[])]
        validate_rating(prior,ref['original']['output'],required)
        r=dict(prior,cell_id=ref['cell_id'],review_reuse=dict(original_cell_id=ref['original_cell_id'],original_rating_sha256=digest(prior),new_independent_review=False))
        # Old resource cell IDs belong to the old comparison; preserve them for
        # audit but do not mislabel them as new same-task counterfactuals.
        if r.get('resource_review'):
            r['prior_resource_review']=r['resource_review'];r['resource_review']={}
        out.append(r)
    return out


def run(a):
    os.umask(0o077);out=Path(a.out)
    if out.exists():raise FileExistsError('new immutable score revision required')
    root=Path(a.material);seal=Path(a.sealed)
    ratings=jl(a.ratings) if a.ratings else []
    reused=reuse_prior_ratings(root,jl(a.prior_ratings)) if a.prior_ratings else []
    if {r['cell_id'] for r in ratings}&{r['cell_id'] for r in reused}:raise ValueError('do not overwrite reused historical semantic judgments')
    from transformers import AutoTokenizer
    tokenizer=AutoTokenizer.from_pretrained(a.tokenizer,local_files_only=True)
    count=lambda s:len(tokenizer.encode(s,add_special_tokens=False))
    result=score(root,seal,json.loads(Path(a.binding).read_text()),ratings+reused,jl(a.state_reviews) if a.state_reviews else [],jl(a.target_reviews) if a.target_reviews else [],
                 count_tokens=count,allow_plumbing=a.plumbing_interface_check)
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
    for k in ('material','sealed','binding','out','tokenizer'):p.add_argument('--'+k,required=True)
    p.add_argument('--plumbing-interface-check',action='store_true',help='CPU plumbing seal: interface replay only, never results')
    for k in ('ratings','state-reviews','target-reviews','prior-ratings'):p.add_argument('--'+k)
    run(p.parse_args())
