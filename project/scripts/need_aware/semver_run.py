#!/usr/bin/env python3
"""Decision-7 semantic supervision runtime (B) executing A's frozen contract (semantic_pool1700_v1 + semantic_requests1700_v1).

  scope      CPU: phase ids -> one record per pair (A extraction / views / request ids; identical-view flag; lexical flag = navigation)
  fetch / fetch-substitute   pinned weights, every file sha256-verified (Q4_K_M GGUF + MiniCheck; GPTQ-Int4 substitute)
  teacher    GPU: guarded server (historical pidfd worker_guard + storage / device guards + exclusive lock); engine vllm (GPTQ-Int4,
             Qwen3 reasoning parser, thinking_token_budget, JSON-schema structured outputs) or llama (stage-0 Q4_K_M record). Kinds:
               E   official RefChecker LLMExtractor subsentence claims (custom_llm_api_func -> local teacher), shared by views
               P   implicit user premise candidates (official parse_claims), shared by views
               J   Thinking assessment per distinct view on A's request + tool_observations (never MiniCheck), contract v3
               Jn  the same assessment without Thinking (supplementary authorization s2 comparison)
               JM  items J missed on one view judged on every other view (same request + contract)
               R   one repair on the Gclean view (A's ONE_REPAIR instruction + contract v3)
               RV  fresh E, P, J, JM on the revised targets within the same session
  minicheck  GPU: official MiniCheck('Bespoke-MiniCheck-7B') worker; 4 official outputs + native lengths + chunk audit
  merge      CPU: DISPOSITION_RULE_v3
  report     CPU: ledgers -> identity, VRAM, throughput, failures, GPU s
Every GPU command refuses before any lock / device access without a naa-semver-approval-v1 for its stage.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'project/src'
DOCS = ROOT / 'project/docs/need_aware_agent_20261127/resource_learning_20261202/b_w1'
CONTRACT = DOCS / 'semver_prompts_v3'
B = Path('/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b')
S = B / 'semver'
IDENTITY = S / 'plan/SEMVER_IDENTITY.json'
LLAMA_SERVER = S / 'runtime/llama.cpp-b12900/src/build/bin/llama-server'
GGUF = S / 'models/teacher/Qwen3.5-27B-Q4_K_M.gguf'
MC_CACHE = S / 'models/minicheck'
SUB_CACHE = S / 'models/teacher_gptq'
NLTK_DATA = S / 'runtime/nltk_data_v2'
CHAT_TEMPLATE = Path('/opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b/chat_template.jinja')
MC_PY = '/opt/tokkio-data0/tokkio_envs/naa-semver-minicheck-py312/bin/python'
VLLM_PY = '/opt/tokkio-data0/tokkio_envs/naa-semver-vllm019-py312/bin/python'
IPC_DIR = '/opt/tokkio-data0/naa/semver_ipc'
A = Path('/opt/tokkio-data0/naa/resource_learning_20261202/a')
A_POOL, A_REQ = A / 'semantic_pool1700_v1', A / 'semantic_requests1700_v1'
A_POOL_MANIFEST_SHA = '1702ea6e7c4ee0cf82e1b354a3ef1aef5379f486656c9280430ffae17b4eeef4'
A_REQ_MANIFEST_SHA = '50512e28dd8e5b2fb3d1e487ca9170b215592a2ce76b9d463a05a40ad2de7cfb'
# B reads only A's allowlisted model inputs + task lists (never calibration keys, navigation, blind review forms)
A_POOL_READ = ('runtime/views.private.jsonl', 'refchecker/input.all.private.json', 'calibration/TASKS.json', 'regression/TASKS.json')
A_REQ_READ = ('teacher.original.requests.private.jsonl', 'SEMANTIC_INSTRUCTION.txt', 'ONE_REPAIR_INSTRUCTION.txt')
FIT = A / 'full_compile_cpu_v1/matched_fit'
HIST407 = A / 'full_matched_filtered_v1/G1.fit.jsonl'
APPROVAL_PROTOCOL = 'naa-semver-approval-v1'
THINK = dict(temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=1.5, repetition_penalty=1.0)
GREEDY = dict(temperature=0.0, top_p=1.0, top_k=1, min_p=0.0, presence_penalty=0.0, repetition_penalty=1.0)
# decode per kind (v3). Jn = Non-Thinking assessment (supplementary authorization s2 comparison); J / JM / R / RV use Thinking.
KIND_CFG = dict(E=dict(thinking=False, max_new=1024), P=dict(thinking=False, max_new=768),
                Jn=dict(thinking=False, max_new=2048), J=dict(thinking=True, budget=2048, max_new=4096),
                JM=dict(thinking=True, budget=1536, max_new=3072), R=dict(thinking=True, budget=2048, max_new=4096))
TEARDOWN_RESERVE_S = 45.
MIN_QUOTE = 10
STATUS = ('supported', 'contradicted', 'not_in_evidence', 'not_personal', 'unknown')
ERRORS = ('wrong_subject', 'time_state', 'condition', 'not_applicable')
AXIS_VALUES = dict(historical_fact_support=('supported', 'partly_supported', 'contradicted', 'not_in_evidence', 'unknown'),
                   subject_speaker=('correct', 'wrong', 'unknown'), time_state_condition=('valid', 'invalid', 'unknown'),
                   applicability=('applicable', 'partly_applicable', 'not_applicable', 'unknown'),
                   speech_acts_premises=('grounded', 'problem', 'unknown'), task_completion=('complete', 'partial', 'fails'))
AXES = tuple(AXIS_VALUES)
TOP_ENUM = dict(memory_dependency=('required', 'helpful', 'not_needed'), grounded_personalization=('preserved', 'partial', 'absent', 'not_needed'),
                evidence_sufficiency=('sufficient', 'partial', 'insufficient'),
                disposition=('keep', 'repair', 'conditional', 'semantic_adaptation', 'unknown'))
SEVERE = ('unsupported_personal_fact', 'wrong_subject', 'unsupported_state_upgrade', 'other')
PROBLEMS = ('unsupported_personal_fact', 'wrong_subject', 'time_state', 'condition', 'not_applicable', 'task_incomplete', 'other')
R_KINDS = ('repair', 'conditional', 'clarification', 'uncertainty', 'unknown')


class ContractError(RuntimeError):
    pass


# ----------------------------------------------------------------------------------------------------------- utilities
def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p, chunk=1 << 24):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for blk in iter(lambda: f.read(chunk), b''):
            h.update(blk)
    return h.hexdigest()


def canon(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def a_digest(value):
    """A's contracts.digest(): sha256 of the canonical JSON encoding (used for A's document_sha256)."""
    return sha_bytes(canon(value).encode())


def read_jsonl(p):
    with open(p, encoding='utf-8') as f:
        return [json.loads(l) for l in f if l.strip()]


def write_jsonl(p, rows):
    tmp = Path(str(p) + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(canon(r) + '\n')
    os.replace(tmp, p)


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def norm(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', s or '')).strip()


def nows(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFC', s or ''))


class Ledger:
    """Append-only, thread-safe, hash-chained, fsync'd."""

    def __init__(self, path):
        self.path = Path(path); self.lock = threading.Lock(); self.prev = None
        if self.path.exists():
            for l in open(self.path):
                self.prev = json.loads(l)['event_sha256']

    def __call__(self, event, **kw):
        with self.lock:
            e = dict(event=event, utc=now(), mono=time.monotonic(), prev=self.prev, **kw)
            e['event_sha256'] = sha_bytes(canon(e).encode()); self.prev = e['event_sha256']
            with open(self.path, 'a', encoding='utf-8') as f:
                f.write(canon(e) + '\n'); f.flush(); os.fsync(f.fileno())
            return e


def contract_manifest():
    man = CONTRACT / 'MANIFEST.sha256'
    for line in open(man):
        h, name = line.split()
        if sha_file(CONTRACT / name) != h:
            raise ContractError(f'contract file changed after its manifest: {name}')
    return sha_file(man)


def contract_text(name):
    return (CONTRACT / name).read_text(encoding='utf-8')


def verify_a_contract():
    """A's manifests are frozen; every file B reads must still match them."""
    out = {}
    for root, msha, names in ((A_POOL, A_POOL_MANIFEST_SHA, A_POOL_READ), (A_REQ, A_REQ_MANIFEST_SHA, A_REQ_READ)):
        if sha_file(root / 'MANIFEST.json') != msha:
            raise ContractError(f'A manifest changed: {root}')
        art = json.load(open(root / 'MANIFEST.json'))['artifacts']
        for n in names:
            if sha_file(root / n) != art[n]:
                raise ContractError(f'A file differs from its manifest: {root / n}')
            out[str(root / n)] = art[n]
    return out


# ------------------------------------------------------------------------------------------------------------- guards
def historical_guards():
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    from metacom_pm.rl1v3.generator import limited_run as L  # historical storage / device guards (A6000 identity)
    return L


def guarded_env(extra=None):
    """Every cache / temp path inside the semver data root (historical storage_guard contract)."""
    env = dict(os.environ)
    for k, sub in (('TMPDIR', 'tmp'), ('TMP', 'tmp'), ('TEMP', 'tmp'), ('HF_HOME', 'cache/hf'), ('TRANSFORMERS_CACHE', 'cache/tf'),
                   ('XDG_CACHE_HOME', 'cache/xdg'), ('TORCH_HOME', 'cache/torch'), ('TORCHINDUCTOR_CACHE_DIR', 'cache/inductor'),
                   ('TRITON_CACHE_DIR', 'cache/triton'), ('CUDA_CACHE_PATH', 'cache/cuda'), ('PYTHONPYCACHEPREFIX', 'cache/pyc')):
        env[k] = str(S / sub); (S / sub).mkdir(parents=True, exist_ok=True)
    env.update(HF_HUB_CACHE=str(MC_CACHE), TRANSFORMERS_CACHE=str(MC_CACHE), HF_HUB_OFFLINE='1',  # transformers 4.55 prefers TRANSFORMERS_CACHE TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               NLTK_DATA=str(NLTK_DATA), VLLM_NO_USAGE_STATS='1', DO_NOT_TRACK='1',
               VLLM_RPC_BASE_PATH=IPC_DIR, VLLM_CACHE_ROOT=str(S / 'cache/vllm'))   # vLLM compile caches never on the root disk   # zmq ipc socket paths must stay < 108 chars (data volume, short dir)
    env.update(extra or {})
    return env


def launch_guarded(argv, *, deadline, env, log, cwd=None):
    """Historical pidfd worker_guard: kills the worker's private process group at the absolute monotonic deadline or when
    this supervisor dies; the worker is exec'd in place (same pid = process-group leader)."""
    bound = math.ceil(deadline - time.monotonic()) + 1
    if not 0 < bound <= 43200:
        raise ContractError('guard bound outside (0, 12 h]')
    genv = dict(env, PYTHONPATH=str(SRC), PMRL1_LIMITED_SUPERVISOR_PID=str(os.getpid()), PMRL1_LIMITED_DEADLINE=repr(deadline),
                NAA_GUARD_MAX_SECONDS=str(bound))
    return subprocess.Popen([sys.executable, '-B', '-m', 'metacom_pm.need_aware.runtime.worker_guard', *argv], env=genv, cwd=cwd,
                            stdout=open(log, 'a'), stderr=subprocess.STDOUT, start_new_session=True)


def kill_group(proc, grace=20):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM); proc.wait(grace)
        except (subprocess.TimeoutExpired, ProcessLookupError):
            pass
    if proc.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def gpu_index_of(uuid):
    """vLLM 0.10 parses CUDA_VISIBLE_DEVICES as integers: map the guarded UUID to its PCI-bus-order index."""
    out = subprocess.run(['nvidia-smi', '--query-gpu=index,uuid', '--format=csv,noheader'], capture_output=True, text=True, timeout=10, check=True).stdout
    idx = [i.strip() for i, u in (l.split(',') for l in out.strip().splitlines()) if u.strip() == uuid]
    if len(idx) != 1:
        raise ContractError('guarded GPU UUID not found exactly once')
    return idx[0]


class GPUSampler(threading.Thread):
    """Peak memory / utilisation of the approved GPU every 5 s; a foreign compute process is a safety stop."""

    def __init__(self, uuid, leader, led, on_foreign):
        super().__init__(daemon=True); self.uuid, self.leader, self.led, self.on_foreign = uuid, leader, led, on_foreign
        self.stop = threading.Event(); self.peak = 0; self.util = []; self.samples = 0

    def run(self):
        while not self.stop.wait(5):
            try:
                q = subprocess.run(['nvidia-smi', f'--id={self.uuid}', '--query-gpu=memory.used,utilization.gpu', '--format=csv,noheader,nounits'],
                                   capture_output=True, text=True, timeout=10, check=True).stdout.strip().split(',')
                self.peak = max(self.peak, int(q[0])); self.util.append(int(q[1])); self.samples += 1
                apps = subprocess.run(['nvidia-smi', '--query-compute-apps=gpu_uuid,pid', '--format=csv,noheader,nounits'],
                                      capture_output=True, text=True, timeout=10, check=True).stdout
                for line in apps.splitlines():
                    u, pid = [x.strip() for x in line.split(',')]
                    if u == self.uuid:
                        try:
                            mine = os.getpgid(int(pid)) == self.leader
                        except ProcessLookupError:
                            mine = True
                        if not mine:
                            self.led('SAFETY_STOP', reason='foreign GPU process', pid=int(pid)); self.on_foreign(); return
            except Exception as ex:  # noqa: BLE001
                self.led('GPU_SAMPLE_ERROR', error=repr(ex)[:200])

    def summary(self):
        return dict(peak_vram_mib=self.peak, mean_util_pct=round(sum(self.util) / max(1, len(self.util)), 1), samples=self.samples)


# ------------------------------------------------------------------------------------------------------------- approval
STAGE_CAPS = {0: 3600, 1: 8000, 2: 93800}   # decision-7 supplementary authorization (total 105,400 unchanged)


def approval_check(path, *, stage, scope_sha):
    ap = json.load(open(path))
    for k, v in dict(protocol=APPROVAL_PROTOCOL, authorized=True, stage=stage).items():
        if ap.get(k) != v:
            raise ContractError(f'approval {k}={ap.get(k)!r} != {v!r}')
    actual = dict(identity_sha256=sha_file(IDENTITY), contract_manifest_sha256=contract_manifest(), code_sha256=sha_file(__file__),
                  a_pool_manifest_sha256=A_POOL_MANIFEST_SHA, a_requests_manifest_sha256=A_REQ_MANIFEST_SHA)
    for k, v in actual.items():
        if ap['binds'].get(k) != v:
            raise ContractError(f'approval binds {k}={ap["binds"].get(k)} but actual {v}')
    if scope_sha not in ap['binds'].get('scope_sha256s', []):
        raise ContractError('scope not bound by the approval')
    ev = ap.get('researcher_evidence') or {}
    rec = Path(ev.get('record', ''))
    if not rec.is_file() or json.load(open(rec)).get('verbatim_sha256') != ev.get('verbatim_sha256'):
        raise ContractError('approval lacks a recorded researcher instruction')
    if not 0 < float(ap['stage_cap_gpu_s']) <= STAGE_CAPS[stage]:
        raise ContractError('stage cap outside the researcher authorization')
    return ap


def stage_used_gpu_s(stage_dir):
    used = 0.
    for p in Path(stage_dir).glob('*/LEDGER.jsonl'):
        ev = read_jsonl(p); end = [e for e in ev if e['event'] == 'PHASE_END']
        start = [e for e in ev if e['event'] == 'GPU_START']
        if end:
            used += float(end[-1]['gpu_s'])
        elif start:  # died without PHASE_END: the wall time since GPU_START still counts (same machine clock)
            used += max(0., ev[-1]['mono'] - start[0]['mono'])
    return used


def phase_open(a, kind):
    scope = Path(a.scope)
    ap = approval_check(a.approval, stage=a.stage, scope_sha=sha_file(scope))
    stage_dir = Path(a.out).parent
    used = stage_used_gpu_s(stage_dir); remaining = float(ap['stage_cap_gpu_s']) - used - TEARDOWN_RESERVE_S
    if a.phase_cap_s:
        remaining = min(remaining, float(a.phase_cap_s))
    if remaining < 240:
        raise ContractError(f'stage cap nearly spent: used {used:.0f} of {ap["stage_cap_gpu_s"]}')
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    led = Ledger(out / 'LEDGER.jsonl')
    led('PHASE_START', phase=kind, stage=a.stage, stage_cap_gpu_s=ap['stage_cap_gpu_s'], stage_used_before_s=round(used, 1),
        phase_budget_s=round(remaining, 1), approval_sha256=sha_file(a.approval), scope_sha256=sha_file(scope),
        code_sha256=sha_file(__file__), a_contract=verify_a_contract())
    return ap, out, led, remaining


# ---------------------------------------------------------------------------------------------------------------- scope
def cmd_scope(a):
    from refchecker.base import RCText
    verify_a_contract()
    views = read_jsonl(A_POOL / 'runtime/views.private.jsonl')
    reqs = read_jsonl(A_REQ / 'teacher.original.requests.private.jsonl')
    rc = json.load(open(A_POOL / 'refchecker/input.all.private.json'))
    by_msg = {}
    for v in views:
        by_msg.setdefault((v['messages_sha256'], v['original_response']), []).append(v)
    req_by_view = {}
    for r in reqs:
        if r['view_id'] in req_by_view:
            raise ContractError('two A requests for one view')
        req_by_view[r['view_id']] = r
    rc_by = {x['id']: x for x in rc}
    g1 = {r['example_id']: r for r in read_jsonl(FIT / 'G1.fit.jsonl')}; gc = {r['example_id']: r for r in read_jsonl(FIT / 'Gclean.fit.jsonl')}
    kept = {r['example_id'] for r in read_jsonl(HIST407)}
    cal = json.load(open(A_POOL / 'calibration/TASKS.json')); reg = json.load(open(A_POOL / 'regression/TASKS.json'))
    if a.phase == 'smoke':
        ids = [l.strip() for l in open(a.ids) if l.strip()]
        if set(ids) & set(cal['task_ids']):
            raise ContractError('smoke scope overlaps the frozen calibration 60')
    elif a.phase in ('regression', 'calibration'):
        ids = (reg if a.phase == 'regression' else cal)['task_ids']
    else:
        ids = [i for i in g1 if i not in set(cal['task_ids']) | set(reg['task_ids'])]
    rows = []
    for i in ids:
        sides = {}
        for side, row in (('G1', g1[i]), ('Gclean', gc[i])):
            m = by_msg.get((row['messages_sha256'], row['chosen'])) or []
            if len(m) != 1:
                raise ContractError(f'{i} {side}: {len(m)} A views for its delivered messages')
            sides[side] = m[0]
        ext = {sides[s]['extraction_id'] for s in sides}
        if len(ext) != 1 or next(iter(ext)) not in rc_by:
            raise ContractError(f'{i}: views disagree on the extraction or no official RefChecker input')
        e = next(iter(ext)); x = rc_by[e]
        if x['response'] != g1[i]['chosen']:
            raise ContractError(f'{i}: RefChecker input response differs from the fixed target')
        rct = RCText(x['response'])
        vids = sorted({sides[s]['view_id'] for s in sides})
        rows.append(dict(example_id=i, phase=a.phase, extraction_id=e, question=x['question'], response=x['response'],
                         indexed=rct.get_indexed_response(condense_newlines=True), sentence_ids=rct.get_sentence_ids(),
                         views={s: sides[s]['view_id'] for s in sides}, view_ids=vids, identical=len(vids) == 1,
                         requests={v: req_by_view[v]['request_id'] for v in vids}, lexical='kept' if i in kept else 'held',
                         condition=g1[i].get('condition'), target_origin=g1[i].get('target_origin')))
    if a.phase in ('regression', 'calibration'):
        t = reg if a.phase == 'regression' else cal
        if {r['extraction_id'] for r in rows} != set(t['extraction_ids']) or {v for r in rows for v in r['view_ids']} != set(t['view_ids']):
            raise ContractError(f'{a.phase}: B mapping differs from A TASKS.json')
    write_jsonl(a.out, rows)
    print(json.dumps(dict(phase=a.phase, records=len(rows), views=sum(len(r['view_ids']) for r in rows), scope_sha256=sha_file(a.out))))


# ---------------------------------------------------------------------------------------------------------- llama-server
def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


class _Engine:
    """One guarded teacher server process (historical pidfd worker_guard + GPU sampler); OpenAI-style chat endpoint."""
    name = 'base'

    def __init__(self, led, *, np_slots, uuid):
        self.led, self.np, self.port, self.uuid = led, np_slots, free_port(), uuid

    def _launch(self, cmd, env, deadline, log):
        self.t0 = time.monotonic()
        self.led('GPU_START', engine=self.name, cmd=cmd, hard_deadline_in_s=round(deadline - self.t0, 1))
        self.proc = launch_guarded(cmd, deadline=deadline, env=env, log=log)
        self.sampler = GPUSampler(self.uuid, self.proc.pid, self.led, lambda: kill_group(self.proc)); self.sampler.start()

    def _wait_ready(self, probe, limit=1200):
        while time.monotonic() - self.t0 < limit:
            if self.proc.poll() is not None:
                raise ContractError(f'{self.name} server exited rc={self.proc.returncode} during load')
            try:
                info = probe()
                if info is not None:
                    self.led('LOAD_OK', load_s=round(time.monotonic() - self.t0, 1), **info)
                    return
            except (urllib.error.URLError, ConnectionError, TimeoutError, json.JSONDecodeError, OSError):
                pass
            time.sleep(3)
        raise ContractError(f'{self.name} server not ready within {limit} s')

    def stop(self):
        if getattr(self, 'proc', None):
            kill_group(self.proc)
        if getattr(self, 'sampler', None):
            self.sampler.stop.set()
        return round(time.monotonic() - self.t0, 1) if hasattr(self, 't0') else 0.

    def _post(self, body, timeout):
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}/v1/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)


class LlamaEngine(_Engine):
    """Stage-0 original candidate (Q4_K_M GGUF on llama.cpp b12900); kept for the record."""
    name = 'llama.cpp'

    def __init__(self, led, *, np_slots, uuid, ctx_per_slot, reasoning_budget):
        super().__init__(led, np_slots=np_slots, uuid=uuid)
        self.cmd = [str(LLAMA_SERVER), '--model', str(GGUF), '--chat-template-file', str(CHAT_TEMPLATE), '--jinja',
                    '--n-gpu-layers', '999', '--ctx-size', str(np_slots * ctx_per_slot), '--parallel', str(np_slots), '--kv-unified',
                    '--flash-attn', 'on', '--no-context-shift', '--reasoning-format', 'deepseek', '--reasoning-budget', str(reasoning_budget),
                    '--host', '127.0.0.1', '--port', str(self.port), '--no-webui', '--metrics', '--threads-http', str(max(4, np_slots + 2))]

    def start(self, *, deadline, log):
        self._launch(self.cmd, guarded_env(dict(CUDA_VISIBLE_DEVICES=self.uuid)), deadline, log)

        def probe():
            with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/health', timeout=5) as r:
                return {} if json.load(r).get('status') == 'ok' else None
        self._wait_ready(probe, 900)

    def chat(self, messages, *, cfg, seed, timeout, schema=None):
        body = dict(messages=messages, max_tokens=cfg['max_new'], seed=seed, stream=False, cache_prompt=True,
                    chat_template_kwargs=dict(enable_thinking=cfg['thinking']), **(THINK if cfg['thinking'] else GREEDY))
        body['repeat_penalty'] = body.pop('repetition_penalty')
        r = self._post(body, timeout); ch = r['choices'][0]; m = ch.get('message') or {}; tm = r.get('timings') or {}; us = r.get('usage') or {}
        return dict(content=m.get('content') or '', reasoning=m.get('reasoning_content') or '', finish=ch.get('finish_reason'),
                    prompt_tokens=us.get('prompt_tokens'), completion_tokens=us.get('completion_tokens'), cache_n=tm.get('cache_n'),
                    prompt_ms=tm.get('prompt_ms'), predicted_ms=tm.get('predicted_ms'))


class VllmEngine(_Engine):
    """Decision-7 supplementary authorization: Qwen3.5-27B-GPTQ-Int4 on the independent vLLM 0.19.1 env; native Qwen3 reasoning
    parser separates reasoning from the answer; per-request thinking_token_budget; JSON-schema structured outputs after </think>."""
    name = 'vllm'

    def __init__(self, led, *, np_slots, uuid, max_model_len, snapshot):
        super().__init__(led, np_slots=np_slots, uuid=uuid)
        self.cmd = [VLLM_PY, '-B', '-m', 'vllm.entrypoints.openai.api_server', '--model', snapshot, '--served-model-name', 'teacher',
                    '--chat-template', str(CHAT_TEMPLATE), '--host', '127.0.0.1', '--port', str(self.port),
                    '--max-model-len', str(max_model_len), '--max-num-seqs', str(np_slots), '--gpu-memory-utilization', '0.92',
                    '--reasoning-parser', 'qwen3', '--reasoning-config', json.dumps(dict(reasoning_start_str='<think>', reasoning_end_str='</think>')),
                    '--language-model-only', '--seed', '0',
                    # stage-0 finding: greedy decoding under a whitespace-permissive JSON grammar looped on whitespace until max_tokens
                    '--structured-outputs-config', json.dumps(dict(backend='xgrammar', disable_any_whitespace=True))]

    def start(self, *, deadline, log):
        self._launch(self.cmd, guarded_env(dict(CUDA_DEVICE_ORDER='PCI_BUS_ID', CUDA_VISIBLE_DEVICES=gpu_index_of(self.uuid))), deadline, log)

        def probe():
            with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/v1/models', timeout=5) as r:
                d = json.load(r)
            return dict(models=[m['id'] for m in d.get('data', [])], max_model_len=(d.get('data') or [{}])[0].get('max_model_len'))
        self._wait_ready(probe, 1500)

    def chat(self, messages, *, cfg, seed, timeout, schema=None):
        body = dict(model='teacher', messages=messages, max_tokens=cfg['max_new'], seed=seed, stream=False,
                    chat_template_kwargs=dict(enable_thinking=cfg['thinking']), **(THINK if cfg['thinking'] else GREEDY))
        if cfg['thinking']:
            body['thinking_token_budget'] = cfg['budget']
        if schema is not None:
            body['response_format'] = dict(type='json_schema', json_schema=dict(name='answer', schema=schema, strict=True))
        r = self._post(body, timeout); ch = r['choices'][0]; m = ch.get('message') or {}; us = r.get('usage') or {}
        return dict(content=m.get('content') or '', reasoning=m.get('reasoning') or m.get('reasoning_content') or '', finish=ch.get('finish_reason'),
                    prompt_tokens=us.get('prompt_tokens'), completion_tokens=us.get('completion_tokens'))


# ---------------------------------------------------------------------------------------------- v3 schemas and parsers
def _no_dup(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f'duplicate key {k!r}')
        d[k] = v
    return d


def strict_json(content):
    """Structured outputs give a bare JSON object; the llama path may wrap it in one fenced block. Duplicate keys always fail."""
    c = (content or '').strip()
    if not c.startswith('{'):
        blocks = re.findall(r'```json\s*(.*?)\s*```', c, flags=re.S)
        if len(blocks) != 1 or not c.endswith('```'):
            return None, f'json_blocks_{min(len(blocks), 2)}'
        c = blocks[0]
    try:
        o = json.loads(c, object_pairs_hook=_no_dup)
    except ValueError as ex:
        return None, 'duplicate_key' if 'duplicate key' in str(ex) else 'json_decode'
    return (o, 'ok') if isinstance(o, dict) else (None, 'not_object')


def verify_quotes(evs, messages):
    """Location check only (a quote demonstrates location, not semantic support)."""
    out = []
    for e in evs:
        mi, q = e.get('message_index'), e.get('quote')
        ok = (type(mi) is int and 0 <= mi < len(messages) and isinstance(q, str) and len(nows(q)) >= MIN_QUOTE
              and norm(q) in norm(messages[mi]['content']))
        out.append(dict(e, verified=bool(ok)))
    return out


def _obj(props, req=None):
    return dict(type='object', properties=props, required=list(req or props), additionalProperties=False)


def _evidence_schema(n_msgs):
    return dict(type='array', maxItems=2, items=_obj(dict(message_index=dict(type='integer', enum=list(range(n_msgs))),
                                                          quote=dict(type='string', minLength=MIN_QUOTE, maxLength=160))))


def j_schema(item_ids, sentence_ids, n_msgs, *, allow_missed=True):
    sids = dict(type='array', minItems=1, maxItems=4, items=dict(type='string', enum=list(sentence_ids)))
    errs = dict(type='array', maxItems=4, items=dict(type='string', enum=list(ERRORS)))
    item = _obj(dict(id=dict(type='string', enum=list(item_ids) or ['none']), status=dict(type='string', enum=list(STATUS)), errors=errs,
                     evidence=_evidence_schema(n_msgs)))
    missed = _obj(dict(text=dict(type='string', minLength=8, maxLength=200), reply_sentences=sids,
                       kind=dict(type='string', enum=['explicit_claim', 'implicit_premise']), status=dict(type='string', enum=list(STATUS)),
                       errors=errs, evidence=_evidence_schema(n_msgs)))
    return _obj(dict(
        items=dict(type='array', minItems=len(item_ids), maxItems=len(item_ids), items=item),
        missed=dict(type='array', maxItems=4 if allow_missed else 0, items=missed),
        axes=_obj({k: dict(type='string', enum=list(v)) for k, v in AXIS_VALUES.items()}),
        **{k: dict(type='string', enum=list(v)) for k, v in TOP_ENUM.items()},
        severe_errors=dict(type='array', maxItems=4, items=_obj(dict(type=dict(type='string', enum=list(SEVERE)), reply_sentences=sids))),
        repair_basis=dict(type='array', maxItems=4, items=_obj(dict(reply_sentences=sids, problem=dict(type='string', enum=list(PROBLEMS)),
                                                                     fix=dict(type='string', maxLength=200))))))


def r_schema(sentence_ids, n_msgs):
    return _obj(dict(kind=dict(type='string', enum=list(R_KINDS)), revised_target=dict(type=['string', 'null'], maxLength=2500),
                     edits=dict(type='array', maxItems=6, items=_obj(dict(
                         reply_sentences=dict(type='array', minItems=1, maxItems=4, items=dict(type='string', enum=list(sentence_ids))),
                         after=dict(type='string', maxLength=800), problem=dict(type='string', enum=list(PROBLEMS)),
                         evidence=_evidence_schema(n_msgs)))),
                     semantic_adaptation_candidate=dict(type='boolean')))


def parse_j3(content, *, item_ids, texts, sentence_ids, messages, allow_missed=True):
    o, st = strict_json(content)
    if o is None:
        return None, st
    keys = {'items', 'missed', 'axes', 'severe_errors', 'repair_basis'} | set(TOP_ENUM)
    if set(o) != keys or not isinstance(o['items'], list) or not isinstance(o['missed'], list):
        return None, 'top_keys'
    ids = [it.get('id') for it in o['items']]
    if sorted(ids) != sorted(item_ids):
        return None, 'duplicate_or_missing_item_id'
    for it in o['items'] + o['missed']:
        if it.get('status') not in STATUS or not set(it.get('errors') or []) <= set(ERRORS) or not isinstance(it.get('evidence'), list):
            return None, 'item_values'
        it['evidence'] = verify_quotes(it['evidence'], messages)
    if not allow_missed and o['missed']:
        return None, 'missed_not_allowed'
    for k, m in enumerate(o['missed']):
        if not {str(s) for s in m.get('reply_sentences') or []} <= set(sentence_ids) or not m['reply_sentences']:
            return None, 'missed_sentence_ids'
        m['id'] = f'M{k + 1}'
    for it in o['items']:
        it['text'] = texts[it['id']]
    if set(o['axes']) != set(AXES) or any(o['axes'][k] not in AXIS_VALUES[k] for k in AXES):
        return None, 'axes'
    if any(o[k] not in TOP_ENUM[k] for k in TOP_ENUM):
        return None, 'top_enum'
    if (o['disposition'] in ('repair', 'conditional')) != bool(o['repair_basis']):
        return None, 'repair_basis_vs_disposition'
    for x in o['repair_basis'] + o['severe_errors']:
        if not {str(s) for s in x.get('reply_sentences') or []} <= set(sentence_ids):
            return None, 'basis_sentence_ids'
    return o, 'ok'


def parse_r3(content, *, original_sents, messages):
    """original_sents: [(sid, text)] of the original reply; 'before' is attached by the program from the sentence numbers."""
    o, st = strict_json(content)
    if o is None:
        return None, st
    if set(o) != {'kind', 'revised_target', 'edits', 'semantic_adaptation_candidate'} or o['kind'] not in R_KINDS:
        return None, 'r_keys'
    if o['kind'] == 'unknown':
        return o, 'ok'
    orig = ' '.join(t for _, t in original_sents); sd = dict(original_sents)
    if not isinstance(o['revised_target'], str) or not o['revised_target'].strip() or not o['edits']:
        return None, 'r_empty'
    if norm(o['revised_target']) == norm(orig):
        return None, 'r_unchanged'
    for ed in o['edits']:
        if not ed['reply_sentences'] or not {str(s) for s in ed['reply_sentences']} <= set(sd):
            return None, 'edit_refs'
        ed['before'] = ' '.join(sd[str(s)] for s in ed['reply_sentences'])
        ed['evidence'] = verify_quotes(ed['evidence'], messages)
    edited = {str(s) for ed in o['edits'] for s in ed['reply_sentences']}
    keep = [t for sid, t in original_sents if sid not in edited]
    o['preservation'] = dict(unedited=len(keep), preserved=sum(norm(t) in norm(o['revised_target']) for t in keep))
    return o, 'ok'


def parse_p(extractor, content, sentence_ids):
    body = (content or '').strip()
    if body.startswith('### Premises'):
        body = body[len('### Premises'):]
    if body.strip().lower().startswith('none'):
        return [], 'none', 0
    claims = extractor.parse_claims(content or '', claim_starting_prefix='### Premises', excluded_content_prefix='### Question',
                                    response_sentence_ids=sentence_ids)
    lines = [l for l in body.splitlines() if l.strip()]
    return [dict(text=c.content, sentences=c.attributed_sent_ids) for c in claims], ('ok' if claims else 'empty'), max(0, len(lines) - len(claims))


# ------------------------------------------------------------------------------------------------------- teacher phase
class Runner:
    def __init__(self, engine, led, *, deadline, timeout, identity):
        self.t, self.led, self.deadline, self.timeout, self.identity = engine, led, deadline, timeout, identity
        self.stop_submit = threading.Event()

    def call(self, key, kind, messages, *, parse, schema=None):
        """One logical request; at most one retry of the same input (transport error, truncation, contract failure). Bounded by
        max_tokens + thinking budget + HTTP timeout, and by the guard's absolute deadline (kills the whole server group)."""
        cfg = KIND_CFG[kind]
        rq = dict(kind=kind, messages=messages, cfg=cfg, decode=THINK if cfg['thinking'] else GREEDY, schema=schema, engine=self.t.name,
                  identity=self.identity)
        rsha = sha_bytes(canon(rq).encode()); seed = int(rsha[:8], 16)
        last, hist = None, []
        for attempt in (1, 2):
            left = self.deadline - time.monotonic()
            if self.stop_submit.is_set() or left < 30:
                self.stop_submit.set(); self.led('NOT_EXECUTED', key=key, kind=kind, request_sha256=rsha, reason='hard_deadline_near')
                return dict(key=key, kind=kind, status='not_executed', request_sha256=rsha, history=hist)
            t0 = time.monotonic()
            self.led('ATTEMPT_START', key=key, kind=kind, attempt=attempt, request_sha256=rsha)
            try:
                r = self.t.chat(messages, cfg=cfg, seed=seed + attempt - 1, timeout=min(self.timeout, left), schema=schema)
            except Exception as ex:  # noqa: BLE001 - every failure is a ledger record, never a silent pass
                last = dict(status='transport_error', error=repr(ex)[:300]); hist.append(dict(last, attempt=attempt))
                self.led('ATTEMPT_RESULT', key=key, kind=kind, attempt=attempt, request_sha256=rsha, wall_s=round(time.monotonic() - t0, 2), **last)
                continue
            parsed, pstat = (None, 'truncated') if r['finish'] == 'length' else parse(r['content'])
            rec = dict(status='ok' if pstat in ('ok', 'none', 'empty') else pstat, finish=r['finish'], prompt_tokens=r.get('prompt_tokens'),
                       completion_tokens=r.get('completion_tokens'), wall_s=round(time.monotonic() - t0, 2),
                       reasoning_chars=len(r['reasoning']), content_chars=len(r['content']),
                       **{k: r[k] for k in ('cache_n', 'prompt_ms', 'predicted_ms') if k in r})
            self.led('ATTEMPT_RESULT', key=key, kind=kind, attempt=attempt, request_sha256=rsha, **rec)
            hist.append(dict(rec, attempt=attempt, content=r['content'], reasoning=r['reasoning']))
            last = dict(rec, content=r['content'], reasoning=r['reasoning'], parsed=parsed, parse_status=pstat, attempts=attempt)
            if rec['status'] == 'ok':
                break
        return dict(key=key, kind=kind, request_sha256=rsha, history=hist, **(last or {}))

    def pmap(self, fn, jobs):
        with cf.ThreadPoolExecutor(self.t.np) as ex:
            return list(ex.map(fn, jobs))


def target_of(rec, targets):
    return targets[rec['example_id']]['target'] if targets else rec['response']


def _scoped(a):
    recs = read_jsonl(a.scope)
    if getattr(a, 'ids_subset', None):
        keep = {l.strip() for l in open(a.ids_subset) if l.strip()}; recs = [r for r in recs if r['example_id'] in keep]
    targets = {r['example_id']: r for r in read_jsonl(a.targets)} if getattr(a, 'targets', None) else None
    if targets is not None:
        recs = [r for r in recs if r['example_id'] in targets]
    return recs, targets


def gpu_session(led, L):
    lock = open(L.DATA / 'tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)            # historical exclusive GPU lock (sequential GPU rule)
    os.environ.update(guarded_env())
    led('GUARDS', storage=L.storage_guard(S), device=L.device_guard(initial=True))
    return lock


def _verify_teacher_bytes(a, ident, led):
    if a.engine == 'vllm':
        t = ident['teacher_substitute']; rec = json.load(open(S / 'models/FETCH_RECEIPT_SUBSTITUTE.json'))
        if rec['commit'] != t['commit']:
            raise ContractError('substitute snapshot commit mismatch')
        for name, w in t['files'].items():
            f = rec['files'][name]; q = os.path.join(rec['snapshot'], name)
            if os.path.getsize(q) != w['bytes'] or os.stat(q).st_mtime != f['mtime'] or (w['sha256'] and f['sha256'] != w['sha256']):
                raise ContractError(f'substitute file is not the verified download: {name}')
        led('MODEL_BYTES_VERIFIED', engine='vllm', repo=t['repo'], commit=t['commit'], files=len(t['files']),
            chat_template_sha256=sha_file(CHAT_TEMPLATE))
        return rec['snapshot'], dict(repo=t['repo'], commit=t['commit'])
    gg = ident['teacher']['weights']['Qwen3.5-27B-Q4_K_M.gguf']
    fetched = json.load(open(S / 'models/FETCH_RECEIPT.json'))['files'][str(GGUF)]
    if GGUF.stat().st_size != gg['bytes'] or fetched['sha256'] != gg['sha256'] or fetched['mtime'] != GGUF.stat().st_mtime:
        raise ContractError('GGUF is not the verified download')
    led('MODEL_BYTES_VERIFIED', engine='llama.cpp', gguf_sha256=gg['sha256'])
    return None, dict(gguf_sha256=gg['sha256'])


def cmd_teacher(a):
    ident = json.load(open(IDENTITY))
    recs, targets = _scoped(a)
    ap, out, led, remaining = phase_open(a, 'teacher')
    if a.j_thinking == 'off':   # candidate protocol (supplementary authorization s2): structured Non-Thinking J / JM, Thinking repair R
        KIND_CFG['J'] = dict(KIND_CFG['Jn']); KIND_CFG['JM'] = dict(thinking=False, max_new=2048)
    led('PROTOCOL', j_thinking=a.j_thinking, kind_cfg=KIND_CFG)
    if sha_file(CHAT_TEMPLATE) != ident['teacher']['chat_template']['sha256']:
        raise ContractError('chat template differs from the pinned identity')
    snapshot, idt = _verify_teacher_bytes(a, ident, led)
    from refchecker.extractor import LLMExtractor
    from refchecker.base import RCText
    L = historical_guards()
    kinds = a.kinds.split(',')
    lock = gpu_session(led, L)
    if a.engine == 'vllm':
        eng = VllmEngine(led, np_slots=a.np, uuid=L.GPU, max_model_len=a.max_model_len, snapshot=snapshot)
    else:
        eng = LlamaEngine(led, np_slots=a.np, uuid=L.GPU, ctx_per_slot=a.ctx_per_slot,
                          reasoning_budget=max([KIND_CFG[k].get('budget', 0) for k in kinds if k in KIND_CFG] or [0]))
    gpu_s = 0.
    try:
        eng.start(deadline=time.monotonic() + remaining, log=out / 'server.log')
        run = Runner(eng, led, deadline=eng.t0 + remaining, timeout=a.timeout, identity=idt)
        prev = {k: {r['key']: r for r in read_jsonl(p)} for k, p in (('E', a.e_in), ('P', a.p_in), ('J', a.j_in), ('JM', a.jm_in)) if p}
        views = {v['view_id']: v for v in read_jsonl(A_POOL / 'runtime/views.private.jsonl')}
        reqs = {r['request_id']: r for r in read_jsonl(A_REQ / 'teacher.original.requests.private.jsonl')}
        ctx = dict(recs=recs, targets=targets, prev=prev, views=views, reqs=reqs, LLMExtractor=LLMExtractor, RCText=RCText, a=a, out=out)
        for kind in kinds:
            res = TEACHER_KINDS[kind](run, ctx)
            if kind != 'RV':
                write_jsonl(out / f'{kind}.jsonl', res); prev[kind] = {r['key']: r for r in res}
            led('KIND_DONE', kind=kind, rows=len(res), ok=sum(r.get('status') in ('ok', 'abstain', 'none') for r in res),
                not_executed=sum(r.get('status') == 'not_executed' for r in res))
            if run.stop_submit.is_set():
                break
    finally:
        gpu_s = eng.stop()
        led('PHASE_END', gpu_s=gpu_s, gpu=eng.sampler.summary() if getattr(eng, 'sampler', None) else None,
            server_rc=eng.proc.returncode if getattr(eng, 'proc', None) else None)
        lock.close()
    print(json.dumps(dict(out=str(out), gpu_s=gpu_s)))


def kind_e(run, c):
    recs, targets = c['recs'], c['targets']
    by_prompt, res_by = {}, {}
    from refchecker.extractor.extractor_prompts import LLM_Triplet_To_Claim_PROMPT_Q

    def api(prompts):  # official custom_llm_api_func
        jobs = [(by_prompt[p], p) for p in prompts]
        res = run.pmap(lambda j: run.call(j[0]['example_id'], 'E', [dict(role='user', content=j[1])],
                                          parse=lambda x: (x, 'ok' if x.strip() else 'empty_text')), jobs)
        for (r, _), x in zip(jobs, res):
            res_by[r['example_id']] = x
        return [x.get('content') or '' for x in res]

    for r in recs:
        rc = c['RCText'](target_of(r, targets))
        by_prompt[LLM_Triplet_To_Claim_PROMPT_Q.format(q=r['question'], r=rc.get_indexed_response(condense_newlines=True))] = r
    ex = c['LLMExtractor'](claim_format='subsentence', model='local-teacher', batch_size=run.t.np * 4)
    results = ex.extract(batch_responses=[target_of(r, targets) for r in recs], batch_questions=[r['question'] for r in recs],
                         max_new_tokens=KIND_CFG['E']['max_new'], custom_llm_api_func=api) or []
    rows = []
    for k, r in enumerate(recs):
        x = res_by.get(r['example_id'], dict(status='not_executed')); er = results[k] if k < len(results) else None
        content = (x.get('content') or '').strip()
        claims = [dict(text=cl.content, sentences=cl.attributed_sent_ids) for cl in (er.claims if er else [])]
        if x.get('status') != 'ok':
            st = x.get('status')
        elif claims:
            st = 'ok'
        elif 'abstain' in content.lower():
            st = 'abstain'             # official 'no claims' answer: never a pass by itself
        else:
            st = 'no_claims_parsed'
        rows.append(dict(key=r['example_id'], kind='E', status=st, claims=claims, raw=x.get('content'), request_sha256=x.get('request_sha256'),
                         target_sha256=sha_bytes(target_of(r, targets).encode()), history=x.get('history'),
                         sentence_ids=er.response.get_sentence_ids() if er else None))
    return rows


def kind_p(run, c):
    ex = c['LLMExtractor'](claim_format='subsentence', model='local-teacher')
    tpl = contract_text('P_premise.txt')

    def one(r):
        rc = c['RCText'](target_of(r, c['targets'])); sids = rc.get_sentence_ids()
        x = run.call(r['example_id'], 'P', [dict(role='user', content=tpl.replace('{q}', r['question']).replace('{r}', rc.get_indexed_response(True)))],
                     parse=lambda t: (t, 'ok'))
        if x.get('status') != 'ok':
            return dict(key=r['example_id'], kind='P', status=x.get('status'), premises=[], raw=x.get('content'), request_sha256=x.get('request_sha256'))
        prem, st, dropped = parse_p(ex, x['content'], sids)
        return dict(key=r['example_id'], kind='P', status=st, premises=prem, unattributed_lines=dropped, raw=x['content'], request_sha256=x['request_sha256'])
    return run.pmap(one, c['recs'])


def j_request(c, r, view_id, *, items_to_judge=None):
    """A's assessment request for this view + tool_observations (RefChecker claims, P candidates; never MiniCheck) + contract v3."""
    req = c['reqs'][r['requests'][view_id]]
    if req['view_id'] != view_id or req['extraction_id'] != r['extraction_id']:
        raise ContractError('A request does not belong to this view / extraction')
    user = json.loads(req['messages'][1]['content'])
    if set(user) != {'input_data'} or user['input_data']['proposed_reply'] != r['response']:
        raise ContractError('A request input_data changed')
    target = target_of(r, c['targets'])
    user['input_data']['proposed_reply'] = target                 # re-verification of a revised target: same view, same request
    rct = c['RCText'](target)
    if items_to_judge:
        claims, prem = [], []
    else:
        e = c['prev']['E'].get(r['example_id'], {}); p = c['prev']['P'].get(r['example_id'], {})
        claims = [dict(id=f'C{k + 1}', text=x['text'], reply_sentences=x['sentences']) for k, x in enumerate(e.get('claims') or [])]
        prem = [dict(id=f'P{k + 1}', text=x['text'], reply_sentences=x['sentences']) for k, x in enumerate(p.get('premises') or [])]
    obs = dict(indexed_reply=rct.get_indexed_response(True), refchecker_claims=claims, implicit_premise_candidates=prem,
               items_to_judge=items_to_judge or [],
               note='Official RefChecker subsentence claims and B premise candidates are fallible observations; MiniCheck results are '
                    'withheld from this assessment by researcher instruction.' + (
                    ' This call judges ONLY items_to_judge (found missing by an assessment of another evidence view of the same reply) '
                    'under THIS view.' if items_to_judge else ''))
    user['tool_observations'] = obs
    content = json.dumps(user, ensure_ascii=False) + '\n\n' + contract_text('J_CONTRACT_v3.txt')
    ids = [x['id'] for x in claims + prem + (items_to_judge or [])]
    texts = {x['id']: x['text'] for x in claims + prem + (items_to_judge or [])}
    student = user['input_data']['delivered_student_messages']
    schema = j_schema(ids, rct.get_sentence_ids(), len(student), allow_missed=not items_to_judge)
    return [req['messages'][0], dict(role='user', content=content)], schema, ids, texts, rct.get_sentence_ids(), student


def _j_kind(kind):
    def run_kind(run, c):
        jobs = [(r, v) for r in c['recs'] for v in r['view_ids']]

        def one(job):
            r, v = job
            msgs, schema, ids, texts, sids, student = j_request(c, r, v)
            x = run.call(f"{r['example_id']}|{v}", kind, msgs, schema=schema,
                         parse=lambda t: parse_j3(t, item_ids=ids, texts=texts, sentence_ids=sids, messages=student))
            return dict(key=f"{r['example_id']}|{v}", example_id=r['example_id'], view_id=v, kind=kind, status=x.get('status'), item_ids=ids,
                        judgement=x.get('parsed'), raw=x.get('content'), reasoning=x.get('reasoning'), request_sha256=x.get('request_sha256'),
                        history=x.get('history'), target_sha256=sha_bytes(target_of(r, c['targets']).encode()))
        return run.pmap(one, jobs)
    return run_kind


def omitted_union(prevJ, r, exclude_view):
    """Items J missed on OTHER views of this record (normalised-text dedupe) -> X ids for this view."""
    seen, out = set(), []
    for v in r['view_ids']:
        if v == exclude_view:
            continue
        j = (prevJ.get(f"{r['example_id']}|{v}") or {}).get('judgement') or {}
        for it in j.get('missed') or []:
            k = norm(it['text']).lower()
            if k not in seen:
                seen.add(k); out.append(dict(id=f'X{len(out) + 1}', text=it['text'], reply_sentences=it['reply_sentences'], found_on_view=v))
    return out


def kind_jm(run, c):
    jobs = [(r, v, items) for r in c['recs'] if not r['identical'] for v in r['view_ids']
            for items in [omitted_union(c['prev']['J'], r, v)] if items]

    def one(job):
        r, v, items = job
        msgs, schema, ids, texts, sids, student = j_request(c, r, v, items_to_judge=items)
        x = run.call(f"{r['example_id']}|{v}", 'JM', msgs, schema=schema,
                     parse=lambda t: parse_j3(t, item_ids=ids, texts=texts, sentence_ids=sids, messages=student, allow_missed=False))
        return dict(key=f"{r['example_id']}|{v}", example_id=r['example_id'], view_id=v, kind='JM', status=x.get('status'), items_to_judge=items,
                    judgement=x.get('parsed'), raw=x.get('content'), reasoning=x.get('reasoning'), request_sha256=x.get('request_sha256'),
                    history=x.get('history'))
    return run.pmap(one, jobs)


def side_name(r, v):
    return '+'.join(s for s in ('G1', 'Gclean') if r['views'][s] == v)


def repair_todo(c):
    a = c['a']
    if a.repair_ids:
        return {l.strip() for l in open(a.repair_ids) if l.strip()}
    if a.repair_from_j:   # stage-0 smoke only: first N records whose every parsed J view proposes repair / conditional
        out = []
        for r in c['recs']:
            js = [(c['prev']['J'].get(f"{r['example_id']}|{v}") or {}).get('judgement') for v in r['view_ids']]
            if js and all(js) and all(j['disposition'] in ('repair', 'conditional') for j in js):
                out.append(r['example_id'])
        return set(out[:a.repair_from_j])
    return set()


def kind_r(run, c):
    todo = repair_todo(c)
    sys_text = (A_REQ / 'ONE_REPAIR_INSTRUCTION.txt').read_text(encoding='utf-8')

    def one(r):
        gv = c['views'][r['views']['Gclean']]
        rct = c['RCText'](r['response']); sids = rct.get_sentence_ids()
        sents = [(sid, rct.sentences[rct._sent_id_to_index[sid]].text) for sid in sids]
        report = []
        for v in r['view_ids']:
            for kind in ('J', 'JM'):
                j = (c['prev'].get(kind, {}).get(f"{r['example_id']}|{v}") or {}).get('judgement') or {}
                if not j:
                    continue
                probs = [dict(id=it['id'], text=it['text'], reply_sentences=it.get('reply_sentences'), status=it['status'], errors=it['errors'])
                         for it in j.get('items', []) + j.get('missed', []) if it['status'] in ('contradicted', 'not_in_evidence', 'unknown') or it['errors']]
                report.append(dict(view=side_name(r, v), source=kind, severe_errors=j.get('severe_errors'), repair_basis=j.get('repair_basis'), problems=probs))
        user = dict(input_data=dict(delivered_student_messages=gv['messages'], current_request=r['question'], original_reply=r['response'],
                                    indexed_original_reply=rct.get_indexed_response(True)),
                    error_report=report, note='The error report comes from fallible model assessments of the G1 and Gclean views; '
                                              'it is not a source of personal facts. Only the Gclean messages above are evidence.')
        msgs = [dict(role='system', content=sys_text), dict(role='user', content=json.dumps(user, ensure_ascii=False) + '\n\n' + contract_text('R_CONTRACT_v3.txt'))]
        x = run.call(r['example_id'], 'R', msgs, schema=r_schema(sids, len(gv['messages'])),
                     parse=lambda t: parse_r3(t, original_sents=sents, messages=gv['messages']))
        return dict(key=r['example_id'], kind='R', status=x.get('status'), result=x.get('parsed'), error_report=report,
                    raw=x.get('content'), reasoning=x.get('reasoning'), request_sha256=x.get('request_sha256'), history=x.get('history'))
    return run.pmap(one, [r for r in c['recs'] if r['example_id'] in todo])


def kind_rv(run, c):
    """One repair already done (R): the revised targets get fresh E, P, J (+JM) on every view within the same session."""
    R = c['prev'].get('R', {})
    targets = {k: dict(example_id=k, target=x['result']['revised_target'], repair_kind=x['result']['kind'])
               for k, x in R.items() if x.get('status') == 'ok' and x.get('result') and x['result']['kind'] != 'unknown'}
    write_jsonl(c['out'] / 'targets_rv.jsonl', list(targets.values()))
    sub = dict(c, recs=[r for r in c['recs'] if r['example_id'] in targets], targets=targets, prev=dict(c['prev']))
    rows = []
    for kind, fn in (('E', kind_e), ('P', kind_p), ('J', TEACHER_KINDS['J']), ('JM', kind_jm)):
        res = fn(run, sub); write_jsonl(c['out'] / f'{kind}_rv.jsonl', res); sub['prev'][kind] = {r['key']: r for r in res}; rows += res
        if run.stop_submit.is_set():
            break
    return rows


TEACHER_KINDS = dict(E=kind_e, P=kind_p, J=_j_kind('J'), Jn=_j_kind('Jn'), JM=kind_jm, R=kind_r, RV=kind_rv)


# ------------------------------------------------------------------------------------------------------ minicheck phase
def _load_multi(spec):
    out = {}
    for p in (spec or '').split(','):
        if p:
            out.update({r['key']: r for r in read_jsonl(p)})
    return out


def mc_texts(rec, groups):
    """Every claim / premise / missed / cross-view text of this record over all input groups (original + revised targets)."""
    texts = []
    for E, P, J, JM in groups:
        texts += [x['text'] for x in (E.get(rec['example_id'], {}).get('claims') or []) + (P.get(rec['example_id'], {}).get('premises') or [])]
        for v in rec['view_ids']:
            for src in (J, JM):
                j = (src.get(f"{rec['example_id']}|{v}") or {}).get('judgement') or {}
                texts += [it['text'] for it in j.get('items', []) + j.get('missed', [])]
    out, seen = [], set()
    for t in texts:
        if norm(t) and norm(t) not in seen:
            seen.add(norm(t)); out.append(t)
    return out


def cmd_minicheck(a):
    ident = json.load(open(IDENTITY))
    recs, _ = _scoped(a)
    ap, out, led, remaining = phase_open(a, 'minicheck')
    groups = []
    for g in a.group:
        e, p, j, jm = (g.split(',') + ['', '', '', ''])[:4]
        groups.append((_load_multi(e), _load_multi(p), _load_multi(j), _load_multi(jm)))
    views = {v['view_id']: v for v in read_jsonl(A_POOL / 'runtime/views.private.jsonl')}
    pairs, seen = [], set()
    for r in recs:
        for t in mc_texts(r, groups):
            for v in r['view_ids']:
                k = (v, norm(t))
                if k not in seen:
                    seen.add(k)
                    if a_digest(views[v]['document']) != views[v]['document_sha256']:
                        raise ContractError('A view document hash mismatch')
                    pairs.append(dict(pair_id=sha_bytes(canon([v, t]).encode()), example_id=r['example_id'], view_id=v, claim=t))
    pairs.sort(key=lambda x: x['view_id'])     # same evidence back to back -> prefix cache
    write_jsonl(out / 'pairs.jsonl', pairs)
    m = ident['minicheck']['model']; fetched = json.load(open(S / 'models/FETCH_RECEIPT.json'))
    snap = Path(fetched['minicheck_snapshot'])
    for name, w in m['weights'].items():
        f = fetched['files'][str(snap / name)]
        if f['sha256'] != w['sha256'] or os.stat(snap / name).st_mtime != f['mtime']:
            raise ContractError(f'MiniCheck {name} is not the verified download')
    led('MODEL_BYTES_VERIFIED', minicheck_commit=m['commit'], files={k: v['sha256'] for k, v in m['weights'].items()}, pairs=len(pairs))
    L = historical_guards()
    lock = gpu_session(led, L)
    t0 = time.monotonic(); deadline = t0 + remaining
    led('GPU_START', hard_deadline_in_s=round(remaining, 1))
    argv = [MC_PY, '-B', str(Path(__file__).resolve()), 'minicheck-worker', '--pairs', str(out / 'pairs.jsonl'), '--out', str(out / 'M.partial.jsonl'),
            '--chunk', str(a.chunk)]
    proc = launch_guarded(argv, deadline=deadline, env=guarded_env(dict(CUDA_DEVICE_ORDER='PCI_BUS_ID', CUDA_VISIBLE_DEVICES=gpu_index_of(L.GPU))),
                          log=out / 'worker.log')
    sampler = GPUSampler(L.GPU, proc.pid, led, lambda: kill_group(proc)); sampler.start()
    done = []
    try:
        proc.wait()
    finally:
        kill_group(proc); sampler.stop.set()
        gpu_s = round(time.monotonic() - t0, 1)
        done = read_jsonl(out / 'M.partial.jsonl') if (out / 'M.partial.jsonl').exists() else []
        got = {d['pair_id'] for d in done}
        write_jsonl(out / 'M.jsonl', done + [dict(p, status='not_executed') for p in pairs if p['pair_id'] not in got])
        led('PHASE_END', gpu_s=gpu_s, gpu=sampler.summary(), worker_rc=proc.returncode, scored=len(done), not_executed=len(pairs) - len(done))
        lock.close()
    print(json.dumps(dict(out=str(out), pairs=len(pairs), scored=len(done), gpu_s=gpu_s, rc=proc.returncode)))


def cmd_minicheck_worker(a):
    """Inside the minicheck env under worker_guard. Official MiniCheck; keeps its 4 outputs + native lengths + chunk audit."""
    import nltk
    t0 = time.monotonic()
    from minicheck.minicheck import MiniCheck
    sc = MiniCheck(model_name='Bespoke-MiniCheck-7B', enable_prefix_caching=True, cache_dir=str(MC_CACHE))
    llm = sc.model; tok = llm.tokenizer
    print(json.dumps(dict(event='LOADED', load_s=round(time.monotonic() - t0, 1), max_model_len=llm.max_model_len,
                          default_chunk_size=llm.default_chunk_size)), flush=True)
    views = {v['view_id']: v['document'] for v in read_jsonl(A_POOL / 'runtime/views.private.jsonl')}
    pairs = read_jsonl(a.pairs)
    with open(a.out, 'a', encoding='utf-8') as f:
        for k in range(0, len(pairs), a.chunk):
            ch = pairs[k:k + a.chunk]; c0 = time.monotonic()
            docs = [views[p['view_id']] for p in ch]; claims = [p['claim'] for p in ch]
            label, score, used, per_chunk = sc.score(docs=docs, claims=claims)
            for p, d, lb, s, u, pc in zip(ch, docs, label, score, used, per_chunk):
                sents = nltk.sent_tokenize(p['claim'])
                ptoks = [len(tok(llm.apply_chat_template(cu, st), add_special_tokens=False)['input_ids']) for cu in u for st in sents]
                f.write(canon(dict(p, status='ok', pred_label=int(lb), final_score=float(s), n_chunks=len(u),
                                   chunk_sha256=[sha_bytes(cu.encode()) for cu in u], coverage_whole_document=nows(''.join(u)) == nows(d),
                                   support_prob_per_chunk=[[float(x) for x in row] for row in pc.tolist()], claim_sentences=len(sents),
                                   doc_native_tokens=len(tok(d, add_special_tokens=False)['input_ids']), max_prompt_native_tokens=max(ptoks),
                                   chunk_wall_s=round(time.monotonic() - c0, 2))) + '\n')
            f.flush(); os.fsync(f.fileno())
            print(json.dumps(dict(event='CHUNK', start=k, n=len(ch), wall_s=round(time.monotonic() - c0, 2))), flush=True)


# -------------------------------------------------------------------------------------------------------------- merge
def mc_status(m):
    if not m or m.get('status') != 'ok':
        return 'unusable_not_executed'
    if m['n_chunks'] != 1 or not m['coverage_whole_document']:
        return 'unusable_chunking'
    return 'yes' if m['pred_label'] == 1 else 'no'


def item_status(it, mc):
    """DISPOSITION_RULE_v3 on one view (MiniCheck support never clears subject / time / condition / applicability errors)."""
    st, errs = it['status'], it['errors']
    if errs:
        return 'semantic_error'
    if st == 'not_personal':
        return 'not_personal'
    if st == 'unknown':
        return 'unresolved'
    if st == 'not_in_evidence':
        return 'semantic_error'
    if st == 'contradicted':
        return 'disagreement_J-_MC+' if mc == 'yes' else 'semantic_error'
    if not any(e.get('verified') for e in it['evidence']) or mc.startswith('unusable'):
        return 'unresolved'
    return 'confirmed' if mc == 'yes' else 'disagreement_J+_MC-'


def view_result(rec, v, Jr, JMr, M, policy, Jall):
    j = (Jr or {}).get('judgement')
    if not Jr or Jr.get('status') != 'ok' or not j:
        return dict(valid=False, reason='J_missing_or_failed', items={}, disposition=None)
    items = {f'J:{it["id"]}': it for it in j['items'] + j['missed']}
    others = [] if rec['identical'] else omitted_union(Jall, rec, v)
    jm = (JMr or {}).get('judgement') if JMr and JMr.get('status') == 'ok' else None
    for it in (jm or {}).get('items') or []:
        items[f'JM:{it["id"]}'] = it
    st = {}
    for k, it in items.items():
        s = item_status(it, mc_status(M.get((v, norm(it['text'])))))
        if s.startswith('disagreement'):
            res = policy.get('resolve', {}).get(s, {}).get(it['id'][0])
            s = {'teacher': 'confirmed' if s == 'disagreement_J+_MC-' else 'semantic_error',
                 'minicheck': 'semantic_error' if s == 'disagreement_J+_MC-' else 'confirmed'}.get(res, s)
        st[k] = dict(status=s, text=it['text'], j_status=it['status'], errors=it['errors'])
    if others and not jm:
        st['JM:missing'] = dict(status='unresolved', text=f'{len(others)} items missed on another view not judged here')
    valid = (all(x['status'] in ('confirmed', 'not_personal') for x in st.values()) and j['axes']['task_completion'] == 'complete'
             and not j['severe_errors'] and j['disposition'] == 'keep'
             and not (j['memory_dependency'] == 'required' and j['grounded_personalization'] in ('partial', 'absent')))
    return dict(valid=valid, items=st, axes=j['axes'], memory_dependency=j['memory_dependency'], grounded_personalization=j['grounded_personalization'],
                evidence_sufficiency=j['evidence_sufficiency'], severe_errors=j['severe_errors'], disposition=j['disposition'], repair_basis=j['repair_basis'])


def pair_disposition(r, vr, revised, repair_kind=None):
    allst = [x['status'] for res in vr.values() for x in res['items'].values()]
    dis = any(s.startswith('disagreement') for s in allst); unres = any(s == 'unresolved' for s in allst)
    failed = any(res.get('reason') for res in vr.values())
    valid = [vr[v]['valid'] for v in r['view_ids']]
    if all(valid):
        if revised:
            return 'conditional' if repair_kind in ('conditional', 'clarification', 'uncertainty') else 'repaired'
        return 'keep' if r['lexical'] == 'kept' else 'restore'
    if revised:
        return 'repair_failed'
    bad = [v for v in r['view_ids'] if not vr[v]['valid']]
    if any(valid) and not failed and all(vr[v]['disposition'] == 'semantic_adaptation' and all(
            x['status'] in ('confirmed', 'not_personal') or (x['status'] == 'semantic_error' and x.get('errors') == ['time_state'])
            for x in vr[v]['items'].values()) for v in bad):
        return 'semantic_adaptation'
    if dis:
        return 'unknown_disagreement'
    if not unres and not failed and any(vr[v]['disposition'] in ('repair', 'conditional') for v in r['view_ids']):
        return 'conditional_candidate' if any(vr[v]['disposition'] == 'conditional' for v in r['view_ids']) else 'repair_candidate'
    return 'unknown'


def cmd_merge(a):
    recs, targets = _scoped(a)
    J = _load_multi(a.j_in); JM = _load_multi(a.jm_in)
    M = {}
    for p in a.m_in.split(','):
        M.update({(m['view_id'], norm(m['claim'])): m for m in read_jsonl(p)})
    E = _load_multi(a.e_in); P = _load_multi(a.p_in)
    policy = json.load(open(a.policy)) if a.policy else {}
    R = _load_multi(a.r_in)
    out, counts = [], {}
    for r in recs:
        vr = {v: view_result(r, v, J.get(f"{r['example_id']}|{v}"), JM.get(f"{r['example_id']}|{v}"), M, policy, J) for v in r['view_ids']}
        d = pair_disposition(r, vr, targets is not None, (targets or {}).get(r['example_id'], {}).get('repair_kind'))
        counts[d] = counts.get(d, 0) + 1
        row = dict(example_id=r['example_id'], phase=r['phase'], disposition=d, lexical=r['lexical'], revised=targets is not None,
                   target=target_of(r, targets), target_sha256=sha_bytes(target_of(r, targets).encode()),
                   views={side_name(r, v): vr[v] for v in r['view_ids']},
                   e_status=E.get(r['example_id'], {}).get('status'), p_status=P.get(r['example_id'], {}).get('status'))
        if targets is not None and r['example_id'] in R:
            row['repair'] = dict(original=r['response'], result=R[r['example_id']].get('result'))
        out.append(row)
    write_jsonl(a.out, out)
    if a.repair_ids_out:
        Path(a.repair_ids_out).write_text(''.join(x['example_id'] + '\n' for x in out if x['disposition'] in ('repair_candidate', 'conditional_candidate')))
    print(json.dumps(dict(records=len(out), counts=counts, rule_sha256=sha_file(CONTRACT / 'DISPOSITION_RULE_v3.json'),
                          policy_sha256=sha_file(a.policy) if a.policy else None)))


def cmd_targets(a):
    """R outputs -> revised targets for re-verification (one repair; unknown / failed parse -> repair_failed, never retried)."""
    rows, failed = [], []
    for r in read_jsonl(a.r_in):
        o = r.get('result')
        if r.get('status') == 'ok' and o and o.get('kind') != 'unknown':
            rows.append(dict(example_id=r['key'], target=o['revised_target'], repair_kind=o['kind'], semantic_adaptation_candidate=o['semantic_adaptation_candidate']))
        else:
            failed.append(dict(example_id=r['key'], status=r.get('status'), kind=(o or {}).get('kind')))
    write_jsonl(a.out, rows); write_jsonl(Path(a.out).with_suffix('.failed.jsonl'), failed)
    print(json.dumps(dict(revised=len(rows), repair_failed_before_recheck=len(failed))))


# ------------------------------------------------------------------- NAA v2.1 behaviour revision H3 (PR #69 s4.2, optional)
# The existing 27B GPTQ-Int4 teacher on the SAME H2 messages (identical tokenizer.json + chat template bytes as Qwen35, so the
# native prompt equals the H2 Qwen35 input ids), Non-Thinking natural reply, greedy, 384 new tokens. No E/P/J/M/R chain, no
# retry on a length stop (deterministic), one retry only on a transport error. Own approval protocol; refuses before any
# lock / device / byte read without it.
H3_APPROVAL_PROTOCOL = 'naa-v21-guidance-h3-approval-v1'
H3_REQUESTS_PROTOCOL = 'naa-v21-guidance-h3-requests-v1'
H3_CFG = dict(thinking=False, max_new=384)
H3_MAX_GPU_S = 3600.
# researcher 12-04 (length 1024): the sealed H3 outputs that hit 384 are re-run once at 1024 (same messages / teacher / greedy /
# non-thinking / seed / np / max_model_len); exactly one attempt per request, a transport error stays a failure (no retry).
H3_LENGTH_RECOVERY_PROTOCOL = 'naa-v21-length-recovery-h3-requests-v1'
H3_LENGTH_RECOVERY_CFG = dict(H3_CFG, max_new=1024)


def h3_mode(rows):
    """(cfg, attempts) for one H3 request file: the frozen 384 H3 run, or the 1024 length recovery; never mixed."""
    protos = {r.get('protocol') for r in rows}
    if protos == {H3_REQUESTS_PROTOCOL}:
        cfg, attempts = H3_CFG, (1, 2)
    elif protos == {H3_LENGTH_RECOVERY_PROTOCOL}:
        cfg, attempts = H3_LENGTH_RECOVERY_CFG, (1,)
    else:
        raise ContractError('H3 request protocol differs from the frozen H3 / length-recovery protocols')
    if any(r['decode'] != dict(max_new_tokens=cfg['max_new'], greedy=True, enable_thinking=False) for r in rows):
        raise ContractError('H3 request protocol / decode differs from the frozen H3 decode')
    return cfg, attempts


def h3_approval_check(path, requests_path):
    ap = json.load(open(path))
    for k, v in dict(protocol=H3_APPROVAL_PROTOCOL, authorized=True).items():
        if ap.get(k) != v:
            raise ContractError(f'approval {k}={ap.get(k)!r} != {v!r}')
    actual = dict(requests_sha256=sha_file(requests_path), code_sha256=sha_file(__file__), identity_sha256=sha_file(IDENTITY),
                  chat_template_sha256=sha_file(CHAT_TEMPLATE),
                  executor_checkout_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip())
    for k, v in actual.items():
        if ap['binds'].get(k) != v:
            raise ContractError(f'approval binds {k}={ap["binds"].get(k)} but actual {v}')
    if not 0 < float(ap['max_gpu_seconds']) <= H3_MAX_GPU_S:
        raise ContractError('H3 GPU cap outside (0, 3600]')
    ev = ap.get('researcher_evidence') or {}
    rec = Path(ev.get('record', ''))
    if not rec.is_file() or json.load(open(rec)).get('verbatim_sha256') != ev.get('verbatim_sha256'):
        raise ContractError('approval lacks a recorded researcher instruction')
    return ap


def cmd_natural(a):
    ap = h3_approval_check(a.approval, a.requests)                       # before any lock / device / byte read
    rows = read_jsonl(a.requests)
    cfg, attempts = h3_mode(rows)
    if a.max_model_len < max(r['native_input_tokens'] for r in rows) + cfg['max_new']:
        raise ContractError('max_model_len cannot hold the longest input + the output cap')
    if len({r['logical_id'] for r in rows}) != len(rows):
        raise ContractError('duplicate H3 logical ids')
    ident = json.load(open(IDENTITY))
    if sha_file(CHAT_TEMPLATE) != ident['teacher']['chat_template']['sha256']:
        raise ContractError('chat template differs from the pinned identity')
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    led = Ledger(out / 'LEDGER.jsonl')
    budget = float(ap['max_gpu_seconds']) - TEARDOWN_RESERVE_S
    led('PHASE_START', phase='h3_natural', approval_sha256=sha_file(a.approval), requests_sha256=sha_file(a.requests),
        code_sha256=sha_file(__file__), requests=len(rows), phase_budget_s=round(budget, 1), np=a.np, max_model_len=a.max_model_len,
        decode=dict(GREEDY, **cfg), attempts_per_request=len(attempts))
    a.engine = 'vllm'
    snapshot, idt = _verify_teacher_bytes(a, ident, led)
    L = historical_guards()
    lock = gpu_session(led, L)
    eng = VllmEngine(led, np_slots=a.np, uuid=L.GPU, max_model_len=a.max_model_len, snapshot=snapshot)
    results = []
    try:
        eng.start(deadline=time.monotonic() + budget, log=out / 'server.log')
        deadline = eng.t0 + budget

        def one(r):
            base = dict(logical_id=r['logical_id'], view_id=r['view_id'], request_sha256=r['request_sha256'], teacher=idt)
            for attempt in attempts:
                left = deadline - time.monotonic()
                if left < 30:
                    led('NOT_EXECUTED', key=r['logical_id'], kind='H3', request_sha256=r['request_sha256'], reason='hard_deadline_near')
                    return dict(base, status='not_executed')
                t0 = time.monotonic()
                led('ATTEMPT_START', key=r['logical_id'], kind='H3', attempt=attempt, request_sha256=r['request_sha256'])
                try:
                    res = eng.chat(r['messages'], cfg=cfg, seed=0, timeout=min(a.timeout, left))
                except Exception as ex:  # noqa: BLE001 - every failure is a ledger record
                    led('ATTEMPT_RESULT', key=r['logical_id'], kind='H3', attempt=attempt, request_sha256=r['request_sha256'],
                        status='transport_error', error=repr(ex)[:300], wall_s=round(time.monotonic() - t0, 2))
                    continue
                rec = dict(status='ok' if res['content'].strip() else 'empty', finish=res['finish'], prompt_tokens=res.get('prompt_tokens'),
                           completion_tokens=res.get('completion_tokens'), wall_s=round(time.monotonic() - t0, 2),
                           prompt_ids_match=res.get('prompt_tokens') == r['native_input_tokens'], reasoning_chars=len(res['reasoning']))
                led('ATTEMPT_RESULT', key=r['logical_id'], kind='H3', attempt=attempt, request_sha256=r['request_sha256'], **rec)
                return dict(base, **rec, attempts=attempt, output=res['content'], reasoning=res['reasoning'])
            return dict(base, status='transport_error', attempts=len(attempts))
        with cf.ThreadPoolExecutor(a.np) as ex:
            results = list(ex.map(one, rows))
    finally:
        gpu_s = eng.stop()
        led('PHASE_END', gpu_s=gpu_s, gpu=eng.sampler.summary() if getattr(eng, 'sampler', None) else None,
            server_rc=eng.proc.returncode if getattr(eng, 'proc', None) else None)
        lock.close()
        write_jsonl(out / 'H3_OUTPUTS.private.jsonl', results)
    print(json.dumps(dict(out=str(out), gpu_s=gpu_s, status={s: sum(r.get('status') == s for r in results)
                                                            for s in {r.get('status') for r in results}})))


# ------------------------------------------------------------------------------------------------------------- report
def cmd_report(a):
    rep = {}
    for led in sorted(Path(a.stage_dir).glob('*/LEDGER.jsonl')):
        ph = led.parent.name; r = rep.setdefault(ph, dict(by_kind={}))
        for e in read_jsonl(led):
            if e['event'] == 'LOAD_OK':
                r.update(load_s=e['load_s'], n_ctx=e.get('n_ctx'), slots=e.get('total_slots'), build=e.get('build'))
            elif e['event'] == 'GPU_START' and e.get('cmd'):
                r['np'] = next((e['cmd'][i + 1] for i, x in enumerate(e['cmd']) if x == '--parallel'), None)
            elif e['event'] == 'PHASE_END':
                r.update(gpu_s=e['gpu_s'], gpu=e.get('gpu'), worker_rc=e.get('worker_rc'), server_rc=e.get('server_rc'))
            elif e['event'] == 'ATTEMPT_RESULT':
                k = r['by_kind'].setdefault(e['kind'], dict(attempts=0, ok=0, truncated=0, transport=0, parse_fail={}, prompt_tokens=0, prompt_n=0,
                                                            completion_tokens=0, prompt_ms=0., predicted_ms=0., wall_s=0., max_prompt_tokens=0))
                k['attempts'] += 1; s = e.get('status')
                k['ok'] += s == 'ok'; k['truncated'] += s == 'truncated'; k['transport'] += s == 'transport_error'
                if s not in ('ok', 'truncated', 'transport_error'):
                    k['parse_fail'][s] = k['parse_fail'].get(s, 0) + 1
                for f in ('prompt_tokens', 'prompt_n', 'completion_tokens'):
                    k[f] += e.get(f) or 0
                for f in ('prompt_ms', 'predicted_ms', 'wall_s'):
                    k[f] += e.get(f) or 0.
                k['max_prompt_tokens'] = max(k['max_prompt_tokens'], e.get('prompt_tokens') or 0)
            elif e['event'] in ('NOT_EXECUTED', 'SAFETY_STOP', 'GPU_SAMPLE_ERROR'):
                r[e['event']] = r.get(e['event'], 0) + 1
        for k in r['by_kind'].values():
            k['mean_completion_tokens'] = round(k['completion_tokens'] / max(1, k['attempts']), 1)
            k['per_slot_prefill_tok_s'] = round(k['prompt_n'] / max(1e-9, k['prompt_ms'] / 1e3), 1)
            k['per_slot_decode_tok_s'] = round(k['completion_tokens'] / max(1e-9, k['predicted_ms'] / 1e3), 1)
        busy = sum(k['completion_tokens'] for k in r['by_kind'].values())
        if r.get('gpu_s') and r.get('load_s') is not None:
            r['aggregate_decode_tok_s_after_load'] = round(busy / max(1e-9, r['gpu_s'] - r['load_s']), 1)
    rep['stage_gpu_s'] = round(sum(v.get('gpu_s', 0) for v in rep.values() if isinstance(v, dict)), 1)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps(rep, ensure_ascii=False)[:6000])


# -------------------------------------------------------------------------------------------------------------- fetch
def cmd_fetch(a):
    """Stage 0 only: pinned revisions, every file sha256-verified against SEMVER_IDENTITY (LFS oids from the HF API)."""
    ident = json.load(open(IDENTITY)); ap = json.load(open(a.approval))
    if ap.get('protocol') != APPROVAL_PROTOCOL or not ap.get('authorized') or ap.get('stage') != 0 or not ap.get('model_download'):
        raise ContractError('fetch needs the stage-0 approval with model_download=true')
    os.environ.update(HF_HOME=str(S / 'cache/hf'), HF_HUB_DISABLE_TELEMETRY='1', TMPDIR=str(S / 'tmp'))  # never the root disk
    from huggingface_hub import hf_hub_download, snapshot_download
    rec = dict(protocol='naa-semver-fetch-v1', utc=now(), files={})
    GGUF.parent.mkdir(parents=True, exist_ok=True)
    t = ident['teacher']
    p = hf_hub_download(t['repo'], 'Qwen3.5-27B-Q4_K_M.gguf', revision=t['commit'], local_dir=str(GGUF.parent))
    rec['files'][str(GGUF)] = dict(sha256=sha_file(p), bytes=os.path.getsize(p), mtime=os.stat(p).st_mtime)
    if rec['files'][str(GGUF)]['sha256'] != t['weights']['Qwen3.5-27B-Q4_K_M.gguf']['sha256']:
        raise ContractError('GGUF sha256 mismatch')
    m = ident['minicheck']['model']
    snap = snapshot_download(m['repo'], revision=m['commit'], cache_dir=str(MC_CACHE))
    for name, w in m['weights'].items():
        q = os.path.join(snap, name); h = sha_file(q)
        rec['files'][q] = dict(sha256=h, bytes=os.path.getsize(q), mtime=os.stat(q).st_mtime)
        if h != w['sha256']:
            raise ContractError(f'MiniCheck {name} sha256 mismatch')
    ref = MC_CACHE / 'models--bespokelabs--Bespoke-MiniCheck-7B/refs/main'
    ref.parent.mkdir(parents=True, exist_ok=True); ref.write_text(m['commit'])  # offline 'main' resolves to the pinned commit
    rec['minicheck_snapshot'] = snap
    json.dump(rec, open(S / 'models/FETCH_RECEIPT.json', 'w'), indent=1)
    print(json.dumps(dict(files=len(rec['files']))))


def cmd_fetch_substitute(a):
    """Decision-7 supplementary authorization: the single teacher substitution Qwen/Qwen3.5-27B-GPTQ-Int4 @ pinned commit;
    every file (weights + config/tokenizer) verified against the HF tree pinned in SEMVER_IDENTITY (LFS sha256 where present)."""
    ident = json.load(open(IDENTITY)); ap = json.load(open(a.approval)); t = ident['teacher_substitute']
    if ap.get('protocol') != APPROVAL_PROTOCOL or not ap.get('authorized') or ap.get('model_download') != t['repo'] + '@' + t['commit']:
        raise ContractError('substitute fetch needs its approval')
    os.environ.update(HF_HOME=str(S / 'cache/hf'), HF_HUB_DISABLE_TELEMETRY='1', TMPDIR=str(S / 'tmp'))
    from huggingface_hub import snapshot_download
    snap = snapshot_download(t['repo'], revision=t['commit'], cache_dir=str(SUB_CACHE))
    rec = dict(protocol='naa-semver-fetch-v1', utc=now(), repo=t['repo'], commit=t['commit'], snapshot=snap, files={})
    for name, w in t['files'].items():
        q = os.path.join(snap, name)
        rec['files'][name] = dict(bytes=os.path.getsize(q), sha256=sha_file(q), mtime=os.stat(q).st_mtime)
        if rec['files'][name]['bytes'] != w['bytes'] or (w['sha256'] and rec['files'][name]['sha256'] != w['sha256']):
            raise ContractError(f'substitute file mismatch: {name}')
    json.dump(rec, open(S / 'models/FETCH_RECEIPT_SUBSTITUTE.json', 'w'), indent=1)
    print(json.dumps(dict(files=len(rec['files']), snapshot=snap)))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('scope'); s.add_argument('--phase', required=True, choices=['smoke', 'regression', 'calibration', 'remaining'])
    s.add_argument('--ids'); s.add_argument('--out', required=True)
    f = sub.add_parser('fetch'); f.add_argument('--approval', required=True)
    fs = sub.add_parser('fetch-substitute'); fs.add_argument('--approval', required=True)
    for name in ('teacher', 'minicheck'):
        g = sub.add_parser(name)
        for k in ('--scope', '--approval', '--out'):
            g.add_argument(k, required=True)
        g.add_argument('--stage', type=int, required=True); g.add_argument('--targets'); g.add_argument('--ids-subset')
        g.add_argument('--phase-cap-s', type=float)
    t = sub.choices['teacher']
    t.add_argument('--e-in'); t.add_argument('--p-in'); t.add_argument('--j-in'); t.add_argument('--jm-in')
    t.add_argument('--kinds', required=True); t.add_argument('--engine', choices=['vllm', 'llama'], default='vllm')
    t.add_argument('--np', type=int, default=24); t.add_argument('--max-model-len', type=int, default=20480); t.add_argument('--ctx-per-slot', type=int, default=20480)
    t.add_argument('--timeout', type=float, default=1500.); t.add_argument('--repair-ids'); t.add_argument('--repair-from-j', type=int, default=0)
    t.add_argument('--j-thinking', choices=['on', 'off'], default='on')
    mc = sub.choices['minicheck']
    mc.add_argument('--chunk', type=int, default=128)
    mc.add_argument('--group', action='append', required=True, help='E,P,J,JM jsonl paths of one target set (repeat for revised targets)')
    w = sub.add_parser('minicheck-worker'); w.add_argument('--pairs', required=True); w.add_argument('--out', required=True); w.add_argument('--chunk', type=int, default=128)
    m = sub.add_parser('merge')
    for k in ('--scope', '--e-in', '--p-in', '--j-in', '--m-in', '--out'):
        m.add_argument(k, required=True)
    m.add_argument('--jm-in', default=''); m.add_argument('--targets'); m.add_argument('--ids-subset'); m.add_argument('--r-in', default=''); m.add_argument('--policy')
    m.add_argument('--repair-ids-out')
    tg = sub.add_parser('targets'); tg.add_argument('--r-in', required=True); tg.add_argument('--out', required=True)
    r = sub.add_parser('report'); r.add_argument('--stage-dir', required=True); r.add_argument('--out', required=True)
    n = sub.add_parser('natural', help='NAA v2.1 H3: existing 27B on the frozen H2 messages (approval-gated)')
    n.add_argument('--requests', required=True); n.add_argument('--approval', required=True); n.add_argument('--out', required=True)
    n.add_argument('--np', type=int, default=4); n.add_argument('--max-model-len', type=int, default=12288)
    n.add_argument('--timeout', type=float, default=600.)
    a = ap.parse_args(argv)
    dict(scope=cmd_scope, fetch=cmd_fetch, teacher=cmd_teacher, minicheck=cmd_minicheck, merge=cmd_merge, targets=cmd_targets, report=cmd_report,
         natural=cmd_natural,
         **{'minicheck-worker': cmd_minicheck_worker, 'fetch-substitute': cmd_fetch_substitute})[a.cmd](a)


if __name__ == '__main__':
    main()
