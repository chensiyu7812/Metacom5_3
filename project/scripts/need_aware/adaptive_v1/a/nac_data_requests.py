#!/usr/bin/env python3
"""Compile explicitly reviewed first-request silver targets via the NAC reader.

No heuristic makes semantic admission decisions. --labels is an authored review
file, and this script binds those decisions to frozen raw-source observations.
"""
import argparse
from pathlib import Path
import json
from collections import Counter
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl, put, digest, file_sha, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import reader_rows

SYSTEM = ('You prepare a short state note for an AI companion before it answers. '
          'Identify only the current explicit task and its stated conditions from the visible request. '
          'Write one GOAL: line. Preserve ambiguity when the request is underspecified. '
          'A greeting does not reveal a private task. Do not answer the request, diagnose the user, '
          'infer hidden needs, or invent facts. Only the goal field is annotated in this task.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--r0',type=Path,required=True);p.add_argument('--labels',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    verify(a.r0);labels=json.loads(a.labels.read_text());fit=[];reviews=[];allocation=readl(a.r0/'split_manifest.private.jsonl')
    for src in ['thoughttrace','prism']:
        queue=readl(a.r0/f'{src}_pilot.private.jsonl')
        if len(queue)!=len(labels[src]):raise ValueError('review coverage mismatch')
        for q,goal in zip(queue,labels[src]):
            if q['split']!='fit' or len(q['messages'])!=1 or q['messages'][0]['role']!='user':
                raise ValueError('first-user-only scope required; model-provider text not cleared')
            if not isinstance(goal,str) or not goal.strip() or '\n' in goal:raise ValueError('invalid goal review')
            messages=[dict(role='system',content=SYSTEM)]+q['messages']
            text=q['messages'][0]['content'];evidence=dict(locator=q['source_locator'],start=0,end=len(text),quote_sha256=digest(text))
            review=dict(pilot_id=q['pilot_id'],family_id=q['family_id'],source_id=q['source_id'],
                source_row_sha256=q['source_row_sha256'],observation_sha256=q['observation_sha256'],
                messages_sha256=digest(messages),chosen_sha256=digest('GOAL: '+goal),
                evidence=[evidence],label=dict(current_goal=goal),reviewer='codex-a-20261211',
                reviewer_kind='ai',annotation_origin='AI-authored silver from human-visible first request',
                human_judgement=False,independent_humans=0,
                decision='qualified_partial_request',
                rationale='The reviewed goal paraphrases the actual first request and retains its stated conditions or uncertainty; no answer or hidden psychological state is asserted.',
                other_tasks={k:'unlabeled in this first-request review' for k in ['write','applicability','feedback','behavior','response','change_keep']},
                hidden_annotations_used=False,source_response_reviewed=False,
                restrictions='Request-field supervision only; not complete conversation qualification or psychological gold.')
            reviews.append(review)
            fit.append(dict(fit_id='nac-data01-'+q['pilot_id'],task_id='nac-data01-'+q['pilot_id'],
                family_id=q['family_id'],split='fit',task_type='semantic',messages=messages,chosen='GOAL: '+goal,
                rejected=[],pair_mask=False,group_id=q['family_id'],reference_evidence_ids=[q['source_id']+':first-user'],
                quality_review_id=digest(review),train_only_authorization='user NAC-Data execution 2026-12-11; plan 3f844a47',
                origin=dict(owner_id=q['owner_id'],source_id=q['source_id'],source_turn=q['cutoff'],
                    source_row_sha256=q['source_row_sha256'],observation_sha256=q['observation_sha256'],
                    input_sha256=digest(messages),target_origin='ai_silver_current_goal',reviewer_kind='ai',
                    reviewer_id=review['reviewer'],independent_human=False,license='human prompt CC-BY-4.0; attribution required',
                    raw_locator=q['source_locator'],parent_split_manifest_sha256=file_sha(a.r0/'split_manifest.private.jsonl'))))
    native=reader_rows(fit,allocation)
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'fit.private.jsonl',fit,lines=True);put(a.out/'reader_fit.private.jsonl',native,lines=True)
    put(a.out/'pilot_review.private.jsonl',reviews,lines=True);put(a.out/'family_split.private.jsonl',allocation,lines=True)
    receipt=dict(stage='Data-R1',status='A_PARTIAL_REQUEST_SILVER_READY',rows=len(fit),families=len({r['family_id'] for r in fit}),
        sources=dict(Counter(q['source_id'].split(':')[0] for q in reviews)),
        task_distribution={'assessment_request_current_goal':len(fit)},other_tasks_admitted=0,
        source_response_admissions=0,pairs=0,edges=0,independent_humans=0,
        full_source_qualification_rate=None,reason='This estimates only first-request field usability in the fixed fit family frame, not whole-source downstream training quality.',
        parent_manifest_sha256=file_sha(a.r0/'manifest.json'),review_file_sha256=file_sha(a.labels),
        original_model_calls=0,model_weight_execution=0,B_acceptance='PENDING',actual_training='NOT_RUN')
    put(a.out/'receipt.json',receipt)
    seal(a.out,metadata=receipt,audiences={'fit.private.jsonl':'B_training','reader_fit.private.jsonl':'B_training','family_split.private.jsonl':'B_host_only'})
    print(json.dumps(receipt))


if __name__=='__main__':main()
