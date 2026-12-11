#!/usr/bin/env python
"""Capability-objective training entry (B5/B9; capability_train C-pool | C-cap). NOT run without an approval.

  --plan-only  CPU (paper1-judges-py312 for the native tokenizer): family-hash split of the compiled role-task rows
               into fit / heldout, optional Mixed replay (R2 reply-side rows from B's own sealed view, whole families
               sampled to a token target), native encoding (role_tasks.encode_task / runtime native_encoder), constant
               coefficients, packing, exact per-task accounting and a budget PROPOSAL -> PLAN.json + SPLIT.private.json.
  --approval   GPU: the approval must bind method, HEAD (clean), rows / split / mixed SHAs, shared config and planned
               steps BEFORE the lock, byte check or any device access (run.train_admission); then the same Qwen3.5-9B
               bf16 + seeded LoRA path as train.py generator, capability_train.train_capability, adapter + receipt.
usage: train_capability.py --rows role_tasks.private.jsonl --method C-cap|C-pool --out DIR [--mixed-fit R2_FIT
       --mixed-forbidden R2_FORBIDDEN] [--heldout-frac 0.2] [--plan-only | --approval APPROVAL.json]"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

import _common as X
from _common import C
from metacom_pm.need_aware.adaptive_v1 import capability_train as CT
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT
from metacom_pm.need_aware.adaptive_v1 import run as RUN

TRAIN_LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
TRAIN_TOK_PER_S, LOAD_S, SAVE_S = 1483.9, 60.0, 60.0
REPLAY_TASKS = ('response', 'conditioned', 'protect', 'skill', 'pair')       # reply-side rows of the R2 core view


def split_rows(rows, frac, seed):
    """Whole families to heldout by a seeded hash (identical for every arm)."""
    fams = sorted({r['family_id'] for r in rows}, key=lambda f: hashlib.sha256(f'{seed}|{f}'.encode()).hexdigest())
    held = set(fams[:max(1, round(frac * len(fams)))])
    return [r for r in rows if r['family_id'] not in held], [r for r in rows if r['family_id'] in held], sorted(held)


def replay_rows(fit_path, forbidden, token_target, seed, nt, te, cap, avoid_families):
    """Reply-side R2 rows, whole families in seeded order until the supervised-token target is reached."""
    fit = [r for r in C.read_jsonl(fit_path, key='fit_id') if r['task_type'] in REPLAY_TASKS
           and r['family_id'] not in avoid_families]
    forb = set(Path(forbidden).read_text().split()) if forbidden else set()
    reader, meta, _, _ = G.compile_data(fit, [], forbidden_families=forb)
    from metacom_pm.need_aware.runtime import training as T
    enc_one = T.native_encoder(nt, te, cap)
    fams = {}
    for r in reader:
        fams.setdefault(meta[r['example_id']]['family'], []).append(r)
    out, tok = [], 0
    for f in sorted(fams, key=lambda f: hashlib.sha256(f'{seed}|replay|{f}'.encode()).hexdigest()):
        if tok >= token_target:
            break
        for r in sorted(fams[f], key=lambda r: r['example_id']):
            if not meta[r['example_id']]['nll']:
                continue
            e = enc_one(r['messages'], r['chosen'])
            out.append(CT.from_reply(r['example_id'], 'reply', f, e))
            tok += e.target_tokens
    return out, dict(rows=len(out), families=len({x['family_id'] for x in out}), supervised_tokens=tok,
                     fit_sha256=C.file_sha(fit_path))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rows', required=True); ap.add_argument('--method', required=True, choices=CT.METHODS)
    ap.add_argument('--out', required=True); ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--approval'); ap.add_argument('--mixed-fit'); ap.add_argument('--mixed-forbidden')
    ap.add_argument('--heldout-frac', type=float, default=0.2); ap.add_argument('--split-seed', type=int, default=20261211)
    ap.add_argument('--save-reserve', type=float, default=120.)
    a = ap.parse_args(argv)
    rows = [json.loads(x) for x in Path(a.rows).read_text().splitlines() if x.strip()]
    fit_rows, held_rows, held_fams = split_rows(rows, a.heldout_frac, a.split_seed)
    cfg = CT.config(a.method)
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import training as T
    b = M.bind_inventory(M.MODELS['Qwen35'], X.INV)
    nt = M.NativeTokenizer(b)
    te = T.TURN_END['Qwen35']
    enc = {r['row_id']: RT.encode_task(nt, r, te, cfg['max_train_sequence']) for r in fit_rows}
    items = [CT.item(i, e['task_key'], e['family_id'], e['supervised_tokens'], e['supervised_by_field']) for i, e in enc.items()]
    mixed = None
    if a.mixed_fit:
        target = sum(it['supervised_tokens'] for it in items)
        rep, mixed = replay_rows(a.mixed_fit, a.mixed_forbidden, target, cfg['seed'], nt, te, cfg['max_train_sequence'],
                                 set(held_fams))
        for e in rep:
            enc[e['row_id']] = e
            items.append(CT.item(e['row_id'], 'reply', e['family_id'], sum(x != -100 for x in e['labels'])))
    lambdas = {k: 1.0 for k in {it['task'] for it in items}}
    cfg['lambdas'] = lambdas
    coef = CT.coefficients(items, a.method, lambdas)
    steps = CT.pack(items, cfg['gradient_accumulation'], cfg['seed'], cfg['epochs'])
    planned = sum(len(ep) for ep in steps)
    cfg['warmup_steps'] = max(1, math.ceil(cfg['warmup_ratio'] * planned))
    grad_tokens = sum(len(enc[i]['input_ids']) for ep in steps for st in ep for i in st)
    expected = LOAD_S + SAVE_S + grad_tokens / TRAIN_TOK_PER_S
    split_doc = dict(heldout_families=held_fams, fit_row_ids=sorted(r['row_id'] for r in fit_rows),
                     heldout_row_ids=sorted(r['row_id'] for r in held_rows))
    plan = dict(status='PLAN_ONLY_NOT_RUN' if a.plan_only else 'APPROVED_RUN', version=CT.CAP_VERSION, method=a.method,
                rows_sha256=C.file_sha(a.rows), split_seed=a.split_seed, heldout_frac=a.heldout_frac,
                split_sha256=C.sha(split_doc), fit_rows=len(fit_rows), heldout_rows=len(held_rows),
                heldout_by_task=dict(Counter(r['task_key'] for r in held_rows)), heldout_families=len(held_fams),
                mixed_replay=mixed, steps_per_epoch=[len(ep) for ep in steps], total_steps=planned,
                order_sha256=C.sha(steps), shared_config_sha256=CT.shared_config_sha(cfg), lambdas=lambdas,
                accounting=CT.accounting(items, steps, coef, a.method),
                budget=dict(grad_tokens=grad_tokens, expected_s=round(expected),
                            proposed_cap_s=int(math.ceil(expected * 1.5 / 100.) * 100 + 300),
                            basis='smoke-1 1,483.9 tok/s fwd+bwd + load/save; x1.5 + 300 s'),
                base_g_id=b.g_id, code_head=X.git('rev-parse', 'HEAD'), model_calls=0, gpu_seconds=0)
    out = Path(a.out)
    if a.plan_only:
        if out.exists():
            raise SystemExit('%s exists (never overwritten)' % out)
        out.mkdir(parents=True)
        X.jdump(out / 'PLAN.json', plan)
        p = out / 'SPLIT.private.json'
        p.write_text(json.dumps(split_doc, indent=1)); os.chmod(p, 0o600)
        print(json.dumps({k: plan[k] for k in ('status', 'method', 'fit_rows', 'heldout_rows', 'total_steps', 'budget',
                                               'mixed_replay')}, indent=1))
        return 0
    # ---------------- GPU path: every admission check before lock / bytes / device (never reached without approval)
    import fcntl
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no NAC training approval: refused (CPU preparation only)')
    apr = json.loads(Path(a.approval).read_text())
    rt = runtime_identity()
    checks = RUN.train_admission(apr, method=a.method, head=X.git('rev-parse', 'HEAD'), clean=executor_clean(X.ROOT)['clean'],
                                 fit_sha=plan['rows_sha256'], group_sha=plan['split_sha256'],
                                 config_sha=plan['shared_config_sha256'], planned_steps=planned, runtime_sha=C.sha(rt),
                                 base_sha=C.sha(b.files_sha256))
    if not all(checks.values()) or apr.get('mixed_fit_sha256') != (mixed or {}).get('fit_sha256'):
        raise SystemExit('training approval does not bind this run: refused ' + json.dumps(checks))
    if out.exists():
        raise SystemExit('training output exists; no silent restart')
    out.mkdir(parents=True)
    import naa_agent as NA
    X.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(
        dict(label=b.label, path=b.path, files_sha256=b.files_sha256), time.monotonic() + 1800))
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=apr['max_gpu_seconds'], save_reserve=a.save_reserve, close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: X.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    lc = cfg['lora']
    LORA.apply(model, suffixes=tuple(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], dropout=lc['dropout'], seed=cfg['seed'])
    init_sha = LORA.adapter_digest(model)
    batches = [[[enc[i] for i in st] for st in ep] for ep in steps]
    receipt = CT.train_capability(model, batches, coef, cfg, guard=guard, device='cuda:0', max_steps=apr['approved_steps'],
                                  log_path=out / 'steps.jsonl', peak=torch.cuda.max_memory_reserved)
    meta_cfg = dict(suffixes=list(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], seed=cfg['seed'])
    adapter = LORA.save(out / ('adapter_SMOKE_ONLY_not_a_model' if apr['scope'] == 'smoke' else 'adapter'), model, meta_cfg)
    rec = dict(kind='nac_capability', plan=plan, approval_sha256=C.file_sha(a.approval), init_adapter_sha256=init_sha,
               adapter=adapter, trainer=receipt, gpu_wall_seconds=round(time.monotonic() - t_lock, 1), runtime=rt,
               command=list(sys.argv))
    X.jdump(out / 'TRAIN_RECEIPT.json', rec)
    print(json.dumps(dict(complete=receipt['complete'], steps=receipt['steps'], stop=receipt['stop']), indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
