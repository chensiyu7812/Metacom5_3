#!/usr/bin/env python
"""Mock end-to-end receipt (B_RUNTIME_READY): bundle -> staged prepare -> mock run -> ... -> FINAL export (candidates,
blind packet, B-held map + commitment), plus a live multi-turn episode with real append / reload / state write-back.
Every output is labelled mock; nothing here is a model result. --synthetic builds B's engineering fixture bundle."""
import argparse
import json
import sys
from pathlib import Path

import _common as X
from _common import AG, C
import prepare_run
import run as stage_run


def staged(bundle, experiment, out, *, plumbing_first=False, max_stages=5):
    prev, stages = [], []
    for k in range(max_stages):
        sd = out / f'{experiment}.stage{k}'
        prepare_run.main(['--bundle', str(bundle), '--experiment', experiment, '--out', str(sd), '--generator', 'MOCK',
                          '--retrieval', 'bm25', *(['--prev', *prev] if prev else [])])
        st = json.loads((sd / 'STAGE.json').read_text())
        stages.append(dict(stage=k, status=st['status'], pending=st['pending'], finished=st['finished']))
        if st['status'] == 'FINAL_EXPORTED':
            return stages, st, sd
        if plumbing_first and k == 0:
            stage_run.main(['--manifest', str(sd), '--out', str(out / f'{experiment}.stage{k}.plumbing'), '--plumbing'])
        rd = out / f'{experiment}.stage{k}.run'
        stage_run.main(['--manifest', str(sd), '--out', str(rd), '--mock'])
        prev.append(str(rd / 'stage_outputs.private.jsonl'))
    raise SystemExit('did not finish within max stages')


def live_episode(out):
    from metacom_pm.need_aware.adaptive_v1 import evidence as EV
    from metacom_pm.need_aware.adaptive_v1 import skills as K
    from metacom_pm.need_aware.adaptive_v1 import state as S
    from metacom_pm.need_aware.adaptive_v1 import synthetic as SY
    from metacom_pm.need_aware.agent import companion as CMP
    rt = out / 'live_runtime'
    task = C.parse_runtime(SY.task_row(rt, 'live-1', SY.QUERIES['x']))
    recs, meta = EV.resolve(task, rt)
    store = EV.build_store(recs, task, meta)
    hist = CMP.History(task.owner_id, path=out / 'live_history.jsonl', base=store, source_family=meta['source_family'])
    log = S.StateLog(out / 'live_state.jsonl')
    agent = AG.NACAgent(hist, AG.MockGenerator(), pool=EV.EvidencePool(store, SY.count_tokens, budget=200, meta=meta),
                        library=K.CardLibrary(SY.cards()), scope=task.scope,
                        available_skill_ids=task.catalog['skill_ids'], count_tokens=SY.count_tokens, statelog=log,
                        recent_turns=2, meta=meta)
    turns = []
    for q, lv in ((SY.QUERIES['ordinary'], 'L0'), (SY.QUERIES['x'], 'L2'), ('That did not help, I am still tired.', 'L1M')):
        r = agent.step(q, level=lv)
        tr = r['trace']
        turns.append(dict(level=tr['level'], fallbacks=tr['fallbacks'], delivered=len(tr['delivered_ids']),
                          live_read=sum(i.startswith(task.owner_id + ':live:') for i in tr['delivered_ids']),
                          cost=tr['cost'], reload_turns=tr['reload']['turns'], followup_ready=tr['followup_ready']))
    fresh = CMP.History(task.owner_id, path=out / 'live_history.jsonl', base=store, source_family=meta['source_family'])
    return dict(turns=turns, reloaded_turns=len(fresh.turns), head_matches=fresh.head() == hist.head(),
                state_events=[e['kind'] for e in S.StateLog(out / 'live_state.jsonl').events])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle', help='A bundle dir (or omit with --synthetic)')
    ap.add_argument('--synthetic', action='store_true')
    ap.add_argument('--backend', choices=['mock'], default='mock')
    ap.add_argument('--experiments', nargs='*', help='arms files to replay (default: all in the bundle)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('receipt directory exists')
    out.mkdir(parents=True)
    if a.synthetic:
        from metacom_pm.need_aware.adaptive_v1 import synthetic as SY
        SY.build_bundle(out / 'bundle')
        bundle = out / 'bundle'
    else:
        bundle = Path(a.bundle)
    man, files, _ = X.bundle(bundle)
    exps = a.experiments or sorted(n for n, e in files.items() if e['role'] == 'arms')
    results = {}
    for i, e in enumerate(exps):
        stages, final, sd = staged(bundle, e, out, plumbing_first=(i == 0))
        cands = C.read_jsonl(sd / 'candidate_run.private.jsonl')
        traces = C.read_jsonl(sd / 'traces.private.jsonl')
        results[e] = dict(stages=stages, candidates=len(cands), by_arm=final['by_arm'],
                          blind_commitment=final['blind_commitment'],
                          levels_realised={t['logical_id']: t['trace']['level'] for t in traces},
                          model_calls={t['logical_id']: len(t['trace']['calls']) for t in traces})
    live = live_episode(out)
    rec = dict(receipt='B_RUNTIME_READY_MOCK', result_kind='mock', note='MOCK outputs: engineering evidence only',
               bundle_manifest_sha256=C.file_sha(bundle / 'manifest.json'), experiments=results, live_episode=live,
               code_head=X.git('rev-parse', 'HEAD'))
    X.jdump(out / 'B_RUNTIME_READY_MOCK.json', rec)
    print(json.dumps(dict(experiments={k: v['candidates'] for k, v in results.items()},
                          live=[t['level'] for t in live['turns']]), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
