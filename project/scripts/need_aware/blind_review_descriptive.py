"""Read-only descriptive aggregation of frozen AI reviews, never re-annotation.

Public output contains counts/hashes only: no reply, source, view ID, X/Y rates,
model attribution or pair winner. Statistical independence is not inferred.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

DIMENSIONS = ('request_need', 'subject_time_condition_relation',
              'resource_applicability', 'behavior_realization',
              'facts_task_help', 'uncertainty_inference_severity')
STATUSES = ('adequate', 'partial_or_minor', 'material_error', 'uncertain', 'not_applicable')
ERROR_TYPES = ('understanding', 'reasoning', 'resource_applicability',
               'behavior_realization', 'general_knowledge', 'expression')
SEVERITIES = ('minor', 'moderate', 'severe')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _counts(values, names):
    c = Counter(values)
    return {name: c[name] for name in names}


def aggregate(rows, errors):
    if not rows or len({r['item_id'] for r in rows}) != len(rows):
        raise ValueError('Empty or duplicate review item')
    if len({r['ordinal'] for r in rows}) != len(rows):
        raise ValueError('Duplicate ordinal')
    by_id = {r['item_id']: r for r in rows}
    flattened = []
    for r in rows:
        if r['human_judgement'] or r['mapping_read'] or not r['source_and_both_replies_read_in_full']:
            raise ValueError('Unexpected review provenance')
        for side in ('X', 'Y'):
            d = r[side]['dimensions']
            if set(d) != set(DIMENSIONS) or not set(d.values()) <= set(STATUSES):
                raise ValueError('Unknown or missing dimension/status')
        flattened += [dict(ordinal=r['ordinal'], item_id=r['item_id'], **e) for e in r['errors']]
    canonical = lambda xs: sorted(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in xs)
    if canonical(flattened) != canonical(errors):
        raise ValueError('Flat annotations disagree with frozen per-pair annotations')
    annotations_by_reply = {(r['item_id'], s): [] for r in rows for s in ('X', 'Y')}
    for e in errors:
        if (e['item_id'] not in by_id or e['side'] not in ('X', 'Y')
                or e['ordinal'] != by_id[e['item_id']]['ordinal']
                or e['error_type'] not in ERROR_TYPES or e['severity'] not in SEVERITIES):
            raise ValueError('Invalid error annotation')
        annotations_by_reply[e['item_id'], e['side']].append(e)

    def units(subset):
        return dict(annotations=len(subset),
                    replies=len({(e['item_id'], e['side']) for e in subset}),
                    distinct_task_views=len({e['item_id'] for e in subset}))

    dimensions = {}
    for dim in DIMENSIONS:
        counts = _counts((r[s]['dimensions'][dim] for r in rows for s in ('X', 'Y')), STATUSES)
        dimensions[dim] = dict(reply_counts=counts, reply_denominator=2*len(rows),
            both_replies_material_tasks=sum(all(r[s]['dimensions'][dim] == 'material_error'
                                               for s in ('X', 'Y')) for r in rows))
    types = {}
    for kind in ERROR_TYPES:
        subset = [e for e in errors if e['error_type'] == kind]
        types[kind] = dict(**units(subset),
            severity_annotations=_counts((e['severity'] for e in subset), SEVERITIES),
            shared_type_task_views=sum(all(any(e['error_type'] == kind for e in annotations_by_reply[r['item_id'], s])
                                          for s in ('X', 'Y')) for r in rows))
    has_material = lambda r, s: 'material_error' in r[s]['dimensions'].values()
    has_deficit = lambda r, s: any(v in ('partial_or_minor', 'material_error') for v in r[s]['dimensions'].values())
    common = dict(
        both_material_any_dimension=sum(all(has_material(r, s) for s in ('X', 'Y')) for r in rows),
        both_material_same_dimension=sum(any(all(r[s]['dimensions'][d] == 'material_error' for s in ('X', 'Y'))
                                            for d in DIMENSIONS) for r in rows),
        both_partial_or_material_any_dimension=sum(all(has_deficit(r, s) for s in ('X', 'Y')) for r in rows),
        both_have_error_annotation=sum(all(annotations_by_reply[r['item_id'], s] for s in ('X', 'Y')) for r in rows),
        both_have_same_annotated_type=sum(any(all(any(e['error_type'] == kind for e in annotations_by_reply[r['item_id'], s])
                                                for s in ('X', 'Y')) for kind in ERROR_TYPES) for r in rows),
        both_have_severe_annotation=sum(all(any(e['severity'] == 'severe' for e in annotations_by_reply[r['item_id'], s])
                                           for s in ('X', 'Y')) for r in rows))
    worst = []
    for es in annotations_by_reply.values():
        worst.append(max((e['severity'] for e in es), key=SEVERITIES.index) if es else 'no_annotation')
    return dict(protocol='frozen-blind104-descriptive-v1', reviewer='A / Codex AI', human_judgement=False,
                pairs=len(rows), replies=2*len(rows), distinct_task_views=len({r['view_id'] for r in rows}),
                independent_sampling_units='not established; task views may share source families',
                dimensions=dimensions, error_types=types, total_annotated=units(errors),
                severity={s: units([e for e in errors if e['severity'] == s]) for s in SEVERITIES},
                maximum_annotated_severity_by_reply=_counts(worst, (*SEVERITIES, 'no_annotation')),
                common_failure_task_counts=common,
                truncated_replies=sum(bool(r[s]['truncated']) for r in rows for s in ('X', 'Y')),
                derived_only=True, labels_modified=False, mapping_read=False, slot_level_model_aggregation=False,
                preregistered_primary_endpoint=False, training_eligible=False)


def from_frozen(root, expected_freeze_sha256):
    freeze_path = root/'FREEZE.json'
    if sha(freeze_path) != expected_freeze_sha256:
        raise ValueError('Wrong freeze identity')
    freeze = json.loads(freeze_path.read_text())
    # A fixed allowlist prevents reading unrelated outputs or an unblinding map.
    names = ('REVIEWS_104.private.jsonl', 'ERRORS.private.jsonl')
    for name in names:
        if sha(root/name) != freeze['files'][name]:
            raise ValueError('Frozen file changed: ' + name)
    rows, errors = ([json.loads(s) for s in (root/n).read_text().splitlines()] for n in names)
    result = aggregate(rows, errors)
    result['source_binding'] = dict(freeze_sha256=expected_freeze_sha256,
                                   files={n: freeze['files'][n] for n in names})
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--frozen', type=Path, required=True)
    ap.add_argument('--freeze-sha256', required=True); ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    if args.out.exists():
        raise ValueError('Write descriptive supplements to a new file')
    result = from_frozen(args.frozen, args.freeze_sha256)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
