#!/usr/bin/env python
"""B verification of an A bundle (CPU only): file identity, runtime contract + forbidden keys, history hash/owner/
cutoff/scope, fit contract + reader adapter, groups, skill cards, arms, family isolation (fit vs dev/locked), and --
with --native -- the native tokenizer lengths / turn-end / loss masks of every fit row. Never opens A-only roles
(norm / rating / eval). Writes a nac-receipt-v1 (READY is not APPROVED)."""
import argparse
from collections import Counter
import json
import sys
import time

import _common as X
from _common import C


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle', required=True, help='A bundle directory with manifest.json')
    ap.add_argument('--out', required=True, help='receipt JSON path')
    ap.add_argument('--cpu-only', action='store_true', default=True, help='always true: no model / GPU is touched')
    ap.add_argument('--native', action='store_true', help='also encode fit rows with the Qwen3.5 native tokenizer (CPU)')
    ap.add_argument('--forbidden-families', help='file with one dev/locked family id per line (from A family_split)')
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    man, files, refused = X.bundle(a.bundle)
    accepted, rejected, counts, checks = [], [], {}, {}
    runtime_root = next((e['path'] for e in files.values() if e['role'] == 'history_root'), None)
    tasks = []
    for name, e in X.by_role(files, 'runtime').items():
        try:
            ts = C.load_runtime(e['path'])
            tasks += ts
            for t in ts:
                X.EV.resolve(t, runtime_root)
            accepted.append(name)
        except (C.ContractError, ValueError) as exc:
            rejected.append(dict(file=name, reason=str(exc)[:300]))
    counts['runtime_tasks'] = len(tasks)
    counts['runtime_owners'] = len({t.owner_id for t in tasks})
    fam_split = {}
    for name, e in X.by_role(files, 'family_split').items():
        for r in C.read_jsonl(e['path'], key='family_id'):
            fam_split[r['family_id']] = r['split']
    forbidden = {f for f, s in fam_split.items() if s != 'fit'}
    if a.forbidden_families:
        forbidden |= set(open(a.forbidden_families).read().split())
    fit_rows = []
    for name, e in X.by_role(files, 'fit').items():
        try:
            rows = C.read_jsonl(e['path'], key='fit_id')
            for r in rows:
                C.validate_fit(r, forbidden_families=forbidden)
            from metacom_pm.need_aware.runtime import training as T
            T.validate_reply([C.fit_to_reader(r) for r in rows])
            fit_rows += rows
            accepted.append(name)
        except (C.ContractError, ValueError) as exc:
            rejected.append(dict(file=name, reason=str(exc)[:300]))
    counts['fit'] = C.family_counts(fit_rows) if fit_rows else None
    dev_tasks = {t.task_id for t in tasks}
    checks['fit_task_ids_not_runtime_tasks'] = not ({r['task_id'] for r in fit_rows} & dev_tasks) if fit_rows else None
    groups = []
    for name, e in X.by_role(files, 'group').items():
        try:
            groups += [C.validate_group(g) for g in C.read_jsonl(e['path'], key='family_id')]
            accepted.append(name)
        except (C.ContractError, ValueError) as exc:
            rejected.append(dict(file=name, reason=str(exc)[:300]))
    if groups:
        edges = [e for g in groups for e in g['contrast_edges']]
        counts['groups'] = dict(families=len(groups), edges=dict(Counter(e['kind'] for e in edges)),
                                usable_for_generator=sum(C.usable_edge(e) for e in edges))
    lib = None
    try:
        lib = X.library(files)
        counts['skills'] = len(lib.cards) if lib else 0
    except (C.ContractError, ValueError) as exc:
        rejected.append(dict(file='skills', reason=str(exc)[:300]))
    by_task = {t.task_id for t in tasks}
    for name, e in X.by_role(files, 'arms').items():
        try:
            from metacom_pm.need_aware.adaptive_v1 import run as RUN
            arms = [RUN.parse_arm(r) for r in C.read_jsonl(e['path'])]
            missing = sorted({r['task_id'] for r in arms} - by_task)
            if missing:
                raise C.ContractError('arms name tasks absent from runtime: ' + ','.join(missing[:5]))
            dup = [k for k, n in Counter((r['task_id'], r['arm'], r['generator']) for r in arms).items() if n > 1]
            if dup:
                raise C.ContractError('duplicate arm rows')
            counts['arms:' + name] = dict(rows=len(arms), by_level=dict(Counter(r['level'] for r in arms)))
            accepted.append(name)
        except (C.ContractError, ValueError) as exc:
            rejected.append(dict(file=name, reason=str(exc)[:300]))
    native = None
    if a.native and fit_rows:
        from metacom_pm.need_aware.runtime import models as M
        from metacom_pm.need_aware.runtime import training as T
        b = M.bind_inventory(M.MODELS['Qwen35'], X.INV)
        nt = M.NativeTokenizer(b)
        enc_one = T.native_encoder(nt, T.TURN_END['Qwen35'], 12000)
        enc, rec = T.encode_reply([C.fit_to_reader(r) for r in fit_rows], enc_one, eos_ids=b.decode()['eos_token_id'],
                                  turn_end_id=T.TURN_END['Qwen35'])
        masks_ok = all(all(x == -100 for x in e['chosen'].labels[:e['chosen'].prompt_tokens]) for e in enc)
        native = dict(rec, loss_mask_history_and_prompt=masks_ok,
                      target_tokens=sum(e['chosen'].target_tokens for e in enc),
                      sequence_tokens=sum(len(e['chosen'].input_ids) for e in enc))
    rcpt = C.receipt(consumer='nac-b-verify-v1', accepted=accepted, rejected=rejected, counts=counts,
                     hash_checks=dict(files='verified (path/bytes/sha256/rows)', refused_a_only=refused),
                     tests=dict(native=native, isolation=checks, forbidden_families=len(forbidden)),
                     run_identity=dict(code_head=X.git('rev-parse', 'HEAD'), bundle_manifest_sha256=C.file_sha(
                         f'{a.bundle}/manifest.json'), cpu_seconds=round(time.monotonic() - t0, 2)),
                     missing=[] if tasks or fit_rows else ['no runtime or fit rows'])
    rcpt['status'] = 'ACCEPTED' if not rejected else 'REJECTED_PARTS'
    X.jdump(a.out, rcpt)
    print(json.dumps(dict(status=rcpt['status'], accepted=len(accepted), rejected=len(rejected)), indent=1))
    return 0 if not rejected else 1


if __name__ == '__main__':
    sys.exit(main())
