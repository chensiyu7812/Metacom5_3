#!/usr/bin/env python3
"""A's read-only acceptance of B's sole pilot package; never runs a model.

Reuses B's exact transition replay, then independently binds A's frozen sources,
chain order, complete Controller/Generator messages, native token identities and
ledger/cost arithmetic. Inputs are immutable; only --out receives new evidence.
CPU stand-ins are explicitly not semantic or model capability results.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import naa_system as NS
import state_v2_verify as BV
from metacom_pm.need_aware.agent import companion as C, system_material as SM
from metacom_pm.need_aware.agent.system_run import request_identity
from metacom_pm.need_aware.data import state_ops_v2 as S2
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.memory.reader import Packed
from metacom_pm.need_aware.runtime import models as M, requests as Q


def read(p):
    return json.loads(Path(p).read_text())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def bound(ref):
    require(NS.sha(ref['path']) == ref['sha256'], 'file differs: ' + ref['path'])


def check_cost(seal):
    """Recompute the completed CPU seals' clock splits, preserving their naming caveat."""
    seal = Path(seal)
    cost = read(seal / 'cost.json')
    ev = [e for p in sorted((seal / 'ledger').glob('LEDGER*.jsonl')) for e in NS.jl(p)]
    sessions = {}
    for e in ev:
        if e.get('session_id') and 'session_elapsed_s' in e:
            sessions.setdefault(e['session_id'], {})[e['event']] = e['session_elapsed_s']
    require(all('MODEL_SESSION_END' in x for x in sessions.values()), 'completed CPU sessions only')
    wall = sum(x['MODEL_SESSION_END'] for x in sessions.values())
    load = sum(x['LOAD_OK'] - x['LOAD_START'] for x in sessions.values())
    teardown = sum(x['MODEL_SESSION_END'] - x['TEARDOWN_START'] for x in sessions.values())
    generation = sum((e.get('generation_ns') or 0) / 1e9 for e in ev if e['event'] == 'ATTEMPT_RESULT')
    parts = dict(load_s=load, teardown_s=teardown, generation_s=generation, other_in_session_s=wall-load-teardown-generation)
    require(round(wall, 3) == cost['gpu_seconds'] and
            all(round(v, 3) == cost['gpu_wall'][k] for k, v in parts.items()), 'session clock split arithmetic')
    require(sum(e['event'] == 'LOAD_START' for e in ev) == cost['model_loads'], 'load count')
    W, cells = NS.jl(seal / 'writers.private.jsonl'), NS.jl(seal / 'cells.private.jsonl')
    cpu = {'writer_' + k: sum(w['timing_ns'].get(v, 0) for w in W)
           for k, v in [('call_wall', 'call_wall'), ('transition', 'transition'), ('persist', 'persist')]}
    cpu.update({'cell_' + k: sum(c['recovery']['timing_ns'].get(k, 0) for c in cells)
                for k in ['history_reload', 'state_load', 'render_memory_agent_build']})
    require(cpu == cost['cpu_ns'], 'exported CPU timing sums')
    return dict(passed=True, cost_sha256=NS.sha(seal / 'cost.json'), synthetic_session_wall_s=wall,
                synthetic_session_parts=parts, cpu_summary_ns=cpu,
                full_cell_timing_totals_ns={k: sum(c['timing_ns'].get(k) or 0 for c in cells)
                                           for k in cells[0]['timing_ns']},
                missing_first_visible=sum(c['timing_ns']['first_visible'] is None for c in cells),
                note='Overlapping timing scopes must not be summed. Missing TTFT stays unknown. These are CPU stand-ins, not GPU costs.')


def main():
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument('--interface', required=True)
    ap.add_argument('--selection', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out, selection, interface = Path(a.out), Path(a.selection), read(a.interface)
    out.mkdir(parents=True, exist_ok=True)
    require(not (out / 'ACCEPTANCE.A.json').exists(), 'preserve previous acceptance; use a new output directory')
    ex = interface['execution']
    md = Path(ex['manifest_dir'])
    require(subprocess.check_output(['git', '-C', ex['worktree'], 'rev-parse', 'HEAD'], text=True).strip()
            == ex['head'], 'execution HEAD')
    require(not subprocess.check_output(['git', '-C', ex['worktree'], 'status', '--porcelain'], text=True).strip(),
            'execution checkout must remain clean')
    for ref in [*interface['responds_to'].values(), ex['selection'], ex['pilot_binding'], ex['seed_origin'],
                ex['b_prerun_receipt'], ex['launch_config_candidate']]:
        bound(ref)
    require(NS.sha(md / 'MANIFEST.json') == ex['manifest_file_sha256'], 'manifest file')
    man = NS.load_manifest(md)
    require(digest(read(md / 'MANIFEST.json')) == ex['manifest_canonical_sha256'], 'canonical manifest')
    require(NS.runtime_identity() == man['runtime'], 'frozen runtime environment')
    require(NS.sha(Path(ex['bundle']['path']) / 'BUNDLE.json') == ex['bundle']['sha256'], 'bundle')
    bundle = SM.Bundle(ex['bundle']['path'])
    units = NS.plan_units(man, md, bundle)
    pilot = read(ex['pilot_binding']['path'])
    for rel, expected in pilot['runtime_files'].items():
        require(NS.sha(selection / rel) == expected, 'A runtime source ' + rel)
    chains = {c['chain_id']: c for c in read(selection / 'runtime/chains.json')}
    writers = {w['original_blueprint_id']: w for w in NS.jl(selection / 'runtime/writers8.private.jsonl')}
    require(pilot['sequence'] == {k: c['sequence'] for k, c in chains.items()}, 'A chain sequence')
    require(len(writers) == 8 and len(man['positions']) == 20, 'frozen 8 + 6 + 6 scope')
    require(Counter(p['kind'] for p in NS.jl(md / 'positions.jsonl')) == dict(writer=8, control=6, reply=6), 'call kinds')
    for k, c in chains.items():
        seed = read(selection / 'runtime' / c['seed_file'])
        require(seed['snapshot_sha256'] == pilot['roots'][k]['snapshot_sha256'], 'A seed ' + k)
    movie = read(selection / 'runtime/seed_preference_change.json')
    require(len(movie['entries']) == 0 and len(movie['coverage_gaps']) == 5, 'actual movie seed: empty, five gaps')
    spec = M.ModelSpec(**{k: v for k, v in man['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__})
    native = M.NativeTokenizer(M.ModelSpec(**{**spec.__dict__, 'eos_token_id': tuple(spec.eos_token_id),
                                           'suppress_tokens': tuple(spec.suppress_tokens)}))
    gid = man['bindings']['Qwen35']['g_id']
    require(gid == interface['model_and_decode']['g_id'], 'model identity')
    skills = C.SupportSkills(bundle.skills())
    results = {}
    for name, ref in interface['cpu_entry_points']['plumbing_seals'].items():
        seal = Path(ref['seal'])
        summary, cost = read(seal / 'EXPORT_SUMMARY.json'), read(seal / 'cost.json')
        require(summary['result_kind'] == 'plumbing' and summary['final'], 'only final CPU plumbing for acceptance')
        require(summary['execution_code_sha'] == ex['head'] and summary['manifest_sha256'] == ex['manifest_file_sha256']
                and summary['bundle_sha256'] == ex['bundle']['sha256'], 'seal identity')
        for f in summary['files'].values():
            bound(dict(path=str(seal / f['path']), sha256=f['sha256']))
        ev = [e for p in sorted((seal / 'ledger').glob('LEDGER*.jsonl')) for e in NS.jl(p)]
        prev = None
        for i, e in enumerate(ev):
            require(e['seq'] == i and e['previous_event_sha256'] == prev
                    and e['manifest_sha256'] == ex['manifest_canonical_sha256']
                    and digest({k: v for k, v in e.items() if k != 'event_sha256'}) == e['event_sha256'], 'ledger chain')
            prev = e['event_sha256']
        require(prev == summary['ledger_head_sha256'], 'sealed ledger head')
        target = out / ('TRANSITIONS.' + name + '.json')
        require(BV.main(ex['bundle']['path'], md, seal.parent, seal, target) == 0, 'B transition replay failed')
        transition = read(target)
        require(transition['checks']['pilot_chain_order_and_roots']['detail']['actual'] == pilot['sequence'],
                'every A position actually attempted in order, not merely a prefix')
        W = NS.jl(seal / 'writers.private.jsonl')
        cells = NS.jl(seal / 'cells.private.jsonl')
        att = NS.jl(seal / 'attempts.private.jsonl')
        starts = [e for e in ev if e['event'] == 'ATTEMPT_START']
        require(len(starts) == len(att) == cost['physical_attempts'], 'physical attempts')
        n = Counter(e['request_sha256'] for e in starts)
        retries = sum(v - 1 for v in n.values())
        require(len(n) == 20 and retries == cost['retries'] and max(n.values()) <= 2, 'independent request/retry count')
        require(len({e['logical_id'] for e in starts}) == 20, 'all twenty logical positions')

        def check_call(messages, kind, call):
            ids, dec = native.chat_ids(messages), man['decode'][kind]
            mi = Q.physical_identity(gid, messages, ids, dec)
            require(call['model_input_sha256'] == mi and call['request_sha256'] == request_identity(call['logical_id'], mi),
                    'native model input and logical request identity')
            require(call['input_tokens'] == len(ids) and call.get('decode', dec) == dec, 'native length/decode')
            matches = [e for e in starts if e['request_sha256'] == call['request_sha256']]
            require(matches and all(e['model_input_sha256'] == mi and e['input_tokens'] == len(ids) for e in matches),
                    'actual ledger input binding')
            require(len(ids) <= man['caps']['input_cap'], 'native capacity')

        for w in W:
            selected = writers[w['blueprint_id']]
            sources = selected['legal_user_records']
            require(all(r['speaker'] == 'user' and r['owner_id'] == selected['owner'] and r['order'] < selected['cutoff']
                        and text_hash(r['original_text']) == r['original_text_sha256'] for r in sources), 'A lawful sources')
            require(w['delivered'] == [{k: r[k] for k in ('source_id', 'order', 'speaker', 'original_text_sha256')}
                                      for r in sources], 'delivered A source coordinates')
            messages = S2.writer_messages(w['previous_snapshot'], sources)
            require(w['messages'] == messages, 'Writer input from exact A source bytes')
            require(w['snapshot']['cutoff'] == selected['cutoff'], 'Writer cutoff')
            wire = w['wire']
            if wire is not None:
                require(wire['messages'] == messages and wire['input_ids'] == native.chat_ids(messages), 'Writer wire')
            else:
                require(w['transition'] == 'call_failed', 'missing wire only on injected call failure')
            # Failed calls have no returned wire; bind the reconstructed native input
            # directly to the preserved ATTEMPT_START, without inventing a response.
            call = w['call'] or next(e for e in starts if e['logical_id'] == SM.writer_position(w['blueprint_id']))
            check_call(messages, 'writer', call)
        bycell = {c['cell_id']: c for c in cells}
        for u in units:
            if u.policy == SM.STATE_BANK:
                continue
            chain = chains[u.notes['pilot_chain']]
            require(list(u.turns) == chain['user_turns'], 'unchanged A user requests')
            base = bundle.store(u.store_ref)
            h = C.History(u.owner, base=base,
                          live_id=lambda i, uid=u.unit_id: f'{uid}:u{i//2}' if i % 2 == 0 else f'{uid}:state_adaptive:a{i//2}')
            for t, query in enumerate(u.turns):
                c = bycell[u.notes['cells']['state_adaptive'][t]]
                require(c['status'] == 'completed', 'all six CPU reply positions')
                recent = h.recent(u.recent_turns)
                visible = max(len(h.turns) - u.recent_turns, 0)
                store = h.store(visible)
                source_units = {x.unit_id: x for x in store.units}
                selected_units = [source_units[sid] for sid, sha in c['history_read']]
                require(all(source_units[sid].original_text_sha256 == sha for sid, sha in c['history_read']), 'retrieved source bytes')
                cat, legal = C.catalog_text(len(base.units) + visible, skills.catalog(u.available_skill_ids))
                state_text = S2.render(c['state_snapshot'], count_tokens=native.count)
                control = C.control_messages(query, recent, cat, state_text=state_text, template='v2')
                require(control == c['control_messages'], 'complete Controller messages')
                action, reason = C.parse_action(c['controller_raw'], legal)
                route = C.resolve(action or ('MS' if 'MS' in legal else 'STOP'), memory_available=bool(len(base.units) + visible),
                                  skill_available=bool(skills.catalog(u.available_skill_ids)))
                require(route['arm'] == c['executed_route'], 'actual resolved route')
                skill, _ = skills.for_action(route['support'], u.available_skill_ids)
                packed = Packed(tuple(selected_units), (), (), 0) if route['memory'] else None
                reply = C.compose(query, packed, skill, situation=h.situation, recent=recent, state_text=state_text, template='v2')
                require(reply == c['reply_messages'], 'complete Generator messages: state/raw history/RS/recent/current query')
                check_call(control, 'control', c['calls']['control'])
                check_call(reply, 'reply', c['calls']['reply'])
                h.add('user', query)
                h.add('assistant', c['reply'])
        sums = {}
        for kind in ('writer', 'control', 'reply'):
            rows = [r for r in att if r['kind'] == kind]
            sums[kind] = dict(attempts=len(rows), input_tokens=sum(r.get('input_tokens', 0) or 0 for r in rows),
                              output_tokens=sum(r.get('output_tokens', 0) or 0 for r in rows))
            require(all(cost['by_kind'][kind][k] == v for k, v in sums[kind].items()), 'cost count/token sum')
        results[name] = dict(passed=True, synthetic=True, export_sha256=NS.sha(seal / 'EXPORT_SUMMARY.json'),
                             ledger_head_sha256=prev, physical_attempts=len(att), retries=retries,
                             writer_transitions=transition['writer_transitions'], by_kind=sums,
                             completed_positions=cost['positions']['completed'], reply_positions=len(cells),
                             actual_inputs_checked=20, transition_replay=dict(path=str(target), sha256=NS.sha(target)),
                             cpu_timing_fields=sorted({k for c in cells for k in c['timing_ns']}),
                             writer_timing_fields=sorted({k for w in W for k in w['timing_ns']}),
                             cost_note='CPU stand-in session clock is NOT GPU usage or model throughput; all raw timing retained',
                             time_arithmetic=check_cost(seal),
                             limitation=transition['limitation'])
    result = dict(protocol='naa-a-writer-pilot-acceptance-v1', passed=True, gpu_authorized=False,
                  interface=dict(path=a.interface, sha256=NS.sha(a.interface)), execution_head=ex['head'],
                  manifest_file_sha256=ex['manifest_file_sha256'], selection_unchanged=True, synthetic_plumbing=results,
                  scope='technical/source/input/cost acceptance only; protocol acceptance is not semantic correctness')
    (out / 'ACCEPTANCE.A.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(passed=True, plumbing={k: v['physical_attempts'] for k, v in results.items()})))


if __name__ == '__main__':
    main()
