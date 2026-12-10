#!/usr/bin/env python
"""NAC B training entry.

Generator (G-SFT | G-SFT+pair | G-adapt | G-adapt-nogroup | G-adapt-kl | G-dpo; aliases sft / pair / change_keep):
  --plan-only   CPU: contract + native encoding (inference chat ids, assistant-only masks, turn-end == EOS, no
                truncation), family-packed plan identical for every method, token counts and a budget PROPOSAL.
  --approval    GPU: nac-train-approval-v1 must bind method, HEAD (clean), fit/group SHAs, shared config, planned
                steps, runtime and base bytes BEFORE the lock, byte check or any device access; then Qwen3.5-9B bf16 +
                seeded LoRA, accumulate_step objective, adapter + TRAIN_RECEIPT + ADAPTER_IDENTITY (complete runs only).
Router (router): CPU pointwise path value (Q/R per level + measured cost) and pairwise grouped value from A's locked,
  unblinded ratings joined with B's visible route features; dev calibration of (lam, delta, tau).
bc | ppo: CPU bounded acquisition MDP over sealed terminal outcomes (env.compare, seeds 17/23/42)."""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import _common as X
from _common import C
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.adaptive_v1 import run as RUN

ALIASES = dict(sft='G-SFT', task='G-task', pair='G-SFT+pair', change_keep='G-adapt')
TRAIN_LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
# measured on this server (Qwen3.5-9B bf16, LoRA r8, grad checkpointing, A6000): smoke-1 8k packs 1,483.9 tok/s
# processed (fwd+bwd); no-grad forward ~3x faster. Proposal only -- the researcher signs the actual cap.
TRAIN_TOK_PER_S, NOGRAD_TOK_PER_S, LOAD_S, SAVE_S = 1483.9, 4400.0, 60.0, 60.0


def generator_plan(a):
    method = ALIASES.get(a.method, a.method)
    fit = C.read_jsonl(a.fit, key='fit_id')
    groups = C.read_jsonl(a.groups, key='family_id') if a.groups else []
    forb = set(Path(a.forbidden_families).read_text().split()) if a.forbidden_families else set()
    reader, meta, edges, summary = G.compile_data(fit, groups, forbidden_families=forb)
    cfg = G.config(method, **(json.loads(a.config_override) if a.config_override else {}))
    plan, steps = G.plan(reader, meta, cfg)
    cfg['warmup_steps'] = plan['warmup_steps']
    return method, fit, groups, reader, meta, edges, summary, cfg, plan, steps


def budget(enc_steps, cfg):
    obj = cfg['objective']
    seq = sum(len(e['chosen'].input_ids) for ep in enc_steps for st in ep for e in st)
    rej = sum(len(e['rejected'][0].input_ids) for ep in enc_steps for st in ep for e in st if e['rejected'])
    ranked = obj['pair'] or obj['group'] or obj['dpo']
    grad_tokens = seq + (rej if ranked else 0)
    nograd = (seq_r := sum(len(e['chosen'].input_ids) + len(e['rejected'][0].input_ids)
                           for ep in enc_steps for st in ep for e in st if e['rejected'])) if ranked else 0
    if obj['dpo']:
        nograd *= 2
    expected = LOAD_S + SAVE_S + grad_tokens / TRAIN_TOK_PER_S + nograd / NOGRAD_TOK_PER_S
    return dict(grad_tokens=grad_tokens, nograd_tokens=nograd, expected_s=round(expected),
                proposed_cap_s=int(math.ceil(expected * 1.5 / 100.) * 100 + 300),
                basis='smoke-1 measured 1,483.9 tok/s (fwd+bwd, 8k packs); no-grad ~3x; 1.5x + 300 s reserve; proposal')


def cmd_generator(a):
    method, fit, groups, reader, meta, edges, summary, cfg, plan, steps = generator_plan(a)
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import training as T
    b = M.bind_inventory(M.MODELS['Qwen35'], X.INV)
    if a.plan_only:
        nt = M.NativeTokenizer(b)
        enc_one = T.native_encoder(nt, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
        enc = G.encode_steps(steps, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])
        rows = [e for ep in enc for st in ep for e in st]
        lens = sorted(len(e['chosen'].input_ids) for e in rows)
        out = dict(status='PLAN_ONLY_NOT_RUN', method=method, summary=summary, plan=plan, cfg=cfg,
                   shared_config_sha256=G.shared_config_sha(cfg), fit_sha256=C.file_sha(a.fit),
                   group_sha256=C.file_sha(a.groups) if a.groups else None,
                   native=dict(rows_per_epoch=len(rows) // cfg['epochs'], seq_p50=lens[len(lens) // 2], seq_max=lens[-1],
                               target_tokens=sum(e['chosen'].target_tokens for e in rows),
                               over_cap=0, turn_end=T.TURN_END['Qwen35'], prompt_equals_inference_chat_ids=True),
                   budget=budget(enc, cfg), base_g_id=b.g_id, code_head=X.git('rev-parse', 'HEAD'),
                   accounting=G.objective_accounting(enc, meta, cfg))
        X.jdump(a.out if a.out.endswith('.json') else Path(a.out) / 'PLAN.json', out)
        print(json.dumps({k: out[k] for k in ('status', 'method', 'plan', 'budget')}, indent=1, default=str))
        return 0
    # ---------------- GPU path: every admission check before lock / bytes / device
    import fcntl
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no NAC training approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    rt = runtime_identity()
    checks = RUN.train_admission(ap, method=method, head=X.git('rev-parse', 'HEAD'),
                                 clean=executor_clean(X.ROOT)['clean'], fit_sha=C.file_sha(a.fit),
                                 group_sha=C.file_sha(a.groups) if a.groups else None,
                                 config_sha=G.shared_config_sha(cfg), planned_steps=plan['total_steps'],
                                 runtime_sha=C.sha(rt), base_sha=C.sha(b.files_sha256))
    if not all(checks.values()):
        raise SystemExit('training approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('training output exists; no silent restart')
    out.mkdir(parents=True)
    import naa_agent as NA
    nt = M.NativeTokenizer(b)
    enc_one = T.native_encoder(nt, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    enc = G.encode_steps(steps, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])
    X.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(
        dict(label=b.label, path=b.path, files_sha256=b.files_sha256), time.monotonic() + 1800))
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=a.save_reserve, close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: X.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    load_s = time.monotonic() - t_lock
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    lc = cfg['lora']
    names = LORA.apply(model, suffixes=tuple(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], dropout=lc['dropout'],
                       seed=cfg['seed'])
    init_sha = LORA.adapter_digest(model)
    meta_cfg = dict(suffixes=list(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], seed=cfg['seed'])
    receipt = G.train_generator(model, enc, meta, edges, cfg, guard=guard, device='cuda:0', max_steps=ap['approved_steps'],
                                log_path=out / 'steps.jsonl', peak=torch.cuda.max_memory_reserved)
    smoke_only = ap['scope'] == 'smoke'
    adapter = LORA.save(out / ('adapter_SMOKE_ONLY_not_a_model' if smoke_only else 'adapter'), model, meta_cfg)
    rec = dict(kind='nac_generator', method=method, scope=ap['scope'], plan=plan, approval_sha256=C.file_sha(a.approval),
               train_data_sha256=C.file_sha(a.fit), group_sha256=C.file_sha(a.groups) if a.groups else None,
               order_sha256=plan['order_sha256'], base_g_id=b.g_id, lora_modules=len(names),
               init_adapter_sha256=init_sha, adapter=adapter, adapter_config_sha256=C.sha(adapter['config']),
               shared_config_sha256=G.shared_config_sha(cfg), trainer=receipt, load_s=round(load_s, 1),
               peak_reserved_bytes=torch.cuda.max_memory_reserved(), gpu_wall_seconds=round(time.monotonic() - t_lock, 1),
               executor_checkout_head=X.git('rev-parse', 'HEAD'), runtime=rt, data_summary=summary, command=list(sys.argv))
    X.jdump(out / 'TRAIN_RECEIPT.json', rec)
    if not smoke_only and receipt['complete']:
        X.jdump(out / 'ADAPTER_IDENTITY.json', dict(
            method=method, adapter_sha256=adapter['adapter_sha256'], adapter_config_sha256=rec['adapter_config_sha256'],
            init_adapter_sha256=init_sha, base_g_id=b.g_id, train_data_sha256=rec['train_data_sha256'],
            train_receipt_sha256=C.file_sha(out / 'TRAIN_RECEIPT.json'), trainer_version=G.GEN_TRAINER_VERSION,
            adapter_path=str(out / 'adapter')))
    print(json.dumps(dict(complete=receipt['complete'], steps=receipt['steps'], stop=receipt['stop']), indent=1))
    return 0


def cmd_router(a):
    from metacom_pm.need_aware.adaptive_v1 import policy_loss as PL
    from metacom_pm.need_aware.adaptive_v1 import router as RT
    rows = C.read_jsonl(a.labels)      # {task_id, family_id, split(fit|dev), level, obs, passed, risk, cost}
    for r in rows:
        r['x'] = RT.features(r['obs'])
    fit = [r for r in rows if r['split'] == 'fit']
    dev = [r for r in rows if r['split'] == 'dev']
    pv = RT.PathValue()
    counts = pv.fit(fit)
    by_task = {}
    for r in dev:
        by_task.setdefault(r['task_id'], {'_x': r['x']})[r['level']] = dict(passed=r['passed'], risk=r['risk'], cost=r['cost'])
    grid = [(lam, d, tau) for lam in (0.0, 0.02, 0.05) for d in (0.05, 0.1, 0.2) for tau in (0.0, 0.03, 0.05)]
    best, table = RT.calibrate(by_task, pv, lambda t: tuple(k for k in by_task[t] if k != '_x'), grid) if by_task else (None, [])
    # pairwise grouped value on the fit side (pairs from confirmed pass/fail differences inside a task)
    idx, X_, pairs = {}, [], []
    for r in fit:
        if r['task_id'] not in idx:
            idx[r['task_id']] = len(X_); X_.append(r['x'])
    lv = {l: i for i, l in enumerate(C.LEVELS)}
    per = {}
    for r in fit:
        per.setdefault(r['task_id'], []).append(r)
    for t, rs in per.items():
        for i in rs:
            for j in rs:
                if lv[i['level']] < lv[j['level']] and i['passed'] is not None and j['passed'] is not None \
                        and i['passed'] != j['passed']:
                    pairs.append((idx[t], lv[i['level']], lv[j['level']], 1 if i['passed'] else -1, i['family_id']))
    pair_model = None
    if pairs:
        m, rec = PL.fit(X_, len(C.LEVELS), dict(pairs=pairs), variant='pair')
        pair_model = dict(fit=rec, pair_accuracy=PL.pair_accuracy(m, X_, pairs), state=m.state())
    out = dict(status='CPU_ROUTER_FIT', counts=counts, dev_selected=best, dev_table=table, pairwise=pair_model,
               labels_sha256=C.file_sha(a.labels), features=list(RT.FEATURES))
    X.jdump(a.out, out)
    print(json.dumps(dict(selected=best, pairs=len(pairs)), indent=1))
    return 0


def cmd_rl(a):
    from metacom_pm.need_aware.adaptive_v1 import env as E
    rows = C.read_jsonl(a.instances)   # {task_id, family_id, split, x, outcomes{terminal: {Q, C}}, has_memory, has_skill,
    #                                     evidence? {M|K|X: [visible features right after that GET]}}
    mk = lambda r: E.Instance(r['task_id'], r['family_id'], tuple(r['x']), r['outcomes'], r.get('has_memory', True),
                              r.get('has_skill', True), r.get('evidence'))
    train = [mk(r) for r in rows if r['split'] == 'fit']
    test = [mk(r) for r in rows if r['split'] == 'dev']
    res = E.compare(train, test, lam=a.lam, seeds=E.SEEDS)          # declared common terminals (no sealed-mask leak)
    X.jdump(a.out, dict(status='CPU_RL_COMPARE', method=a.method, lam=a.lam, result=res,
                        instances_sha256=C.file_sha(a.instances),
                        note='offline sealed terminal outcomes; no long-term RL claim; headroom decides; dp_oracle and '
                             'greedy are hindsight ceilings, only fixed / bc / ppo are deployable'))
    print(json.dumps(dict(dp=res['dp_oracle'], headroom=res['headroom_train']['headroom']), indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--method', required=True)
    ap.add_argument('--fit'); ap.add_argument('--groups'); ap.add_argument('--forbidden-families')
    ap.add_argument('--config-override', help='JSON of DEFAULT_CFG overrides (recorded in the plan/approval SHA)')
    ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--approval'); ap.add_argument('--save-reserve', type=float, default=180.)
    ap.add_argument('--labels', help='router: joined locked labels + visible observations')
    ap.add_argument('--instances', help='bc/ppo: sealed terminal outcome instances')
    ap.add_argument('--lam', type=float, default=0.0)
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if a.method == 'router':
        return cmd_router(a)
    if a.method in ('bc', 'ppo'):
        return cmd_rl(a)
    if ALIASES.get(a.method, a.method) not in G.METHODS:
        raise SystemExit('unknown method')
    if not a.fit:
        raise SystemExit('--fit required')
    return cmd_generator(a)


if __name__ == '__main__':
    sys.exit(main())
