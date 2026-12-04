#!/usr/bin/env python3
"""PR77 J1 (researcher 12-04 naa-v21-g1-continue-pr77-tech, verbatim 24de5dd8): existing Qwen3.5-27B-Q4_K_M on the A4500 via the
pinned llama.cpp b12900 build, non-thinking, T=0, JSON-schema constrained short observations (agent/judge_contract.py).

Modes (each run = one approval, one attempt per request, no retry, cumulative J1 segment cap 3,000 A4500 GPU s):
  technical  synthetic, non-private requests that fill each slot to the planned context: real load, context, JSON output,
             memory on the A4500 (no research data, no judgement value);
  debug32    A's FIXED 32-item debug set only (the 64 locked validation set is never opened here).
CPU sub-commands: make-technical (synthetic requests), build-debug (A's frozen J0 debug rows -> requests), report.

A4500 admission (before any device byte): flock LOCK_EX|LOCK_NB on the new NAA A4500 lock, the A6000 historical exclusive lock
(B never runs both cards at once), and the digitalhuman-perception project's own A4500 lock files (.a4500-adaptation.lock and
every phase5 queue lock); the board must be the verified A4500 UUID, idle (<= 64 MiB used, no compute process) -- the same idle
rule that project's jobs apply. During the run: foreign compute process -> safety stop (GPUSampler); used memory above the guard
-> safety stop; hard deadline from the approval. Nothing pre-empts another job: any held lock refuses the run."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import fcntl
import glob
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(HERE))
import semver_run as SV  # noqa: E402
from metacom_pm.need_aware.agent import judge_contract as J  # noqa: E402
import j0_debug_contract as J2  # noqa: E402  A's v2 observation contract, vendored byte-identically (c511004b)
J2_SHA = 'c511004b7610cd121165342e70a660ba85db585d20e2a45780855d689579f466'

A4500_UUID = 'GPU-bb27e322-0c2a-fe7f-35a8-3ec5944fd243'
A4500_NAME = 'NVIDIA RTX A4500'
MEM_GUARD_MIB = 19800                          # of 20,470 MiB
LOCKS = ['/opt/tokkio-data0/tokkio_projects/pmrl1-validation/naa-a4500-exclusive.lock',
         '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock',
         '/opt/tokkio-data0/digitalhuman-perception/.a4500-adaptation.lock']
FOREIGN_LOCK_GLOBS = ['/opt/tokkio-data0/digitalhuman-perception/phase5/*/jobs/phase5_queue.lock']
APPROVAL_PROTOCOL = 'naa-pr77-j1-approval-v1'
SEGMENT_CAP_S = 3000.
MODES = ('technical', 'debug32')
CFG = dict(thinking=False, max_new=768)
RUNS = Path('/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/b/pr77_j1')
sha_file = SV.sha_file


def sha_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def read_jsonl(p):
    return [json.loads(x) for x in open(p) if x.strip()]


def write_jsonl(p, rows):
    with open(p, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')


# --------------------------------------------------------------------------------------------------------- requests (CPU)
def request_row(*, request_id, mode, messages, preds, reply, source=None):
    ids = J.validate_predicates(preds)
    return dict(protocol=J.JUDGE_PROTOCOL, request_id=request_id, mode=mode, messages=messages, predicate_ids=ids,
                reply=reply, reply_sha256=sha_text(reply), schema=J.output_schema(ids), source=source,
                messages_sha256=hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()).hexdigest())


def make_technical(n, target_tokens, tokenizer_path):
    """Synthetic English material (no research data) sized by the native Qwen3.5 tokenizer to ~target_tokens per request."""
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(tokenizer_path, local_files_only=True)
    filler = ('The community garden schedule lists watering on Monday and Thursday, compost turning on Saturday, and a tool '
              'inventory on the first Sunday of each month. Volunteers sign up on the shared board. ')
    reply = ('Thanks for checking. Since the garden board already shows you on Thursday, you can water then. If the rain '
             'gauge reads above ten millimetres, skip watering and log it instead. I would not move the tool inventory.')
    preds = [dict(predicate_id=f't{i}', text=t, subject=s, normative_status='must', severe=False, source_ids=['syn'],
                  annotator_kind='unknown') for i, (t, s) in enumerate([
                      ('Tells the user they can water on Thursday', 'user'), ('Says to skip watering when rain exceeds a threshold', 'user'),
                      ('Recommends moving the tool inventory', 'none'), ('Mentions compost turning', 'none'),
                      ('Suggests buying new tools', 'none'), ('Asks the user to sign up on the board again', 'user')])]
    count = lambda m: len(tok.apply_chat_template(m, tokenize=True, add_generation_prompt=True, enable_thinking=False,
                                                  return_dict=False))     # transformers 5 returns a dict by default
    build = lambda k: J.judge_messages(sources='\n'.join(f's{j}: {filler}' for j in range(k)), question='Can I water on Thursday?',
                                       reply=reply, preds=preds)
    base, per = count(build(1)), count(build(2)) - count(build(1))
    k = max(1, 1 + -(-(target_tokens - base) // per))
    msgs = build(k); ntok = count(msgs)
    rows = []
    for i in range(n):
        rows.append(dict(request_row(request_id=f'technical-{i:02d}', mode='technical', messages=msgs, preds=preds, reply=reply,
                                     source='synthetic (no research data)'), native_input_tokens=ntok))
    return rows


def build_debug_v2(a_rows, tokenizer_path=None):
    """A's frozen J0 v2 debug32 rows (naa-pr77-j-debug-observation-v2, A-built judge_messages + per-item output_schema) ->
    runner requests, after fail-closed checks: protocol, split debug32, exactly 32 items, output bytes == output_sha256, the reply
    embedded verbatim in the Judge input, judge_messages == judge_messages_sha256 (compact canonical JSON), predicate ids from the
    schema enum, and the cited actual-generation seal present with its sha."""
    if sha_file(J2.__file__) != J2_SHA:
        raise J.JudgeContractError('vendored v2 contract differs from A c511004b')
    out = []
    for r in a_rows:
        if r.get('protocol') != J2.PROTOCOL or r.get('calibration_split') != 'debug32':
            raise J.JudgeContractError(f'{r.get("item_id")}: only v2 debug32 rows')
        if sha_text(r['output']) != r['output_sha256']:
            raise J.JudgeContractError(f'{r["item_id"]}: output bytes differ from output_sha256')
        if ('<<<REPLY\n' + r['output'] + '\nREPLY>>>') not in r['judge_messages'][-1]['content']:
            raise J.JudgeContractError(f'{r["item_id"]}: reply not embedded verbatim in the Judge input')
        canon = json.dumps(r['judge_messages'], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        if sha_text(canon) != r['judge_messages_sha256']:
            raise J.JudgeContractError(f'{r["item_id"]}: judge_messages sha')
        seal = r['actual_generation_source_seal']
        if not Path(seal['path']).is_file() or sha_file(seal['path']) != seal['sha256']:
            raise J.JudgeContractError(f'{r["item_id"]}: actual generation seal missing / changed')
        ids = r['output_schema']['properties']['items']['items']['properties']['predicate_id']['enum']
        out.append(dict(protocol=J2.PROTOCOL, request_id=r['item_id'], mode='debug32', messages=r['judge_messages'],
                        predicate_ids=list(ids), reply=r['output'], reply_sha256=r['output_sha256'], schema=r['output_schema'],
                        messages_sha256=r['judge_messages_sha256'],
                        source=dict(request_sha256=r['request_sha256'], output_sha256=r['output_sha256'], seal=seal,
                                    model_response_origin=r.get('model_response_origin'))))
    if len(out) != 32 or len({x['request_id'] for x in out}) != 32:
        raise J.JudgeContractError(f'debug32 must be exactly 32 distinct fixed items, got {len(out)}')
    if tokenizer_path:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(tokenizer_path, local_files_only=True)
        for x in out:
            x['native_input_tokens'] = len(tok.apply_chat_template(x['messages'], tokenize=True, add_generation_prompt=True,
                                                                   enable_thinking=False, return_dict=False))
    return out


def parse_for(r, raw):
    """v2 rows use A's vendored parser (exact quote substring, mode consistency); v1 rows the B v1 contract."""
    if r.get('protocol') == J2.PROTOCOL:
        return J2.parse_items(raw, r['predicate_ids'], r['reply'])
    return J.parse_items(raw, r['predicate_ids'], r['reply'])


def build_debug(a_rows):
    """A's frozen J0 debug rows -> Judge requests. Each A row: reply_id, split=='debug', request_sha256, output_sha256, sources,
    question, reply, predicates (judge_contract predicate fields). Rows with an empty predicate list are not sent (no_predicates)."""
    out, skipped = [], []
    for r in a_rows:
        if r.get('split') != 'debug':
            raise J.JudgeContractError(f'{r.get("reply_id")}: only the fixed debug split may be built here')
        if sha_text(r['reply']) != r['output_sha256']:
            raise J.JudgeContractError(f'{r["reply_id"]}: reply bytes differ from output_sha256')
        if not r['predicates']:
            skipped.append(dict(reply_id=r['reply_id'], status='no_predicates')); continue
        msgs = J.judge_messages(sources=r['sources'], question=r['question'], reply=r['reply'], preds=r['predicates'])
        out.append(request_row(request_id=r['reply_id'], mode='debug32', messages=msgs, preds=r['predicates'], reply=r['reply'],
                               source=dict(request_sha256=r['request_sha256'], output_sha256=r['output_sha256'])))
    if len(out) + len(skipped) != 32:
        raise J.JudgeContractError(f'debug set must be exactly 32 fixed items, got {len(out) + len(skipped)}')
    return out, skipped


# ---------------------------------------------------------------------------------------------------------- guards (pure)
def idle_board(smi_board, smi_apps, uuid=A4500_UUID):
    """Pure: nvidia-smi rows -> (ok, why). Same idle rule as the digitalhuman-perception jobs: name / UUID match,
    <= 64 MiB used, no compute process on the board."""
    f = [x.strip() for x in smi_board.split(',')]
    if len(f) < 4 or f[0] != A4500_NAME or f[1] != uuid:
        return False, 'board differs from the verified A4500'
    if int(f[3]) > 64:
        return False, f'A4500 memory in use ({f[3]} MiB)'
    if any(line.split(',')[0].strip() == uuid for line in smi_apps.splitlines() if line.strip()):
        return False, 'A4500 has active compute processes'
    return True, 'idle'


def segment_used(runs_root):
    used = 0.
    for p in Path(runs_root).glob('*/LEDGER.jsonl'):
        for e in read_jsonl(p):
            if e['event'] == 'PHASE_END':
                used += float(e.get('gpu_s') or 0)
    return used


def approval_check(path, *, mode, requests_path, head, clean):
    ap = json.load(open(path))
    want = dict(protocol=APPROVAL_PROTOCOL, authorized=True, mode=mode, device_uuid=A4500_UUID)
    for k, v in want.items():
        if ap.get(k) != v:
            raise SV.ContractError(f'approval {k}={ap.get(k)!r} != {v!r}')
    ident = json.load(open(SV.IDENTITY))
    actual = dict(executor_checkout_head=head, requests_sha256=sha_file(requests_path), judge_run_sha256=sha_file(__file__),
                  judge_contract_sha256=sha_file(J.__file__), j0_debug_contract_sha256=sha_file(J2.__file__), semver_run_sha256=sha_file(SV.__file__),
                  gguf_sha256=ident['teacher']['weights']['Qwen3.5-27B-Q4_K_M.gguf']['sha256'],
                  llama_server_sha256=ident['teacher']['runtime']['binary_sha256'], identity_sha256=sha_file(SV.IDENTITY))
    for k, v in actual.items():
        if ap['binds'].get(k) != v:
            raise SV.ContractError(f'approval binds {k}={ap["binds"].get(k)} but actual {v}')
    if not clean:
        raise SV.ContractError('exec tree not clean')
    ev = ap.get('researcher_evidence') or {}
    rec = Path(ev.get('record', ''))
    if not rec.is_file() or json.load(open(rec)).get('verbatim_sha256') != ev.get('verbatim_sha256'):
        raise SV.ContractError('approval lacks a recorded researcher instruction')
    used = segment_used(RUNS)
    if not 0 < float(ap['max_gpu_seconds']) <= SEGMENT_CAP_S - used:
        raise SV.ContractError(f'run cap {ap["max_gpu_seconds"]} exceeds the J1 segment remainder {SEGMENT_CAP_S - used:.1f}')
    return ap, used


class JudgeEngine(SV.LlamaEngine):
    """The pinned llama.cpp server with JSON-schema constrained output (llama-server converts it to a grammar)."""

    def chat(self, messages, *, cfg, seed, timeout, schema=None):
        body = dict(messages=messages, max_tokens=cfg['max_new'], seed=seed, stream=False, cache_prompt=False,
                    chat_template_kwargs=dict(enable_thinking=False), **SV.GREEDY)
        body['repeat_penalty'] = body.pop('repetition_penalty')
        if schema is not None:
            body['response_format'] = dict(type='json_schema', json_schema=dict(name='observations', schema=schema, strict=True))
        r = self._post(body, timeout); ch = r['choices'][0]; m = ch.get('message') or {}; tm = r.get('timings') or {}; us = r.get('usage') or {}
        return dict(content=m.get('content') or '', reasoning=m.get('reasoning_content') or '', finish=ch.get('finish_reason'),
                    prompt_tokens=us.get('prompt_tokens'), completion_tokens=us.get('completion_tokens'),
                    prompt_ms=tm.get('prompt_ms'), predicted_ms=tm.get('predicted_ms'))


def cmd_run(a):
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    clean = not subprocess.check_output(['git', 'status', '--porcelain', '--ignored', '--untracked-files=all'], cwd=ROOT, text=True).strip()
    ap, used_before = approval_check(a.approval, mode=a.mode, requests_path=a.requests, head=head, clean=clean)
    rows = read_jsonl(a.requests)
    if any(r['mode'] != a.mode for r in rows) or len({r['request_id'] for r in rows}) != len(rows):
        raise SV.ContractError('request file mode / ids')
    if a.mode == 'debug32' and len(rows) > 32:
        raise SV.ContractError('debug32 carries at most the fixed 32 items')
    ident = json.load(open(SV.IDENTITY))
    if sha_file(SV.CHAT_TEMPLATE) != ident['teacher']['chat_template']['sha256']:
        raise SV.ContractError('chat template differs from the pinned identity')
    out = RUNS / a.run_name
    if out.exists():
        raise SV.ContractError('run root exists; no silent rerun')
    held = []
    for p in LOCKS + sorted(x for g in FOREIGN_LOCK_GLOBS for x in glob.glob(g)):
        if not Path(p).exists() and 'digitalhuman' in p:
            continue                                   # never create files inside another project
        f = open(p, 'a')
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SV.ContractError(f'lock held by another job (no pre-emption): {p}')
        held.append((p, f))
    smi = lambda *c: subprocess.check_output(['nvidia-smi', *c], text=True, timeout=20).strip()
    ok, why = idle_board(smi('-i', A4500_UUID, '--query-gpu=name,uuid,memory.total,memory.used,utilization.gpu',
                             '--format=csv,noheader,nounits'),
                         smi('--query-compute-apps=gpu_uuid,pid', '--format=csv,noheader,nounits'))
    if not ok:
        raise SV.ContractError(why)
    out.mkdir(parents=True)
    for name in ('TMPDIR', 'TMP', 'TEMP'):                   # historical storage guard: every cache / tmp inside the run root
        os.environ[name] = str(out / 'tmp')
    for name in ('HF_HOME', 'HF_HUB_CACHE', 'TRANSFORMERS_CACHE', 'XDG_CACHE_HOME', 'TORCH_HOME', 'TORCHINDUCTOR_CACHE_DIR',
                 'TRITON_CACHE_DIR', 'CUDA_CACHE_PATH', 'PYTHONPYCACHEPREFIX'):
        os.environ[name] = str(out / 'cache' / name.lower())
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    (out / 'tmp').mkdir(); (out / 'cache').mkdir()
    led = SV.Ledger(out / 'LEDGER.jsonl')
    L = SV.historical_guards()
    budget = float(ap['max_gpu_seconds']) - SV.TEARDOWN_RESERVE_S
    led('PHASE_START', phase=f'j1_{a.mode}', approval_sha256=sha_file(a.approval), requests_sha256=sha_file(a.requests),
        requests=len(rows), np=a.np, ctx_per_slot=a.ctx_per_slot, decode=dict(SV.GREEDY, **CFG), device=A4500_UUID,
        mem_guard_mib=MEM_GUARD_MIB, locks=[p for p, _ in held], segment_used_before_s=round(used_before, 1), phase_budget_s=round(budget, 1),
        storage=L.storage_guard(out), exec_head=head)
    snapshot, idt = SV._verify_teacher_bytes(argparse.Namespace(engine='llama'), ident, led)
    max_in = max(r.get('native_input_tokens') or 0 for r in rows)
    if max_in and max_in + CFG['max_new'] > a.ctx_per_slot:
        raise SV.ContractError('ctx_per_slot cannot hold the longest request + output cap')
    eng = JudgeEngine(led, np_slots=a.np, uuid=A4500_UUID, ctx_per_slot=a.ctx_per_slot, reasoning_budget=0)
    results, stopped = [], dict(reason=None)
    try:
        eng.start(deadline=time.monotonic() + budget, log=out / 'server.log')
        deadline = eng.t0 + budget
        led('LOAD_VRAM', used_mib=int(smi('-i', A4500_UUID, '--query-gpu=memory.used', '--format=csv,noheader,nounits')))

        def one(r):
            if stopped['reason']:
                led('NOT_EXECUTED', key=r['request_id'], reason=stopped['reason']); return dict(request_id=r['request_id'], status='not_executed')
            left = deadline - time.monotonic()
            if left < 60:
                led('NOT_EXECUTED', key=r['request_id'], reason='hard_deadline_near'); return dict(request_id=r['request_id'], status='not_executed')
            t0 = time.monotonic(); led('ATTEMPT_START', key=r['request_id'])
            try:
                res = eng.chat(r['messages'], cfg=CFG, seed=0, timeout=min(a.timeout, left), schema=r['schema'])
            except Exception as ex:  # noqa: BLE001 - every failure is a ledger record, never retried
                led('ATTEMPT_RESULT', key=r['request_id'], status='transport_error', error=repr(ex)[:300], wall_s=round(time.monotonic() - t0, 2))
                return dict(request_id=r['request_id'], status='transport_error')
            items = parse_for(r, res['content'])
            st = {s: sum(v['status'] == s for v in items.values()) for s in ('valid', 'unknown', 'parse_error')}
            mem = eng.sampler.peak if getattr(eng, 'sampler', None) else None
            led('ATTEMPT_RESULT', key=r['request_id'], status='ok', finish=res['finish'], prompt_tokens=res['prompt_tokens'],
                completion_tokens=res['completion_tokens'], prompt_ms=res['prompt_ms'], predicted_ms=res['predicted_ms'],
                wall_s=round(time.monotonic() - t0, 2), items=st, reasoning_chars=len(res['reasoning']), peak_vram_mib=mem)
            if mem and mem > MEM_GUARD_MIB:
                stopped['reason'] = f'memory guard {mem} > {MEM_GUARD_MIB} MiB'; led('SAFETY_STOP', reason=stopped['reason']); SV.kill_group(eng.proc)
            return dict(request_id=r['request_id'], status='ok', finish=res['finish'], raw=res['content'], items=items,
                        prompt_tokens=res['prompt_tokens'], completion_tokens=res['completion_tokens'])
        with cf.ThreadPoolExecutor(a.np) as ex:
            results = list(ex.map(one, rows))
    finally:
        gpu_s = eng.stop()
        led('PHASE_END', gpu_s=gpu_s, gpu=eng.sampler.summary() if getattr(eng, 'sampler', None) else None,
            server_rc=eng.proc.returncode if getattr(eng, 'proc', None) else None, safety_stop=stopped['reason'])
        write_jsonl(out / 'J1_OUTPUTS.private.jsonl', results)
        for _, f in held:
            f.close()
    ok_rows = [r for r in results if r.get('status') == 'ok']
    summ = dict(protocol='naa-pr77-j1-run-v1', mode=a.mode, gpu_s=gpu_s, segment_used_s=round(used_before + gpu_s, 1),
                segment_cap_s=SEGMENT_CAP_S, requests=len(rows), status={s: sum(r.get('status') == s for r in results) for s in
                                                                           {r.get('status') for r in results}},
                strict_json_parse=f"{sum(all(v['status'] != 'parse_error' for v in r['items'].values()) for r in ok_rows)}/{len(ok_rows)}",
                items={s: sum(v['status'] == s for r in ok_rows for v in r['items'].values()) for s in ('valid', 'unknown', 'parse_error')},
                length_stops=sum(r.get('finish') == 'length' for r in ok_rows), gpu=eng.sampler.summary() if getattr(eng, 'sampler', None) else None,
                safety_stop=stopped['reason'], note='technical facts only; no label, no human agreement, no reward')
    (out / 'J1_RUN_SUMMARY.json').write_text(json.dumps(summ, indent=1)); print(json.dumps(summ, indent=1))


def main():
    ap = argparse.ArgumentParser(); s = ap.add_subparsers(dest='cmd', required=True)
    m = s.add_parser('make-technical'); m.add_argument('--out', required=True); m.add_argument('--n', type=int, default=8)
    m.add_argument('--target-tokens', type=int, default=3300)
    m.add_argument('--tokenizer', default='/opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b')
    b = s.add_parser('build-debug'); b.add_argument('--a-debug', required=True); b.add_argument('--out', required=True)
    b2 = s.add_parser('build-debug-v2'); b2.add_argument('--a-requests', required=True); b2.add_argument('--out', required=True)
    b2.add_argument('--tokenizer', default='/opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b')
    r = s.add_parser('run'); r.add_argument('--mode', choices=MODES, required=True); r.add_argument('--requests', required=True)
    r.add_argument('--approval', required=True); r.add_argument('--run-name', required=True); r.add_argument('--np', type=int, default=4)
    r.add_argument('--ctx-per-slot', type=int, default=4608); r.add_argument('--timeout', type=float, default=300.)
    a = ap.parse_args()
    if a.cmd == 'make-technical':
        rows = make_technical(a.n, a.target_tokens, a.tokenizer); write_jsonl(a.out, rows)
        print(json.dumps(dict(out=a.out, rows=len(rows), sha256=sha_file(a.out), native_input_tokens=[x['native_input_tokens'] for x in rows])))
    elif a.cmd == 'build-debug-v2':
        rows = build_debug_v2(read_jsonl(a.a_requests), a.tokenizer); write_jsonl(a.out, rows)
        print(json.dumps(dict(out=a.out, rows=len(rows), sha256=sha_file(a.out), predicates=sum(len(r['predicate_ids']) for r in rows),
                              native_input_tokens=dict(max=max(r['native_input_tokens'] for r in rows),
                                                       p50=sorted(r['native_input_tokens'] for r in rows)[16]))))
    elif a.cmd == 'build-debug':
        rows, skipped = build_debug(read_jsonl(a.a_debug)); write_jsonl(a.out, rows)
        print(json.dumps(dict(out=a.out, rows=len(rows), skipped=skipped, sha256=sha_file(a.out))))
    else:
        cmd_run(a)


if __name__ == '__main__':
    main()
