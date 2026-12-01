#!/usr/bin/env python3
"""B RC-WP2 run package (researcher decision 2026-12-01 after PR #51): ONE same-evidence mechanism comparison on
Qwen3.5-9B -- S (direct supply) / P (+ generic planning) / SA (+ R2A action-dependency binding) -- through the
unchanged runtime.runner + NAAHFBackend + hf_worker path, inside the RC-A5 export-only sandbox (rc_wp1_b).

Two stages under ONE approval and ONE ledger (the runner itself is unchanged):
  stage 1  static requests, fixed in the proposal: per position S final, P plan, SA plan;
  stage 2  P / SA final requests DERIVED by the frozen code (requirement_centric.r2a.derive_final) from the stage-1
           planning outputs recorded in the ledger. A fallback (rule fixed before the run) is exactly the S request,
           i.e. a REUSE of the S reply. Every derived row is bounded by the proposal (same logical IDs, input bound,
           output cap); `verify` re-derives all of them from the ledger and must reproduce them byte for byte.

  attest         = rc_wp1_b attest (host: HEAD + clean + export tree)
  manifest       host CPU: --proposal (non-executable) or --from-proposal (run manifest, exact identity match)
  run            --plumbing (CPU stand-in) or the real model (approval + sandbox + export check required)
  export/verify  technical export and verification, incl. re-derivation of stage 2 (never semantic)
  seal           ALWAYS written (handoff B_RC_WP2_SEALED_FOR_A.json for a model run)
  sandbox-check  canary as RC-WP1, with this package's mounts (one model)
  approval/job   one approval composed from a verbatim recorded researcher instruction + A receipt
B never opens A's evaluation files; nothing here judges a reply or a plan.
"""
from __future__ import annotations

import argparse
from collections import Counter
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_agent as NA  # noqa: E402
import naa_system as NS  # noqa: E402
import rc_prepare as RP  # noqa: E402
import rc_wp1_b as W1  # noqa: E402
import supply_diagnostic_b as SD  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest, text_hash  # noqa: E402
from metacom_pm.need_aware.requirement_centric import r2a as R2  # noqa: E402
from metacom_pm.need_aware.requirement_centric.providers import NORMALISATION, SkillProvider  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import requests as Q  # noqa: E402
from metacom_pm.need_aware.runtime.ledger import Ledger  # noqa: E402

ROOT, PY, HANDOFF_DIR = W1.ROOT, W1.PY, W1.HANDOFF_DIR
SEAL_PATH = HANDOFF_DIR / 'B_RC_WP2_SEALED_FOR_A.json'
MODEL = 'Qwen35'
MODEL_ORDER = (MODEL,)
MANIFEST_PROTOCOL = 'naa-rc-wp2-manifest-v1'
PROPOSAL_PROTOCOL = 'naa-rc-wp2-proposal-v1'
APPROVAL_PROTOCOL = 'naa-rc-wp2-approval-v1'
A_RECEIPT_PROTOCOL = 'naa-a-rc-wp2-receipt-v1'
DERIVED_PROTOCOL = 'naa-rc-wp2-derived-v1'
EXPORT_PROTOCOL = 'naa-b-rc-wp2-export-v1'
SEAL_PROTOCOL = 'naa-b-rc-wp2-sealed-v1'
LOGICAL_VERSION = 'naa-rc-wp2-logical-request-v1'
FORBIDDEN = W1.FORBIDDEN
STATUSES = SD.STATUSES
# stage 1 + stage 2 are two sessions; one more load is the technical reload after a worker death
CAPS_FIXED = dict(W1.CAPS_FIXED, max_model_loads_per_model=3)
INPUT_MARGIN = 16      # chat-template tokens around the inserted block (header newline, separators)
STOP_POLICY = (
    'GlobalStop (nothing else runs): GPU wall cap with a 10 s teardown reserve, physical attempt cap, a request outside '
    'the approved static manifest or its proposal-bounded derived rows, device/storage guard. ModelStop: the GPU share, '
    'a load beyond 3 (stage 1, stage 2, one technical reload), 2 consecutive technical failures, or a failed technical '
    'smoke window (first 16 attempts: transport / decoding validity and <8 length stops; never content). RequestSkip: '
    '2 attempts per request; technical retries capped in total. A planning call without a result leaves its final '
    'request not executable (recorded). Empty outputs, length stops and unusable plans are model outputs: recorded, '
    'never retried; an unusable plan falls back to the S request by the fixed rule. No retry, stop or fallback ever '
    'depends on judged reply quality. Stage 2 runs only after stage 1 ended without a GlobalStop. A stopped run is '
    'never resumed or relaunched without a new researcher approval.')

sha, ref, jl, jdump, jsonl, now = SD.sha, SD.ref, SD.jl, SD.jdump, SD.jsonl, SD.now


# ------------------------------------------------------------------ rows
def logical_sha(freeze_sha256, core):
    return 'naarc2:' + digest(dict(version=LOGICAL_VERSION, a_freeze_sha256=freeze_sha256, row=core))


def physical_row(r, *, g_id, model_id, dec, ids, freeze_sha256, order):
    """One physical request row in the runner / SD.collect schema. `r` is a compile_static row or a derived row."""
    lid = f"{r['logical_id']}|{MODEL}"
    req = Q.physical_identity(g_id, r['messages'], ids, dec)
    cap = M.capacity(ids, dec)
    core = {k: r[k] for k in ('logical_id', 'position_id', 'arm', 'stage', 'max_new_tokens', 'messages_sha256')}
    return dict(logical_id=lid, material_position_id=lid, task_id=r['position_id'], position_id=r['position_id'],
                case_group=r['case_group'], block=r['block'], method=r['arm'], stage=r['stage'],
                arm=f"{r['arm']}:{r['stage']}", phase='Act', condition=r['arm'], diagnostic_only=False,
                task_mode='generation', persona_group=None, model_label=MODEL, model_id=model_id, g_id=g_id, decode=dec,
                max_new_tokens=dec['max_new_tokens'], messages=r['messages'], messages_sha256=r['messages_sha256'],
                input_ids=ids, input_tokens=len(ids), capacity=cap, status='ready' if cap['fits'] else 'not_executable',
                reason=None if cap['fits'] else 'input over the common cap', request_sha256=req,
                model_input_sha256=req, a_row_sha256=digest(core), logical_request_sha256=logical_sha(freeze_sha256, core),
                skill_trace=r['trace'].get('skill_trace'), evidence_ids=r['trace'].get('evidence_ids'), exec_order=order)


def derivation_plan(static_rows, contexts, count_tokens):
    """The 2 x positions derived logical rows, fixed in the proposal: parent plan, fallback S row, input bound."""
    by = {(r['position_id'], r['method'], r['stage']): r for r in static_rows}
    header = count_tokens(R2.PLAN_HEADER)
    out = []
    for pid in contexts:
        s = by[(pid, 'S', 'final')]
        for arm in R2.PLAN_ARMS:
            out.append(dict(logical_id=f'{pid}|{arm}|final|{MODEL}', position_id=pid, method=arm,
                            plan_logical_id=by[(pid, arm, 'plan')]['logical_id'], s_logical_id=s['logical_id'],
                            max_new_tokens=R2.FINAL_CAP,
                            input_tokens_bound=s['input_tokens'] + header + R2.BLOCK_CAP + INPUT_MARGIN))
    return out


def first_results(events):
    res = {}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            res.setdefault(e['request_sha256'], e)
    return res


def derive_rows(manifest, rows, contexts, events, native):
    """Stage 2 from the ledger: frozen code, no judgement. Raises on any departure from the proposal bounds."""
    spec = manifest['bindings'][MODEL]
    dec = manifest['decode_variants'][MODEL]['act']
    by = {r['logical_id']: r for r in rows}
    res = first_results(events)
    out, traces = [], []
    for i, d in enumerate(manifest['derivation']['planned']):
        parent, s = by[d['plan_logical_id']], by[d['s_logical_id']]
        ctx = contexts[d['position_id']]
        e = res.get(parent['request_sha256'])
        common = dict(logical_id=d['logical_id'].rsplit('|', 1)[0], position_id=d['position_id'], case_group=s['case_group'],
                      block=s['block'], arm=d['method'], stage='final', max_new_tokens=d['max_new_tokens'])
        if e is None:
            out.append(dict(logical_id=d['logical_id'], material_position_id=d['logical_id'], task_id=d['position_id'],
                            position_id=d['position_id'], case_group=s['case_group'], block=s['block'],
                            method=d['method'], stage='final', arm=f"{d['method']}:final", phase='Act',
                            condition=d['method'], diagnostic_only=False, model_label=MODEL, status='not_executable',
                            reason='planning call has no result', request_sha256=None, logical_request_sha256=None,
                            model_input_sha256=None, a_row_sha256=None, decode=dec, input_tokens=None,
                            exec_order=len(rows) + i, plan_logical_id=d['plan_logical_id'], fallback=None,
                            derive_trace=None))
            traces.append(dict(logical_id=d['logical_id'], status='not_executable'))
            continue
        msgs, tr = R2.derive_final(ctx, d['method'], e['text'], count_tokens=native.count,
                                   chat_count_tokens=lambda ms: len(native.chat_ids(ms)),
                                   input_cap=manifest['caps']['input_cap'], plan_finish_reason=e['finish_reason'])
        ids = native.chat_ids(msgs)
        r = dict(common, messages=msgs, messages_sha256=digest(msgs), trace=dict(skill_trace=s['skill_trace'],
                                                                                 evidence_ids=s['evidence_ids']))
        row = physical_row(r, g_id=spec['g_id'], model_id=spec['model_id'], dec=dec, ids=ids,
                           freeze_sha256=manifest['a_material']['freeze']['sha256'], order=len(rows) + i)
        if row['logical_id'] != d['logical_id']:
            raise SystemExit('derived logical id differs from the proposal')
        if tr['fallback'] and row['request_sha256'] != s['request_sha256']:
            raise SystemExit('fallback must be exactly the S request: ' + d['logical_id'])
        if len(ids) > d['input_tokens_bound']:
            row.update(status='not_executable', reason='input over the proposal bound')
        row.update(plan_logical_id=d['plan_logical_id'], plan_request_sha256=parent['request_sha256'],
                   plan_attempt=e['attempt'], fallback=tr['fallback'], derive_trace=tr)
        out.append(row)
        traces.append(dict(logical_id=d['logical_id'], request_sha256=row['request_sha256'], fallback=tr['fallback'],
                           status=row['status']))
    return out, traces


def manifest_view(manifest, rows, derived):
    """The runner's view for stage 2: the approved static rows + the derived rows, exact duplicates marked."""
    allrows = [dict(r) for r in rows] + [dict(r) for r in derived]
    for r in allrows:
        r.pop('duplicate_of', None)
    dd = Q.deduplicate(allrows)
    if any('duplicate_of' in r and r['stage'] != 'final' for r in allrows):
        raise SystemExit('only a fallback final may duplicate the S request')
    return dict(manifest, requests=allrows, counts=dict(manifest['counts'], **dd)), dd


# ------------------------------------------------------------------ rates / budget
def qwen_rates(ledger_dir, label=MODEL):
    """SD.measured_rates restricted to one model's events (the RC-WP1 ledger holds two models)."""
    ev = [e for e in SD.ledger_rows(ledger_dir)]
    sess = {e['session_id'] for e in ev if e.get('model_label') == label and e.get('session_id')}
    ev = [e for e in ev if e.get('session_id') in sess]
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT']
    ttft = lambda e: (e.get('first_token_latency_ns') or 0) / 1e9
    gen = lambda e: e['generation_ns'] / 1e9
    steady = [e for e in res[1:] if ttft(e) < 1.0 + e['input_tokens'] / 4000]
    prefill = statistics.median(e['input_tokens'] / ttft(e) for e in steady if e['input_tokens'] >= 1000 and ttft(e) > 0)
    decode = statistics.median((e['output_tokens'] - 1) / (gen(e) - ttft(e)) for e in res if e['output_tokens'] >= 20)
    slow = [ttft(e) - e['input_tokens'] / prefill for e in res[1:] if e not in steady]
    loads = [e['session_elapsed_s'] for e in ev if e['event'] == 'LOAD_OK']
    ends = [e for e in ev if e['event'] == 'MODEL_SESSION_END']
    other = sum(e['session_elapsed_s'] for e in ends) - sum(loads) - sum(gen(e) for e in res) - sum(e['teardown_s'] for e in ends)
    return dict(source=str(ledger_dir), model_label=label, calls=len(res), prefill_tok_s=round(prefill, 1),
                decode_tok_s=round(decode, 3), load_s=round(max(loads), 2), teardown_s=round(max(e['teardown_s'] for e in ends), 2),
                per_call_overhead_s=round(other / len(res), 3),
                first_call_warmup_s=round(ttft(res[0]) - res[0]['input_tokens'] / prefill, 2),
                new_length_warmup_s=round(max(slow), 2) if slow else 0.)


def budget(static_rows, planned, rates, plan_out):
    rows = ([dict(input_tokens=r['input_tokens'], max_new_tokens=r['max_new_tokens'],
                  phase='Plan' if r['stage'] == 'plan' else 'Act') for r in static_rows]
            + [dict(input_tokens=d['input_tokens_bound'], max_new_tokens=d['max_new_tokens'], phase='Act') for d in planned])
    est = RP.estimate(rows, rates, plan_output=plan_out, request_seconds=CAPS_FIXED['request_seconds'])
    stage2 = rates['load_s'] + rates['first_call_warmup_s'] + 2 * rates['new_length_warmup_s'] + CAPS_FIXED['teardown_seconds']
    est.update(stage2_session_s=round(stage2, 1), planned_gpu_s=round(est['planned_gpu_s'] + stage2, 1),
               worst_without_failure_gpu_s=round(est['worst_without_failure_gpu_s'] + stage2, 1),
               worst_gpu_s=round(est['worst_gpu_s'] + stage2, 1),
               derived_rule='derived finals counted at their proposal input bound and the full 384 output cap; a '
                            'fallback is a REUSE (0 GPU s) but is still counted here')
    return est


# ------------------------------------------------------------------ manifest
def cmd_manifest(a):
    t0 = time.monotonic()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists (one sole package; never overwritten)')
    if a.proposal == bool(a.from_proposal):
        raise SystemExit('exactly one of --proposal / --from-proposal')
    att = json.loads(Path(a.attestation).read_text())
    head = W1.git('rev-parse', 'HEAD', text=True).strip()
    if att.get('protocol') != W1.ATTEST_PROTOCOL or not W1.code_unchanged_since(att['exec_sha']) or not NS.executor_clean(ROOT)['clean']:
        raise SystemExit('manifest must be built from a clean checkout whose code equals the attested commit')
    if W1.verify_export(att['export_root'], att) != dict(ok=True, files=att['files'], tree_sha256=att['tree_sha256']):
        raise SystemExit('export tree differs from its attestation')
    freeze_p = Path(a.freeze)
    if sha(freeze_p) != a.freeze_sha256:
        raise SystemExit('A FREEZE differs from the instructed SHA')
    freeze = json.loads(freeze_p.read_text())
    if not freeze.get('evaluation_policy_sha256'):
        raise SystemExit('A FREEZE must bind its evaluation policy by hash (B never opens it)')
    rt = {Path(k).name: v for k, v in freeze['runtime_files'].items()}
    frozen_release = a.release if a.proposal else a.base_release
    if not a.proposal and not (a.base_release and a.confirmation_record):
        raise SystemExit('a run manifest needs --base-release (A-frozen) and --confirmation-record (verbatim researcher record)')
    for p in (a.positions, frozen_release, a.documents_manifest):
        if rt.get(Path(p).name) != sha(p):
            raise SystemExit('runtime file not bound by the A FREEZE: ' + str(p))
    confirmation = None if a.proposal else W1.check_confirmed_release(a.base_release, a.release, a.confirmation_record)
    docs, docs_sha = RP.load_documents(a.documents_manifest)
    release = json.loads(Path(a.release).read_text())
    provider = SkillProvider(release, expected_sha256=a.expected_release_sha256, documents=docs)
    if not provider.admitted:
        raise SystemExit('release not admitted: ' + json.dumps(provider.document_check))
    renderer = W1._ProposalRenderer(provider) if a.proposal else provider
    positions = [R2.WP2Position.parse(r) for r in jl(a.positions)]
    if len({p.position_id for p in positions}) != len(positions):
        raise SystemExit('duplicate position_id')
    b = M.bind_inventory(M.MODELS[MODEL], a.inventory)
    tok_files = W1.token_files_ok(b)
    native = M.NativeTokenizer(b)
    dec = json.loads(json.dumps(b.decode(R2.FINAL_CAP)))
    if R2.PLAN_CAP != R2.FINAL_CAP:
        raise SystemExit('one decode variant: plan and final caps are equal by design')
    chat = lambda ms: len(native.chat_ids(ms))
    logical, contexts = [], {}
    for p in positions:
        rs, ctx = R2.compile_static(p, skill_provider=renderer, count_tokens=native.count, chat_count_tokens=chat,
                                    input_cap=CAPS_FIXED['input_cap'], experiment=a.experiment, admit_statuses=a.admit,
                                    permitted_skill_sources=a.permit_skill_source)
        logical += rs
        contexts[p.position_id] = ctx
    rows = []
    for r in logical:
        ids = native.chat_ids(r['messages'])
        rows.append(physical_row(r, g_id=b.g_id, model_id=b.model_id, dec=dec, ids=ids,
                                 freeze_sha256=a.freeze_sha256, order=len(rows)))
    if any(r['status'] != 'ready' for r in rows):
        raise SystemExit('whole prompt exceeds the input cap (no truncation)')
    dedupe = Q.deduplicate(rows)
    if dedupe['exact_duplicates']:
        raise SystemExit('exact duplicate physical requests: ' + json.dumps(dedupe))
    planned = derivation_plan(rows, contexts, native.count)
    sched = R2.schedule([p.position_id for p in positions])
    if len(sched) != len(rows) + len(planned):
        raise SystemExit('compiled rows differ from the schedule')
    rates = qwen_rates(a.rates_ledger)
    plan_out = dict(Act=a.plan_final, Plan=a.plan_plan)
    est = budget(rows, planned, rates, plan_out)
    logical_total = len(rows) + len(planned)
    retries = max(4, math.ceil(0.02 * logical_total))
    cap_s = W1.ceil100(est['worst_gpu_s'])
    caps = dict(CAPS_FIXED, max_physical_calls=logical_total + retries, max_retries_total=retries,
                max_gpu_seconds=cap_s, per_model_gpu_seconds={MODEL: cap_s})
    out.mkdir(parents=True)
    shutil.copyfile(a.attestation, out / 'EXPORT_ATTESTATION.json')
    jsonl(out / 'requests.private.jsonl', rows)
    jsonl(out / 'contexts.private.jsonl', list(contexts.values()))
    exported = json.loads((Path(a.attestation).parent / 'EXPORT_FILES.json').read_text())
    code = {k: exported[k] for k in ('project/src/metacom_pm/need_aware/requirement_centric/r2a.py',
                                     'project/scripts/need_aware/rc_wp2_b.py')}
    derivation = dict(
        protocol=DERIVED_PROTOCOL, r2a_protocol=R2.PROTOCOL, code_sha256=code, planned=planned,
        contexts_file='contexts.private.jsonl', contexts_sha256=sha(out / 'contexts.private.jsonl'),
        plan_header_sha256=text_hash(R2.PLAN_HEADER), p_instruction_sha256=text_hash(R2.P_INSTRUCTION),
        sa_instruction_sha256=text_hash(R2.SA_INSTRUCTION), block_cap_tokens=R2.BLOCK_CAP, input_margin=INPUT_MARGIN,
        fallback_rule=('P: empty plan; SA: invalid binding (any structural / ID failure); either: block over '
                       f'{R2.BLOCK_CAP} native tokens or whole input over the common cap -> the final request is '
                       'exactly the S request (REUSE of the S reply, recorded with its reason)'),
        not_executable_rule='a planning call without a result leaves its final not executable (recorded, never replaced)')
    skills_used = {}
    for r in rows:
        t = r['skill_trace']
        if t:
            skills_used[f"{t['skill_id']}@{t['version']}"] = dict(content_sha256=t['content_sha256'], status=t['skill_status'],
                                                                  rendered_sha256=t['rendered_sha256'],
                                                                  missing_before_runtime=t.get('missing_before_runtime', []))
    counts = dict(positions=len(positions), static_calls=len(rows), derived_calls=len(planned),
                  logical_total=logical_total, by_arm=dict(Counter(r['arm'] for r in rows)),
                  joint_positions=sum(p.block == 'joint' for p in positions),
                  personal_positions=sum(p.block == 'personal' for p in positions), **dedupe)
    m = dict(protocol=PROPOSAL_PROTOCOL if a.proposal else MANIFEST_PROTOCOL, authorized=False, research_qualified=False,
             executable=not a.proposal, utc=now(),
             scope=('RC-WP2 same-evidence mechanism comparison: S (direct supply) / P (generic planning) / SA (R2A '
                    'action-dependency binding) on Qwen35 only; same records, skill block and common v2 template; one '
                    'extra planning call each for P and SA; no Writer / Controller / state / training'),
             experiment=a.experiment, admit_statuses=sorted(a.admit), permitted_skill_sources=sorted(a.permit_skill_source),
             a_material=dict(freeze=dict(path=str(freeze_p.resolve()), sha256=a.freeze_sha256),
                             positions=dict(path=str(Path(a.positions).resolve()), sha256=sha(a.positions)),
                             evaluation_policy_sha256=freeze['evaluation_policy_sha256'], evaluation_files_opened_by_B=False),
             skills=dict(release=dict(path=str(Path(a.release).resolve()), sha256=sha(a.release),
                                      canonical_sha256=provider.release_sha256, protocol=provider.protocol),
                         documents_manifest=dict(path=str(Path(a.documents_manifest).resolve()), sha256=docs_sha),
                         normalisation=NORMALISATION, document_check=provider.document_check,
                         delivered_statuses=sorted({r['skill_trace']['skill_status'] for r in rows if r['skill_trace']}),
                         skills=skills_used),
             confirmation=confirmation, executor_checkout_head=att['exec_sha'], built_at_head=head,
             export=dict(attestation=ref(out / 'EXPORT_ATTESTATION.json'), export_root=att['export_root'],
                         files=att['files'], tree_sha256=att['tree_sha256']),
             model_order=list(MODEL_ORDER),
             bindings={MODEL: {**json.loads(json.dumps(b.__dict__)), 'g_id': b.g_id, 'decode': dec}},
             decode_variants={MODEL: dict(act=dec)}, checkpoints={MODEL: NA.checkpoint_headers(b)},
             tokenizer_files_sha256={MODEL: tok_files}, runtime=NS.runtime_identity(), caps=caps, stop_policy=STOP_POLICY,
             counts=counts, derivation=derivation,
             order_rule=('stage 1 by position: S final, P plan, SA plan; stage 2 by position: P final, SA final. Inputs of '
                         'stage 1 are frozen here; stage-2 inputs are fixed by the frozen code from the recorded plans.'),
             requests_file='requests.private.jsonl', requests_sha256=sha(out / 'requests.private.jsonl'),
             requests=[{k: r[k] for k in ('logical_id', 'request_sha256', 'model_label', 'arm', 'position_id',
                                          'input_tokens')} for r in rows],
             budget=dict(est, cap_rule='GPU cap = strict worst case incl. stage-2 session, one reload and one technical '
                                       'retry, rounded up to 100 s'),
             forbidden_roots=list(FORBIDDEN),
             wire='worker receives only request_sha256, g_id, messages, input_ids, decode', cpu_seconds=None)
    if a.from_proposal:
        m['proposal'] = match_proposal(a.from_proposal, m, rows)
    m['scope_sha256'] = digest({k: m[k] for k in ('requests_sha256', 'model_order', 'caps', 'decode_variants', 'derivation')})
    m['cpu_seconds'] = round(time.monotonic() - t0, 2)
    jdump(out / 'MANIFEST.json', m, 0o444)
    summary = dict(manifest_file_sha256=sha(out / 'MANIFEST.json'), manifest_canonical_sha256=digest(m),
                   requests_sha256=m['requests_sha256'], contexts_sha256=derivation['contexts_sha256'],
                   executor_checkout_head=head, export_tree_sha256=att['tree_sha256'], counts=counts, budget=m['budget'],
                   caps=caps, cpu_seconds=m['cpu_seconds'])
    if a.proposal:
        summary['a_receipt_binds'] = dict(
            protocol=A_RECEIPT_PROTOCOL, side='A', accepted=True, gpu_authorized=False, execution_head=att['exec_sha'],
            export_tree_sha256=att['tree_sha256'], proposal_manifest_file_sha256=summary['manifest_file_sha256'],
            proposal_requests_sha256=m['requests_sha256'], proposal_contexts_sha256=derivation['contexts_sha256'],
            a_freeze_sha256=a.freeze_sha256, frozen_release_file_sha256=sha(a.release),
            evaluation_policy_sha256=freeze['evaluation_policy_sha256'])
        summary.update(executable=False, skills=skills_used,
                       note='NON-EXECUTABLE PROPOSAL: run/approval/job refuse it; after genuine confirmation the run '
                            'manifest must reproduce every static identity and the derivation plan exactly')
        W1.write_skill_texts(out, rows)
        write_prompt_texts(out)
    jdump(out / 'MANIFEST_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('manifest_file_sha256', 'requests_sha256', 'counts')}, indent=1))
    print(json.dumps({k: m['budget'][k] for k in ('planned_gpu_s', 'worst_gpu_s')}, indent=1))


def write_prompt_texts(out):
    d = out / 'method_texts'; d.mkdir()
    for name, text in (('PLAN_HEADER', R2.PLAN_HEADER), ('P_INSTRUCTION', R2.P_INSTRUCTION),
                       ('SA_INSTRUCTION', R2.SA_INSTRUCTION)):
        (d / f'{name}.txt').write_text(text + '\n')


PROPOSAL_MATCH = ('logical_id', 'request_sha256', 'input_tokens', 'model_label', 'arm', 'max_new_tokens')


def match_proposal(proposal_dir, m, rows):
    pm = json.loads((Path(proposal_dir) / 'MANIFEST.json').read_text())
    if pm.get('protocol') != PROPOSAL_PROTOCOL or sha(Path(proposal_dir) / pm['requests_file']) != pm['requests_sha256']:
        raise SystemExit('not an intact RC-WP2 proposal')
    prows = jl(Path(proposal_dir) / pm['requests_file'])
    bad = [k for k in ('executor_checkout_head', 'experiment', 'admit_statuses', 'permitted_skill_sources', 'caps',
                       'decode_variants', 'model_order', 'derivation') if pm[k] != m[k]]
    if pm['export']['tree_sha256'] != m['export']['tree_sha256']:
        bad.append('export tree')
    if pm['a_material']['positions']['sha256'] != m['a_material']['positions']['sha256']:
        bad.append('A positions')
    if pm['skills']['documents_manifest']['sha256'] != m['skills']['documents_manifest']['sha256']:
        bad.append('documents manifest')
    if pm['a_material']['evaluation_policy_sha256'] != m['a_material']['evaluation_policy_sha256']:
        bad.append('evaluation policy hash')
    for key, s in m['skills']['skills'].items():
        ps = pm['skills']['skills'].get(key)
        if not ps or ps['content_sha256'] != s['content_sha256'] or ps['rendered_sha256'] != s['rendered_sha256']:
            bad.append('skill content ' + key)
    if set(pm['skills']['skills']) != set(m['skills']['skills']):
        bad.append('skill set')
    pick = lambda rs: [{k: r[k] for k in PROPOSAL_MATCH} for r in rs]
    if pick(prows) != pick(rows):
        bad.append('request identities / order / token counts')
    if bad:
        raise SystemExit('run manifest differs from the proposal the researcher saw: ' + json.dumps(bad))
    return dict(path=str((Path(proposal_dir) / 'MANIFEST.json').resolve()), sha256=sha(Path(proposal_dir) / 'MANIFEST.json'),
                canonical_sha256=digest(pm), requests_sha256=pm['requests_sha256'], matched=list(PROPOSAL_MATCH) + ['derivation'])


def load_manifest(d, *, allow_proposal=False):
    d = Path(d)
    m = json.loads((d / 'MANIFEST.json').read_text())
    ok = {MANIFEST_PROTOCOL, PROPOSAL_PROTOCOL} if allow_proposal else {MANIFEST_PROTOCOL}
    if m.get('protocol') not in ok or m.get('authorized') is not False:
        raise SystemExit('not an executable RC-WP2 manifest (a proposal never runs; a manifest is never an authorization)')
    if sha(d / m['requests_file']) != m['requests_sha256']:
        raise SystemExit('requests file differs from manifest')
    if sha(d / m['derivation']['contexts_file']) != m['derivation']['contexts_sha256']:
        raise SystemExit('contexts file differs from manifest')
    return m


def load_full(d):
    m = load_manifest(d)
    contexts = {c['position_id']: c for c in jl(Path(d) / m['derivation']['contexts_file'])}
    return m, jl(Path(d) / m['requests_file']), contexts


def model_view(manifest):
    return dict(manifest, decode=dict(manifest['decode_variants'][MODEL]))


def tokenizer_in_package(manifest):
    """Native tokenizer from the model directory named by the manifest binding; its files re-hashed first."""
    spec = manifest['bindings'][MODEL]
    for n, h in manifest['tokenizer_files_sha256'][MODEL].items():
        if sha(Path(spec['path']) / n) != h:
            raise SystemExit('tokenizer file differs from the manifest: ' + n)
    return M.NativeTokenizer(SimpleNamespace(**spec))


# ------------------------------------------------------------------ run
SA_PLUMBING = json.dumps(dict(requests=[{'id': 'R1', 'need': 'plumbing', 'for': 'the user', 'must': True}],
                              facts=[dict(id='F1', src='Q', about='the user', status='stated', fact='plumbing')],
                              actions=[dict(id='A1', serves='R1', do='plumbing', needs=['F1'])], mode='direct_help'))


def plumbing_factory(manifest, rows, *, fail=(), sa_valid_every=2):
    """CPU stand-in. Like the real worker, an injected failure ends the process (the runner's reload path is real).
    SA plan requests alternately return a structurally valid synthetic binding and the plain plumbing text, so both
    the bound path and the fallback path of stage 2 are exercised."""
    from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes
    from metacom_pm.rl1v3.generator.limited_run import AdmissionError
    spec = manifest['bindings'][MODEL]
    sa_plans = [r['request_sha256'] for r in rows if r['method'] == 'SA' and r['stage'] == 'plan']
    valid = set(sa_plans[::sa_valid_every])

    class Dying(PlumbingBackend):
        def __init__(self):
            super().__init__(spec, decodes=declared_decodes(model_view(manifest)))
            self.p = SD._Proc()

        def generate(self, request, seconds):
            if request['request_sha256'] in fail and request['request_sha256'] not in Dying.seen:
                Dying.seen.add(request['request_sha256']); self.dead = True; self.p.rc = 1
                raise AdmissionError('worker error: injected plumbing failure')
            out = super().generate(request, seconds)
            if request['request_sha256'] in valid:
                out['text'] = SA_PLUMBING
            return out
    Dying.seen = set()
    return Dying


def run_two_stages(manifest, rows, contexts, approval, ledger, factory, native, run_root, *, guard=lambda: None,
                   result_kind='model'):
    from metacom_pm.need_aware.runtime import runner
    full = dict(manifest, requests=rows)
    s1 = runner.run(full, approval, ledger, factory, result_kind=result_kind, guard=guard)
    ledger.add('STAGE_END', stage=1, status=s1['status'], global_stop=s1['global_stop'])
    if s1['global_stop']:
        ledger.add('STAGE_SKIPPED', stage=2, reason='stage 1 ended with a GlobalStop')
        return dict(stage1=s1, stage2=None)
    derived, traces = derive_rows(manifest, rows, contexts, ledger.events, native)
    d = Path(run_root) / 'derived'
    d.mkdir(parents=True, exist_ok=False)
    jsonl(d / 'DERIVED.private.jsonl', derived)
    view, dd = manifest_view(manifest, rows, derived)
    ledger.add('DERIVED', protocol=DERIVED_PROTOCOL, rows=len(derived), derived_sha256=sha(d / 'DERIVED.private.jsonl'),
               fallbacks=dict(Counter(t.get('fallback') for t in traces if t.get('fallback'))),
               not_executable=sum(t['status'] != 'ready' for t in traces), physical_unique=dd['physical_unique'],
               exact_duplicates=dd['exact_duplicates'])
    s2 = runner.run(view, approval, ledger, factory, result_kind=result_kind, guard=guard)
    ledger.add('STAGE_END', stage=2, status=s2['status'], global_stop=s2['global_stop'])
    return dict(stage1=s1, stage2=s2)


def cmd_run(a):
    manifest, rows, contexts = load_full(a.manifest_dir)
    msha = digest(manifest)
    run_root = Path(a.run_root).resolve()
    sb = W1.sandbox_state()
    native = tokenizer_in_package(manifest)
    if a.plumbing:
        by = {r['logical_id']: r['request_sha256'] for r in rows}
        fail = {by[x] for x in a.inject_failure or ()}
        approval = dict(models=list(MODEL_ORDER), max_physical_calls=manifest['caps']['max_physical_calls'],
                        max_gpu_seconds=manifest['caps']['max_gpu_seconds'], _sha256='plumbing-no-approval')
        ledger = Ledger(run_root / 'plumbing', manifest_sha256=msha)
        ledger.add('SANDBOX_STATE', **sb)
        cls = plumbing_factory(manifest, rows, fail=fail)
        summary = run_two_stages(manifest, rows, contexts, approval, ledger, lambda label, **kw: cls(), native,
                                 run_root / 'plumbing', result_kind='plumbing')
        print(json.dumps({k: v and v['status'] for k, v in summary.items()}, indent=1)); return 0
    from metacom_pm.need_aware.runtime.authorization import refuse_without
    from metacom_pm.need_aware.runtime.backend import NAAHFBackend, safe_device_guard, safe_storage_guard
    approval = refuse_without(a.approval)
    if not sb['passed']:
        raise SystemExit('refused: model run must execute inside the export-only sandbox: ' + json.dumps(sb))
    export_root = Path(manifest['export']['export_root'])
    import metacom_pm
    if not Path(metacom_pm.__file__).resolve().is_relative_to(export_root):
        raise SystemExit('refused: code imported from outside the attested export tree')
    admit(manifest, approval, export_root)
    approval['_sha256'] = digest(approval)
    safe_storage_guard(run_root)
    with open(NS.LOCK, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        safe_device_guard(initial=True)
        ledger = Ledger(run_root / 'model', manifest_sha256=msha)
        t0 = time.monotonic()
        files = NA.verify_model_bytes(manifest['bindings'][MODEL], t0 + 1800)
        ledger.add('MODEL_BYTES_VERIFIED', model_label=MODEL, files=files, cpu_seconds=time.monotonic() - t0)
        ledger.add('ADMISSION', sandbox=sb, executor_head=approval['executor_checkout_head'],
                   export_tree_sha256=manifest['export']['tree_sha256'], runtime_sha256=approval['runtime_sha256'],
                   requests_sha256=manifest['requests_sha256'], approval_sha256=approval['_sha256'],
                   code_root=str(Path(metacom_pm.__file__).resolve().parent))

        def factory(label, *, deadline, guard_bound_s):
            return NAAHFBackend(export_root, manifest['bindings'][label], model_view(manifest),
                                run_root / 'worker' / f'{label}-{int(time.time())}', deadline, guard_bound_s=guard_bound_s)
        summary = run_two_stages(manifest, rows, contexts, approval, ledger, factory, native, run_root / 'model',
                                 guard=lambda: safe_storage_guard(run_root))
    print(json.dumps({k: v and v['status'] for k, v in summary.items()}, indent=1))
    return 0


def admit(manifest, approval, export_root):
    from metacom_pm.rl1v3.generator.limited_run import require
    from metacom_pm.need_aware.runtime.authorization import runtime_identity
    require(approval.get('protocol') == APPROVAL_PROTOCOL, 'approval protocol (older approvals cannot transfer)')
    require(approval.get('authorized') is True, 'no explicit authorization')
    require(approval.get('manifest_sha256') == digest(manifest), 'approval bound to a different manifest')
    require(approval.get('requests_sha256') == manifest['requests_sha256'], 'approval bound to a different request list')
    require(approval.get('derivation_sha256') == digest(manifest['derivation']), 'approval bound to a different derivation')
    require(approval.get('a_freeze_sha256') == manifest['a_material']['freeze']['sha256'], 'A material identity')
    require(approval.get('release_sha256') == manifest['skills']['release']['canonical_sha256'], 'skill release identity')
    caps = manifest['caps']
    for k in ('max_physical_calls', 'max_gpu_seconds', 'max_retries_total'):
        require(isinstance(approval.get(k), (int, float)) and 0 <= approval[k] <= caps[k], 'approved ' + k)
    pm = approval.get('per_model_gpu_seconds')
    require(isinstance(pm, dict) and set(pm) == {MODEL} and 0 < pm[MODEL] <= caps['per_model_gpu_seconds'][MODEL],
            'approved per-model GPU seconds')
    require(bool(manifest.get('proposal')) and approval.get('proposal_sha256') == manifest['proposal']['sha256'],
            'approval names the proposal the researcher saw')
    require(approval.get('models') == list(MODEL_ORDER), 'approved model labels')
    require(approval.get('g_ids') == {MODEL: manifest['bindings'][MODEL]['g_id']}, 'approved model identities')
    require(bool(approval.get('researcher')) and bool(approval.get('decision_evidence')), 'researcher evidence missing')
    v = W1.verify_export(export_root, manifest['export'])
    require(v['ok'] and approval.get('export_tree_sha256') == manifest['export']['tree_sha256']
            and approval.get('executor_checkout_head') == manifest['executor_checkout_head'], 'export tree identity')
    require(approval.get('runtime_sha256') == digest(manifest['runtime']) == digest(runtime_identity()),
            'runtime/dependency identity')
    return approval


# ------------------------------------------------------------------ export / verify
def load_derived(run_root, kind, ledger):
    p = Path(run_root) / kind / 'derived' / 'DERIVED.private.jsonl'
    ev = next((e for e in ledger.events if e['event'] == 'DERIVED'), None) if ledger else None
    if not p.is_file() or ev is None:
        return [], None
    if sha(p) != ev['derived_sha256']:
        raise SystemExit('derived rows differ from the ledger record')
    return jl(p), p


def all_rows(manifest, rows, derived):
    return manifest_view(manifest, rows, derived)[0]['requests'] if derived else [dict(r) for r in rows]


def cmd_export(a):
    manifest, rows, contexts = load_full(a.manifest_dir)
    kind = 'plumbing' if a.plumbing else 'model'
    run_root = Path(a.run_root).resolve()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('export dir exists')
    led_dir = run_root / kind
    ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
    events = ledger.events if ledger else []
    derived, dpath = load_derived(run_root, kind, ledger)
    every = all_rows(manifest, rows, derived)
    planned_ids = [r['logical_id'] for r in rows] + [d['logical_id'] for d in manifest['derivation']['planned']]
    have = {r['logical_id'] for r in every}
    for d in manifest['derivation']['planned']:          # stage 2 never derived (stage-1 GlobalStop / interrupted)
        if d['logical_id'] not in have:
            every.append(dict(logical_id=d['logical_id'], material_position_id=d['logical_id'], position_id=d['position_id'],
                              method=d['method'], stage='final', arm=f"{d['method']}:final", diagnostic_only=False,
                              exec_order=len(every), model_input_sha256=None, logical_request_sha256=None,
                              a_row_sha256=None, request_sha256=None, decode=manifest['decode_variants'][MODEL]['act'],
                              input_tokens=None, status='not_executable', reason='stage 2 not derived',
                              plan_logical_id=d['plan_logical_id'], fallback=None, derive_trace=None, model_label=MODEL,
                              block=None, case_group=None))
    first = next((e for e in events if e['event'] == 'RUN_START'), None)
    run_id = f'naa-rc-wp2-{kind}:' + (digest([first['event_sha256']])[:24] if first else 'not-started')
    ready = [r for r in every if r['status'] == 'ready']
    got = {o['material_position_id']: o for o in SD.collect(ready, events, result_kind=kind, run_id=run_id)}
    by = {r['logical_id']: r for r in every}
    rows_out = []
    for lid in planned_ids:
        r = by[lid]
        o = got.get(lid) or dict(material_position_id=lid, position_id=r['position_id'], arm=r['arm'], status='not_executed',
                                 output='', output_sha256=None, finish_reason=None, length_stop=False, attempts=[],
                                 input_tokens=r.get('input_tokens'), output_tokens=None, result_kind=kind, run_id=run_id,
                                 model_input_sha256=r.get('model_input_sha256'), request_sha256=r.get('logical_request_sha256'))
        o.update(logical_id=lid, model_label=MODEL, method=r['method'], stage=r['stage'], block=r.get('block'),
                 case_group=r.get('case_group'), technical_reason=r.get('reason'),
                 reused_from=r.get('duplicate_of'), independent_observation='duplicate_of' not in r,
                 plan_logical_id=r.get('plan_logical_id'), fallback=r.get('fallback'),
                 binding=(r.get('derive_trace') or {}).get('binding'), parse_notes=(r.get('derive_trace') or {}).get('parse_notes'),
                 block_tokens=(r.get('derive_trace') or {}).get('block_tokens'),
                 skill_status=(r.get('skill_trace') or {}).get('skill_status'))
        if r['status'] != 'ready':
            o['status'] = 'not_executed'
        rows_out.append(o)
    out.mkdir(parents=True)
    jsonl(out / 'outputs.private.jsonl', rows_out)
    if dpath:
        shutil.copyfile(dpath, out / 'DERIVED.private.jsonl')
    seg_dir = out / 'ledger'; seg_dir.mkdir()
    segs = sorted(led_dir.glob('LEDGER.*.jsonl')) if ledger else []
    for f in segs:
        shutil.copyfile(f, seg_dir / f.name)
    jdump(seg_dir / 'LEDGER_INDEX.json', dict(segments=[ref(seg_dir / f.name) for f in segs], events=len(events)))
    receipt = resource_receipt(manifest, every, ledger, events) if ledger else dict(
        protocol='naa-b-rc-wp2-resource-receipt-v1', actual=dict(physical_attempts=0, technical_retries=0, model_loads=0,
                                                                 gpu_wall_s=0.), all_within_caps=True, note='run never started')
    jdump(out / 'RESOURCE_RECEIPT.json', receipt)
    status = SD.run_status(events, rows_out)
    count = lambda rs: dict(Counter(r['status'] for r in rs))
    stage = lambda st: [r for r in rows_out if r['stage'] == st]
    summary = dict(
        protocol=EXPORT_PROTOCOL, result_kind=kind, run_id=run_id, final=True, run_status=status, utc=now(),
        execution_head=manifest['executor_checkout_head'], export_tree_sha256=manifest['export']['tree_sha256'],
        manifest=dict(path=str((Path(a.manifest_dir) / 'MANIFEST.json').resolve()),
                      sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(manifest)),
        bundle=dict(sha256=manifest['requests_sha256'], contexts_sha256=manifest['derivation']['contexts_sha256']),
        a_freeze_sha256=manifest['a_material']['freeze']['sha256'],
        release_sha256=manifest['skills']['release']['canonical_sha256'],
        planned=dict(total=len(rows_out), static=len(rows), derived=len(manifest['derivation']['planned'])),
        status_counts=dict(all=count(rows_out), plan=count(stage('plan')), final=count(stage('final'))),
        by_arm={f"{r['method']}:{r['stage']}": None for r in rows_out},
        fallbacks=dict(Counter(r['fallback'] for r in rows_out if r.get('fallback'))),
        reused_finals=sum(bool(r['reused_from']) for r in rows_out),
        length_stops=sum(r['length_stop'] for r in rows_out),
        stops=[dict(event=e['event'], reason=e.get('reason'), scope=e.get('scope'), model_label=e.get('model_label'))
               for e in events if e['event'] in ('MODEL_STOP', 'GLOBAL_STOP', 'SMOKE_FAILED', 'STAGE_SKIPPED')],
        files=dict(outputs=ref(out / 'outputs.private.jsonl'), resource_receipt=ref(out / 'RESOURCE_RECEIPT.json'),
                   ledger=ref(seg_dir / 'LEDGER_INDEX.json'),
                   derived=ref(out / 'DERIVED.private.jsonl') if dpath else None),
        scope=('technical export of the one B run; plans and replies are model text for A to score under its frozen '
               'evaluation; statuses, fallbacks and host adjustments are technical/structural records only'))
    summary['by_arm'] = {k: count([r for r in rows_out if f"{r['method']}:{r['stage']}" == k]) for k in summary['by_arm']}
    jdump(out / 'EXPORT_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('run_id', 'run_status', 'status_counts', 'fallbacks')}, indent=1))
    return 0


def resource_receipt(manifest, every, ledger, events):
    r = SD.resource_receipt(dict(manifest, requests=[x for x in every if x.get('request_sha256')]), ledger, events)
    r['within_caps']['model_loads'] = all(n <= manifest['caps']['max_model_loads_per_model'] for n in ledger.model_loads().values())
    r['all_within_caps'] = all(r['within_caps'].values())
    r.update(protocol='naa-b-rc-wp2-resource-receipt-v1',
             scope='this physical run only: GPU wall = occupied-device session time of both stages incl. loads, warm-up, '
                   'generation, failures and teardown; REUSE finals cost 0 new GPU s')
    r['cpu']['b1_supply'] = 'no retrieval in RC-WP2: A froze the selected records; prompt compilation is host CPU'
    return r


def cmd_verify(a):
    from metacom_pm.need_aware.runtime.runner import validate_output
    manifest, rows, contexts = load_full(a.manifest_dir)
    kind = 'plumbing' if a.plumbing else 'model'
    exp = Path(a.export)
    summ = json.loads((exp / 'EXPORT_SUMMARY.json').read_text())
    out_rows = jl(exp / 'outputs.private.jsonl')
    led_dir = Path(a.run_root) / kind
    checks, notes = {}, []
    try:
        ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
        events = ledger.events if ledger else []
        checks['ledger_chain_and_manifest_binding'] = True
    except Exception as exc:
        ledger, events = None, []
        checks['ledger_chain_and_manifest_binding'] = False; notes.append('ledger: ' + str(exc)[:300])
    checks['ledger_byte_copy'] = all((exp / 'ledger' / f.name).is_file() and sha(exp / 'ledger' / f.name) == sha(f)
                                     for f in sorted(led_dir.glob('LEDGER.*.jsonl'))) if ledger else True
    checks['manifest_identity'] = (summ['manifest']['sha256'] == sha(Path(a.manifest_dir) / 'MANIFEST.json')
                                   and summ['manifest']['canonical_sha256'] == digest(manifest)
                                   and summ['bundle']['sha256'] == manifest['requests_sha256'])
    # ---- stage 2 re-derived from the ledger by the same frozen code: byte-identical rows
    derived, dpath = load_derived(Path(a.run_root), kind, ledger) if ledger else ([], None)
    if derived:
        native = tokenizer_in_package(manifest)
        cut = next(i for i, e in enumerate(events) if e['event'] == 'DERIVED')
        again, _ = derive_rows(manifest, rows, contexts, events[:cut], native)
        key = lambda rs: [{k: r.get(k) for k in ('logical_id', 'status', 'request_sha256', 'messages_sha256', 'input_tokens',
                                                 'fallback', 'plan_request_sha256')} for r in rs]
        checks['stage2_rederived_identically'] = key(again) == key(derived)
        checks['derived_within_proposal_bounds'] = all(
            d['logical_id'] == x['logical_id'] and (x['status'] != 'ready' or x['input_tokens'] <= d['input_tokens_bound'])
            for d, x in zip(manifest['derivation']['planned'], derived)) and len(derived) == len(manifest['derivation']['planned'])
        first_res = {}
        for i, e in enumerate(events):
            if e['event'] == 'ATTEMPT_RESULT':
                first_res.setdefault(e['request_sha256'], i)
        d_reqs = {x['request_sha256'] for x in derived if x['status'] == 'ready'} - {r['request_sha256'] for r in rows}
        checks['no_stage2_call_before_derivation'] = all(
            i > cut for i, e in enumerate(events) if e['event'] == 'ATTEMPT_START' and e['request_sha256'] in d_reqs)
        checks['plans_complete_before_derivation'] = all(first_res.get(x['plan_request_sha256'], 10**9) < cut
                                                         for x in derived if x.get('plan_request_sha256'))
    every = all_rows(manifest, rows, derived)
    planned = sorted([r['logical_id'] for r in rows] + [d['logical_id'] for d in manifest['derivation']['planned']])
    checks['every_planned_request_exactly_once'] = sorted(r['logical_id'] for r in out_rows) == planned
    checks['technical_statuses_only'] = all(r['status'] in STATUSES for r in out_rows)
    allowed = {r['request_sha256'] for r in every if r.get('request_sha256') and r['status'] == 'ready'}
    checks['only_manifest_or_derived_requests_sent'] = all(
        e['request_sha256'] in allowed for e in events if e['event'] == 'ATTEMPT_START')
    by_req = {r['request_sha256']: r for r in every if r.get('request_sha256')}
    by_lid = {r['logical_id']: r for r in every}
    returned = {(e['request_sha256'], e['attempt']): e for e in events if e['event'] == 'ATTEMPT_RETURNED'}
    results = first_results(events)
    ident = True
    for r in out_rows:
        src = by_lid.get(r['logical_id'])
        if src is None or src['status'] != 'ready':
            ident &= r['status'] == 'not_executed' and r['output'] == ''
            continue
        res = results.get(src['request_sha256'])
        ident &= r['model_input_sha256'] == src['request_sha256'] and r['request_sha256'] == src['logical_request_sha256']
        ident &= (r['status'] == 'completed') == bool(res)
        ident &= (r['reused_from'] or None) == src.get('duplicate_of')
        if res:
            ret = returned[(src['request_sha256'], res['attempt'])]['output']
            try:
                fin = validate_output(by_req[src['request_sha256']], ret)
            except Exception as exc:
                fin = None; notes.append(r['logical_id'] + ': ' + str(exc))
            ident &= (fin == r['finish_reason'] and r['output'] == res['text'] == ret['text']
                      and r['output_sha256'] == text_hash(r['output'])
                      and r['output_tokens'] == len(ret['token_ids']) <= src['decode']['max_new_tokens'] == R2.FINAL_CAP)
        else:
            ident &= r['output'] == '' and r['output_sha256'] is None
    checks['output_identity_finish_reason_and_cap'] = bool(ident)
    fails = [e for e in events if e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID')]
    kept = sum(1 for r in out_rows if not r['reused_from'] for x in r['attempts']
               if x['end_event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID'))
    checks['all_failures_retained'] = kept == len(fails)
    receipt = json.loads((exp / 'RESOURCE_RECEIPT.json').read_text())
    if ledger:
        checks['cost_recorded_equals_ledger'] = resource_receipt(manifest, every, ledger, events)['actual'] == receipt['actual']
    checks['caps_respected'] = bool(receipt.get('all_within_caps'))
    run_start = next((e for e in events if e['event'] == 'RUN_START'), None)
    checks['inputs_frozen_before_run'] = run_start is None or manifest['utc'] < run_start['utc']
    counts = Counter(r['status'] for r in out_rows)
    res = dict(protocol='naa-b-rc-wp2-verify-v1', utc=now(), result_kind=summ['result_kind'], run_id=summ['run_id'],
               export_summary=ref(exp / 'EXPORT_SUMMARY.json'), checks=checks, passed=all(checks.values()), notes=notes,
               completion=dict(planned=len(planned), **{k: counts[k] for k in STATUSES}, run_status=summ['run_status']),
               scope='technical acceptance only; a completed row is a returned model output, never a semantic success')
    jdump(Path(a.out), res)
    print(json.dumps({k: res[k] for k in ('passed', 'completion')}, indent=1))
    if not res['passed']:
        print(json.dumps({k: v for k, v in checks.items() if not v}))
    return 0 if res['passed'] else 1


# ------------------------------------------------------------------ seal (ALWAYS written), sandbox, approval, job
def cmd_seal(a):
    out = Path(a.out)
    if a.plumbing and out.resolve() == SEAL_PATH.resolve():
        raise SystemExit('a plumbing seal never goes to the A handoff path')
    codes = {k: (None if v in (None, '') else int(v)) for k, v in (('runner', a.runner_rc), ('export', a.export_rc),
                                                                   ('verify', a.verify_rc))}
    notes, ev = [], dict(protocol=SEAL_PROTOCOL, utc=now(), result_kind='plumbing' if a.plumbing else 'model', run_id=None,
                         final=False, run_status='failed_no_export', execution_head=None, manifest=None, bundle=None,
                         a_freeze_sha256=None, export_summary=None, ledger=None, resource_receipt=None)
    try:
        m = load_manifest(a.manifest_dir)
        ev.update(execution_head=m['executor_checkout_head'], export_tree_sha256=m['export']['tree_sha256'],
                  manifest=dict(sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(m)),
                  bundle=dict(sha256=m['requests_sha256'], contexts_sha256=m['derivation']['contexts_sha256']),
                  a_freeze_sha256=m['a_material']['freeze']['sha256'])
    except Exception as exc:
        notes.append('manifest: ' + type(exc).__name__ + ': ' + str(exc)[:300])
    es = Path(a.export) / 'EXPORT_SUMMARY.json'
    if es.is_file():
        head = json.loads(es.read_text())
        final = codes.get('export') == 0
        ev.update(run_id=head['run_id'], final=final, run_status=head['run_status'] if final else 'failed_export_incomplete',
                  export_summary=ref(es), ledger=head['files']['ledger'], resource_receipt=head['files']['resource_receipt'],
                  status_counts=head['status_counts'], fallbacks=head['fallbacks'], stops=head['stops'])
    if a.verify and Path(a.verify).is_file():
        ev['b_technical_verify'] = dict(ref(a.verify), passed=json.loads(Path(a.verify).read_text()).get('passed'))
    ev.update(exit_codes=codes, run_root=str(Path(a.run_root).resolve()), approval=ref(a.approval) if a.approval else None,
              observer_notes=notes, a_action="score the rows under A's frozen evaluation; B read no evaluation file or gold")
    jdump(out, ev)
    print(json.dumps({k: ev[k] for k in ('final', 'run_status', 'run_id')}, indent=1))
    return 0


def run_argv(manifest, manifest_dir, run_root, extra_ro=()):
    return W1.rc_bwrap_argv(export_root=manifest['export']['export_root'], manifest_dir=manifest_dir, run_root=run_root,
                            model_paths=[M.MODELS[MODEL].path], extra_ro=extra_ro)


def cmd_sandbox_check(a):
    m = load_manifest(a.manifest_dir, allow_proposal=True)
    run_root = Path(a.run_root)
    canary = Path(a.canary_dir) / 'CANARY_SHOULD_NOT_BE_READABLE.txt'
    canary.parent.mkdir(parents=True, exist_ok=True)
    token = hashlib.sha256(os.urandom(16)).hexdigest(); canary.write_text(token)
    gc = W1.git_common_dir()
    targets = [str(canary), *[p + '/x' for p in FORBIDDEN], str(gc / 'objects'), str(gc / 'HEAD'), str(ROOT / '.git'),
               str(ROOT / 'project/data'), str(ROOT / 'project/src/metacom_pm/__init__.py'),
               m['a_material']['freeze']['path'], m['a_material']['positions']['path'], m['skills']['release']['path'],
               m['skills']['documents_manifest']['path'], *[str(Path(p)) for p in a.also_forbid or ()]]
    argv = run_argv(m, a.manifest_dir, run_root)
    env = W1.rc_env(run_root, m['export']['export_root'], gc)
    for d in ('tmp', 'home', 'cache'):
        (run_root / d).mkdir(parents=True, exist_ok=True)
    cmd = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []),
           '--chdir', m['export']['export_root'] + '/project', '--', PY, '-c', W1.PROBE, json.dumps(targets),
           str(Path(a.manifest_dir).resolve()), json.dumps([M.MODELS[MODEL].path]), m['export']['export_root'],
           m['export']['attestation']['path']]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    got = json.loads(p.stdout) if p.returncode == 0 else dict(error=p.stderr[-2000:])
    res, g = got.get('res', {}), got.get('guards', {})
    outside = canary.read_text() == token
    canary.unlink()
    export_root = Path(m['export']['export_root']).resolve()
    passed = bool(p.returncode == 0 and outside and all(v != 'READABLE' for k, v in res.items() if k.startswith('/'))
                  and res.get('manifest_readable') and all(res.get('models_readable') or [False])
                  and (g.get('export') or {}).get('ok') and (g.get('sandbox') or {}).get('passed')
                  and Path(g.get('code', '/')).resolve().is_relative_to(export_root))
    out = dict(protocol='naa-rc-sandbox-canary-v1', package='RC-WP2', utc=now(), passed=passed,
               canary_readable_outside=outside, inside=res, inside_guards=g, argv_sha256=digest(argv), argv=argv,
               git_common_dir=str(gc),
               scope='filesystem namespace (bubblewrap, same uid): only the export tree, manifest, the one model, '
                     'interpreter and run root exist; no checkout, no git objects, no A private root; no network')
    jdump(Path(a.out), out)
    print(json.dumps(dict(passed=passed), indent=1))
    return 0 if passed else 1


def expected_receipt(manifest_dir):
    m = load_manifest(manifest_dir)
    return dict(execution_head=m['executor_checkout_head'], export_tree_sha256=m['export']['tree_sha256'],
                proposal_manifest_file_sha256=m['proposal']['sha256'], proposal_requests_sha256=m['proposal']['requests_sha256'],
                proposal_contexts_sha256=m['derivation']['contexts_sha256'], a_freeze_sha256=m['a_material']['freeze']['sha256'],
                frozen_release_file_sha256=m['confirmation']['base_release']['sha256'],
                evaluation_policy_sha256=m['a_material']['evaluation_policy_sha256'])


def cmd_approval(a):
    out = Path(a.out)
    if out.exists():
        raise SystemExit('approval exists: one run only')
    m = load_manifest(a.manifest_dir)
    rec = Path(a.researcher_record)
    record = json.loads(rec.read_text())
    if not record.get('instruction_text') or record.get('kind') != RP.RECORD_KIND:
        raise SystemExit('researcher record is not a verbatim recorded instruction')
    if (m.get('confirmation') or {}).get('record', {}).get('sha256') != sha(rec):
        raise SystemExit('one decision: the run approval must cite the same verbatim record as the skill use confirmations')
    receipt = json.loads(Path(a.a_receipt).read_text())
    exp = expected_receipt(a.manifest_dir)
    bad = [k for k, v in exp.items() if receipt.get(k) != v]
    bad += [k for k, v in (('protocol', A_RECEIPT_PROTOCOL), ('side', 'A'), ('accepted', True), ('gpu_authorized', False))
            if receipt.get(k) != v]
    bad += SD.device_free(a.gpu_uuid) if not a.synthetic_check else []
    if bad:
        raise SystemExit('not approved (nothing written): ' + json.dumps(bad))
    caps = m['caps']
    ap = dict(protocol=APPROVAL_PROTOCOL, authorized=True, created_utc=now(), manifest_sha256=digest(m),
              manifest_file_sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), requests_sha256=m['requests_sha256'],
              derivation_sha256=digest(m['derivation']), a_freeze_sha256=exp['a_freeze_sha256'],
              release_sha256=m['skills']['release']['canonical_sha256'],
              frozen_release_file_sha256=exp['frozen_release_file_sha256'],
              executor_checkout_head=m['executor_checkout_head'], export_tree_sha256=exp['export_tree_sha256'],
              runtime_sha256=digest(m['runtime']), models=list(MODEL_ORDER), g_ids={MODEL: m['bindings'][MODEL]['g_id']},
              max_physical_calls=caps['max_physical_calls'], max_retries_total=caps['max_retries_total'],
              max_gpu_seconds=caps['max_gpu_seconds'], per_model_gpu_seconds=dict(caps['per_model_gpu_seconds']),
              proposal_sha256=m['proposal']['sha256'], prerun_receipts=dict(a=ref(a.a_receipt), b=ref(a.b_receipt)),
              researcher=record['researcher'],
              decision_evidence=dict(kind=record['kind'], **ref(rec), instruction_sha256=text_hash(record['instruction_text'])),
              prepared_by='B from the recorded researcher instruction; NOT a personal signature; no scope extension',
              synthetic_check_only=bool(a.synthetic_check),
              scope=dict(experiment=m['experiment'], logical_calls=m['counts']['logical_total'],
                         excluded=['Gemma', 'Writer', 'Controller', 'state', 'training', 'LoRA', 'PPO', 'formal test',
                                   'paid API', 'cap enlargement', 'relaunch', 'retry or rerun on quality']))
    jdump(out, ap, 0o444)
    print(json.dumps(dict(approval=ref(out)), indent=1))
    return 0


def cmd_job(a):
    run_root = Path(a.run_root).resolve()
    if run_root.exists():
        raise SystemExit('run root exists: one launch per run root')
    m = load_manifest(a.manifest_dir)
    md = str(Path(a.manifest_dir).resolve())
    sub = 'plumbing' if a.plumbing else 'model'
    extra = [] if a.plumbing else [a.approval, a.a_receipt, a.b_receipt]
    if not a.plumbing and not all(extra):
        raise SystemExit('a model job needs --approval, --a-receipt and --b-receipt')
    run_root.mkdir(parents=True)
    exp = m['export']['export_root']
    argv = run_argv(m, md, run_root, extra)
    env = W1.rc_env(run_root, exp)
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"
    tail = ['--plumbing', *sum((['--inject-failure', v] for v in a.inject_failure or ()), [])] if a.plumbing else \
        ['--approval', str(Path(a.approval).resolve())]
    inner = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir', exp + '/project',
             '--', 'taskset', '-c', '0-11', PY, 'scripts/need_aware/rc_wp2_b.py', 'run', '--manifest-dir', md,
             '--run-root', str(run_root), *tail]
    (run_root / 'RUN.sh').write_text('#!/bin/bash\n# Sandboxed RC-WP2 run (export tree only; no checkout, no git objects).\n'
                                     'exec ' + ' '.join(q(x) for x in inner) + '\n')
    seal_out = str(SEAL_PATH) if not a.plumbing else str(run_root / 'SEAL_EVENT.plumbing.json')
    cpu = (f'cd {exp}/project && PYTHONPATH=src CUDA_VISIBLE_DEVICES= TMPDIR={run_root}/tmp PYTHONDONTWRITEBYTECODE=1 '
           f'HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 {PY} scripts/need_aware/rc_wp2_b.py')
    flag = '--plumbing' if a.plumbing else ''
    ap = '' if a.plumbing else f'--approval {Path(a.approval).resolve()}'
    (run_root / 'JOB.sh').write_text(f'''#!/bin/bash
# RC-WP2 job: sandboxed two-stage run -> export -> technical verify (re-derives stage 2) -> seal (ALWAYS). Never relaunches.
set -u
st(){{ echo "$(date -u +%FT%TZ) $1" >> {run_root}/JOB_STEPS.log; }}
[ -e {run_root}/{sub} ] && {{ st "refused: run root already used"; exit 1; }}
mkdir -p {run_root}/tmp {run_root}/home {run_root}/cache
st run_start; {run_root}/RUN.sh > {run_root}/console.log 2>&1; rc=$?; st "run_end rc=$rc"
{cpu} export {flag} --manifest-dir {md} --run-root {run_root} --out {run_root}/export > {run_root}/export.log 2>&1; erc=$?; st "export rc=$erc"
{cpu} verify {flag} --manifest-dir {md} --run-root {run_root} --export {run_root}/export --out {run_root}/B_VERIFY.json > {run_root}/verify.log 2>&1; vrc=$?; st "verify rc=$vrc"
{cpu} seal {flag} --manifest-dir {md} --run-root {run_root} --export {run_root}/export --verify {run_root}/B_VERIFY.json {ap} --runner-rc $rc --export-rc $erc --verify-rc $vrc --out {seal_out} > {run_root}/seal.log 2>&1; src=$?; st "seal rc=$src"
st done
''')
    for f in ('RUN.sh', 'JOB.sh'):
        os.chmod(run_root / f, 0o755)
    print(run_root / 'JOB.sh')
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    t = s.add_parser('attest'); t.add_argument('--exec-sha', required=True); t.add_argument('--out', required=True)
    m = s.add_parser('manifest')
    for k in ('attestation', 'freeze', 'freeze-sha256', 'positions', 'release', 'documents-manifest',
              'expected-release-sha256', 'experiment', 'out'):
        m.add_argument('--' + k, required=True)
    m.add_argument('--admit', action='append', required=True, choices=('exploratory_candidate', 'reviewed_research_skill'))
    m.add_argument('--permit-skill-source', action='append', default=[], help='host allowlist of skill source_ids')
    m.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    m.add_argument('--rates-ledger', default='/opt/tokkio-data0/naa/20261129/agent_b/rc_wp1/v2/run_v1/runs/rc-wp1-1/model')
    m.add_argument('--plan-final', type=int, default=169, help='planned output tokens per final (WP1 Qwen Act median)')
    m.add_argument('--plan-plan', type=int, default=250, help='planned output tokens per planning call (assumption)')
    m.add_argument('--proposal', action='store_true'); m.add_argument('--from-proposal')
    m.add_argument('--base-release'); m.add_argument('--confirmation-record')
    r = s.add_parser('run'); r.add_argument('--manifest-dir', required=True); r.add_argument('--run-root', required=True)
    r.add_argument('--approval'); r.add_argument('--plumbing', action='store_true'); r.add_argument('--inject-failure', action='append')
    x = s.add_parser('export'); x.add_argument('--manifest-dir', required=True); x.add_argument('--run-root', required=True)
    x.add_argument('--out', required=True); x.add_argument('--plumbing', action='store_true')
    v = s.add_parser('verify'); v.add_argument('--manifest-dir', required=True); v.add_argument('--run-root', required=True)
    v.add_argument('--export', required=True); v.add_argument('--out', required=True); v.add_argument('--plumbing', action='store_true')
    e = s.add_parser('seal'); e.add_argument('--manifest-dir', required=True); e.add_argument('--run-root', required=True)
    e.add_argument('--export', required=True); e.add_argument('--verify'); e.add_argument('--approval')
    e.add_argument('--out', default=str(SEAL_PATH)); e.add_argument('--plumbing', action='store_true')
    for k in ('runner', 'export', 'verify'):
        e.add_argument(f'--{k}-rc')
    c = s.add_parser('sandbox-check'); c.add_argument('--manifest-dir', required=True); c.add_argument('--run-root', required=True)
    c.add_argument('--canary-dir', required=True); c.add_argument('--out', required=True)
    c.add_argument('--also-forbid', action='append', help='extra paths that must be invisible (e.g. A private roots)')
    ap = s.add_parser('approval'); ap.add_argument('--manifest-dir', required=True); ap.add_argument('--researcher-record', required=True)
    ap.add_argument('--a-receipt', default=str(HANDOFF_DIR / 'A_RC_WP2_RECEIPT_FOR_B.json'))
    ap.add_argument('--b-receipt', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--gpu-uuid', default='GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4')
    ap.add_argument('--synthetic-check', action='store_true', help='plumbing check of the approval path (no device check)')
    j = s.add_parser('job'); j.add_argument('--manifest-dir', required=True); j.add_argument('--run-root', required=True)
    j.add_argument('--approval'); j.add_argument('--a-receipt'); j.add_argument('--b-receipt'); j.add_argument('--plumbing', action='store_true')
    j.add_argument('--inject-failure', action='append')
    a = p.parse_args(argv)
    fn = {'attest': W1.cmd_attest, 'manifest': cmd_manifest, 'run': cmd_run, 'export': cmd_export, 'verify': cmd_verify,
          'seal': cmd_seal, 'sandbox-check': cmd_sandbox_check, 'approval': cmd_approval, 'job': cmd_job}[a.cmd]
    return fn(a) or 0


if __name__ == '__main__':
    sys.exit(main())
