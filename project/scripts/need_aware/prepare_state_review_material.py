#!/usr/bin/env python3
"""Source dossiers before new outputs and conditional independent-study sizing."""
import argparse,json,math,os
from pathlib import Path
from statistics import NormalDist
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.state_seal import read_material,jl
from metacom_pm.need_aware.evaluation.system_v2 import DIMENSIONS

def run(a):
    os.umask(0o077);root=Path(a.material);out=Path(a.out)
    if out.exists():raise FileExistsError('new review-material revision required')
    units,cells,specs=read_material(root);dossiers=[]
    for pair in jl(root/'evaluation/human12_pairs.private.jsonl'):
        u=units[pair['task_id']];sp=specs[(pair['task_id'],0)]
        dossiers.append(dict(pair_id=pair['pair_id'],current_request=u['user_turns'][0],
            legal_history_file=str(root/'runtime'/u['history_file']),legal_history_sha256=u['history_sha256'],
            task_contract={k:sp[k] for k in ('task_specific_goal','requirements','prohibitions','personal_fact_references','allowed_alternatives','unknown_policy') if k in sp},
            reply_slots=['X','Y'],reply_status='not_yet_generated_or_assigned',reviewer_id=None,independent_human=False,
            dimensions=list(DIMENSIONS),allowed_judgments=['pass','fail','unknown','not_applicable'],
            instructions=['Inspect the legal source and current beneficiary; quoted writing and assistant suggestions are not automatically user facts.',
            'Accept grounded reasonable alternatives. Cite actual reply/source for a resolved judgment. Missing evidence stays unknown.',
            'Judge task completion and help from actual reply, not trace or routing action. Length stop alone is not failure.',
            'Log actual reviewer identity and prior exposure privately; do not claim independence for an AI-assisted single review.']))
    z=NormalDist().inv_cdf(.975)+NormalDist().inv_cdf(.8);rows=[]
    for q in (.10,.20,.30):
        n=math.ceil(z*z*(q-.05**2)/.05**2)
        for icc in (0,.25):
            rows.append(dict(discordance_assumption=q,absolute_effect=.05,power=.80,alpha_two_sided=.05,
                independent_pairs=n,assumed_mean_tasks_per_family=2,assumed_icc=icc,
                approximate_cluster_adjusted_tasks=math.ceil(n*(1+icc)),formula='ceil((z.975+z.8)^2*(q-delta^2)/delta^2); then design effect 1+(m-1)*ICC',
                approximation_not_final_power_analysis=True))
    report=dict(material_freeze_sha256=sha_file(root/'FREEZE.json'),policy_sha256=digest(__import__('metacom_pm.need_aware.evaluation.state_v1',fromlist=['POLICY']).POLICY),
        main_tasks=24,main_owner_families=len({(c['owner'],c['history_family']) for c in cells.values() if c['source']=='state_main'}),
        old_stop_vs_adaptive_resolved_pairs=11,old_stop_vs_adaptive_repairs=0,old_stop_vs_adaptive_regressions=0,
        note='Zero observed discordance on 11 resolved exposed tasks does not establish zero population variance or equivalence. The 24 targeted units are developmental, not independent confirmation.',
        source_dossiers=len(dossiers),planned_human_replies=24,actual_human_reviews=0,
        sizing_scenarios=rows,future_rule='Use new independent owner/history-family groups, exclude all development and constructed-source families. Lock inclusion and primary contrast before outputs. Recompute paired/cluster power using observed new-state discordance and unknown rate, account for multiplicity/attrition, then request a bounded independent evaluation. No formal answers opened now.',
        formal_test_opened=False,training_proposed=False)
    out.mkdir(parents=True);(out/'human12_source_dossiers.private.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in dossiers));(out/'SUMMARY.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('material','out'):p.add_argument('--'+k,required=True)
    run(p.parse_args())
