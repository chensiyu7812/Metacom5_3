#!/usr/bin/env python3
"""Decision 7: freeze REAL existing records for B's official semantic tools.

CPU preparation only. No semantic classifier, no new admission rule, no model
call and no synthetic labels. Historical risk metadata never enters model or
blind-review inputs. All source facts are restricted to actual student messages.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file, write_json, write_jsonl
from metacom_pm.need_aware.data.resource_learning import jsonl, new_output
from metacom_pm.need_aware.data.resource_scale_screen import verify_package
from metacom_pm.need_aware.runtime.training import validate_fit_rows, validate_clean_pairing

VERSION = 'naa-semantic-fixed1700-v1'
SEED = 'naa-semantic-calibration60-20261203-v1'
RISK_TYPES = ('current_assistant_experience', 'assistant_only_original_reconstruction',
              'unanchored_vocative', 'background_withdrawal_anchor_collision',
              'unanchored_personal_premise', 'unanchored_possessive')
RULE = dict(seed=SEED, size=60, population='the original 1700 paired records only',
    exclusion='all recorded earlier source reviews, exact duplicated targets of those reviews, and four first-per-origin records read during interface inspection',
    historical_retained='30: 8 each assigned C/Cn/R plus 6 other conditions, round-robin source origins',
    historical_risk='30: 5 per historical risk-navigation family; balance conditions within each family, unique IDs',
    risk_family_precedence=list(RISK_TYPES), within_cell='ascending digest([seed, example_id])',
    shortfall='stop and disclose, never substitute silently', no_resampling=True,
    risk_flags_are_not_error_labels=True, not_an_independent_human_gold=True,
    frozen_before_any_new_model_output=True)


def current_request(messages):
    last = messages[-1]
    assert last['role'] == 'user'
    # Decode the existing renderer's literal separator, not a semantic heuristic.
    marker = '\n\nCurrent request from the user:\n'
    return last['content'].rsplit(marker, 1)[-1]


def document(messages):
    return '\n\n'.join(f"[message {i}; role={m['role']}]\n{m['content']}" for i, m in enumerate(messages))


def balanced_take(pool, n, group_key, rank):
    groups = defaultdict(list)
    for row in pool:
        groups[group_key(row)].append(row)
    for rows in groups.values():
        rows.sort(key=rank)
    selected = []
    while len(selected) < n:
        progress = False
        for group in sorted(groups):
            if groups[group] and len(selected) < n:
                selected.append(groups[group].pop(0)); progress = True
        if not progress:
            raise ValueError(f'fixed calibration stratum shortfall: {len(selected)} / {n}')
    return selected


def prepare(root, out):
    root = Path(root)
    fit = root / 'full_compile_cpu_v1/matched_fit'
    historical = root / 'full_matched_filtered_v1'
    for package in (fit, historical, root / 'scale5000_v1'):
        verify_package(package)
    g1, gc = [jsonl(fit / f'{method}.fit.jsonl') for method in ('G1', 'Gclean')]
    assert len(g1) == len(gc) == 1700
    paired = validate_clean_pairing(g1, gc)
    owners = (root / 'reuse_release_v2/forbidden_owners.txt').read_text().splitlines()
    families = json.loads((root / 'reuse_release_v2/forbidden_families.json').read_text())
    for rows in (g1, gc):
        validate_fit_rows(rows, forbidden_owners=owners, forbidden_families=families)
    audits = [root / p for p in ('scale_source_audit_v1/AUDIT.private.json',
        'first500_post_screen_audit_v2/AUDIT.private.json', 'full_source_audit_v1/DECISIONS.private.json')]
    exposed_ids, exposed_targets = set(), set()
    for path in audits:
        for row in json.loads(path.read_text())['records']:
            exposed_ids.add(row['task_id'])
    for row in jsonl(root / 'full_source_audit_v1/SAMPLE.private.jsonl'):
        exposed_targets.add(digest(row['target']))
    first_origin = {}
    for row in g1:
        first_origin.setdefault(row['target_origin'], row['example_id'])
        if row['example_id'] in exposed_ids:
            exposed_targets.add(digest(row['chosen']))
    exposed_ids.update(first_origin.values())
    old_trace = {r['task_id']: r for r in jsonl(historical / 'filter_decisions.private.jsonl')}
    old_kept = {r['example_id'] for r in jsonl(historical / 'G1.fit.jsonl')}
    rank = lambda r: digest([SEED, r['example_id']])
    available = [r for r in g1 if r['example_id'] not in exposed_ids and digest(r['chosen']) not in exposed_targets]
    retained = [r for r in available if r['example_id'] in old_kept]
    selected = []
    for condition in ('C', 'Cn', 'R'):
        group = sorted([r for r in retained if r.get('condition') == condition], key=rank)
        assert len(group) >= 8
        selected += group[:8]
    other = [r for r in retained if r.get('condition') not in ('C', 'Cn', 'R')]
    selected += balanced_take(other, 6, lambda r: r['target_origin'], rank)
    risk_groups = defaultdict(list)
    for row in available:
        trace = old_trace[row['example_id']]
        if trace['disposition'] != 'source_risk_hold':
            continue
        flags = {f['code'] for f in trace['flags']}
        family = next((kind for kind in RISK_TYPES if kind in flags), None)
        if family:
            risk_groups[family].append(row)
    for family in RISK_TYPES:
        selected += balanced_take(risk_groups[family], 5, lambda r: r.get('condition', 'other'), rank)
    selected.sort(key=rank)
    calibration_ids = {r['example_id'] for r in selected}
    assert len(selected) == len(calibration_ids) == 60
    regression_ids = {r['task_id'] for r in jsonl(root / 'full_source_audit_v1/SAMPLE.private.jsonl')}
    assert len(regression_ids) == 50 and not regression_ids & calibration_ids
    out = new_output(out)
    for name in ('runtime', 'calibration', 'regression', 'private', 'refchecker'):
        (out / name).mkdir()
    write_json(out / 'calibration/RULE.json', RULE)
    views, extraction, bindings, trace = {}, {}, [], []
    for order, (left, right) in enumerate(zip(g1, gc)):
        tid = left['example_id']
        assert tid == right['example_id'] and left['chosen'] == right['chosen']
        query = current_request(right['messages'])
        assert query == current_request(left['messages']), tid
        extraction_id = digest(dict(question=query, response=left['chosen']))
        extraction.setdefault(extraction_id, dict(id=extraction_id, question=query, response=left['chosen']))
        ref = {}
        for method, row in (('G1', left), ('Gclean', right)):
            assert row['messages_sha256'] == digest(row['messages'])
            view_id = digest(dict(messages=row['messages'], response=row['chosen']))
            view = dict(view_id=view_id, extraction_id=extraction_id, question=query,
                original_response=row['chosen'], messages=row['messages'],
                messages_sha256=digest(row['messages']), document=document(row['messages']),
                document_sha256=digest(document(row['messages'])),
                source_ids=row.get('source_ids', []),
                scope='actual delivered student messages only; no hidden history/gold/risk verdict',
                status='NOT_RUN')
            if view_id in views:
                assert views[view_id]['messages'] == view['messages']
                assert views[view_id]['original_response'] == view['original_response']
            else:
                views[view_id] = view
            ref[method] = view_id
        bindings.append(dict(order=order, task_id=tid, example_id=tid, group_id=left['group_id'],
            owner_id=left['owner_id'], source_family=left['source_family'], split=left['split'],
            source_type=left['source_type'], supplement_role=left.get('supplement_role'),
            condition=left.get('condition', 'original_short_context'), target_origin=left['target_origin'],
            original_target=left['chosen'], original_target_sha256=digest(left['chosen']),
            extraction_id=extraction_id, views=ref, original_provenance=left['provenance'],
            disposition='UNKNOWN_NOT_RUN', repaired_target=None, training_eligible=False))
        trace.append(dict(task_id=tid, historical_407_retained=tid in old_kept,
            historical_filter=old_trace[tid], historical_flags_have_admission_authority=False,
            regression50=tid in regression_ids, calibration60=tid in calibration_ids))
    by_id = {r['task_id']: r for r in bindings}
    write_jsonl(out / 'runtime/records.private.jsonl', bindings)
    write_jsonl(out / 'runtime/views.private.jsonl', list(views.values()))
    write_json(out / 'refchecker/input.all.private.json', list(extraction.values()))
    write_jsonl(out / 'private/historical_navigation.private.jsonl', trace)
    write_json(out / 'private/exposure_exclusions.private.json', dict(record_ids=sorted(exposed_ids),
        target_digests=sorted(exposed_targets), sources={str(p): sha_file(p) for p in audits},
        interface_inspection_ids=first_origin))
    for subset, ids in (('calibration', calibration_ids), ('regression', regression_ids)):
        ordered = [r for r in bindings if r['task_id'] in ids]
        ex_ids = {r['extraction_id'] for r in ordered}
        view_ids = {v for r in ordered for v in r['views'].values()}
        write_json(out / f'{subset}/TASKS.json', dict(task_ids=[r['task_id'] for r in ordered],
            extraction_ids=sorted(ex_ids), view_ids=sorted(view_ids)))
        write_json(out / f'refchecker/input.{subset}.private.json', [r for k, r in extraction.items() if k in ex_ids])
    blind, blind_key = [], []
    for i, row in enumerate(selected):
        b = by_id[row['example_id']]; blind_id = f'cal-{i+1:03d}'
        # Order anonymized evidence sides deterministically; hide historical arm/risk identities.
        methods = sorted(('G1', 'Gclean'), key=lambda m: digest([SEED, b['task_id'], m]))
        blind.append(dict(blind_id=blind_id, current_request=current_request(row['messages']),
            original_response=row['chosen'],
            inputs={f'input_{j+1}': views[b['views'][m]]['messages'] for j, m in enumerate(methods)},
            reviewer_fields=dict(historical_fact_support=None, subject_speaker_attribution=None,
                time_state_condition_validity=None, current_applicability=None, speech_act_presuppositions=None,
                task_completion=None, grounded_personalization=None, source_quotes=[], unknown_reasons=[])))
        blind_key.append(dict(blind_id=blind_id, task_id=b['task_id'],
            input_map={f'input_{j+1}': m for j, m in enumerate(methods)},
            historical_trace=old_trace[b['task_id']]))
    write_jsonl(out / 'calibration/BLIND_SOURCE_REVIEW.private.jsonl', blind)
    write_jsonl(out / 'private/calibration_key.private.jsonl', blind_key)
    subset_stats = {}
    for subset in ('calibration', 'regression'):
        task = json.loads((out / subset / 'TASKS.json').read_text())
        subset_stats[subset] = dict(records=len(task['task_ids']), shared_extractions=len(task['extraction_ids']),
            distinct_evidence_checks=len(task['view_ids']))
    summary = dict(schema=VERSION, status='REAL_INPUTS_FROZEN_MODELS_NOT_RUN',
        original_fit_manifest_sha256=sha_file(fit / 'MANIFEST.json'),
        historical407_manifest_sha256=sha_file(historical / 'MANIFEST.json'),
        records=len(bindings), main=sum(not r.get('supplement_role') for r in g1),
        supplement=sum(bool(r.get('supplement_role')) for r in g1),
        paired_contract=paired, shared_extractions=len(extraction), distinct_evidence_checks=len(views),
        source_counts=dict(Counter(r['target_origin'] for r in g1)),
        condition_counts=dict(Counter(r.get('condition', 'original_short_context') for r in g1)),
        semantic_dispositions={'UNKNOWN_NOT_RUN': len(bindings)}, restored=0, repaired=0, new_training_rows=0,
        historical_dispositions=dict(Counter(r['disposition'] for r in old_trace.values())),
        calibration_rule=RULE, calibration_histories=dict(Counter('old_retained' if r['example_id'] in old_kept else 'old_risk' for r in selected)),
        calibration_conditions=dict(Counter(r.get('condition', 'original_short_context') for r in selected)),
        prior_exposed_ids=len(exposed_ids), prior_exposed_target_digests=len(exposed_targets), subsets=subset_stats,
        real_model_calls=0, gpu_seconds=0, model_downloads=0, formal_test_opened=False,
        no_new_training_files=True, old_rule_final_admission=False, actual_repair_limit_per_record=1,
        full_pool_order_preserved=True, student_inputs_unchanged=True,
        note='Actual model receipts and bounded calibration are required before any training compilation. CPU identity checks are not semantic outcomes.')
    write_json(out / 'SUMMARY.json', summary)
    write_json(out / 'MANIFEST.json', dict(artifacts={str(p.relative_to(out)): sha_file(p) for p in out.rglob('*') if p.is_file()}))
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--root', required=True)
    p.add_argument('--out', required=True)
    print(json.dumps(prepare(**vars(p.parse_args())), indent=2))
