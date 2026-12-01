#!/usr/bin/env python3
"""B supply diagnostic (2026-12-01, A's PR #45 material_v2): ONE run of A's 13 frozen Generator requests through the
existing single-generation runner (runtime.runner + NAAHFBackend + hf_worker, the WP2 path, unchanged).

No Writer, no Controller, no state, no retrieval, no prompt / decode change, no trimming: every request is sent with A's
exact messages, native input_ids, decode and g_id (the worker itself re-checks the naareq identity and re-tokenizes
natively). No new output enters any input: all 13 inputs were frozen by A from the original v2 prehistory.
A's evaluation/ directory is never opened here: only FREEZE.json, the A handoff and the runtime files are read.

  manifest       CPU: bind FREEZE + runtime files, re-verify every request identity, freeze order / caps / stop rules
  run            --plumbing (CPU stand-in, synthetic text) or the real model (approval + sandbox required)
  export         ledger -> 13 output rows (A's required fields), EXPORT_SUMMARY, RESOURCE_RECEIPT, ledger byte copy
  verify         technical check of an export (never semantic)
  seal           ALWAYS writes the naa-b-supply-diagnostic-sealed-v1 event (also after a failure / without an export)
  sandbox-check  canary: A's supply root, evaluation and every forbidden root are invisible inside the run sandbox
  approval       composes the run approval from the researcher's recorded instruction + A receipt + B receipt
                 (prepared by B from a verbatim record; never a signature)
  job            writes RUN.sh (bwrap sandbox) and JOB.sh (run -> export -> verify -> seal) for one run root
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_system as NS  # noqa: E402
import naa_agent as NA  # noqa: E402
from metacom_pm.need_aware.agent import companion as C  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest, text_hash  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import requests as Q  # noqa: E402
from metacom_pm.need_aware.runtime.ledger import Ledger  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
A_MATERIAL = Path('/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2')
A_FREEZE_SHA = '7f907169c646d5b85719e7b21f7eeb81731792809d8f35520de6a392b2960c37'
A_HANDOFF = Path('/opt/tokkio-data0/naa/20261129/handoff/A_SUPPLY_DIAGNOSTIC_FOR_B.json')
HANDOFF_DIR = Path('/opt/tokkio-data0/naa/20261129/handoff')
SEAL_PATH = HANDOFF_DIR / 'B_SUPPLY_DIAGNOSTIC_SEALED_FOR_A.json'
A_EVALUATION_ROOT = '/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/model_evaluation_v1'
PY = '/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python'

MANIFEST_PROTOCOL = 'naa-supply-diagnostic-manifest-v1'
APPROVAL_PROTOCOL = 'naa-supply-diagnostic-approval-v1'
A_RECEIPT_PROTOCOL = 'naa-a-supply-diagnostic-receipt-v1'
EXPORT_PROTOCOL = 'naa-b-supply-diagnostic-export-v1'
SEAL_PROTOCOL = 'naa-b-supply-diagnostic-sealed-v1'
REQUEST_VERSION = 'naa-supply-request-v1'
SEAL_REQUIRED = ('protocol', 'result_kind', 'run_id', 'final', 'run_status', 'execution_head', 'manifest', 'bundle',
                 'a_material_freeze_sha256', 'export_summary', 'ledger', 'resource_receipt')
OUTPUT_ROW_REQUIRED = ('material_position_id', 'model_input_sha256', 'request_sha256', 'status', 'output', 'output_sha256',
                       'finish_reason', 'input_tokens', 'output_tokens', 'generation_ns', 'first_token_latency_ns',
                       'terminal_ns')
STATUSES = ('completed', 'failed', 'timeout', 'not_executed')
MAIN_ARMS = ('context_only', 'fixed_B1')
REFERENCE_ARM = 'direct_source_reference'
ARM_RANK = {'context_only': 0, 'fixed_B1': 1, REFERENCE_ARM: 2}
A_ROW_KEYS = frozenset({'material_position_id', 'position_id', 'arm', 'diagnostic_only', 'original_cell_id', 'messages',
                        'messages_sha256', 'input_ids', 'input_tokens', 'decode', 'g_id', 'model_input_sha256',
                        'source_records', 'state_block', 'skill_id', 'recent_sha256'})
EVAL_KEYS = frozenset({'correct_answer', 'incorrect_answers', 'gold', 'persona', 'hidden_persona', 'who', 'rating',
                       'contract', 'reference_answer', 'semantic_success', 'original_rating', 'original_contract_sha256',
                       'original_reply_sha256', 'requirements', 'prohibitions'})
STATE_MARKERS = (C.STATE_HEADER_V2, C.STATE_HEADER, C.STATE_CONTROL_NOTE_V2, '- not processed: messages ')
# Everything A keeps for its own side and every older private / evaluation root: invisible inside the run sandbox.
FORBIDDEN = tuple(NS.FORBIDDEN) + ('/opt/tokkio-data0/naa/20261201',)
REPLY_MAX_NEW_TOKENS = 384
CAPS = dict(max_physical_calls=14, max_retries_total=1, max_attempts_per_request=2, max_model_loads_per_model=2,
            max_gpu_seconds=700., per_model_gpu_seconds=700., load_seconds=300, request_seconds=90, teardown_seconds=10,
            consecutive_failure_stop=2, smoke_calls=0, smoke_max_length_stops=0,
            input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
STOP_POLICY = (
    'GlobalStop (nothing else runs): GPU wall cap with a 10 s teardown reserve, physical attempt cap, a request outside the '
    'manifest, device/storage guard. ModelStop: 2 consecutive technical failures, or a needed load beyond the 2-load cap '
    '(the 2nd load exists only to retry after the worker exited on a technical failure). RequestSkip: 2 attempts per '
    'request, 1 technical retry in total. No smoke gate (13 calls). Empty outputs and 384-token length stops are model '
    'outputs: recorded, never retried, never a stop reason. No retry or stop ever depends on reply content. A stopped run '
    'is never resumed or relaunched without a new researcher approval.')


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def ref(p):
    p = Path(p)
    return dict(path=str(p.resolve()), sha256=sha(p)) if p.is_file() else None


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def jdump(path, obj, mode=0o644):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + '\n'); os.chmod(tmp, mode)
    os.replace(tmp, path)


def jsonl(path, rows, mode=0o600):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n')
    os.chmod(path, mode)


def a_row(row):
    return {k: row[k] for k in A_ROW_KEYS}


def turn_of(position_id):
    return int(position_id.rsplit(':', 1)[1])


def logical_request_sha256(freeze_sha256, row):
    return 'naasup:' + digest(dict(version=REQUEST_VERSION, a_material_freeze_sha256=freeze_sha256, a_row_sha256=digest(a_row(row))))


# ------------------------------------------------------------------ request identity (CPU)
def keys_in(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from keys_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from keys_in(v)


def check_request(row, *, g_id, decode, native=None):
    """Problems with one frozen A request as an execution input (empty list = executable exactly as frozen)."""
    bad = []
    if set(row) != A_ROW_KEYS:
        return ['row keys differ from A request schema: ' + str(sorted(set(row) ^ A_ROW_KEYS))]
    pid = row['material_position_id']
    if row['arm'] not in ARM_RANK:
        bad.append('unknown arm')
    if pid != f"{row['position_id']}|{row['arm']}":
        bad.append('material_position_id is not position|arm')
    if row['diagnostic_only'] is not (row['arm'] == REFERENCE_ARM):
        bad.append('diagnostic flag differs from arm')
    if row['g_id'] != g_id:
        bad.append('generator binding differs')
    if row['decode'] != decode:
        bad.append('decode differs from the frozen 384-token reply decode')
    if Q.physical_identity(row['g_id'], row['messages'], row['input_ids'], row['decode']) != row['model_input_sha256']:
        bad.append('naareq identity does not match messages / input_ids / decode')
    if digest(row['messages']) != row['messages_sha256']:
        bad.append('messages_sha256')
    if row['input_tokens'] != len(row['input_ids']):
        bad.append('input_tokens differs from input_ids')
    cap = M.capacity(row['input_ids'], decode)
    if not cap['fits']:
        bad.append('capacity: ' + json.dumps(cap))
    roles = [m['role'] for m in row['messages']]
    if roles[:1] != ['system'] or roles[-1:] != ['user'] or any(r not in ('system', 'user', 'assistant') for r in roles):
        bad.append('message roles')
    if C.GENERATOR_GUIDANCE_V2 not in row['messages'][0]['content']:
        bad.append('common Generator v2 guidance missing from the system message')
    text = '\n'.join(m['content'] for m in row['messages'])
    if row['state_block'] is not False or any(s in text for s in STATE_MARKERS):
        bad.append('state block / not-processed text present')
    hit = set(keys_in(row)) & EVAL_KEYS
    if hit:
        bad.append('evaluation field present: ' + str(sorted(hit)))
    if native is not None and native.chat_ids(row['messages']) != row['input_ids']:
        bad.append('native tokenizer differs from the frozen input_ids')
    return [f'{pid}: {b}' for b in bad]


def exec_order(rows):
    """Same-position pairs (context_only then fixed_B1); positions alternate between the two chains by turn
    (T26/0, T27/0, T26/1, ...); the separate direct source reference runs last. Any truncated prefix therefore keeps
    complete same-position pairs with both chains balanced, and the reference can never displace a main position.
    Inputs are frozen and no output enters any later input, so the order cannot change any model input."""
    chains = []
    for r in rows:
        c = r['position_id'].split(':')[0]
        if c not in chains:
            chains.append(c)
    return sorted(rows, key=lambda r: (r['diagnostic_only'], turn_of(r['position_id']), chains.index(r['position_id'].split(':')[0]),
                                       ARM_RANK[r['arm']]))


def runner_rows(a_rows, *, freeze_sha256, model_id, decode):
    out = []
    for i, r in enumerate(exec_order(a_rows)):
        out.append({**r, 'logical_id': r['material_position_id'], 'task_id': r['material_position_id'],
                    'task_mode': 'generation', 'persona_group': None, 'model_label': 'Qwen35', 'model_id': model_id,
                    'status': 'ready', 'request_sha256': r['model_input_sha256'], 'a_row_sha256': digest(a_row(r)),
                    'logical_request_sha256': logical_request_sha256(freeze_sha256, r), 'exec_order': i,
                    'capacity': M.capacity(r['input_ids'], decode)})
    return out


def index_rows(rrows):
    return [{k: r[k] for k in ('logical_id', 'material_position_id', 'position_id', 'arm', 'diagnostic_only', 'exec_order',
                               'request_sha256', 'model_input_sha256', 'logical_request_sha256', 'a_row_sha256',
                               'input_tokens', 'status')} for r in rrows]


# ------------------------------------------------------------------ budget from measured ledgers
def ledger_rows(path):
    out = []
    for f in sorted(Path(path).glob('LEDGER.*.jsonl')):
        for line in f.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def measured_rates(ledger_dir):
    ev = ledger_rows(ledger_dir)
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT']
    ttft = lambda e: (e.get('first_token_latency_ns') or 0) / 1e9
    gen = lambda e: e['generation_ns'] / 1e9
    steady = [e for e in res[1:] if ttft(e) < 1.0 + e['input_tokens'] / 4000]
    prefill = statistics.median(e['input_tokens'] / ttft(e) for e in steady if e['input_tokens'] >= 1000 and ttft(e) > 0)
    decode = statistics.median((e['output_tokens'] - 1) / (gen(e) - ttft(e)) for e in res if e['output_tokens'] >= 20)
    slow = [ttft(e) - e['input_tokens'] / prefill for e in res[1:] if e not in steady]
    loads = [e['session_elapsed_s'] for e in ev if e['event'] == 'LOAD_OK']
    ends = [e for e in ev if e['event'] == 'MODEL_SESSION_END']
    wall = sum(e['session_elapsed_s'] for e in ends)
    other = wall - sum(loads) - sum(gen(e) for e in res) - sum(e['teardown_s'] for e in ends)
    return dict(ledger=str(ledger_dir), calls=len(res), max_input_tokens=max(e['input_tokens'] for e in res),
                prefill_tok_s=round(prefill, 1), decode_tok_s=round(decode, 3), load_s=round(max(loads), 2),
                teardown_s=round(max(e['teardown_s'] for e in ends), 2), per_call_overhead_s=round(other / len(res), 3),
                first_call_warmup_s=round(ttft(res[0]) - res[0]['input_tokens'] / prefill, 2),
                new_length_warmup_s=round(max(slow), 2) if slow else 0., new_length_warmups=len(slow))


def estimate(rows, caps, rates, plan_output_tokens):
    """Planned and strict worst-case GPU wall seconds (conservative rate of the measured runs for every term)."""
    r = dict(prefill_tok_s=min(x['prefill_tok_s'] for x in rates), decode_tok_s=min(x['decode_tok_s'] for x in rates),
             per_call_overhead_s=max(x['per_call_overhead_s'] for x in rates), load_s=max(x['load_s'] for x in rates),
             teardown_s=max(x['teardown_s'] for x in rates), first_call_warmup_s=max(x['first_call_warmup_s'] for x in rates),
             new_length_warmup_s=max(x['new_length_warmup_s'] for x in rates))
    call = lambda n_in, n_out: r['per_call_overhead_s'] + n_in / r['prefill_tok_s'] + n_out / r['decode_tok_s']
    n = len(rows); cap_out = REPLY_MAX_NEW_TOKENS
    biggest = max(x['input_tokens'] for x in rows)
    warm = r['first_call_warmup_s'] + 2 * r['new_length_warmup_s']           # first call + two new length ranges
    plan_calls = sum(call(x['input_tokens'], plan_output_tokens) for x in rows)
    worst_calls = sum(call(x['input_tokens'], cap_out) for x in rows)
    plan = r['load_s'] + warm + plan_calls + r['teardown_s']
    base = r['load_s'] + warm + worst_calls + caps['teardown_seconds']
    fail = (2 * caps['request_seconds']                     # two attempts that run to the per-request timeout
            + caps['teardown_seconds'] + r['load_s'] + r['first_call_warmup_s']   # the worker died: teardown + reload
            + call(biggest, cap_out))                       # the one technical retry, at the largest request
    worst = base + fail
    return dict(rates=r, plan_output_tokens_each=plan_output_tokens, worst_output_tokens_each=cap_out, calls=n,
                input_tokens_total=sum(x['input_tokens'] for x in rows), input_tokens_max=biggest,
                planned_gpu_s=round(plan, 1), worst_without_failure_gpu_s=round(base, 1),
                failure_allowance_gpu_s=round(fail, 1), worst_gpu_s=round(worst, 1),
                gpu_cap_s=caps['max_gpu_seconds'], cap_rule='strict worst case rounded up to the next hundred seconds',
                terms=dict(load=r['load_s'], warmups=round(warm, 1), planned_calls=round(plan_calls, 1),
                           worst_calls=round(worst_calls, 1), teardown_reserve=caps['teardown_seconds']))


# ------------------------------------------------------------------ manifest
def load_manifest(manifest_dir):
    m = json.loads((Path(manifest_dir) / 'MANIFEST.json').read_text())
    if m.get('protocol') != MANIFEST_PROTOCOL or m.get('authorized') is not False:
        raise SystemExit('not a supply-diagnostic manifest (or one that claims authorization)')
    return m


def load_full(manifest_dir):
    m = load_manifest(manifest_dir)
    p = Path(manifest_dir) / m['requests_file']
    if sha(p) != m['requests_sha256']:
        raise SystemExit('request file differs from manifest')
    full = {r['logical_id']: r for r in jl(p)}
    rows = []
    for idx in m['requests']:
        f = full.get(idx['logical_id'])
        if f is None or f['request_sha256'] != idx['request_sha256'] or f['a_row_sha256'] != idx['a_row_sha256']:
            raise SystemExit('manifest index differs from request file: ' + idx['logical_id'])
        if digest(a_row(f)) != f['a_row_sha256']:
            raise SystemExit('A request changed after the manifest: ' + idx['logical_id'])
        rows.append(f)
    if len(rows) != len(full):
        raise SystemExit('request file has rows outside the manifest')
    return m, rows


def cmd_manifest(a):
    t0 = time.monotonic()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists (one sole package; never overwritten)')
    material = Path(a.material)
    freeze_p = material / 'FREEZE.json'
    if sha(freeze_p) != a.freeze_sha256:
        raise SystemExit('A FREEZE differs from the instructed SHA')
    freeze = json.loads(freeze_p.read_text())
    for name, h in freeze['runtime_files'].items():          # runtime only: evaluation/ files are never opened
        if not name.startswith('runtime/') or sha(material / name) != h:
            raise SystemExit('A runtime file differs from FREEZE: ' + name)
    handoff = json.loads(Path(a.handoff).read_text())
    if handoff['freeze']['sha256'] != a.freeze_sha256 or handoff['runtime']['requests']['sha256'] != \
            freeze['runtime_files']['runtime/requests13.private.jsonl'] or Path(handoff['material_root']) != material:
        raise SystemExit('A handoff names a different material')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    tok_files = NS._qwen_files_ok(b)
    binding = json.loads(json.dumps({**b.__dict__, 'g_id': b.g_id}))
    a_bind = json.loads((material / 'runtime/MODEL_BINDING.json').read_text())
    diff = sorted(k for k in (set(a_bind) | set(binding)) - {'decode'} if a_bind.get(k) != binding.get(k))
    if diff:
        raise SystemExit('A MODEL_BINDING differs from the B inventory binding: ' + str(diff))
    decode = json.loads(json.dumps(b.decode(REPLY_MAX_NEW_TOKENS)))
    from metacom_pm.need_aware.runtime.hf_worker import decode_variant_ok
    if not decode_variant_ok(decode, a_bind['decode']):      # A copied the pilot's binding-level (writer 1536) decode
        raise SystemExit('the 384-token reply decode is not a variant of the A-recorded binding decode')
    if decode != handoff['fixed']['decode'] or b.g_id != handoff['fixed']['g_id']:
        raise SystemExit('fixed decode / g_id differ from A handoff')
    rows = jl(material / 'runtime/requests13.private.jsonl')
    native = M.NativeTokenizer(b)
    bad = [p for r in rows for p in check_request(r, g_id=b.g_id, decode=decode, native=native)]
    arms = Counter(r['arm'] for r in rows)
    if arms != Counter(context_only=6, fixed_B1=6, direct_source_reference=1) or \
            len({r['material_position_id'] for r in rows}) != 13:
        bad.append('scope differs from 6 Context Only + 6 Fixed B1 + 1 direct source reference: ' + json.dumps(arms))
    if bad:
        raise SystemExit('requests not executable as frozen:\n' + '\n'.join(bad))
    rrows = runner_rows(rows, freeze_sha256=a.freeze_sha256, model_id=b.model_id, decode=decode)
    dedupe = Q.deduplicate(rrows)
    if dedupe['physical_unique'] != 13 or dedupe['exact_duplicates']:
        raise SystemExit('expected 13 distinct physical requests: ' + json.dumps(dedupe))
    out.mkdir(parents=True)
    jsonl(out / 'requests.private.jsonl', rrows)
    rates = [measured_rates(x) for x in a.rates_ledger]
    plan_out = int(a.plan_output_tokens)
    budget = estimate(rrows, CAPS, rates, plan_out)
    if budget['worst_gpu_s'] > CAPS['max_gpu_seconds']:
        raise SystemExit('strict worst case exceeds the GPU cap: ' + json.dumps(budget))
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    clean = NS.executor_clean(ROOT)
    if not clean['clean']:
        raise SystemExit('executor checkout not clean: ' + json.dumps(clean))
    index = index_rows(rrows)
    m = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, utc=now(),
             scope=('NAA supply diagnostic (A PR #45 material_v2): 12 main new Generator calls (6 Context Only + 6 Fixed B1) '
                    '+ 1 separate direct source reference = 13; 0 Writer, 0 Controller, 0 new state; the 6 Actual State '
                    'Only replies are reused by A and never regenerated'),
             a_material=dict(root=str(material), freeze=dict(path=str(freeze_p), sha256=a.freeze_sha256),
                             runtime_files=freeze['runtime_files'],
                             requests=dict(path=str(material / 'runtime/requests13.private.jsonl'),
                                           sha256=freeze['runtime_files']['runtime/requests13.private.jsonl']),
                             evaluation_policy_sha256=freeze['evaluation_files']['evaluation/POLICY.json'],
                             evaluation_files_opened_by_B=False,
                             handoff=dict(path=str(Path(a.handoff).resolve()), sha256=sha(a.handoff)),
                             a_code_commit=handoff.get('a_code_commit')),
             executor_checkout_head=head, model_order=['Qwen35'], bindings={'Qwen35': {**binding, 'decode': decode}},
             binding_note=('A MODEL_BINDING equals this binding on every field; its decode (max_new_tokens '
                           f"{a_bind['decode']['max_new_tokens']}) is the original pilot's binding-level writer decode. This "
                           'run binds and admits only the 384-token reply decode carried by all 13 requests'),
             checkpoints={'Qwen35': NA.checkpoint_headers(b)}, tokenizer_files_sha256=tok_files, decode=decode,
             runtime=NS.runtime_identity(), caps=dict(CAPS), stop_policy=STOP_POLICY,
             counts=dict(dedupe, main_new_calls=12, direct_source_reference_calls=1, total_new_calls=13,
                         actual_state_only_reused_by_A=6, writer_calls=0, controller_calls=0, main_positions=18),
             order_rule=exec_order.__doc__.strip().replace('\n    ', ' '),
             execution_order=[r['material_position_id'] for r in rrows],
             requests_file='requests.private.jsonl', requests_sha256=sha(out / 'requests.private.jsonl'),
             requests=index, budget=budget, forbidden_roots=list(FORBIDDEN),
             wire=('the worker receives only request_sha256 (= naareq model input identity), g_id, messages, input_ids, '
                   'decode; A metadata such as source_records stays in this private copy'),
             cpu_seconds=None)
    m['scope_sha256'] = digest({k: m[k] for k in ('requests_sha256', 'model_order', 'caps', 'decode')})
    m['cpu_seconds'] = round(time.monotonic() - t0, 2)
    jdump(out / 'MANIFEST.json', m, 0o444)
    summary = dict(manifest_file_sha256=sha(out / 'MANIFEST.json'), manifest_canonical_sha256=digest(m),
                   requests_sha256=m['requests_sha256'], executor_checkout_head=head, budget=budget, caps=CAPS,
                   execution_order=m['execution_order'], identity_checks=dict(rows=13, problems=0, native_retokenized=13),
                   cpu_seconds=m['cpu_seconds'])
    jdump(out / 'MANIFEST_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('manifest_file_sha256', 'manifest_canonical_sha256', 'requests_sha256')}, indent=1))
    print(json.dumps(budget, indent=1))


# ------------------------------------------------------------------ run
class _Proc:
    """Stand-in worker process for plumbing: like the real worker it exits after any failed generate."""
    def __init__(self):
        self.rc = None

    def poll(self):
        return self.rc


def plumbing_backend(spec, *, transient=(), persistent=(), timeout=()):
    from metacom_pm.need_aware.runtime.backend import PlumbingBackend
    from metacom_pm.rl1v3.generator.limited_run import AdmissionError

    class Dying(PlumbingBackend):
        """CPU stand-in (synthetic text). An injected failure ends the stand-in worker exactly as the real worker exits
        after any failed generate, so the runner's reload / retry / stop paths are the real ones."""
        def __init__(self):
            super().__init__(spec); self.p = _Proc()

        def generate(self, request, seconds):
            s = request['request_sha256']
            seen = Dying.seen
            if s in persistent or (s in transient and s not in seen) or s in timeout:
                seen.add(s); self.p.rc = 1
                raise AdmissionError('worker hard deadline' if s in timeout else 'worker error: injected plumbing failure')
            return super().generate(request, seconds)
    Dying.seen = set()
    return Dying


def sandbox_state():
    visible = [p for p in FORBIDDEN if os.path.exists(p)]
    return dict(sandbox=os.environ.get('NAA_SANDBOX'), forbidden_visible=visible,
                passed=os.environ.get('NAA_SANDBOX') == 'bwrap-v1' and not visible)


def admit(manifest, approval, root):
    from metacom_pm.rl1v3.generator.limited_run import require
    from metacom_pm.need_aware.runtime.authorization import runtime_identity
    require(approval.get('protocol') == APPROVAL_PROTOCOL, 'approval protocol (older approvals cannot transfer)')
    require(approval.get('authorized') is True, 'no explicit authorization')
    require(approval.get('manifest_sha256') == digest(manifest), 'approval bound to a different manifest')
    require(approval.get('requests_sha256') == manifest['requests_sha256'], 'approval bound to a different request list')
    require(approval.get('a_material_freeze_sha256') == manifest['a_material']['freeze']['sha256'], 'A material identity')
    caps = manifest['caps']
    for k in ('max_physical_calls', 'max_gpu_seconds', 'max_retries_total', 'max_model_loads'):
        ck = 'max_model_loads_per_model' if k == 'max_model_loads' else k
        require(isinstance(approval.get(k), (int, float)) and 0 <= approval[k] <= caps[ck], 'approved ' + k)
    require(approval.get('per_model_gpu_seconds', caps['per_model_gpu_seconds']) <= caps['per_model_gpu_seconds'],
            'approved per-model seconds')
    require(approval.get('models') == ['Qwen35'], 'approved model labels')
    require(approval.get('g_id') == manifest['bindings']['Qwen35']['g_id'], 'approved model identity')
    require(bool(approval.get('researcher')) and bool(approval.get('decision_evidence')), 'researcher evidence missing')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(approval.get('executor_checkout_head') == head == manifest['executor_checkout_head'], 'executor HEAD')
    clean = NS.executor_clean(root)
    require(clean['clean'], 'executor checkout not clean: ' + json.dumps(clean))
    require(approval.get('runtime_sha256') == digest(manifest['runtime']) == digest(runtime_identity()),
            'runtime/dependency identity')
    for side in ('b', 'a'):
        r = (approval.get('prerun_receipts') or {}).get(side)
        require(bool(r) and Path(r['path']).is_file() and sha(r['path']) == r['sha256'], f'{side.upper()} pre-run receipt')
    return approval


def cmd_run(a):
    from metacom_pm.need_aware.runtime import runner
    manifest, rows = load_full(a.manifest_dir)
    msha = digest(manifest)
    run_root = Path(a.run_root).resolve()
    sb = sandbox_state()
    if a.plumbing:
        by_pos = {r['material_position_id']: r['request_sha256'] for r in rows}
        pick = lambda xs: {by_pos[x] for x in xs or ()}
        approval = dict(models=['Qwen35'], max_physical_calls=manifest['caps']['max_physical_calls'],
                        max_gpu_seconds=manifest['caps']['max_gpu_seconds'], _sha256='plumbing-no-approval')
        ledger = Ledger(run_root / 'plumbing', manifest_sha256=msha)
        ledger.add('SANDBOX_STATE', **sb)
        cls = plumbing_backend(manifest['bindings']['Qwen35'], transient=pick(a.inject_transient),
                               persistent=pick(a.inject_persistent), timeout=pick(a.inject_timeout))
        summary = runner.run(dict(manifest, requests=rows), approval, ledger, lambda label, **kw: cls(),
                             result_kind='plumbing')
        print(json.dumps(summary, indent=1)); return 0
    # ---- real model path: refuse before ANY device census, lock, byte read or worker spawn
    from metacom_pm.need_aware.runtime.authorization import refuse_without
    from metacom_pm.need_aware.runtime.backend import NAAHFBackend, safe_device_guard, safe_storage_guard
    approval = refuse_without(a.approval)
    if not sb['passed']:
        raise SystemExit('refused: model run must execute inside the whitelisted sandbox: ' + json.dumps(sb))
    import metacom_pm
    if not Path(metacom_pm.__file__).resolve().is_relative_to(ROOT):
        raise SystemExit('refused: code imported from outside the frozen executor checkout')
    admit(manifest, approval, ROOT)
    approval['_sha256'] = digest(approval)
    safe_storage_guard(run_root)
    with open(NS.LOCK, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)         # never queue behind / preempt another GPU job
        safe_device_guard(initial=True)
        ledger = Ledger(run_root / 'model', manifest_sha256=msha)
        t0 = time.monotonic()
        files = NA.verify_model_bytes(manifest['bindings']['Qwen35'], t0 + 1800)
        ledger.add('MODEL_BYTES_VERIFIED', model_label='Qwen35', files=files, cpu_seconds=time.monotonic() - t0)
        ledger.add('ADMISSION', sandbox=sb, executor_head=approval['executor_checkout_head'],
                   runtime_sha256=approval['runtime_sha256'], requests_sha256=manifest['requests_sha256'],
                   approval_sha256=approval['_sha256'], code_root=str(Path(metacom_pm.__file__).resolve().parent))

        def factory(label, *, deadline, guard_bound_s):
            return NAAHFBackend(ROOT, manifest['bindings'][label], manifest,
                                run_root / 'worker' / f'{label}-{int(time.time())}', deadline, guard_bound_s=guard_bound_s)
        summary = runner.run(dict(manifest, requests=rows), approval, ledger, factory, result_kind='model',
                             guard=lambda: safe_storage_guard(run_root))
    print(json.dumps(summary, indent=1))
    return 0


# ------------------------------------------------------------------ export
def is_timeout(start, end):
    if end is None or end['event'] != 'ATTEMPT_FAILED':
        return False
    err = (end.get('error') or '').lower()
    return 'deadline' in err or 'timeout' in err or (end.get('supervisor_seconds') or 0) >= start.get('max_seconds', 1e9) - 0.5


def collect(rows, events, *, result_kind, run_id):
    starts, ends, returned = defaultdict(list), {}, {}
    for e in events:
        if e['event'] == 'ATTEMPT_START':
            starts[e['request_sha256']].append(e)
        elif e['event'] in ('ATTEMPT_RESULT', 'ATTEMPT_FAILED', 'ATTEMPT_INVALID'):
            ends[(e['request_sha256'], e['attempt'])] = e
        elif e['event'] == 'ATTEMPT_RETURNED':
            returned[(e['request_sha256'], e['attempt'])] = e
    out = []
    for r in rows:
        s_ = r['request_sha256']
        attempts, result = [], None
        for st in starts[s_]:
            e = ends.get((s_, st['attempt']))
            attempts.append(dict(attempt=st['attempt'], session_id=st['session_id'], started_utc=st['utc'],
                                 max_seconds=st['max_seconds'], end_event=e['event'] if e else 'NO_END_EVENT',
                                 error=(e or {}).get('error'), wire_failure=(e or {}).get('wire_failure'),
                                 terminal_ns=int(e['supervisor_seconds'] * 1e9) if e and e.get('supervisor_seconds') is not None else None,
                                 timeout=is_timeout(st, e)))
            if e and e['event'] == 'ATTEMPT_RESULT' and result is None:
                result = e
        status = ('completed' if result else 'not_executed' if not attempts else
                  'timeout' if attempts[-1]['timeout'] else 'failed')
        ret = returned.get((s_, result['attempt'])) if result else None
        last = next((x for x in attempts if result and x['attempt'] == result['attempt']), attempts[-1] if attempts else None)
        out.append(dict(
            material_position_id=r['material_position_id'], position_id=r['position_id'], arm=r['arm'],
            diagnostic_only=r['diagnostic_only'], main_comparison=not r['diagnostic_only'], exec_order=r['exec_order'],
            model_input_sha256=r['model_input_sha256'], request_sha256=r['logical_request_sha256'],
            a_row_sha256=r['a_row_sha256'], status=status, output=result['text'] if result else '',
            output_sha256=text_hash(result['text']) if result else None,
            output_token_ids_sha256=digest(ret['output']['token_ids']) if ret else None,
            finish_reason=result['finish_reason'] if result else None, max_new_tokens=r['decode']['max_new_tokens'],
            length_stop=bool(result and result['finish_reason'] == 'length'),
            input_tokens=result['input_tokens'] if result else r['input_tokens'], input_tokens_observed=bool(result),
            output_tokens=result['output_tokens'] if result else None,
            generation_ns=result.get('generation_ns') if result else None,
            first_token_latency_ns=result.get('first_token_latency_ns') if result else None,
            terminal_ns=last['terminal_ns'] if last else None, attempts=attempts, result_kind=result_kind, run_id=run_id))
    return out


def resource_receipt(manifest, ledger, events):
    res = [e for e in events if e['event'] == 'ATTEMPT_RESULT']
    sessions = defaultdict(dict)
    for e in events:
        sid = e.get('session_id')
        if sid is None:
            continue
        s = sessions[sid]
        if e['event'] in ('LOAD_OK', 'LOAD_FAILED'):
            s['load_s'] = e['session_elapsed_s']; s['load'] = e['event']
        if e['event'] == 'MODEL_SESSION_END':
            s.update(wall_s=e['session_elapsed_s'], teardown_s=e['teardown_s'], end_reason=e.get('reason'))
        if e['event'] == 'ATTEMPT_RESULT':
            s['generation_s'] = s.get('generation_s', 0.) + (e.get('generation_ns') or 0) / 1e9
    wall = ledger.gpu_seconds()
    load_s = sum(s.get('load_s', 0.) for s in sessions.values())
    gen_s = sum(s.get('generation_s', 0.) for s in sessions.values())
    tear_s = sum(s.get('teardown_s', 0.) for s in sessions.values())
    attempts = ledger.attempts(); caps = manifest['caps']
    actual = dict(physical_attempts=ledger.physical_calls(), technical_retries=sum(max(0, n - 1) for n in attempts.values()),
                  model_loads=sum(ledger.model_loads().values()), gpu_wall_s=round(wall, 3))
    within = dict(physical_attempts=actual['physical_attempts'] <= caps['max_physical_calls'],
                  technical_retries=actual['technical_retries'] <= caps['max_retries_total'],
                  model_loads=actual['model_loads'] <= caps['max_model_loads_per_model'],
                  gpu_wall_s=wall <= caps['max_gpu_seconds'])
    by_arm = defaultdict(lambda: dict(calls=0, input_tokens=0, output_tokens=0, generation_s=0.))
    arm_of = {r['request_sha256']: r['arm'] for r in manifest['requests']}
    for e in res:
        x = by_arm[arm_of[e['request_sha256']]]
        x['calls'] += 1; x['input_tokens'] += e['input_tokens']; x['output_tokens'] += e['output_tokens']
        x['generation_s'] = round(x['generation_s'] + (e.get('generation_ns') or 0) / 1e9, 3)
    verified = [e for e in events if e['event'] == 'MODEL_BYTES_VERIFIED']
    return dict(protocol='naa-b-supply-diagnostic-resource-receipt-v1',
                caps={k: caps[k] for k in ('max_physical_calls', 'max_retries_total', 'max_attempts_per_request',
                                          'max_model_loads_per_model', 'max_gpu_seconds', 'request_seconds', 'load_seconds')},
                actual=actual, within_caps=within, all_within_caps=all(within.values()),
                gpu_wall_split=dict(load_s=round(load_s, 3), generation_s=round(gen_s, 3), teardown_s=round(tear_s, 3),
                                    other_in_session_s=round(wall - load_s - gen_s - tear_s, 3)),
                sessions=[dict(session_id=k, **v) for k, v in sessions.items()],
                tokens=dict(input_total=sum(e['input_tokens'] for e in res), output_total=sum(e['output_tokens'] for e in res),
                            by_arm=dict(by_arm), length_stops=sum(e['finish_reason'] == 'length' for e in res)),
                cpu=dict(model_byte_verification_s=round(sum(e['cpu_seconds'] for e in verified), 2) if verified else None,
                         b1_supply='precomputed by A on CPU (material SUMMARY b1_read_ns per position); not a GPU cost, '
                                   'not repeated by B; A reports offline pre-fetch vs online acquisition separately'),
                budget_reference=dict(planned_gpu_s=manifest['budget']['planned_gpu_s'],
                                      worst_gpu_s=manifest['budget']['worst_gpu_s']),
                scope=('this physical run only: GPU wall = occupied-device session time incl. load, warm-up, generation, '
                       'failures and teardown; the 6 reused Actual State Only replies cost 0 new GPU s here (their '
                       'historical cost is in the original pilot receipt)'))


def run_status(events, rows_out):
    if not any(e['event'] == 'RUN_START' for e in events):
        return 'not_started'
    summ = next((e for e in reversed(events) if e['event'] == 'RUN_SUMMARY'), None)
    if summ is None:
        return 'interrupted'
    return 'finished' if summ['status'] == 'FINISHED' and all(r['status'] == 'completed' for r in rows_out) else 'stopped'


def cmd_export(a):
    manifest, rows = load_full(a.manifest_dir)
    sub = 'plumbing' if a.plumbing else 'model'
    kind = 'plumbing' if a.plumbing else 'model'
    run_root = Path(a.run_root).resolve()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('export dir exists')
    led_dir = run_root / sub
    ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
    events = ledger.events if ledger else []
    first = next((e for e in events if e['event'] == 'RUN_START'), None)
    run_id = f'naa-supply-diagnostic-{kind}:' + (digest([first['event_sha256']])[:24] if first else 'not-started')
    rows_out = collect(rows, events, result_kind=kind, run_id=run_id)
    out.mkdir(parents=True)
    jsonl(out / 'outputs.private.jsonl', rows_out)
    seg_dir = out / 'ledger'; seg_dir.mkdir()
    segs = sorted(led_dir.glob('LEDGER.*.jsonl')) if ledger else []
    for f in segs:
        shutil.copyfile(f, seg_dir / f.name)
    if len(segs) == 1:
        led_ref = ref(seg_dir / segs[0].name)
    else:
        jdump(seg_dir / 'LEDGER_INDEX.json', dict(segments=[ref(seg_dir / f.name) for f in segs], events=len(events)))
        led_ref = ref(seg_dir / 'LEDGER_INDEX.json')
    receipt = resource_receipt(manifest, ledger, events) if ledger else dict(
        protocol='naa-b-supply-diagnostic-resource-receipt-v1', actual=dict(physical_attempts=0, technical_retries=0,
        model_loads=0, gpu_wall_s=0.), all_within_caps=True, note='no ledger: the run never started')
    jdump(out / 'RESOURCE_RECEIPT.json', receipt)
    status = run_status(events, rows_out)
    count = lambda rs: dict(Counter(r['status'] for r in rs))
    main = [r for r in rows_out if r['main_comparison']]
    refr = [r for r in rows_out if not r['main_comparison']]
    summ = next((e for e in reversed(events) if e['event'] == 'RUN_SUMMARY'), None)
    summary = dict(
        protocol=EXPORT_PROTOCOL, result_kind=kind, run_id=run_id, final=True, run_status=status, utc=now(),
        execution_head=manifest['executor_checkout_head'],
        manifest=dict(path=str((Path(a.manifest_dir) / 'MANIFEST.json').resolve()),
                      sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(manifest)),
        bundle=dict(path=str((Path(a.manifest_dir) / manifest['requests_file']).resolve()), sha256=manifest['requests_sha256']),
        a_material_freeze_sha256=manifest['a_material']['freeze']['sha256'],
        planned=dict(total=len(rows_out), main_new=len(main), direct_source_reference=len(refr)),
        status_counts=dict(all=count(rows_out), main_new=count(main), direct_source_reference=count(refr)),
        denominators=('18 main positions = 12 new rows here (main_comparison=true) + 6 Actual State Only replies reused by '
                      'A (0 new calls, not in this export); the direct source reference is reported separately and is '
                      'never in the 18-position denominator. Planned / completed / failed / timeout / not_executed are '
                      'technical statuses only; no row is judged semantically by B.'),
        length_stops=sum(r['length_stop'] for r in rows_out),
        stops=[dict(event=e['event'], reason=e.get('reason'), scope=e.get('scope')) for e in events
               if e['event'] in ('MODEL_STOP', 'GLOBAL_STOP')],
        runner_summary={k: summ.get(k) for k in ('status', 'stop_reason', 'physical_calls', 'gpu_seconds', 'completed_unique',
                                                 'pending_logical')} if summ else None,
        files=dict(outputs=ref(out / 'outputs.private.jsonl'), resource_receipt=ref(out / 'RESOURCE_RECEIPT.json'),
                   ledger=led_ref),
        output_row_fields=list(OUTPUT_ROW_REQUIRED) + ['attempts', 'output_token_ids_sha256', 'length_stop', 'exec_order',
                                                        'main_comparison', 'a_row_sha256'],
        definitions=dict(model_input_sha256='naareq physical identity of (g_id, messages, input_ids, decode), as frozen by A',
                         request_sha256='naasup logical identity: digest of A material freeze SHA + the full frozen A row',
                         output_sha256='sha256 of the UTF-8 output text', terminal_ns=('supervisor wall time of the '
                         'terminal attempt (ATTEMPT_START to its result/failure event, incl. IPC and validation)'),
                         generation_ns='worker-side generate() time incl. prefill', first_token_latency_ns=(
                         'worker-internal first generated token observation; not client-visible TTFT'),
                         timeout='a failed attempt that hit the per-request deadline (worker killed)'),
        scope=('technical export of the one B run; outputs are model text for A to score under its frozen evaluation; '
               'B read no evaluation file, no gold and no reply content beyond writing these rows'))
    jdump(out / 'EXPORT_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('run_id', 'run_status', 'status_counts')}, indent=1))
    return 0


# ------------------------------------------------------------------ verify (technical, never semantic)
def cmd_verify(a):
    from metacom_pm.need_aware.runtime.runner import validate_output
    manifest, rows = load_full(a.manifest_dir)
    sub = 'plumbing' if a.plumbing else 'model'
    exp = Path(a.export)
    summ = json.loads((exp / 'EXPORT_SUMMARY.json').read_text())
    out_rows = jl(exp / 'outputs.private.jsonl')
    led_dir = Path(a.run_root) / sub
    checks, notes = {}, []
    try:
        ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
        events = ledger.events if ledger else []
        checks['ledger_chain_and_manifest_binding'] = True
    except Exception as exc:
        ledger, events = None, []
        checks['ledger_chain_and_manifest_binding'] = False; notes.append('ledger: ' + str(exc)[:300])
    copy_ok = True
    if ledger:
        for f in sorted(led_dir.glob('LEDGER.*.jsonl')):
            c = exp / 'ledger' / f.name
            copy_ok &= c.is_file() and sha(c) == sha(f)
    checks['ledger_byte_copy'] = copy_ok
    checks['manifest_identity'] = (summ['manifest']['sha256'] == sha(Path(a.manifest_dir) / 'MANIFEST.json')
                                   and summ['manifest']['canonical_sha256'] == digest(manifest)
                                   and summ['bundle']['sha256'] == manifest['requests_sha256'] == sha(Path(a.manifest_dir) / manifest['requests_file']))
    a_same = all(digest(a_row(r)) == r['a_row_sha256'] for r in rows)
    mat = Path(manifest['a_material']['requests']['path'])
    if a.check_a_material:
        if sha(mat) != manifest['a_material']['requests']['sha256']:
            a_same = False; notes.append('A runtime request file changed')
        else:
            a_rows = {r['material_position_id']: digest(r) for r in jl(mat)}
            a_same &= a_rows == {r['material_position_id']: r['a_row_sha256'] for r in rows}
    checks['requests_are_A_frozen_rows_unchanged'] = a_same
    planned = {r['material_position_id'] for r in rows}
    got = [r['material_position_id'] for r in out_rows]
    checks['every_planned_position_exactly_once'] = sorted(got) == sorted(planned) and len(got) == 13
    checks['technical_statuses_only'] = all(r['status'] in STATUSES for r in out_rows) and \
        all(all(k in r for k in OUTPUT_ROW_REQUIRED) for r in out_rows)
    allowed = {r['request_sha256'] for r in rows}
    starts = [e for e in events if e['event'] == 'ATTEMPT_START']
    checks['only_manifest_requests_sent'] = all(e['request_sha256'] in allowed for e in starts)
    checks['no_writer_controller_or_state_events'] = not any(e.get('kind') in ('writer', 'control') or e['event'].startswith('STATE_')
                                                             for e in events)
    by_req = {r['request_sha256']: r for r in rows}
    returned = {(e['request_sha256'], e['attempt']): e for e in events if e['event'] == 'ATTEMPT_RETURNED'}
    results = {}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            results.setdefault(e['request_sha256'], e)
    ident = True
    for r in out_rows:
        src = next(x for x in rows if x['material_position_id'] == r['material_position_id'])
        res = results.get(src['request_sha256'])
        ident &= r['model_input_sha256'] == src['model_input_sha256'] and r['request_sha256'] == src['logical_request_sha256']
        ident &= (r['status'] == 'completed') == bool(res)
        ident &= len(r['attempts']) == sum(e['request_sha256'] == src['request_sha256'] for e in starts)
        if res:
            ret = returned[(src['request_sha256'], res['attempt'])]['output']
            try:
                fin = validate_output(by_req[src['request_sha256']], ret)
            except Exception as exc:
                fin = None; notes.append(r['material_position_id'] + ': ' + str(exc))
            ident &= (fin == r['finish_reason'] and r['output'] == res['text'] == ret['text']
                      and r['output_sha256'] == text_hash(r['output']) and r['input_tokens'] == len(src['input_ids']) == src['input_tokens']
                      and r['output_tokens'] == len(ret['token_ids']) <= src['decode']['max_new_tokens']
                      and r['output_token_ids_sha256'] == digest(ret['token_ids']))
        else:
            ident &= r['output'] == '' and r['output_sha256'] is None
    checks['output_identity_and_finish_reason'] = bool(ident)
    fails = [e for e in events if e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID')]
    kept = sum(1 for r in out_rows for x in r['attempts'] if x['end_event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID'))
    checks['all_failures_retained'] = kept == len(fails)
    refs = [r for r in out_rows if not r['main_comparison']]
    checks['direct_reference_separate'] = (len(refs) == 1 and refs[0]['arm'] == REFERENCE_ARM and
                                           sum(r['main_comparison'] for r in out_rows) == 12 and
                                           summ['planned'] == dict(total=13, main_new=12, direct_source_reference=1))
    receipt = json.loads((exp / 'RESOURCE_RECEIPT.json').read_text())
    if ledger:
        again = resource_receipt(manifest, ledger, events)
        checks['cost_recorded_equals_ledger'] = (again['actual'] == receipt['actual'] and
                                                 again['gpu_wall_split'] == receipt['gpu_wall_split'])
        sp = receipt['gpu_wall_split']
        checks['cost_split_sums_to_wall'] = abs(sum(sp.values()) - receipt['actual']['gpu_wall_s']) < 0.01
    else:
        checks['cost_recorded_equals_ledger'] = checks['cost_split_sums_to_wall'] = receipt['actual']['physical_attempts'] == 0
    checks['caps_respected'] = bool(receipt.get('all_within_caps'))
    run_start = next((e for e in events if e['event'] == 'RUN_START'), None)
    checks['inputs_frozen_before_run'] = run_start is None or manifest['utc'] < run_start['utc']
    checks['seal_fields_available'] = all(summ.get(k) is not None for k in ('result_kind', 'run_id', 'run_status', 'execution_head',
                                                                             'manifest', 'bundle', 'a_material_freeze_sha256'))
    counts = Counter(r['status'] for r in out_rows)
    res = dict(protocol='naa-b-supply-diagnostic-verify-v1', utc=now(), result_kind=summ['result_kind'], run_id=summ['run_id'],
               export_summary=ref(exp / 'EXPORT_SUMMARY.json'), checks=checks, passed=all(checks.values()), notes=notes,
               completion=dict(planned=13, completed=counts['completed'], failed=counts['failed'], timeout=counts['timeout'],
                               not_executed=counts['not_executed'], run_status=summ['run_status'],
                               main_new=dict(Counter(r['status'] for r in out_rows if r['main_comparison'])),
                               direct_source_reference=dict(Counter(r['status'] for r in out_rows if not r['main_comparison']))),
               scope=('technical acceptance only: identities, completeness, failure retention, cost and caps. A completed row '
                      'is a returned model output, never a semantic success; B does not judge any reply'))
    jdump(Path(a.out), res)
    print(json.dumps({k: res[k] for k in ('passed', 'completion')}, indent=1))
    if not res['passed']:
        print(json.dumps(dict(failed=[k for k, v in checks.items() if not v], notes=notes), indent=1))
    return 0 if res['passed'] else 1


# ------------------------------------------------------------------ seal (ALWAYS written)
def seal_event(*, manifest_dir, export, run_root, kind, exit_codes, approval=None, verify=None):
    notes, ev = [], dict(protocol=SEAL_PROTOCOL, utc=now(), result_kind=kind, run_id=None, final=False,
                         run_status='failed_no_export', execution_head=None, manifest=None, bundle=None,
                         a_material_freeze_sha256=None, export_summary=None, ledger=None, resource_receipt=None)
    try:
        m = load_manifest(manifest_dir)
        ev.update(execution_head=m['executor_checkout_head'],
                  manifest=dict(path=str((Path(manifest_dir) / 'MANIFEST.json').resolve()),
                                sha256=sha(Path(manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(m)),
                  bundle=dict(path=str((Path(manifest_dir) / m['requests_file']).resolve()),
                              sha256=sha(Path(manifest_dir) / m['requests_file'])),
                  a_material_freeze_sha256=m['a_material']['freeze']['sha256'])
    except Exception as exc:
        notes.append('manifest: ' + type(exc).__name__ + ': ' + str(exc)[:300])
    try:
        es = Path(export) / 'EXPORT_SUMMARY.json'
        if es.is_file():
            head = json.loads(es.read_text())
            final = exit_codes.get('export') == 0
            ev.update(run_id=head['run_id'], final=final, run_status=head['run_status'] if final else 'failed_export_incomplete',
                      export_summary=ref(es), ledger=head['files']['ledger'], resource_receipt=head['files']['resource_receipt'],
                      status_counts=head['status_counts'], stops=head['stops'],
                      seal_subdirectory='seal-' + sha(es), a_evaluation_root=A_EVALUATION_ROOT)
    except Exception as exc:
        notes.append('export: ' + type(exc).__name__ + ': ' + str(exc)[:300])
    if verify and Path(verify).is_file():
        try:
            v = json.loads(Path(verify).read_text())
            ev['b_technical_verify'] = dict(ref(verify), passed=v.get('passed'))
        except Exception as exc:
            notes.append('verify: ' + type(exc).__name__)
    ev.update(exit_codes=exit_codes, run_root=str(Path(run_root).resolve()),
              approval=ref(approval) if approval else None, observer_notes=notes,
              a_action=("score the new rows under A's frozen evaluation; Actual State Only stays A's reuse; the direct "
                        "source reference is separate; B has read no evaluation file and no gold"))
    missing = [k for k in SEAL_REQUIRED if k not in ev]
    if missing:
        ev['observer_notes'].append('missing seal fields: ' + str(missing))
    return ev


def cmd_seal(a):
    out = Path(a.out)
    if a.plumbing and out.resolve() == SEAL_PATH.resolve():
        raise SystemExit('a plumbing seal never goes to the A handoff path')
    codes = {k: (None if v in (None, '') else int(v)) for k, v in (('runner', a.runner_rc), ('export', a.export_rc),
                                                                   ('verify', a.verify_rc))}
    ev = seal_event(manifest_dir=a.manifest_dir, export=a.export, run_root=a.run_root,
                    kind='plumbing' if a.plumbing else 'model', exit_codes=codes, approval=a.approval, verify=a.verify)
    jdump(out, ev)
    print(json.dumps({k: ev[k] for k in ('final', 'run_status', 'run_id')}, indent=1))
    return 0


# ------------------------------------------------------------------ sandbox, approval, job
def run_argv(manifest_dir, run_root, extra_ro=()):
    return NS.bwrap_argv(exec_root=ROOT, bundle=manifest_dir, manifest_dir=manifest_dir, run_root=run_root, python=PY,
                         model_paths=[M.MODELS['Qwen35'].path], extra_ro=list(extra_ro))


def cmd_sandbox_check(a):
    """Plant a canary outside the whitelist and try to read it, every forbidden root, A's supply material (runtime and
    evaluation), A's handoff and older evaluation files from inside the exact run sandbox; prove the manifest and model
    are readable; run the real path's own guards there. Paths are only named outside, never opened."""
    run_root = Path(a.run_root)
    canary = Path(a.canary_dir) / 'CANARY_SHOULD_NOT_BE_READABLE.txt'
    canary.parent.mkdir(parents=True, exist_ok=True)
    token = hashlib.sha256(os.urandom(16)).hexdigest(); canary.write_text(token)
    argv = run_argv(a.manifest_dir, run_root, a.extra_ro or ())
    env = NS.sandbox_env(run_root, ROOT)
    mat = A_MATERIAL
    targets = [str(canary), *[p + '/x' for p in FORBIDDEN], str(mat / 'FREEZE.json'), str(mat / 'runtime/requests13.private.jsonl'),
               str(mat / 'evaluation/POLICY.json'), str(mat / 'evaluation/contracts6.private.jsonl'),
               str(mat / 'evaluation/reused6.private.jsonl'), str(A_HANDOFF),
               '/opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1/evaluation/POLICY.json']
    probe = ('import json,os,sys\npaths=json.loads(sys.argv[1]);res={}\n'
             'for p in paths:\n    try:\n        open(p).read(1); res[p]="READABLE"\n'
             '    except Exception as e:\n        res[p]=type(e).__name__\n'
             'res["manifest_readable"]=os.path.exists(sys.argv[2]+"/MANIFEST.json")\n'
             'res["model_readable"]=os.path.exists(sys.argv[3]+"/config.json")\n'
             'sys.path.insert(0,sys.argv[5])\n'
             'import fcntl,subprocess\n'
             'from metacom_pm.need_aware.runtime.backend import safe_storage_guard,safe_device_guard\n'
             'from metacom_pm.need_aware.runtime.authorization import executor_clean,runtime_identity\n'
             'from metacom_pm.need_aware.data.contracts import digest\n'
             'g={}\ng["storage"]=bool(safe_storage_guard(sys.argv[4]))\ng["device"]=safe_device_guard(initial=True)\n'
             'f=open(sys.argv[6],"a");fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(f,fcntl.LOCK_UN);g["lock"]=True\n'
             'g["head"]=subprocess.check_output(["git","rev-parse","HEAD"],cwd=sys.argv[7],text=True).strip()\n'
             'g["clean"]=executor_clean(sys.argv[7]);g["runtime_sha256"]=digest(runtime_identity())\n'
             'import metacom_pm;g["code"]=metacom_pm.__file__\n'
             'print(json.dumps(dict(res=res,guards=g)))\n')
    for d in ('tmp', 'home', 'cache'):
        (run_root / d).mkdir(parents=True, exist_ok=True)
    cmd = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir', str(ROOT / 'project'),
           '--', PY, '-c', probe, json.dumps(targets), str(Path(a.manifest_dir).resolve()), M.MODELS['Qwen35'].path,
           str(run_root.resolve()), str(ROOT / 'project/src'), NS.LOCK, str(ROOT)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    got = json.loads(p.stdout) if p.returncode == 0 else dict(error=p.stderr[-2000:])
    res, g = got.get('res', {}), got.get('guards', {})
    outside = canary.read_text() == token
    canary.unlink()
    m = load_manifest(a.manifest_dir)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    guards_ok = (p.returncode == 0 and g.get('storage') and g.get('lock') and g.get('head') == head == m['executor_checkout_head']
                 and g.get('clean', {}).get('clean') and g.get('runtime_sha256') == digest(m['runtime'])
                 and Path(g.get('code', '/')).resolve().is_relative_to(ROOT))
    passed = bool(p.returncode == 0 and outside and all(v != 'READABLE' for k, v in res.items() if k.startswith('/'))
                  and res.get('manifest_readable') and res.get('model_readable') and guards_ok)
    out = dict(protocol='naa-sandbox-canary-v1', utc=now(), passed=passed, canary_readable_outside=outside, inside=res,
               inside_guards=g, guards_passed=bool(guards_ok), argv_sha256=digest(argv), argv=argv,
               scope=('filesystem namespace (bubblewrap, same uid): only whitelisted paths exist; A supply root '
                      '/opt/tokkio-data0/naa/20261201 (runtime and evaluation) is not mounted; network namespace empty'))
    jdump(Path(a.out), out)
    print(json.dumps(dict(passed=passed, guards_passed=bool(guards_ok)), indent=1))
    return 0 if passed else 1


A_RECEIPT_KEYS = ('execution_head', 'manifest_file_sha256', 'manifest_canonical_sha256', 'bundle_sha256',
                  'a_material_freeze_sha256', 'policy_sha256')


def expected_receipt(manifest_dir):
    m = load_manifest(manifest_dir)
    return dict(execution_head=m['executor_checkout_head'], manifest_file_sha256=sha(Path(manifest_dir) / 'MANIFEST.json'),
                manifest_canonical_sha256=digest(m), bundle_sha256=m['requests_sha256'],
                a_material_freeze_sha256=m['a_material']['freeze']['sha256'],
                policy_sha256=m['a_material']['evaluation_policy_sha256'])


def check_a_receipt(receipt, expected):
    want = [(receipt.get('protocol'), A_RECEIPT_PROTOCOL, 'protocol'), (receipt.get('side'), 'A', 'side'),
            (receipt.get('accepted'), True, 'accepted'), (receipt.get('gpu_authorized'), False, 'gpu_authorized must be false')]
    want += [(receipt.get(k), expected[k], k) for k in A_RECEIPT_KEYS]
    return [name for got, exp, name in want if got != exp]


def device_free(gpu_uuid):
    out = subprocess.run(['nvidia-smi', '--query-compute-apps=gpu_uuid,pid', '--format=csv,noheader'],
                         capture_output=True, text=True, timeout=60)
    bad = ['nvidia-smi failed'] if out.returncode else [l for l in out.stdout.splitlines() if gpu_uuid in l]
    try:
        with open(NS.LOCK, 'a') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        bad.append('exclusive GPU lock held by another job')
    return bad


def cmd_approval(a):
    """Approval file for ONE run, composed by B from the researcher's verbatim recorded instruction (not a signature),
    only after A's receipt names exactly this package and the device is idle. Refuses if the file exists."""
    out = Path(a.out)
    if out.exists():
        raise SystemExit('approval exists: one run only')
    m = load_manifest(a.manifest_dir)
    rec = Path(a.researcher_record)
    record = json.loads(rec.read_text())
    if not record.get('instruction_text') or record.get('kind') != 'verbatim researcher instruction recorded by B (not a signature)':
        raise SystemExit('researcher record is not a verbatim recorded instruction')
    bad = check_a_receipt(json.loads(Path(a.a_receipt).read_text()), expected_receipt(a.manifest_dir))
    bad += device_free(a.gpu_uuid)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if head != m['executor_checkout_head'] or not NS.executor_clean(ROOT)['clean']:
        bad.append('executor checkout HEAD / cleanliness')
    if bad:
        raise SystemExit('not approved (nothing written): ' + json.dumps(bad))
    caps = m['caps']
    ap = dict(protocol=APPROVAL_PROTOCOL, authorized=True, created_utc=now(), manifest_sha256=digest(m),
              manifest_file_sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), requests_sha256=m['requests_sha256'],
              a_material_freeze_sha256=m['a_material']['freeze']['sha256'], executor_checkout_head=head,
              runtime_sha256=digest(m['runtime']), models=['Qwen35'], g_id=m['bindings']['Qwen35']['g_id'],
              model_identity=dict(model_id=m['bindings']['Qwen35']['model_id'], revision=m['bindings']['Qwen35']['revision']),
              max_physical_calls=caps['max_physical_calls'], max_retries_total=caps['max_retries_total'],
              max_model_loads=caps['max_model_loads_per_model'], max_gpu_seconds=caps['max_gpu_seconds'],
              per_model_gpu_seconds=caps['per_model_gpu_seconds'], new_generator_calls=13,
              prerun_receipts=dict(a=ref(a.a_receipt), b=ref(a.b_receipt)),
              researcher=record['researcher'], decision_evidence=dict(kind=record['kind'], **ref(rec),
                                                                     instruction_sha256=text_hash(record['instruction_text'])),
              conditions_verified=dict(device='GPU idle and exclusive lock free at approval time', a_receipt_matches=True),
              prepared_by='B from the recorded researcher instruction; NOT a personal signature; no scope extension',
              scope=dict(experiment='ONE run of the 13 frozen Generator requests (12 main + 1 separate direct reference)',
                         frozen='A inputs, decode, model, template, order, caps, stop policy and evaluation contract',
                         excluded=['Writer', 'Controller', 'new state', 'rerunning the 6 Actual State Only replies',
                                   'training', 'formal test', 'paid API', 'cap enlargement', 'relaunch', 'retry on quality']))
    jdump(out, ap, 0o444)
    print(json.dumps(dict(approval=ref(out)), indent=1))
    return 0


def cmd_job(a):
    run_root = Path(a.run_root).resolve()
    if run_root.exists():
        raise SystemExit('run root exists: one launch per run root')
    md = str(Path(a.manifest_dir).resolve())
    sub = 'plumbing' if a.plumbing else 'model'
    extra = [] if a.plumbing else [a.approval, a.a_receipt, a.b_receipt]
    if not a.plumbing and not all(extra):
        raise SystemExit('a model job needs --approval, --a-receipt and --b-receipt')
    run_root.mkdir(parents=True)
    argv = run_argv(md, run_root, extra)
    env = NS.sandbox_env(run_root, ROOT)
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"
    tail = ['--plumbing', *sum((['--inject-' + k, v] for k, vs in (('transient', a.inject_transient),
                                                                   ('persistent', a.inject_persistent),
                                                                   ('timeout', a.inject_timeout)) for v in vs or ()), [])] \
        if a.plumbing else ['--approval', str(Path(a.approval).resolve())]
    inner = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir', str(ROOT / 'project'),
             '--', 'taskset', '-c', '0-11', PY, 'scripts/need_aware/supply_diagnostic_b.py', 'run', '--manifest-dir', md,
             '--run-root', str(run_root), *tail]
    (run_root / 'RUN.sh').write_text('#!/bin/bash\n# Sandboxed supply-diagnostic run (whitelisted read-only mounts).\n'
                                     'exec ' + ' '.join(q(x) for x in inner) + '\n')
    seal_out = str(SEAL_PATH) if not a.plumbing else str(run_root / 'SEAL_EVENT.plumbing.json')
    cpu = f'cd {ROOT}/project && PYTHONPATH=src CUDA_VISIBLE_DEVICES= TMPDIR={run_root}/tmp {PY} scripts/need_aware/supply_diagnostic_b.py'
    flag = '--plumbing' if a.plumbing else ''
    ap = '' if a.plumbing else f'--approval {Path(a.approval).resolve()}'
    (run_root / 'JOB.sh').write_text(f'''#!/bin/bash
# Supply-diagnostic job: sandboxed run -> export -> technical verify -> seal (ALWAYS). Never relaunches.
set -u
st(){{ echo "$(date -u +%FT%TZ) $1" >> {run_root}/JOB_STEPS.log; }}
[ -e {run_root}/{sub} ] && {{ st "refused: run root already used"; exit 1; }}
mkdir -p {run_root}/tmp {run_root}/home {run_root}/cache
st run_start; {run_root}/RUN.sh > {run_root}/console.log 2>&1; rc=$?; st "run_end rc=$rc"
{cpu} export {flag} --manifest-dir {md} --run-root {run_root} --out {run_root}/export > {run_root}/export.log 2>&1; erc=$?; st "export rc=$erc"
{cpu} verify {flag} --check-a-material --manifest-dir {md} --run-root {run_root} --export {run_root}/export --out {run_root}/B_VERIFY.json > {run_root}/verify.log 2>&1; vrc=$?; st "verify rc=$vrc"
{cpu} seal {flag} --manifest-dir {md} --run-root {run_root} --export {run_root}/export --verify {run_root}/B_VERIFY.json {ap} --runner-rc $rc --export-rc $erc --verify-rc $vrc --out {seal_out} > {run_root}/seal.log 2>&1; src=$?; st "seal rc=$src"
st done
''')
    for f in ('RUN.sh', 'JOB.sh'):
        os.chmod(run_root / f, 0o755)
    print(run_root / 'JOB.sh')
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    m = s.add_parser('manifest')
    m.add_argument('--material', default=str(A_MATERIAL)); m.add_argument('--freeze-sha256', default=A_FREEZE_SHA)
    m.add_argument('--handoff', default=str(A_HANDOFF)); m.add_argument('--out', required=True)
    m.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    m.add_argument('--rates-ledger', action='append', required=True, help='model/ ledger dir of a measured real run')
    m.add_argument('--plan-output-tokens', default=169, type=int)
    r = s.add_parser('run'); r.add_argument('--manifest-dir', required=True); r.add_argument('--run-root', required=True)
    r.add_argument('--approval'); r.add_argument('--plumbing', action='store_true')
    for k in ('transient', 'persistent', 'timeout'):
        r.add_argument('--inject-' + k, action='append')
    x = s.add_parser('export'); x.add_argument('--manifest-dir', required=True); x.add_argument('--run-root', required=True)
    x.add_argument('--out', required=True); x.add_argument('--plumbing', action='store_true')
    v = s.add_parser('verify'); v.add_argument('--manifest-dir', required=True); v.add_argument('--run-root', required=True)
    v.add_argument('--export', required=True); v.add_argument('--out', required=True); v.add_argument('--plumbing', action='store_true')
    v.add_argument('--check-a-material', action='store_true', help='also compare with A runtime requests (outside the sandbox)')
    e = s.add_parser('seal'); e.add_argument('--manifest-dir', required=True); e.add_argument('--run-root', required=True)
    e.add_argument('--export', required=True); e.add_argument('--verify'); e.add_argument('--approval')
    e.add_argument('--out', default=str(SEAL_PATH)); e.add_argument('--plumbing', action='store_true')
    for k in ('runner', 'export', 'verify'):
        e.add_argument(f'--{k}-rc')
    c = s.add_parser('sandbox-check'); c.add_argument('--manifest-dir', required=True); c.add_argument('--run-root', required=True)
    c.add_argument('--canary-dir', required=True); c.add_argument('--out', required=True); c.add_argument('--extra-ro', action='append')
    ap = s.add_parser('approval'); ap.add_argument('--manifest-dir', required=True); ap.add_argument('--researcher-record', required=True)
    ap.add_argument('--a-receipt', default=str(HANDOFF_DIR / 'A_SUPPLY_DIAGNOSTIC_RECEIPT_FOR_B.json'))
    ap.add_argument('--b-receipt', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--gpu-uuid', default='GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4')
    j = s.add_parser('job'); j.add_argument('--manifest-dir', required=True); j.add_argument('--run-root', required=True)
    j.add_argument('--approval'); j.add_argument('--a-receipt'); j.add_argument('--b-receipt'); j.add_argument('--plumbing', action='store_true')
    for k in ('transient', 'persistent', 'timeout'):
        j.add_argument('--inject-' + k, action='append')
    a = p.parse_args()
    fn = {'manifest': cmd_manifest, 'run': cmd_run, 'export': cmd_export, 'verify': cmd_verify, 'seal': cmd_seal,
          'sandbox-check': cmd_sandbox_check, 'approval': cmd_approval, 'job': cmd_job}[a.cmd]
    sys.exit(fn(a) or 0)


if __name__ == '__main__':
    main()
