#!/usr/bin/env python3
"""CPU-only archive of semantic state-adaptation proposals from completed runs.

Consumes structured dispositions, never keywords or model calls. Does not alter
calibration, the running executor, or G1/Gclean admission. All proposals retain
both delivered inputs and provenance; missing state annotations remain unknown.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from resource_semantic_calibration import sha, unique, write_json, write_rows


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read_rows(path):
    with Path(path).open() as stream:
        return [json.loads(line, object_pairs_hook=no_duplicates) for line in stream if line.strip()]


def proposal(row):
    """Explicit semantic output fields only; a proposal is not a confirmed change."""
    if row.get('disposition') == 'semantic_adaptation':
        return 'merged_disposition'
    judge = row.get('judgement') or {}
    if any(judge.get(k) == 'semantic_adaptation' for k in ('proposed_disposition', 'disposition')):
        return 'teacher_proposal'
    if (row.get('result') or {}).get('semantic_adaptation_candidate') is True:
        return 'repair_proposal'
    if row.get('semantic_adaptation_candidate') is True:
        return 'target_proposal'
    if any(v.get(k) == 'semantic_adaptation' for v in row.get('views', {}).values()
           if isinstance(v, dict) for k in ('proposed_disposition', 'disposition')):
        return 'side_proposal'
    return None


def check_assessment(assessment, task, views):
    """Check identity and citation location, NOT semantic correctness."""
    if assessment['status'] not in ('proposed', 'confirmed', 'unknown'):
        raise ValueError('invalid assessment status')
    if not assessment.get('reviewer_identity'):
        raise ValueError('state assessment needs reviewer identity')
    if assessment['status'] == 'confirmed':
        for field in ('conflict_types', 'before', 'after', 'expected_behavior_by_side', 'ordering'):
            if not assessment.get(field):
                raise ValueError(f'confirmed assessment missing {field}')
        if assessment.get('same_target_invalid') is not True:
            raise ValueError('confirmed change must establish different correct behavior')
        if set(assessment['expected_behavior_by_side']) != {'G1', 'Gclean'}:
            raise ValueError('both behavior conditions required')
        for state in (assessment['before'], assessment['after']):
            for field in ('state', 'subject', 'speaker', 'time_scope', 'conditions', 'evidence'):
                if field not in state:
                    raise ValueError(f'missing state field: {field}')
            if not state['evidence']:
                raise ValueError('confirmed state needs actual evidence')
    def check(node):
        if isinstance(node, dict):
            if 'exact_quote' in node:
                vid, idx, quote = node.get('view_id'), node.get('message_index'), node['exact_quote']
                if vid not in task['views'].values() or type(idx) is not int:
                    raise ValueError('citation does not belong to this task')
                messages = views[vid]['messages']
                if not isinstance(quote, str) or not quote or not 0 <= idx < len(messages) or quote not in messages[idx]['content']:
                    raise ValueError('unverifiable state citation')
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)
    check(assessment)


def preserve(pool, sources, out, assessments=None):
    pool, out = Path(pool), Path(out)
    task_file, view_file = pool / 'runtime/records.private.jsonl', pool / 'runtime/views.private.jsonl'
    all_files = [task_file, view_file, *map(Path, sources)] + ([Path(assessments)] if assessments else [])
    before = {str(p.resolve()): sha(p) for p in all_files}
    tasks, views = unique(read_rows(task_file), 'example_id'), unique(read_rows(view_file), 'view_id')
    if any(r['split'] != 'fit' for r in tasks.values()):
        raise ValueError('only the existing fit pool is allowed')
    annotations = unique(read_rows(assessments), 'example_id') if assessments else {}
    loaded = [(Path(p), read_rows(p)) for p in sources]
    variants = {tid: {hashlib.sha256(t['original_target'].encode()).hexdigest(): t['original_target']}
                for tid, t in tasks.items()}
    for _, records in loaded:
        for row in records:
            tid = row.get('example_id') or row.get('key', '').split('|')[0]
            if tid not in tasks:
                raise ValueError(f'output task outside frozen fit pool: {tid}')
            text = row.get('target') or (row.get('result') or {}).get('revised_target')
            if isinstance(text, str) and text.strip():
                variants[tid][hashlib.sha256(text.encode()).hexdigest()] = text
    observed, evidence, flagged = set(), {}, {}
    for file, records in loaded:
        for lineno, row in enumerate(records, 1):
            tid = row.get('example_id') or row.get('key', '').split('|')[0]
            if tid not in tasks:
                raise ValueError(f'output task outside frozen fit pool: {tid}')
            task = tasks[tid]
            if 'view_id' in row and row['view_id'] not in task['views'].values():
                raise ValueError('output view differs from delivered input')
            if 'target_sha256' in row and row['target_sha256'] not in variants[tid]:
                raise ValueError('unbound target: supply the corresponding actual R/target output')
            observed.add(tid)
            evidence.setdefault(tid, []).append(dict(file=str(file.resolve()), line=lineno, output=row))
            reason = proposal(row)
            if reason:
                flagged.setdefault(tid, []).append(reason)
    for tid, annotation in annotations.items():
        if tid not in tasks:
            raise ValueError('assessment task outside frozen pool')
        check_assessment(annotation, tasks[tid], views)
        flagged.setdefault(tid, []).append('explicit_source_assessment')
    candidates = []
    index = []
    for tid, task in tasks.items():
        index.append(dict(example_id=tid, original_order=task['order'],
            original_target_sha256=task['original_target_sha256'], views=task['views'],
            source_family=task['source_family'], source_type=task['source_type'],
            output_observed=tid in observed, explicit_adaptation_signal=tid in flagged))
        if tid not in flagged:
            continue
        candidates.append(dict(schema='naa-state-adaptation-candidate-v1',
            example_id=tid, original_task=task,
            delivered_inputs={side: views[vid] for side, vid in task['views'].items()},
            signals=flagged[tid], semantic_outputs=evidence.get(tid, []),
            state_assessment=annotations.get(tid, dict(status='unknown', reviewer_identity=None,
                conflict_types=None, before=None, after=None, ordering='unknown',
                expected_behavior_by_side=None, same_target_invalid=None,
                reason='No aligned state/behavior source assessment supplied; retain complete inputs and original model proposals.')),
            original_same_target=task['original_target'],
            target_variants_by_utf8_sha256=variants[tid],
            retention_does_not_confirm_transition=True,
            Gclean_G1_are_not_automatically_temporal_before_after=True,
            same_target_training_eligible=False, state_training_eligible=False))
    for file, expected in before.items():
        if sha(file) != expected:
            raise ValueError(f'input changed during snapshot: {file}; retry after sealed completion')
    out.mkdir(parents=True, exist_ok=False)
    write_rows(out / 'CANDIDATES.private.jsonl', candidates)
    write_rows(out / 'POOL_RETENTION_INDEX.private.jsonl', index)
    summary = dict(schema='naa-state-candidate-preservation-v1',
        fixed_pool=len(tasks), outputs_observed_tasks=len(observed),
        tasks_without_supplied_outputs=len(tasks)-len(observed), candidates=len(candidates),
        assessment_status=dict(Counter(r['state_assessment']['status'] for r in candidates)),
        inputs=before, candidate_records_deleted=0, model_calls=0, gpu_seconds=0,
        training_records_admitted=0, calibration_modified=False,
        files={p.name: sha(p) for p in out.iterdir()},
        interpretation='Zero candidates means no explicit signal in these supplied outputs, not absence of state changes in the pool. Only citation syntax is checked; this exporter is not a semantic judge.')
    write_json(out / 'MANIFEST.json', summary)
    return {k: v for k, v in summary.items() if k not in ('inputs', 'files')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--source', dest='sources', action='append', required=True,
                        help='completed canonical merge/J/JM/R/target JSONL; repeat for multiple files')
    parser.add_argument('--assessments', help='existing explicit source assessments, never inferred by this tool')
    parser.add_argument('--out', required=True)
    print(json.dumps(preserve(**vars(parser.parse_args())), indent=2))
