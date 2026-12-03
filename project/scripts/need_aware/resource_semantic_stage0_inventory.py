#!/usr/bin/env python3
"""Reconcile completed stage-0 outputs without model calls or new semantic labels.

Copies original E/P outputs for identity-bound reuse; inventories MiniCheck and
replays the existing citation validator as a separately identified diagnostic.
Never changes historical results or admits a training record.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from resource_semantic_calibration import rows, sha, unique, write_json, write_rows
import semver_run as sv


def inventory(semver, pool, recovery, out):
    semver, pool, recovery, out = map(Path, (semver, pool, recovery, out))
    task_file = pool / 'runtime/records.private.jsonl'
    view_file = pool / 'runtime/views.private.jsonl'
    tasks = unique(rows(task_file), 'example_id')
    views = unique(rows(view_file), 'view_id')
    cal_file, reg_file = (pool / s / 'TASKS.json' for s in ('calibration', 'regression'))
    cal, reg = (set(json.loads(p.read_text())['task_ids']) for p in (cal_file, reg_file))
    scopes = unique(rows(semver / 'scopes/regression.jsonl'), 'example_id')
    source_files = [task_file, view_file, cal_file, reg_file,
                    semver / 'scopes/regression.jsonl', Path(sv.__file__)]
    copied = {'E': [], 'P': []}
    entries, citation_replay = [], []
    for phase in ('a_teacher_np8', 'c_teacher_np16'):
        directory = semver / 'stages/stage0' / phase
        outputs = {}
        for kind in ('E', 'P'):
            file = directory / f'{kind}.jsonl'
            source_files.append(file)
            outputs[kind] = unique(rows(file), 'key')
            copied[kind].extend(outputs[kind].values())
        if outputs['E'].keys() != outputs['P'].keys():
            raise ValueError('E/P task identities differ')
        for tid, e in outputs['E'].items():
            t, p = tasks[tid], outputs['P'][tid]
            digest = hashlib.sha256(t['original_target'].encode()).hexdigest()
            canonical_digest = hashlib.sha256(sv.canon(t['original_target']).encode()).hexdigest()
            if tid in cal or e['target_sha256'] != digest or t['original_target_sha256'] != canonical_digest:
                raise ValueError('calibration overlap or original target mismatch')
            if any(views[v]['original_response'] != t['original_target'] for v in t['views'].values()):
                raise ValueError('target differs between sides')
            if any(not set(c['sentences']) <= set(e['sentence_ids'])
                   for c in e['claims'] + p['premises']):
                raise ValueError('unbound source sentence id')
            entries.append(dict(example_id=tid, extraction_id=t['extraction_id'],
                target_utf8_sha256=digest, target_canonical_json_sha256=canonical_digest,
                views=t['views'], phase=phase,
                scope='regression50' if tid in reg else 'smoke_only',
                E_status=e['status'], P_status=p['status'],
                E_claims=len(e['claims']), P_premises=len(p['premises']),
                E_request_sha256=e['request_sha256'], P_request_sha256=p['request_sha256'],
                E_source_file=str(directory / 'E.jsonl'), P_source_file=str(directory / 'P.jsonl'),
                reuse_condition='exact target, extractor and prompt identity; emptiness is never semantic acceptance',
                training_admitted=False))
        j_file = directory / 'J.jsonl'
        source_files.append(j_file)
        for r in rows(j_file):
            if r['status'] != 'ok':
                continue
            if r['example_id'] not in reg:
                raise ValueError('this replay must remain within old regression tasks')
            texts = {item['id']: item['text'] for k in sv.ITEM_LISTS for item in r['judgement'][k]}
            _, status = sv.parse_j(r['raw'], given=r['given'], texts=texts,
                sentence_ids=scopes[r['example_id']]['sentence_ids'],
                messages=views[r['view_id']]['messages'])
            citation_replay.append(dict(example_id=r['example_id'], view_id=r['view_id'],
                original_status=r['status'], supplementary_parse_status=status,
                raw_sha256=hashlib.sha256(r['raw'].encode()).hexdigest(),
                source_file=str(j_file), semantic_correctness='not inferred from citation syntax'))
    unique(entries, 'example_id')
    recovered = rows(recovery / 'M.recovered.private.jsonl')
    manifest_file = recovery / 'MANIFEST.json'
    m_manifest = json.loads(manifest_file.read_text())
    for name, expected in m_manifest['files'].items():
        if sha(recovery / name) != expected:
            raise ValueError('recovered MiniCheck changed')
    for r in recovered:
        if r['example_id'] not in reg or r['view_id'] not in tasks[r['example_id']]['views'].values():
            raise ValueError('MiniCheck evidence view does not belong to original task')
    source_files += [manifest_file, recovery / 'M.recovered.private.jsonl']
    summary = dict(schema='naa-stage0-completed-output-reconciliation-v1',
        additional_gpu_seconds=0, additional_model_calls=0, historical_outputs_changed=False,
        distinct_tasks=len(entries), scope=dict(Counter(r['scope'] for r in entries)),
        calibration60_overlap=0,
        E_status=dict(Counter(r['E_status'] for r in entries)),
        P_status=dict(Counter(r['P_status'] for r in entries)),
        E_claims=sum(r['E_claims'] for r in entries), P_premises=sum(r['P_premises'] for r in entries),
        M_pairs=len(recovered), M_tasks=len({r['example_id'] for r in recovered}),
        M_views=len({r['view_id'] for r in recovered}),
        M_recovered_output=str(recovery / 'M.recovered.private.jsonl'),
        citation_replay=dict(historically_parsed=len(citation_replay),
            supplementary_status=dict(Counter(r['supplementary_parse_status'] for r in citation_replay)),
            historical_status_unchanged=True, semantic_accuracy=None),
        training_records_admitted=0, repaired_targets_created=0,
        source_files={str(p): sha(p) for p in source_files})
    out.mkdir(parents=True, exist_ok=False)
    for kind, values in copied.items():
        write_rows(out / f'{kind}.reused.private.jsonl', values)
    write_rows(out / 'REUSE_INDEX.private.jsonl', entries)
    write_rows(out / 'CITATION_REPLAY.private.jsonl', citation_replay)
    summary['files'] = {p.name: sha(p) for p in out.iterdir()}
    write_json(out / 'SUMMARY.json', summary)
    return {k: v for k, v in summary.items() if k not in ('source_files', 'files')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('semver', 'pool', 'recovery', 'out'):
        parser.add_argument('--' + name, required=True)
    print(json.dumps(inventory(**vars(parser.parse_args())), indent=2))
