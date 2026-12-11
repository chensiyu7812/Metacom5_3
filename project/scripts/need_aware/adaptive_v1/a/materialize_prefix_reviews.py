#!/usr/bin/env python3
"""Bind explicit AI prefix annotations to the frozen source-only review pool."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,digest,file_sha
from metacom_pm.need_aware.adaptive_v1_data.state_action_v02 import validate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pool',type=Path,required=True);p.add_argument('--annotations',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    ann=json.loads(a.annotations.read_text());out=[]
    for row in readl(a.pool):
        label=ann[row['review_key']];ev=[dict(evidence_id='E'+str(i),role=m['role'],text=m['content']) for i,m in enumerate(row['messages'])]
        user_refs=[e['evidence_id'] for e in ev if e['role']=='user'];last=ev[-1]['evidence_id']
        states=[dict(state_id='S'+str(i),kind=k,epistemic=ep,proposition=t,annotation_status='annotated',
                     subject='unobserved task information' if k=='unknown' else 'current user' if k not in {'goal','appraisal'} else 'as attributed in proposition',
                     event='current dialogue task',time='as of visible prefix; no calendar inferred',
                     scope='this task, not permanent preference',evidence_refs=user_refs,
                     rationale='AI review of the complete supplied public prefix; no private Reason/Reaction or future answer used')
                for i,(k,ep,t) in enumerate(label['states'])]
        sup=dict(states=states)
        if 'feedback' in label:
            kind,interpretation=label['feedback'];sup['feedback']=[dict(annotation_status='annotated',label=kind,
                interpretation=interpretation,rationale=interpretation,reaction_ref=last,
                candidate_target_refs=[ev[-2]['evidence_id']],target_refs=[ev[-2]['evidence_id']],
                evidence_refs=[ev[-2]['evidence_id'],last],time_scope='current reaction',causal_effect_observed=False)]
        if 'relation' in label:
            kind,old,new=label['relation'];sup['relations']=[dict(annotation_status='annotated',label=kind,
                old_proposition=old,new_proposition=new,prior_observed=True,old_evidence_refs=[user_refs[0]],
                new_evidence_refs=[last],evidence_refs=user_refs,scope='current information request',
                time_basis=None,rationale='Adds a year and show identity without establishing a historical-world correction.')]
        c=dict(version='nac-state-action-v0.2',case_id='IL-'+row['review_key'],family_id=row['family_id'],split='fit',
               variant_kind='native',evidence=ev,observation_sha256=digest(ev),supervision=sup,
               source=dict(dataset=row['source'],source_id=row['source_id'],cutoff=row['cutoff'],
                   parent_sha256=row['raw_sha256'],qualification=('inherited ESConv family fit; prefix-only reassessment, retrospective ESCA labels not reused'
                       if row['source']=='ESCA/ESConv' else 'inherited data_m1ab WildFeedback fit; recovered original_idx and exposure guard rechecked' if row['source']=='WildFeedback' else 'inherited Data-R0 fit; user text research extraction; model text observation only'),
                   source_family='ESConv' if row['source']=='ESCA/ESConv' else row['source'],esca_index=row.get('esca_index'),
                   review_pool_sha256=file_sha(a.pool),private_annotations_in_input=False),
               review=dict(kind='AI_silver',review_id='Codex-A-integration-prefix-'+row['review_key'],
                           independent_humans=0,independent_semantic_review=False,annotations_sha256=file_sha(a.annotations)))
        validate(c);out.append(c)
    if a.out.exists():raise ValueError('refuse overwrite')
    put(a.out,out,lines=True);print(json.dumps(dict(cases=len(out),families=len({c['family_id'] for c in out}),
        state_atoms=sum(len(c['supervision']['states']) for c in out),feedback=sum(len(c['supervision'].get('feedback',[])) for c in out),humans=0)))


if __name__=='__main__':main()
