#!/usr/bin/env python3
"""Read-only decomposition of sealed semantic runs and RC-WP2 observations.

Model flags remain model flags. This script cannot certify a personal fact,
judge a repair, infer a state transition, or alter historical ratings.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import unicodedata

from resource_semantic_calibration import rows, sha, unique, write_json, write_rows


def norm(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def citations(value):
    if isinstance(value, dict):
        if 'verified' in value and ('quote' in value or 'exact_quote' in value):
            yield value
        for child in value.values():
            yield from citations(child)
    elif isinstance(value, list):
        for child in value:
            yield from citations(child)


def semantic(stage, pool, out):
    stage, pool, out = map(Path, (stage, pool, out))
    out.mkdir(parents=True, exist_ok=False)
    task_file = pool / 'runtime/records.private.jsonl'
    tasks = unique(rows(task_file), 'example_id')
    files = [task_file]
    detail, summaries = [], {}
    for phase, merge_file, directory, suffix, mdir in (
        ('original', 'regression_merge1.jsonl', 'regression_t1', '', 'regression_m1'),
        ('repaired', 'regression_merge2.jsonl', 'regression_t2', '_rv', 'regression_m2')):
        paths = [stage / merge_file, stage / directory / f'J{suffix}.jsonl',
                 stage / directory / f'JM{suffix}.jsonl', stage / mdir / 'M.jsonl']
        files.extend(paths)
        merged, J, JM, M = (rows(p) for p in paths)
        js, jms = unique(J, 'key'), unique(JM, 'key')
        ms = {(r['example_id'], r['view_id'], norm(r['claim'])): r for r in M}
        unique_count, logical_count = Counter(), Counter()
        task_flags, single_blockers = {}, Counter()
        for r in merged:
            tid = r['example_id']; task = tasks[tid]; pair_flags = set()
            distinct = []
            for side in ('Gclean', 'G1'):
                vid = task['views'][side]
                v = r['views'].get(side) or r['views'].get('G1+Gclean')
                if v is None:
                    raise ValueError('unmapped result side')
                j, jm = js.get(tid+'|'+vid), jms.get(tid+'|'+vid)
                flags = set(); blockers = set()
                if v.get('reason'):
                    flags.add('J_missing_or_failed'); blockers.add('J_missing_or_failed')
                if (v.get('axes') or {}).get('task_completion') != 'complete':
                    flags.add('J_task_not_complete'); blockers.add('task_completion')
                if v.get('memory_dependency') == 'required' and v.get('grounded_personalization') in ('partial', 'absent'):
                    flags.add('J_required_personalization_missing'); blockers.add('personalization')
                if v.get('evidence_sufficiency') != 'sufficient':
                    flags.add('J_evidence_not_sufficient')
                if v.get('severe_errors'):
                    flags.add('J_severe_error_reported'); blockers.add('severe_errors')
                if v.get('disposition', v.get('proposed_disposition')) != 'keep':
                    blockers.add('J_disposition_not_keep')
                if v.get('disposition', v.get('proposed_disposition')) == 'semantic_adaptation':
                    flags.add('state_adaptation_proposed')
                issues = []
                for iid, item in v['items'].items():
                    st = item['status']
                    if st not in ('confirmed', 'not_personal'):
                        blockers.add('items_not_confirmed')
                        flag = ('J_M_disagreement' if st.startswith('disagreement') else
                                'model_item_semantic_error' if st == 'semantic_error' else 'unresolved_item')
                        flags.add(flag)
                        if iid.startswith('JM:'):
                            flags.add('JM_blocking_item')
                        m = ms.get((tid, vid, norm(item['text'])))
                        issues.append(dict(id=iid, merged=item, M=None if not m else {
                            k:m[k] for k in ('status','pred_label','final_score','n_chunks','coverage_whole_document')}))
                cits = list(citations((j or {}).get('judgement'))) + list(citations((jm or {}).get('judgement')))
                bad_cits = [c for c in cits if c['verified'] is False]
                if bad_cits:
                    flags.add('J_JM_unverifiable_citation')
                repair_cits = list(citations(r.get('repair')))
                if any(c['verified'] is False for c in repair_cits):
                    flags.add('R_unverifiable_citation')
                if bool(v['valid']) != (not blockers):
                    raise ValueError('blocker replay disagrees with frozen host validity')
                entry = dict(phase=phase, example_id=tid, side=side, view_id=vid,
                    same_view_shared=task['views']['G1']==task['views']['Gclean'],
                    target=r['target'], target_sha256=r['target_sha256'],
                    pair_disposition=r['disposition'], host_view_valid=v['valid'],
                    flags=sorted(flags), host_blockers=sorted(blockers),
                    J_status=(j or {}).get('status'), JM_status=(jm or {}).get('status'),
                    axes=v.get('axes'), evidence_sufficiency=v.get('evidence_sufficiency'),
                    grounded_personalization=v.get('grounded_personalization'),
                    severe_errors_reported=v.get('severe_errors'), item_issues=issues,
                    bad_J_JM_citations=bad_cits,
                    original_source_provenance=task['original_provenance'],
                    source_semantic_adjudication='pending explicit source review; flags do not establish truth')
                detail.append(entry); logical_count.update(flags); pair_flags.update(flags)
                if vid not in distinct:
                    distinct.append(vid); unique_count.update(flags)
                    if len(blockers)==1:
                        single_blockers.update(blockers)
            task_flags[tid] = pair_flags
        summaries[phase] = dict(tasks=len(merged), logical_sides=2*len(merged), unique_views=len(J),
            pair_disposition=dict(Counter(r['disposition'] for r in merged)),
            flags_by_task=dict(Counter(f for fs in task_flags.values() for f in fs)),
            flags_by_unique_view=dict(unique_count), flags_by_logical_side=dict(logical_count),
            exactly_one_host_blocker_unique_views=dict(single_blockers),
            J_status=dict(Counter(r['status'] for r in J)), JM_status=dict(Counter(r['status'] for r in JM)),
            MiniCheck=dict(pairs=len(M), status=dict(Counter(r['status'] for r in M)),
                chunking=dict(Counter(r['n_chunks'] for r in M)),
                full_document=sum(r['coverage_whole_document'] for r in M)),
            overlap=[dict(flags=list(k), tasks=n) for k,n in Counter(tuple(sorted(fs)) for fs in task_flags.values()).items()])
    write_rows(out / 'VIEW_FLAGS.private.jsonl', detail)
    report = dict(schema='naa-v21-semver-observed-decomposition-v1', phases=summaries,
        interpretation='2/36 is historical common-target admission, not source-adjudicated repair accuracy. Flags overlap. Combined identical views counted once in unique-view and twice in logical-side summaries.',
        new_model_calls=0, gpu_seconds=0, historical_scores_changed=False,
        inputs={str(p):sha(p) for p in files}, semantic_review='separate AI source review; never automatic from J/M/JM agreement')
    write_json(out / 'MODEL_FLAG_SUMMARY.json', report)
    return {k: v for k,v in report.items() if k != 'inputs'}


def rc_wp2(source, out):
    source, out = Path(source), Path(out)
    data = source / 'data'
    def csvrows(name):
        return list(csv.DictReader((data / name).open()))
    scores = csvrows('primary_scores.csv')
    valid = unique(rows(data / 'valid_SA_diagnosis.jsonl'), 'position')
    invalid = unique(csvrows('invalid_SA_diagnosis.csv'), 'position')
    truncated = {r['position'] for r in csvrows('P_truncated_diagnosis.csv')}
    assert set(valid).isdisjoint(invalid) and len(valid)==28 and len(invalid)==20
    by = {(r['position'],r['method']):r for r in scores}
    assert len(by)==144
    table, detail = Counter(), []
    for position in sorted(set(valid)|set(invalid)):
        label = valid[position]['overall_binding'] if position in valid else 'invalid_fallback'
        record = dict(position=position, SA_binding_semantic_label=label,
            reviewer_identity='historical post-lock AI assessment; not human gold',
            P_truncated=position in truncated,
            reason=valid.get(position, invalid.get(position)),
            final={m:by[position,m] for m in ('S','P','SA')})
        for m in ('S','P','SA'):
            table[label,m,by[position,m]['H']] += 1
        detail.append(record)
    report = dict(schema='naa-v21-rc-wp2-observational-join-v1', positions=len(detail),
        matrix=[dict(plan_semantics=k[0],method=k[1],H=k[2],n=v) for k,v in sorted(table.items())],
        method_totals={m:dict(Counter(by[p,m]['H'] for p in valid.keys()|invalid.keys())) for m in ('S','P','SA')},
        correct_plan_but_SA_behavior_failure=[p for p,v in valid.items() if v['overall_binding']=='correct' and by[p,'SA']['H']!='pass'],
        P_truncated_positions=len(truncated),
        claims='observational association only; no causal attribution or rescoring; fallback is not semantic incorrectness',
        inputs={str(p):sha(p) for p in [data/'primary_scores.csv', data/'valid_SA_diagnosis.jsonl',
            data/'invalid_SA_diagnosis.csv', data/'P_truncated_diagnosis.csv']})
    out.mkdir(parents=True,exist_ok=False)
    write_rows(out / 'POSITION_JOIN.private.jsonl', detail)
    write_json(out / 'SUMMARY.json', report)
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='kind',required=True)
    p=sub.add_parser('semantic')
    for key in ('stage','pool','out'):p.add_argument('--'+key,required=True)
    p=sub.add_parser('rc-wp2')
    for key in ('source','out'):p.add_argument('--'+key,required=True)
    args=vars(parser.parse_args());kind=args.pop('kind')
    report=(semantic if kind=='semantic' else rc_wp2)(**args)
    print(json.dumps(report,ensure_ascii=False,indent=2))
