#!/usr/bin/env python3
"""B verifier of a state-v2 diagnostic seal (runtime inputs only; no gold, no evaluation side).

usage: state_v2_verify.py BUNDLE MANIFEST_DIR RUN_ROOT SEAL OUT.json
Checks, per position: the real state chain (each writer's previous snapshot is the snapshot the plan says it reads:
the empty genesis, the recorded seed of a seeded bank, or the snapshot the previous writer of THIS run produced),
each writer request rebuilt from that previous snapshot + the delivered legal user messages, each transition
replayed with the same v2 decoder, each cell's delivered state text == render(the snapshot the ledger recorded),
the selector and the Generator both received that text, the ONE common Generator template in every reply, decode
caps per call kind, and the cost bounds of the manifest. With a writer-pilot binding (PILOT_BINDING.json in the
manifest dir) also: the actual call order of every chain = A's frozen sequence, later replies carry this run's own
earlier same-chain turns as recent context, no withdrawn value in any delivered state text / writer view, protocol
acceptance never labelled as semantic success, every planned position accounted for in the seal.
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


def withdrawn_values(state):
    """Values of withdrawn entries (kept in the snapshot for lineage, never to be shown)."""
    return [e['value'] for e in state['entries'] if e['status'] == 'withdrawn' and len(e['value'] or '') >= 4]


def withdrawn_sources(state):
    return {s['source_id'] for e in state['entries'] if e['status'] == 'withdrawn' and e['value'] for s in e['evidence']}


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
    summary = json.loads((Path(seal) / 'EXPORT_SUMMARY.json').read_text())
    pilot_file = Path(manifest_dir) / 'PILOT_BINDING.json'
    pilot = json.loads(pilot_file.read_text()) if pilot_file.exists() else None
    if pilot and NS.sha(pilot_file) != man['a_pilot']['binding_sha256']:
        raise SystemExit('pilot binding differs from the manifest')
    checks, bad = {}, []

    def check(name, ok, detail=None):
        checks[name] = dict(passed=bool(ok), **({'detail': detail} if detail is not None else {}))
        if not ok:
            bad.append(name)

    chain_ok, req_ok, replay_ok, deliv_ok, recent_ok, leak = [], [], [], [], [], []
    withdrawn_read = []
    bank_final, roots = {}, {}
    for u in units:
        if u.policy == SM.STATE_BANK:
            b, recs = bundle.a_bank(u.store_ref), bundle.a_records(u.store_ref)
            prev = u.notes['seed_snapshot'] if 'seed' in u.notes else VS.empty_state(b['owner'], b['history_family'])
            VS.verify_snapshot(prev)
            roots[u.unit_id] = prev['snapshot_sha256']
            for k, bid in enumerate(u.turns):
                bp = bundle.a_writer_initial(u.store_ref)[k]
                delivered = [recs[r['source_id']] for r in bp['legal_user_records']]
                prev = _one(W[bid], prev, delivered, recs, bp['cutoff'], native, chain_ok, req_ok, replay_ok, leak)
            bank_final[u.store_ref] = prev
            continue
        recs, live = bundle.a_records(u.store_ref), {}
        state = bank_final[u.store_ref]
        convo = {arm: [] for arm in u.notes['arms']}          # this run's own same-chain dialogue per arm
        for t, q in enumerate(u.turns):
            text = S2.render(state, count_tokens=native.count)
            for arm in u.notes['arms']:
                c = cells[u.notes['cells'][arm][t]]
                if c['status'] != 'completed':           # a recorded stop / failure: reported under completion
                    continue
                ctrl_sys, rep = c['control_messages'][0]['content'], c['reply_messages']
                deliv_ok.append(c['state_text'] == text and c['state_snapshot_sha256'] == state['snapshot_sha256']
                                and c.get('state_snapshot') == state
                                and ctrl_sys.endswith(C.STATE_HEADER_V2 + '\n' + text) and C.STATE_CONTROL_NOTE_V2 in ctrl_sys
                                and (C.STATE_HEADER_V2 + '\n' + text) in rep[-1]['content']
                                and rep[0]['content'].endswith(C.GENERATOR_GUIDANCE_V2) and c['generator_template'] == 'v2')
                want = convo[arm][-u.recent_turns:] if u.recent_turns else []
                recent_ok.append(rep[1:-1] == want and c['control_messages'][1:-1] == want)
                leak += [v for v in withdrawn_values(state) if v in c['state_text']]   # the exact block both calls got
                withdrawn_read.append(len(withdrawn_sources(state) & {i for i, _ in c['history_read']}))
                convo[arm] += [dict(role='user', content=q), dict(role='assistant', content=c['reply'])]
            if t in u.notes.get('skip_updates', ()):
                continue
            order = u.cutoff_coordinate + 2 * t
            r = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=order, original_text=q,
                     original_text_sha256=text_hash(q))
            live[r['source_id']] = r
            state = _one(W[u.notes['updates'][t]], state, [r], {**recs, **live}, order + 1, native, chain_ok, req_ok, replay_ok,
                         leak)
    executed = [w for w in W.values() if w['status'] not in ('not_executed', 'stopped')]
    done_cells = [c for c in cells.values() if c['status'] == 'completed']
    check('real_state_chain', all(chain_ok) and len(chain_ok) == len(executed), dict(writers=len(chain_ok), roots=roots))
    check('writer_requests_rebuilt_from_previous_state', all(req_ok))
    check('writer_transitions_replayed_with_the_same_decoder', all(replay_ok))
    check('state_delivered_to_selector_and_generator_with_common_template', all(deliv_ok) and len(deliv_ok) == len(done_cells),
          dict(cells=len(deliv_ok)))
    check('later_turns_carry_this_runs_same_chain_dialogue', all(recent_ok) and len(recent_ok) == len(done_cells),
          dict(cells=len(recent_ok)))
    check('no_withdrawn_value_in_any_delivered_state_or_writer_view', not leak, dict(leaks=len(leak)))
    check('protocol_acceptance_not_semantic', all(w.get('semantic_status') == 'not_judged_by_B' for w in executed)
          and all(c.get('semantic_status') == 'not_judged_by_B' for c in cells.values() if c['status'] == 'completed'))
    caps = {k: sorted({a['max_new_tokens'] for a in att if a['kind'] == k}) for k in ('writer', 'control', 'reply')}
    check('decode_cap_per_call_kind', all(set(v) <= {dict(writer=1536, control=8, reply=384)[k]} for k, v in caps.items()), caps)
    pos = Counter(a['position'] for a in att)
    planned = {p['position'] for p in man['positions']}
    check('every_position_once_or_retried_within_caps', set(pos) <= planned
          and len(att) <= man['caps']['max_physical_calls'] and sum(n - 1 for n in pos.values()) <= man['caps']['max_retries_total'],
          dict(attempts=len(att), retries=sum(n - 1 for n in pos.values())))
    check('every_planned_position_in_the_seal', cost['positions']['planned'] == len(planned)
          and all(w['status'] in ('completed', 'failed', 'stopped', 'not_executed') for w in W.values())
          and len(W) == sum(p['kind'] == 'writer' for p in NS.jl(Path(manifest_dir) / 'positions.jsonl'))
          and len(cells) == sum(p['kind'] == 'reply' for p in NS.jl(Path(manifest_dir) / 'positions.jsonl')),
          dict(planned=len(planned), completed=cost['positions']['completed'], not_completed=cost['positions']['not_completed']))
    check('cost_within_caps', cost['gpu_seconds'] <= man['caps']['max_gpu_seconds'] and cost['model_loads'] <= man['caps']['max_model_loads_per_model'],
          {k: cost[k] for k in ('gpu_seconds', 'model_loads', 'physical_attempts', 'retries')})
    if pilot:
        actual = _order(Path(run_root), summary['result_kind'], units, pilot)
        check('pilot_chain_order_and_roots', all(seq[:len(actual.get(ch, []))] == actual.get(ch, [])
                                                 for ch, seq in pilot['sequence'].items()) and set(actual) <= set(pilot['sequence'])
              and all(roots.get(u.unit_id) == pilot['roots'][u.notes['pilot_chain']]['snapshot_sha256']
                      for u in units if u.policy == SM.STATE_BANK),
              dict(actual=actual, planned=pilot['sequence']))
    completion = dict(complete=cost['positions']['completed'] == cost['positions']['planned'],
                      positions=cost['positions'], writers=dict(Counter(w['status'] for w in W.values())),
                      cells=dict(Counter(c['status'] for c in cells.values())), stops=[e.get('reason') for e in cost['stops']])
    res = dict(protocol='naa-state-v2-b-verify-v2', passed=not bad, failed=bad, completion=completion, checks=checks,
               writer_transitions=dict(Counter(w.get('transition') for w in W.values())),
               limitation=dict(cells_whose_raw_history_read_contains_a_withdrawn_source=sum(n > 0 for n in withdrawn_read),
                               note=('a withdrawn VALUE never enters the state text; the raw legal history (B1 / recent '
                                     'context) may still contain and retrieve the original message')),
               scope='engineering/interface only; semantic quality is judged separately; A evaluation side never opened')
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(dict(passed=res['passed'], failed=bad, complete=completion['complete'],
                          writer_transitions=res['writer_transitions']), indent=1))
    return 0 if not bad else 1


def _order(run_root, kind, units, pilot):
    """The ACTUAL order of first attempts in the ledger, per chain, in A's alphabet (W<i>, C<t>, G<t>)."""
    label = {}
    for u in units:
        chain = u.notes.get('pilot_chain')
        if u.policy == SM.STATE_BANK:
            label.update({SM.writer_position(b): (chain, pilot['labels'][b]) for b in u.turns})
            continue
        for t in range(len(u.turns)):
            for arm in u.notes['arms']:
                label[SM.arm_position(u.unit_id, arm, t, 'control')] = (chain, f'C{t}')
                label[SM.arm_position(u.unit_id, arm, t, 'reply')] = (chain, f'G{t}')
            if t not in u.notes.get('skip_updates', ()):
                label[SM.writer_position(u.notes['updates'][t])] = (chain, pilot['labels'][u.notes['updates'][t]])
    ev = [json.loads(x) for f in sorted((run_root / ('model' if kind == 'model' else 'plumbing')).glob('LEDGER*.jsonl')) for x in open(f)]
    seq, seen = {}, set()
    for e in ev:
        if e['event'] == 'ATTEMPT_START' and e['logical_id'] not in seen:
            seen.add(e['logical_id'])
            chain, lab = label[e['logical_id']]
            seq.setdefault(chain, []).append(lab)
    return seq


def _one(w, prev, delivered, records, cutoff, native, chain_ok, req_ok, replay_ok, leak):
    if w['status'] in ('not_executed', 'stopped'):       # after a recorded stop: nothing to replay
        return prev
    chain_ok.append(w['previous_sha256'] == prev['snapshot_sha256'] and w.get('previous_snapshot') == prev
                    and [(d['source_id'], d['original_text_sha256']) for d in w.get('delivered') or []]
                    == [(r['source_id'], r['original_text_sha256']) for r in delivered])
    msgs = S2.writer_messages(prev, delivered)
    req_ok.append(w['messages_sha256'] == digest(msgs) and w['messages'] == msgs)
    leak += [v for v in withdrawn_values(prev) if v in msgs[-1]['content'].split('[message ')[0]]
    if w['output'] is None:                              # call failed / over cap: the recorded atomic failure
        st = failure_snapshot(prev, delivered, cutoff, w['request_sha256'] or 'unexecuted:' + w['blueprint_id'], w['transition'])
    elif w['transition'] == 'validated_delta':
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
