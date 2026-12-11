#!/usr/bin/env python3
"""Compile reviewed private annotations into an isolated CPU-only pilot bundle."""
import argparse
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import reader_rows
from metacom_pm.need_aware.adaptive_v1_data.mechanism import validate_pilot, masked_admissibility

SYSTEM = ('Review the quoted conversation for the current AI assistant. Return a bounded JSON '
          'support plan with source-grounded state, concrete candidate actions, acceptable '
          'alternatives, forbidden actions, unresolved prerequisites, scoped revisions and '
          'history applicability. Prior human-supporter biography is not yours. User reports '
          'are not independently verified facts. Do not produce a final reply or write memory.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['inputs', 'parent', 'protected', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--annotations',default='pilot32_annotations.final.private.json')
    parser.add_argument('--version',default='NAC-Data-v0.2-mechanism-pilot1')
    args = parser.parse_args(); root = args.inputs
    verify(args.parent)
    cases = readl(root/'pilot32_inputs/cases.private.jsonl')
    annotations = json.loads((root/args.annotations).read_text())
    edges = readl(root/'pilot_plan_edges.private.jsonl')
    parents = readl(args.parent/'fit.private.jsonl')
    allocations = readl(args.parent/'family_split.private.jsonl')
    protected = args.protected.read_text().splitlines()
    summary = validate_pilot(cases, annotations, edges, parents, allocations, protected)
    source_seal = json.loads((root/'pilot32_inputs/SEAL.json').read_text())
    for name, sha in source_seal.items():
        expected = sha['sha256'] if isinstance(sha, dict) else sha
        if file_sha(root/'pilot32_inputs'/name) != expected:
            raise ValueError('input seal mismatch')
    by = {r['case_id']: r for r in cases}; fit = []
    for a in annotations:
        c = by[a['case_id']]
        # Reviewer identity and quality receipts are provenance, not target tokens.
        target = {k: a[k] for k in ['state', 'required_goals', 'candidate_actions',
                  'acceptable_action_sets', 'unacceptable_actions', 'unresolved_actions',
                  'natural_history_applicability', 'revision', 'candidate_pool_exhaustive']}
        messages = [dict(role='system', content=SYSTEM)] + [dict(role=e['role'], content=e['text']) for e in c['evidence']]
        fit.append(dict(fit_id='nac-mechanism-'+digest([c['parent_fit_id'], target])[:24],
            task_id=c['task_id'], family_id=c['family_id'], split='fit', task_type='semantic',
            messages=messages, chosen=json.dumps(target, ensure_ascii=False, sort_keys=True),
            rejected=[], pair_mask=False, group_id=c['family_id'],
            quality_review_id='AI-source-mechanism:'+digest(a),
            reference_evidence_ids=[e['evidence_id'] for e in c['evidence']],
            train_only_authorization='2026-12-11 user: independent fit mechanism pilot; no model execution authorization',
            origin=dict(owner_id=c['source_owner'], origin_type='AI_silver_on_native_fit_prefix',
                        parent_fit_id=c['parent_fit_id'], parent_row_sha256=c['parent_row_sha256'],
                        source_group=next(r.get('source_group', c['family_id']) for r in allocations if r['family_id']==c['family_id']),
                        annotation_sha256=digest(a), independent_humans=0, outcome_observed=False)))
    allocation = [r for r in allocations if r['family_id'] in {c['family_id'] for c in cases}]
    native = reader_rows(fit, allocation)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, rows in [('fit', fit), ('reader_fit', native), ('cases', cases),
                       ('annotations', annotations), ('plan_edges', edges),
                       ('masked_admissibility', masked_admissibility(annotations)),
                       ('family_split', allocation), ('groups', [])]:
        put(args.out/(name+'.private.jsonl'), rows, lines=True)
    # Human pilot forms: 20 families, independent response order, no silver labels.
    selected = sorted(cases, key=lambda c: digest(['human-pilot20', c['family_id']]))[:20]
    gold = {a['case_id']: a for a in annotations}; mapping=[]
    for reviewer in ['human-rater-1', 'human-rater-2']:
        forms=[]
        for c in selected:
            a=gold[c['case_id']]
            choices=sorted(a['candidate_actions'], key=lambda x: digest([reviewer,c['case_id'],x['action_id']]))
            blind='HP-'+digest([reviewer,c['case_id']])[:16]
            forms.append(dict(blind_id=blind,evidence=c['evidence'],reviewer_kind='human',reviewer_id=None,
                              instruction='Judge each candidate separately: acceptable, unacceptable, unresolved. Multiple acceptable plans allowed; unknown feasibility is not execution approval. Give evidence and a brief reason. Do not consult other forms, silver labels, or another reviewer before locking.',
                              candidates=[dict(option_id=f'O{i}',plan=v['plan'],label=None,evidence_refs=[],reason=None) for i,v in enumerate(choices,1)]))
            mapping.append(dict(blind_id=blind,case_id=c['case_id'],reviewer=reviewer,option_map={f'O{i}':v['action_id'] for i,v in enumerate(choices,1)}))
        put(args.out/(reviewer+'.private.jsonl'), forms, lines=True)
    put(args.out/'human_mapping.private.jsonl', mapping, lines=True)
    summary.update(version=args.version,status='AI_REVIEWED_PILOT_B_ACCEPTANCE_PENDING',
                   native_reader_rows=len(native),human_pilot_families=20,human_assignments=40,
                   parent_manifest_sha256=file_sha(args.parent/'manifest.json'),
                   parent_fit_sha256=file_sha(args.parent/'fit.private.jsonl'),
                   definition='32 inherited fit source families; new supervision, not new independent participants',
                   training_status='NOT_RUN',parent_v01_unchanged=True,
                   protected_component_overlap=0,annotation_identity='one AI author with source-bound second pass; no independent semantic review',
                   input_hashes={name:file_sha(root/name) for name in ['pilot32_inputs/cases.private.jsonl',args.annotations,'pilot_plan_edges.private.jsonl','feedback6_review.private.jsonl']})
    put(args.out/'receipt.json',summary)
    seal(args.out,metadata=summary,audiences={'fit.private.jsonl':'B_training','reader_fit.private.jsonl':'B_training','plan_edges.private.jsonl':'B_training'})
    print(json.dumps(summary,ensure_ascii=False))


if __name__ == '__main__':
    main()
