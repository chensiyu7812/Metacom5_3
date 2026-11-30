#!/usr/bin/env python3
"""CPU regression of the v2 host binding on the 88 SAVED REAL writer outputs (run naa-state-model:c6000aa0...).

Per writer call: the actual previous snapshot (by its recorded SHA), the actual delivered legal user messages
(rebuilt from the bundle exactly as the run did; the v1 request digest must equal the recorded one), and the
actual raw model output. Two decoders on the same inputs:
  frozen  = the v1 bounded decoder that ran (must reproduce all 88 recorded transitions: harness check)
  v2      = state_ops_v2.decode(legacy=True): the same v1-wire output read through the v2 host contract
            (single fence removed, host IDs / tombstone IDs / defaults, strict quotes, same lifecycle)
Each call is independent (its own real previous state). Accepted v2 deltas are NEVER chained into a later call:
the later real model saw a different input, so chaining would fabricate a run. Host acceptance is not semantic
correctness. Output: counts, error classes and hashes only (no user text, no model text).
"""
import argparse
import collections
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'project/src')) if (ROOT / 'project/src').exists() else None

from metacom_pm.need_aware.agent import system_material as SM
from metacom_pm.need_aware.data import semantic_state_ops as SO
from metacom_pm.need_aware.data import state_ops_v2 as S2
from metacom_pm.need_aware.data import valid_state as VS
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.data.state_failure import classify_failure
from metacom_pm.need_aware.runtime import models as M


def jl(p):
    return [json.loads(x) for x in open(p)]


def calls(bundle):
    """blueprint -> (phase, unit, delivered, records, cutoff) exactly as system_run built them."""
    out = {}
    for u in bundle.plan:
        recs = bundle.a_records(u.store_ref)
        if u.policy == SM.STATE_BANK:
            for k, (bid, bp) in enumerate(zip(u.turns, bundle.a_writer_initial(u.store_ref))):
                assert bp['request_blueprint_id'] == bid
                out[bid] = dict(phase='initial_history_construction', unit=u.unit_id, store=u.store_ref, index=k,
                                delivered=[recs[r['source_id']] for r in bp['legal_user_records']], records=recs,
                                cutoff=bp['cutoff'])
        elif u.policy == SM.STATE_GROUP:
            live = {}
            for t, q in enumerate(u.turns):
                order = u.cutoff_coordinate + 2 * t
                rec = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=order,
                           original_text=q, original_text_sha256=text_hash(q))
                live[rec['source_id']] = rec
                out[u.notes['updates'][t]] = dict(phase='post_reply_user_state_update', unit=u.unit_id, store=u.store_ref,
                                                  index=t, delivered=[rec], records={**recs, **dict(live)}, cutoff=order + 1)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', required=True); p.add_argument('--run-root', required=True)
    p.add_argument('--manifest-dir', required=True); p.add_argument('--out', required=True)
    a = p.parse_args()
    bundle = SM.Bundle(a.bundle)
    man = json.loads((Path(a.manifest_dir) / 'MANIFEST.json').read_text())
    spec = M.ModelSpec(**{k: v for k, v in man['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__})
    spec = M.ModelSpec(**{**spec.__dict__, 'eos_token_id': tuple(spec.eos_token_id), 'suppress_tokens': tuple(spec.suppress_tokens)})
    native = M.NativeTokenizer(spec)
    rows = jl(Path(a.run_root) / 'model_out/writers.private.jsonl')
    plan = calls(bundle)
    snaps = {r['snapshot']['snapshot_sha256']: r['snapshot'] for r in rows}
    for u in bundle.plan:
        if u.policy == SM.STATE_BANK:
            b = bundle.a_bank(u.store_ref)
            e = VS.empty_state(b['owner'], b['history_family']); snaps[e['snapshot_sha256']] = e
    frozen_dec = SO.bounded_decoder(native.count)
    out_rows, harness_bad = [], []
    for i, r in enumerate(rows):
        c = plan[r['blueprint_id']]
        prev = snaps[r['previous_sha256']]
        if digest(SO.semantic_writer_messages(prev, c['delivered'])) != r['messages_sha256']:
            harness_bad.append((i, 'request digest'))
        raw, rs = r['output'], r['request_sha256']
        # frozen v1 decoder (harness reproduction)
        try:
            d = frozen_dec(raw, prev, c['cutoff'], rs, c['delivered']); VS.apply_delta(prev, d, c['records']); frozen = 'validated_delta'
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            frozen = classify_failure(exc)
        if frozen != r['transition']:
            harness_bad.append((i, 'frozen transition'))
        # v2 host contract on the same real output
        try:
            delta, info = S2.decode(raw, prev, c['cutoff'], rs, c['delivered'], count_tokens=native.count, legacy=True)
            st = VS.apply_delta(prev, delta, c['records'])
            v2, err = 'validated_delta', None
            ent = [e for e in st['entries'] if e['entry_id'] not in {x['entry_id'] for x in prev['entries']}]
            status = dict(collections.Counter(e['status'] for e in ent))
            norm = info['normalization']
        except (S2.ModelParseError, S2.ModelOperationError) as exc:
            v2, err, status = S2.classify(exc), str(exc)[:160], {}
            norm = S2.normalize_envelope(raw)[1] if isinstance(raw, str) else None
        out_rows.append(dict(index=i, blueprint_id=r['blueprint_id'], phase=c['phase'], unit=c['unit'],
                             output_sha256=text_hash(raw) if raw is not None else None, finish_reason=r.get('finish_reason'),
                             frozen=frozen, v2=v2, v2_error_class=(err.split(':')[0] if err else None), v2_error=err,
                             v2_new_entries=status, envelope_normalization=norm))
    summ = collections.Counter((x['frozen'], x['v2']) for x in out_rows)
    by_phase = collections.defaultdict(collections.Counter)
    for x in out_rows:
        by_phase[x['phase']][x['v2']] += 1
    remaining = collections.Counter(x['v2_error_class'] for x in out_rows if x['v2'] != 'validated_delta')
    nonempty = [x for x in out_rows if x['v2'] == 'validated_delta' and x['v2_new_entries']]
    res = dict(protocol='naa-state-v2-real-output-regression-v1', writers=len(rows), harness_errors=harness_bad,
               frozen_reproduced=not harness_bad,
               frozen_accepted=sum(x['frozen'] == 'validated_delta' for x in out_rows),
               v2_accepted=sum(x['v2'] == 'validated_delta' for x in out_rows),
               v2_accepted_nonempty=len(nonempty),
               v2_new_entry_statuses=dict(sum((collections.Counter(x['v2_new_entries']) for x in nonempty), collections.Counter())),
               transitions=[dict(frozen=f, v2=v, n=n) for (f, v), n in sorted(summ.items())],
               v2_by_phase={k: dict(v) for k, v in by_phase.items()},
               v2_remaining_rejections=dict(remaining),
               v2_remaining_rejection_detail=dict(collections.Counter(x['v2_error'] for x in out_rows if x['v2'] != 'validated_delta').most_common(40)),
               fence_normalized=sum(x['envelope_normalization'] == 'single_fence_removed' for x in out_rows),
               fence_normalized_then_accepted=sum(x['envelope_normalization'] == 'single_fence_removed' and x['v2'] == 'validated_delta' for x in out_rows),
               fenced_outputs=sum(isinstance(r['output'], str) and r['output'].lstrip().startswith('```') for r in rows),
               length_terminated_outputs=sum(x['finish_reason'] == 'length' for x in out_rows),
               scope=('independent per-call replay on the real previous state; no chaining; host acceptance is not '
                      'semantic correctness; the v1 wire is read through the declared v2 host contract'),
               inputs=dict(run_writers_sha256=text_hash(Path(a.run_root, 'model_out/writers.private.jsonl').read_text()),
                           bundle_sha256=text_hash(Path(a.bundle, 'BUNDLE.json').read_text()),
                           codec=S2.mechanism()))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / 'REGRESSION88.json').write_text(json.dumps(res, indent=1, ensure_ascii=False) + '\n')
    with open(out / 'REGRESSION88.rows.jsonl', 'w') as f:
        for x in out_rows:
            f.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + '\n')
    print(json.dumps({k: res[k] for k in ('frozen_reproduced', 'frozen_accepted', 'v2_accepted', 'v2_accepted_nonempty',
                                          'v2_new_entry_statuses', 'v2_by_phase', 'v2_remaining_rejections', 'fence_normalized')},
                     indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
