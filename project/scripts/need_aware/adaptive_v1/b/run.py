#!/usr/bin/env python
"""Execute ONE prepared stage manifest and seal its outputs as stage_outputs.private.jsonl.

  --approval FILE   real model run: refused before any device census, lock, model-byte read or worker spawn unless
                    the researcher-bound naa-wp2 approval matches this manifest, caps, models and the clean HEAD
                    (runtime.authorization.authorize, via the unchanged naa_agent infer path + GPU lock + guards).
  --plumbing        CPU stand-in through the SAME runner / ledger (PlumbingBackend; output text is a fixed marker).
  --mock            in-process MockGenerator (labelled mock) -- engineering receipts only, never a result.
Exactly one mode is required; there is no default model run."""
import argparse
import json
import sys
from argparse import Namespace
from pathlib import Path

import _common as X
from _common import AG, C
from metacom_pm.need_aware.adaptive_v1 import run as RUN


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--manifest', required=True, help='stage directory written by prepare_run.py')
    ap.add_argument('--out', required=True, help='new run directory')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--approval')
    g.add_argument('--plumbing', action='store_true')
    g.add_argument('--mock', action='store_true')
    a = ap.parse_args(argv)
    mdir, out = Path(a.manifest), Path(a.out)
    if out.exists() and set(p.name for p in out.iterdir()) - {'tmp', 'cache'}:
        raise SystemExit('run directory exists; no silent restart')   # only the env.sh tmp/cache scaffold may pre-exist
    import naa_agent as NA
    manifest, rows = NA.load_full(mdir)
    by_sha = {}
    if a.mock:
        gen = AG.MockGenerator()
        out.mkdir(parents=True, exist_ok=True)
        for r in rows:
            if r['status'] != 'ready':
                continue
            res = gen(r['messages'], kind=r['kind'], max_new_tokens=r['decode']['max_new_tokens'])
            by_sha[r['request_sha256']] = dict(event='ATTEMPT_RESULT', request_sha256=r['request_sha256'],
                                               attempt=1, event_sha256='mock:' + r['request_sha256'],
                                               text=res['text'], finish_reason=res['finish_reason'],
                                               input_tokens=res['input_tokens'], output_tokens=res['output_tokens'],
                                               generation_ns=res['generation_ns'],
                                               first_token_latency_ns=res['first_token_latency_ns'])
        events, kind = list(by_sha.values()), 'mock'
    elif a.plumbing:                                         # same runner / ledger / budget; CPU stand-in backend
        from metacom_pm.need_aware.runtime import runner
        from metacom_pm.need_aware.runtime.authorization import manifest_sha256
        from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes
        from metacom_pm.need_aware.runtime.ledger import Ledger
        led = Ledger(out / 'plumbing', manifest_sha256=manifest_sha256(manifest))
        approval = dict(models=manifest['model_order'], max_physical_calls=manifest['caps']['max_physical_calls'],
                        max_gpu_seconds=manifest['caps']['max_gpu_seconds'], _sha256='plumbing-no-approval')
        factory = lambda label, **kw: PlumbingBackend(manifest['bindings'][label], decodes=declared_decodes(manifest))
        runner.run(dict(manifest, requests=rows), approval, led, factory, result_kind='plumbing')
        events, kind = led.events, 'plumbing'
    else:
        args = Namespace(manifest_dir=str(mdir), run_root=str(out), approval=a.approval, plumbing=False,
                         models=None, inject_failure=None)
        NA.cmd_infer(args)                                  # refuse_without / authorize / lock / guards / runner
        from metacom_pm.need_aware.runtime.ledger import Ledger
        from metacom_pm.need_aware.runtime.authorization import manifest_sha256
        led = Ledger(out / 'model', manifest_sha256=manifest_sha256(manifest))
        events, kind = led.events, 'model'
    full = {r['logical_id']: r for r in C.read_jsonl(mdir / 'requests.private.jsonl')}
    outs = RUN.outputs_from_ledger_events(list(full.values()), events, result_kind=kind)
    sealed = [dict(call_id=cid, **v) for cid, v in sorted(outs.items())]
    sha = C.write_jsonl(out / 'stage_outputs.private.jsonl', sealed)
    statuses = RUN.call_statuses(list(full.values()), events, result_kind=kind)      # every row, failures kept
    C.write_jsonl(out / 'stage_status.private.jsonl', statuses)
    missing = sorted(set(r['logical_id'] for r in full.values() if r['status'] == 'ready') - set(outs))
    rec = dict(result_kind=kind, manifest_dir=str(mdir), outputs=len(sealed), outputs_sha256=sha,
               statuses=dict(__import__('collections').Counter(x['status'] for x in statuses)),
               status_sha256=C.file_sha(out / 'stage_status.private.jsonl'),
               missing_or_failed=missing, finish=dict(__import__('collections').Counter(
                   v['finish_reason'] for v in outs.values())))
    X.jdump(out / 'STAGE_RUN.json', rec)
    print(json.dumps({k: rec[k] for k in ('result_kind', 'outputs', 'outputs_sha256')}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
