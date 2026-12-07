#!/usr/bin/env python3
"""Resource learning (PR #55) B entry: CPU preparation now; GPU / training commands refuse without an approval.

  inventory        code identity, GPUs, disks, model / tokenizer / chat-template identity, runtime versions, LoRA
                   target inventory of Qwen35 and Qwen3-Reranker-0.6B on the meta device (no weights, no GPU)
  estimate         budget from REAL ledgers (W3 / W4-0 per-arm call times, WP2 prefill rate, E0 CPU rerank caches)
                   for Ddiag / matched controls / Dselect / formal / training / selector stages
  prepare-stores   legal per-task stores + BGE unit vectors for A's runtime tasks (reuses writer / EmbeddingCache)
  (supply)         E0 candidates: run naa_wp3.py supply unchanged (dense top-128 + frozen reranker scores)
  materialize      A runtime tasks x arms ('diag:N', 'diag:E0', 'method:A', ...) x models -> private native requests
                   + selection stats + a NON-executable manifest preview (A's gold-free exports only)
  plumbing-reader  PLUMBING train_fit rows from legal training-side stores (real lengths; never supervision)
  check-reader     A train_fit -> contract, B renderer, native ids + turn end, no truncation, G1/G2 parity, steps,
                   time / memory bound
  check-matched    G1 + Gclean fit: pairing, seeded order, plan/config identity, training budget (smoke throughput)
  manifest-adapted Dselect G1/Gclean adapters on the byte-identical G0 base requests (complete full-scope adapters only)
  check-selector   A selector fit labels -> window items, flip groups, steps, forward tokens
  train-reader     G1 | G2 on GPU   (refuses before any lock / device access without naa-rl-train-approval-v1)
  train-selector   S1 | S2 on GPU   (same)
B never opens A's eval_*_private files or any test gold; Direct coordinates enter diag:C / diag:Cn only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_agent as NA  # noqa: E402

from metacom_pm.need_aware.agent import evidence as EV  # noqa: E402
from metacom_pm.need_aware.agent import resource_learning as RL  # noqa: E402
from metacom_pm.need_aware.agent.retrieval import OwnerIndex, RetrievalSpec, query_text  # noqa: E402
from metacom_pm.need_aware.data.contracts import RuntimeTask, digest, load_runtime  # noqa: E402
from metacom_pm.need_aware.memory import reader as R  # noqa: E402
from metacom_pm.need_aware.memory.writer import StoreCache, WRITER_VERSION  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import requests as Q  # noqa: E402
from metacom_pm.need_aware.runtime import selector_training as S  # noqa: E402
from metacom_pm.need_aware.runtime import training as T  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PLAN = ROOT / 'project/docs/need_aware_agent_20261127/resource_learning_20261202'
PLAN_V21 = ROOT / 'project/docs/need_aware_agent_20261127/resource_learning_20261203_v21'   # NAA v2.1 (PR #67 4e275662)
PROBE_KIND = 'reader_probe'
INV = '/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json'
RERANKER_PATH = '/opt/tokkio-data0/tokkio_models/naa_wp3/Qwen3-Reranker-0.6B-e61197e'
RUN_PY = '/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python'
LEDGERS = dict(w3='/opt/tokkio-data0/naa/20261128/agent_b/runs/w3-v11/model/LEDGER.001.jsonl',
               w40='/opt/tokkio-data0/naa/20261128/agent_b/runs/w40-v11/model/LEDGER.001.jsonl',
               wp2='/opt/tokkio-data0/naa/20261127/agent_b/runs/wp2-exec-v2-model/model/LEDGER.001.jsonl')
SUPPLY_CACHES = ('/opt/tokkio-data0/naa/20261128/agent_b/wp3/supply_dev', '/opt/tokkio-data0/naa/20261128/agent_b/wp3/supply_confirm')
TRAIN_LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
TRAIN_APPROVAL_PROTOCOL = 'naa-rl-train-approval-v1'
# Researcher 2026-12-02 (record 5e862d01): G1/G2 train on deployment-length (~8k) evidence packs; the plan's initial
# 4096 is NOT the default. The cap is the common native input cap (12,000) so every 8,192-evidence pack + target
# fits without truncation; memory/throughput are measured in the 20-step smoke and reported if they do not fit.
MAX_TRAIN_SEQUENCE = M.COMMON_INPUT_CAP
# One evidence-token counter for every pack (runtime arms, training inputs, targets, PLUMBING): max over the Qwen35 and
# G0e native tokenizers, as in WP3. It does NOT depend on which models a request file targets, so a Qwen-only method
# run packs exactly like the two-model diagnosis.
DEPLOY_COUNTER_LABELS = ('Qwen35', 'G0e')


def deploy_counter():
    return NA.SymmetricCounter(list(DEPLOY_COUNTER_LABELS))
DEPLOY_EVIDENCE = EV.NATIVE_BUDGET
TARGET_MAX_NEW_TOKENS = 384           # self-distillation replies (same cap as the RC Act protocol); length stops are reported
PREVIEW_PROTOCOL = 'naa-rl-manifest-preview-v1'
# Experiment-1 arm -> historical ledger arm whose real per-call time is the closest measured analogue
ARM_ANALOGUE = {'N': ('w40', 'NoMem'), 'O': ('w40', 'OptOnly'), 'B1': ('w3', 'B1'), 'E0': ('w3', 'E0'),
                'C': ('w3', 'C'), 'Cn': ('w3', 'C+noise'), 'X': ('w3', 'C+noise')}
G0E_ANALOGUE = {'N': ('w3', 'C'), 'O': ('w3', 'C'), 'B1': ('w3', 'B0'), 'E0': ('w3', 'B0'), 'C': ('w3', 'C'),
                'Cn': ('w3', 'B0'), 'X': ('w3', 'B0')}


def config():
    return json.loads((PLAN / 'EXPERIMENT_CONFIG.json').read_text())


def git(*a):
    return subprocess.check_output(['git', *a], cwd=ROOT, text=True).strip()


def pct(v, q):
    return round(sorted(v)[int(q * (len(v) - 1))], 4) if v else None


# ------------------------------------------------------------------ inventory
META_PROBE = r'''
import json, sys, torch
from transformers import AutoConfig, AutoModelForCausalLM
sys.path.insert(0, sys.argv[1])
from metacom_pm.need_aware.runtime import lora as LORA
out = {}
for label, path, cls in json.loads(sys.argv[2]):
    cfg = AutoConfig.from_pretrained(path, local_files_only=True)
    if cls == 'multimodal':
        from transformers import AutoModelForMultimodalLM as A
    else:
        A = AutoModelForCausalLM
    with torch.device('meta'):
        m = A.from_config(cfg)
    lin = {}
    for n, mod in m.named_modules():
        if isinstance(mod, torch.nn.Linear):
            lin.setdefault(n.split('.')[-1], 0); lin[n.split('.')[-1]] += 1
    sets = {}
    for name, suf in json.loads(sys.argv[3]).items():
        names = LORA.target_names(m, tuple(suf))
        layers = {n.split('.layers.')[1].split('.')[0] for n in names if '.layers.' in n}
        sets[name] = dict(modules=len(names), layers=len(layers),
                          params_r8=sum(8 * (m.get_submodule(n).in_features + m.get_submodule(n).out_features) for n in names))
    tc = getattr(cfg, 'text_config', cfg)
    out[label] = dict(architecture=type(m).__name__, parameters=sum(p.numel() for p in m.parameters()),
                      num_hidden_layers=tc.num_hidden_layers, linear_suffix_counts=lin, lora_sets=sets,
                      tie_word_embeddings=getattr(cfg, 'tie_word_embeddings', None))
print(json.dumps(out))
'''


def file_sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 23), b''):
            h.update(b)
    return h.hexdigest()


def cmd_inventory(a):
    t0 = time.monotonic()
    out = dict(protocol='naa-rl-b-inventory-v1', utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    head = git('rev-parse', 'HEAD')
    out['code'] = dict(head=head, branch=git('rev-parse', '--abbrev-ref', 'HEAD'),
                       dirty_tracked=bool(git('status', '--porcelain', '--untracked-files=no')),
                       plan_commit=a.plan_commit, plan_is_ancestor=subprocess.call(
                           ['git', 'merge-base', '--is-ancestor', a.plan_commit, head], cwd=ROOT) == 0,
                       historical_b_execution='d9da8c52d568cc025e6ffea37ddada3df28f0561',
                       diff_vs_historical_b_execution=git('diff', '--stat', 'd9da8c52', a.plan_commit, '--',
                                                          'project/src', 'project/scripts', 'project/tests').splitlines()[-1])
    q = ['nvidia-smi', '--query-gpu=index,name,memory.total,memory.used,utilization.gpu,driver_version', '--format=csv,noheader']
    out['gpu'] = dict(devices=subprocess.check_output(q, text=True).strip().splitlines(),
                      compute_apps=subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_memory',
                                                            '--format=csv,noheader'], text=True).strip().splitlines(),
                      lock=TRAIN_LOCK, lock_exists=os.path.exists(TRAIN_LOCK))
    out['disk'] = {p: dict(zip(('total_GB', 'used_GB', 'free_GB'), (round(x / 1e9, 1) for x in shutil.disk_usage(p))))
                   for p in ('/', '/opt/tokkio-data0')}
    out['cpu'] = dict(cores=os.cpu_count(), mem_GB=round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9, 1))
    models = {}
    inv = json.loads(Path(a.inventory).read_text())
    for label in ('Qwen35', 'G0e'):
        b = M.bind_inventory(M.MODELS[label], a.inventory)
        rec = next(x for x in inv['models'] if x['label'] == label)
        small = {}
        for f in rec['files']:
            p = Path(b.path) / f['name']
            if f['bytes'] < 200e6:
                small[f['name']] = dict(bytes_match=p.stat().st_size == f['bytes'], sha256_match=file_sha(p) == f['sha256'])
            else:
                small[f['name']] = dict(bytes_match=p.stat().st_size == f['bytes'], sha256='verified at run time (runner)')
        models[label] = dict(model_id=b.model_id, revision=b.revision, path=b.path, g_id=b.g_id,
                             chat_template_sha256=next((f['sha256'] for f in rec['files'] if 'chat_template' in f['name']), None),
                             files=small, turn_end_id=T.TURN_END[label], eos=b.decode()['eos_token_id'])
    rr = Path(a.reranker)
    models['reranker'] = dict(id=EV.RERANKER_ID, path=str(rr), files={p.name: dict(bytes=p.stat().st_size, sha256=file_sha(p))
                                                                      for p in sorted(rr.iterdir()) if p.is_file()})
    models['bge'] = dict(path=NA.BGE_PATH, exists=Path(NA.BGE_PATH).exists())
    out['models'] = models
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', PYTHONDONTWRITEBYTECODE='1')
    vers = subprocess.check_output([RUN_PY, '-c', 'import torch,transformers,tokenizers,safetensors,platform,json;'
                                    'print(json.dumps(dict(python=platform.python_version(),torch=torch.__version__,'
                                    'cuda=torch.version.cuda,transformers=transformers.__version__,'
                                    'tokenizers=tokenizers.__version__,safetensors=safetensors.__version__)))'],
                                   env=env, text=True)
    out['runtime_env'] = dict(python_executable=RUN_PY, **json.loads(vers))
    sets = dict(reader_plan=['q_proj', 'v_proj', 'in_proj_qkv'], attn_qkvo=['q_proj', 'k_proj', 'v_proj', 'o_proj'],
                selector_qv=['q_proj', 'v_proj'], all_linear=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj',
                                                               'down_proj'])
    spec = [('Qwen35', models['Qwen35']['path'], 'multimodal'), ('reranker', str(rr), 'causal')]
    probe = subprocess.run([RUN_PY, '-c', META_PROBE, str(ROOT / 'project/src'), json.dumps(spec), json.dumps(sets)],
                           env=env, text=True, capture_output=True)
    out['meta_device'] = json.loads(probe.stdout) if probe.returncode == 0 else dict(error=probe.stderr[-2000:])
    out['cpu_seconds'] = round(time.monotonic() - t0, 1)
    NA.jdump(Path(a.out) / 'INVENTORY.json', out)
    print(json.dumps(dict(code=out['code'], gpu=out['gpu']['devices'], disk=out['disk'],
                          meta={k: (v.get('lora_sets') if isinstance(v, dict) else v) for k, v in out['meta_device'].items()}),
                     indent=1)[:3000])


# ------------------------------------------------------------------ estimate (real ledgers only)
def ledger_rates():
    by = defaultdict(list)
    for name in ('w3', 'w40'):
        for line in open(LEDGERS[name]):
            e = json.loads(line)
            if e['event'] == 'ATTEMPT_RESULT':
                by[(name, e['model_label'], e['arm'])].append((e.get('generation_ns') or 0) / 1e9)
    summ = {f'{k[0]}|{k[1]}|{k[2]}': dict(n=len(v), p50=pct(v, .5), p95=pct(v, .95), max=round(max(v), 2))
            for k, v in sorted(by.items())}
    gpu = {}
    for name in ('w3', 'w40'):
        ev = [json.loads(l) for l in open(LEDGERS[name])]
        fin = [e for e in ev if e['event'] == 'RUN_SUMMARY'][-1]
        gen = sum((e.get('generation_ns') or 0) / 1e9 for e in ev if e['event'] == 'ATTEMPT_RESULT')
        loads = sum(1 for e in ev if e['event'] == 'LOAD_OK')
        gpu[name] = dict(gpu_seconds=round(fin['gpu_seconds'], 1), calls=fin['physical_calls'], generation_s=round(gen, 1),
                         loads=loads, overhead_per_load_s=round((fin['gpu_seconds'] - gen) / loads, 1))
    return summ, gpu


def measured_prefill():
    out = defaultdict(list)
    for line in open(LEDGERS['wp2']):
        e = json.loads(line)
        if e.get('event') == 'ATTEMPT_RESULT' and e.get('first_token_latency_ns') and e['input_tokens'] > 6000:
            out[e['model_label']].append(e['input_tokens'] / (e['first_token_latency_ns'] / 1e9))
    return {m: round(pct(v, .5)) for m, v in out.items()}


def rerank_cpu():
    r, toks = [], []
    for d in SUPPLY_CACHES:
        for p in (Path(d) / 'e0').glob('*.json'):
            x = json.loads(p.read_text())
            r.append(x['cpu_seconds']['rerank'] + x['cpu_seconds']['windows_dense']); toks.append(x['rerank_tokens'])
    return dict(tasks=len(r), seconds_p50=pct(r, .5), seconds_p95=pct(r, .95), tokens_p50=pct(toks, .5),
                tok_per_s=round(sum(toks) / sum(r)), threads='11-20 (W3 supply runs)')


def cmd_estimate(a):
    cfg = config()
    rates, gpu = ledger_rates()
    pre = measured_prefill()
    rc = rerank_cpu()
    over = max(v['overhead_per_load_s'] for v in gpu.values())

    def calls_s(model, arm, n, q):
        src, la = (ARM_ANALOGUE if model == 'Qwen35' else G0E_ANALOGUE)[arm]
        return n * rates[f'{src}|{model}|{la}'][q]

    d = cfg['data']['personamem_v2']; dg = cfg['diagnosis']
    n_diag, n_loc = d['diagnosis_n'], d['diagnosis_reference_pair_target']
    stages = {}
    # Experiment 1: N/O/B1/E0 on all, C/Cn on locatable (target 400), both models
    for model in ('Qwen35', 'G0e'):
        plan = sum(calls_s(model, x, n_diag, 'p50') for x in ('N', 'O', 'B1', 'E0')) + \
            sum(calls_s(model, x, n_loc, 'p50') for x in ('C', 'Cn'))
        worst = sum(calls_s(model, x, n_diag, 'p95') for x in ('N', 'O', 'B1', 'E0')) + \
            sum(calls_s(model, x, d['diagnosis_max_total_with_reference_supplement'] * n_loc // n_diag, 'p95')
                for x in ('C', 'Cn'))
        stages[f'T1_diag|{model}'] = dict(calls=4 * n_diag + 2 * n_loc, planned_s=round(plan + over),
                                          worst_s=round(worst * 1.1 + 2 * over))
    g = dg['matched_group_target_each'][1]
    for model in ('Qwen35', 'G0e'):
        n = 3 * g * 2
        stages[f'T1_matched_controls|{model}'] = dict(calls=n, planned_s=round(calls_s(model, 'X', n, 'p50')),
                                                      worst_s=round(calls_s(model, 'X', n, 'p95') * 1.1))
    sel = d['development_selection_n_min']
    stages['Dselect_A_E_B_D_C_F_R|Qwen35'] = dict(calls=7 * sel, planned_s=round(calls_s('Qwen35', 'E0', 7 * sel, 'p50') + 3 * over),
                                                 worst_s=round(calls_s('Qwen35', 'E0', 7 * sel, 'p95') * 1.1 + 7 * over),
                                                 note='each adapted reader = one more model load (merge)')
    f = d['formal_target']
    stages['formal_A_E_B_D|Qwen35'] = dict(calls=4 * f, planned_s=round(calls_s('Qwen35', 'E0', 4 * f, 'p50') + 3 * over),
                                          worst_s=round(calls_s('Qwen35', 'E0', 4 * f, 'p95') * 1.1 + 6 * over))
    stages['formal_secondary_C_F_R_min1000|Qwen35'] = dict(
        calls=3 * cfg['evaluation']['secondary_formal_subset_min'],
        planned_s=round(calls_s('Qwen35', 'E0', 3000, 'p50') + 2 * over), worst_s=round(calls_s('Qwen35', 'E0', 3000, 'p95') * 1.1 + 4 * over))
    # E0 candidates on CPU (frozen reranker): per task, measured
    cpu = {k: dict(tasks=n, hours_p50=round(n * rc['seconds_p50'] / 3600, 1), hours_p95=round(n * rc['seconds_p95'] / 3600, 1))
           for k, n in (('Ddiag', n_diag), ('Dselect', sel), ('formal', f),
                        ('fit_tasks_assumed_L1_plus_L2_anchors', cfg['data']['L1_target'] + 2 * cfg['data']['L2_group_target']))}
    # reader training: tokens x measured prefill (train ~= 4x forward incl. backward + checkpoint recompute)
    rd = cfg['reader']; dd = cfg['data']
    pos, neg = dd['total_positive_target'], dd['L2_group_target'] * dd['L2_anchors_per_group']
    train = {}
    for mean in (2500, 3500, 6500):
        tok_epoch = (pos + neg) * mean
        s = rd['epochs'] * tok_epoch / (pre['Qwen35'] / 4)
        plan = T.reader_plan(pos, rd['gradient_accumulation'], rd['epochs'], rd['warmup_ratio'])
        train[f'mean_seq_{mean}'] = dict(steps=plan['total_steps'], warmup_steps=plan['warmup_steps'],
                                         tokens_per_arm=int(rd['epochs'] * tok_epoch), seconds_per_arm=round(s),
                                         hours_per_arm=round(s / 3600, 1))
    out = dict(protocol='naa-rl-b-budget-estimate-v1', basis=dict(
        per_call='real ATTEMPT_RESULT generation_ns of the W3 (1,377 calls) and W4-0 (1,360 calls) ledgers by arm; '
                 'experiment arms mapped to the closest measured arm (ARM_ANALOGUE); G0e N/O have no measurement '
                 '-> its C rate (short inputs)', per_load_overhead_s=over, run_totals=gpu,
        prefill_tok_s=pre, rerank_cpu=rc,
        training='seconds = epochs x (positives + rejected forwards) x mean sequence / (WP2 Qwen35 prefill / 4); '
                 'mean sequence unknown until A data: three cases. Verified only by the approved 20-step smoke.'),
        per_arm_rates=rates, gpu_stages=stages, cpu_rerank_hours=cpu, reader_training=train,
        not_estimated=['S1/S2 training and candidate rescoring: no reranker training/GPU scoring measurement exists; '
                       'needs the 50-request representative measurement / smoke',
                       'RealPref, ESC-Eval, ES-MemEval, live latency: open-reply decode not measured for G0e; later stage',
                       'human review: not a GPU item'],
        status='ESTIMATE ONLY: not an approval request; the joint request uses measured 50-request quantiles')
    NA.jdump(Path(a.out) / 'BUDGET_ESTIMATE.json', out)
    print(json.dumps(dict(gpu_stages=stages, cpu_rerank_hours=cpu, reader_training=train), indent=1))


# ------------------------------------------------------------------ prepare-stores / supply / materialize
def cmd_prepare_stores(a):
    from metacom_pm.need_aware.agent.retrieval import BGEEncoder, EmbeddingCache
    from metacom_pm.need_aware.data.history import HistoryResolver
    from metacom_pm.need_aware.memory.writer import MemoryWriter, write_for_task
    t0 = time.monotonic()
    tasks = load_runtime(Path(a.tasks))
    cache = StoreCache(Path(a.out) / 'stores')
    resolver, writer = HistoryResolver(a.runtime_root), MemoryWriter()
    enc = BGEEncoder(NA.BGE_PATH, threads=a.threads)
    emb = EmbeddingCache(Path(a.out) / 'embeddings', RetrievalSpec().dense_model)
    rows = []
    for t in tasks:
        store = write_for_task(resolver, writer, t)
        cache.put(store); emb.get_or_build(store, store.units, enc)
        rows.append(dict(task_id=t.task_id, store_id=store.store_id))
    NA.jsonl(NA.store_map(a.out), rows)
    s = dict(tasks=len(tasks), tasks_sha256=NA.file_sha(a.tasks), writer=WRITER_VERSION, cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(Path(a.out) / 'PREPARE_SUMMARY.json', s); print(json.dumps(s))


def stores(store_root):
    smap = {json.loads(x)['task_id']: json.loads(x)['store_id'] for x in NA.store_map(store_root).read_text().splitlines()}
    return smap, StoreCache(Path(store_root) / 'stores')


def read_jsonl(path):
    return [json.loads(l) for l in open(path) if l.strip()] if path else []


def direct_ids(path):
    """A's Direct coordinates (diagnosis only): {task_id, source_ids} or the WP3 form {status: located_unique, spans}."""
    out = {}
    for r in read_jsonl(path):
        if 'source_ids' in r:
            out[r['task_id']] = r['source_ids']
        elif r.get('status') == 'located_unique':
            out[r['task_id']] = [x['source_id'] for x in r.get('spans') or r.get('verified_spans')]
    return out


INDEX_FIELDS = ('logical_id', 'task_id', 'task_mode', 'persona_group', 'arm', 'model_label', 'model_id', 'request_sha256',
                'status', 'duplicate_of', 'reason')


def runner_manifest(out, rows, labels, bindings, versions, max_new_tokens, a, scope, caps_extra=None):
    """naa-wp2-manifest-v1 exactly as naa_wp3 manifest builds it, so the W3 execution path (naa_agent.py infer ->
    export -> seal_wp2_export) runs it unchanged. Never an authorization; caps are proposals bound later."""
    from metacom_pm.need_aware.runtime.authorization import MANIFEST_PROTOCOL, manifest_sha256
    from metacom_pm.need_aware.runtime.budget import default_caps
    order = {x: i for i, x in enumerate(labels)}
    rows = sorted(rows, key=lambda r: order[r['model_label']])          # stable: file order inside a model
    dedupe = Q.deduplicate(rows)
    NA.jsonl(out / 'requests.private.jsonl', rows)
    NA.jsonl(out / 'requests.index.jsonl', [{k: r.get(k) for k in INDEX_FIELDS if r.get(k) is not None or k == 'request_sha256'}
                                            for r in rows])
    caps = default_caps(dedupe['physical_unique'], gpu_seconds=a.gpu_seconds, max_physical_calls=a.max_physical_calls,
                        per_model_gpu_seconds=a.per_model_gpu_seconds)
    caps.update(input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP, max_model_loads_per_model=2, teardown_seconds=10)
    caps.update(caps_extra or {})
    m = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, scope=scope, model_order=labels,
             bindings={x: {**bindings[x].__dict__, 'g_id': bindings[x].g_id, 'decode': bindings[x].decode(max_new_tokens)}
                       for x in labels},
             checkpoints={x: NA.checkpoint_headers(bindings[x]) for x in labels}, runtime=NA.runtime_pins(),
             versions=versions, caps=caps, counts=dedupe, order_rule='model order, then input file order',
             requests_file='requests.private.jsonl', requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
             requests=[{k: r.get(k) for k in ('logical_id', 'task_id', 'task_mode', 'persona_group', 'arm', 'model_label',
                                              'request_sha256', 'status', 'reason', 'duplicate_of')
                        if r.get(k) is not None or k == 'request_sha256'} for r in rows],
             executor_checkout_head=git('rev-parse', 'HEAD'))
    m['scope_sha256'] = digest({k: m[k] for k in ('requests_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', m)
    return manifest_sha256(m), dedupe


def cmd_materialize(a):
    """Private requests for the named arms; the preview manifest is never executable and binds no approval."""
    t0 = time.monotonic()
    tasks = load_runtime(Path(a.tasks))
    smap, cache = stores(a.store_root)
    direct = direct_ids(a.direct)                                                   # A diagnosis input (no gold)
    explicit = defaultdict(dict)
    for r in read_jsonl(a.explicit):
        explicit[r['task_id']][r['arm']] = r
    arms = [x.split(':', 1) for x in a.arms.split(',')]
    for exp, arm in arms:
        if not arm.startswith('X:'):
            RL.arm_id(exp, arm)
    labels = a.models.split(',')
    count = deploy_counter()
    natives = {x: M.NativeTokenizer(M.MODELS[x]) for x in labels}
    bindings = {x: M.bind_inventory(M.MODELS[x], a.inventory) for x in labels}
    qenc = NA.QueryEncoder(NA.BGE_PATH) if any(x in ('B1', 'R') for _, x in arms) else None
    versions = dict(rl=RL.RL_VERSION, writer=WRITER_VERSION, reader=R.READER_VERSION, supply=EV.SUPPLY_VERSION,
                    protocol=a.protocol, request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION, reranker=EV.RERANKER_ID)
    if a.pack_rule != 'wp3_estimator':           # the historical WP3 identity keeps its exact historical versions
        versions['pack'] = RL.PACK_VERSION[a.pack_rule]
    rows, sel = [], []
    if any(e == 'screen' for e, _ in arms):
        if not a.forbidden_owners:
            raise SystemExit('screen arms need --forbidden-owners (fit candidates only)')
        forbidden = set(Path(a.forbidden_owners).read_text().split())
        bad = [t.task_id for t in tasks if t.persona_group in forbidden]
        if bad:
            raise SystemExit(f'{len(bad)} screen tasks belong to reserved owners, e.g. {bad[:3]}')
    for t in tasks:
        if t.task_id not in smap:
            sel.append(dict(task_id=t.task_id, status='no_store')); continue
        store = cache.get(smap[t.task_id])
        sp = Path(a.supply_out) / 'e0' / f'{t.task_id}.json' if a.supply_out else None
        rec = json.loads(sp.read_text()) if sp and sp.exists() else None
        dense_all = qv = None
        if qenc:
            qv = qenc(query_text(t))
            dense_all = OwnerIndex(store, RetrievalSpec(backend='dense', unit_filter='all'),
                                   unit_vectors=NA.load_vectors(a.store_root, store))
        for exp, arm in arms:
            reader = RL.METHOD_ARMS[arm][1] if exp == 'method' else 'G0'
            if reader != 'G0':
                sel.append(dict(task_id=t.task_id, arm=f'{exp}:{arm}', status='needs_adapter', reader=reader)); continue
            try:
                ex = explicit[t.task_id].get(arm) if arm.startswith('X:') else None
                b = RL.provide(exp, arm, t, store, count_tokens=count, supply_record=rec, dense_all=dense_all,
                               query_vector=qv, direct_ids=direct.get(t.task_id) if arm in ('C', 'Cn') and exp in ('diag', 'screen') else None,
                               explicit=ex, pack_rule=a.pack_rule)
            except RL.NotEvaluable as exc:
                sel.append(dict(task_id=t.task_id, arm=f'{exp}:{arm}', status='not_evaluable', reason=str(exc)))
                for label in labels:
                    rows.append(Q.not_evaluable(t, f'{exp}:{arm}', bindings[label], str(exc), versions))
                continue
            sel.append(dict(task_id=t.task_id, arm=b.arm_id, status='ready', bundle_id=b.identity(),
                            evidence_tokens=b.packed.tokens if b.packed else 0, units=len(b.delivered_ids()),
                            pack_rule=a.pack_rule, native_checks=b.extra.get('native_checks')))
            msgs = RL.render(t, store, b, a.protocol)
            for label in labels:
                spec = bindings[label]
                decode = spec.decode(RL.SP.MAX_NEW_TOKENS)
                ids = natives[label].chat_ids(msgs)
                tr = RL.trace(b, reader_id='G0', protocol=a.protocol)
                rows.append(Q.make(t, b.arm_id, spec, msgs, ids, decode, tr, M.capacity(ids, decode), versions))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    NA.jsonl(out / 'selection.private.jsonl', sel)
    NA.jsonl(out / 'requests.private.jsonl', rows)
    dedupe = Q.deduplicate(rows) if rows else {}
    toks = defaultdict(list)
    for r in rows:
        if 'input_ids' in r:
            toks[f"{r['model_label']}|{r['arm']}"].append(len(r['input_ids']))
    preview = dict(protocol=PREVIEW_PROTOCOL, executable=False, authorized=False,
                   scope='resource learning request preview (B); binds no approval',
                   executor_checkout_head=git('rev-parse', 'HEAD'), tasks_sha256=NA.file_sha(a.tasks),
                   direct_sha256=NA.file_sha(a.direct) if a.direct else None,
                   explicit_sha256=NA.file_sha(a.explicit) if a.explicit else None, arms=[f'{e}:{x}' for e, x in arms],
                   models=labels, bindings={x: dict(g_id=bindings[x].g_id, revision=bindings[x].revision) for x in labels},
                   versions=versions, counts=dedupe, requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
                   status=dict(Counter(f"{r['model_label']}|{r['arm']}|{r['status']}" for r in rows)),
                   input_tokens={k: dict(p50=pct(v, .5), p95=pct(v, .95), max=max(v)) for k, v in sorted(toks.items())},
                   cpu_seconds=round(time.monotonic() - t0, 1))
    if a.gpu_seconds:
        preview['runner_manifest_sha256'], _ = runner_manifest(out, rows, labels, bindings, versions, RL.SP.MAX_NEW_TOKENS, a,
                                                               'NAA resource learning: ' + ','.join(preview['arms']))
    NA.jdump(out / 'RUN_MANIFEST.preview.json', preview)
    print(json.dumps({k: preview[k] for k in ('counts', 'status', 'input_tokens', 'cpu_seconds')}, indent=1))


# ------------------------------------------------------------------ self-distillation targets (researcher item 3)
class _Slot:
    """Minimal task identity for message-only rows (e.g. ESConv L3): the request layer needs id / mode / owner."""
    def __init__(self, task_id, owner):
        self.task_id, self.task_mode, self.persona_group = task_id, 'generation', owner


def cmd_materialize_targets(a):
    """G0 (= base Qwen35) natural replies under CLEAN Direct evidence for fit-only rows (L1: training task + A's
    training-side Direct ids; L3: A's messages as given). A checks answer/source before any becomes a target.
    Requests use the natural protocol (no MCQ instruction); greedy decode; length stops are kept and reported."""
    t0 = time.monotonic()
    rows = read_jsonl(a.targets)
    forbidden = set(Path(a.forbidden_owners).read_text().split())
    smap, cache = stores(a.store_root) if a.store_root else ({}, None)
    by_task = {t.task_id: t for t in load_runtime(Path(a.tasks))} if a.tasks else {}
    count = deploy_counter()
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    native = M.NativeTokenizer(spec)
    decode = spec.decode(a.max_new_tokens)
    versions = dict(rl=RL.RL_VERSION, writer=WRITER_VERSION, reader=R.READER_VERSION, protocol=RL.NATURAL,
                    purpose='self-distillation target candidates (fit only)', request=Q.REQUEST_VERSION,
                    binding=M.BINDING_VERSION, max_new_tokens=a.max_new_tokens)
    out_rows, seen, how = [], set(), Counter()
    for r in rows:
        if r.get('split') != 'fit' or r['owner_id'] in forbidden:
            raise SystemExit(r['target_id'] + ': target generation is fit-only and never for a reserved owner')
        if r['target_id'] in seen:
            raise SystemExit('duplicate target_id ' + r['target_id'])
        seen.add(r['target_id'])
        if r.get('task_id'):
            t, store = by_task[r['task_id']], cache.get(smap[r['task_id']])
            if t.persona_group != r['owner_id']:
                raise SystemExit(r['target_id'] + ': owner differs from the task owner')
            b = RL.provide('diag', 'X:direct_clean', t, store, count_tokens=count,
                           explicit=dict(material_id=r['target_id'], task_id=t.task_id, source_ids=r['source_ids']))
            msgs = RL.render(t, store, b, RL.NATURAL)
            slot = _Slot(r['target_id'], r['owner_id'])
            tr = dict(RL.trace(b, reader_id='G0', protocol=RL.NATURAL), task_id=t.task_id, source_type=r['source_type'])
            how['direct_clean_rendered'] += 1
        else:
            msgs, slot = r['messages'], _Slot(r['target_id'], r['owner_id'])
            if not msgs or msgs[-1]['role'] != 'user' or any('Final Answer:' in m['content'] for m in msgs):
                raise SystemExit(r['target_id'] + ': messages must end with the user turn and carry no MCQ instruction')
            tr = dict(version=RL.RL_VERSION, arm_id='fit:target', reader_id='G0', protocol=RL.NATURAL, as_given=True,
                      source_type=r['source_type'])
            how['as_given'] += 1
        ids = native.chat_ids(msgs)
        out_rows.append(Q.make(slot, 'fit:target', spec, msgs, ids, decode, tr, M.capacity(ids, decode), versions))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    toks = [len(r['input_ids']) for r in out_rows]
    if a.gpu_seconds:
        msha, dedupe = runner_manifest(out, out_rows, ['Qwen35'], {'Qwen35': spec}, versions, a.max_new_tokens, a,
                                       'NAA resource learning: G0 self-distillation target candidates (fit only)')
    else:
        NA.jsonl(out / 'requests.private.jsonl', out_rows); msha, dedupe = None, Q.deduplicate(out_rows)
    s = dict(protocol='naa-rl-target-requests-v1', targets_sha256=NA.file_sha(a.targets), render=dict(how), counts=dedupe,
             by_source_type=dict(Counter(r['trace']['source_type'] for r in out_rows)),
             input_tokens=dict(p50=pct(toks, .5), p95=pct(toks, .95), max=max(toks) if toks else None),
             max_new_tokens=a.max_new_tokens, runner_manifest_sha256=msha, cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'TARGET_REQUESTS_SUMMARY.json', s); print(json.dumps(s, indent=1))


# ------------------------------------------------------------------ NAA v2.1 behaviour revision (PR #69 fc76a0ee) s4.2
REVISION_CONFIG = PLAN_V21 / 'behavior_learning_revision/EXPERIMENT_CONFIG_BEHAVIOR.json'
GUIDANCE_PROTOCOL = 'naa-v21-guidance-requests-v1'
GUIDANCE_SEGMENT_CAP = 512            # s4.2 recommended native-token ceiling of the H2 guidance segment (over -> N/A, never cut)
PREFLIGHT_PROTOCOL = 'naa-v21-preflight-requests-v1'
PREFLIGHT_MAX_NEW = 64                # A's short behaviour / state output cap (B_INTERFACE short_behavior_and_state_output_cap)
H3_REQUESTS_PROTOCOL = 'naa-v21-guidance-h3-requests-v1'
SEMVER_ROOT = Path('/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/semver')


def a_sha(v):
    """A's canonical JSON digest (v21_pilot_assets.sha)."""
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def teacher_shares_native_ids(spec):
    """H3 input ids == H2 Qwen35 ids only if the teacher snapshot carries byte-identical tokenizer + chat template files."""
    rec = json.loads((SEMVER_ROOT / 'models/FETCH_RECEIPT_SUBSTITUTE.json').read_text())
    same = {f: file_sha(Path(spec.path) / f) == file_sha(Path(rec['snapshot']) / f)
            for f in ('tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja')}
    return all(same.values()), dict(teacher_repo=rec.get('repo'), teacher_commit=rec['commit'], same_files=same)


def cmd_materialize_guidance(a):
    """A's frozen fit-side guidance views -> Qwen35 H0/H1/H2 natural requests (W3 runner manifest) + optional H3 requests for the
    existing 27B + the normal student inputs (R0/R1) each later fit row must be rebuilt from. No model call, no score."""
    from metacom_pm.need_aware.agent import guidance as GD
    t0 = time.monotonic()
    views = read_jsonl(a.views)
    if a.expect_views is not None and len(views) != a.expect_views:
        raise SystemExit(f'{len(views)} views, expected {a.expect_views}')
    if len({v['view_id'] for v in views}) != len(views):
        raise SystemExit('duplicate view_id')
    conds = tuple(a.conditions.split(','))
    if 'H0' not in conds or not set(conds) <= {'H0', 'H1', 'H2'} or len(set(conds)) != len(conds):
        raise SystemExit('--conditions: H0 plus any of H1,H2 (fixed per run, e.g. expansion H0,H2)')
    h3_views = set(Path(a.h3_views).read_text().split()) if a.h3_views else None
    if h3_views is not None and (not a.h3 or 'H2' not in conds or not h3_views <= {v['view_id'] for v in views}):
        raise SystemExit('--h3-views needs --h3, condition H2 and view ids of this file (fixed before any generation)')
    forbidden = set(Path(a.forbidden_owners).read_text().split())
    forbidden_fam = set(Path(a.forbidden_families).read_text().split()) if a.forbidden_families else set()
    bad = [v['view_id'] for v in views if v.get('split') != 'fit' or v['owner_id'] in forbidden or v['source_family'] in forbidden_fam]
    if bad:
        raise SystemExit(f'{len(bad)} views are not fit-only legal (split / reserved owner / reserved family), e.g. {bad[:3]}')
    count = deploy_counter()
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    native = M.NativeTokenizer(spec)
    decode = spec.decode(a.max_new_tokens)
    shared, teacher = teacher_shares_native_ids(spec) if a.h3 else (None, None)
    if a.h3 and not shared:
        raise SystemExit('teacher tokenizer / chat template differ from Qwen35: H3 needs its own native count')
    versions = dict(rl=RL.RL_VERSION, reader=R.READER_VERSION, meta=R.META_VERSION, rstar=R.RSTAR_VERSION,
                    guidance=R.GUIDANCE_VERSION, render=GD.GUIDANCE_RENDER_VERSION, protocol=GUIDANCE_PROTOCOL,
                    purpose='offline guidance candidate generation, fit only (PR #69 s4.2); never a student input',
                    request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION, max_new_tokens=a.max_new_tokens,
                    revision_config_sha256=file_sha(REVISION_CONFIG), views_sha256=NA.file_sha(a.views))
    if conds != ('H0', 'H1', 'H2'):          # the GUIDANCE48 identity (all three) stays byte-identical; subsets are recorded
        versions['conditions'] = list(conds)
    if h3_views is not None:
        versions['h3_views_sha256'] = NA.file_sha(a.h3_views)
    rows, normals, h3, audit = [], [], [], []
    for v in views:
        slot = _Slot(v['view_id'], v['owner_id'])
        seg = GD.segments(v)                                            # validates records / notes / guidance
        ev = {k: count(seg[k]) for k in ('raw', 'meta')}
        g_tok = native.count('\n\n' + seg['guidance'])
        n_tok = native.count(seg['notes']) if seg['notes'] else 0
        msgs, reason = {}, {}
        for cond in conds:
            if max(ev.values()) > RL.BUDGET:
                reason[cond] = f'evidence {max(ev.values())} > {RL.BUDGET} on the common pack (never truncated)'
            elif cond == 'H2' and g_tok > GUIDANCE_SEGMENT_CAP:
                reason[cond] = f'H2 N/A: guidance segment {g_tok} > {GUIDANCE_SEGMENT_CAP} native tokens (pre-registered, never cut)'
            else:
                try:
                    msgs[cond] = GD.condition_messages(v, cond)
                except GD.NotApplicable as exc:
                    reason[cond] = str(exc)
        if 'H0' in msgs:
            GD.assert_nested(v, msgs)
        r0 = GD.normal_messages(v, 'raw')
        h0_sha = digest(msgs['H0']) if 'H0' in msgs else None
        for cond in conds:
            if cond not in msgs:
                rows.append(Q.not_evaluable(slot, f'guide:{cond}', spec, reason[cond], versions)); continue
            ids = native.chat_ids(msgs[cond])
            tr = dict(version=GD.GUIDANCE_RENDER_VERSION, view_id=v['view_id'], group_id=v['group_id'], condition=cond,
                      source_kind=v['source_kind'], source_family=v['source_family'], offline_guidance=cond != 'H0',
                      student_input=cond == 'H0', normal_messages_sha256=h0_sha, evidence_tokens=ev,
                      notes_tokens=n_tok if cond != 'H0' and v['state_notes'] else 0, guidance_tokens=g_tok if cond == 'H2' else 0,
                      r1_equals_r0=seg['r1_equals_r0'], delivered_ids=[r['source_id'] for r in v['records']])
            rows.append(Q.make(slot, f'guide:{cond}', spec, msgs[cond], ids, decode, tr, M.capacity(ids, decode), versions))
        h2 = next((r for r in rows if r['logical_id'] == Q.logical_id(v['view_id'], 'guide:H2', spec.label)), None)
        if a.h3 and h2 and h2['status'] == 'ready' and (h3_views is None or v['view_id'] in h3_views):
            d3 = dict(max_new_tokens=a.max_new_tokens, greedy=True, enable_thinking=False)
            h3.append(dict(protocol=H3_REQUESTS_PROTOCOL, logical_id=f"{v['view_id']}|guide:H3|Teacher27B", view_id=v['view_id'],
                           group_id=v['group_id'], source_kind=v['source_kind'], messages=h2['messages'],
                           messages_sha256=digest(h2['messages']), h2_request_sha256=h2['request_sha256'],
                           native_input_tokens=len(h2['input_ids']), decode=d3, teacher=teacher,
                           request_sha256='naa-h3:' + digest(dict(protocol=H3_REQUESTS_PROTOCOL, messages=h2['messages'], decode=d3,
                                                                    teacher=teacher['teacher_commit']))))
        normals.append(dict(view_id=v['view_id'], group_id=v['group_id'], owner_id=v['owner_id'], source_family=v['source_family'],
                            source_kind=v['source_kind'], R1_messages=GD.normal_messages(v, 'meta'), R0_messages=r0,
                            R1_messages_sha256=digest(GD.normal_messages(v, 'meta')), R0_messages_sha256=digest(r0),
                            r1_equals_r0=seg['r1_equals_r0'], metadata_coverage=seg['metadata_coverage']))
        audit.append(dict(view_id=v['view_id'], source_kind=v['source_kind'], evidence_tokens=ev, notes_tokens=n_tok,
                          guidance_tokens=g_tok, r1_equals_r0=seg['r1_equals_r0'], na={c: reason[c] for c in reason}))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    if a.gpu_seconds:
        # natural 384-token replies: a length stop is an observed outcome, not a technical failure (naa_system precedent:
        # smoke_max_length_stops=16 of 16); empty / invalid outputs still fail the smoke
        msha, dedupe = runner_manifest(out, rows, ['Qwen35'], {'Qwen35': spec}, versions, a.max_new_tokens, a,
                                       'NAA v2.1 GUIDANCE: G0 Qwen35 H0/H1/H2 natural replies on A frozen fit-side views',
                                       caps_extra=dict(smoke_max_length_stops=16))
    else:
        NA.jsonl(out / 'requests.private.jsonl', rows); msha, dedupe = None, Q.deduplicate(rows)
    NA.jsonl(out / 'NORMAL_INPUTS.private.jsonl', normals)
    NA.jsonl(out / 'GUIDANCE_AUDIT.private.jsonl', audit)
    if a.h3:
        NA.jsonl(out / 'h3/H3_REQUESTS.private.jsonl', h3)
    toks = defaultdict(list)
    for r in rows:
        if r['status'] == 'ready':
            toks[r['arm']].append(len(r['input_ids']))
    dist = lambda xs: dict(n=len(xs), p50=pct(xs, .5), p95=pct(xs, .95), max=max(xs)) if xs else dict(n=0)
    s = dict(protocol=GUIDANCE_PROTOCOL, executor_checkout_head=git('rev-parse', 'HEAD'), views=len(views),
             views_sha256=NA.file_sha(a.views), revision_config_sha256=versions['revision_config_sha256'],
             by_source_kind=dict(Counter(v['source_kind'] for v in views)), groups=len({v['group_id'] for v in views}),
             status=dict(Counter(f"{r['arm']}|{r['status']}" for r in rows)), counts=dedupe,
             na_reasons=dict(Counter(r['reason'].split(':')[0] for r in rows if r['status'] == 'not_evaluable')),
             qwen35_input_tokens={k: dist(v) for k, v in sorted(toks.items())},
             evidence_tokens_meta=dist([x['evidence_tokens']['meta'] for x in audit]),
             guidance_segment_tokens=dist([x['guidance_tokens'] for x in audit]),
             notes_tokens=dist([x['notes_tokens'] for x in audit if x['notes_tokens']]),
             r1_equals_r0=sum(x['r1_equals_r0'] for x in audit), max_new_tokens=a.max_new_tokens,
             h3=dict(requests=len(h3), teacher=teacher, input_tokens=dist([r['native_input_tokens'] for r in h3]),
                     requests_sha256=NA.file_sha(out / 'h3/H3_REQUESTS.private.jsonl')) if a.h3 else None,
             normal_inputs_sha256=NA.file_sha(out / 'NORMAL_INPUTS.private.jsonl'), runner_manifest_sha256=msha,
             requests_sha256=NA.file_sha(out / 'requests.private.jsonl'), cpu_seconds=round(time.monotonic() - t0, 1),
             statements=['H1/H2/H3 are offline diagnostic inputs: never student inputs, never training rows, never deployable',
                         'no model call; no score; no gold read'])
    NA.jdump(out / 'GUIDANCE_REQUESTS_SUMMARY.json', s); print(json.dumps({k: s[k] for k in ('status', 'counts', 'qwen35_input_tokens')}, indent=1))


def cmd_materialize_preflight(a):
    """A's frozen Cdev preflight40 G0 calls (as_given MATERIALS, CALL_INDEX preflight=true, reader G0) + a no-memory control per
    raw behaviour material (same system / request / options; the records turn replaced by the reader's empty block).
    Reads only runtime MATERIALS / CALL_INDEX / SUBSETS (never Cdev gold)."""
    t0 = time.monotonic()
    calls = [c for c in read_jsonl(a.call_index) if c['preflight'] and c['reader'] == 'G0']
    subsets = json.loads(Path(a.subsets).read_text())
    groups = {c['material_id'].split(':')[0] for c in calls}
    if groups != set(subsets['preflight40']) or len(groups) != 40:
        raise SystemExit('preflight calls are not exactly A frozen preflight40')
    need = {c['material_id'] for c in calls}
    mats = {}
    for m in read_jsonl(a.materials):
        if m['material_id'] in need:
            mats[m['material_id']] = m
    if set(mats) != need:
        raise SystemExit('missing preflight materials')
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    native = M.NativeTokenizer(spec)
    decode = spec.decode(PREFLIGHT_MAX_NEW)
    versions = dict(protocol=PREFLIGHT_PROTOCOL, purpose='Cdev preflight40 G0 + no-memory control (ceiling / memory dependence)',
                    request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION, reader=R.READER_VERSION, max_new_tokens=PREFLIGHT_MAX_NEW,
                    revision_config_sha256=file_sha(REVISION_CONFIG), materials_sha256=NA.file_sha(a.materials),
                    call_index_sha256=NA.file_sha(a.call_index), subsets_sha256=NA.file_sha(a.subsets))
    rows = []
    for c in calls:
        m = mats[c['material_id']]
        if m['split'] != 'Cdev' or m['formal'] or m['max_new_tokens'] != PREFLIGHT_MAX_NEW or a_sha(m['messages']) != m['messages_sha256']:
            raise SystemExit(m['material_id'] + ': material identity / split / cap')
        slot = _Slot(m['task_id'], m['source_family'])
        tr = dict(version=PREFLIGHT_PROTOCOL, a_logical_id=c['logical_id'], material_id=m['material_id'], group_id=m['group_id'],
                  view=m['view'], mode=m['mode'], as_given=True, a_messages_sha256=m['messages_sha256'], diagnostic_only=m['view'] == 'rstar')
        ids = native.chat_ids(m['messages'])
        rows.append(Q.make(slot, f"pf:{m['view']}-{m['mode']}", spec, m['messages'], ids, decode, tr, M.capacity(ids, decode), versions))
    for c in calls:                                   # no-memory control: raw behaviour anchors only
        m = mats[c['material_id']]
        if (m['view'], m['mode']) != ('raw', 'behavior'):
            continue
        msgs = m['messages']
        if len(msgs) != 3 or msgs[1]['role'] != 'user' or not msgs[1]['content'].startswith(R.RAW_HEADER):
            raise SystemExit(m['material_id'] + ': unexpected layout for the no-memory control')
        nomem = [dict(msgs[0]), dict(role='user', content=R.EMPTY_BLOCK), dict(msgs[2])]
        slot = _Slot(m['task_id'], m['source_family'])
        tr = dict(version=PREFLIGHT_PROTOCOL, a_logical_id=None, material_id=m['material_id'], group_id=m['group_id'], view='nomem',
                  mode='behavior', derived_from=m['messages_sha256'], change='records turn -> reader EMPTY_BLOCK; system/request/options identical')
        ids = native.chat_ids(nomem)
        rows.append(Q.make(slot, 'pf:nomem-behavior', spec, nomem, ids, decode, tr, M.capacity(ids, decode), versions))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    if a.gpu_seconds:
        msha, dedupe = runner_manifest(out, rows, ['Qwen35'], {'Qwen35': spec}, versions, PREFLIGHT_MAX_NEW, a,
                                       'NAA v2.1 GUIDANCE: Cdev preflight40 G0 + no-memory control (short answers)')
    else:
        NA.jsonl(out / 'requests.private.jsonl', rows); msha, dedupe = None, Q.deduplicate(rows)
    toks = defaultdict(list)
    for r in rows:
        toks[r['arm']].append(len(r['input_ids']))
    s = dict(protocol=PREFLIGHT_PROTOCOL, executor_checkout_head=git('rev-parse', 'HEAD'), groups=len(groups),
             by_axis=dict(Counter(g.split('-')[2] for g in groups)), status=dict(Counter(f"{r['arm']}|{r['status']}" for r in rows)),
             counts=dedupe, input_tokens={k: dict(n=len(v), p50=pct(v, .5), max=max(v)) for k, v in sorted(toks.items())},
             max_new_tokens=PREFLIGHT_MAX_NEW, runner_manifest_sha256=msha, requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
             versions=versions, cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'PREFLIGHT_REQUESTS_SUMMARY.json', s); print(json.dumps({k: s[k] for k in ('status', 'counts', 'input_tokens')}, indent=1))


# ------------------------------------------------------------------ NAA v2.1 G1 mixed supervision + G0/G1 dev (PR #69 s5-s7)
FIT_V21_PROTOCOL = 'naa-v21-fit-compile-v1'
DEV_NATURAL_PROTOCOL = 'naa-v21-dev-natural-requests-v1'
ATOM_LABEL = dict(A='Ignore', B='Bound', C='Control')     # MemCalib u_star -> the unchanged source use level
SUPPORT_MAX_FRACTION = .2                                  # revision main_fit.max_generic_fraction, counted per row


def admitted(row, plan_only=False):
    """Only an explicit A admission enters a trainable fit: train_admitted true plus a recorded human judgement or an explicit
    admission basis (e.g. a researcher decision on unchanged source labels). AI pre-review alone never admits."""
    return plan_only or (row.get('train_admitted') is True and bool(row.get('human_judgement') or row.get('admission_basis')))


def load_sealed_outputs(roots):
    """request_sha256 -> {output, finish_reason} from B's sealed GUIDANCE parts (Qwen35 exports, 27B H3 outputs)."""
    got = {}
    for root in map(Path, roots):
        for p in sorted(root.glob('*/export/predictions.*.jsonl')):
            for r in read_jsonl(p):
                if r.get('status') == 'completed':
                    got[r['request_sha256']] = dict(output=r['output'], finish_reason=r['finish_reason'])
        for p in sorted(root.glob('*/run/H3_OUTPUTS.private.jsonl')):
            for r in read_jsonl(p):
                if r.get('status') == 'ok':
                    got[r['request_sha256']] = dict(output=r['output'], finish_reason='length' if r['finish'] == 'length' else 'stop')
    return got


def sealed_text(out, sealed):
    """A candidate reply must be the exact sealed output of its request (never edited, cut or continued) and not length-stopped."""
    text = out['output']
    if hashlib.sha256(text.encode()).hexdigest() != out['output_sha256']:
        raise T.ContractError(out['example_id'] + ': output text differs from its sha')
    got = sealed.get(out['request_sha256'])
    if got is None or got['output'] != text:
        raise T.ContractError(out['example_id'] + ': not the sealed output of its request')
    if got['finish_reason'] == 'length' or out.get('finish_reason') == 'length':
        raise T.ContractError(out['example_id'] + ': length-stopped outputs never enter a fit')
    return text


def compile_fit_v21(*, positives, negatives, auxiliary, support, views, normals, sealed, plan_only=False):
    """Pure: A's candidates -> reader fit rows (existing naa-rl-train-fit-v1 shape + mode). Student input = B NORMAL_INPUTS R1
    (never H1/H2/H3, R*, rubric or answer); natural targets = exact sealed outputs; negatives = actual normal H0 outputs, used
    only when A admitted that negative too (G1 forwards them at weight 0, so a later G2 can share fit/order); atom labels =
    unchanged source labels; support = existing human replies as given. plan_only counts every candidate and is never trainable."""
    rows, held = [], Counter()
    neg = {n['view_id']: n for n in negatives}
    for c in positives:
        if c.get('split') != 'fit' or c.get('mode') != 'natural':
            raise T.ContractError(c['view_id'] + ': natural candidates are fit-side natural rows')
        if not admitted(c, plan_only):
            held['natural_not_admitted'] += 1; continue
        v, n = views[c['view_id']], normals.get(c['view_id'])
        if n is None or c['student_R1_messages'] != n['R1_messages'] or digest(n['R1_messages']) != c['student_R1_messages_sha256']:
            raise T.ContractError(c['view_id'] + ': student input is not B NORMAL_INPUTS R1')
        rejected, pair = [], False
        r = c.get('rejected')
        if c.get('proposed_pair_mask') and r:
            ng = neg.get(c['view_id'])
            if r['arm'] != 'H0':
                raise T.ContractError(c['view_id'] + ': a negative is the actual normal (H0) output only')
            if not (plan_only or (ng and admitted(ng) and ng['rejected']['output_sha256'] == r['output_sha256'])):
                held['pair_negative_not_admitted'] += 1
            else:
                try:
                    rejected, pair = [sealed_text(r, sealed)], True
                except T.ContractError:
                    if (sealed.get(r['request_sha256']) or {}).get('finish_reason') != 'length':
                        raise
                    held['pair_negative_length_stopped'] += 1
        rows.append(dict(example_id=f"v21:{c['view_id']}", group_id=c['group_id'], owner_id=v['owner_id'],
                         source_family=c['source_family'], split='fit', mode='natural', messages=c['student_R1_messages'],
                         chosen=sealed_text(c['chosen'], sealed), rejected=rejected, pair_mask=pair, source_type='L1',
                         source_ids=[x['source_id'] for x in v['records']],
                         provenance=dict(view_id=c['view_id'], source_category=c['source_category'], chosen_arm=c['chosen']['arm'],
                                         chosen_request_sha256=c['chosen']['request_sha256'], chosen_output_sha256=c['chosen']['output_sha256'],
                                         rejected_request_sha256=r['request_sha256'] if pair else None,
                                         adequate_clarification=c.get('adequate_clarification'), selection_rule=c.get('selection_rule'),
                                         student_input='B NORMAL_INPUTS R1', planning_only=plan_only),
                         verification=dict(human_status=c.get('human_status'), human_judgement=c.get('human_judgement'),
                                           admission_basis=c.get('admission_basis'), ai_prereview='A GUIDANCE_RESULTS')))
    by_group = defaultdict(list)
    for r in rows:
        by_group[r['group_id']].append(r)
    for g, rs in by_group.items():     # L2 only for a real two-anchor group whose two sides both carry an admitted actual negative
        if len(rs) == 2 and len({x['provenance']['view_id'] for x in rs}) == 2 and all(x['pair_mask'] for x in rs):
            for x in rs:
                x['source_type'] = 'L2'
    for x in auxiliary:
        if x.get('mode') != 'atom_label' or x.get('natural_target') or x.get('rejected') or x.get('pair_mask'):
            raise T.ContractError(x['view_id'] + ': auxiliary rows are unpaired atom labels')
        if not admitted(x, plan_only):
            held['atom_label_not_admitted'] += 1; continue
        atom = x['original_atom']
        if x['chosen'] != ATOM_LABEL.get(atom['u_star']):
            raise T.ContractError(x['view_id'] + ': label differs from the unchanged source label')
        v = views[x['view_id']]
        rows.append(dict(example_id=f"v21aux:{x['view_id']}:{atom['atom_id']}", group_id=f"aux:{x['view_id']}:{atom['atom_id']}",
                         owner_id=v['owner_id'], source_family=x['source_family'], split='fit', mode='atom_label',
                         messages=x['messages'], chosen=x['chosen'], rejected=[], pair_mask=False, source_type='L1', source_ids=[],
                         provenance=dict(view_id=x['view_id'], atom_id=atom['atom_id'], original_row_sha256=x['original_row_sha256'],
                                         objective=x.get('objective'), planning_only=plan_only),
                         verification=dict(human_status=x.get('human_status'), human_judgement=x.get('human_judgement'),
                                           admission_basis=x.get('admission_basis'), labels_unchanged=x.get('labels_unchanged'))))
    for x in support:
        if x.get('source_type') != 'L3' or x.get('split') != 'fit' or x.get('pair_mask') or x.get('rejected'):
            raise T.ContractError(x['example_id'] + ': support rows are existing unpaired fit L3 human replies (messages as given)')
        rows.append(dict(example_id=f"v21sup:{x['example_id']}", group_id=f"sup:{x['example_id']}", owner_id=x['owner_id'],
                         source_family=x['source_family'], split='fit', mode='support', messages=x['messages'], chosen=x['chosen'],
                         rejected=[], pair_mask=False, source_type='L3', source_ids=x.get('source_ids') or [],
                         provenance=dict(prior_example_id=x['example_id'], prior_row_sha256=digest(x), planning_only=plan_only),
                         verification=dict(x.get('verification') or {}, admission_basis=x.get('admission_basis'))))
    sup = sum(r['mode'] == 'support' for r in rows)
    if rows and sup / len(rows) > SUPPORT_MAX_FRACTION:
        raise T.ContractError(f'support/protection rows {sup}/{len(rows)} exceed {SUPPORT_MAX_FRACTION:.0%}')
    return rows, dict(held)


def fit_composition(rows, enc, cfg):
    """Pure: the trainer's actual step plan (reader_epochs order, accumulation) with each step's supervision by mode. SFT is
    normalised by the step's target tokens, so a mode's share of the SFT signal is its share of those tokens."""
    acc, steps = cfg['gradient_accumulation'], []
    for ep, order in enumerate(T.reader_epochs(rows, cfg['seed'], cfg['epochs'])):
        for g in range(0, len(order), acc):
            grp = order[g:g + acc]
            n, tgt = Counter(r['mode'] for r in grp), Counter()
            for r in grp:
                tgt[r['mode']] += enc[r['example_id']]['chosen'].target_tokens
            den = sum(tgt.values())
            steps.append(dict(step=len(steps) + 1, epoch=ep, rows=len(grp), rows_by_mode=dict(n), target_tokens_by_mode=dict(tgt),
                              sft_share_by_mode={m: round(t / den, 4) for m, t in tgt.items()}, valid_pairs=sum(r['pair_mask'] for r in grp),
                              forwards=len(grp) + sum(r['pair_mask'] for r in grp),
                              step_tokens=sum(len(enc[r['example_id']]['chosen'].input_ids)
                                              + sum(len(x.input_ids) for x in enc[r['example_id']]['rejected']) for r in grp),
                              max_seq=max(len(enc[r['example_id']]['chosen'].input_ids) for r in grp)))
    plan = T.reader_plan(len(rows), acc, cfg['epochs'], cfg['warmup_ratio'])
    if len(steps) != plan['total_steps']:
        raise T.ContractError('composition steps differ from the trainer plan')
    return plan, steps


def cmd_compile_fit_v21(a):
    """A's admitted GUIDANCE candidates (+ optional expansion seals, support rows) -> one G1 fit file in the existing reader shape,
    then the token / step / mode / budget report. --plan-only counts every AI candidate as an upper bound and writes no fit."""
    t0 = time.monotonic()
    cd = Path(a.candidates)
    views = {v['view_id']: v for p in a.views for v in read_jsonl(p)}
    normals = {n['view_id']: n for p in a.normal_inputs for n in read_jsonl(p)}
    sealed = load_sealed_outputs(a.sealed)
    support = []
    if a.support_fit:
        prior = {r['example_id']: r for r in read_jsonl(a.support_fit)}
        if a.support_ids:
            ids = Path(a.support_ids).read_text().split()
        elif a.plan_only:     # upper-bound planning sample only: fixed hash order, never a selection for training
            ids = sorted((k for k, r in prior.items() if r['source_type'] == 'L3'), key=lambda k: digest(k))[:a.support_plan_n]
        else:
            raise SystemExit('--support-ids (A admitted support rows) required outside --plan-only')
        support = [dict(prior[i], admission_basis=None if a.plan_only else 'A admitted support id list') for i in ids]
    rows, held = compile_fit_v21(positives=read_jsonl(cd / 'NATURAL_POSITIVE_CANDIDATES.private.jsonl'),
                                 negatives=read_jsonl(cd / 'ACTUAL_H0_ERROR_NEGATIVES.private.jsonl'),
                                 auxiliary=read_jsonl(cd / 'DIRECT_AUXILIARY_REUSE.private.jsonl'), support=support,
                                 views=views, normals=normals, sealed=sealed, plan_only=a.plan_only)
    if not rows:
        raise SystemExit(f'no admitted rows (held {held}); nothing to compile')
    refuse_rstar(rows)
    forbidden = set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else ()
    forbidden_fam = set(Path(a.forbidden_families).read_text().split()) if a.forbidden_families else ()
    contract = T.validate_fit_rows(rows, forbidden_owners=forbidden, forbidden_families=forbidden_fam)
    cfg = reader_cfg('G1', 'v21')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    encoded, align = T.encode_reply(rows, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])
    enc = {e['example_id']: e for e in encoded}
    plan, steps = fit_composition(rows, enc, cfg)
    by = defaultdict(lambda: dict(rows=0, target_tokens=[], seq_tokens=[], pairs=0))
    for r in rows:
        e, d = enc[r['example_id']], by[r['mode']]
        d['rows'] += 1; d['pairs'] += r['pair_mask']
        d['target_tokens'].append(e['chosen'].target_tokens); d['seq_tokens'].append(len(e['chosen'].input_ids))
    dist = lambda xs: dict(sum=sum(xs), p50=pct(xs, .5), p95=pct(xs, .95), max=max(xs))
    total_t = sum(sum(d['target_tokens']) for d in by.values())
    by_mode = {m: dict(rows=d['rows'], pairs=d['pairs'], target_tokens=dist(d['target_tokens']), seq_tokens=dist(d['seq_tokens']),
                       share_of_all_target_tokens=round(sum(d['target_tokens']) / total_t, 4)) for m, d in sorted(by.items())}
    per_epoch = sum(len(e['chosen'].input_ids) + sum(len(x.input_ids) for x in e['rejected']) for e in encoded)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    fit_sha = None
    if not a.plan_only:
        NA.jsonl(out / 'fit.private.jsonl', rows); fit_sha = NA.file_sha(out / 'fit.private.jsonl')
    NA.jsonl(out / 'STEP_COMPOSITION.jsonl', steps)
    s = dict(protocol=FIT_V21_PROTOCOL, plan_only=a.plan_only, trainable=not a.plan_only, fit_sha256=fit_sha,
             executor_checkout_head=git('rev-parse', 'HEAD'), train_config_sha256=digest({k: v for k, v in dict(cfg, warmup_steps=plan['warmup_steps']).items() if k != 'method'}),
             plan_config=cfg['plan_config'], candidates_dir=str(cd),
             inputs={str(p): NA.file_sha(p) for p in [cd / 'NATURAL_POSITIVE_CANDIDATES.private.jsonl', cd / 'ACTUAL_H0_ERROR_NEGATIVES.private.jsonl',
                                                     cd / 'DIRECT_AUXILIARY_REUSE.private.jsonl', *a.views, *a.normal_inputs]
                     + ([Path(a.support_fit)] if a.support_fit else []) + ([Path(a.support_ids)] if a.support_ids else [])},
             sealed_roots=list(a.sealed), held=held, contract=contract, rows=len(rows), by_mode=by_mode,
             by_source_type=dict(Counter(r['source_type'] for r in rows)),
             by_source=dict(Counter(f"{r['mode']}|{r['provenance'].get('source_category', r['mode'])}" for r in rows)),
             chosen_arm=dict(Counter(r['provenance']['chosen_arm'] for r in rows if r['mode'] == 'natural')),
             support_fraction=round(sum(r['mode'] == 'support' for r in rows) / len(rows), 4), encode=align,
             plan=plan, tokens_per_epoch=per_epoch, tokens_per_arm=cfg['epochs'] * per_epoch,
             forwards_per_arm=cfg['epochs'] * (len(rows) + contract['valid_pairs']),
             step_summary=dict(rows_per_step=[x['rows'] for x in steps],
                               min_natural_sft_share=min(x['sft_share_by_mode'].get('natural', 0) for x in steps),
                               max_atom_label_sft_share=max(x['sft_share_by_mode'].get('atom_label', 0) for x in steps)),
             smoke=dict(technical_smoke_steps=T.SMOKE_STEPS, planned_steps=plan['total_steps'],
                        separate_smoke='NOT_RUN' if plan['total_steps'] <= T.SMOKE_STEPS else 'first 20 steps of the real run',
                        rule='no row cycling or duplication to reach 20 steps; the real run keeps its per-step finite / '
                             'adapter-only / deadline / device / storage guards; the 20-step smoke verdict is never claimed'),
             statements=['student inputs: B NORMAL_INPUTS R1 / A messages as given; H1/H2/H3, R*, rubric answers, gold never enter',
                         'trainer core and --plan v21 numeric config unchanged', 'no model call, no GPU'],
             cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'FIT_COMPILE_SUMMARY.json', s)
    print(json.dumps({k: s[k] for k in ('plan_only', 'rows', 'held', 'by_mode', 'plan', 'tokens_per_arm', 'step_summary', 'smoke')},
                     indent=1, ensure_ascii=False))


# ---- researcher 12-04: A's own standard mixed fit (PR #73) is verified by B, not recompiled. Trainer core unchanged.
FIT_VERIFY_PROTOCOL = 'naa-v21-fit-verify-v1'
AUX_TASK_HEADER = {'original80_context_complete': 'Auxiliary applicability task:',
                   'restored_source_atom': 'Auxiliary applicability task:',
                   'state_behavior_qa': 'Auxiliary source-state task:'}
ATOM_MODES = ('original80_context_complete', 'restored_source_atom')
QA_FIELDS = ('state', 'applicability', 'next_action', 'uncertainty', 'evidence')
textsha = lambda t: hashlib.sha256(t.encode()).hexdigest()


def load_sealed_by_view(roots):
    """view_id -> every completed model output B sealed for it (Qwen35 exports incl. length stops, 27B H3 outputs), with arm,
    finish and bytes. A part carrying manifest/LENGTH_RECOVERY_MAP.jsonl tags its outputs with the 384 request they recover
    (own request / seal identity; never the 384 output). Targets, negatives and revision originals are checked against these."""
    got = defaultdict(list)
    for root in map(Path, roots):
        for part in sorted(x for x in root.iterdir() if x.is_dir()):
            mf = part / 'manifest/LENGTH_RECOVERY_MAP.jsonl'
            rec = {m['new_request_sha256']: m['original_request_sha256'] for m in read_jsonl(mf)} if mf.is_file() else {}
            for p in sorted(part.glob('export/predictions.*.jsonl')):
                for r in read_jsonl(p):
                    if r.get('status') == 'completed':
                        got[r['task_id']].append(dict(arm=r['arm'], output=r['output'], output_sha256=textsha(r['output']),
                                                      finish='length' if r['finish_reason'] == 'length' else 'stop',
                                                      request_sha256=r['request_sha256'], recovered_from=rec.get(r['request_sha256'])))
            for p in sorted(part.glob('run/H3_OUTPUTS.private.jsonl')):
                for r in read_jsonl(p):
                    if r.get('status') == 'ok':
                        got[r['view_id']].append(dict(arm='guide:H3', output=r['output'], output_sha256=textsha(r['output']),
                                                      finish='length' if r['finish'] == 'length' else 'stop',
                                                      request_sha256=r['request_sha256'], recovered_from=rec.get(r['request_sha256'])))
    return dict(got)


def apply_revision(original, edits):
    """A's minimal-revision rule re-run by B: in order, each edit's `old` occurs exactly once in the intermediate text at its
    stated offset and is replaced by `new`; trailing whitespace is trimmed once at the end. No insertion without an anchor."""
    s = original
    for e in edits:
        if not e['old'] or s.count(e['old']) != 1 or s.index(e['old']) != e['start_in_intermediate']:
            raise T.ContractError('revision edit is not a unique span at its stated offset')
        s = s.replace(e['old'], e['new'], 1)
    return s.rstrip()


def mixed_packet_digest(packet):
    """A's review-packet identity (mixed_admit_human.packet_digest)."""
    return textsha(json.dumps(packet, ensure_ascii=False, sort_keys=True))


HUMAN_REVIEW_SCHEMA, AI_REVIEW_SCHEMA = 'naa-mixed-human-review-v1', 'naa-mixed-ai-review-v1'
SUPPORT_REUSE_FIELDS = ('mode', 'natural_target', 'source_category', 'provenance')   # the only fields A's final compiler sets on reuse


def verify_support_row(r, source, review):
    """Pure: one support-protection row = an existing unpaired fit L3 human reply reused unchanged (A SUPPORT_REUSE7, byte-equal
    to its prior release row); only mode / natural_target / source_category and added provenance keys may differ."""
    eid = r['example_id']
    if source is None or review is None:
        raise T.ContractError(f'{eid}: support row is not in the supplied reuse set / reuse review')
    if r.get('mode') != 'support' or r.get('source_type') != 'L3' or r.get('split') != 'fit' or r['rejected'] or r['pair_mask']:
        raise T.ContractError(f'{eid}: support rows are unpaired fit L3 human replies')
    if {k: x for k, x in r.items() if k not in SUPPORT_REUSE_FIELDS} != {k: x for k, x in source.items() if k not in SUPPORT_REUSE_FIELDS}:
        raise T.ContractError(f'{eid}: support row differs from its reused source row')
    sp, rp = source.get('provenance') or {}, r['provenance']
    if any(rp.get(k) != x for k, x in sp.items()) or rp.get('reused_source_row_sha256') != digest(source):
        raise T.ContractError(f'{eid}: support provenance does not extend its source row')
    if review.get('source_row_sha256') != digest(source) or review.get('target_sha256') != textsha(r['chosen']) \
            or review.get('messages_sha256') != digest(r['messages']) or not review.get('admission_basis'):
        raise T.ContractError(f'{eid}: support reuse review does not bind this row')


def verify_fit_v21(rows, *, views, normals, sealed, revisions, reviews, packets, supports=None, support_reviews=None):
    """Pure: B's independent check of A's final mixed G1 fit (raises on the first break; returns identity counts).
    Every row: fit split, owner / family / source_ids of its view. Auxiliary rows (atom labels, restored labels,
    state_behavior_qa): B NORMAL_INPUTS R1 + one appended auxiliary task, unpaired; labels = unchanged u_star; QA answers carry
    exactly the five fields and cite only labels visible in the input. Natural rows: input == B R1; an actual human acceptance
    bound to the export / packet / output bytes; an original target is a B-sealed, not length-stopped output of that view; a
    minimal revision keeps its own identity (never counted as an original success), its original is a B-sealed output of the
    view and the stated edits reproduce it exactly; a negative is that view's admitted actual sealed H0 output; one target
    per view. Admission (researcher 12-04 length 1024): 'human' = an actual human export (human_judgement true), or 'ai' = a
    declared AI review export (schema naa-mixed-ai-review-v1, reviewer_kind AI, human_judgement false, explicit source basis);
    neither may pose as the other. A length-recovered target (target_origin length_recovery_1024) is its own sealed 1024 output
    bound to the 384 request it recovers; a 384 original never matches a recovered output and vice versa."""
    facts, nat = Counter(), Counter()
    for r in rows:
        p, eid = r['provenance'], r['example_id']
        if r.get('mode') == 'support':
            verify_support_row(r, (supports or {}).get(eid), (support_reviews or {}).get(eid))
            facts['support|reused_L3'] += 1
            continue
        vid = p.get('view_id')
        v, n = views.get(vid), normals.get(vid)
        if v is None or n is None:
            raise T.ContractError(f'{eid}: view or B NORMAL_INPUTS missing for {vid}')
        if r.get('split') != 'fit' or r['owner_id'] != v['owner_id'] or r['source_family'] != v['source_family']:
            raise T.ContractError(f'{eid}: split / owner_id / source_family differ from view {vid}')
        if r['source_ids'] != [x['source_id'] for x in v['records']]:
            raise T.ContractError(f'{eid}: source_ids differ from the delivered records of {vid}')
        R1, mode = n['R1_messages'], r.get('mode')
        if mode in AUX_TASK_HEADER:
            if r.get('natural_target') or r['rejected'] or r['pair_mask']:
                raise T.ContractError(f'{eid}: auxiliary rows are unpaired and not natural targets')
            last = r['messages'][-1]
            if p.get('normal_messages_sha256') != n['R1_messages_sha256'] or r['messages'][:-1] != R1[:-1] or last['role'] != 'user' \
                    or not last['content'].startswith(R1[-1]['content'] + '\n\n' + AUX_TASK_HEADER[mode]):
                raise T.ContractError(f'{eid}: auxiliary input is not B NORMAL_INPUTS R1 + its auxiliary task')
            if mode in ATOM_MODES:
                atom = p['original_atom']
                if r['chosen'] != ATOM_LABEL.get(atom['u_star']):
                    raise T.ContractError(f'{eid}: label differs from the unchanged source label')
                if not last['content'].endswith('\n' + atom['text']):
                    raise T.ContractError(f'{eid}: atom statement differs from the source atom')
            else:
                d = json.loads(r['chosen'])
                seen = '\n'.join(m['content'] for m in R1)
                if not isinstance(d, dict) or set(d) != set(QA_FIELDS) or not isinstance(d['evidence'], list) or not d['evidence'] \
                        or any(e != 'Current request' and not (re.fullmatch(r'H\d+', e) and f'[{e}]' in seen) for e in d['evidence']):
                    raise T.ContractError(f'{eid}: state_behavior_qa needs the five fields and input-visible evidence labels')
            facts[f'auxiliary|{mode}'] += 1
            continue
        if mode != 'natural':
            raise T.ContractError(f'{eid}: unknown mode {mode!r}')
        if not r.get('natural_target') or r['messages'] != R1:
            raise T.ContractError(f'{eid}: natural input is not B NORMAL_INPUTS R1')
        ver, out_sha = r['verification'], textsha(r['chosen'])
        adm = ver.get('admission') or ('human' if ver.get('human_judgement') is True else None)
        if not str(ver.get('reviewer') or '').strip() or not ver.get('reviewed_at'):
            raise T.ContractError(f'{eid}: natural target without a recorded reviewer / time')
        if adm == 'human':
            ex = reviews.get(p.get('human_export_sha256'))
            if ver.get('human_judgement') is not True or ex is None or ex.get('schema') != HUMAN_REVIEW_SCHEMA \
                    or str(ex.get('reviewer_kind', 'human')).lower() == 'ai':
                raise T.ContractError(f'{eid}: human admission without an actual human review export')
        elif adm == 'ai':
            ex = reviews.get(p.get('ai_review_export_sha256'))
            if ver.get('human_judgement') is not False or ex is None or ex.get('schema') != AI_REVIEW_SCHEMA \
                    or ex.get('reviewer_kind') != 'AI':
                raise T.ContractError(f'{eid}: AI admission must be a declared AI review export and never a human judgement')
        else:
            raise T.ContractError(f'{eid}: natural target without a recorded admission (human or AI)')
        packet = packets.get((ex or {}).get('packet_sha256'))
        if packet is None:
            raise T.ContractError(f'{eid}: review packet not supplied or not bound')
        item = next((x for x in packet if x['review_id'] == p.get('review_id')), None)
        dec = next((x for x in ex['decisions'] if x['review_id'] == p.get('review_id')), None)
        if item is None or dec is None or dec.get('positive') != 'accept' or item['view_id'] != vid or dec.get('view_id') != vid \
                or item['chosen']['output_sha256'] != out_sha or dec.get('output_sha256') != out_sha or p.get('output_sha256') != out_sha \
                or item['normal_messages_sha256'] != n['R1_messages_sha256'] or dec.get('messages_sha256') != n['R1_messages_sha256']:
            raise T.ContractError(f'{eid}: the acceptance does not bind this input / output')
        if adm == 'ai' and not (dec.get('source_basis') and (dec.get('notes') or '').strip()):
            raise T.ContractError(f'{eid}: an AI admission needs its explicit source basis and notes')
        facts[f'natural|admission_{adm}'] += 1
        outs = sealed.get(vid, [])
        if r.get('target_origin') == 'minimal_revision':
            rev = revisions.get(p['review_id'])
            if rev is None or rev['view_id'] != vid or rev['chosen']['output'] != r['chosen'] \
                    or p.get('counts_as_original_model_success') is not False:
                raise T.ContractError(f'{eid}: minimal revision without its own identity')
            orig = [o for o in outs if o['output'] == rev['original_output'] and o['output_sha256'] == rev['original_output_sha256']]
            if not orig or p.get('original_output_sha256') != rev['original_output_sha256']:
                raise T.ContractError(f'{eid}: the revised original is not a B-sealed output of {vid}')
            if r['chosen'] == rev['original_output'] or apply_revision(rev['original_output'], rev['edits']) != r['chosen']:
                raise T.ContractError(f'{eid}: target is not the stated minimal edit of the sealed original')
            if not (dec.get('notes') or '').strip():
                raise T.ContractError(f'{eid}: accepting a revision needs review notes')
            facts['natural|minimal_revision'] += 1
            facts[f"natural|revised_original_{orig[0]['arm']}_{orig[0]['finish']}"] += 1
        elif r.get('target_origin') == LENGTH_RECOVERY_ORIGIN:
            hit = [o for o in outs if o['output'] == r['chosen'] and o['finish'] != 'length' and o.get('recovered_from')
                   and o['request_sha256'] == p.get('chosen_request_sha256') and o['recovered_from'] == p.get('recovered_from_request_sha256')]
            if not hit:
                raise T.ContractError(f'{eid}: length-recovered target is not its own sealed, not length-stopped 1024 output of {vid}')
            facts['natural|length_recovery_1024'] += 1
            facts[f"natural|length_recovery_{hit[0]['arm']}"] += 1
        else:
            hit = [o for o in outs if o['output'] == r['chosen'] and o['finish'] != 'length' and not o.get('recovered_from')
                   and p.get('chosen_request_sha256') in (None, o['request_sha256'])]
            if not hit or p.get('counts_as_original_model_success') is False:
                raise T.ContractError(f'{eid}: original target is not a B-sealed, not length-stopped 384 output of {vid}')
            facts['natural|original'] += 1
            facts[f"natural|original_{hit[0]['arm']}"] += 1
        if r['pair_mask']:
            neg = r['rejected']
            h0 = [o for o in outs if o['arm'] == 'guide:H0' and len(neg) == 1 and o['output'] == neg[0] and o['finish'] != 'length']
            if not h0 or dec.get('negative') != 'accept' or not (dec.get('notes') or '').strip() \
                    or dec.get('negative_output_sha256') != textsha(neg[0]):
                raise T.ContractError(f'{eid}: negative is not an admitted actual sealed H0 output of {vid}')
            facts['natural|admitted_negative'] += 1
        elif r['rejected']:
            raise T.ContractError(f'{eid}: rejected text without pair_mask')
        nat[vid] += 1
    dup = sorted(k for k, c in nat.items() if c > 1)
    if dup:
        raise T.ContractError(f'one natural target per view (original and revision never both): {dup[:3]}')
    if rows and facts['support|reused_L3'] / len(rows) > SUPPORT_MAX_FRACTION:
        raise T.ContractError(f"support rows {facts['support|reused_L3']}/{len(rows)} exceed {SUPPORT_MAX_FRACTION:.0%}")
    return dict(sorted(facts.items()))


def t1_budget(tokens_per_arm, forwards, receipt, steps, cap_s, *, save_s=10., margin=1.25, reserve_s=300.):
    """Pure: T1 GPU seconds from the real 8k smoke (same rule as the G1 joint request). expected = load + tokens / steady +
    first-step overhead + save; upper = tokens at 1/4 steady + 1 s per forward (short-row cost not measured); worst = 1.25 x
    upper + 300. covered only if worst <= the approved cap (else re-apply for T1 only; never shorten the run)."""
    rest = steps[1:]
    steady = sum(x['step_tokens'] for x in rest) / sum(x['seconds'] for x in rest)
    first = max(0., steps[0]['seconds'] - steps[0]['step_tokens'] / steady)
    load = receipt['load_s']
    expected = load + tokens_per_arm / steady + first + save_s
    upper = load + first + tokens_per_arm / (steady / 4) + forwards * 1. + save_s
    worst = margin * upper + reserve_s
    return dict(steady_tokens_per_s=round(steady, 1), first_step_overhead_s=round(first), load_s=load, tokens_per_arm=tokens_per_arm,
                forwards=forwards, expected_s=round(expected), upper_s=round(upper), worst_s=round(worst), cap_s=cap_s,
                covered=worst <= cap_s, smoke8k_peak_reserved_GiB=round(receipt['peak_reserved_bytes'] / 2 ** 30, 2),
                smoke8k_max_seq=receipt['trainer']['smoke']['throughput']['max_seq_tokens'],
                rule='expected = load + tokens/steady + first-step overhead + save; upper = tokens at steady/4 + 1 s per forward; '
                     'worst = 1.25 x upper + 300; covered iff worst <= cap')


def cmd_verify_fit_v21(a):
    """A's final mixed G1 fit (aux + human-admitted natural) -> B verification + actual tokens / steps / composition / memory /
    T1 budget. Writes no fit; the verified file itself is what a training approval binds (fit_sha256)."""
    t0 = time.monotonic()
    rows = read_jsonl(a.fit)
    views = {v['view_id']: v for p in a.views for v in read_jsonl(p)}
    normals = {n['view_id']: n for p in a.normal_inputs for n in read_jsonl(p)}
    revisions = {r['review_id']: r for p in a.revisions for r in read_jsonl(p)}
    reviews = {NA.file_sha(p): json.loads(Path(p).read_text()) for p in a.human_review + a.ai_review}
    packets = {mixed_packet_digest(read_jsonl(p)): read_jsonl(p) for p in a.review_packets}
    supports = {r['example_id']: r for p in a.support for r in read_jsonl(p)}
    support_reviews = {r['example_id']: r for p in a.support_review for r in read_jsonl(p)}
    facts = verify_fit_v21(rows, views=views, normals=normals, sealed=load_sealed_by_view(a.sealed), revisions=revisions,
                           reviews=reviews, packets=packets, supports=supports, support_reviews=support_reviews)
    if a.require_natural and not sum(v for k, v in facts.items() if k.startswith('natural|admission_')):
        raise SystemExit('no human-admitted natural target: an auxiliary-only fit is not the final mixed G1 (researcher 12-04)')
    refuse_rstar(rows)
    forbidden = set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else ()
    forbidden_fam = set(Path(a.forbidden_families).read_text().split()) if a.forbidden_families else ()
    contract = T.validate_fit_rows(rows, forbidden_owners=forbidden, forbidden_families=forbidden_fam)
    cfg = reader_cfg('G1', 'v21')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    encoded, align = T.encode_reply(rows, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])
    enc = {e['example_id']: e for e in encoded}
    plan, steps = fit_composition(rows, enc, cfg)
    by = defaultdict(lambda: dict(rows=0, target_tokens=[], seq_tokens=[], pairs=0))
    for r in rows:
        e, d = enc[r['example_id']], by[r['mode']]
        d['rows'] += 1; d['pairs'] += r['pair_mask']
        d['target_tokens'].append(e['chosen'].target_tokens); d['seq_tokens'].append(len(e['chosen'].input_ids))
    dist = lambda xs: dict(sum=sum(xs), p50=pct(xs, .5), p95=pct(xs, .95), max=max(xs))
    total_t = sum(sum(d['target_tokens']) for d in by.values())
    by_mode = {m: dict(rows=d['rows'], pairs=d['pairs'], target_tokens=dist(d['target_tokens']), seq_tokens=dist(d['seq_tokens']),
                       share_of_all_target_tokens=round(sum(d['target_tokens']) / total_t, 4)) for m, d in sorted(by.items())}
    per_epoch = sum(len(e['chosen'].input_ids) + sum(len(x.input_ids) for x in e['rejected']) for e in encoded)
    tokens_per_arm, forwards = cfg['epochs'] * per_epoch, cfg['epochs'] * (len(rows) + contract['valid_pairs'])
    max_seq = max(len(e['chosen'].input_ids) for e in encoded)
    rec_path = Path(a.smoke_receipt)
    receipt = json.loads(rec_path.read_text())
    budget = t1_budget(tokens_per_arm, forwards, receipt, read_jsonl(rec_path.parent / 'steps.jsonl'), a.t1_cap)
    natural_steps = [x for x in steps if x['rows_by_mode'].get('natural')]
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    NA.jsonl(out / 'STEP_COMPOSITION.jsonl', steps)
    s = dict(protocol=FIT_VERIFY_PROTOCOL, fit=str(a.fit), fit_sha256=NA.file_sha(a.fit), executor_checkout_head=git('rev-parse', 'HEAD'),
             train_config_sha256=digest({k: v for k, v in dict(cfg, warmup_steps=plan['warmup_steps']).items() if k != 'method'}),
             plan_config=cfg['plan_config'], identity=facts, contract=contract, rows=len(rows), by_mode=by_mode,
             by_source_type=dict(Counter(r['source_type'] for r in rows)),
             by_category=dict(Counter(f"{r['mode']}|{r.get('source_category')}" for r in rows)), encode=align,
             inputs=dict(views={p: NA.file_sha(p) for p in a.views}, normal_inputs={p: NA.file_sha(p) for p in a.normal_inputs},
                         sealed_roots=list(a.sealed), revisions={p: NA.file_sha(p) for p in a.revisions},
                         support={p: NA.file_sha(p) for p in a.support + a.support_review},
                         human_review=sorted(reviews), review_packets=sorted(packets)),
             plan=plan, tokens_per_epoch=per_epoch, tokens_per_arm=tokens_per_arm, forwards_per_arm=forwards, max_seq_tokens=max_seq,
             memory=dict(max_seq_tokens=max_seq, smoke8k_max_seq=budget['smoke8k_max_seq'],
                         smoke8k_peak_reserved_GiB=budget['smoke8k_peak_reserved_GiB'], within_smoke=max_seq <= budget['smoke8k_max_seq'],
                         peak_cap_GiB=46),
             t1_budget=dict(budget, smoke_receipt=str(rec_path), smoke_receipt_sha256=NA.file_sha(rec_path)),
             step_summary=dict(rows_per_step=[x['rows'] for x in steps], steps_with_natural=len(natural_steps),
                               natural_sft_share=dict(min=min((x['sft_share_by_mode']['natural'] for x in natural_steps), default=0),
                                                      max=max((x['sft_share_by_mode']['natural'] for x in natural_steps), default=0))),
             smoke=dict(technical_smoke_steps=T.SMOKE_STEPS, planned_steps=plan['total_steps'],
                        verdict_source='trainer evaluate_smoke at step 20 of the real run' if plan['total_steps'] >= T.SMOKE_STEPS
                        else f"NOT_RUN: {plan['total_steps']} < {T.SMOKE_STEPS} planned steps; the trainer never reaches step 20; "
                             'a post-run technical check of all planned steps is reported instead and never called the 20-step smoke',
                        rule='no row cycling or duplication; numeric config unchanged; per-step finite / adapter-only / deadline / '
                             'device / storage guards stay on'),
             statements=['A fit verified as given (not recompiled); trainer core and --plan v21 numeric config unchanged',
                         'no model call, no GPU'], cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'FIT_VERIFY_SUMMARY.json', s)
    print(json.dumps({k: s[k] for k in ('fit_sha256', 'identity', 'rows', 'by_mode', 'plan', 'tokens_per_arm', 'max_seq_tokens',
                                        't1_budget', 'smoke')}, indent=1, ensure_ascii=False))


# ---- researcher 12-04 (length 1024): one bounded length fix. Only the natural outputs that hit the 384-token cap are re-run,
# once, with max_new_tokens 1024 and nothing else changed; each recovered output has its own request / seal identity.
LENGTH_RECOVERY_PROTOCOL = 'naa-v21-length-recovery-v1'
H3_LENGTH_RECOVERY_PROTOCOL = 'naa-v21-length-recovery-h3-requests-v1'
LENGTH_RECOVERY_FROM, LENGTH_RECOVERY_TO = 384, 1024
LENGTH_RECOVERY_ORIGIN = 'length_recovery_1024'


def sealed_part(seal_path):
    """A B part seal -> {published name: verified local path} (copied files beside the seal, hashed-only files at their source)."""
    seal_path = Path(seal_path)
    seal = json.loads(seal_path.read_text())
    out = {}
    for name, ident in seal['files'].items():
        p = seal_path.parent / name
        p = p if p.is_file() else Path(ident['source'])
        if NA.file_sha(p) != ident['sha256']:
            raise T.ContractError(f'seal mismatch: {name}')
        out[name] = p
    return seal, out


def recovery_decode(orig, new_max=LENGTH_RECOVERY_TO):
    """Pure: the original decode with ONLY max_new_tokens raised from 384 to 1024 (anything else differing is refused)."""
    if orig.get('max_new_tokens') != LENGTH_RECOVERY_FROM:
        raise T.ContractError('length recovery applies to 384-token requests only')
    return dict(orig, max_new_tokens=new_max)


def length_stopped_qwen(requests, predictions):
    """Pure: (original manifest row, export row) for every completed export row that stopped at the length cap."""
    by = {r['logical_id']: r for r in requests}
    out, seen = [], set()
    for p in predictions:
        if p.get('status') == 'completed' and p['finish_reason'] == 'length':
            r = by.get(p['logical_id'])
            if r is None or r.get('request_sha256') != p['request_sha256']:
                raise T.ContractError(f"{p['logical_id']}: export row without its sealed request")
            if p['request_sha256'] not in seen:      # one physical call per identical request (exact duplicates share it)
                seen.add(p['request_sha256']); out.append((r, p))
    return out


def cmd_materialize_length_recovery(a):
    """Sealed GUIDANCE / E1 Qwen35 parts (+ the sealed H3 part) -> one 9B runner manifest of every length-stopped natural output
    at max_new_tokens 1024 (messages, native input ids, binding, greedy / non-thinking / seed unchanged; one attempt, no retry) and
    the 27B H3 recovery request file; LENGTH_RECOVERY_MAP binds each new request to its original request / output."""
    t0 = time.monotonic()
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(spec)
    decode = spec.decode(LENGTH_RECOVERY_TO)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    rows, mp, h3 = [], [], []
    for sp in a.qwen_seals:
        seal, files = sealed_part(sp)
        reqs = read_jsonl(files['manifest/requests.private.jsonl'])
        preds = [x for k, f in sorted(files.items()) if k.startswith('export/predictions.') for x in read_jsonl(f)]
        for r, p in length_stopped_qwen(reqs, preds):
            if r['g_id'] != spec.g_id or native.chat_ids(r['messages']) != r['input_ids']:
                raise T.ContractError(r['logical_id'] + ': binding / native ids differ from the sealed request')
            d = recovery_decode(r['decode'])
            if d != decode:
                raise T.ContractError(r['logical_id'] + ': decode differs from the binding beyond max_new_tokens')
            lr = dict(protocol=LENGTH_RECOVERY_PROTOCOL, original_request_sha256=r['request_sha256'], original_logical_id=p['logical_id'],
                      original_output_sha256=textsha(p['output']), original_finish_reason='length',
                      original_max_new_tokens=LENGTH_RECOVERY_FROM, max_new_tokens=LENGTH_RECOVERY_TO, source_seal=str(sp),
                      source_seal_sha256=NA.file_sha(sp), source_part=seal['part'])
            row = Q.make(_Slot(r['task_id'], r['persona_group']), r['arm'] + ':L1024', spec, r['messages'], r['input_ids'], d,
                         dict(r['trace'], length_recovery=lr), M.capacity(r['input_ids'], d),
                         dict(r['versions'], max_new_tokens=LENGTH_RECOVERY_TO, length_recovery=LENGTH_RECOVERY_PROTOCOL))
            rows.append(row)
            mp.append(dict(lr, model='Qwen35', view_id=r['task_id'], arm=r['arm'], new_logical_id=row['logical_id'],
                           new_request_sha256=row['request_sha256']))
    if a.h3_seal:
        seal, files = sealed_part(a.h3_seal)
        reqs = {r['request_sha256']: r for r in read_jsonl(files['manifest/H3_REQUESTS.private.jsonl'])}
        for o in read_jsonl(files['run/H3_OUTPUTS.private.jsonl']):
            if o.get('status') != 'ok' or o['finish'] != 'length':
                continue
            r = reqs[o['request_sha256']]
            d3 = recovery_decode(r['decode'])
            if set(d3) != {'max_new_tokens', 'greedy', 'enable_thinking'} or d3['greedy'] is not True or d3['enable_thinking'] is not False:
                raise T.ContractError(r['logical_id'] + ': H3 decode differs beyond max_new_tokens')
            lr = dict(protocol=LENGTH_RECOVERY_PROTOCOL, original_request_sha256=r['request_sha256'], original_logical_id=r['logical_id'],
                      original_output_sha256=textsha(o['output']), original_finish_reason='length',
                      original_max_new_tokens=LENGTH_RECOVERY_FROM, max_new_tokens=LENGTH_RECOVERY_TO, source_seal=str(a.h3_seal),
                      source_seal_sha256=NA.file_sha(a.h3_seal), source_part=seal['part'])
            new = dict(r, protocol=H3_LENGTH_RECOVERY_PROTOCOL, logical_id=f"{r['view_id']}|guide:H3:L1024|Teacher27B", decode=d3,
                       length_recovery=lr,
                       request_sha256='naa-h3:' + digest(dict(protocol=H3_LENGTH_RECOVERY_PROTOCOL, messages=r['messages'], decode=d3,
                                                              teacher=r['teacher']['teacher_commit'])))
            h3.append(new)
            mp.append(dict(lr, model='Teacher27B', view_id=r['view_id'], arm='guide:H3', new_logical_id=new['logical_id'],
                           new_request_sha256=new['request_sha256']))
    if a.expect_qwen is not None and len(rows) != a.expect_qwen or a.expect_h3 is not None and len(h3) != a.expect_h3:
        raise SystemExit(f'{len(rows)} Qwen35 / {len(h3)} H3 length stops, expected {a.expect_qwen} / {a.expect_h3}')
    versions = dict(protocol=LENGTH_RECOVERY_PROTOCOL, purpose='bounded 384 -> 1024 length recovery of sealed natural outputs (fit side)',
                    max_new_tokens=LENGTH_RECOVERY_TO, request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION,
                    sources={str(p): NA.file_sha(p) for p in a.qwen_seals})
    msha, dedupe = runner_manifest(out, rows, ['Qwen35'], {'Qwen35': spec}, versions, LENGTH_RECOVERY_TO, a,
                                   'NAA v2.1 length recovery: Qwen35 re-run of 384-capped natural outputs at 1024 (one attempt each)',
                                   caps_extra=dict(smoke_max_length_stops=16))
    if h3:
        NA.jsonl(out / 'h3/H3_LENGTH_RECOVERY_REQUESTS.private.jsonl', h3)
    NA.jsonl(out / 'LENGTH_RECOVERY_MAP.jsonl', mp)
    dist = lambda xs: dict(n=len(xs), p50=pct(xs, .5), max=max(xs)) if xs else dict(n=0)
    s = dict(protocol=LENGTH_RECOVERY_PROTOCOL, executor_checkout_head=git('rev-parse', 'HEAD'), qwen35=len(rows), teacher27b=len(h3),
             by_source=dict(Counter(f"{m['model']}|{m['source_part']}|{m['arm']}" for m in mp)), counts=dedupe, runner_manifest_sha256=msha,
             requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
             h3_requests_sha256=NA.file_sha(out / 'h3/H3_LENGTH_RECOVERY_REQUESTS.private.jsonl') if h3 else None,
             map_sha256=NA.file_sha(out / 'LENGTH_RECOVERY_MAP.jsonl'),
             qwen35_input_tokens=dist([len(r['input_ids']) for r in rows]), h3_input_tokens=dist([r['native_input_tokens'] for r in h3]),
             statements=['only max_new_tokens 384 -> 1024 changes; messages / ids / binding / greedy / non-thinking / seed unchanged',
                         'one new attempt per output (no retry); the 384 outputs stay sealed and are never overwritten',
                         'normally ended replies are not regenerated; no second length cap'],
             cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'LENGTH_RECOVERY_SUMMARY.json', s); print(json.dumps({k: s[k] for k in ('qwen35', 'teacher27b', 'by_source', 'counts')}, indent=1))


def prefix_relation(old, new):
    """Pure: how a 1024 re-run relates to its 384 output (never assumed to be a continuation)."""
    n = 0
    for x, y in zip(old, new):
        if x != y:
            break
        n += 1
    return dict(new_extends_old=new.startswith(old), identical=new == old, common_prefix_chars=n, old_chars=len(old), new_chars=len(new))


def cmd_length_recovery_report(a):
    """After L1 / L2: per original 384 output, the 1024 re-run's finish, tokens and prefix relation, from the sealed parts."""
    mp = read_jsonl(a.map)
    old = {}
    for sp in a.original_seals:
        _, files = sealed_part(sp)
        for k, f in files.items():
            if k.startswith('export/predictions.'):
                old.update({r['request_sha256']: r['output'] for r in read_jsonl(f) if r.get('status') == 'completed'})
            if k == 'run/H3_OUTPUTS.private.jsonl':
                old.update({r['request_sha256']: r['output'] for r in read_jsonl(f) if r.get('status') == 'ok'})
    new = {}
    for sp in a.recovery_seals:
        _, files = sealed_part(sp)
        for k, f in files.items():
            if k.startswith('export/predictions.'):
                new.update({r['request_sha256']: dict(output=r['output'], finish=r['finish_reason'], status=r['status']) for r in read_jsonl(f)})
            if k.startswith('model/LEDGER.'):
                for e in read_jsonl(f):
                    if e['event'] == 'ATTEMPT_RESULT' and e['request_sha256'] in new:
                        new[e['request_sha256']]['output_tokens'] = e['output_tokens']
            if k == 'run/H3_OUTPUTS.private.jsonl':
                new.update({r['request_sha256']: dict(output=r.get('output'), finish=r.get('finish'), status=r['status'],
                                                      output_tokens=r.get('completion_tokens')) for r in read_jsonl(f)})
    rows = []
    for m in mp:
        o, n = old[m['original_request_sha256']], new.get(m['new_request_sha256'])
        if textsha(o) != m['original_output_sha256']:
            raise T.ContractError(m['original_logical_id'] + ': original output changed')
        rel = prefix_relation(o, n['output']) if n and n.get('output') is not None else None
        rows.append(dict(model=m['model'], view_id=m['view_id'], arm=m['arm'], original_request_sha256=m['original_request_sha256'],
                         new_request_sha256=m['new_request_sha256'], original_output_sha256=m['original_output_sha256'],
                         new_status=n['status'] if n else 'not_executed', new_finish=n.get('finish') if n else None,
                         new_output_tokens=n.get('output_tokens') if n else None,
                         new_output_sha256=textsha(n['output']) if n and n.get('output') is not None else None, prefix=rel))
    NA.jsonl(Path(a.out) / 'LENGTH_RECOVERY_REPORT.jsonl', rows)
    s = dict(protocol=LENGTH_RECOVERY_PROTOCOL, rows=len(rows), by_model_status=dict(Counter(f"{r['model']}|{r['new_status']}|{r['new_finish']}" for r in rows)),
             new_extends_old=sum(bool(r['prefix'] and r['prefix']['new_extends_old']) for r in rows),
             prefix_differs=sum(bool(r['prefix'] and not r['prefix']['new_extends_old']) for r in rows),
             still_length_at_1024=sum(r['new_finish'] == 'length' for r in rows),
             note='prefix relation recorded as observed; a recovered output is its own sealed output, never a continuation by assumption')
    NA.jdump(Path(a.out) / 'LENGTH_RECOVERY_REPORT_SUMMARY.json', s); print(json.dumps(s, indent=1))


DEV_REFERENCE_KEYS = ('reference', 'references', 'gold', 'answer', 'answers', 'rubric', 'expected', 'label', 'labels')


def dev_task(t):
    """Pure: one frozen development runtime row -> the Open-dev task shape. A's DEVELOPMENT_RUNTIME44 rows (view_id,
    R0_messages, R1_messages) map 1:1 (raw = R0, meta = R1); Open-dev rows pass through. A row carrying any evaluation-reference
    field is refused (B reads runtime inputs only, never references)."""
    bad = [k for k in t if k.lower() in DEV_REFERENCE_KEYS]
    if bad:
        raise T.ContractError(f"{t.get('task_id') or t.get('view_id')}: development runtime rows never carry references ({bad})")
    if 'messages_by_representation' in t:
        return t
    return dict(task_id=t['view_id'], split=t['split'], owner_id=t['owner_id'], source_family=t['source_family'],
                group_id=t['group_id'], source=t['source_category'], scenario_family=t.get('scenario_family'),
                messages_by_representation=dict(raw=t['R0_messages'], meta=t['R1_messages']))


def dev_messages(t):
    """Pure: one frozen development task -> {arm: messages} for the natural G0/G1 comparison (R0 raw, R1 meta). Never fit,
    never offline guidance; the reply cap and decode are the deployment ones."""
    if t.get('split') in (None, 'fit') or t.get('formal'):
        raise T.ContractError(t['task_id'] + ': development tasks only (not fit, not formal)')
    mbr = t['messages_by_representation']
    out = {}
    for rep, arm in (('raw', 'dev:R0'), ('meta', 'dev:R1')):
        m = mbr[rep]
        if not m or m[-1]['role'] != 'user' or any(h in (x.get('content') or '') for x in m for h in R.OFFLINE_HEADERS):
            raise T.ContractError(t['task_id'] + f': {rep} must be a natural input ending with the user turn')
        out[arm] = m
    return out


def cmd_materialize_dev_natural(a):
    """Frozen independent development tasks (A runtime rows, never gold) -> G0 base Qwen35 natural requests R0/R1 (W3 runner
    manifest). G1 = manifest-adapted --methods G1 on this base: byte-identical inputs, only the adapter differs. The dev
    families file it writes is the forbidden-families input of compile-fit-v21 (dev frozen before training)."""
    t0 = time.monotonic()
    if any(w in Path(p).name.upper() for p in a.dev for w in ('REFERENCE', 'GOLD')):
        raise SystemExit('--dev takes runtime files only (never an evaluation reference / gold file)')
    tasks = [dev_task(t) for p in a.dev for t in read_jsonl(p)]
    if len({t['task_id'] for t in tasks}) != len(tasks):
        raise SystemExit('duplicate dev task_id')
    if a.expect is not None and len(tasks) != a.expect:
        raise SystemExit(f'{len(tasks)} dev tasks, expected {a.expect}')
    fit_fam = set(Path(a.fit_families).read_text().split()) if a.fit_families else set()
    clash = sorted({t['source_family'] for t in tasks} & fit_fam)
    if clash:
        raise SystemExit(f'{len(clash)} dev families also in fit, e.g. {clash[:3]}')
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    native = M.NativeTokenizer(spec)
    decode = spec.decode(a.max_new_tokens)
    versions = dict(protocol=DEV_NATURAL_PROTOCOL, purpose='NAA v2.1 G0/G1 natural development comparison (never fit, never formal)',
                    request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION, reader=R.READER_VERSION, max_new_tokens=a.max_new_tokens,
                    revision_config_sha256=file_sha(REVISION_CONFIG), dev_sha256={p: NA.file_sha(p) for p in a.dev})
    rows = []
    for t in tasks:
        slot = _Slot(t['task_id'], t['owner_id'])
        for arm, msgs in dev_messages(t).items():
            ids = native.chat_ids(msgs)
            tr = dict(version=DEV_NATURAL_PROTOCOL, split=t['split'], source=t.get('source'), source_family=t['source_family'],
                      group_id=t.get('group_id', t['task_id']), messages_sha256=digest(msgs), as_given=True)
            if len(ids) > M.COMMON_INPUT_CAP:
                rows.append(Q.not_evaluable(slot, arm, spec, f'input {len(ids)} > {M.COMMON_INPUT_CAP} (never truncated)', versions))
            else:
                rows.append(Q.make(slot, arm, spec, msgs, ids, decode, tr, M.capacity(ids, decode), versions))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    if a.gpu_seconds:
        msha, dedupe = runner_manifest(out, rows, ['Qwen35'], {'Qwen35': spec}, versions, a.max_new_tokens, a,
                                       'NAA v2.1 G0/G1 development: G0 Qwen35 natural replies (R0/R1) on frozen independent dev tasks',
                                       caps_extra=dict(smoke_max_length_stops=16))
    else:
        NA.jsonl(out / 'requests.private.jsonl', rows); msha, dedupe = None, Q.deduplicate(rows)
    (out / 'DEV_FAMILIES.txt').write_text('\n'.join(sorted({t['source_family'] for t in tasks})) + '\n')
    toks = defaultdict(list)
    for r in rows:
        if r['status'] == 'ready':
            toks[f"{r['arm']}|{r['trace']['split']}|{r['trace']['source']}"].append(len(r['input_ids']))
    s = dict(protocol=DEV_NATURAL_PROTOCOL, executor_checkout_head=git('rev-parse', 'HEAD'), tasks=len(tasks),
             by_split=dict(Counter(t['split'] for t in tasks)), by_source=dict(Counter(f"{t['split']}|{t.get('source')}" for t in tasks)),
             families=len({t['source_family'] for t in tasks}), dev_families_sha256=NA.file_sha(out / 'DEV_FAMILIES.txt'),
             status=dict(Counter(f"{r['arm']}|{r['status']}" for r in rows)), counts=dedupe,
             r1_equals_r0=sum(t['messages_by_representation']['raw'] == t['messages_by_representation']['meta'] for t in tasks),
             input_tokens={k: dict(n=len(v), p50=pct(v, .5), p95=pct(v, .95), max=max(v)) for k, v in sorted(toks.items())},
             max_new_tokens=a.max_new_tokens, runner_manifest_sha256=msha, requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
             statements=['B reads dev runtime inputs only (never gold); A scores task completion, behaviour fit, over/under-use, '
                         'natural support on the sealed exports', 'G1 rows: manifest-adapted --methods G1 on this base (same input ids)'],
             cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'DEV_REQUESTS_SUMMARY.json', s); print(json.dumps({k: s[k] for k in ('tasks', 'status', 'counts', 'r1_equals_r0', 'input_tokens')}, indent=1))


# ------------------------------------------------------------------ gold-free 64-token protocol report (researcher item 4)
def format_report(predictions):
    """predictions: rows with model_label, arm, reader_id (or adapter), text, finish_reason, output_tokens,
    max_new_tokens. Strict parse = the shared short-protocol parser; NO gold is read."""
    from metacom_pm.need_aware.evaluation.short_mcq import extract_short_answer
    by = defaultdict(list)
    for p in predictions:
        by[(p['model_label'], p.get('reader_id', 'G0'), p['arm'])].append(p)
    out = {}
    for (m, g, arm), ps in sorted(by.items()):
        parsed = [extract_short_answer(p.get('text') or '') or None for p in ps]   # '' = strict parse failure
        lengths = [p['output_tokens'] for p in ps if p.get('output_tokens') is not None]
        out[f'{m}|{g}|{arm}'] = dict(
            n=len(ps), format_failure=sum(x is None for x in parsed),
            format_failure_rate=round(sum(x is None for x in parsed) / len(ps), 4),
            length_stop=sum(p.get('finish_reason') == 'length' for p in ps),
            length_stop_rate=round(sum(p.get('finish_reason') == 'length' for p in ps) / len(ps), 4),
            output_tokens=dict(p50=pct(lengths, .5), p95=pct(lengths, .95), max=max(lengths) if lengths else None),
            technical_failure=sum(p.get('status') not in (None, 'completed') for p in ps))
    return out


def cmd_format_report(a):
    rows = read_jsonl(a.predictions)
    out = dict(protocol='naa-rl-format-report-v1', predictions_sha256=NA.file_sha(a.predictions),
               parser='evaluation.short_mcq.extract_short_answer (naa-short-mcq-v1 strict, gold-free)',
               by_model_reader_arm=format_report(rows))
    NA.jdump(Path(a.out), out); print(json.dumps(out['by_model_reader_arm'], indent=1)[:3000])


# ------------------------------------------------------------------ reader data check
def render_fit_rows(rows, store_root, tasks):
    """B renders every row that names a training-side task + source_ids (same renderer as evaluation, natural
    protocol); a row that also carries messages must match them exactly. Rows with only messages (no store, e.g.
    ESConv L3) are kept as given."""
    smap, cache = stores(store_root) if store_root else ({}, None)
    by_task = {t.task_id: t for t in load_runtime(Path(tasks))} if tasks else {}
    count = deploy_counter()        # the deployment evidence counter (same as materialize)
    how = Counter()
    for r in rows:
        tid = r.get('task_id')
        # Reused L3 replies retain a historical task_id for provenance. Their
        # complete messages are bound by verify_fit_v21, not a memory store.
        if tid is None or (r.get('mode') == 'support' and r.get('source_type') == 'L3'):
            if 'messages' not in r:
                raise T.ContractError(r['example_id'] + ': neither task_id+source_ids nor messages')
            how['as_given'] += 1; continue
        t, store = by_task[tid], cache.get(smap[tid])
        if t.persona_group != r['owner_id']:
            raise T.ContractError(r['example_id'] + ': owner differs from the task owner')
        try:
            b = RL.provide('diag', 'X:train', t, store, count_tokens=count,
                           explicit=dict(material_id=r['example_id'], task_id=tid, source_ids=r['source_ids'],
                                         order=r.get('order', 'chronological')))
        except RL.NotEvaluable as exc:
            raise T.ContractError(r['example_id'] + ': ' + str(exc)) from exc
        r['_evidence_tokens'] = b.packed.tokens
        msgs = RL.render(t, store, b, RL.NATURAL)
        if 'messages' in r and r['messages'] != msgs:
            raise T.ContractError(r['example_id'] + ': messages differ from the B renderer')
        r['messages'] = msgs
        how['b_rendered'] += 1
    return dict(how)


def cmd_plumbing_reader(a):
    """PLUMBING (never supervision): legal training-side stores, B1 dense packs at --budget, placeholder replies of
    real-looking length; used only to measure native lengths and wire check-reader."""
    tasks = {t.task_id: t for t in load_runtime(Path(a.tasks))}
    smap, cache = stores(a.store_root)
    qenc = NA.QueryEncoder(NA.BGE_PATH)
    count = deploy_counter()                                # same counter as runtime and check-reader
    filler = ' '.join(['placeholder'] * 60)
    rows = []
    sample = [json.loads(l)['task_id'] for l in open(Path(a.store_root) / 'train_sample.jsonl')][:a.limit]
    for i, tid in enumerate(sample):
        t, store = tasks[tid], cache.get(smap[tid])
        idx = OwnerIndex(store, RetrievalSpec(backend='dense', unit_filter='all'), unit_vectors=NA.load_vectors(a.store_root, store))
        packed = R.pack(idx.rank(query_text(t), query_vector=qenc(query_text(t))), count, a.budget)
        pair = i % 2 == 0
        rows.append(dict(example_id=f'plumb:{tid}', group_id=f'plumb:{tid}', owner_id=t.persona_group, split='fit',
                         task_id=tid, source_ids=[u.unit_id for u in packed.units], chosen='PLUMBING ' + filler,
                         rejected=['PLUMBING alt ' + filler] if pair else [], pair_mask=pair, source_type='L1',
                         provenance=dict(plumbing=True, note='placeholder replies; never supervision'),
                         verification=dict(machine=False)))
    NA.jsonl(Path(a.out), rows)
    print(len(rows), 'PLUMBING reader rows at evidence budget', a.budget)


SMOKE_MEMORY_SEQ_NOTE = 'peak memory measured only up to the smoke max sequence; longer rows need their own check'


def smoke_budget(tokens_per_arm, max_seq, receipt, steps, *, margin=1.25, reserve_s=300., save_s=10.):
    """Training GPU seconds from the REAL 8k smoke (researcher decision #5: final rows x sequence length x smoke
    throughput). planned = load + tokens / smoke tok/s (overall, incl. the first step) + first-step overhead + save;
    worst = margin x planned + reserve. Pure (CPU-testable); the WP2 prefill bound stays as the historical field."""
    sm = receipt['trainer']['smoke']['throughput']
    tok_s = sm['tokens_per_s']
    rest = steps[1:]
    steady = sum(x['step_tokens'] for x in rest) / sum(x['seconds'] for x in rest)
    first = steps[0]
    first_overhead = max(0., first['seconds'] - first['step_tokens'] / steady)
    train_s = tokens_per_arm / tok_s
    planned = receipt['load_s'] + train_s + first_overhead + save_s
    return dict(basis=f"8k smoke {receipt['trainer']['method']} {sm['tokens']} tokens / {sm['seconds']} s = {tok_s} tok/s "
                      f"(steady {round(steady, 1)}), load {receipt['load_s']} s, first-step overhead {round(first_overhead)} s",
                tokens_per_arm=tokens_per_arm, tokens_per_s=tok_s, steady_tokens_per_s=round(steady, 1),
                planned_s=round(planned), worst_s=round(margin * planned + reserve_s), margin=margin, reserve_s=reserve_s,
                smoke_max_seq=sm['max_seq_tokens'], smoke_peak_reserved_GiB=round(receipt['peak_reserved_bytes'] / 2 ** 30, 2),
                memory_within_smoke=bool(max_seq is not None and max_seq <= sm['max_seq_tokens']),
                memory_note=None if max_seq is not None and max_seq <= sm['max_seq_tokens'] else SMOKE_MEMORY_SEQ_NOTE,
                short_sequence_note='smoke rows were ~8k; per-token cost of short rows (Gclean) is extrapolated, '
                                    'hence the margin; the trainer hard deadline still bounds the run')


def cmd_check_reader(a):
    t0 = time.monotonic()
    cfg = config()['reader']
    rows = read_jsonl(a.fit)
    plumbing = sum(bool(r['provenance'].get('plumbing')) for r in rows)
    how = render_fit_rows(rows, a.store_root, a.tasks)
    refuse_rstar(rows)
    if a.plan == 'v21':
        reader_cfg('G1', 'v21'); reader_cfg('G2', 'v21')        # explicit v2.1 entry: values must equal the trainer's
    forbidden = set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else set()
    if plumbing:
        contract = T.validate_reply(rows, forbidden_owners=forbidden, allow_plumbing=True)
        contract['plumbing_rows'] = plumbing
    else:
        contract = T.validate_fit_rows(rows, forbidden_owners=forbidden)
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], a.max_seq)
    over, enc = [], []
    for r in rows:
        try:
            enc += T.encode_reply([r], enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])[0]
        except ValueError as exc:
            over.append(dict(example_id=r['example_id'], reason=str(exc)[:80],
                             tokens=len(native.chat_ids(r['messages']))))
    lens = [len(e['chosen'].input_ids) for e in enc]
    rej = sum(len(e['rejected']) for e in enc)
    ev = defaultdict(list)
    for r in rows:
        if '_evidence_tokens' in r:
            ev[r.get('source_type', 'plumbing')].append(r.pop('_evidence_tokens'))
    evidence = {k: dict(rows=len(v), p50=pct(v, .5), p95=pct(v, .95), max=max(v),
                        at_least_deploy_fraction=round(sum(x >= a.deploy_min for x in v) / len(v), 4))
                for k, v in sorted(ev.items())}
    plan = T.reader_plan(len(enc), cfg['gradient_accumulation'], cfg['epochs'], cfg['warmup_ratio'])
    pre = measured_prefill()['Qwen35']
    tok = cfg['epochs'] * (sum(lens) + sum(len(x.input_ids) for e in enc for x in e['rejected']))
    out = dict(protocol='naa-rl-check-reader-v1', config_plan=a.plan, fit_sha256=NA.file_sha(a.fit), plumbing=bool(plumbing), render=how,
               contract=contract, max_train_sequence=a.max_seq,
               cap_role='effective' if a.max_seq == MAX_TRAIN_SEQUENCE else 'legacy_diagnostic_only',
               over_cap_refused=len(over), over_cap_examples=over[:10],
               encoded=len(enc), rejected_forwards_per_epoch=rej,
               evidence_tokens_by_source_type=evidence, deployment_evidence_min=a.deploy_min,
               deployment_reference='WP3 confirm materialize: E0 Qwen input p50 6,633 / p95 8,133; B1 p50 8,547',
               seq_tokens=dict(p50=pct(lens, .5), p95=pct(lens, .95), max=max(lens) if lens else None),
               plan=plan, compute_parity='G1 and G2 run every chosen and rejected forward; G1 pair coefficient 0',
               time_bound=dict(tokens_per_arm=tok, seconds_per_arm=round(tok / (pre / 4)),
                               basis=f'WP2 Qwen35 prefill {pre} tok/s / 4 (fwd+bwd+recompute)'),
               turn_end=T.TURN_END['Qwen35'], prompt_equals_inference_chat_ids=True,
               executor_checkout_head=git('rev-parse', 'HEAD'), cpu_seconds=round(time.monotonic() - t0, 1))
    if a.smoke_receipt:
        rec_path = Path(a.smoke_receipt)
        steps = read_jsonl(rec_path.parent / 'steps.jsonl')
        out['smoke_budget'] = dict(smoke_budget(tok, out['seq_tokens']['max'], json.loads(rec_path.read_text()), steps),
                                   receipt_sha256=NA.file_sha(rec_path))
    NA.jdump(Path(a.out), out)
    print(json.dumps({k: out[k] for k in ('cap_role', 'render', 'over_cap_refused', 'encoded', 'seq_tokens', 'evidence_tokens_by_source_type',
                                          'plan', 'time_bound', 'smoke_budget') if k in out}, indent=1))


def matched_plan(rows_g1, rows_clean, *, seed, epochs, accumulation, warmup_ratio):
    """Pure (CPU-testable) G1/Gclean matching before any GPU (researcher decision #6 B.5): only the evidence differs
    (validate_clean_pairing), the seeded epoch order of example ids, the step plan and therefore the learning-rate
    schedule are identical; both arms start from the base + the same seeded LoRA init (never a SMOKE_ONLY adapter)."""
    pairing = T.validate_clean_pairing(rows_g1, rows_clean)
    order = {m: [[r['example_id'] for r in ep] for ep in T.reader_epochs(rows, seed, epochs)]
             for m, rows in (('G1', rows_g1), ('Gclean', rows_clean))}
    plans = {m: T.reader_plan(len(rows), accumulation, epochs, warmup_ratio)
             for m, rows in (('G1', rows_g1), ('Gclean', rows_clean))}
    if order['G1'] != order['Gclean']:
        raise T.ContractError('G1 and Gclean epoch orders differ')
    if plans['G1'] != plans['Gclean']:
        raise T.ContractError('G1 and Gclean step plans differ')
    return dict(pairing=pairing, order_sha256=digest(order['G1']), plan=plans['G1'])


def cmd_check_matched(a):
    """G1 + Gclean: pairing, order, plan, config identity, and the training budget from the two check-reader outputs."""
    cfg = config()['reader']
    g1, clean = read_jsonl(a.fit_g1), read_jsonl(a.fit_clean)
    m = matched_plan(g1, clean, seed=cfg['seed'], epochs=cfg['epochs'], accumulation=cfg['gradient_accumulation'],
                     warmup_ratio=cfg['warmup_ratio'])
    cfgs = {}
    for meth in ('G1', 'Gclean'):
        c = reader_cfg(meth); c['warmup_steps'] = m['plan']['warmup_steps']
        cfgs[meth] = digest({k: v for k, v in c.items() if k != 'method'})
    if cfgs['G1'] != cfgs['Gclean']:
        raise T.ContractError('G1 and Gclean train configs differ')
    checks = {meth: json.loads(Path(p).read_text()) for meth, p in (('G1', a.check_g1), ('Gclean', a.check_clean))}
    for meth, path in (('G1', a.fit_g1), ('Gclean', a.fit_clean)):
        c = checks[meth]
        if c['fit_sha256'] != NA.file_sha(path) or c['over_cap_refused'] or 'smoke_budget' not in c or c['plan'] != m['plan']:
            raise T.ContractError(meth + ': check-reader output does not bind this file/plan or lacks smoke_budget')
    budget = {meth: {k: checks[meth]['smoke_budget'][k] for k in ('tokens_per_arm', 'planned_s', 'worst_s', 'memory_within_smoke')}
              | dict(rows=checks[meth]['encoded'], seq_tokens=checks[meth]['seq_tokens'],
                     proposed_cap_s=int(math.ceil(checks[meth]['smoke_budget']['worst_s'] / 100.) * 100))
              for meth in ('G1', 'Gclean')}
    out = dict(protocol='naa-rl-check-matched-v1', fit_sha256={'G1': NA.file_sha(a.fit_g1), 'Gclean': NA.file_sha(a.fit_clean)},
               matched=m, train_config_sha256=cfgs['G1'], init='base + LoRA seeded init (same seed both arms); SMOKE_ONLY never loaded',
               budget=budget, total=dict(planned_s=sum(b['planned_s'] for b in budget.values()),
                                         worst_s=sum(b['worst_s'] for b in budget.values()),
                                         proposed_cap_s=sum(b['proposed_cap_s'] for b in budget.values())),
               order='sequential on the A6000: G1 then Gclean (separate approvals, same head)',
               executor_checkout_head=git('rev-parse', 'HEAD'))
    NA.jdump(Path(a.out), out); print(json.dumps(out, indent=1, ensure_ascii=False)[:3000])


def cmd_check_selector(a):
    t0 = time.monotonic()
    rows = read_jsonl(a.fit)
    forbidden = set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else set()
    summary, flips = S.validate_fit(rows, forbidden_owners=forbidden)
    smap, cache = stores(a.store_root)

    def cands(tid):
        p = Path(a.supply_out) / 'e0' / f'{tid}.json'
        return json.loads(p.read_text()) if p.exists() else None

    def order(tid):
        return {u.unit_id: u.order for u in cache.get(smap[tid]).units}
    cfg = config()['selector']
    items, rec = S.build_items(rows, flips, cands, order, seed=cfg['seed'])
    ordered = S.step_order(items, cfg['seed'])
    out = dict(protocol='naa-rl-check-selector-v1', fit_sha256=NA.file_sha(a.fit), contract=summary, items=rec,
               planned_steps=S.planned_steps(ordered, cfg['gradient_accumulation'], cfg['epochs']),
               forwards_per_epoch=2 * len(ordered), compute_parity='S1 and S2 score the same item windows; S2 adds a '
               'loss on scores already computed', cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(Path(a.out), out); print(json.dumps(out, indent=1)[:2000])


# ------------------------------------------------------------------ GPU training (approval-bound)
def approved_steps_for(ap, planned_steps):
    """scope 'smoke' = the first 20 optimizer steps of the real run (technical: memory / throughput / finite; the
    adapter is not a model); scope 'full' = exactly the planned steps."""
    return min(T.SMOKE_STEPS, planned_steps) if ap.get('scope') == 'smoke' else planned_steps


def train_admission(ap, *, kind, method, head, clean, fit_sha, config_sha, planned_steps, runtime_sha, base_sha):
    """Pure (CPU-testable): every binding a resource-learning training approval must carry."""
    return dict(protocol=ap.get('protocol') == TRAIN_APPROVAL_PROTOCOL, authorized=ap.get('authorized') is True,
                kind=ap.get('kind') == kind, method=method in (ap.get('methods') or []),
                scope=ap.get('scope') in ('smoke', 'full'),
                head=ap.get('executor_checkout_head') == head, clean=bool(clean), data=ap.get('fit_sha256') == fit_sha,
                config=ap.get('train_config_sha256') == config_sha,
                steps=isinstance(ap.get('approved_steps'), int) and planned_steps > 0
                      and ap['approved_steps'] == approved_steps_for(ap, planned_steps),
                runtime=ap.get('runtime_sha256') == runtime_sha, base=ap.get('base_sha256') == base_sha,
                seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))


def reader_cfg(method, plan='v1'):
    """Default 'v1' unchanged (PR #55 config). 'v21' = explicit NAA v2.1 entry: G1/G2 only, values read from
    EXPERIMENT_CONFIG_V21.json and required to equal the v1 trainer values (no silent algorithm change), plan file
    identity recorded in the config (so its sha binds approvals)."""
    c = config()['reader']
    cfg = dict(method=method, learning_rate=c['learning_rate'], weight_decay=c['weight_decay'],
               gradient_accumulation=c['gradient_accumulation'], pair_weight=c['pair_weight_G2'], margin=c['margin'],
               seed=c['seed'], epochs=c['epochs'], warmup_ratio=c['warmup_ratio'], max_train_sequence=MAX_TRAIN_SEQUENCE,
               lora=dict(suffixes=c['lora']['suffixes'], r=c['lora']['r'], alpha=c['lora']['alpha'], dropout=c['lora']['dropout']))
    if plan == 'v1':
        return cfg
    if plan != 'v21':
        raise SystemExit('unknown plan')
    if method not in ('G1', 'G2'):
        raise SystemExit('NAA v2.1 reader methods are G1 and G2 (Gclean stays the v1 contract)')
    f = PLAN_V21 / 'EXPERIMENT_CONFIG_V21.json'
    v = json.loads(f.read_text())['reader']
    want = dict(learning_rate=v['lr'], weight_decay=v['weight_decay'], gradient_accumulation=v['gradient_accumulation'],
                pair_weight=v['lambda_G2'], margin=v['margin'], seed=v['seed'], epochs=v['epochs'], warmup_ratio=v['warmup_ratio'],
                lora=dict(suffixes=v['lora']['suffixes'], r=v['lora']['r'], alpha=v['lora']['alpha'], dropout=v['lora']['dropout']))
    diff = {k: (cfg[k], x) for k, x in want.items() if cfg[k] != x}
    if diff or v['lambda_G1'] != 0 or v['microbatch'] != 1 or v['turn_end'] != T.TURN_END['Qwen35']:
        raise SystemExit('v2.1 reader config differs from the existing trainer values: ' + json.dumps(diff))
    cfg['plan_config'] = 'naa-v2.1:' + NA.file_sha(f)
    return cfg


def refuse_rstar(rows):
    """R* state notes and the PR #69 H2 behaviour-guidance segment are offline diagnostics (NAA v2.1 s4 / revision s4.2, s6.1):
    no training / probe row may carry either in its input messages."""
    bad = [r['example_id'] for r in rows
           if any(h in (m.get('content') or '') for m in r.get('messages') or [] for h in R.OFFLINE_HEADERS)]
    if bad:
        raise T.ContractError('R* / offline guidance renderings never enter training: ' + ','.join(bad[:5]))


def cmd_train_reader(a):
    """G1/G2 on the A6000. All admission checks run before the lock, the byte check or any device access."""
    import fcntl
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no resource-learning training approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    rows = read_jsonl(a.fit)
    render_fit_rows(rows, a.store_root, a.tasks)
    refuse_rstar(rows)
    T.validate_fit_rows(rows, forbidden_owners=set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else ())
    if a.method == 'Gpref' and any(r['rejected'] or r['pair_mask'] for r in rows):
        raise T.ContractError('Gpref is standard SFT: no rejected responses or pair loss')
    cfg = reader_cfg(a.method, a.plan)
    plan = T.reader_plan(len(rows), cfg['gradient_accumulation'], cfg['epochs'], cfg['warmup_ratio'])
    cfg['warmup_steps'] = plan['warmup_steps']
    if a.smoke_cycle:
        # Technical smoke on long packs (researcher 12-02 三.3): the first 20 optimizer steps of a run planned for
        # --smoke-plan-rows rows (same warmup), rows cycled in the fixed group order; adapter kept as SMOKE_ONLY.
        full = T.reader_plan(a.smoke_plan_rows, cfg['gradient_accumulation'], cfg['epochs'], cfg['warmup_ratio'])
        cfg['warmup_steps'] = full['warmup_steps']
        plan = dict(steps_per_epoch=T.SMOKE_STEPS, total_steps=T.SMOKE_STEPS, warmup_steps=full['warmup_steps'],
                    smoke_cycle=True, smoke_plan_rows=a.smoke_plan_rows, full_plan=full)
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    rt = runtime_identity()
    config_sha = digest({k: v for k, v in cfg.items() if k != 'method'})
    checks = train_admission(ap, kind='reader', method=a.method, head=git('rev-parse', 'HEAD'),
                             clean=executor_clean(ROOT)['clean'], fit_sha=NA.file_sha(a.fit), config_sha=config_sha,
                             planned_steps=plan['total_steps'], runtime_sha=digest(rt), base_sha=digest(b.files_sha256))
    if a.smoke_cycle and ap.get('scope') != 'smoke':
        checks['smoke_cycle_requires_smoke_scope'] = False
    if not all(checks.values()):
        raise SystemExit('training approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('training output exists; no silent restart')
    out.mkdir(parents=True)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    if a.smoke_cycle:
        one = T.encode_reply(T.group_order(rows, f"{cfg['seed']}|e0"), enc_one, eos_ids=b.decode()['eos_token_id'],
                             turn_end_id=T.TURN_END['Qwen35'])[0]
        need = T.SMOKE_STEPS * cfg['gradient_accumulation']
        epochs = [[one[i % len(one)] for i in range(need)]]
    else:
        epochs = [T.encode_reply(e, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])[0]
                  for e in T.reader_epochs(rows, cfg['seed'], cfg['epochs'])]
    order_sha = digest([[e['example_id'] for e in ep] for ep in epochs])
    NA.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(
        dict(label=b.label, path=b.path, files_sha256=b.files_sha256), time.monotonic() + 1800))
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=a.save_reserve, close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    load_s = time.monotonic() - t_lock
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    lc = cfg['lora']
    names = LORA.apply(model, suffixes=tuple(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], dropout=lc['dropout'], seed=cfg['seed'])
    init_sha = LORA.adapter_digest(model)
    meta_cfg = dict(suffixes=list(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], seed=cfg['seed'])

    def on_epoch_end(ep, step):
        if ep + 1 < cfg['epochs'] and not a.smoke_cycle:
            LORA.save(out / f'adapter_epoch{ep + 1}', model, meta_cfg)
    receipt = T.train_reader(model, epochs, cfg, guard=guard, device='cuda:0', max_steps=ap['approved_steps'],
                             log_path=out / 'steps.jsonl', peak=torch.cuda.max_memory_reserved, on_epoch_end=on_epoch_end)
    smoke_only = ap['scope'] == 'smoke'
    meta = LORA.save(out / ('adapter_SMOKE_ONLY_not_a_model' if smoke_only else 'adapter'), model, meta_cfg)
    rec = dict(kind='reader', method=a.method, scope=ap['scope'], planned_steps=plan['total_steps'], plan=plan,
               smoke_cycle=bool(a.smoke_cycle), capability_result=False if smoke_only else None, approval_sha256=NA.file_sha(a.approval), train_data_sha256=NA.file_sha(a.fit),
               order_sha256=order_sha, base_g_id=b.g_id, lora_modules=len(names), init_adapter_sha256=init_sha, adapter=meta,
               adapter_config_sha256=digest(meta['config']), trainer=receipt, load_s=round(load_s, 1),
               peak_reserved_bytes=torch.cuda.max_memory_reserved(), gpu_wall_seconds=round(time.monotonic() - t_lock, 1),
               executor_checkout_head=git('rev-parse', 'HEAD'), train_config_sha256=config_sha, runtime=rt,
               command=list(sys.argv))
    NA.jdump(out / 'TRAIN_RECEIPT.json', rec)
    if not smoke_only and receipt['complete']:
        NA.jdump(out / 'ADAPTER_IDENTITY.json', adapter_identity(rec, out))


def probe_pair_stats(lp_c, lp_r, chosen_ids, rejected_ids, margin):
    """Pure (CPU-testable): ranking-signal diagnostics of one verified pair under mean-token log-probs."""
    import difflib
    sm = difflib.SequenceMatcher(a=list(chosen_ids), b=list(rejected_ids), autojunk=False)
    same = sum(b.size for b in sm.get_matching_blocks())
    n_c, n_r = len(chosen_ids), len(rejected_ids)
    m = lp_c - lp_r
    return dict(lp_chosen=lp_c, lp_rejected=lp_r, margin=m, pair_term=math.log1p(math.exp(margin - m)),
                chosen_target_tokens=n_c, rejected_target_tokens=n_r, length_ratio=round(n_r / max(1, n_c), 4),
                differing_tokens=max(n_c, n_r) - same, differing_fraction=round((max(n_c, n_r) - same) / max(1, max(n_c, n_r)), 4))


def probe_admission(ap, *, head, clean, fit_sha, pairs, runtime_sha, base_sha):
    return dict(protocol=ap.get('protocol') == TRAIN_APPROVAL_PROTOCOL, authorized=ap.get('authorized') is True,
                kind=ap.get('kind') == PROBE_KIND, head=ap.get('executor_checkout_head') == head, clean=bool(clean),
                data=ap.get('fit_sha256') == fit_sha, pairs=ap.get('approved_pairs') == pairs,
                runtime=ap.get('runtime_sha256') == runtime_sha, base=ap.get('base_sha256') == base_sha,
                seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))


def cmd_reader_probe(a):
    """NAA v2.1 s6 ranking-signal probe (diagnostic, never a model): on fixed fit/tune pairs (not Cdev/confirm), the
    teacher-forced mean-token lp(chosen), lp(rejected), margin, pair term, target lengths, differing-token fraction and the
    gradient norms of the SFT term and of the pair term w.r.t. the LoRA parameters at the seeded init (the same init G1/G2
    start from) or a given adapter. Admission before any lock / device access; no optimizer step is taken."""
    import fcntl
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no reader-probe approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    rows = read_jsonl(a.fit)
    render_fit_rows(rows, a.store_root, a.tasks)
    refuse_rstar(rows)
    T.validate_fit_rows(rows, forbidden_owners=set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else ())
    cfg = reader_cfg('G2', a.plan)
    pool = [r for r in T.group_order(rows, f"{cfg['seed']}|probe") if r['pair_mask']]
    if a.ids:
        keep = [l.strip() for l in open(a.ids) if l.strip()]
        pool = [r for r in rows if r['example_id'] in set(keep) and r['pair_mask']]
    pool = pool[:a.pairs]
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    rt = runtime_identity()
    checks = probe_admission(ap, head=git('rev-parse', 'HEAD'), clean=executor_clean(ROOT)['clean'], fit_sha=NA.file_sha(a.fit),
                             pairs=[r['example_id'] for r in pool], runtime_sha=digest(rt), base_sha=digest(b.files_sha256))
    if not all(checks.values()):
        raise SystemExit('probe approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('probe output exists; no silent restart')
    out.mkdir(parents=True)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    enc = T.encode_reply(pool, enc_one, eos_ids=b.decode()['eos_token_id'], turn_end_id=T.TURN_END['Qwen35'])[0]
    NA.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(
        dict(label=b.label, path=b.path, files_sha256=b.files_sha256), time.monotonic() + 1800))
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=30., close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    lc = cfg['lora']
    LORA.apply(model, suffixes=tuple(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], dropout=lc['dropout'], seed=cfg['seed'])
    init_sha = LORA.adapter_digest(model)
    if a.adapter:   # e.g. the SMOKE_ONLY technical adapter, to see how the margin moved (diagnostic only)
        from safetensors.torch import load_file
        ad = Path(a.adapter); meta = json.loads((ad / 'adapter.json').read_text())
        if NA.file_sha(ad / 'adapter.safetensors') != meta['adapter_sha256']:
            raise SystemExit('adapter bytes differ from adapter.json')
        state, cur = load_file(str(ad / 'adapter.safetensors')), LORA.adapter_state(model)
        if set(state) != set(cur):
            raise SystemExit('adapter tensors do not match the applied LoRA modules')
        with torch.no_grad():
            named = dict(LORA.trainable(model))
            for k, v in state.items():
                named[k].copy_(v.to(named[k].device, named[k].dtype))
    params = [p for _, p in LORA.trainable(model)]
    model.train()
    rows_out = []
    with open(out / 'PROBE.jsonl', 'w') as f:
        for e in enc:
            guard.check()
            nll, lp_c = T._reply_logp(model, e['chosen'], 'cuda:0')
            lp_r = T._reply_logp(model, e['rejected'][0], 'cuda:0')[1]
            sft = nll / e['chosen'].target_tokens
            pair = torch.nn.functional.softplus(cfg['margin'] - (lp_c - lp_r))
            g_s = torch.autograd.grad(sft, params, retain_graph=True, allow_unused=True)
            g_p = torch.autograd.grad(pair, params, allow_unused=True)
            norm = lambda gs: math.sqrt(sum(float(g.float().pow(2).sum()) for g in gs if g is not None))
            ch, rj = e['chosen'], e['rejected'][0]
            st = probe_pair_stats(float(lp_c), float(lp_r), ch.input_ids[-ch.target_tokens:], rj.input_ids[-rj.target_tokens:], cfg['margin'])
            st.update(example_id=e['example_id'], sft_loss=float(sft), grad_norm_sft=norm(g_s), grad_norm_pair=norm(g_p),
                      weighted_pair_grad_over_sft=round(cfg['pair_weight'] * norm(g_p) / max(1e-12, norm(g_s)), 6))
            rows_out.append(st); f.write(json.dumps(st) + '\n'); f.flush()
    ms = [x['margin'] for x in rows_out]
    summ = dict(protocol='naa-v21-reader-probe-v1', diagnostic_only=True, pairs=len(rows_out), init_adapter_sha256=init_sha,
                adapter=a.adapter, margin=dict(mean=round(sum(ms) / len(ms), 4), min=min(ms), max=max(ms),
                                               below_target=sum(m < cfg['margin'] for m in ms), negative=sum(m < 0 for m in ms)),
                differing_fraction_p50=pct([x['differing_fraction'] for x in rows_out], .5),
                length_ratio_p50=pct([x['length_ratio'] for x in rows_out], .5),
                weighted_pair_grad_over_sft_p50=pct([x['weighted_pair_grad_over_sft'] for x in rows_out], .5),
                gpu_wall_seconds=round(time.monotonic() - t_lock, 1), peak_reserved_bytes=torch.cuda.max_memory_reserved(),
                approval_sha256=NA.file_sha(a.approval), fit_sha256=NA.file_sha(a.fit), executor_checkout_head=git('rev-parse', 'HEAD'))
    NA.jdump(out / 'PROBE_SUMMARY.json', summ)
    print(json.dumps(summ, indent=1))


RELATION_PROBE_KIND = 'pr77_m0_relation_probe'


def relation_probe_admission(ap, *, head, clean, groups_sha, group_ids, adapters, runtime_sha, base_sha):
    return dict(protocol=ap.get('protocol') == TRAIN_APPROVAL_PROTOCOL, authorized=ap.get('authorized') is True,
                kind=ap.get('kind') == RELATION_PROBE_KIND, head=ap.get('executor_checkout_head') == head, clean=bool(clean),
                data=ap.get('groups_sha256') == groups_sha, groups=ap.get('approved_groups') == group_ids,
                adapters=ap.get('adapters') == adapters, runtime=ap.get('runtime_sha256') == runtime_sha,
                base=ap.get('base_sha256') == base_sha,
                seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))


def cmd_relation_probe(a):
    """PR77 M0 (diagnostic, never a model, no optimizer step): frozen 2-cell / 4-cell groups, the SAME two candidate texts
    teacher-forced under every cell (4 / 8 forwards), reader score s = mean target-token logp (_reply_logp, native encoder).
    Per adapter (G0 = seeded LoRA init == base outputs; G1 = a COMPLETE adapter) and group: scores, d per cell, delta /
    reversal or e_on / e_off / I, L_loc / L_dir / L_inv / L_edge, gradient norms of the local and edge terms w.r.t. the LoRA
    parameters and their cosine; on the first --equivalence-groups groups the joint-graph vs exact two-pass gradient difference.
    --plan-only: CPU validation + native lengths + budget (no lock / device / model). GPU path refuses without its approval."""
    from metacom_pm.need_aware.runtime import relation_probe as RP
    groups = read_jsonl(a.groups)
    fams = set(Path(a.forbidden_families).read_text().split()) if a.forbidden_families else ()
    owners = set(Path(a.forbidden_owners).read_text().split()) if a.forbidden_owners else ()
    shape = RP.validate_groups(groups, fams, owners)
    cfg = reader_cfg('G2', a.plan)
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(b)
    enc_one = T.native_encoder(native, T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    enc = {}
    for g in groups:
        for c in g['cells']:
            for side in ('pos', 'neg'):
                enc[(g['group_id'], c['cell'], side)] = enc_one(c['messages'], g['candidates'][side]['text'])
    lengths = [[len(enc[(g['group_id'], c['cell'], s)].input_ids) for c in g['cells'] for s in ('pos', 'neg')] for g in groups]
    adapters = ['G0'] + [str(Path(x).resolve()) for x in (a.adapter or [])]
    budget = RP.m0_budget(lengths, adapters=len(adapters), equivalence_groups=a.equivalence_groups)
    plan = dict(protocol='naa-pr77-m0-relation-probe-plan-v1', diagnostic_only=True, groups_sha256=NA.file_sha(a.groups), **shape,
                group_ids=[g['group_id'] for g in groups], adapters=adapters, seq_len_max=max(map(max, lengths)),
                seq_len_p50=pct([x for l in lengths for x in l], .5),
                target_tokens_p50=pct([e.target_tokens for e in enc.values()], .5), budget=budget,
                executor_checkout_head=git('rev-parse', 'HEAD'),
                defaults=dict(RP.DEFAULTS, lam=.1, alpha=.25, c='frozen from M0 grad-norm median ratio, clip [.25, 4]'))
    if a.plan_only:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        NA.jdump(Path(a.out) / 'RELATION_PROBE_PLAN.json', plan); print(json.dumps(plan, indent=1)); return
    import fcntl
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no relation-probe approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    checks = relation_probe_admission(ap, head=git('rev-parse', 'HEAD'), clean=executor_clean(ROOT)['clean'],
                                      groups_sha=plan['groups_sha256'], group_ids=plan['group_ids'], adapters=adapters,
                                      runtime_sha=digest(runtime_identity()), base_sha=digest(b.files_sha256))
    if not all(checks.values()):
        raise SystemExit('relation-probe approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('probe output exists; no silent restart')
    out.mkdir(parents=True)
    NA.jdump(out / 'RELATION_PROBE_PLAN.json', plan)
    NA.jdump(out / 'BASE_BYTES_VERIFIED.json', NA.verify_model_bytes(
        dict(label=b.label, path=b.path, files_sha256=b.files_sha256), time.monotonic() + 1800))
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=30., close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForMultimodalLM
    model = AutoModelForMultimodalLM.from_pretrained(b.path, local_files_only=True, dtype=torch.bfloat16,
                                                     attn_implementation='sdpa').to('cuda:0')
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    lc = cfg['lora']
    LORA.apply(model, suffixes=tuple(lc['suffixes']), r=lc['r'], alpha=lc['alpha'], dropout=lc['dropout'], seed=cfg['seed'])
    init = {k: v.detach().clone() for k, v in LORA.trainable(model)}
    params = [p for _, p in LORA.trainable(model)]
    model.train()
    norm = lambda gs: math.sqrt(sum(float(g.float().pow(2).sum()) for g in gs if g is not None))

    def flat(gs):
        return torch.cat([(g if g is not None else torch.zeros_like(p)).float().reshape(-1) for g, p in zip(gs, params)])

    def load_adapter(name):
        with torch.no_grad():
            named = dict(LORA.trainable(model))
            if name == 'G0':
                for k, v in init.items():
                    named[k].copy_(v)
                return LORA.adapter_digest(model)
            from safetensors.torch import load_file
            ad = Path(name); meta = json.loads((ad / 'adapter.json').read_text())
            if NA.file_sha(ad / 'adapter.safetensors') != meta['adapter_sha256'] or meta.get('scope') == 'SMOKE_ONLY':
                raise SystemExit('adapter bytes differ from adapter.json or adapter is SMOKE_ONLY')
            state = load_file(str(ad / 'adapter.safetensors'))
            if set(state) != set(named):
                raise SystemExit('adapter tensors do not match the applied LoRA modules')
            for k, v in state.items():
                named[k].copy_(v.to(named[k].device, named[k].dtype))
            return meta['adapter_sha256']

    rows = []
    with open(out / 'RELATION_PROBE.jsonl', 'w') as f:
        for name in adapters:
            ad_sha = load_adapter(name)
            for gi, g in enumerate(groups):
                guard.check()
                sc = {c['cell']: tuple(T._reply_logp(model, enc[(g['group_id'], c['cell'], s)], 'cuda:0')[1] for s in ('pos', 'neg'))
                      for c in g['cells']}
                d = RP.cell_margins(sc)
                L = RP.group_losses(g, d, RP.DEFAULTS['margin'])
                g_loc = torch.autograd.grad(L['loc'], params, retain_graph=True, allow_unused=True) if L['loc'] is not None else None
                g_edge = torch.autograd.grad(L['edge'], params, retain_graph=True, allow_unused=True) if L['edge'] is not None else None
                row = dict(adapter=name, adapter_sha256=ad_sha, group_id=g['group_id'], kind=g['kind'],
                           scores={k: [float(x) for x in v] for k, v in sc.items()}, **RP.relation_stats(g['kind'], d),
                           loss={k: (None if L[k] is None else float(L[k])) for k in ('loc', 'dir', 'inv', 'edge')},
                           coverage=L['coverage'], grad_norm_loc=norm(g_loc) if g_loc else None,
                           grad_norm_edge=norm(g_edge) if g_edge else None)
                if g_loc and g_edge:
                    fl, fe = flat(g_loc), flat(g_edge)
                    row['grad_cos_loc_edge'] = float(torch.nn.functional.cosine_similarity(fl, fe, dim=0))
                if gi < a.equivalence_groups and name == 'G0':
                    obj = RP.rel_objective(L)
                    if obj is not None:
                        gj = flat(torch.autograd.grad(obj, params, allow_unused=True))
                        plain = {k: tuple(float(x) for x in v) for k, v in sc.items()}
                        coef = RP.two_pass_coefficients(g, plain)
                        tot = sum(coef[(c['cell'], s)] * T._reply_logp(model, enc[(g['group_id'], c['cell'], s)], 'cuda:0')[1]
                                  for c in g['cells'] for s in ('pos', 'neg'))
                        g2 = flat(torch.autograd.grad(tot, params, allow_unused=True))
                        row['two_pass'] = dict(max_abs_diff=float((gj - g2).abs().max()),
                                               rel_diff=float((gj - g2).norm() / max(1e-30, float(gj.norm()))))
                del sc, d, L, g_loc, g_edge
                rows.append(row); f.write(json.dumps(row) + '\n'); f.flush()
    ratios = sorted(r['grad_norm_loc'] / r['grad_norm_edge'] for r in rows
                    if r['adapter'] == 'G0' and r.get('grad_norm_loc') and r.get('grad_norm_edge'))
    c = min(4., max(.25, ratios[len(ratios) // 2])) if ratios else None
    summ = dict(protocol='naa-pr77-m0-relation-probe-v1', diagnostic_only=True, rows=len(rows), plan=plan,
                c_scale_G0=c, c_rule='median(|g_loc| / |g_edge|) over G0 groups, clip [.25, 4]; None -> REL not enabled',
                gpu_wall_seconds=round(time.monotonic() - t_lock, 1), peak_reserved_bytes=torch.cuda.max_memory_reserved(),
                approval_sha256=NA.file_sha(a.approval), executor_checkout_head=git('rev-parse', 'HEAD'))
    NA.jdump(out / 'RELATION_PROBE_SUMMARY.json', summ)
    print(json.dumps({k: v for k, v in summ.items() if k != 'plan'}, indent=1))


def adapter_identity(rec, out):
    """Inference identity of a COMPLETE full-scope adapter only (a SMOKE_ONLY adapter never gets one, so it can never be
    bound into an evaluation manifest)."""
    if rec['scope'] != 'full' or not rec['trainer']['complete']:
        raise T.ContractError('only a complete full-scope adapter has an inference identity')
    return dict(method=rec['method'], adapter_sha256=rec['adapter']['adapter_sha256'],
                adapter_config_sha256=rec['adapter_config_sha256'], init_adapter_sha256=rec['init_adapter_sha256'],
                base_g_id=rec['base_g_id'], train_data_sha256=rec['train_data_sha256'],
                train_receipt_sha256=NA.file_sha(Path(out) / 'TRAIN_RECEIPT.json'), trainer_version=rec['trainer']['version'],
                adapter_path=str(Path(out) / 'adapter'))


def adapted_comparison(receipts, methods):
    """Two trained arms: the existing matched comparison. One arm (NAA v2.1 G0/G1 while G2 is NOT_RUN, researcher 12-03):
    G0 is the base manifest itself (byte-identical inputs, no adapter), so only completeness of the one G1 is checked."""
    if tuple(methods) != ('G1',):
        return T.validate_matched_comparison(receipts, methods)
    (r,) = receipts
    if r['method'] != 'G1' or r['scope'] != 'full' or not r['trainer']['complete']:
        raise T.ContractError('G0/G1 needs one complete full-scope G1 adapter')
    return dict(methods=['G0', 'G1'], G0='base Qwen35 on the byte-identical base requests of this manifest (no adapter)',
                G1_steps=r['trainer']['steps'], G1_tokens=r['trainer']['tokens'], G2='NOT_RUN')


def adapted_requests(rows, spec, decode, idents, receipts, methods=('G1', 'Gclean')):
    """Pure: G1/Gclean adapted Qwen35 on the byte-identical base requests (W4-E rule; researcher decision #6 B.6 same
    evidence). Every base row is kept (not_evaluable included) so all generators share one denominator."""
    if sorted(i['method'] for i in idents) != sorted(methods) or sorted(r['method'] for r in receipts) != sorted(methods):
        raise T.ContractError('exactly one adapter per method: ' + ','.join(methods))
    for k in ('init_adapter_sha256', 'base_g_id', 'trainer_version', 'adapter_config_sha256'):
        if len({i[k] for i in idents}) != 1:
            raise T.ContractError('adapters differ in ' + k)
    by_m = {r['method']: r for r in receipts}
    for i in idents:
        r = by_m[i['method']]
        if r['scope'] != 'full' or not r['trainer']['complete'] or r['adapter']['adapter_sha256'] != i['adapter_sha256']:
            raise T.ContractError(i['method'] + ': not a complete full-scope adapter of this receipt')
    comparison = adapted_comparison(receipts, methods)
    if tuple(sorted(methods)) == ('G1', 'G2'):
        # NAA v2.1: G2 - G1 is fair only with the same fit file, order, init, config, realised steps / LR and negative forwards
        comparison['reader_comparison'] = T.validate_reader_comparison(receipts)
    bindings, out_rows = {}, []
    for i in sorted(idents, key=lambda x: x['method']):
        bnd = M.adapted_binding(spec, i, decode)
        lab = bnd['label']
        bindings[lab] = bnd
        for r in rows:
            n = dict(r, model_label=lab, g_id=bnd['g_id'], logical_id=Q.logical_id(r['task_id'], r['arm'], lab),
                     input_from=r['request_sha256'])
            if r['status'] == 'ready':
                n['request_sha256'] = Q.physical_identity(bnd['g_id'], r['messages'], r['input_ids'], decode)
                n['trace'] = dict(r['trace'], generator_id=bnd['g_id'])
            n.pop('duplicate_of', None)
            out_rows.append(n)
    shas = [r['request_sha256'] for r in out_rows if r['status'] == 'ready']
    if len(set(shas)) != len(shas) or set(shas) & {r['request_sha256'] for r in rows}:
        raise T.ContractError('adapted requests collide with each other or with base requests')
    return bindings, out_rows, comparison


def cmd_manifest_adapted(a):
    """Dselect G1/Gclean manifest on the exact G0 base inputs (CPU; never an authorization)."""
    from metacom_pm.need_aware.runtime import lora as LORA
    from metacom_pm.need_aware.runtime.authorization import MANIFEST_PROTOCOL, manifest_sha256
    from metacom_pm.need_aware.runtime.budget import default_caps
    base, rows = NA.load_full(a.base_manifest_dir)
    if base['model_order'] != ['Qwen35']:
        raise SystemExit('adapted manifest reuses a base-Qwen35 manifest')
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    decode = base['bindings']['Qwen35']['decode']
    if spec.g_id != base['bindings']['Qwen35']['g_id'] or spec.decode(decode['max_new_tokens']) != decode:
        raise SystemExit('base binding changed since the base manifest')
    idents = [json.loads(Path(p).read_text()) for p in a.adapter_identity]
    receipts = []
    for i in idents:
        if NA.file_sha(Path(i['adapter_path']) / 'adapter.safetensors') != i['adapter_sha256']:
            raise SystemExit('adapter bytes differ from identity ' + i['method'])
        rec = Path(i['adapter_path']).parent / 'TRAIN_RECEIPT.json'
        if NA.file_sha(rec) != i['train_receipt_sha256']:
            raise SystemExit('training receipt differs from identity ' + i['method'])
        cfg = json.loads((Path(i['adapter_path']) / 'adapter.json').read_text())['config']
        if LORA.config_digest(cfg) != i['adapter_config_sha256']:
            raise SystemExit('actual adapter.json config differs from identity ' + i['method'])
        receipts.append(json.loads(rec.read_text()))
    bindings, out_rows, comparison = adapted_requests(rows, spec, decode, idents, receipts, methods=tuple(a.methods.split(',')))
    checkpoints = {f"Qwen35+{i['method']}": dict(base['checkpoints']['Qwen35'], adapter=dict(
        path=i['adapter_path'], sha256=i['adapter_sha256'], config_sha256=i['adapter_config_sha256'])) for i in idents}
    if set(checkpoints) != set(bindings):
        raise SystemExit('adapter labels differ between bindings and checkpoints')
    labels = sorted(bindings)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    dedupe = Q.deduplicate(out_rows)
    NA.jsonl(out / 'requests.private.jsonl', out_rows)
    NA.jsonl(out / 'requests.index.jsonl', [{k: r.get(k) for k in INDEX_FIELDS if r.get(k) is not None or k == 'request_sha256'}
                                            for r in out_rows])
    caps = default_caps(dedupe['physical_unique'], gpu_seconds=a.gpu_seconds, max_physical_calls=a.max_physical_calls,
                        per_model_gpu_seconds=a.per_model_gpu_seconds)
    caps.update(input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP, max_model_loads_per_model=2, teardown_seconds=10)
    m = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False,
             scope=a.scope,
             base_manifest_sha256=manifest_sha256(base), model_order=labels, bindings=bindings, checkpoints=checkpoints,
             runtime=base['runtime'], versions=dict(base['versions'], adapted_binding=M.ADAPTED_BINDING_VERSION), caps=caps,
             counts=dedupe, order_rule='model order, then base file order', adapter_identities={i['method']: i for i in idents},
             training_comparison=comparison, requests_file='requests.private.jsonl',
             requests_sha256=NA.file_sha(out / 'requests.private.jsonl'),
             requests=[{k: r.get(k) for k in ('logical_id', 'task_id', 'task_mode', 'persona_group', 'arm', 'model_label',
                                              'request_sha256', 'status', 'reason')
                        if r.get(k) is not None or k == 'request_sha256'} for r in out_rows],
             executor_checkout_head=git('rev-parse', 'HEAD'))
    m['scope_sha256'] = digest({k: m[k] for k in ('requests_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', m)
    print(json.dumps(dict(manifest_sha256=manifest_sha256(m), counts=dedupe, labels=labels), indent=1))


RERANK_BENCH_PROTOCOL = 'naa-rl-rerank-bench-approval-v1'


def shared_windows(store, rec, bge_tok):
    """The stored E0 candidate windows (dense order) with their texts, recomputed by the frozen window function."""
    by = {w.window_id: w for w in EV.windows(store.units, bge_tok)}
    dense = sorted(rec['candidates'], key=lambda c: c['dense_rank'])
    missing = [c['window_id'] for c in dense if c['window_id'] not in by]
    if missing:
        raise SystemExit('stored candidate windows cannot be rebuilt: ' + rec['task_id'])
    return [by[c['window_id']] for c in dense]


def bench_task(scorer, task, store, rec, wins, count_tokens, *, clock=time.monotonic, sync=lambda: None):
    """Score one task's 128 shared windows (texts rebuilt on CPU beforehand); timing + technical equivalence with the
    stored CPU fp32 S0 record."""
    before = scorer.tokens
    sync(); t0 = clock()
    sc = scorer.score(query_text(task), [w.text for w in wins])
    sync(); sec = clock() - t0
    new = {w.window_id: x for w, x in zip(wins, sc)}
    eq = S.equivalence(rec, new)
    s0 = RL.provide('method', 'A', task, store, count_tokens=count_tokens, supply_record=rec)
    alt = dict(task_id=task.task_id, selector_id='S1', adapter_sha256='0' * 64, candidate_digest=RL.candidate_digest(rec),
               scores=sorted(new.items()))
    s1 = RL.provide('method', 'F', task, store, count_tokens=count_tokens, supply_record=rec, score_record=alt)
    return dict(task_id=task.task_id, seconds=round(sec, 4), tokens=scorer.tokens - before, windows=len(wins),
                pack_equal=s0.delivered_ids() == s1.delivered_ids(), **eq)


def cmd_rerank_bench(a):
    """GPU batched reranking: throughput of S0 and of the S1/S2 path (base + merged LoRA) + equivalence with the
    stored CPU fp32 E0 scores. Refuses before any lock / device access without a bound approval."""
    import fcntl
    from metacom_pm.need_aware.runtime.authorization import executor_clean
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no rerank-bench approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    ids = Path(a.task_ids).read_text().split()
    configs = a.configs.split(',')
    checks = dict(protocol=ap.get('protocol') == RERANK_BENCH_PROTOCOL, authorized=ap.get('authorized') is True,
                  head=ap.get('executor_checkout_head') == git('rev-parse', 'HEAD'), clean=executor_clean(ROOT)['clean'],
                  tasks=ap.get('task_ids_sha256') == NA.file_sha(a.task_ids), configs=ap.get('configs') == configs,
                  seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                  evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))
    if not all(checks.values()):
        raise SystemExit('rerank-bench approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('bench output exists; no silent restart')
    out.mkdir(parents=True)
    tasks = {t.task_id: t for t in load_runtime(Path(a.tasks))}
    smap, cache = stores(a.store_root)
    recs = {t: json.loads((Path(a.supply_out) / 'e0' / f'{t}.json').read_text()) for t in ids}
    from transformers import AutoTokenizer
    bge_tok = AutoTokenizer.from_pretrained(NA.BGE_PATH, local_files_only=True)
    t_cpu = time.monotonic()
    wins = {t: shared_windows(cache.get(smap[t]), recs[t], bge_tok) for t in ids}          # CPU, before the GPU lock
    cpu_windows_s = round(time.monotonic() - t_cpu, 1)
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=30., close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()), guard_every=1,
                         on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForCausalLM
    from metacom_pm.need_aware.runtime import lora as LORA
    tok = AutoTokenizer.from_pretrained(a.reranker, padding_side='left', local_files_only=True)
    count = deploy_counter()
    results, stop = {}, None
    log = open(out / 'bench.jsonl', 'a')
    try:
        for cfg in configs:                       # e.g. S0:fp32:32  or  S12:bf16:64 (S1/S2 path = base + merged LoRA)
            path, dtype, batch = cfg.split(':')
            dt = dict(fp32=torch.float32, bf16=torch.bfloat16)[dtype]
            guard.check()
            l0 = time.monotonic()
            model = AutoModelForCausalLM.from_pretrained(a.reranker, dtype=dt, local_files_only=True).eval()
            merged = None
            if path == 'S12':                     # zero-initialised LoRA (B = 0) merged: identical weights, real code path
                LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=8, alpha=16, seed=17)
                tmp = out / f'zero_adapter_{dtype}'
                meta = LORA.save(tmp, model, dict(suffixes=['q_proj', 'v_proj'], r=8, alpha=16, seed=17))
                model = AutoModelForCausalLM.from_pretrained(a.reranker, dtype=dt, local_files_only=True).eval()
                merged = LORA.merge(model, tmp, expected_sha256=meta['adapter_sha256'],
                                    expected_config_sha256=LORA.config_digest(meta['config']))
            model = model.to('cuda:0')
            load_s = time.monotonic() - l0
            torch.cuda.reset_peak_memory_stats()
            scorer = S.BatchReranker(model, tok, device='cuda:0', batch=int(batch))
            rows = []
            for tid in ids:
                guard.check()
                r = bench_task(scorer, tasks[tid], cache.get(smap[tid]), recs[tid], wins[tid], count,
                               sync=torch.cuda.synchronize)
                r['config'] = cfg
                rows.append(r); log.write(json.dumps(r) + '\n'); log.flush()
            sec = [r['seconds'] for r in rows]
            results[cfg] = dict(tasks=len(rows), load_s=round(load_s, 1), seconds_total=round(sum(sec), 1),
                                seconds_per_task=dict(p50=pct(sec, .5), p95=pct(sec, .95), max=max(sec)),
                                tokens_per_s=round(sum(r['tokens'] for r in rows) / sum(sec)),
                                peak_reserved_GiB=round(torch.cuda.max_memory_reserved() / 2 ** 30, 2),
                                max_abs_diff_vs_cpu_fp32=max(r['max_abs_diff'] for r in rows),
                                top15_set_equal=sum(r['top_set_equal'] for r in rows),
                                top15_order_equal=sum(r['top_order_equal'] for r in rows),
                                pack_equal=sum(r['pack_equal'] for r in rows), merged_adapter=merged)
            del model, scorer; torch.cuda.empty_cache()
    except T.TrainStop as exc:
        stop = exc.reason
    finally:
        log.close()
    cfgx = config()
    f = cfgx['data']['personamem_v2']['formal_target']
    est = {k: dict(formal_tasks=f, hours_per_selector=round(f * v['seconds_per_task']['p50'] / 3600, 2),
                   hours_S0_S1_S2=round(3 * f * v['seconds_per_task']['p50'] / 3600, 2),
                   hours_S0_S1_S2_p95=round(3 * f * v['seconds_per_task']['p95'] / 3600, 2)) for k, v in results.items()}
    rec = dict(protocol='naa-rl-rerank-bench-v1', approval_sha256=NA.file_sha(a.approval), stop=stop or 'done',
               results=results, full_test_estimate=est, gpu_wall_seconds=round(time.monotonic() - t_lock, 1),
               cpu_window_rebuild_s=cpu_windows_s,
               executor_checkout_head=git('rev-parse', 'HEAD'), command=list(sys.argv),
               note='S1/S2 = base + merged LoRA (zero-init here: identical weights, so equal cost and equal scores to S0 '
                    'on the same device/dtype); stored CPU fp32 E0 records are the S0 reference')
    NA.jdump(out / 'RERANK_BENCH.json', rec)
    print(json.dumps(dict(results=results, full_test_estimate=est), indent=1))


MEMADAPTER_ROOT = '/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/external/MemAdapter-6b517dc9'


def _cmp_versions(ma, stage):
    from metacom_pm.need_aware.agent import memadapter_bridge as MB
    return dict(rl=RL.RL_VERSION, bridge=MB.identity(ma), stage=stage, protocol=RL.MCQ, request=Q.REQUEST_VERSION,
                binding=M.BINDING_VERSION)


def _cmp_write(out, rows, spec, versions, max_new_tokens, a, scope, extra):
    out.mkdir(parents=True, exist_ok=True)
    if a.gpu_seconds:
        msha, dedupe = runner_manifest(out, rows, ['Qwen35'], {'Qwen35': spec}, versions, max_new_tokens, a, scope)
    else:
        NA.jsonl(out / 'requests.private.jsonl', rows); msha, dedupe = None, Q.deduplicate(rows)
    toks = [len(r['input_ids']) for r in rows if 'input_ids' in r]
    s = dict(protocol='naa-rl-memadapter-requests-v1', scope=scope, counts=dedupe, max_new_tokens=max_new_tokens,
             input_tokens=dict(p50=pct(toks, .5), p95=pct(toks, .95), max=max(toks) if toks else None),
             runner_manifest_sha256=msha, **extra)
    NA.jdump(out / 'SUMMARY.json', s)
    return s


def cmd_memadapter_materialize(a):
    """Same frozen top-k memories for every arm: M0 = our G0 WP3 rendering (64-token short MCQ), MA stage 1 =
    official counterfactual induction (4,096 tokens). Two request sets because the decodes differ."""
    from metacom_pm.need_aware.agent import memadapter_bridge as MB
    ma = MB.load(a.memadapter_root)
    tasks = {t.task_id: t for t in load_runtime(Path(a.tasks))}
    ids = Path(a.task_ids).read_text().split()
    smap, cache = stores(a.store_root)
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(spec)
    count = deploy_counter()
    m0, s1, frozen, units_n, skipped = [], [], [], [], []
    for tid in ids:
        t, store = tasks[tid], cache.get(smap[tid])
        rec = json.loads((Path(a.supply_out) / 'e0' / f'{tid}.json').read_text())
        units = MB.topk_units(rec, store, a.k)
        try:
            b = RL.provide('diag', f'X:top{a.k}', t, store, count_tokens=count,
                           explicit=dict(material_id=f'top{a.k}:{tid}', task_id=tid, source_ids=[u.unit_id for u in units]))
        except RL.NotEvaluable as exc:
            skipped.append(dict(task_id=tid, reason=str(exc))); continue
        units_n.append(len(units))
        frozen.append(dict(task_id=tid, k=a.k, unit_ids=[u.unit_id for u in units]))
        msgs = RL.render(t, store, b, RL.MCQ)
        d64 = spec.decode(RL.SP.MAX_NEW_TOKENS); ids0 = native.chat_ids(msgs)
        m0.append(Q.make(t, f'cmp:M0_top{a.k}', spec, msgs, ids0, d64, RL.trace(b, reader_id='G0', protocol=RL.MCQ),
                         M.capacity(ids0, d64), _cmp_versions(ma, 'M0')))
        mems = MB.memories(units)
        msgs1 = MB.stage1(ma, mems)
        d1 = spec.decode(MB.JSON_STAGE_MAX_NEW_TOKENS); ids1 = native.chat_ids(msgs1)
        m1 = Q.make(t, 'cmp:MA_s1', spec, msgs1, ids1, d1, dict(memory_ids=[x['memory_id'] for x in mems],
                                                                 unit_ids=[u.unit_id for u in units]),
                    M.capacity(ids1, d1), _cmp_versions(ma, 'stage1'))
        s1.append(m1)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    NA.jsonl(out / 'frozen_memories.private.jsonl', frozen)
    extra = dict(tasks=len(ids), k=a.k, not_evaluable=len(skipped), not_evaluable_reasons=dict(Counter(x['reason'] for x in skipped)),
                 units=dict(p50=pct(units_n, .5), min=min(units_n), max=max(units_n)),
                 frozen_sha256=NA.file_sha(out / 'frozen_memories.private.jsonl'))
    r0 = _cmp_write(out / 'M0', m0, spec, _cmp_versions(ma, 'M0'), RL.SP.MAX_NEW_TOKENS, a, 'cmp M0 (G0, same top-k)', extra)
    r1 = _cmp_write(out / 'MA_s1', s1, spec, _cmp_versions(ma, 'stage1'), MB.JSON_STAGE_MAX_NEW_TOKENS, a,
                    'cmp MemAdapter stage 1 (official prompt, G0 backbone)', extra)
    print(json.dumps(dict(M0=r0, MA_s1=r1), indent=1)[:2500])


def cmd_memadapter_next(a):
    """Stage 2 (or 3) requests from the previous stage's exported outputs. A length stop or an output the official
    parser/validator rejects is a method failure for that task (recorded; no retry, no repair)."""
    from metacom_pm.need_aware.agent import memadapter_bridge as MB
    ma = MB.load(a.memadapter_root)
    tasks = {t.task_id: t for t in load_runtime(Path(a.tasks))}
    smap, cache = stores(a.store_root)
    frozen = {r['task_id']: r for r in read_jsonl(a.frozen)}
    prev = {r['task_id']: r for r in read_jsonl(a.previous)}
    spec = M.bind_inventory(M.MODELS['Qwen35'], a.inventory); native = M.NativeTokenizer(spec)
    rows, failures = [], []
    stage = a.stage
    dec = spec.decode(MB.JSON_STAGE_MAX_NEW_TOKENS if stage == 2 else RL.SP.MAX_NEW_TOKENS)
    for tid, fr in sorted(frozen.items()):
        p = prev.get(tid)
        if p is None or p.get('status') not in (None, 'completed'):
            failures.append(dict(task_id=tid, stage=stage - 1, reason='previous stage not completed')); continue
        if p.get('finish_reason') == 'length':
            failures.append(dict(task_id=tid, stage=stage - 1, reason='length stop at the official output cap')); continue
        t, store = tasks[tid], cache.get(smap[tid])
        by = store.by_id()
        mems = MB.memories([by[x] for x in fr['unit_ids']])
        try:
            msgs = (MB.stage2 if stage == 2 else MB.stage3)(ma, MB.current_query(t), mems, p['output'])
        except MB.StageFailure as exc:
            failures.append(dict(task_id=tid, stage=stage - 1, reason=str(exc)[:200])); continue
        ids = native.chat_ids(msgs)
        rows.append(Q.make(t, f'cmp:MA_s{stage}', spec, msgs, ids, dec, dict(memory_ids=[x['memory_id'] for x in mems]),
                           M.capacity(ids, dec), _cmp_versions(ma, f'stage{stage}')))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    NA.jsonl(out / 'failures.jsonl', failures)
    r = _cmp_write(out, rows, spec, _cmp_versions(ma, f'stage{stage}'), dec['max_new_tokens'], a,
                   f'cmp MemAdapter stage {stage}', dict(previous_sha256=NA.file_sha(a.previous), failures=len(failures),
                                                         failure_reasons=dict(Counter(f['reason'][:40] for f in failures))))
    print(json.dumps(r, indent=1))


def verify_frozen_requests(rows, *, inventory, store_root=None, count=None):
    """B-side verification of another line's frozen requests before binding them to the runner (nothing is rewritten):
    identity hash, native input ids, decode and binding, capacity, and -- when the store root is given -- the messages
    re-rendered by B from the recorded delivered units plus the native evidence cap."""
    from metacom_pm.need_aware.agent import arms_wp3 as W3
    from metacom_pm.need_aware.agent import behavior as Bh
    labels = sorted({r['model_label'] for r in rows})
    binds = {x: M.bind_inventory(M.MODELS[x], inventory) for x in labels}
    natives = {x: M.NativeTokenizer(M.MODELS[x]) for x in labels}
    smap, cache = stores(store_root) if store_root else ({}, None)
    count = count or deploy_counter()
    bad, stats = Counter(), Counter()
    seen = set()
    for r in rows:
        b = binds[r['model_label']]
        dec = r['decode'] if isinstance(r['decode'], dict) else None
        ok = dict(status=r['status'] == 'ready', unique=r['logical_id'] not in seen, g_id=r['g_id'] == b.g_id,
                  decode=dec == b.decode(dec['max_new_tokens']) if dec else False,
                  input_ids=list(r['input_ids']) == natives[r['model_label']].chat_ids(r['messages']),
                  identity=r['request_sha256'] == Q.physical_identity(b.g_id, r['messages'], r['input_ids'], r['decode']),
                  capacity=M.capacity(r['input_ids'], r['decode'])['fits'])
        seen.add(r['logical_id'])
        if cache is not None and isinstance(r.get('trace'), dict):
            t = r['trace']; ids = t.get('delivered_source_ids', t.get('delivered_ids')) or []
            store = cache.get(smap[r['task_id']]); by = store.by_id()
            units = sorted((by[x] for x in ids), key=lambda u: u.order) if all(x in by for x in ids) else None
            ok['units_in_store'] = units is not None
            if units is not None:
                task = _SlotTask(r, store)
                want = (Bh.mcq_messages('NoMem', task, store, None)[0] if not units
                        else W3.messages(task, store, R.render(units, 'raw')))
                ok['b_render'] = want == r['messages']
                ok['native_evidence_cap'] = RL.native_tokens(units, count) <= RL.BUDGET
        for k, v in ok.items():
            stats[k] += bool(v)
            if not v:
                bad[k] += 1
    return dict(rows=len(rows), checks=dict(stats), failures=dict(bad), passed=not bad)


class _SlotTask:
    """The task fields the WP3 layout reads, recovered from the frozen request (current turns, query, options)."""
    def __init__(self, row, store):
        msgs = row['messages']
        self.task_id, self.persona_group, self.task_mode = row['task_id'], row['persona_group'], 'mcq'
        self.current_messages = [dict(m) for m in msgs[1:-1]]
        last = msgs[-1]['content']
        q = last.split('\n\nCurrent request from the user:\n', 1)[1]
        from metacom_pm.need_aware.data.prompts import RECALL_SUFFIX
        self.user_query = q.split(RECALL_SUFFIX, 1)[0]
        import re
        from metacom_pm.need_aware.data import short_protocol as SPx
        block = last.split('Please choose the best answer from the following options:\n\n', 1)[1]
        block = block.rsplit('\n\n' + SPx.SHORT_SUFFIX, 1)[0]
        self.options = [dict(id=part[0], text=part[3:]) for part in re.split(r'\n(?=[BCD]\. )', block)]


def cmd_bind_requests(a):
    """Verify a frozen request file (another line's) and write a W3-compatible runner manifest that runs it unchanged."""
    rows = read_jsonl(a.requests)
    for r in rows:                                    # tolerate dict fields serialised as JSON-looking strings
        for k in ('decode', 'trace', 'capacity', 'versions'):
            if isinstance(r.get(k), str):
                import ast
                r[k] = ast.literal_eval(r[k])
    v = verify_frozen_requests(rows, inventory=a.inventory, store_root=a.store_root)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    NA.jdump(out / 'BIND_VERIFY.json', dict(v, requests=a.requests, requests_sha256=NA.file_sha(a.requests)))
    if not v['passed']:
        raise SystemExit('frozen requests failed B verification: ' + json.dumps(v['failures']))
    labels = sorted({r['model_label'] for r in rows})
    binds = {x: M.bind_inventory(M.MODELS[x], a.inventory) for x in labels}
    mnt = rows[0]['decode']['max_new_tokens']
    versions = dict(rows[0]['versions'], bound_by='B', bound_from=a.requests)
    msha, dedupe = runner_manifest(out, rows, labels, binds, versions, mnt, a, a.scope)
    print(json.dumps(dict(verify=v, manifest_sha256=msha, counts=dedupe), indent=1))


E0_GPU_PROTOCOL = 'naa-rl-e0-gpu-approval-v1'


def cmd_supply_gpu_prepare(a):
    """CPU half of E0 supply, identical to naa_wp3 supply up to the 128 dense candidates (BGE on CPU, same window
    function / vectors cache); tasks that already have an E0 record in --existing are skipped (CPU results kept)."""
    import naa_wp3 as W
    from transformers import AutoTokenizer
    from metacom_pm.need_aware.agent.retrieval import BGEEncoder, BGE_QUERY_PREFIX
    tasks = {t.task_id: t for t in load_runtime(Path(a.tasks))}
    smap, cache = stores(a.store_root)
    done = set()
    for d in (a.existing or '').split(','):
        if d:
            done |= {p.stem for p in (Path(d) / 'e0').glob('*.json')}
    ids = [x for x in Path(a.task_ids).read_text().split() if x not in done]
    out = Path(a.out); (out / 'staged').mkdir(parents=True, exist_ok=True)
    bge_tok = AutoTokenizer.from_pretrained(NA.BGE_PATH, local_files_only=True)
    enc = BGEEncoder(NA.BGE_PATH, threads=a.threads)
    wv = W.WindowVectors(out / 'window_vectors', bge_tok, enc)
    for tid in ids:
        dest = out / 'staged' / f'{tid}.json'
        if dest.exists():
            continue
        t = tasks[tid]; store = cache.get(smap[tid]); q = query_text(t)
        c0 = time.monotonic()
        wins, vecs = wv.get(store)
        qv = enc.encode([BGE_QUERY_PREFIX + q])[0]
        cand = EV.dense_candidates(wins, vecs, qv)
        rec = dict(task_id=tid, store_id=store.store_id, window_spec=wv.spec, windows_total=len(wins), query=q,
                   candidates=[dict(window_id=w.window_id, lo=w.lo, hi=w.hi, dense_rank=i, text=w.text) for i, w in enumerate(cand)],
                   cpu_seconds=dict(windows_dense=round(time.monotonic() - c0, 3)))
        tmp = dest.with_suffix('.tmp'); tmp.write_text(json.dumps(rec)); tmp.replace(dest)
    staged = sorted(p.stem for p in (out / 'staged').glob('*.json'))
    NA.jdump(out / 'STAGE_DONE.json', dict(staged=len(staged), skipped_existing=len(done & set(Path(a.task_ids).read_text().split())),
                                           staged_ids_sha256=digest(staged), utc=time.time()))
    print(json.dumps(dict(staged=len(staged), skipped_existing=len(done))))


def rerank_staged(scorer, staged_files, out_e0, *, guard=lambda: None, sync=lambda: None, device='cpu', dtype='fp32'):
    """Score every staged task exactly as naa_wp3 supply does (same tie-break, 6-decimal stored scores)."""
    Path(out_e0).mkdir(parents=True, exist_ok=True)
    n = 0
    for f in staged_files:
        guard()
        st = json.loads(Path(f).read_text())
        dest = Path(out_e0) / f"{st['task_id']}.json"
        if dest.exists():
            continue
        cand = st['candidates']
        before = scorer.tokens
        sync(); c1 = time.monotonic()
        scores = scorer.score(st['query'], [c['text'] for c in cand])
        sync(); c2 = time.monotonic()
        ranked = sorted(zip(scores, range(len(cand))), key=lambda x: (-x[0], cand[x[1]]['lo'], cand[x[1]]['window_id']))
        rec = dict(task_id=st['task_id'], store_id=st['store_id'], supply=EV.SUPPLY_VERSION, window_spec=st['window_spec'],
                   reranker=EV.RERANKER_ID, instruction_sha256=hashlib.sha256(EV.RERANK_INSTRUCTION.encode()).hexdigest(),
                   windows_total=st['windows_total'],
                   candidates=[dict(window_id=cand[i]['window_id'], lo=cand[i]['lo'], hi=cand[i]['hi'], dense_rank=i,
                                    rerank_score=round(s, 6)) for s, i in ranked],
                   cpu_seconds=dict(windows_dense=st['cpu_seconds']['windows_dense'], rerank=round(c2 - c1, 3)),
                   rerank_tokens=scorer.tokens - before, scorer=dict(name='BatchReranker', device=device, dtype=dtype,
                                                                     batch=scorer.batch))
        tmp = dest.with_suffix('.tmp'); tmp.write_text(json.dumps(rec)); tmp.replace(dest)
        n += 1
    return n


def cmd_supply_gpu_check(a):
    """CPU interface check: the GPU rerank code path run on CPU fp32 for tasks that already have a naa_wp3 CPU record."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    torch.set_num_threads(a.threads)
    tok = AutoTokenizer.from_pretrained(a.reranker, padding_side='left', local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(a.reranker, dtype=torch.float32, local_files_only=True).eval()
    scorer = S.BatchReranker(model, tok, device='cpu', batch=16)
    files = [Path(a.stage) / 'staged' / f'{t}.json' for t in a.ids.split(',')]
    out = Path(a.out); rerank_staged(scorer, files, out / 'e0')
    res = {}
    for t in a.ids.split(','):
        mine = json.loads((out / 'e0' / f'{t}.json').read_text())
        ref = next(json.loads(p.read_text()) for d in a.existing.split(',') for p in [Path(d) / 'e0' / f'{t}.json'] if p.exists())
        same_fields = all(mine[k] == ref[k] for k in ('task_id', 'store_id', 'supply', 'window_spec', 'reranker',
                                                         'instruction_sha256', 'windows_total'))
        order = [c['window_id'] for c in mine['candidates']] == [c['window_id'] for c in ref['candidates']]
        dense = sorted((c['window_id'], c['dense_rank']) for c in mine['candidates']) == sorted((c['window_id'], c['dense_rank'])
                                                                                                for c in ref['candidates'])
        rs = {c['window_id']: c['rerank_score'] for c in ref['candidates']}
        res[t] = dict(header_fields_equal=same_fields, dense_candidates_equal=dense, rerank_order_equal=order,
                      max_abs_score_diff=max(abs(c['rerank_score'] - rs[c['window_id']]) for c in mine['candidates']))
    NA.jdump(out / 'SUPPLY_GPU_CPU_CHECK.json', res); print(json.dumps(res, indent=1))


def cmd_supply_gpu_rerank(a):
    """GPU fp32 rerank of staged tasks (decision #4 一.2). Refuses before lock/device without a bound approval."""
    import fcntl
    from metacom_pm.need_aware.runtime.authorization import executor_clean
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no E0 GPU approval: refused (CPU preparation only)')
    ap = json.loads(Path(a.approval).read_text())
    staged = sorted((Path(a.stage) / 'staged').glob('*.json'))
    staged_ids = [p.stem for p in staged]
    checks = dict(protocol=ap.get('protocol') == E0_GPU_PROTOCOL, authorized=ap.get('authorized') is True,
                  head=ap.get('executor_checkout_head') == git('rev-parse', 'HEAD'), clean=executor_clean(ROOT)['clean'],
                  staged=ap.get('staged_ids_sha256') == digest(staged_ids), dtype=ap.get('dtype') == 'fp32',
                  seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                  evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))
    if not all(checks.values()):
        raise SystemExit('E0 GPU approval does not bind this run: refused ' + json.dumps(checks))
    out = Path(a.out)
    if out.exists():
        raise SystemExit('output exists; no silent restart')
    out.mkdir(parents=True)
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    safe_storage_guard(out)
    lock = open(TRAIN_LOCK, 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    t_lock = time.monotonic()
    safe_device_guard(initial=True)
    guard = T.TrainGuard(started=t_lock, max_seconds=ap['max_gpu_seconds'], save_reserve=20., close_reserve=10.,
                         storage=lambda: safe_storage_guard(out), device=lambda: safe_device_guard(own_pid=os.getpid()),
                         guard_every=10, on_kill=lambda: NA.jdump(out / 'HARD_KILL.json', dict(utc=time.time())))
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(a.reranker, padding_side='left', local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(a.reranker, dtype=torch.float32, local_files_only=True).eval().to('cuda:0')
    scorer = S.BatchReranker(model, tok, device='cuda:0', batch=32)
    stop = None
    try:
        n = rerank_staged(scorer, staged, out / 'e0', guard=guard.check, sync=torch.cuda.synchronize, device='cuda:0')
    except T.TrainStop as exc:
        stop, n = exc.reason, len(list((out / 'e0').glob('*.json')))
    NA.jdump(out / 'SUPPLY_GPU_DONE.json', dict(scored=len(list((out / 'e0').glob('*.json'))), staged=len(staged), stop=stop or 'done',
                                                gpu_wall_seconds=round(time.monotonic() - t_lock, 1), dtype='fp32', batch=32,
                                                peak_reserved_GiB=round(torch.cuda.max_memory_reserved() / 2 ** 30, 2),
                                                approval_sha256=NA.file_sha(a.approval), executor_checkout_head=git('rev-parse', 'HEAD')))


def cmd_train_selector(a):
    """S1/S2: refuses without approval. The GPU body is added only after the selector inventory fixes the target
    modules in the joint execution config (plan: 'verify actual text linear modules before approval')."""
    if not a.approval or not Path(a.approval).is_file():
        raise SystemExit('no resource-learning training approval: refused (CPU preparation only)')
    raise SystemExit('selector GPU training body not enabled: target modules are fixed in the joint execution config first')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    i = s.add_parser('inventory'); i.add_argument('--out', required=True); i.add_argument('--inventory', default=INV)
    i.add_argument('--reranker', default=RERANKER_PATH)
    i.add_argument('--plan-commit', default='a8852ac157f94f619dae5485e7b60eb0d3fbb936')
    e = s.add_parser('estimate'); e.add_argument('--out', required=True)
    ps = s.add_parser('prepare-stores')
    for x in ('--runtime-root', '--tasks', '--out'):
        ps.add_argument(x, required=True)
    ps.add_argument('--threads', type=int, default=16)
    m = s.add_parser('materialize')
    for x in ('--tasks', '--store-root', '--arms', '--out'):
        m.add_argument(x, required=True)
    m.add_argument('--supply-out'); m.add_argument('--direct'); m.add_argument('--explicit')
    m.add_argument('--models', default='Qwen35,G0e'); m.add_argument('--protocol', default=RL.MCQ, choices=RL.PROTOCOLS)
    m.add_argument('--forbidden-owners', help='required for screen:* arms')
    m.add_argument('--pack-rule', default='native_render', choices=RL.PACK_RULES,
                   help='native_render (researcher 12-02, default) | wp3_estimator (historical WP3 identity only)')
    m.add_argument('--inventory', default=INV)
    for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
        m.add_argument(x, type=int, help='with --gpu-seconds: also write the W3-compatible MANIFEST.json (never an approval)')
    mt = s.add_parser('materialize-targets')
    for x in ('--targets', '--forbidden-owners', '--out'):
        mt.add_argument(x, required=True)
    mt.add_argument('--store-root'); mt.add_argument('--tasks'); mt.add_argument('--inventory', default=INV)
    mt.add_argument('--max-new-tokens', type=int, default=TARGET_MAX_NEW_TOKENS)
    for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
        mt.add_argument(x, type=int)
    mg = s.add_parser('materialize-guidance', help='NAA v2.1 PR #69 s4.2: H0/H1/H2 Qwen35 (+ optional H3 27B) requests')
    for x in ('--views', '--forbidden-owners', '--out'):
        mg.add_argument(x, required=True)
    mg.add_argument('--forbidden-families'); mg.add_argument('--expect-views', type=int); mg.add_argument('--h3', action='store_true')
    mg.add_argument('--inventory', default=INV); mg.add_argument('--max-new-tokens', type=int, default=TARGET_MAX_NEW_TOKENS)
    mg.add_argument('--conditions', default='H0,H1,H2', help='fixed per run; the PR #69 expansion uses H0,H2')
    mg.add_argument('--h3-views', help='file of view ids: the fixed 27B subset (decided before any generation)')
    mp = s.add_parser('materialize-preflight', help='NAA v2.1 PR #69 s4.2: Cdev preflight40 G0 + no-memory control requests')
    for x in ('--materials', '--call-index', '--subsets', '--out'):
        mp.add_argument(x, required=True)
    mp.add_argument('--inventory', default=INV)
    for sp in (mg, mp):
        for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
            sp.add_argument(x, type=int)
    cf = s.add_parser('compile-fit-v21', help='NAA v2.1 G1 mixed fit from A admitted candidates (CPU; --plan-only = upper bound, no fit)')
    for x in ('--candidates', '--out'):
        cf.add_argument(x, required=True)
    for x in ('--views', '--normal-inputs', '--sealed'):
        cf.add_argument(x, nargs='+', required=True)
    cf.add_argument('--support-fit'); cf.add_argument('--support-ids'); cf.add_argument('--support-plan-n', type=int, default=20)
    cf.add_argument('--forbidden-owners'); cf.add_argument('--forbidden-families'); cf.add_argument('--plan-only', action='store_true')
    cf.add_argument('--inventory', default=INV)
    vf = s.add_parser('verify-fit-v21', help='NAA v2.1 B verification of A final mixed G1 fit + actual tokens/steps/memory/T1 budget (CPU)')
    for x in ('--fit', '--out', '--smoke-receipt'):
        vf.add_argument(x, required=True)
    for x in ('--views', '--normal-inputs', '--sealed'):
        vf.add_argument(x, nargs='+', required=True)
    for x in ('--revisions', '--human-review', '--ai-review', '--review-packets', '--support', '--support-review'):
        vf.add_argument(x, nargs='*', default=[])
    vf.add_argument('--forbidden-owners'); vf.add_argument('--forbidden-families'); vf.add_argument('--inventory', default=INV)
    vf.add_argument('--t1-cap', type=float, default=1200.); vf.add_argument('--require-natural', action='store_true')
    lr = s.add_parser('materialize-length-recovery', help='NAA v2.1 bounded 384->1024 re-run of sealed length-stopped natural outputs')
    lr.add_argument('--qwen-seals', nargs='+', required=True); lr.add_argument('--h3-seal'); lr.add_argument('--out', required=True)
    lr.add_argument('--expect-qwen', type=int); lr.add_argument('--expect-h3', type=int); lr.add_argument('--inventory', default=INV)
    for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
        lr.add_argument(x, type=int)
    lp = s.add_parser('length-recovery-report', help='NAA v2.1 prefix relation of each 1024 re-run to its sealed 384 output (CPU)')
    lp.add_argument('--map', required=True); lp.add_argument('--out', required=True)
    lp.add_argument('--original-seals', nargs='+', required=True); lp.add_argument('--recovery-seals', nargs='+', required=True)
    md = s.add_parser('materialize-dev-natural', help='NAA v2.1 G0 natural dev requests (R0/R1) for the G0/G1 comparison')
    md.add_argument('--dev', nargs='+', required=True); md.add_argument('--out', required=True); md.add_argument('--fit-families')
    md.add_argument('--expect', type=int); md.add_argument('--inventory', default=INV)
    md.add_argument('--max-new-tokens', type=int, default=TARGET_MAX_NEW_TOKENS)
    for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
        md.add_argument(x, type=int)
    fr = s.add_parser('format-report'); fr.add_argument('--predictions', required=True); fr.add_argument('--out', required=True)
    pr = s.add_parser('plumbing-reader')
    for x in ('--tasks', '--store-root', '--out'):
        pr.add_argument(x, required=True)
    pr.add_argument('--budget', type=int, default=EV.NATIVE_BUDGET); pr.add_argument('--limit', type=int, default=80)
    cr = s.add_parser('check-reader'); cr.add_argument('--fit', required=True); cr.add_argument('--out', required=True)
    cr.add_argument('--store-root'); cr.add_argument('--tasks'); cr.add_argument('--forbidden-owners')
    cr.add_argument('--plan', choices=['v1', 'v21'], default='v1', help='v21 = explicit NAA v2.1 G1/G2 entry')
    cr.add_argument('--max-seq', type=int, default=MAX_TRAIN_SEQUENCE,
                    help='effective 12,000 (researcher 12-02); 4096 only as the legacy diagnostic comparison')
    ma = s.add_parser('manifest-adapted'); ma.add_argument('--base-manifest-dir', required=True)
    ma.add_argument('--adapter-identity', nargs='+', required=True); ma.add_argument('--out', required=True)
    ma.add_argument('--gpu-seconds', type=float, default=6000); ma.add_argument('--per-model-gpu-seconds', type=float)
    ma.add_argument('--max-physical-calls', type=int); ma.add_argument('--inventory', default=INV)
    ma.add_argument('--methods', default='G1,Gclean', help='G1,G2 for NAA v2.1 (adds the strict reader comparison); G1 = G0/G1')
    ma.add_argument('--scope', default='NAA resource learning Dselect: G1/Gclean adapted Qwen35 on the byte-identical G0 inputs')
    cm = s.add_parser('check-matched'); cm.add_argument('--fit-g1', required=True); cm.add_argument('--fit-clean', required=True)
    cm.add_argument('--check-g1', required=True); cm.add_argument('--check-clean', required=True); cm.add_argument('--out', required=True)
    cr.add_argument('--smoke-receipt', help='TRAIN_RECEIPT.json of the 8k smoke (steps.jsonl beside it): adds smoke_budget')
    cr.add_argument('--inventory', default=INV)
    cr.add_argument('--deploy-min', type=int, default=6000, help='evidence tokens counted as deployment-length (report only)')
    cs = s.add_parser('check-selector')
    for x in ('--fit', '--store-root', '--supply-out', '--out'):
        cs.add_argument(x, required=True)
    cs.add_argument('--forbidden-owners')
    tr = s.add_parser('train-reader')
    for x in ('--fit', '--out'):
        tr.add_argument(x, required=True)
    tr.add_argument('--method', required=True, choices=T.READER_METHODS)
    tr.add_argument('--plan', choices=['v1', 'v21'], default='v1')
    tr.add_argument('--approval'); tr.add_argument('--store-root'); tr.add_argument('--tasks'); tr.add_argument('--forbidden-owners')
    tr.add_argument('--save-reserve', type=float, default=180.); tr.add_argument('--inventory', default=INV)
    tr.add_argument('--smoke-cycle', action='store_true', help='scope=smoke only: cycle the rows to 20 x accumulation')
    tr.add_argument('--smoke-plan-rows', type=int, default=3000, help='rows of the intended full run (sets warmup)')
    pb = s.add_parser('reader-probe', help='NAA v2.1 ranking-signal diagnostic (GPU, approval-gated, no optimizer step)')
    for x in ('--fit', '--out'):
        pb.add_argument(x, required=True)
    pb.add_argument('--approval'); pb.add_argument('--store-root'); pb.add_argument('--tasks'); pb.add_argument('--forbidden-owners')
    pb.add_argument('--pairs', type=int, default=32); pb.add_argument('--ids'); pb.add_argument('--adapter')
    pb.add_argument('--plan', choices=['v1', 'v21'], default='v21'); pb.add_argument('--inventory', default=INV)
    rp = s.add_parser('relation-probe', help='PR77 M0 2/4-cell relation likelihood diagnostic (GPU approval-gated; --plan-only CPU)')
    for x in ('--groups', '--out'):
        rp.add_argument(x, required=True)
    rp.add_argument('--approval'); rp.add_argument('--adapter', action='append', help='COMPLETE adapter dir (G0 always first)')
    rp.add_argument('--forbidden-families'); rp.add_argument('--forbidden-owners'); rp.add_argument('--plan-only', action='store_true')
    rp.add_argument('--equivalence-groups', type=int, default=4); rp.add_argument('--plan', choices=['v1', 'v21'], default='v21')
    rp.add_argument('--inventory', default=INV)
    rb = s.add_parser('rerank-bench')
    for x in ('--tasks', '--store-root', '--supply-out', '--task-ids', '--configs', '--out'):
        rb.add_argument(x, required=True)
    rb.add_argument('--approval'); rb.add_argument('--reranker', default=RERANKER_PATH)
    ma = s.add_parser('memadapter-materialize')
    for x in ('--tasks', '--store-root', '--supply-out', '--task-ids', '--out'):
        ma.add_argument(x, required=True)
    ma.add_argument('--k', type=int, default=10); ma.add_argument('--memadapter-root', default=MEMADAPTER_ROOT)
    ma.add_argument('--inventory', default=INV)
    mn = s.add_parser('memadapter-next')
    for x in ('--tasks', '--store-root', '--frozen', '--previous', '--out'):
        mn.add_argument(x, required=True)
    mn.add_argument('--stage', type=int, choices=(2, 3), required=True)
    mn.add_argument('--memadapter-root', default=MEMADAPTER_ROOT); mn.add_argument('--inventory', default=INV)
    for p_ in (ma, mn):
        for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
            p_.add_argument(x, type=int)
    sp_ = s.add_parser('supply-gpu-prepare')
    for x in ('--store-root', '--tasks', '--task-ids', '--out'):
        sp_.add_argument(x, required=True)
    sp_.add_argument('--existing', default=''); sp_.add_argument('--threads', type=int, default=16)
    sc_ = s.add_parser('supply-gpu-check')
    for x in ('--stage', '--ids', '--existing', '--out'):
        sc_.add_argument(x, required=True)
    sc_.add_argument('--threads', type=int, default=8); sc_.add_argument('--reranker', default=RERANKER_PATH)
    sr_ = s.add_parser('supply-gpu-rerank')
    for x in ('--stage', '--out'):
        sr_.add_argument(x, required=True)
    sr_.add_argument('--approval'); sr_.add_argument('--reranker', default=RERANKER_PATH)
    br_ = s.add_parser('bind-requests')
    for x in ('--requests', '--out', '--scope'):
        br_.add_argument(x, required=True)
    br_.add_argument('--store-root'); br_.add_argument('--inventory', default=INV)
    for x in ('--gpu-seconds', '--per-model-gpu-seconds', '--max-physical-calls'):
        br_.add_argument(x, type=int)
    ts = s.add_parser('train-selector'); ts.add_argument('--method', required=True); ts.add_argument('--approval')
    a = p.parse_args(argv)
    {'inventory': cmd_inventory, 'estimate': cmd_estimate, 'prepare-stores': cmd_prepare_stores,
     'materialize': cmd_materialize, 'plumbing-reader': cmd_plumbing_reader, 'check-reader': cmd_check_reader, 'check-matched': cmd_check_matched, 'manifest-adapted': cmd_manifest_adapted,
     'check-selector': cmd_check_selector, 'train-reader': cmd_train_reader, 'reader-probe': cmd_reader_probe, 'relation-probe': cmd_relation_probe, 'train-selector': cmd_train_selector,
     'materialize-targets': cmd_materialize_targets, 'format-report': cmd_format_report,
     'materialize-guidance': cmd_materialize_guidance, 'materialize-preflight': cmd_materialize_preflight,
     'compile-fit-v21': cmd_compile_fit_v21, 'verify-fit-v21': cmd_verify_fit_v21,
     'materialize-length-recovery': cmd_materialize_length_recovery, 'length-recovery-report': cmd_length_recovery_report, 'materialize-dev-natural': cmd_materialize_dev_natural,
     'rerank-bench': cmd_rerank_bench, 'memadapter-materialize': cmd_memadapter_materialize,
     'memadapter-next': cmd_memadapter_next, 'supply-gpu-prepare': cmd_supply_gpu_prepare,
     'supply-gpu-check': cmd_supply_gpu_check, 'supply-gpu-rerank': cmd_supply_gpu_rerank,
     'bind-requests': cmd_bind_requests}[a.cmd](a)


if __name__ == '__main__':
    main()
