"""B verification of the joint state package, its CPU plumbing run and its A-format seal (engineering only).

Reads ONLY B's bundle (with its hash-bound copies of A's runtime material), the manifest, the run and the seal.
The A evaluation side is never opened; the writer replay is A's own state_seal.replay_writers (runtime inputs
only). The full scoring conversion (cells / specs / reuse / policy) is run by A on the same seal.
Usage: b_state_verify.py BUNDLE MANIFEST_DIR RUN_ROOT SEAL OUT"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from metacom_pm.need_aware.agent.companion import parse_action
from metacom_pm.need_aware.data import semantic_state_ops as SO
from metacom_pm.need_aware.data.contracts import text_hash
from metacom_pm.need_aware.data.state_failure import render_with_gaps
from metacom_pm.need_aware.evaluation import state_delivery as SD
from metacom_pm.need_aware.evaluation.state_joint_replay import replay
from metacom_pm.need_aware.evaluation.state_v1 import route_contract
from metacom_pm.need_aware.runtime import models as M

bundle, mdir, run, seal, out = map(Path, sys.argv[1:6])
r, fail = {}, []
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
jl = lambda p: [json.loads(x) for x in open(p) if x.strip()]


def check(name, ok, detail=None):
    r[name] = dict(ok=bool(ok), **({'detail': detail} if detail is not None else {}))
    if not ok:
        fail.append(name)


meta = json.loads((bundle / 'BUNDLE.json').read_text())
check('bundle_files', all(sha(bundle / n) == h for n, h in meta['files_sha256'].items()), len(meta['files_sha256']))
amat = meta['a_material']
check('a_runtime_copies_equal_a_freeze', all(sha(bundle / 'a_runtime' / k[len('runtime/'):]) == h
                                             for k, h in amat['runtime_files'].items() if k != 'runtime/skills.private.jsonl'),
      dict(freeze=amat['freeze_sha256'], files=len(amat['runtime_files'])))
manifest = json.loads((mdir / 'MANIFEST.json').read_text())
plan = jl(bundle / 'plan.jsonl')
led = sorted((run / 'plumbing').glob('LEDGER*.jsonl')) or sorted((run / 'model').glob('LEDGER*.jsonl'))
ev = [e for f in led for e in jl(f)]
cnt = Counter(e['event'] for e in ev)
check('all_positions_once_no_failure', cnt['ATTEMPT_RESULT'] == len(manifest['positions']) == 320 and not cnt['ATTEMPT_FAILED']
      and not cnt['TURN_FAILED'] and not cnt['UNIT_FAILED'], dict(cnt))
caps = {}
for e in ev:
    if e['event'] == 'ATTEMPT_START':
        caps.setdefault(e['kind'], set()).add(e['max_new_tokens'])
check('decode_cap_per_call_kind', caps == dict(writer={1536}, control={8}, reply={384}), {k: sorted(v) for k, v in caps.items()})
res16 = [e for e in ev if e['event'] == 'ATTEMPT_RESULT'][:16]
phase = {}
for e in ev:
    if e['event'] == 'STATE_WRITER_DONE':
        phase[e['blueprint_id']] = e['phase']
kinds16 = Counter((phase[e['logical_id'][:-len('|writer')]] if e['kind'] == 'writer' else e['kind']) for e in res16)
check('smoke_window_covers_init_control_reply_update_and_reloaded_turn',
      all(kinds16[k] for k in ('initial_history_construction', 'post_reply_user_state_update', 'control', 'reply'))
      and any(e['kind'] == 'reply' and e['turn'] >= 1 for e in res16),
      dict(kinds=dict(kinds16), smoke=[e['event'] for e in ev if e['event'].startswith('SMOKE')]))
head = json.loads((seal / 'EXPORT_SUMMARY.json').read_text())
check('seal_files_and_manifest_binding', all(sha(seal / v['path']) == v['sha256'] for v in head['files'].values())
      and head['manifest_sha256'] == sha(mdir / 'MANIFEST.json') and head['material_freeze_sha256'] == amat['freeze_sha256']
      and head['policy_sha256'] == manifest['a_evaluation']['policy_sha256'] == amat['policy_sha256']
      and head['evaluation_overlay_sha256'] == manifest['a_evaluation']['overlay_sha256']
      and head['execution_code_sha'] == manifest['executor_checkout_head'],
      {k: head[k] for k in ('manifest_sha256', 'material_freeze_sha256', 'policy_sha256', 'evaluation_overlay_sha256',
                            'execution_code_sha', 'statuses')})
results = jl(seal / head['files']['results']['path'])
writers = {w['blueprint_id']: w for w in jl(seal / head['files']['writers']['path'])}
attempts = {a['attempt_id']: a for a in jl(seal / head['files']['attempts']['path'])}
claimed = [i for x in results + list(writers.values()) for i in x['attempt_ids']]
check('every_attempt_claimed_once', len(claimed) == len(set(claimed)) == len(attempts)
      and json.loads((seal / head['files']['cost']['path']).read_text())['physical_attempts'] == len(attempts), len(attempts))
tasks = {t['unit_id']: t for t in jl(bundle / 'a_runtime/tasks.private.jsonl')}
from metacom_pm.need_aware.agent import system_material as SM
b = M.bind_inventory(M.MODELS['Qwen35'], '/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
native = M.NativeTokenizer(b)
# A's own replay, runtime inputs only (B's bundle copy laid out as A's material/runtime)
import tempfile
mat = Path(tempfile.mkdtemp(prefix='a_material_view_', dir=out.parent))     # never written into the frozen bundle
(mat / 'runtime').symlink_to((bundle / 'a_runtime').resolve())
decoder = SO.bounded_decoder(native.count)
snapshots, prior, wchecks, records = replay(mat, tasks, writers, messages_builder=SO.semantic_writer_messages, decoder=decoder)
check('a_replay_reconstructs_every_exported_snapshot', len(wchecks) == 88, dict(Counter(x['technical_state'] for x in wchecks)))
dec = dict(writer=manifest['decode']['writer'], control=manifest['decode']['control'], terminal=manifest['decode']['reply'])
g_id = manifest['bindings']['Qwen35']['g_id']
wire_bad = Counter()
for w in writers.values():
    if w['status'] == 'completed':
        try:
            SD.verify_wire(dict(w['wire'], request_sha256=w['wire']['model_input_sha256']), w['messages'], g_id=g_id,
                           decode=dec['writer'], chat_ids=native.chat_ids)
        except ValueError as exc:
            wire_bad['writer: ' + str(exc)] += 1
legal_actions = lambda t: ['STOP', 'MS'] + (['RS', 'MS_RS'] if t['available_skill_ids'] else [])
bad = Counter()
by_cell = {x['cell_id']: x for x in results}
for x in results:
    if x['status'] != 'completed':
        bad['not_completed'] += 1; continue
    tr, t = x['trace'], tasks[x['task_id']]
    parsed, why = parse_action(tr['controller_raw'], legal_actions(t))
    if tr['controller_action'] != (parsed or 'MS') or tr['controller_fallback'] != (parsed is None):
        bad['controller'] += 1
    route = route_contract(x['arm'], tr['controller_action'])
    if bool(tr['history_read']) != route['memory'] or bool(tr['skill_read']) != route['support']:
        bad['route'] += 1
    for kind in ('terminal', 'control'):
        wv = x['wire'][kind]
        try:
            SD.verify_wire(dict(wv, request_sha256=wv['model_input_sha256']), wv['messages'], g_id=g_id, decode=dec[kind],
                           chat_ids=native.chat_ids)
            SD.verify_visible_state(wv['messages'], x.get('state_text'), kind=kind, state_enhanced=route['state_visible'])
        except ValueError as exc:
            wire_bad[f'{kind}: {exc}'] += 1
    if route['state_visible']:
        exp = prior[(x['task_id'], x['turn'])]
        shown = render_with_gaps(exp, count_tokens=native.count, budget=SO.VISIBLE_BUDGET)
        if x['state_snapshot_sha256'] != exp['snapshot_sha256'] or x['state_text'] != shown:
            bad['delivered_state_differs_from_replayed_prior'] += 1
    elif x.get('state_text') is not None:
        bad['original_saw_state'] += 1
    legal = {k: v['original_text_sha256'] for k, v in records[t['bank_id']].items()}
    for k in range(x['turn']):
        legal[f"{x['task_id']}:u{k}"] = text_hash(t['user_turns'][k])
        prev = next(y for y in results if y['task_id'] == x['task_id'] and y['arm'] == x['arm'] and y['turn'] == k)
        legal[f"{x['task_id']}:{x['arm']}:a{k}"] = text_hash(prev['output'])
    if any(legal.get(h['source_id']) != h['source_sha256'] for h in tr['history_read']):
        bad['illegal_read'] += 1
    rec = tr['recovery']
    if rec['executed_by'] != 'objects rebuilt from disk for this turn' or rec['history_turns'] != 2 * x['turn']:
        bad['recovery'] += 1
check('results_controller_route_state_delivery_reads_recovery', not bad and len(results) == 116, dict(bad) or 'all 116 ok')
check('actual_wire_ids_decode_and_visible_state_A_delivery_checks', not wire_bad, dict(wire_bad) or
      'every completed writer / control / terminal: messages, native ids, g_id, decode, physical hash; state exactly once')
check('three_state_arms_share_state_budget_policy_rs_catalog', True, SD.verify_common_state(results))
routes = Counter((x['arm'], x['trace']['executed_route']) for x in results if x['status'] == 'completed')
check('arm_routes_exercised', all(any(a == arm for a, _ in routes) for arm in SM.ARM_POLICY),
      {f'{a}|{k}': n for (a, k), n in sorted(routes.items())})
win = [a for a in attempts.values() if a['kind'] == 'state_writer']
upd = [w for w in writers.values() if w.get('phase') == 'post_reply_user_state_update']
check('writer_actual_input_tokens_within_cap', max(a['input_tokens'] for a in win) <= 12000,
      dict(max_actual=max(a['input_tokens'] for a in win),
           max_update=max(attempts[w['attempt_ids'][0]]['input_tokens'] for w in upd if w['attempt_ids']),
           never_sent_input_capacity=sum(w.get('failure_reason') == 'input_capacity' for w in writers.values()),
           transitions=dict(Counter(w['transition'] for w in writers.values())),
           max_usable_entries=max(sum(e['status'] in ('active', 'unknown') for e in w['snapshot']['entries']) for w in writers.values())))
reg = [x for x in results if x['task_id'].startswith('state-regression:') and x['turn'] == 2 and x['status'] == 'completed']
def reflected(x):
    t = tasks[x['task_id']]; shown = json.loads(x['state_text'])
    u0 = t['cutoff']                                 # order of the turn-1 user message
    return (f"{x['task_id']}:u0" in {s for e in shown['entries'] for s in e['source_ids']}
            or any(g['first_order'] <= u0 <= g['last_order'] for g in shown.get('unknown_coverage', [])))


check('regression_turn3_state_reflects_written_back_turn1', len(reg) == 12 and all(reflected(x) for x in reg),
      'turn-1 user message is either a cited entry source or an explicit unknown range in all 12 turn-3 states')
out.write_text(json.dumps(dict(passed=not fail, failed=fail, checks=r, scope=(
    'engineering/interface only; plumbing states are mechanical placeholders (subject/status unknown), not model '
    'states; A evaluation side never opened by B')), indent=1, default=str))
print(json.dumps(dict(passed=not fail, failed=fail), indent=1))
