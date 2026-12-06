"""Post-release aggregation only; no models, re-scoring, or public item mapping.

The original AI ratings remain the measurements. Family means, not individual
views, are resampled. Public output contains aggregate counts only. Private
joined records retain the original evidence for inspection by authorized users.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random

from blind_review_descriptive import DIMENSIONS, STATUSES, ERROR_TYPES, SEVERITIES, aggregate

ORDER = {'material_error': 0, 'partial_or_minor': 1, 'adequate': 2}
CATEGORIES = ('improved', 'regressed', 'both_adequate', 'both_material_error',
              'both_partial', 'unknown_or_not_applicable')
SOURCES = ('constructed_joint', 'MemCalib', 'ESConv')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text_sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(path, expected):
    require(sha(path) == expected, 'Hash mismatch: ' + path.name)


def category(g0, g1):
    if g0 not in ORDER or g1 not in ORDER:
        return 'unknown_or_not_applicable'
    if ORDER[g1] > ORDER[g0]:
        return 'improved'
    if ORDER[g1] < ORDER[g0]:
        return 'regressed'
    return {'adequate': 'both_adequate', 'partial_or_minor': 'both_partial',
            'material_error': 'both_material_error'}[g0]


def quantile(values, q):
    x = sorted(values)
    at = (len(x) - 1) * q
    lo = int(at)
    return x[lo] + (x[min(lo + 1, len(x) - 1)] - x[lo]) * (at - lo)


def family_stats(observations, replicates, seed):
    """Input (source, family, paired contrast or None); no independence of views.

    Within-family average first, then equal family weighting. Stratified
    bootstrap preserves observed source-family counts. Unknowns excluded only
    from numerical contrasts; their task counts are reported elsewhere.
    """
    grouped = defaultdict(list)
    total = set()
    for source, family, value in observations:
        total.add((source, family))
        if value is not None:
            grouped[source, family].append(value)
    strata = defaultdict(list)
    for (source, _), values in sorted(grouped.items()):
        strata[source].append(sum(values) / len(values))
    values = [v for source in sorted(strata) for v in strata[source]]
    if not values:
        return {'families_total': len(total), 'families_evaluable': 0,
                'mean': None, 'ci95': None}
    rng = random.Random(seed)
    draws = []
    for _ in range(replicates):
        draws.append(sum(sum(rng.choices(strata[s], k=len(strata[s])))
                         for s in sorted(strata)) / len(values))
    return {'families_total': len(total), 'families_evaluable': len(values),
            'families_positive': sum(v > 0 for v in values),
            'families_negative': sum(v < 0 for v in values),
            'families_tied': sum(v == 0 for v in values),
            'mean': sum(values) / len(values),
            'ci95': [quantile(draws, .025), quantile(draws, .975)],
            'bootstrap_replicates': replicates, 'seed': seed}


def source_type(view):
    if view.startswith('mixed-dev-'):
        return 'constructed_joint'
    if view.startswith(('mixed-memcalib_', 'v21-open-memcalib_')):
        return 'MemCalib'
    if view.startswith(('mixed-esconv_', 'v21-open-esconv_')):
        return 'ESConv'
    raise ValueError('Unexpected source type')


def load_verified(handoff, frozen, config):
    """Validate explicit B release before opening the map, then all pair joins."""
    binding = config['bindings']
    handoff_path = handoff / 'B_V21_G0G1_UNBLIND_FOR_A.json'
    verify(handoff_path, binding['handoff_sha256'])
    receipt = read_json(handoff_path)
    release_path = Path(receipt['released']['release_record']['path'])
    verify(release_path, receipt['released']['release_record']['sha256'])
    release = read_json(release_path)
    require(release['released_by'] == 'B (Claude)', 'No B release')
    require(release['a_freeze_sha256'] == binding['freeze_sha256'], 'Wrong evaluation release')
    verify(frozen / 'FREEZE.json', binding['freeze_sha256'])
    freeze = read_json(frozen / 'FREEZE.json')
    require(datetime.fromisoformat(freeze['created_jst']) <
            datetime.fromisoformat(release['released_utc']), 'Release precedes freeze')
    for name, digest in freeze['files'].items():
        verify(frozen / name, digest)
    packet_root = handoff / 'B_V21_G0G1_BLIND'
    packet = read_json(packet_root / 'BLIND_PACKET.json')
    verify(packet_root / 'BLIND_PACKET.json', binding['blind_packet_manifest_sha256'])
    require(release['packet_sha256'] == freeze['packet_sha256'] == packet['packet_sha256'],
            'Packet identity mismatch')
    verify(packet_root / 'G0G1_BLIND_PAIRS.private.jsonl', packet['packet_sha256'])
    map_path = Path(receipt['released']['unblinding_map']['path'])
    require(release['map_sha256'] == packet['unblinding_map_commitment_sha256'] ==
            receipt['released']['unblinding_map']['sha256'], 'Wrong map commitment')
    verify(map_path, release['map_sha256'])
    mapping = read_json(map_path)['items']
    rows = read_lines(frozen / 'REVIEWS_104.private.jsonl')
    errors = read_lines(frozen / 'ERRORS.private.jsonl')
    prior = aggregate(rows, errors)  # validates unchanged per-pair/flat annotations
    require(len(rows) == 104 and len(errors) == 163, 'Wrong fixed denominator')
    pairs_list = read_lines(packet_root / 'G0G1_BLIND_PAIRS.private.jsonl')
    pairs = {p['item_id']: p for p in pairs_list}
    require(len(pairs_list) == len(pairs) == 104, 'Duplicate/missing packet pair')
    require(set(mapping) == set(pairs) == {r['item_id'] for r in rows}, 'Incomplete map join')
    models = {}
    raw_bindings = {}
    for model, key in (('G0', 'D1_1024'), ('G1', 'D2_1024')):
        seal_path = Path(receipt['released'][key]['seal'])
        verify(seal_path, receipt['released'][key]['sha256'])
        seal = read_json(seal_path)
        root = seal_path.parent
        export = next(n for n in seal['files'] if n.startswith('export/predictions.') and '.dev:R0.' in n)
        names = (export, 'manifest/requests.index.jsonl')
        for name in names:
            verify(root / name, seal['files'][name]['sha256'])
            raw_bindings[model + ':' + name] = seal['files'][name]['sha256']
        outs = read_lines(root / export)
        inds = [r for r in read_lines(root / names[1]) if r['arm'] == 'dev:R0']
        request_meta = seal['files']['manifest/requests.private.jsonl']
        request_path = Path(request_meta['source'])
        verify(request_path, request_meta['sha256'])
        raw_bindings[model + ':requests.private.jsonl'] = request_meta['sha256']
        requests = [r for r in read_lines(request_path) if r['arm'] == 'dev:R0']
        require(len(outs) == len(inds) == 104, 'Wrong raw denominator')
        require(len(requests) == len({r['task_id'] for r in requests}) == 104, 'Wrong requests')
        require(len({o['task_id'] for o in outs}) == len({i['task_id'] for i in inds}) == 104,
                'Duplicate raw view')
        models[model] = ({o['task_id']: o for o in outs}, {i['task_id']: i for i in inds},
                         {r['task_id']: r for r in requests})
    joined = []
    for r in rows:
        p, m = pairs[r['item_id']], mapping[r['item_id']]
        require(r['view_id'] == p['view_id'] == m['view_id'], 'View mismatch')
        require({m['X'], m['Y']} == {'G0', 'G1'}, 'Invalid map assignment')
        require(text_sha(json.dumps(p['messages'], ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'))) == r['input_messages_sha256'],
                'Review input hash mismatch')
        j = {'ordinal': r['ordinal'], 'item_id': r['item_id'], 'view_id': r['view_id'],
             'source': source_type(r['view_id']), 'source_rule': r['source_rule'],
             'frozen_comparison': r['comparison'], 'models': {}}
        families = set()
        for side in ('X', 'Y'):
            model = m[side]
            out, index, request = (table[r['view_id']] for table in models[model])
            families.add(index['persona_group'])
            require(request['trace']['source_family'] == index['persona_group'], 'Wrong source lineage')
            require(request['messages'] == p['messages'], 'Original model input differs from blind input')
            other_request = models['G1' if model == 'G0' else 'G0'][2][r['view_id']]
            require(request['trace']['source'] == other_request['trace']['source'], 'Unmatched source pool')
            j['source_pool'] = request['trace']['source']
            require(request['input_ids'] == other_request['input_ids'] and
                    request['decode'] == other_request['decode'], 'Unmatched input tokens/decode')
            require(out['output'] == p[side]['text'], 'Raw reply differs from frozen blind packet')
            require(text_sha(out['output']) == r[side]['reply_sha256'] ==
                    m[model]['output_sha256']['R0'], 'Reply hash mismatch')
            require(out['logical_id'] == index['logical_id'] == m[model]['logical_ids']['R0'],
                    'Logical identity mismatch')
            require(out['request_sha256'] == index['request_sha256'] == request['request_sha256'] ==
                    m[model]['request_sha256']['R0'], 'Request identity mismatch')
            require(out['status'] == 'completed' and p[side]['available'], 'Missing actual reply')
            require((out['finish_reason'] == 'length') == p[side]['truncated'] == r[side]['truncated'],
                    'Truncation mismatch')
            j['models'][model] = dict(r[side],
                annotations=[e for e in r['errors'] if e['side'] == side])
        require(len(families) == 1, 'Family mismatch between systems')
        j['family'] = families.pop()
        joined.append(j)
    require(len({j['family'] for j in joined}) == 92, 'Unexpected family denominator')
    return joined, {'original_descriptive_totals': prior['total_annotated'],
                    'verified_pairs': 104, 'verified_replies': 208,
                    'raw_file_hashes': raw_bindings,
                    'review_files': freeze['files'],
                    'release_sha256': sha(release_path), 'map_commitment_verified': True,
                    'inputs_and_outputs_bound': True,
                    'frozen_files_unchanged': True}


def summarize(rows, config):
    def contrast_stats(values):
        return family_stats(values, config['bootstrap_replicates'], config['bootstrap_seed'])

    result = {'task_views': len(rows), 'replies': 2 * len(rows),
              'source_families': len({r['family'] for r in rows}), 'dimensions': {}}
    for d in DIMENSIONS:
        counts = Counter()
        matrix = {a: {b: 0 for b in STATUSES} for a in STATUSES}
        signs, adequate_deltas, material_deltas = [], [], []
        for r in rows:
            a, b = (r['models'][m]['dimensions'][d] for m in ('G0', 'G1'))
            c = category(a, b)
            counts[c] += 1
            matrix[a][b] += 1
            known = a in ORDER and b in ORDER
            signs.append((r['source'], r['family'], None if not known else
                          (1 if c == 'improved' else -1 if c == 'regressed' else 0)))
            adequate_deltas.append((r['source'], r['family'], None if not known else
                                    int(b == 'adequate') - int(a == 'adequate')))
            material_deltas.append((r['source'], r['family'], None if not known else
                                    int(b == 'material_error') - int(a == 'material_error')))
        result['dimensions'][d] = {
            'paired_categories': {c: counts[c] for c in CATEGORIES},
            'transition_G0_rows_G1_columns': matrix,
            'model_counts': {m: {s: sum(r['models'][m]['dimensions'][d] == s for r in rows)
                                 for s in STATUSES} for m in ('G0', 'G1')},
            'family_net_improvement': contrast_stats(signs),
            'family_adequate_rate_delta_G1_minus_G0': contrast_stats(adequate_deltas),
            'family_material_rate_delta_G1_minus_G0': contrast_stats(material_deltas)}

    # Error annotation counts are not reply or family counts. No annotation
    # is absence of a recorded annotation, never certified correctness.
    def annotation_units(model, predicate):
        selected = [(r, [e for e in r['models'][model]['annotations'] if predicate(e)]) for r in rows]
        return {'annotations': sum(len(es) for _, es in selected),
                'replies': sum(bool(es) for _, es in selected),
                'task_views': sum(bool(es) for _, es in selected),
                'source_families': len({r['family'] for r, es in selected if es})}
    result['errors'] = {m: {
        'all': annotation_units(m, lambda e: True),
        'types': {t: annotation_units(m, lambda e: e['error_type'] == t) for t in ERROR_TYPES},
        'severity': {s: annotation_units(m, lambda e: e['severity'] == s) for s in SEVERITIES},
        'type_severity_annotation_counts': {t: {s: sum(e['error_type'] == t and e['severity'] == s
            for r in rows for e in r['models'][m]['annotations']) for s in SEVERITIES} for t in ERROR_TYPES}
    } for m in ('G0', 'G1')}

    def binary_summary(value):
        transitions = Counter()
        contrasts = []
        for r in rows:
            a, b = (value(r['models'][m]) for m in ('G0', 'G1'))
            k = 'unknown' if a is None or b is None else (
                'removed' if a and not b else 'introduced' if b and not a else
                'both_present' if a and b else 'neither_present')
            transitions[k] += 1
            contrasts.append((r['source'], r['family'], None if a is None or b is None else int(b) - int(a)))
        return {'counts': {k: transitions[k] for k in ('removed', 'introduced', 'both_present', 'neither_present', 'unknown')},
                'family_rate_delta_G1_minus_G0': contrast_stats(contrasts)}

    def material(model):
        values = model['dimensions'].values()
        if 'material_error' in values:
            return True
        return None if any(v not in ORDER for v in values) else False
    result['any_material_dimension'] = binary_summary(material)
    result['any_severe_annotation'] = binary_summary(lambda m: any(e['severity'] == 'severe' for e in m['annotations']))
    result['severe_observed_flag'] = binary_summary(lambda m: m['severe_observed_error'])
    result['error_type_presence'] = {t: binary_summary(lambda m: any(e['error_type'] == t for e in m['annotations']))
                                     for t in ERROR_TYPES}
    result['truncated_replies'] = {m: sum(r['models'][m]['truncated'] for r in rows) for m in ('G0', 'G1')}
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--handoff', type=Path, required=True)
    p.add_argument('--frozen', type=Path, required=True)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--private-out', type=Path, required=True)
    p.add_argument('--public-out', type=Path, required=True)
    a = p.parse_args()
    require(not a.private_out.exists() and not a.public_out.exists(), 'Use new output directories')
    config = read_json(a.config)
    require(config['bootstrap_replicates'] > 0, 'Invalid bootstrap count')
    rows, validation = load_verified(a.handoff, a.frozen, config)
    results = {'protocol': 'g0g1-frozen-ai-paired-v1', 'reviewer': 'A / Codex AI',
               'human_judgement': False, 'labels_modified': False,
               'exploratory_posthoc': True, 'preregistered_primary_endpoint': False,
               'training_eligible': False, 'model_calls': 0,
               'config_sha256': sha(a.config),
               'all': summarize(rows, config),
               'by_source': {s: summarize([r for r in rows if r['source'] == s], config) for s in SOURCES},
               'by_original_source_pool': {
                   s: summarize([r for r in rows if r['source_pool'] == s], config)
                   for s in sorted({r['source_pool'] for r in rows})}}
    a.private_out.mkdir(parents=True)
    a.public_out.mkdir(parents=True)
    (a.private_out / 'PAIRED104.private.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
    validation['computed_utc'] = datetime.now(timezone.utc).isoformat()
    for root, name, obj in ((a.public_out, 'PAIRED_STATS.public.json', results),
                            (a.private_out, 'VALIDATION.private.json', validation)):
        (root / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'pairs': len(rows), 'families': results['all']['source_families'],
                      'frozen_files_unchanged': validation['frozen_files_unchanged']}))


if __name__ == '__main__':
    main()
