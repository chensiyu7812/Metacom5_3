#!/usr/bin/env python3
"""Reconcile request-stage IDs with B's committed final-output IDs without maps.

Every task/arm/generator must have exactly one final output. Original locks,
packets, commitments, requests and ratings remain immutable. No scoring here.
"""
import argparse
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import import_packet


def reconcile(exchange, lock, packet, stage_path, out):
    verify(exchange); verify(lock)
    if out.exists():
        raise ValueError('never overwrite reconciliation')
    lr = json.loads((lock/'receipt.json').read_text())
    er = json.loads((exchange/'receipt.json').read_text())
    if (file_sha(packet) != er['original_packet_sha256']
            or file_sha(stage_path) != er['original_stage_sha256']):
        raise ValueError('requires exact original packet and stage bytes')
    if (lr['status'] != 'BLIND_RATINGS_LOCKED' or lr['map_accessed'] is not False
            or lr['anonymous_sha256'] != file_sha(exchange/'anonymous.private.jsonl')):
        raise ValueError('original blind lock is required')
    stage = json.loads((exchange/'b_stage.private.json').read_text())
    original = readl(exchange/'planned.private.jsonl')
    arms = []
    sources = stage['provenance']['b_arms']
    for source in sources:
        path = Path(source['b_arms'])
        if file_sha(path) != source['sha256']:
            raise ValueError('B arm source differs from prior stage commitment')
        rows = readl(path)
        if len(rows) != source['rows']:
            raise ValueError('B arm source count mismatch')
        arms.extend(rows)
    by = {(r['task_id'], r['arm']): r for r in arms}
    if (len(by) != len(arms) or len(original) != len(arms)
            or {(r['task_id'], r['arm']) for r in original} != set(by)):
        raise ValueError('requires exact one-to-one frozen task/arm population')
    canonical, aliases = [], []
    for r in original:
        b = by[(r['task_id'], r['arm'])]
        bid = '|'.join([b['task_id'], b['arm'], b['generator']])
        # This suffix is the frozen stage-zero call kind, not another candidate.
        expected = bid + '|c0:' + r['stage0_kind']
        if r['logical_id'] != expected:
            raise ValueError('unrecognized request-stage alias')
        canonical.append(dict(r, logical_id=bid))
        aliases.append(dict(request_id=r['logical_id'], final_id=bid))
    put(out/'requests/logical_requests.private.jsonl', canonical, lines=True)
    seal(out/'requests', metadata=dict(original_exchange_manifest=file_sha(exchange/'manifest.json'),
                                       b_arm_source_hashes=[s['sha256'] for s in sources]))
    import_packet(packet, stage_path,
                  [out/'requests'], out/'exchange')
    if file_sha(out/'exchange/anonymous.private.jsonl') != lr['anonymous_sha256']:
        raise ValueError('anonymous bytes changed; original rating lock cannot be reused')
    put(out/'aliases.private.jsonl', aliases, lines=True)
    receipt = dict(status='EXACT_ID_BIJECTION_NO_MAP_READ', rows=len(aliases),
                   original_lock_manifest=file_sha(lock/'manifest.json'),
                   original_exchange_manifest=file_sha(exchange/'manifest.json'),
                   reconciled_exchange_manifest=file_sha(out/'exchange/manifest.json'),
                   aliases_sha256=file_sha(out/'aliases.private.jsonl'),
                   original_ratings_sha256=lr['ratings_sha256'],
                   anonymous_bytes_identical=True, scoring_changed=False, map_read=False)
    put(out/'receipt.json', receipt)
    return receipt


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for k in ['exchange', 'lock', 'packet', 'stage', 'out']:
        p.add_argument('--'+k, type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(reconcile(a.exchange, a.lock, a.packet, a.stage, a.out), indent=2))
