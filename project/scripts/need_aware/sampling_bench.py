#!/usr/bin/env python3
"""PR77 technical measurement (approval-gated, never a model, never an evaluation): Qwen3.5-9B native-HF batched sampling on
the A6000 under the historical exclusive lock, with the repo's own LoRA wrapper (q_proj / v_proj / in_proj_qkv) live
(unmerged) and, when a COMPLETE adapter is given, merged.

Measures, on fixed fit-side prompts (never dev / formal):
  1. greedy batch-b vs batch-1 token equality (first divergence) -> is left-padded batching numerically safe for the hybrid
     linear-attention model;
  2. sampling (full vocabulary, temperature T, top_p 1, top_k 0) at batch 1/2/4[/8]: aggregate decode tok/s, wall, peak memory,
     stop reasons; per sequence the behaviour log-prob summed from generate's processed scores vs a teacher-forced recompute
     (log_softmax(logits / T)) of the same tokens, padded batch and unpadded single;
  3. one backward of -mean_i A_i * sum_t log pi(y_i,t) over the sampled batch (fixed synthetic advantages): finite gradient
     on every LoRA tensor incl. in_proj_qkv, grad norm, time, peak memory;
  --adapter loads a COMPLETE adapter into the live (unmerged) wrapper; merged inference stays the existing runner path
  (manifest-adapted), measured there, not here.
usage: sampling_bench.py --prompts P.jsonl --out DIR --approval A.json [--batches 1,2,4,8] [--adapter DIR] [--plan-only]"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(Path(__file__).resolve().parent))
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import training as T  # noqa: E402

KIND = 'pr77_sampling_bench'
PROTOCOL = 'naa-rl-train-approval-v1'
TRAIN_LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
INV = '/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json'
B8_MAX_BYTES = 40 * 2**30                       # A6000 historical guard is 46 GiB; keep >= 6 GiB headroom
LORA_CFG = dict(suffixes=('q_proj', 'v_proj', 'in_proj_qkv'), r=8, alpha=16, dropout=0., seed=17)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_jsonl(p):
    return [json.loads(x) for x in open(p) if x.strip()]


def plan(prompts, batches, max_new, adapter, steps_floor=12.):
    """Conservative GPU seconds: every call decodes max_new steps at >= steps_floor steps/s regardless of batch."""
    n = len(prompts)
    calls = dict(greedy=n + sum(math.ceil(n / b) for b in batches if b > 1),
                 sample=sum(math.ceil(n / b) for b in batches),
                 adapter=(2 * min(4, n)) if adapter else 0)
    per_call = max_new / steps_floor
    upper = 60 + sum(calls.values()) * per_call + 120 + 60          # load + calls + logp recompute + backward
    return dict(prompts=n, batches=batches, max_new_tokens=max_new, calls=calls, per_call_worst_s=round(per_call, 1),
                upper_s=round(upper), worst_s=round(1.25 * upper + 300), cap_s=int(math.ceil((1.25 * upper + 300) / 100) * 100))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prompts', required=True); ap.add_argument('--out', required=True); ap.add_argument('--approval')
    ap.add_argument('--batches', default='1,2,4'); ap.add_argument('--max-new-tokens', type=int, default=1024)
    ap.add_argument('--temperature', type=float, default=.8); ap.add_argument('--adapter'); ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--inventory', default=INV)
    a = ap.parse_args()
    batches = [int(x) for x in a.batches.split(',')]
    prompts = read_jsonl(a.prompts)
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    ids = {p['id']: native.chat_ids(p['messages']) for p in prompts}
    pl = dict(protocol='naa-pr77-sampling-bench-plan-v1', prompts_sha256=sha(a.prompts), prompt_ids=[p['id'] for p in prompts],
              input_tokens={k: len(v) for k, v in ids.items()}, temperature=a.temperature, top_p=1., top_k=0,
              lora=dict(LORA_CFG, suffixes=list(LORA_CFG['suffixes'])), adapter=a.adapter,
              budget=plan(prompts, batches, a.max_new_tokens, a.adapter))
    out = Path(a.out)
    if a.plan_only:
        out.mkdir(parents=True, exist_ok=True); (out / 'SAMPLING_BENCH_PLAN.json').write_text(json.dumps(pl, indent=1))
        print(json.dumps(pl, indent=1)); return
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no sampling-bench approval: refused (CPU preparation only)')
    apv = json.loads(Path(a.approval).read_text())
    import subprocess
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    clean = not subprocess.check_output(['git', 'status', '--porcelain', '--ignored', '--untracked-files=all'], cwd=ROOT, text=True).strip()
    checks = dict(protocol=apv.get('protocol') == PROTOCOL, kind=apv.get('kind') == KIND, authorized=apv.get('authorized') is True,
                  head=apv.get('executor_checkout_head') == head, clean=clean, prompts=apv.get('prompts_sha256') == pl['prompts_sha256'],
                  batches=apv.get('batches') == batches, adapter=apv.get('adapter') == a.adapter,
                  seconds=isinstance(apv.get('max_gpu_seconds'), (int, float)) and 0 < apv['max_gpu_seconds'] <= pl['budget']['cap_s'],
                  evidence=bool(apv.get('decision_evidence')))
    if not all(checks.values()):
        raise SystemExit('approval does not bind this run: refused ' + json.dumps(checks))
    if batches != sorted(batches) or (8 in batches and 4 not in batches):
        raise SystemExit('batches must be ascending and include 4 before 8 (b8 safety projection)')
    if out.exists():
        raise SystemExit('output exists; no silent restart')
    out.mkdir(parents=True); (out / 'SAMPLING_BENCH_PLAN.json').write_text(json.dumps(pl, indent=1))
    import fcntl
    import naa_agent as NA
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    NA.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(dict(label=b.label, path=b.path, files_sha256=b.files_sha256),
                                                                     time.monotonic() + 1800))
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a'); fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t0 = time.monotonic(); safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t0, max_seconds=apv['max_gpu_seconds'], save_reserve=10., close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM, GenerationConfig
    led = open(out / 'LEDGER.jsonl', 'a')
    log = lambda **k: (led.write(json.dumps(dict(k, t=round(time.monotonic() - t0, 2))) + '\n'), led.flush())
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    LORA.apply(model, suffixes=LORA_CFG['suffixes'], r=LORA_CFG['r'], alpha=LORA_CFG['alpha'], dropout=0., seed=LORA_CFG['seed'])
    log(event='LOAD_OK', peak=torch.cuda.max_memory_reserved())
    if a.adapter:
        from safetensors.torch import load_file
        st = load_file(str(Path(a.adapter) / 'adapter.safetensors')); named = dict(LORA.trainable(model))
        assert set(st) == set(named), 'adapter tensors differ from the LoRA modules'
        with torch.no_grad():
            for k, v in st.items():
                named[k].copy_(v.to(named[k].device, named[k].dtype))
    eos = b.decode()['eos_token_id']; pad = b.decode()['pad_token_id']
    peaks, weights_peak = {}, torch.cuda.max_memory_reserved()
    model.eval()

    def batch_inputs(keys):
        L = max(len(ids[k]) for k in keys)
        inp = torch.full((len(keys), L), pad, dtype=torch.long); mask = torch.zeros_like(inp)
        for i, k in enumerate(keys):                                   # left padding
            inp[i, L - len(ids[k]):] = torch.tensor(ids[k]); mask[i, L - len(ids[k]):] = 1
        return inp.cuda(), mask.cuda()

    def gen(keys, sample, seed):
        guard.check()
        inp, mask = batch_inputs(keys)
        gc = GenerationConfig(max_new_tokens=a.max_new_tokens, do_sample=sample, temperature=a.temperature if sample else None,
                              top_p=1. if sample else None, top_k=0 if sample else None, eos_token_id=eos, pad_token_id=pad,
                              output_scores=sample, return_dict_in_generate=True)
        torch.manual_seed(seed); torch.cuda.reset_peak_memory_stats(); torch.cuda.synchronize(); s0 = time.monotonic()
        with torch.inference_mode():
            r = model.generate(inp, attention_mask=mask, generation_config=gc)
        torch.cuda.synchronize(); wall = time.monotonic() - s0
        seqs = r.sequences[:, inp.shape[1]:].tolist(); res = []
        for i, k in enumerate(keys):
            o = seqs[i]; stop = next((j + 1 for j, x in enumerate(o) if x in eos), len(o)); o = o[:stop]
            lp = None
            if sample:
                lp = float(sum(torch.log_softmax(r.scores[j][i].float(), -1)[o[j]] for j in range(len(o))))
            res.append(dict(id=k, tokens=o, finish='eos' if o and o[-1] in eos else 'length', behaviour_logp=lp))
        steps = r.sequences.shape[1] - inp.shape[1]
        peaks[len(keys)] = max(peaks.get(len(keys), 0), torch.cuda.max_memory_reserved())
        log(event='GEN', batch=len(keys), sample=sample, wall_s=round(wall, 2), steps=steps,
            new_tokens=sum(len(x['tokens']) for x in res), agg_tok_s=round(sum(len(x['tokens']) for x in res) / wall, 1),
            peak=torch.cuda.max_memory_reserved(), finishes=[x['finish'] for x in res])
        return res

    def tf_logp(k, toks, grad=False):
        x = torch.tensor([ids[k] + toks], device='cuda:0')
        with torch.set_grad_enabled(grad):
            lg = T._tail_logits(model, x, len(toks) + 1)[:, :-1].float() / a.temperature
            return torch.log_softmax(lg, -1).gather(-1, x[:, -len(toks):].unsqueeze(-1)).sum()

    keys = [p['id'] for p in prompts]
    chunks = lambda n: [keys[i:i + n] for i in range(0, len(keys), n)]
    ref = {}
    for k in keys:                                                     # greedy batch-1 reference
        ref.update({x['id']: x['tokens'] for x in gen([k], False, 0)})
    rows, last = [], []
    for bs in batches:
        if bs == 8:      # researcher: 1/2/4 first, 8 only if safe -> project b8 from the measured b4 peak (activations / KV / scores ~ linear)
            base, p4 = weights_peak, peaks.get(4)
            proj = None if p4 is None else base + 2 * (p4 - base)
            if proj is None or proj > B8_MAX_BYTES:
                rows.append(dict(check='batch8', status='SKIPPED_UNSAFE', projected_peak_GiB=None if proj is None else round(proj / 2**30, 2),
                                 limit_GiB=round(B8_MAX_BYTES / 2**30, 1))); log(event='B8_SKIPPED', projected=proj); continue
            rows.append(dict(check='batch8', status='RUN', projected_peak_GiB=round(proj / 2**30, 2)))
        if bs > 1:
            for ch in chunks(bs):
                for x in gen(ch, False, 0):
                    o, r0 = x['tokens'], ref[x['id']]
                    div = next((j for j, (p, q) in enumerate(zip(o, r0)) if p != q), None if len(o) == len(r0) else min(len(o), len(r0)))
                    rows.append(dict(check='greedy_batch_vs_single', batch=bs, id=x['id'], equal=o == r0, first_divergence=div))
        for ci, ch in enumerate(chunks(bs)):
            res = gen(ch, True, 1000 * bs + ci); last = [x for x in res if x['tokens']]
            for x in res:
                if x['tokens']:
                    tf = float(tf_logp(x['id'], x['tokens']))
                    rows.append(dict(check='sample_logp', batch=bs, id=x['id'], n=len(x['tokens']), behaviour=x['behaviour_logp'],
                                     teacher_forced=tf, abs_diff=abs(tf - x['behaviour_logp']), finish=x['finish']))
    # one REINFORCE-shaped backward over the last sampled batch (synthetic fixed advantages, no optimizer step)
    model.train(); model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    params = LORA.trainable(model); torch.cuda.reset_peak_memory_stats(); s0 = time.monotonic()
    adv = [1., -1., .5, -.5, .25, -.25, .1, -.1]
    loss = sum(-adv[i % len(adv)] * tf_logp(x['id'], x['tokens'], grad=True) for i, x in enumerate(last)) / max(1, len(last))
    if last:
        loss.backward()
    g = {n: (None if p.grad is None else float(p.grad.float().norm())) for n, p in params}
    rows.append(dict(check='backward', sequences=len(last), wall_s=round(time.monotonic() - s0, 2), peak=torch.cuda.max_memory_reserved(),
                     finite=all(v is not None and math.isfinite(v) for v in g.values()),
                     in_proj_qkv_tensors_with_grad=sum(1 for n, v in g.items() if 'in_proj_qkv' in n and v),
                     q_v_tensors_with_grad=sum(1 for n, v in g.items() if ('q_proj' in n or 'v_proj' in n) and v)))
    model.zero_grad(set_to_none=True); model.eval()
    with open(out / 'CHECKS.jsonl', 'w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
    lp = [r['abs_diff'] for r in rows if r['check'] == 'sample_logp']
    summ = dict(protocol='naa-pr77-sampling-bench-v1', technical_only=True, plan=pl,
                greedy_equal={bs: f"{sum(r['equal'] for r in rows if r.get('batch') == bs and r['check'] == 'greedy_batch_vs_single')}/"
                                  f"{sum(1 for r in rows if r.get('batch') == bs and r['check'] == 'greedy_batch_vs_single')}" for bs in batches if bs > 1},
                logp_abs_diff_max=max(lp) if lp else None, logp_abs_diff_p50=sorted(lp)[len(lp) // 2] if lp else None,
                backward=rows[-1], gpu_wall_seconds=round(time.monotonic() - t0, 1), approval_sha256=sha(a.approval), head=head)
    (out / 'SAMPLING_BENCH_SUMMARY.json').write_text(json.dumps(summ, indent=1)); print(json.dumps(summ, indent=1)[:3000])


if __name__ == '__main__':
    main()
