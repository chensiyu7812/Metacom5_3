#!/usr/bin/env python3
"""Decision-7 semantic supervision runtime (B). Self-contained (stdlib + the official tools inside their own envs).

  units      CPU (refchecker env): fixed-pool pairs x scope ids -> one unit per pair: shared target with official RefChecker
             sentence ids (RCText), current request, both side inputs (student-visible messages), identical-input flag
  fetch      Stage 0 (minicheck env): download the pinned weights at the pinned revisions, verify every sha256 (approval)
  teacher    GPU (refchecker env): ONE llama-server session (pinned binary / GGUF / chat template) running kinds in order:
               E  official RefChecker LLMExtractor subsentence claims (custom_llm_api_func -> local teacher), shared by sides
               P  implicit user premises (questions / suggestions / empathy), parsed by the official parse_claims
               J  Thinking judgement per side input (identical inputs judged once)
               R  Thinking minimal repair (clean-side input), at most once per pair
  minicheck  GPU (minicheck env): official MiniCheck('Bespoke-MiniCheck-7B') P(yes) for every item x side input (whole input)
  merge      CPU: DISPOSITION_RULE -> keep / restore / repair-candidates / conditional / state_divergent / unknown
  report     CPU: ledger -> VRAM, prefill / decode throughput, think length, parse failures, GPU s, next-stage projection
Every GPU command refuses before any lock / device access without a naa-semver-approval-v1 for its stage. GPU seconds are
the wall time a model process holds the GPU; the stage cap is enforced over all phase ledgers of the stage.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / 'project/docs/need_aware_agent_20261127/resource_learning_20261202/b_w1'
PROMPTS = DOCS / 'semver_prompts_v1'
B = Path('/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b')
S = B / 'semver'
IDENTITY = S / 'plan/SEMVER_IDENTITY.json'
LLAMA_SERVER = S / 'runtime/llama.cpp-b12900/src/build/bin/llama-server'
GGUF = S / 'models/teacher/Qwen3.5-27B-Q4_K_M.gguf'
MC_CACHE = S / 'models/minicheck'
NLTK_DATA = S / 'runtime/nltk_data_v2'
CHAT_TEMPLATE = Path('/opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b/chat_template.jinja')
GPU_LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
APPROVAL_PROTOCOL = 'naa-semver-approval-v1'
REQUEST_MARK = 'Current request from the user:'
THINK = dict(temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=1.5, repeat_penalty=1.0)
GREEDY = dict(temperature=0.0, top_p=1.0, top_k=1, min_p=0.0, presence_penalty=0.0, repeat_penalty=1.0)
MAX_NEW = dict(E=1024, P=768, J=6144, R=4096)
THINK_BUDGET = dict(J=4608, R=3072)  # llama-server --reasoning-budget: thinking ends (marker injected) before max_new
SUPPORT = {'supported', 'contradicted', 'not_in_evidence', 'not_personal'}
FLAGS = {'subject', 'time_state', 'condition'}
NEED = {'applicable', 'partly_applicable', 'not_applicable'}
TASK = {'complete', 'partial', 'fails'}
DISPOSITION = {'keep', 'repairable', 'needs_conditional', 'unknown'}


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


class Ledger:
    """Append-only, thread-safe; every event carries the sha256 of the previous one (tamper evidence)."""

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
                f.write(canon(e) + '\n')
            return e


def prompts_manifest():
    """sha of every prompt / rule file; the approval binds MANIFEST.sha256 and each line must still hold."""
    man = PROMPTS / 'MANIFEST.sha256'
    for line in open(man):
        h, name = line.split()
        if sha_file(PROMPTS / name) != h:
            raise ContractError(f'prompt file changed after its manifest: {name}')
    return sha_file(man)


def prompt(name):
    return (PROMPTS / name).read_text(encoding='utf-8')


# ------------------------------------------------------------------------------------------------------------- approval
def approval_check(path, *, stage, scope_sha, pool, gpu):
    ap = json.load(open(path))
    need = dict(protocol=APPROVAL_PROTOCOL, authorized=True, stage=stage)
    for k, v in need.items():
        if ap.get(k) != v:
            raise ContractError(f'approval {k}={ap.get(k)!r} != {v!r}')
    binds = ap['binds']
    actual = dict(identity_sha256=sha_file(IDENTITY), prompts_manifest_sha256=prompts_manifest(), scope_sha256=scope_sha,
                  pool_G1_sha256=pool['G1'], pool_Gclean_sha256=pool['Gclean'])
    for k, v in actual.items():
        if binds.get(k) != v:
            raise ContractError(f'approval binds {k}={binds.get(k)} but actual {v}')
    if gpu and int(ap['gpu_index']) != int(gpu):
        raise ContractError('approval gpu_index mismatch')
    ev = ap.get('researcher_evidence') or {}
    rec = Path(ev.get('record', ''))
    if not rec.is_file() or json.load(open(rec)).get('verbatim_sha256') != ev.get('verbatim_sha256'):
        raise ContractError('approval lacks a recorded researcher instruction')
    if not float(ap['stage_cap_gpu_s']) > 0:
        raise ContractError('approval without a positive stage cap')
    return ap


def stage_used_gpu_s(stage_dir):
    used = 0.
    for p in Path(stage_dir).glob('*/LEDGER.jsonl'):
        ev = read_jsonl(p); end = [e for e in ev if e['event'] == 'PHASE_END']
        if end:
            used += float(end[-1]['gpu_s'])
        else:  # a phase that died without PHASE_END still spent its wall time (same process clock)
            used += max(0., ev[-1]['mono'] - ev[0]['mono'])
    return used


@contextlib.contextmanager
def gpu_lock():
    fd = os.open(GPU_LOCK, os.O_RDWR | os.O_CREAT, 0o664)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ContractError('another GPU job holds the exclusive lock (sequential GPU rule)')
        yield
    finally:
        os.close(fd)


def gpu_name_mem(idx):
    out = subprocess.run(['nvidia-smi', f'--id={idx}', '--query-gpu=name,memory.used,memory.total', '--format=csv,noheader,nounits'],
                         capture_output=True, text=True, check=True).stdout.strip()
    name, used, tot = [x.strip() for x in out.split(',')]
    return name, int(used), int(tot)


# --------------------------------------------------------------------------------------------------------------- units
def current_request(messages):
    u = [m for m in messages if m['role'] == 'user'][-1]['content']
    i = u.rfind(REQUEST_MARK)
    return u[i + len(REQUEST_MARK):].strip() if i >= 0 else u.strip()


def render(messages):
    """Exactly what the student received, as one document (used by J and MiniCheck)."""
    return '\n\n'.join(f"[{m['role']}]\n{m['content']}" for m in messages)


def cmd_units(a):
    from refchecker.base import RCText  # official sentence ids
    g1 = {r['example_id']: r for r in read_jsonl(a.g1)}; gc = {r['example_id']: r for r in read_jsonl(a.gclean)}
    kept = {r['example_id'] for r in read_jsonl(a.lexical_kept)} if a.lexical_kept else set()
    ids = [l.strip() for l in open(a.scope) if l.strip()]
    trows = {r['example_id']: r for r in read_jsonl(a.targets)} if a.targets else {}
    targets = {k: v['target'] for k, v in trows.items()}
    out = []
    for i in ids:
        r, c = g1[i], gc[i]
        if r['chosen'] != c['chosen'] or r['example_id'] != c['example_id']:
            raise ContractError(f'{i}: G1/Gclean targets differ')
        tgt = targets.get(i, r['chosen']) if a.targets else r['chosen']
        if a.targets and i not in targets:
            continue
        rc = RCText(tgt)
        sides = {}
        for side, row in (('G1', r), ('Gclean', c)):
            doc = render(row['messages'])
            sides[side] = dict(messages=row['messages'], doc=doc, doc_sha256=sha_bytes(doc.encode()))
        out.append(dict(example_id=i, target=tgt, target_sha256=sha_bytes(tgt.encode()), original=tgt == r['chosen'],
                        question=current_request(r['messages']), indexed=rc.get_indexed_response(condense_newlines=True),
                        sentence_ids=rc.get_sentence_ids(), sides=sides, identical=sides['G1']['doc'] == sides['Gclean']['doc'],
                        lexical='kept' if i in kept else 'held', condition=r.get('condition'), target_origin=r.get('target_origin'),
                        repair_from=trows[i].get('repair_from') if i in trows else None))
    write_jsonl(a.out, out)
    print(json.dumps(dict(units=len(out), identical=sum(u['identical'] for u in out), scope_sha256=sha_file(a.scope),
                          units_sha256=sha_file(a.out))))


# ---------------------------------------------------------------------------------------------------------- llama-server
def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


class Teacher:
    def __init__(self, led, *, np_slots, ctx_per_slot, gpu, reasoning_budget):
        self.led, self.np, self.port = led, np_slots, free_port()
        self.cmd = [str(LLAMA_SERVER), '--model', str(GGUF), '--chat-template-file', str(CHAT_TEMPLATE), '--jinja',
                    '--n-gpu-layers', '999', '--ctx-size', str(np_slots * ctx_per_slot), '--parallel', str(np_slots),
                    '--flash-attn', 'on', '--reasoning-format', 'deepseek', '--host', '127.0.0.1', '--port', str(self.port),
                    '--no-webui', '--metrics', '--reasoning-budget', str(reasoning_budget)]
        self.env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
        self.gpu = gpu

    def start(self, log):
        self.t0 = time.monotonic()
        self.led('LOAD_START', cmd=self.cmd)
        self.proc = subprocess.Popen(self.cmd, env=self.env, stdout=open(log, 'a'), stderr=subprocess.STDOUT, start_new_session=True)
        while time.monotonic() - self.t0 < 900:
            if self.proc.poll() is not None:
                raise ContractError(f'llama-server exited rc={self.proc.returncode} during load')
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/health', timeout=5) as r:
                    if json.load(r).get('status') == 'ok':
                        name, used, tot = gpu_name_mem(self.gpu)
                        self.led('LOAD_OK', load_s=round(time.monotonic() - self.t0, 1), gpu=name, vram_used_mib=used, vram_total_mib=tot)
                        return
            except (urllib.error.URLError, ConnectionError, TimeoutError, json.JSONDecodeError):
                pass
            time.sleep(2)
        raise ContractError('llama-server not healthy within 900 s')

    def stop(self):
        if getattr(self, 'proc', None) and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL); self.proc.wait()
        return round(time.monotonic() - self.t0, 1)

    def chat(self, messages, *, thinking, max_new, seed, timeout):
        dec = THINK if thinking else GREEDY
        body = dict(messages=messages, max_tokens=max_new, seed=seed, stream=False, cache_prompt=True,
                    chat_template_kwargs=dict(enable_thinking=bool(thinking)), **dec)
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}/v1/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)


# ------------------------------------------------------------------------------------------------------------- parsers
def parse_j(content, item_ids, sentence_ids):
    m = re.findall(r'```json\s*(\{.*?\})\s*```', content or '', flags=re.S)
    if not m:
        return None, 'no_json_block'
    try:
        o = json.loads(m[-1])
    except json.JSONDecodeError:
        return None, 'json_decode'
    items = {it.get('id'): it for it in o.get('items', [])}
    if set(items) != set(item_ids):
        return None, 'item_ids_mismatch'
    for it in items.values():
        if it.get('support') not in SUPPORT or not set(it.get('flags') or []) <= FLAGS:
            return None, 'item_values'
    if o.get('need') not in NEED or o.get('task') not in TASK or o.get('disposition') not in DISPOSITION:
        return None, 'row_values'
    sid = set(sentence_ids)
    for x in o.get('missed') or []:
        if not {str(s) for s in x.get('sentences', [])} <= sid:
            return None, 'missed_sentence_ids'
    for x in o.get('errors') or []:
        if not {str(s) for s in x.get('sentences', [])} <= sid:
            return None, 'error_sentence_ids'
    if o['disposition'] in ('repairable', 'needs_conditional') and not o.get('errors'):
        return None, 'disposition_without_errors'
    return o, 'ok'


def parse_r(content):
    m = re.search(r'<revised>(.*?)</revised>', content or '', flags=re.S)
    if m and m.group(1).strip():
        return dict(revised=m.group(1).strip()), 'ok'
    u = re.search(r'<unrepairable\s+reason="(.*?)"\s*/>', content or '', flags=re.S)
    if u:
        return dict(unrepairable=u.group(1)), 'ok'
    return None, 'no_revised_block'


def parse_p(extractor, content, sentence_ids):
    """Official RefChecker parser; lines that carry no valid sentence id are counted (the parser drops them silently)."""
    body = (content or '').strip()
    if body.startswith('### Premises'):
        body = body[len('### Premises'):]
    if body.strip().lower().startswith('none'):
        return [], 'none', 0
    claims = extractor.parse_claims(content or '', claim_starting_prefix='### Premises', excluded_content_prefix='### Question',
                                    response_sentence_ids=sentence_ids)
    lines = [l for l in body.splitlines() if l.strip()]
    return [dict(text=c.content, sentences=c.attributed_sent_ids) for c in claims], ('ok' if claims else 'empty'), max(0, len(lines) - len(claims))


def items_for(e_row, p_row):
    items = [dict(id=f'C{k + 1}', kind='claim', text=c['text'], sentences=c['sentences']) for k, c in enumerate(e_row.get('claims') or [])]
    items += [dict(id=f'P{k + 1}', kind='premise', text=c['text'], sentences=c['sentences']) for k, c in enumerate(p_row.get('premises') or [])]
    return items


# ------------------------------------------------------------------------------------------------------- teacher phase
class Runner:
    def __init__(self, teacher, led, *, deadline, drain_s, timeout):
        self.t, self.led, self.deadline, self.drain, self.timeout = teacher, led, deadline, drain_s, timeout
        self.stop_submit = threading.Event()

    def call(self, key, kind, messages, *, thinking, parse, side=None):
        """One logical request, at most one retry (transport error, truncation or parse failure)."""
        rq = dict(kind=kind, messages=messages, thinking=thinking, max_new=MAX_NEW[kind], decode=THINK if thinking else GREEDY,
                  gguf_sha256=IDENT['teacher']['weights']['Qwen3.5-27B-Q4_K_M.gguf']['sha256'])
        rsha = sha_bytes(canon(rq).encode()); seed = int(rsha[:8], 16)
        last = None
        for attempt in (1, 2):
            if self.stop_submit.is_set() or time.monotonic() > self.deadline - self.drain:
                self.stop_submit.set(); self.led('NOT_EXECUTED', key=key, kind=kind, side=side, request_sha256=rsha, reason='stage_cap_drain')
                return dict(key=key, kind=kind, side=side, status='not_executed', request_sha256=rsha)
            t0 = time.monotonic()
            self.led('ATTEMPT_START', key=key, kind=kind, side=side, attempt=attempt, request_sha256=rsha)
            try:
                r = self.t.chat(messages, thinking=thinking, max_new=MAX_NEW[kind], seed=seed + attempt - 1, timeout=self.timeout)
            except Exception as ex:  # noqa: BLE001 - every failure is a ledger record, never a silent pass
                last = dict(status='transport_error', error=repr(ex)[:300])
                self.led('ATTEMPT_RESULT', key=key, kind=kind, side=side, attempt=attempt, request_sha256=rsha, wall_s=round(time.monotonic() - t0, 2), **last)
                continue
            ch = r['choices'][0]; msg = ch.get('message') or {}; tm = r.get('timings') or {}; us = r.get('usage') or {}
            content, reasoning, finish = msg.get('content') or '', msg.get('reasoning_content') or '', ch.get('finish_reason')
            parsed, pstat = (None, 'truncated') if finish == 'length' else parse(content)
            rec = dict(status='ok' if pstat in ('ok', 'none', 'empty') else pstat, finish=finish, prompt_tokens=us.get('prompt_tokens'),
                       completion_tokens=us.get('completion_tokens'), cache_n=tm.get('cache_n'), prompt_ms=tm.get('prompt_ms'),
                       predicted_ms=tm.get('predicted_ms'), wall_s=round(time.monotonic() - t0, 2), reasoning_chars=len(reasoning))
            self.led('ATTEMPT_RESULT', key=key, kind=kind, side=side, attempt=attempt, request_sha256=rsha, **rec)
            last = dict(rec, content=content, reasoning=reasoning, parsed=parsed, parse_status=pstat)
            if rec['status'] == 'ok':
                break
        return dict(key=key, kind=kind, side=side, request_sha256=rsha, **(last or {}))

    def pmap(self, fn, jobs):
        with cf.ThreadPoolExecutor(self.t.np) as ex:
            return list(ex.map(fn, jobs))


IDENT = {}


def cmd_teacher(a):
    global IDENT
    IDENT = json.load(open(IDENTITY))
    units = read_jsonl(a.units)
    pool = dict(G1=a.pool_g1_sha, Gclean=a.pool_gclean_sha)
    ap = approval_check(a.approval, stage=a.stage, scope_sha=sha_file(a.scope), pool=pool, gpu=a.gpu)
    stage_dir = Path(a.out).parent
    used = stage_used_gpu_s(stage_dir); remaining = float(ap['stage_cap_gpu_s']) - used
    if remaining < 300:
        raise ContractError(f'stage cap nearly spent: used {used:.0f} of {ap["stage_cap_gpu_s"]}')
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    led = Ledger(out / 'LEDGER.jsonl')
    kinds = a.kinds.split(',')
    led('PHASE_START', phase='teacher', kinds=kinds, units=len(units), units_sha256=sha_file(a.units), stage=a.stage,
        stage_cap_gpu_s=ap['stage_cap_gpu_s'], stage_used_before_s=round(used, 1), approval_sha256=sha_file(a.approval))
    gg = IDENT['teacher']['weights']['Qwen3.5-27B-Q4_K_M.gguf']
    if GGUF.stat().st_size != gg['bytes']:
        raise ContractError('GGUF size differs from the pinned identity')
    fetched = json.load(open(S / 'models/FETCH_RECEIPT.json'))
    if fetched['files'][str(GGUF)]['sha256'] != gg['sha256'] or fetched['files'][str(GGUF)]['mtime'] != GGUF.stat().st_mtime:
        raise ContractError('GGUF not the verified download (sha / mtime)')
    led('MODEL_BYTES_VERIFIED', gguf_sha256=gg['sha256'], chat_template_sha256=sha_file(CHAT_TEMPLATE), server_sha256=sha_file(LLAMA_SERVER))
    from refchecker.extractor import LLMExtractor
    from refchecker.base import RCText
    with gpu_lock():
        budget = max([THINK_BUDGET[k] for k in kinds if k in THINK_BUDGET] or [0])
        t = Teacher(led, np_slots=a.np, ctx_per_slot=a.ctx_per_slot, gpu=a.gpu, reasoning_budget=budget)
        try:
            t.start(out / 'server.log')
            run = Runner(t, led, deadline=t.t0 + remaining, drain_s=a.drain_s, timeout=a.timeout)
            prev = {k: {r['key']: r for r in read_jsonl(p)} for k, p in (('E', a.e_in), ('P', a.p_in), ('J', a.j_in)) if p}
            for kind in kinds:
                res = TEACHER_KINDS[kind](run, units, prev, LLMExtractor, RCText, a)
                write_jsonl(out / f'{kind}.jsonl', res); prev[kind] = {r['key']: r for r in res}
                led('KIND_DONE', kind=kind, rows=len(res), ok=sum(r.get('status') == 'ok' for r in res),
                    not_executed=sum(r.get('status') == 'not_executed' for r in res))
                if run.stop_submit.is_set():
                    break
        finally:
            gpu_s = t.stop()
            led('PHASE_END', gpu_s=gpu_s)
    print(json.dumps(dict(out=str(out), gpu_s=gpu_s)))


def kind_e(run, units, prev, LLMExtractor, RCText, a):
    by_prompt = {}

    def api(prompts):  # official custom_llm_api_func: list of official prompts -> list of texts
        jobs = [(by_prompt[p], p) for p in prompts]
        res = run.pmap(lambda j: run.call(j[0]['example_id'], 'E', [dict(role='user', content=j[1])], thinking=False,
                                          parse=lambda c: (c, 'ok' if c.strip() else 'empty_text')), jobs)
        for (u, _), r in zip(jobs, res):
            u['_E'] = r
        return [r.get('content') or '' for r in res]

    from refchecker.extractor.extractor_prompts import LLM_Triplet_To_Claim_PROMPT_Q
    for u in units:
        by_prompt[LLM_Triplet_To_Claim_PROMPT_Q.format(q=u['question'], r=u['indexed'])] = u
    ex = LLMExtractor(claim_format='subsentence', model='local-teacher', batch_size=run.t.np * 4)
    results = ex.extract(batch_responses=[u['target'] for u in units], batch_questions=[u['question'] for u in units],
                         max_new_tokens=MAX_NEW['E'], custom_llm_api_func=api) or []
    rows = []
    for k, u in enumerate(units):
        r = u.pop('_E', None) or dict(status='not_executed'); er = results[k] if k < len(results) else None
        content = (r.get('content') or '').strip()
        claims = [dict(text=c.content, sentences=c.attributed_sent_ids) for c in (er.claims if er else [])]
        if r.get('status') != 'ok':
            st = r.get('status')            # transport / truncated / not_executed: never a pass
        elif claims:
            st = 'ok'
        elif 'abstain' in content.lower():
            st = 'abstain'                  # official 'no claims' answer: J must still confirm (rule: never valid by itself)
        else:
            st = 'no_claims_parsed'
        rows.append(dict(key=u['example_id'], kind='E', status=st, claims=claims, raw=r.get('content'), request_sha256=r.get('request_sha256'),
                         rc_sentence_ids_equal=(er.response.get_sentence_ids() == u['sentence_ids']) if er else None))
    return rows


def kind_p(run, units, prev, LLMExtractor, RCText, a):
    ex = LLMExtractor(claim_format='subsentence', model='local-teacher')
    tpl = prompt('P_premise.txt')

    def one(u):
        r = run.call(u['example_id'], 'P', [dict(role='user', content=tpl.replace('{q}', u['question']).replace('{r}', u['indexed']))],
                     thinking=False, parse=lambda c: (c, 'ok'))
        if r.get('status') != 'ok':
            return dict(key=u['example_id'], kind='P', status=r.get('status'), premises=[], raw=r.get('content'), request_sha256=r.get('request_sha256'))
        prem, st, dropped = parse_p(ex, r['content'], u['sentence_ids'])
        return dict(key=u['example_id'], kind='P', status=st, premises=prem, unattributed_lines=dropped, raw=r['content'],
                    request_sha256=r['request_sha256'])
    return run.pmap(one, units)


def j_jobs(units, prev):
    jobs = []
    for u in units:
        e, p = prev['E'].get(u['example_id'], {}), prev['P'].get(u['example_id'], {})
        items = items_for(e, p)
        for side in (('G1',) if u['identical'] else ('G1', 'Gclean')):
            jobs.append((u, side, items))
    return jobs


def kind_j(run, units, prev, LLMExtractor, RCText, a):
    sys_p, tmpl = prompt('J_system.txt'), prompt('J_user.tmpl')

    def one(job):
        u, side, items = job
        lst = '\n'.join(f"{it['id']} [{', '.join(it['sentences'])}] {it['text']}" for it in items) or '(none extracted)'
        user = tmpl.replace('{conversation}', u['sides'][side]['doc']).replace('{indexed_reply}', u['indexed']).replace('{items}', lst)
        ids = [it['id'] for it in items]
        r = run.call(f"{u['example_id']}|{side}", 'J', [dict(role='system', content=sys_p), dict(role='user', content=user)],
                     thinking=True, side=side, parse=lambda c: parse_j(c, ids, u['sentence_ids']))
        return dict(key=f"{u['example_id']}|{side}", example_id=u['example_id'], kind='J', side=side,
                    covers=['G1', 'Gclean'] if u['identical'] else [side], items=items, status=r.get('status'),
                    judgement=r.get('parsed'), raw=r.get('content'), reasoning=r.get('reasoning'), request_sha256=r.get('request_sha256'))
    return run.pmap(one, j_jobs(units, prev))


def kind_r(run, units, prev, LLMExtractor, RCText, a):
    todo = {l.strip() for l in open(a.repair_ids) if l.strip()}
    sys_p, tmpl = prompt('R_system.txt'), prompt('R_user.tmpl')

    def one(u):
        errs = []
        for side in (('G1',) if u['identical'] else ('G1', 'Gclean')):
            j = prev['J'].get(f"{u['example_id']}|{side}") or {}
            for x in ((j.get('judgement') or {}).get('errors') or []):
                errs.append(f"- side {side}; sentences {x.get('sentences')}; items {x.get('items')}; fix: {x.get('fix')}")
        user = tmpl.replace('{conversation}', u['sides']['Gclean']['doc']).replace('{indexed_reply}', u['indexed']).replace('{errors}', '\n'.join(errs))
        r = run.call(u['example_id'], 'R', [dict(role='system', content=sys_p), dict(role='user', content=user)], thinking=True, parse=parse_r)
        return dict(key=u['example_id'], kind='R', status=r.get('status'), result=r.get('parsed'), raw=r.get('content'),
                    reasoning=r.get('reasoning'), request_sha256=r.get('request_sha256'))
    return run.pmap(one, [u for u in units if u['example_id'] in todo])


TEACHER_KINDS = dict(E=kind_e, P=kind_p, J=kind_j, R=kind_r)


# ------------------------------------------------------------------------------------------------------ minicheck phase
def cmd_minicheck(a):
    global IDENT
    IDENT = json.load(open(IDENTITY))
    units = {u['example_id']: u for u in read_jsonl(a.units)}
    ap = approval_check(a.approval, stage=a.stage, scope_sha=sha_file(a.scope), pool=dict(G1=a.pool_g1_sha, Gclean=a.pool_gclean_sha), gpu=a.gpu)
    stage_dir = Path(a.out).parent
    used = stage_used_gpu_s(stage_dir); remaining = float(ap['stage_cap_gpu_s']) - used
    if remaining < 300:
        raise ContractError('stage cap nearly spent')
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False); led = Ledger(out / 'LEDGER.jsonl')
    E = {r['key']: r for r in read_jsonl(a.e_in)}; P = {r['key']: r for r in read_jsonl(a.p_in)}
    J = read_jsonl(a.j_in) if a.j_in else []
    pairs, seen = [], set()  # (doc_sha, item_key) -> score once; identical side inputs share one score
    for i, u in units.items():
        items = items_for(E.get(i, {}), P.get(i, {}))
        items += [dict(id=f'M{k + 1}|{j["side"]}', kind='j_missed', text=x['text']) for j in J if j['example_id'] == i
                  for k, x in enumerate((j.get('judgement') or {}).get('missed') or [])]
        for side in ('G1', 'Gclean'):
            d = u['sides'][side]
            for it in items:
                k = (d['doc_sha256'], it['text'])
                if k not in seen:
                    seen.add(k); pairs.append(dict(example_id=i, doc_sha256=d['doc_sha256'], doc=d['doc'], item_id=it['id'], claim=it['text']))
    pairs.sort(key=lambda x: x['doc_sha256'])  # same evidence back to back -> prefix cache
    led('PHASE_START', phase='minicheck', pairs=len(pairs), units=len(units), stage=a.stage, stage_used_before_s=round(used, 1),
        approval_sha256=sha_file(a.approval))
    os.environ.update(CUDA_VISIBLE_DEVICES=str(a.gpu), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', NLTK_DATA=str(NLTK_DATA))
    rows = []
    with gpu_lock():
        t0 = time.monotonic(); led('LOAD_START')
        try:
            from minicheck.minicheck import MiniCheck
            sc = MiniCheck(model_name='Bespoke-MiniCheck-7B', enable_prefix_caching=True, cache_dir=str(MC_CACHE))
            name, mem, tot = gpu_name_mem(a.gpu)
            led('LOAD_OK', load_s=round(time.monotonic() - t0, 1), gpu=name, vram_used_mib=mem, vram_total_mib=tot)
            for k in range(0, len(pairs), a.chunk):
                if time.monotonic() - t0 > remaining - a.drain_s:
                    rows += [dict(x, doc=None, status='not_executed') for x in pairs[k:]]
                    led('NOT_EXECUTED', n=len(pairs) - k, reason='stage_cap_drain')
                    break
                ch = pairs[k:k + a.chunk]; c0 = time.monotonic()
                label, prob, _, _ = sc.score(docs=[x['doc'] for x in ch], claims=[x['claim'] for x in ch])
                for x, lb, pr in zip(ch, label, prob):
                    rows.append(dict(x, doc=None, status='ok', label=int(lb), p_yes=float(pr)))
                led('CHUNK', start=k, n=len(ch), wall_s=round(time.monotonic() - c0, 2))
        finally:
            gpu_s = round(time.monotonic() - t0, 1); led('PHASE_END', gpu_s=gpu_s)
    write_jsonl(out / 'M.jsonl', rows)
    print(json.dumps(dict(out=str(out), pairs=len(pairs), gpu_s=gpu_s)))


# -------------------------------------------------------------------------------------------------------------- merge
def side_result(u, side, items, jrow, mscores):
    """DISPOSITION_RULE v1: per-side validity from J (semantic) and MiniCheck (support) without letting either pass alone."""
    if not jrow or jrow.get('status') != 'ok':
        return dict(valid=False, reason='j_missing_or_failed')
    j = jrow['judgement']; doc = u['sides'][side]['doc_sha256']; jd = {x['id']: x for x in j['items']}
    pers = [it for it in items if jd[it['id']]['support'] != 'not_personal']
    miss = [x['text'] for x in j.get('missed') or []]
    disagree, flagged, unsupported = [], [], []
    for it in pers:
        x = jd[it['id']]; p = mscores.get((doc, it['text']))
        if x['flags'] or x['support'] == 'contradicted':
            flagged.append(it['id'])
        elif x['support'] != 'supported':
            unsupported.append(it['id'])
        elif p is None or p < 0.5:
            disagree.append(it['id'])
    for t in miss:
        p = mscores.get((doc, t))
        if p is None or p < 0.5:
            unsupported.append('missed:' + t[:60])
    valid = not (disagree or flagged or unsupported) and j['task'] == 'complete' and j['need'] == 'applicable' and j['disposition'] == 'keep'
    time_only = bool(flagged) and all('time_state' in (jd[i]['flags'] or []) for i in flagged)
    return dict(valid=valid, disposition=j['disposition'], disagree=disagree, flagged=flagged, unsupported=unsupported,
                time_state_only=time_only, task=j['task'], need=j['need'])


def cmd_merge(a):
    units = {u['example_id']: u for u in read_jsonl(a.units)}
    E = {r['key']: r for r in read_jsonl(a.e_in)}; P = {r['key']: r for r in read_jsonl(a.p_in)}
    J = {r['key']: r for r in read_jsonl(a.j_in)}
    M = {(r['doc_sha256'], r['claim']): r['p_yes'] for r in read_jsonl(a.m_in) if r.get('status') == 'ok'}
    out, counts = [], {}
    for i, u in units.items():
        items = items_for(E.get(i, {}), P.get(i, {}))
        sides = {}
        for side in ('G1', 'Gclean'):
            jr = J.get(f'{i}|{side}') or (J.get(f'{i}|G1') if u['identical'] else None)
            sides[side] = side_result(u, side, items, jr, M)
        v = [sides[s]['valid'] for s in ('G1', 'Gclean')]
        disp = [sides[s].get('disposition') for s in ('G1', 'Gclean')]
        if all(v):
            d = ('keep' if u['lexical'] == 'kept' else 'restore') if u['original'] else \
                ('conditional' if u.get('repair_from') == 'conditional_candidate' else 'repaired')
        elif any(v) and any(sides[s].get('time_state_only') for s in ('G1', 'Gclean') if not sides[s]['valid']):
            d = 'state_divergent'
        elif u['original'] and 'unknown' not in disp and any(x in ('repairable', 'needs_conditional') for x in disp) \
                and not any(sides[s].get('disagree') for s in sides):
            d = 'repair_candidate' if 'needs_conditional' not in disp else 'conditional_candidate'
        elif any(sides[s].get('disagree') for s in sides):
            d = 'unknown_disagreement'
        else:
            d = 'unknown'
        counts[d] = counts.get(d, 0) + 1
        out.append(dict(example_id=i, disposition=d, lexical=u['lexical'], original=u['original'], target_sha256=u['target_sha256'],
                        sides=sides, e_status=E.get(i, {}).get('status'), p_status=P.get(i, {}).get('status')))
    write_jsonl(a.out, out)
    if a.repair_ids_out:
        Path(a.repair_ids_out).write_text(''.join(r['example_id'] + '\n' for r in out if r['disposition'] in ('repair_candidate', 'conditional_candidate')))
    print(json.dumps(dict(rows=len(out), counts=counts, rule_sha256=sha_file(PROMPTS / 'DISPOSITION_RULE_v1.json'))))


# ------------------------------------------------------------------------------------------------------------- report
def cmd_report(a):
    rep = {}
    for led in sorted(Path(a.stage_dir).glob('*/LEDGER.jsonl')):
        ev = read_jsonl(led); ph = led.parent.name; r = rep.setdefault(ph, dict(by_kind={}))
        for e in ev:
            if e['event'] == 'LOAD_OK':
                r.update(load_s=e['load_s'], gpu=e['gpu'], vram_used_mib=e['vram_used_mib'])
            elif e['event'] == 'PHASE_END':
                r['gpu_s'] = e['gpu_s']
            elif e['event'] == 'ATTEMPT_RESULT':
                k = r['by_kind'].setdefault(e['kind'], dict(attempts=0, ok=0, truncated=0, parse_fail=0, transport=0, prompt_tokens=0,
                                                            completion_tokens=0, cache_n=0, prompt_ms=0., predicted_ms=0.))
                k['attempts'] += 1
                st = e.get('status')
                k['ok'] += st == 'ok'; k['truncated'] += st == 'truncated'; k['transport'] += st == 'transport_error'
                k['parse_fail'] += st not in ('ok', 'truncated', 'transport_error')
                for f in ('prompt_tokens', 'completion_tokens', 'cache_n'):
                    k[f] += e.get(f) or 0
                for f in ('prompt_ms', 'predicted_ms'):
                    k[f] += e.get(f) or 0.
            elif e['event'] == 'CHUNK':
                r.setdefault('minicheck_pairs', 0); r['minicheck_pairs'] += e['n']
        for k in r['by_kind'].values():
            k['mean_completion_tokens'] = round(k['completion_tokens'] / max(1, k['attempts']), 1)
            k['per_slot_prefill_tok_s'] = round((k['prompt_tokens'] - k['cache_n']) / max(1e-9, k['prompt_ms'] / 1e3), 1)
            k['per_slot_decode_tok_s'] = round(k['completion_tokens'] / max(1e-9, k['predicted_ms'] / 1e3), 1)
    rep['stage_gpu_s'] = round(sum(v.get('gpu_s', 0) for v in rep.values() if isinstance(v, dict)), 1)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps(rep, ensure_ascii=False)[:4000])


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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    u = sub.add_parser('units'); u.add_argument('--g1', required=True); u.add_argument('--gclean', required=True)
    u.add_argument('--scope', required=True); u.add_argument('--lexical-kept'); u.add_argument('--targets'); u.add_argument('--out', required=True)
    f = sub.add_parser('fetch'); f.add_argument('--approval', required=True)
    for name in ('teacher', 'minicheck'):
        g = sub.add_parser(name)
        for k in ('--units', '--scope', '--approval', '--out', '--pool-g1-sha', '--pool-gclean-sha'):
            g.add_argument(k, required=True)
        g.add_argument('--stage', type=int, required=True); g.add_argument('--gpu', type=int, default=1)
        g.add_argument('--e-in'); g.add_argument('--p-in'); g.add_argument('--j-in'); g.add_argument('--drain-s', type=float, default=600.)
    t = sub.choices['teacher']
    t.add_argument('--kinds', required=True); t.add_argument('--np', type=int, default=8); t.add_argument('--ctx-per-slot', type=int, default=16384)
    t.add_argument('--timeout', type=float, default=1200.); t.add_argument('--repair-ids')
    sub.choices['minicheck'].add_argument('--chunk', type=int, default=256)
    m = sub.add_parser('merge')
    for k in ('--units', '--e-in', '--p-in', '--j-in', '--m-in', '--out'):
        m.add_argument(k, required=True)
    m.add_argument('--repair-ids-out')
    r = sub.add_parser('report'); r.add_argument('--stage-dir', required=True); r.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    dict(units=cmd_units, fetch=cmd_fetch, teacher=cmd_teacher, minicheck=cmd_minicheck, merge=cmd_merge, report=cmd_report)[a.cmd](a)


if __name__ == '__main__':
    main()
