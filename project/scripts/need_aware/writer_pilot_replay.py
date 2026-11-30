#!/usr/bin/env python3
"""CPU-only replay of SAVED old Writer outputs on their actual original pre-states (writer pilot, PR #42 positions).

Not a model run and NEVER a repaired model trajectory: each saved output is decoded independently on the pre-state the
old run actually used; nothing is chained, nothing hand-edited, nothing completed.

Inputs (one of):
  --a-cases FILE        A's evaluation-side fixture (old_outputs8.private.jsonl: previous / delivered / cutoff /
                        original_output / request_sha256 / original_snapshot / original_transition). A runs this.
  --run-root RUN --indices 4,5,...   the same cases rebuilt from B's own old run (model_out/writers.private.jsonl).
Always: --bundle (legal records; every delivered record must equal the bundle's) and --manifest-dir (tokenizer).

Per case three decoders on the same bytes:
  frozen_v1      the bounded v1 decoder that actually ran: must reproduce the recorded transition and snapshot
  v2_runtime     the v2 decoder exactly as the pilot runs it (new {"ops":[...]} wire). The old outputs were written for
                 the v1 wire, so rejection here is EXPECTED wire incompatibility, not a model result
  v2_host_v1wire the v2 host contract reading the v1 wire (legacy reader): host-side regression only
Output: bindings (hashes), transitions, error classes, resulting snapshot hashes, new-entry statuses, CPU ns. No text.
"""
import argparse
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_system as NS  # noqa: E402
import state_v2_regression as RG  # noqa: E402
from metacom_pm.need_aware.agent import system_material as SM  # noqa: E402
from metacom_pm.need_aware.data import semantic_state_ops as SO  # noqa: E402
from metacom_pm.need_aware.data import state_ops_v2 as S2  # noqa: E402
from metacom_pm.need_aware.data import valid_state as VS  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest, text_hash  # noqa: E402
from metacom_pm.need_aware.data.state_failure import classify_failure, failure_snapshot  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402

KEY = ('source_id', 'order', 'speaker', 'original_text', 'original_text_sha256')


def cases_from_run(run_root, bundle, indices):
    rows = NS.jl(Path(run_root) / 'model_out/writers.private.jsonl')
    snaps = {r['snapshot']['snapshot_sha256']: r['snapshot'] for r in rows}
    for u in bundle.plan:
        if u.policy == SM.STATE_BANK:
            b = bundle.a_bank(u.store_ref)
            e = VS.empty_state(b['owner'], b['history_family'])
            snaps[e['snapshot_sha256']] = e
    plan = RG.calls(bundle)
    out = []
    for i in indices:
        r = rows[i]
        out.append(dict(position_id=f'W{i:02}', original_blueprint_id=r['blueprint_id'], previous=snaps[r['previous_sha256']],
                        delivered=plan[r['blueprint_id']]['delivered'], cutoff=r['snapshot']['cutoff'],
                        original_output=r['output'], request_sha256=r['request_sha256'], original_snapshot=r['snapshot'],
                        original_transition=r['transition']))
    return out


def _try(fn):
    t0 = time.perf_counter_ns()
    try:
        st, extra = fn()
        return dict(transition='validated_delta', snapshot_sha256=st['snapshot_sha256'], cpu_ns=time.perf_counter_ns() - t0,
                    **extra), st
    except (S2.ModelParseError, S2.ModelOperationError) as exc:
        return dict(transition=S2.classify(exc), error_class=type(exc).__name__, error=str(exc)[:200],
                    cpu_ns=time.perf_counter_ns() - t0), None
    except (ValueError, KeyError, TypeError, IndexError) as exc:            # v1 decoder's own failure classes
        return dict(transition=classify_failure(exc), error_class=type(exc).__name__, error=str(exc)[:200],
                    cpu_ns=time.perf_counter_ns() - t0), None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--bundle', required=True); p.add_argument('--manifest-dir', required=True); p.add_argument('--out', required=True)
    p.add_argument('--a-cases'); p.add_argument('--run-root'); p.add_argument('--indices', default='4,5,6,7,22,23,38,39')
    a = p.parse_args()
    if bool(a.a_cases) == bool(a.run_root):
        raise SystemExit('give exactly one of --a-cases / --run-root')
    bundle = SM.Bundle(a.bundle)
    man = NS.load_manifest(a.manifest_dir)
    spec = M.ModelSpec(**{k: v for k, v in man['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__})
    native = M.NativeTokenizer(M.ModelSpec(**{**spec.__dict__, 'eos_token_id': tuple(spec.eos_token_id),
                                              'suppress_tokens': tuple(spec.suppress_tokens)}))
    cases = NS.jl(a.a_cases) if a.a_cases else cases_from_run(a.run_root, bundle, [int(x) for x in a.indices.split(',')])
    plan = RG.calls(bundle)
    frozen_dec = SO.bounded_decoder(native.count)
    rows, bad = [], []
    for c in cases:
        bid, prev, deliv, cut, raw, rs = (c['original_blueprint_id'], c['previous'], c['delivered'], c['cutoff'],
                                          c['original_output'], c['request_sha256'])
        VS.verify_snapshot(prev)
        pl = plan[bid]
        if [tuple(x[k] for k in KEY) for x in deliv] != [tuple(x[k] for k in KEY) for x in pl['delivered']] or \
                any(text_hash(x['original_text']) != x['original_text_sha256'] for x in deliv) or cut != pl['cutoff']:
            bad.append(c['position_id'] + ': delivered records / cutoff differ from the bundle')
        recs = pl['records']
        frozen, fst = _try(lambda: (VS.apply_delta(prev, frozen_dec(raw, prev, cut, rs, deliv), recs), {}))
        if fst is None:
            fst = failure_snapshot(prev, deliv, cut, rs, frozen['transition'])
            frozen['snapshot_sha256'] = fst['snapshot_sha256']
        frozen['reproduces_recorded'] = (frozen['transition'] == c['original_transition'] and
                                         frozen['snapshot_sha256'] == c['original_snapshot']['snapshot_sha256'])
        if not frozen['reproduces_recorded']:
            bad.append(c['position_id'] + ': frozen decoder does not reproduce the recorded transition')
        out = {}
        for name, legacy in (('v2_runtime', False), ('v2_host_v1wire', True)):
            def go(legacy=legacy):
                delta, info = S2.decode(raw, prev, cut, rs, deliv, count_tokens=native.count, legacy=legacy)
                st = VS.apply_delta(prev, delta, recs)
                new = [e for e in st['entries'] if e['entry_id'] not in {x['entry_id'] for x in prev['entries']}]
                return st, dict(normalization=info['normalization'], new_entry_statuses=dict(collections.Counter(e['status'] for e in new)))
            out[name], st = _try(go)
            if st is None:      # the pilot's atomic failure: last real snapshot kept, delivered range recorded as unknown
                out[name]['failure_snapshot_sha256'] = failure_snapshot(prev, deliv, cut, rs, out[name]['transition'])['snapshot_sha256']
        rows.append(dict(position_id=c['position_id'], blueprint_id=bid,
                         bindings=dict(request_sha256=rs, previous_sha256=prev['snapshot_sha256'], cutoff=cut,
                                       sources=[[x['source_id'], x['original_text_sha256']] for x in deliv],
                                       output_sha256=text_hash(raw) if raw is not None else None,
                                       original_transition=c['original_transition'],
                                       original_snapshot_sha256=c['original_snapshot']['snapshot_sha256']),
                         frozen_v1=frozen, **out))
    res = dict(protocol='naa-writer-pilot-old-output-replay-v1', source='A fixture' if a.a_cases else 'B run records',
               input_sha256=NS.sha(a.a_cases) if a.a_cases else NS.sha(Path(a.run_root) / 'model_out/writers.private.jsonl'),
               bundle_sha256=NS.sha(Path(a.bundle) / 'BUNDLE.json'), codec=S2.mechanism(), cases=len(rows), integrity_errors=bad,
               frozen_reproduced=sum(r['frozen_v1']['reproduces_recorded'] for r in rows),
               summary={k: dict(collections.Counter(r[k]['transition'] for r in rows)) for k in ('frozen_v1', 'v2_runtime', 'v2_host_v1wire')},
               cpu_ns_total=sum(r[k]['cpu_ns'] for r in rows for k in ('frozen_v1', 'v2_runtime', 'v2_host_v1wire')),
               scope=('saved old outputs on their actual original pre-states; independent per call; not chained, not edited, '
                      'not a repaired model trajectory; v2_runtime rejection of a v1-wire output is wire incompatibility; '
                      'host acceptance is protocol acceptance only, never semantic correctness'),
               rows=rows)
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps({k: res[k] for k in ('cases', 'integrity_errors', 'frozen_reproduced', 'summary')}, indent=1))
    return 0 if not bad else 1


if __name__ == '__main__':
    raise SystemExit(main())
