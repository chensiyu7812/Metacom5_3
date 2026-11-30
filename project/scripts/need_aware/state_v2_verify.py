#!/usr/bin/env python3
"""B verifier of a state-v2 diagnostic seal (runtime inputs only; no gold, no evaluation side).

usage: state_v2_verify.py BUNDLE MANIFEST_DIR RUN_ROOT SEAL OUT.json
Checks, per position: the real state chain (each writer's previous snapshot is the snapshot the plan says it reads),
each writer request rebuilt from that previous snapshot + the delivered legal user messages, each transition
replayed with the same v2 decoder, each cell's delivered state text == render(the snapshot the ledger recorded),
the selector and the Generator both received that text, the ONE common Generator template in every reply, decode
caps per call kind, and the cost bounds of the manifest.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_system as NS  # noqa: E402
from metacom_pm.need_aware.agent import companion as C  # noqa: E402
from metacom_pm.need_aware.agent import system_material as SM  # noqa: E402
from metacom_pm.need_aware.data import state_ops_v2 as S2  # noqa: E402
from metacom_pm.need_aware.data import valid_state as VS  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest, text_hash  # noqa: E402
from metacom_pm.need_aware.data.state_failure import failure_snapshot  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402


def main(bundle_dir, manifest_dir, run_root, seal, out):
    bundle, man = SM.Bundle(bundle_dir), NS.load_manifest(manifest_dir)
    units = NS.plan_units(man, manifest_dir, bundle)
    spec = M.ModelSpec(**{k: v for k, v in man['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__})
    native = M.NativeTokenizer(M.ModelSpec(**{**spec.__dict__, 'eos_token_id': tuple(spec.eos_token_id),
                                              'suppress_tokens': tuple(spec.suppress_tokens)}))
    W = {w['blueprint_id']: w for w in NS.jl(Path(seal) / 'writers.private.jsonl')}
    cells = {c['cell_id']: c for c in NS.jl(Path(seal) / 'cells.private.jsonl')}
    att = NS.jl(Path(seal) / 'attempts.private.jsonl')
    cost = json.loads((Path(seal) / 'cost.json').read_text())
    checks, bad = {}, []

    def check(name, ok, detail=None):
        checks[name] = dict(passed=bool(ok), **({'detail': detail} if detail is not None else {}))
        if not ok:
            bad.append(name)

    chain_ok, req_ok, replay_ok, deliv_ok = [], [], [], []
    bank_final = {}
    for u in units:
        if u.policy == SM.STATE_BANK:
            b, recs = bundle.a_bank(u.store_ref), bundle.a_records(u.store_ref)
            prev = VS.empty_state(b['owner'], b['history_family'])
            for k, bid in enumerate(u.turns):
                bp = bundle.a_writer_initial(u.store_ref)[k]
                delivered = [recs[r['source_id']] for r in bp['legal_user_records']]
                prev = _one(W[bid], prev, delivered, recs, bp['cutoff'], native, chain_ok, req_ok, replay_ok)
            bank_final[u.store_ref] = prev
            continue
        recs, live = bundle.a_records(u.store_ref), {}
        state = bank_final[u.store_ref]
        for t, q in enumerate(u.turns):
            text = S2.render(state, count_tokens=native.count)
            for arm in u.notes['arms']:
                c = cells[u.notes['cells'][arm][t]]
                ctrl_sys, rep = c['control_messages'][0]['content'], c['reply_messages']
                deliv_ok.append(c['state_text'] == text and c['state_snapshot_sha256'] == state['snapshot_sha256']
                                and ctrl_sys.endswith(C.STATE_HEADER_V2 + '\n' + text) and C.STATE_CONTROL_NOTE_V2 in ctrl_sys
                                and (C.STATE_HEADER_V2 + '\n' + text) in rep[-1]['content']
                                and rep[0]['content'].endswith(C.GENERATOR_GUIDANCE_V2) and c['generator_template'] == 'v2')
            if t in u.notes.get('skip_updates', ()):
                continue
            order = u.cutoff_coordinate + 2 * t
            r = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=order, original_text=q,
                     original_text_sha256=text_hash(q))
            live[r['source_id']] = r
            state = _one(W[u.notes['updates'][t]], state, [r], {**recs, **live}, order + 1, native, chain_ok, req_ok, replay_ok)
    check('real_state_chain', all(chain_ok) and len(chain_ok) == len(W), dict(writers=len(chain_ok)))
    check('writer_requests_rebuilt_from_previous_state', all(req_ok))
    check('writer_transitions_replayed_with_the_same_decoder', all(replay_ok))
    check('state_delivered_to_selector_and_generator_with_common_template', all(deliv_ok) and len(deliv_ok) == len(cells),
          dict(cells=len(deliv_ok)))
    caps = {k: sorted({a['max_new_tokens'] for a in att if a['kind'] == k}) for k in ('writer', 'control', 'reply')}
    check('decode_cap_per_call_kind', caps == dict(writer=[1536], control=[8], reply=[384]), caps)
    pos = Counter(a['position'] for a in att)
    check('every_position_once_or_retried_within_caps', set(pos) == {p['position'] for p in man['positions']}
          and len(att) <= man['caps']['max_physical_calls'] and sum(n - 1 for n in pos.values()) <= man['caps']['max_retries_total'],
          dict(attempts=len(att), retries=sum(n - 1 for n in pos.values())))
    check('cost_within_caps', cost['gpu_seconds'] <= man['caps']['max_gpu_seconds'] and cost['model_loads'] <= man['caps']['max_model_loads_per_model'],
          {k: cost[k] for k in ('gpu_seconds', 'model_loads', 'physical_attempts', 'retries')})
    res = dict(protocol='naa-state-v2-b-verify-v1', passed=not bad, failed=bad, checks=checks,
               writer_transitions=dict(Counter(w.get('transition') for w in W.values())),
               scope='engineering/interface only; semantic quality is judged separately; A evaluation side never opened')
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(dict(passed=res['passed'], failed=bad, writer_transitions=res['writer_transitions']), indent=1))
    return 0 if not bad else 1


def _one(w, prev, delivered, records, cutoff, native, chain_ok, req_ok, replay_ok):
    chain_ok.append(w['previous_sha256'] == prev['snapshot_sha256'])
    req_ok.append(w['messages_sha256'] == digest(S2.writer_messages(prev, delivered)))
    if w['transition'] == 'validated_delta':
        d, _ = S2.decode(w['output'], prev, cutoff, w['request_sha256'], delivered, count_tokens=native.count)
        st = VS.apply_delta(prev, d, records)
    else:
        try:
            S2.decode(w['output'], prev, cutoff, w['request_sha256'], delivered, count_tokens=native.count)
            st = None                                    # a recorded failure must fail again
        except (S2.ModelParseError, S2.ModelOperationError) as exc:
            st = failure_snapshot(prev, delivered, cutoff, w['request_sha256'], S2.classify(exc)) \
                if S2.classify(exc) == w['transition'] else None
    replay_ok.append(st is not None and st['snapshot_sha256'] == w['snapshot']['snapshot_sha256'])
    return w['snapshot']


if __name__ == '__main__':
    raise SystemExit(main(*sys.argv[1:6]))
