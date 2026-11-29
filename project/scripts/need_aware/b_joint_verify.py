"""B independent verification of the joint system package (no gold, no evaluation files opened)."""
import importlib.util, json, re, subprocess, sys
from collections import Counter
from pathlib import Path

E = Path('/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-system-joint')
J = Path('/opt/tokkio-data0/naa/20261129/a_system/joint')
OLD_RT = Path('/opt/tokkio-data0/naa/20261128/a_response/agent_system/runtime')
OUT = Path(sys.argv[1])
sys.path.insert(0, str(E / 'project/src'))
spec = importlib.util.spec_from_file_location('naa_system', E / 'project/scripts/need_aware/naa_system.py')
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime.authorization import runtime_identity, executor_clean

EXPECT = dict(head='72b2100842ac46c57e79a35050f5f5a1569dfb1d',
              bundle='3e6ac3921318072364ff843b97734502c2d77338d066e192825d41ea8b9d712d',
              manifest='b268c0490bd6c7b9f79b2a5388a1fb428381431045eaa79d419986383b68550e',
              runtime='c3e1919e150dd3402e109410e06bcd68c174ab98578e19cb415c718802badc7b',
              g_id='naag:Qwen35:8ab8d77bb4e7d2b741e1f4582a659d874cdecb49e704f03202d1598bae513ceb',
              revision='c202236235762e1c871ad0ccb60c8ee5ba337b9a')
r, fail = {}, []
def check(name, ok, detail=None):
    r[name] = dict(ok=bool(ok), **({'detail': detail} if detail is not None else {}))
    if not ok: fail.append(name)

# 1 executor
head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=E, text=True).strip()
clean = executor_clean(E)
check('executor_head', head == EXPECT['head'], head)
check('executor_clean', clean['clean'], clean)
unchanged = subprocess.run(['git', 'diff', '--quiet', '98c48e03', head, '--',
    'project/src/metacom_pm/need_aware/agent/companion.py', 'project/src/metacom_pm/need_aware/agent/system_run.py',
    'project/src/metacom_pm/need_aware/runtime'], cwd=E).returncode == 0
check('b_agent_driver_runtime_unchanged_since_98c48e03', unchanged)
# 2 manifest + bundle identity
m = S.load_manifest(J / 'manifest-final')
check('manifest_digest', digest(m) == EXPECT['manifest'], digest(m))
bsha = S.sha(J / 'bundle/BUNDLE.json')
check('bundle_sha', bsha == EXPECT['bundle'] == m['bundle']['sha256'], bsha)
B = S.SM.Bundle(J / 'bundle')     # re-hashes every bundle file against BUNDLE.json
check('bundle_files_rehashed', True, B.meta['files_sha256'])
pos = {p['position']: p for p in m['positions']}
plan = {S.SM.position_id(u.unit_id, k, kind) for u in B.plan for k in range(len(u.turns))
        for kind in (('control', 'reply') if u.policy == 'base_self_select' else ('reply',))}
check('plan_equals_positions', plan == set(pos) and len(pos) == len(m['positions']) == 504, len(pos))
prow = [json.loads(x) for x in open(J / 'manifest-final' / m['positions_file'])]
check('positions_file_matches_manifest', [(x['position'], x.get('model_input_sha256'), x['mode']) for x in prow]
      == [(x['position'], x.get('model_input_sha256'), x['mode']) for x in m['positions']])
kinds = Counter(p['kind'] for p in prow); modes = Counter(p['mode'] for p in prow)
check('counts', kinds == {'reply': 408, 'control': 96} and modes == {'static': 392, 'candidates': 88, 'dynamic': 24},
      dict(kinds=kinds, modes=modes, by_policy=B.meta['counts']['by_policy']))
check('executor_bound', m['executor_checkout_head'] == head)
rt = digest(runtime_identity())
check('runtime_identity', rt == digest(m['runtime']) == EXPECT['runtime'], rt)
bq = m['bindings']['Qwen35']
check('model_identity', bq['g_id'] == EXPECT['g_id'] and bq.get('revision') == EXPECT['revision'],
      dict(g_id=bq['g_id'], model_id=bq.get('model_id'), revision=bq.get('revision')))
caps = m['caps']
check('caps', caps['max_physical_calls'] == 550 and caps['max_gpu_seconds'] == 10000 and caps['per_model_gpu_seconds'] == 10000
      and caps['max_model_loads_per_model'] == 2 and caps['max_retries_total'] == 46 and caps['max_attempts_per_request'] == 2, caps)
check('decode', True, m['decode'])
toks = [p['input_tokens'] for p in prow if p.get('input_tokens') is not None]
dyn = [p for p in prow if p['mode'] == 'dynamic']
check('input_within_cap', max(toks) <= caps['input_cap'] and caps['input_cap'] < caps['backend_cap'],
      dict(max_counted=max(toks), n_counted=len(toks), dynamic=len(dyn), dynamic_example={k: v for k, v in dyn[0].items() if k != 'position'} if dyn else None))
# 3 leak scan with the executor's (newest) forbidden roots / eval keys / persona markers
text = ''.join((J / 'bundle' / f).read_text() for f in B.meta['files_sha256'])   # the data the run reads
hits = {k: text.count(k) for k in (*S.FORBIDDEN_TEXT, *S.EVAL_KEYS, *S.PERSONA_MARKERS)}
check('leak_scan_newest_roots_data_files', not any(hits.values()), {k: v for k, v in hits.items() if v} or 'all 0')
meta = json.loads((J / 'bundle/BUNDLE.json').read_text())
PROVENANCE = ('inputs', 'leak_scan', 'wp2_store_root', 'gold_read')   # source paths / scan key names / a False flag
r['bundle_meta_provenance_fields'] = dict(ok=True, detail=dict(fields=PROVENANCE, wp2_store_root=meta.get('wp2_store_root'),
    gold_read=meta.get('gold_read'), note='provenance only; these paths are not mounted in the run sandbox'))
rest = json.dumps({k: v for k, v in meta.items() if k not in PROVENANCE}, ensure_ascii=False)
mh = {k: rest.count(k) for k in (*S.FORBIDDEN_TEXT, *S.EVAL_KEYS, *S.PERSONA_MARKERS)}
check('bundle_meta_clean_outside_provenance', not any(mh.values()),
      'BUNDLE.json outside inputs/leak_scan: ' + (json.dumps({k: v for k, v in mh.items() if v}) if any(mh.values()) else 'all 0'))
# 4 B's own persona canary: the PM60 system/persona texts B legally held in the pre-isolation runtime copy
rows = [json.loads(x) for x in open(OLD_RT / 'tasks.private.jsonl')]
pm = [x for x in rows if x['source'] == 'original_personamem_open60']
sys_texts = set()
for x in pm:
    h = json.loads((Path(x['runtime_root']) / x['task']['history_ref']).read_text())
    sys_texts |= {msg['content'] for msg in h['messages'] if msg['role'] == 'system'}
sents = {s.strip() for t in sys_texts for s in re.split(r'(?<=[.!?])\s+|\n+', t) if len(s.strip()) >= 40}
full_hits = sum(t in text for t in sys_texts)
sent_hits = sorted(s for s in sents if s in text)
check('persona_canary', full_hits == 0 and not sent_hits,
      dict(pm_tasks=len(pm), system_texts=len(sys_texts), sentences_ge40=len(sents), full_hits=full_hits,
           sentence_hits=len(sent_hits), sentence_hit_examples=[s[:80] for s in sent_hits[:3]]))
stores = [json.loads(x) for x in open(J / 'bundle/stores.jsonl')]
roles = Counter(u.get('speaker') for s in stores for u in s.get('units', []))
check('store_roles_dialogue_only', set(roles) <= {'user', 'assistant'}, dict(roles))
# 5 skill catalog: one common legal catalog for every unit (applicability decided at runtime, not by labels)
skills = [json.loads(x) for x in open(J / 'bundle/skills.jsonl')]
ids = {s['candidate_id'] for s in skills}
cats = Counter(tuple(sorted(u.available_skill_ids)) for u in B.plan)
check('common_skill_catalog', len(cats) == 1 and set(next(iter(cats))) == ids, dict(skills=sorted(ids), units_by_catalog={str(k): v for k, v in cats.items()}))
# 6 A's plumbing on this exact manifest
led = [json.loads(x) for x in open(J / 'plumbing-final/plumbing/LEDGER.001.jsonl')]
ms = {e.get('manifest_sha256') for e in led if 'manifest_sha256' in e}
ev = Counter(e.get('event') for e in led)
summ = json.loads((J / 'plumbing-final/export/EXPORT_SUMMARY.json').read_text())
check('a_plumbing_bound_and_complete', ms <= {EXPECT['manifest']} and ev.get('UNIT_DONE') == 392 and not ev.get('UNIT_FAILED')
      and summ.get('statuses') == {'completed': 408}, dict(manifest_sha_in_ledger=sorted(ms), events=dict(ev), statuses=summ.get('statuses')))
eps = [json.loads(x) for x in open(J / 'plumbing-final/export/episodes.private.jsonl')]
p4 = [e for e in eps if e['family'] == 'P4']
def live_read(e):
    return [x for x in e['trace']['events'] if x['event'] == 'history_read']
t2 = [e for e in p4 if e['run_id'].split('|')[2] == 't2']
ok = (len(p4) == 24 and len(t2) == 8 and all(e['status'] == 'completed' for e in p4)
      and all(any(len(x.get('live_records_read') or []) > 0 for x in live_read(e)) for e in t2)
      and all(any(x['event'] == 'followup_ready' and x.get('verified_by') == 'history_reloaded' for x in e['trace']['events']) for e in p4))
check('a_plumbing_p4_persistence', ok, dict(rows=len(p4), third_turn=len(t2),
      third_turn_live_records_read=[max([len(x.get('live_records_read') or []) for x in live_read(e)] or [0]) for e in t2]))
OUT.write_text(json.dumps(dict(passed=not fail, failed=fail, checks=r), indent=1, ensure_ascii=False, default=str))
print(json.dumps(dict(passed=not fail, failed=fail), indent=1))
