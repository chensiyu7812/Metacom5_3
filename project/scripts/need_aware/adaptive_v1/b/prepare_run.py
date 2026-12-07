#!/usr/bin/env python
"""Materialise ONE stage of an experiment from an A bundle (CPU; never runs a model).

Stage k replays every arm's Turn with the sealed outputs of earlier stages (--prev) and writes the pending calls as an
ordinary naa-wp2 manifest (requests.private.jsonl + MANIFEST.json, authorized=false) for run.py. When no arm has a
pending call, it writes the FINAL export instead: candidate_run rows, a blind packet for A, the B-held map and its
commitment. Budget fields are proposals for the researcher, never approvals."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import secrets
import sys
import time
from pathlib import Path

import _common as X
from _common import AG, C
from metacom_pm.need_aware.adaptive_v1 import run as RUN


def load_prev(paths):
    out = {}
    for p in paths or []:
        for r in C.read_jsonl(p, key='call_id'):
            if r['call_id'] in out:
                raise C.ContractError('call id sealed twice: ' + r['call_id'])
            out[r['call_id']] = r
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle', required=True)
    ap.add_argument('--experiment', required=True, help='name of the arms file in the bundle (e.g. arms.skill6.private.jsonl)')
    ap.add_argument('--out', required=True, help='new directory for this stage')
    ap.add_argument('--prev', nargs='*', default=[], help='sealed stage_outputs.private.jsonl of earlier stages')
    ap.add_argument('--generator', default='Qwen35', help='Qwen35 | G0e | MOCK (engineering only)')
    ap.add_argument('--adapter-identity', help='ADAPTER_IDENTITY.json of a trained G (adapted binding)')
    ap.add_argument('--retrieval', choices=['bm25', 'dense'], default='dense')
    ap.add_argument('--embed-cache', help='private embedding cache dir (dense)')
    ap.add_argument('--gpu-seconds', type=float, default=3600., help='PROPOSED stage cap (not an approval)')
    ap.add_argument('--dry-run', action='store_true', default=True, help='always: this command never runs a model')
    ap.add_argument('--blind-seed', type=int, default=20261207)
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('stage directory exists; stages are immutable')
    man, files, _ = X.bundle(a.bundle)
    if a.experiment not in files or files[a.experiment]['role'] != 'arms':
        raise SystemExit('unknown experiment arms file')
    arms = [RUN.parse_arm(r) for r in C.read_jsonl(files[a.experiment]['path'])]
    tasks = {t.task_id: t for e in X.by_role(files, 'runtime').values() for t in C.load_runtime(e['path'])}
    runtime_root = next(e['path'] for e in files.values() if e['role'] == 'history_root')
    cfg = AG.NACConfig()
    mock = a.generator == 'MOCK'
    count, native = X.counter('whitespace' if mock else 'native')
    if mock:
        binding, spec = X.mock_binding(), None
        chat_ids = lambda msgs: [len(m['content'].split()) for m in msgs]
    else:
        binding, spec = X.real_binding(a.generator, a.adapter_identity)
        chat_ids = native.chat_ids
    encoder = cache = None
    if a.retrieval == 'dense':
        from metacom_pm.need_aware.agent.retrieval import BGEEncoder, EmbeddingCache
        import naa_agent as NA
        encoder = BGEEncoder(NA.BGE_PATH)
        cache = EmbeddingCache(a.embed_cache or (out.parent / 'embed_cache'), 'bge-small-en-v1.5@5c38ec7c')
    ctxs = X.contexts([tasks[t] for t in sorted({r['task_id'] for r in arms})], runtime_root, X.library(files), count,
                      cfg, retrieval=a.retrieval, encoder=encoder, cache=cache)
    prev = load_prev(a.prev)
    from metacom_pm.need_aware.runtime import models as M
    capacity = M.capacity
    rows, finished = [], []
    for spec_row in arms:
        ctx = ctxs[spec_row['task_id']]
        ctx.forced = RUN.forced_for(spec_row)
        turn, req, cid = RUN.replay(ctx, spec_row, prev, cfg)
        if req is None:
            finished.append((spec_row, turn))
            continue
        r = RUN.request_row(cid, dict(spec_row, _owner=ctx.owner_id), req, binding=binding, chat_ids=chat_ids,
                            decode_for=X.decode_for(binding), capacity=capacity)
        rows.append(r)
    out.mkdir(parents=True)
    stage = dict(run_version=RUN.RUN_VERSION, experiment=a.experiment, bundle_manifest_sha256=C.file_sha(
        Path(a.bundle) / 'manifest.json'), prev=[dict(path=p, sha256=C.file_sha(p)) for p in a.prev],
        generator=binding['label'], g_id=binding['g_id'], agent_config=asdict(cfg), agent_config_sha256=cfg.identity(),
        retrieval=a.retrieval, arms=len(arms), pending=len(rows), finished=len(finished),
        code_head=X.git('rev-parse', 'HEAD'), cpu_seconds=None, result_kind='mock' if mock else 'model')
    if rows:
        from metacom_pm.need_aware.runtime import requests as Q
        from metacom_pm.need_aware.runtime.authorization import MANIFEST_PROTOCOL, manifest_sha256
        from metacom_pm.need_aware.runtime.budget import default_caps
        dedupe = Q.deduplicate(rows)
        C.write_jsonl(out / 'requests.private.jsonl', rows)
        index = [{k: r.get(k) for k in ('logical_id', 'task_id', 'arm', 'model_label', 'request_sha256', 'status')}
                 | ({'duplicate_of': r['duplicate_of']} if 'duplicate_of' in r else {}) for r in rows]
        caps = default_caps(dedupe['physical_unique'], gpu_seconds=a.gpu_seconds)
        caps.update(input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
        variants = {k: X.decode_for(binding)(k, n) for k, n in (('final', cfg.final_max_new_tokens),
                    ('plan', cfg.plan_max_new_tokens), ('review', cfg.review_max_new_tokens),
                    ('route', cfg.route_max_new_tokens))}
        if mock:
            checkpoints, runtime = {}, {}
        else:
            import naa_agent as NA
            ck = NA.checkpoint_headers(spec)
            if binding.get('adapter'):
                ident = json.loads(Path(a.adapter_identity).read_text())
                ck = dict(ck, adapter=dict(path=ident['adapter_path'], sha256=ident['adapter_sha256'],
                                           config_sha256=ident['adapter_config_sha256']))
            checkpoints, runtime = {binding['label']: ck}, NA.runtime_pins()
        manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False,
                        scope=f'NAC v1 {a.experiment} stage (pending calls of replayed turns)', nac_stage=stage,
                        model_order=[binding['label']], bindings={binding['label']: binding}, checkpoints=checkpoints,
                        runtime=runtime, caps=caps, counts=dedupe, decode=variants,
                        requests_file='requests.private.jsonl', requests_sha256=C.file_sha(out / 'requests.private.jsonl'),
                        requests=index)
        manifest['scope_sha256'] = C.sha({k: manifest[k] for k in ('requests_sha256', 'model_order', 'caps')})
        X.jdump(out / 'MANIFEST.json', manifest)
        toks = Counter()
        for r in rows:
            toks[r['kind'] + ':input'] += len(r['input_ids']); toks[r['kind'] + ':max_new'] += r['decode']['max_new_tokens']
            toks[r['kind'] + ':calls'] += 1
        stage.update(manifest_sha256=manifest_sha256(manifest), counts=dedupe, token_budget=dict(toks),
                     capacity_exceeded=sum(r['status'] != 'ready' for r in rows),
                     proposed_gpu_seconds_cap=a.gpu_seconds, status='READY_NOT_APPROVED')
    else:
        cands = [RUN.candidate_row(ctxs[s['task_id']], s, t, binding=binding,
                                   result_kind='mock' if mock else 'model') for s, t in finished]
        C.write_jsonl(out / 'candidate_run.private.jsonl', cands)
        traces = [dict(logical_id=RUN.logical(s['task_id'], s['arm'], s['generator']), trace=t.trace(),
                       plan=t.plan_row()) for s, t in finished]
        C.write_jsonl(out / 'traces.private.jsonl', traces)
        salt = secrets.token_hex(16)
        packet, mapping, commit = RUN.blind_packet(cands, seed=a.blind_seed, salt=salt)
        C.write_jsonl(out / 'blind_packet.for_A.jsonl', packet)
        held = out / 'B_HELD'
        held.mkdir()
        C.write_jsonl(held / 'blind_map.private.jsonl', mapping)
        X.jdump(held / 'SALT.private.json', dict(salt=salt))
        stage.update(status='FINAL_EXPORTED', candidates=len(cands), by_arm=RUN.summarise(cands),
                     blind_commitment=commit, blind_packet_sha256=C.file_sha(out / 'blind_packet.for_A.jsonl'))
    stage['cpu_seconds'] = round(time.monotonic() - t0, 2)
    X.jdump(out / 'STAGE.json', stage)
    print(json.dumps({k: stage.get(k) for k in ('status', 'pending', 'finished', 'manifest_sha256', 'blind_commitment')},
                     indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
