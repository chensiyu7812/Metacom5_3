"""CPU stage timing of the REAL NAC agent code path (no model): researcher 12-07 item 7.

Per task and path it times, on the host CPU (CUDA hidden): context build (history resolve + store), memory retrieval
(EvidencePool.read: BM25 or dense BGE with the shared embedding cache), state organisation (Turn._resources minus
retrieval: rule state + update + record rendering), prompt assembly (next_request), and route features
(router.observation + features). Model generation latency (first token, full generation) comes from the sealed runner
ledgers, and is reported separately. Agent wall clock (text) = CPU stages + model calls; a digital-human voice
end-to-end latency additionally needs ASR/TTS components that are NOT part of this system -- only the text-side part
(time to first output token) is measured here.

usage: latency_cpu.py --runtime <A pkg> --identity <A identity pkg> [--skill6] --levels L0 L1M ... --out FILE
       [--retrieval bm25|dense] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import statistics as S
import time
from pathlib import Path

from _common import ROOT  # noqa: F401
import _common as X
from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import apkg
from metacom_pm.need_aware.adaptive_v1 import router as RT


def q(v, p):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 4) if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runtime', required=True)
    ap.add_argument('--identity', required=True)
    ap.add_argument('--skill6', action='store_true')
    ap.add_argument('--levels', nargs='+', default=['L0', 'L1M'])
    ap.add_argument('--retrieval', choices=['bm25', 'dense'], default='dense')
    ap.add_argument('--embed-cache')
    ap.add_argument('--limit', type=int, default=60)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    ident = apkg.source_identity(a.identity)
    pkg = apkg.skill6_cases(a.runtime, ident) if a.skill6 else apkg.runtime(a.runtime, ident)
    lib = pkg.get('library')
    tasks = sorted(pkg['tasks'].values(), key=lambda t: t.task_id)[:a.limit]
    count, nt = X.counter('native')
    encoder = cache = None
    if a.retrieval == 'dense':
        from metacom_pm.need_aware.agent.retrieval import BGEEncoder, EmbeddingCache
        import naa_agent as NA
        encoder = BGEEncoder(NA.BGE_PATH)
        cache = EmbeddingCache(a.embed_cache, 'bge-small-en-v1.5@5c38ec7c')
    cfg = AG.NACConfig()
    rows = []
    for t in tasks:
        t0 = time.perf_counter()
        ctx = X.contexts([t], pkg['root'], lib, count, cfg, retrieval=a.retrieval, encoder=encoder, cache=cache,
                         identity=pkg['identity'])[t.task_id]
        t_ctx = time.perf_counter() - t0
        t0 = time.perf_counter()
        RT.features(RT.observation(ctx))
        t_route = time.perf_counter() - t0
        for lv in a.levels:
            t0 = time.perf_counter()
            if lv != 'L0':
                ctx.pool.read(AG.memory_query(ctx), ctx.store)
            t_retr = time.perf_counter() - t0
            t0 = time.perf_counter()
            turn = AG.Turn(ctx, lv, cfg)          # resource stage (includes its own retrieval) + state organisation
            t_res = time.perf_counter() - t0
            t0 = time.perf_counter()
            req = turn.next_request()
            t_prompt = time.perf_counter() - t0
            rows.append(dict(task_id=t.task_id, level=lv, context_build_s=t_ctx, route_features_s=t_route,
                             retrieval_s=t_retr, resources_and_state_s=t_res, state_org_s=max(0.0, t_res - t_retr),
                             prompt_assembly_s=t_prompt, first_request_kind=req['kind'] if req else None))
    out = dict(protocol='nac-b-latency-cpu-v1', runtime=a.runtime, retrieval=a.retrieval, tasks=len(tasks),
               cpu_note='host CPU, CUDA hidden, 1 process; dense = BGE-small with the shared embedding cache (cache hits)',
               by_level={})
    for lv in a.levels:
        rs = [r for r in rows if r['level'] == lv]
        out['by_level'][lv] = {k: dict(p50=q([r[k] for r in rs], .5), p95=q([r[k] for r in rs], .95), mean=round(S.mean(r[k] for r in rs), 4))
                               for k in ('context_build_s', 'route_features_s', 'retrieval_s', 'state_org_s',
                                         'resources_and_state_s', 'prompt_assembly_s')}
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps(out['by_level'], indent=1))


if __name__ == '__main__':
    main()
