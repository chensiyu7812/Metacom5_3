"""B verification of a state-aware candidate package and its CPU plumbing run (engineering only; no gold, no
evaluation file, no reply content is judged). Usage: b_state_verify.py BUNDLE MANIFEST_DIR RUN_ROOT EXPORT OUT"""
from collections import Counter
import json
from pathlib import Path
import sys

bundle, mdir, run, export, out = map(Path, sys.argv[1:6])
r, fail = {}, []


def check(name, ok, detail=None):
    r[name] = dict(ok=bool(ok), **({'detail': detail} if detail is not None else {}))
    if not ok:
        fail.append(name)


jl = lambda p: [json.loads(x) for x in open(p) if x.strip()]
plan = jl(bundle / 'plan.jsonl')
meta = json.loads((bundle / 'BUNDLE.json').read_text())
joint = json.loads((Path(meta['derived_from']['path']) / 'BUNDLE.json').read_text())
check('inherited_files_identical', all(meta['files_sha256'][n] == joint['files_sha256'][n]
                                       for n in meta['files_sha256'] if n != 'plan.jsonl'))
led = sorted((run / 'plumbing').glob('LEDGER*.jsonl')) or sorted((run / 'model').glob('LEDGER*.jsonl'))
ev = [e for f in led for e in jl(f)]
cnt = Counter(e['event'] for e in ev)
manifest = json.loads((mdir / 'MANIFEST.json').read_text())
check('all_positions_executed_once', cnt['ATTEMPT_RESULT'] == len(manifest['positions']) and not cnt['ATTEMPT_FAILED']
      and not cnt['TURN_FAILED'] and not cnt['UNIT_FAILED'], dict(cnt))
static = [p for p in manifest['positions'] if p['mode'] == 'static']
check('static_init_inputs_admitted', len(static) == cnt['STATE_INIT_DONE'] == sum(p['policy'] == 'state_init' for p in plan),
      dict(static=len(static), init_done=cnt['STATE_INIT_DONE']))
# smoke window covers every position kind, including a turn executed by reloaded objects
res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT'][:16]
kinds = Counter(('init' if e['unit_id'].startswith('state-init|') else 'live') + ':' + e['kind'] if e['kind'] == 'state'
                else e['kind'] for e in res)
later = [e for e in res if e['kind'] == 'reply' and e['turn'] > 0]
check('smoke_window_covers_all_kinds', all(kinds[k] for k in ('init:state', 'live:state', 'control', 'reply')) and later,
      dict(kinds=dict(kinds), reply_after_reload=len(later), smoke=[e['event'] for e in ev if e['event'].startswith('SMOKE')]))
eps = jl(run / ('plumbing_out' if (run / 'plumbing_out').exists() else 'model_out') / 'episodes.private.jsonl')
by = {}
for e in eps:
    by.setdefault(e['unit_id'], []).append(e)
rec_ok, chain_ok, bind_ok, seen_ok = [], [], [], []
for uid, rows in by.items():
    rows.sort(key=lambda e: e['turn'])
    for i, e in enumerate(rows):
        t = e['trace']
        rec_ok.append(t['recovery']['executed_by'] == 'objects rebuilt from disk for this turn'
                      and t['recovery']['history_turns'] == 2 * i and t['recovery']['state_live_turns'] == 2 * i)
        seen_ok.append(t['state']['state_sha256'] == t['recovery']['state_sha256'])
        if i:
            chain_ok.append(rows[i - 1]['trace']['state_update']['state_sha256'] == t['recovery']['state_sha256']
                            and rows[i - 1]['trace']['history_head'] == t['recovery']['history_head'])
        if i == 0:
            bind_ok.append(t['recovery']['state_sha256'] == t['state_init']['state_sha256'])
check('every_turn_executed_by_reloaded_objects', all(rec_ok) and len(rec_ok) == len(eps), len(rec_ok))
check('turn_state_is_previous_update_and_head', all(chain_ok) and len(chain_ok) == sum(len(v) - 1 for v in by.values()),
      len(chain_ok))
check('turn0_reads_shared_init_state', all(bind_ok) and len(bind_ok) == len(by), len(bind_ok))
check('delivered_state_equals_loaded_state', all(seen_ok))
arms = Counter((e['family'], e['policy'], e['trace']['decision']['arm']) for e in eps)
only_reads = [e for e in eps if e['policy'] == 'state_only' and e['trace']['memory_ids']]
fixed_no = [e for e in eps if e['policy'].startswith('state_fixed') and not e['trace']['decision']['memory']]
check('arm_reading_rules', not only_reads and not fixed_no, {f'{a}|{b}|{c}': n for (a, b, c), n in sorted(arms.items())})
p4_t2 = [e for e in eps if e['family'] == 'P4' and e['turn'] == 2 and e['policy'].startswith('state_fixed')]
check('p4_fixed_reads_live_records_after_reload',
      len(p4_t2) == 4 and all(any(':live:' in x for x in e['trace']['memory_ids']) for e in p4_t2),
      [sum(':live:' in x for x in e['trace']['memory_ids']) for e in p4_t2])
summ = json.loads((export / 'EXPORT_SUMMARY.json').read_text())
cost = json.loads((export / 'COST_RECEIPT.json').read_text())['state']
check('export_complete', summ['statuses'] == {'completed': sum(len(u['turns']) for u in plan if u['policy'] != 'state_init')}
      and 'snapshots' in summ['state_files'] and 'inits' in summ['state_files'], summ['statuses'])
check('state_costs_recorded', cost['init_calls'] == sum(len(u['turns']) for u in plan if u['policy'] == 'state_init')
      and cost['live_update_calls'] == meta['counts']['live_state_updates'] and cost['recovery_s']['n'] == len(eps),
      {k: cost[k] for k in ('init_calls', 'live_update_calls', 'recovery_s', 'live_persist_s', 'rendered_chars')})
out.write_text(json.dumps(dict(passed=not fail, failed=fail, checks=r), indent=1, default=str))
print(json.dumps(dict(passed=not fail, failed=fail), indent=1))
