"""Staged batch execution of NAC arms on the EXISTING NAA runner (manifest -> approval -> ledger -> export).

A multi-call path (route / L2 plan / review / final) is executed as successive stage manifests. Stage k is
materialised by REPLAYING every arm's Turn from scratch with the sealed outputs of stages < k (keyed by logical call
id) and asking for its next request; the replayed request SHA must equal the recorded one (deterministic replay), so a
later stage can never silently change an earlier input. Each stage manifest is an ordinary naa-wp2 manifest: the same
runner, ledger, caps, guards, GPU lock and researcher approval protocol apply unchanged; approvals for later stages are
written from ONE researcher decision with a package-level cumulative GPU cap.

Exports: candidate_run rows (contracts) with the turn's full cost, plus blind packets for A (anonymous ids, shuffled)
whose map stays B-held behind a published commitment until A locks the review.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random

from ..data.contracts import digest, text_hash
from . import agent as AG
from . import behavior as B
from . import contracts as C

RUN_VERSION = 'nac-run-v1'
ARM_REQUIRED = ('task_id', 'arm', 'level', 'generator')
ARM_OPTIONAL = ('forced', 'logical_id', 'slow', 'pipeline')   # slow: none | teacher | model; pipeline: v13
ROLES = ('assessment', 'policy', 'generator')
# F08: the logical role of every call kind (legacy kinds included), so each role can bind base or an adapter
LEGACY_ROLE = dict(route='policy', plan='policy', review='policy', assess='assessment', relate='assessment',
                   policy='policy', draft='generator', final='generator', annotate='assessment')


def role_of(req):
    return req.get('role') or LEGACY_ROLE[req['kind']]
KINDS = ('route', 'plan', 'review', 'final')
NAC_TRAIN_APPROVAL = 'nac-train-approval-v1'


def parse_arm(row):
    C.allow(row, ARM_REQUIRED, ARM_OPTIONAL, 'arm')
    if row['level'] not in C.LEVELS:
        raise C.ContractError('arm level')
    for k in ('task_id', 'arm', 'generator'):
        C._str(row[k], 'arm.' + k)
    fz = row.get('forced') or {}
    C.allow(fz, (), ('evidence_ids', 'skill_id', 'state', 'plan'), 'arm.forced')
    if row.get('slow') is not None and row['slow'] not in ('none', 'teacher', 'model'):
        raise C.ContractError('arm.slow')
    if row.get('pipeline') is not None and row['pipeline'] != 'v13':
        raise C.ContractError('arm.pipeline')
    return row


def logical(task_id, arm, generator):
    return f'{task_id}|{arm}|{generator}'


def call_id(base, index, kind):
    return f'{base}|c{index}:{kind}'


def forced_for(spec, refs_hint=None):
    fz = dict(spec.get('forced') or {})
    if isinstance(fz.get('plan'), str):
        plan, rec = B.parse_plan(fz['plan'], refs_hint or {}, allow_more=False)
        fz['plan'] = plan
    return fz


def replay(ctx, spec, outputs, cfg=AG.NACConfig()):
    """-> (turn, next_request or None, next_call_id or None). outputs: call_id -> result dict incl. request_sha256."""
    base = spec.get('logical_id') or logical(ctx.task_id, spec['arm'], spec['generator'])
    if spec.get('pipeline') == 'v13':               # composed path (pipeline.py): same request/feed protocol
        from . import pipeline as PL
        t = PL.ComposedTurn(ctx, PL.PipelineConfig(), prior_claims=ctx.cached_claims or [])
    else:
        t = AG.Turn(ctx, spec['level'], cfg)
    i = 0
    while True:
        req = t.next_request()
        if req is None:
            return t, None, None
        cid = call_id(base, i, req['kind'])
        out = outputs.get(cid)
        if out is None:
            return t, req, cid
        if out.get('messages_sha256') and out['messages_sha256'] != digest(req['messages']):
            raise C.ContractError('replay produced a different request for ' + cid)
        t.feed(req['kind'], out)
        i += 1


def request_row(cid, spec, req, *, binding, chat_ids, decode_for, capacity):
    """One logical call -> runner request row (naa-request identity: g_id, messages, native ids, decode)."""
    from ..runtime import requests as Q
    ids = chat_ids(req['messages'])
    dec = decode_for(req['kind'], req['max_new_tokens'])
    cap = capacity(ids, dec)
    return dict(logical_id=cid, task_id=spec['task_id'], task_mode='generation', persona_group=spec.get('_owner', ''),
                arm=spec['arm'] + ':' + req['kind'], model_label=binding['label'], model_id=binding['model_id'],
                g_id=binding['g_id'], decode=dec, messages=req['messages'], input_ids=ids,
                input_ids_sha256=digest(ids), capacity=cap, kind=req['kind'],
                messages_sha256=digest(req['messages']),
                status='ready' if cap['fits'] else 'capacity_exceeded',
                request_sha256=Q.physical_identity(binding['g_id'], req['messages'], ids, dec))


def outputs_from_ledger_events(rows, events, *, result_kind):
    """Map completed runner events back to call ids (exact duplicates share one physical result: reused_exact)."""
    done = {}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            done[e['request_sha256']] = e
    out = {}
    for r in rows:
        e = done.get(r.get('request_sha256'))
        if e is None:
            continue
        out[r['logical_id']] = dict(text=e.get('text'), finish_reason=e.get('finish_reason'),
                                    input_tokens=e.get('input_tokens'), output_tokens=e.get('output_tokens'),
                                    generation_ns=e.get('generation_ns'),
                                    first_token_latency_ns=e.get('first_token_latency_ns'),
                                    request_sha256=r['request_sha256'], messages_sha256=r['messages_sha256'],
                                    input_ids_sha256=r['input_ids_sha256'], g_id=r['g_id'], result_kind=result_kind,
                                    attempt_id=e.get('event_sha256') or ('mock:' + r['request_sha256']),
                                    attempt=e.get('attempt'), reused_exact='duplicate_of' in r)
    return out


def call_statuses(rows, events, *, result_kind):
    """EVERY row of a stage manifest -> completed | length | failed | capacity_exceeded | not_evaluable | not_run,
    with its request / native-ids identity and the last attempt event (failures are never dropped)."""
    res, fail = {}, {}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            res[e['request_sha256']] = e
        elif e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID'):
            fail[e['request_sha256']] = e
    out = []
    for r in rows:
        sha = r.get('request_sha256')
        e = res.get(sha)
        if r['status'] != 'ready':
            st, ev = r['status'], None
        elif e is not None:
            st, ev = ('length' if e.get('finish_reason') == 'length' else 'completed'), e
        elif sha in fail:
            st, ev = 'failed', fail[sha]
        else:
            st, ev = 'not_run', None
        out.append(dict(call_id=r['logical_id'], status=st, request_sha256=sha, input_ids_sha256=r.get('input_ids_sha256'),
                        attempt_id=(ev or {}).get('event_sha256') or (('mock:' + sha) if e is not None else None),
                        error=(ev or {}).get('error') if st == 'failed' else None, reused_exact='duplicate_of' in r,
                        result_kind=result_kind))
    return out


# ------------------------------------------------------------------ export
def candidate_row(ctx, spec, turn, *, binding, result_kind, status=None, pending=None):
    """pending: call-status record of the call that never produced an output (failed / capacity / not_run); the slot
    is still exported with an empty response so A's fixed denominator holds."""
    final = next((c for c in turn.calls if c['kind'] == 'final'), None)
    if pending is not None:
        st = {'failed': 'failed', 'capacity_exceeded': 'capacity_exceeded', 'not_evaluable': 'not_evaluable',
              'not_run': 'not_run'}.get(pending['status'], 'missing')
    else:
        st = status or ('missing' if final is None else 'completed' if final['finish_reason'] == 'eos'
                        else 'length' if final['finish_reason'] == 'length' else 'failed')
    msgs = turn.final_messages() if (pending is None and turn.stage in ('final', 'done')) else None
    src = final if final is not None and pending is None else (pending or {})
    tr = turn.trace()
    row = dict(logical_id=spec.get('logical_id') or logical(ctx.task_id, spec['arm'], spec['generator']),
               request_sha256=src.get('request_sha256'), task_id=ctx.task_id, arm=spec['arm'],
               generator_id=binding['g_id'], base=binding.get('base_g_id') or binding['g_id'],
               adapter_sha=(binding.get('adapter') or {}).get('adapter_sha256'),
               native_input_ids_hash=src.get('input_ids_sha256'), messages_sha=digest(msgs) if msgs else None,
               decode_sha=digest(binding.get('decode')) if binding.get('decode') else None,
               evidence_sha=tr['evidence_sha'], skill_sha=tr['skill_sha'], state_sha=tr['state_sha'],
               plan_sha=tr['plan_sha'], attempt_id=src.get('attempt_id'), status=st,
               response=turn.reply if st in ('completed', 'length') else '',
               finish_reason=final['finish_reason'] if (final and pending is None) else None,
               cost=turn.cost(), fallback_reason=';'.join(turn.fallbacks) or None, result_kind=result_kind)
    return C.validate_candidate(row)


def blind_packet(candidates, *, seed, salt):
    """-> (packet rows for A, private map, commitment). Packet: blind_id, task_id, response, status only."""
    rows = sorted(candidates, key=lambda r: r['logical_id'])
    rng = random.Random(seed)
    rng.shuffle(rows)
    packet, mapping = [], []
    for i, r in enumerate(rows):
        bid = 'B' + hashlib.sha256(f'{salt}|{i}|{r["logical_id"]}'.encode()).hexdigest()[:12]
        packet.append(dict(blind_id=bid, task_id=r['task_id'], response=r['response'], status=r['status']))
        mapping.append(dict(blind_id=bid, logical_id=r['logical_id'], arm=r['arm'], generator_id=r['generator_id']))
    commitment = hashlib.sha256(C.canonical(dict(map=mapping, salt=salt))).hexdigest()
    return packet, mapping, commitment


def verify_release(mapping, salt, commitment):
    return hashlib.sha256(C.canonical(dict(map=mapping, salt=salt))).hexdigest() == commitment


# ------------------------------------------------------------------ approvals (written only from a researcher decision)
def stage_approval(manifest_sha256, *, decision_record, quote, max_gpu_seconds, max_physical_calls, models, head,
                   package_cap, used_before):
    """naa-wp2 approval for ONE stage manifest, bound to a recorded researcher decision; refuses to exceed the
    package-level cumulative cap."""
    from ..runtime.authorization import APPROVAL_PROTOCOL
    if not Path(decision_record).is_file():
        raise C.ContractError('no researcher decision record: no approval is created')
    rec = json.loads(Path(decision_record).read_text())
    if quote not in rec.get('instruction_text', ''):
        raise C.ContractError('approval quote is not in the recorded researcher instruction')
    if used_before + max_gpu_seconds > package_cap:
        raise C.ContractError('stage cap would exceed the approved package cap')
    return dict(protocol=APPROVAL_PROTOCOL, authorized=True, manifest_sha256=manifest_sha256,
                max_gpu_seconds=max_gpu_seconds, max_physical_calls=max_physical_calls, models=list(models),
                executor_checkout_head=head, researcher='researcher (verbatim decision record)',
                decision_evidence=dict(record=str(decision_record), record_sha256=C.file_sha(decision_record),
                                       instruction_sha256=rec.get('instruction_sha256'), quote=quote),
                package=dict(cap_gpu_seconds=package_cap, used_before=used_before))


def train_admission(ap, *, method, head, clean, fit_sha, group_sha, config_sha, planned_steps, runtime_sha, base_sha):
    """Pure check of a NAC generator-training approval (no approval is ever created by code without a decision)."""
    return dict(protocol=ap.get('protocol') == NAC_TRAIN_APPROVAL, authorized=ap.get('authorized') is True,
                method=method in (ap.get('methods') or []), scope=ap.get('scope') in ('smoke', 'full'),
                head=ap.get('executor_checkout_head') == head, clean=bool(clean), data=ap.get('fit_sha256') == fit_sha,
                groups=ap.get('group_sha256') == group_sha, config=ap.get('shared_config_sha256') == config_sha,
                steps=ap.get('approved_steps') == planned_steps and planned_steps > 0,
                runtime=ap.get('runtime_sha256') == runtime_sha, base=ap.get('base_sha256') == base_sha,
                seconds=isinstance(ap.get('max_gpu_seconds'), (int, float)) and ap['max_gpu_seconds'] > 0,
                evidence=bool(ap.get('researcher')) and bool(ap.get('decision_evidence')))


def summarise(candidates):
    by = defaultdict(Counter)
    for c in candidates:
        by[c['arm']][c['status']] += 1
    return {k: dict(v) for k, v in sorted(by.items())}
