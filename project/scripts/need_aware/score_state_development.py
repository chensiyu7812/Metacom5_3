#!/usr/bin/env python3
"""Score a future real seal with the frozen state policy; no polling or model call."""
import argparse,json,os
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.evaluation.state_seal import score,jl
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating
from metacom_pm.need_aware.data.personamem import sha_file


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
    binding=json.loads(Path(a.binding).read_text());kwargs={};adapter=None
    specs={(x['task_id'],x['turn']):x for x in jl(root/'evaluation/tasks.private.jsonl')}
    if a.joint_overlay:
        from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY,effective_specs
        from metacom_pm.need_aware.evaluation.state_joint_adapter import JointAdapter
        if not a.bundle:raise ValueError('joint adapter needs the actual runtime bundle')
        overlay=Path(a.joint_overlay)
        if sha_file(overlay/'FREEZE.json')!=binding['evaluation_overlay_sha256']:raise ValueError('joint overlay identity')
        adapter=JointAdapter(a.bundle,seal,binding)
        specs=effective_specs(root,overlay)[2]
        kwargs=dict(evaluation_policy=POLICY,spec_loader=lambda m:effective_specs(m,overlay),writer_replayer=adapter.replay,
                    delivery_check=adapter.delivery)
    result=score(root,seal,binding,ratings+reused,jl(a.state_reviews) if a.state_reviews else [],jl(a.target_reviews) if a.target_reviews else [],expected_kind=a.expected_kind,**kwargs)
    out.mkdir(parents=True)
    (out/'SUMMARY.json').write_text(json.dumps(result[0],ensure_ascii=False,indent=2)+'\n')
    for name,rows in zip(('reply_checks','writer_checks','state_checks'),result[1:]):
        (out/(name+'.private.jsonl')).write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))
    if adapter:(out/'DELIVERY_CHECKS.json').write_text(json.dumps(adapter.summary(),ensure_ascii=False,indent=2)+'\n')
    header=json.loads((seal/'EXPORT_SUMMARY.json').read_text())
    actual={x['cell_id']:x for x in jl(seal/header['files']['results']['path'])}
    for ref in jl(root/'evaluation/reused_original_results.private.jsonl'):
        actual[ref['cell_id']]=dict(ref['original'],cell_id=ref['cell_id'])
    units={x['unit_id']:x for x in jl(root/'runtime/tasks.private.jsonl')}
    blind=[];key=[]
    for pair in (jl(root/'evaluation/human12_pairs.private.jsonl') if a.expected_kind=='model' else []):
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
    receipt=dict(result_kind=a.expected_kind,semantic_review_pending=a.expected_kind=='model',
        export_summary_sha256=sha_file(seal/'EXPORT_SUMMARY.json'),binding_sha256=sha_file(a.binding),
        material_freeze_sha256=sha_file(root/'FREEZE.json'),evaluation_overlay_sha256=binding.get('evaluation_overlay_sha256'),
        artifacts={p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()},
        no_gpu_or_model_call=True,independent_human_review=False)
    (out/'SCORING_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(dict(scored_positions=sum(v['planned'] for v in result[0]['cells'].values()),human_packets=len(blind))))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('material','sealed','binding','out'):p.add_argument('--'+k,required=True)
    for k in ('ratings','state-reviews','target-reviews','prior-ratings'):p.add_argument('--'+k)
    p.add_argument('--joint-overlay');p.add_argument('--bundle')
    p.add_argument('--expected-kind',choices=('model','plumbing'),default='model')
    run(p.parse_args())
