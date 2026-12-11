#!/usr/bin/env python
"""Capability-objective PLAN on compiled role-task rows (CPU + native tokenizer; NOT_RUN: no training, no GPU).

Inputs: a compile_role_tasks.py output (B's own) and the A package it came from (plan_edges + fit read through
Guarded, F13). Encodes every row with role_tasks.encode_task on the Qwen35 native template (paper1-judges-py312),
then reports for C-pool (ordinary pooled SFT) and C-cap (capability objective) the exact per-task accounting, the
G-task coefficients' measured length / packing bias on the same rows (F09), the F10 edge endpoints, and a token
budget. Writes CAPABILITY_PLAN.json (aggregates only).
usage: plan_capability.py --compiled DIR --package A_DIR --out PLAN.json [--accumulation 16 --epochs 2 --seed 17]"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import time

import _common as X
from accept_nac_data import Guarded, fsha
from metacom_pm.need_aware.adaptive_v1 import capability_train as CT
from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT

TRAIN_TOK_PER_S, LOAD_S, SAVE_S = 1483.9, 120, 60      # smoke-1 measurement used by train.py budgets


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--compiled', required=True); ap.add_argument('--package', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--accumulation', type=int, default=16); ap.add_argument('--epochs', type=int, default=2)
    ap.add_argument('--seed', type=int, default=17); ap.add_argument('--cap', type=int, default=12000)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    comp = Path(a.compiled)
    rec = json.loads((comp / 'COMPILE_RECEIPT.json').read_text())
    rows_path = comp / 'role_tasks.private.jsonl'
    if fsha(rows_path) != next(w['sha256'] for w in rec['written'] if w['path'].endswith('role_tasks.private.jsonl')):
        raise SystemExit('compiled rows differ from their receipt')
    rows = [json.loads(x) for x in rows_path.read_text().splitlines() if x.strip()]
    pkg = Guarded(a.package)
    edges_a = pkg.open('plan_edges.private.jsonl', 'edges')
    fit = pkg.open('fit.private.jsonl', 'fit')

    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import training as T
    nt = M.NativeTokenizer(M.bind_inventory(M.MODELS['Qwen35'], X.INV))
    items, seq = [], {}
    for r in rows:
        e = RT.encode_task(nt, r, T.TURN_END['Qwen35'], a.cap)
        labels = {k.rsplit(':', 1)[0]: n for k, n in r['field_counts'].items() if k.endswith(':supervised')}
        items.append(CT.item(r['row_id'], r['task_key'], r['family_id'], e['supervised_tokens'], e['supervised_by_field'],
                             {k + ':supervised': n for k, n in labels.items()}))
        seq[r['row_id']] = len(e['input_ids'])
    steps = CT.pack(items, a.accumulation, a.seed, a.epochs)
    lambdas = {k: 1.0 for k in {it['task'] for it in items}}
    plans = {}
    for method in CT.METHODS:
        coef = CT.coefficients(items, method, lambdas)
        plans[method] = CT.accounting(items, steps, coef, method)
    legacy = CT.legacy_g_task_weights(items, steps)
    et = CT.edge_targets(edges_a, fit, [r for r in rows if r['task_key'] == 'policy.judge'])
    grad_tokens = sum(seq.values()) * a.epochs
    expected = LOAD_S + SAVE_S + grad_tokens / TRAIN_TOK_PER_S
    cfg = CT.config('C-cap', gradient_accumulation=a.accumulation, epochs=a.epochs, seed=a.seed, lambdas=lambdas)
    res = dict(status='PLAN_ONLY_NOT_RUN', version=CT.CAP_VERSION, compiled=str(comp),
               compile_receipt_sha256=fsha(comp / 'COMPILE_RECEIPT.json'), rows_sha256=fsha(rows_path),
               contract_digest=rec['contract_digest'], lambdas=lambdas, cfg_shared_sha=CT.shared_config_sha(cfg),
               steps_per_epoch=[len(ep) for ep in steps], order_sha=CT.digest(steps), methods=plans,
               legacy_g_task_same_rows=legacy,
               f10_edges=dict(edges=len(et), carried=sum(e['carried'] for e in et), kinds=dict(Counter(e['kind'] for e in et)),
                              endpoints=[dict(edge_id=e['edge_id'], kind=e['kind'], before=e['before'], after=e['after'])
                                         for e in et],
                              objective='standard policy.judge supervision on both endpoints; group loss off'),
               budget=dict(grad_tokens=grad_tokens, nograd_tokens=0, expected_s=round(expected),
                           proposed_cap_s=int(math.ceil(expected * 1.5 / 100.) * 100 + 300),
                           basis='smoke-1 1,483.9 tok/s fwd+bwd; + load/save; x1.5 + 300 s; per arm (C-pool, C-cap)'),
               read_files=pkg.reads + [dict(path=str(rows_path), sha256=fsha(rows_path), audience='B_own', purpose='rows')],
               model_calls=0, gpu_seconds=0, utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(dict(status=res['status'], steps=res['steps_per_epoch'], budget=res['budget'],
                          f10=res['f10_edges']['carried'], out=str(out), sha256=fsha(out))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
