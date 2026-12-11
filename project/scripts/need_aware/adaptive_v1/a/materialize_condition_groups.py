#!/usr/bin/env python3
"""Bind already frozen concrete plans to separately authored condition labels.

Controlled fit diagnostics retain their native parent family. These are neither
new users nor response preference pairs. Gold is never placed in evidence.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,digest,file_sha,seal
from metacom_pm.need_aware.adaptive_v1_data.state_action_v02 import validate,concrete_case


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ['parents','plans','freeze','labels','out']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();freeze=json.loads(a.freeze.read_text())
    if file_sha(a.plans)!=freeze['plan_file_sha256']:raise ValueError('plan changed after freeze')
    plans={r['group']:r for r in json.loads(a.plans.read_text())};parents={r['case_id']:r for r in readl(a.parents)}
    cases=[];edge_rows=[];groups={}
    for spec in json.loads(a.labels.read_text()):
        group=plans[spec['group']];parent=parents[group['parent_case_id']]
        if parent['split']!='fit':raise ValueError('controlled training from protected parent')
        evidence=deepcopy(parent['evidence'])+[dict(evidence_id='EDIT',role='user',text=spec['added_user_text'])]
        cid='IL-C-'+spec['group']+'-'+spec['variant']
        states=[dict(state_id='condition',kind='self_report',epistemic='explicit',proposition=spec['added_user_text'],
            subject='current user',event='current controlled task',time='current turn',scope='this task only',
            evidence_refs=['EDIT'],annotation_status='annotated',rationale=spec['reason'])]
        candidates=[];deps=[]
        for i,(candidate,y,cs) in enumerate(zip(group['plans'],spec['labels'],spec['condition_satisfaction'])):
            candidates.append(dict(plan_id=candidate['aid'],text=candidate['text'],actor=candidate['actor'],
                annotation_status='annotated',label={1:'acceptable',0:'unacceptable',None:'unknown'}[y],
                unknown_type='unobserved_prerequisite_or_preference' if y is None else None,
                evidence_refs=['EDIT'],rationale=spec['reason'],
                necessary_prerequisites=spec['necessary_prerequisites'][i],condition_satisfaction=cs,
                candidate_origin=candidate['origin']))
            # Acceptability never supplies a dependency label. Only an independently
            # annotated relation may create this additional target.
            if 'dependency_relations' in spec:
                rel=spec['dependency_relations'][i]
                if rel is not None:
                    deps.append(dict(state_id='condition',plan_id=candidate['aid'],label=rel['label'],
                        annotation_status='annotated',evidence_refs=rel['evidence_refs'],
                        scope=rel['scope'],rationale=rel['rationale']))
        c=dict(version='nac-state-action-v0.2',case_id=cid,family_id=parent['family_id'],split='fit',variant_kind='controlled',
            evidence=evidence,observation_sha256=digest(evidence),supervision=dict(states=states,plans=candidates,dependencies=deps),
            source=dict(parent['source'],parent_sha256=digest(parent),plan_freeze_sha256=file_sha(a.freeze),
                        controlled_group=spec['group'],controlled_variant=spec['variant'],native_feedback=False),
            review=dict(kind='AI_silver',review_id='Codex-A-controlled-conditions-'+cid,independent_humans=0,
                        independent_semantic_review=False,labels_sha256=file_sha(a.labels)))
        validate(c);cases.append(c);groups[(spec['group'],spec['variant'])]=c
    for name,group in plans.items():
        base=groups[(name,'base')]
        for variant in ['critical','loosen','irrelevant','unknown','feedback','implementation']:
            after=groups[(name,variant)]
            for bp,ap in zip(base['supervision']['plans'],after['supervision']['plans']):
                assert bp['plan_id']==ap['plan_id'] and bp['text']==ap['text']
                edge_rows.append(dict(family_id=base['family_id'],before_case_id=base['case_id'],after_case_id=after['case_id'],
                    aid=bp['plan_id'],type='unknown' if ap['label']=='unknown' else 'keep' if bp['label']==ap['label'] else 'change',
                    intervention=variant,plan_text_sha256=digest(bp['text']),origin='controlled_fit_diagnostic',
                    reply_pair=False))
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'cases.private.jsonl',cases,lines=True)
    put(a.out/'concrete_fit.private.jsonl',[concrete_case(c) for c in cases],lines=True)
    put(a.out/'condition_edges.private.jsonl',edge_rows,lines=True)
    summary=dict(cases=len(cases),source_families=len(plans),fixed_plans=sum(len(g['plans']) for g in plans.values()),
        plan_context_judgments=sum(len(c['supervision']['plans']) for c in cases),edges=len(edge_rows),
        model_calls=0,humans=0,native_user_conditions=False,independent_evaluation=False,
        parent_cases_sha256=file_sha(a.parents),plans_sha256=file_sha(a.plans),labels_sha256=file_sha(a.labels))
    put(a.out/'SUMMARY.json',summary)
    seal(a.out,metadata=summary,audiences={p.name:'B_training' for p in a.out.iterdir()})
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
