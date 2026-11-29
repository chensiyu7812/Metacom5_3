#!/usr/bin/env python3
"""NAA base full-Agent development experiment (2026-11-29 decision, section 3): CPU preparation + bounded run.

  rule-stats     visible_rule choice distribution on the 272 exposed development tasks and the 84 contracts
  bundle         the runtime bundle: legal stores / vectors / query vectors / skills / frozen plan (the ONLY data
                 the run reads); leak scan; sidecar (J06 registry mapping, P4 construction notes) kept OUTSIDE it
  manifest       static request hashes of every deterministic position, self-select candidates, dynamic
                 positions, native-token statistics, worst-case GPU estimate, caps (a manifest is never approval)
  sandbox-check  canary negative test of the exact bubblewrap sandbox the job uses
  launcher       write RUN.sh / JOB.sh for one approved run (sandboxed, sequential, never relaunches)
  run            execute (--plumbing: CPU stand-in; model: approval + sandbox + guards required)
  export         per-cell predictions + episodes + cost receipt, sealed read-only, for A's scorer
B never opens an evaluation file; scoring is A's.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_agent as NA  # noqa: E402

from metacom_pm.need_aware.agent import companion as C  # noqa: E402
from metacom_pm.need_aware.agent import system_material as SM  # noqa: E402
from metacom_pm.need_aware.agent import system_run as SR  # noqa: E402
from metacom_pm.need_aware.agent import user_state as US  # noqa: E402
from metacom_pm.need_aware.data.contracts import RuntimeTask, digest  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import requests as Q  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
APPROVAL_PROTOCOL = 'naa-system-approval-v1'
MANIFEST_PROTOCOL = 'naa-system-manifest-v1'
PRERUN_PROTOCOL = 'naa-system-prerun-receipt-v1'
LOCK = '/opt/tokkio-data0/tokkio_projects/pmrl1-validation/limited-g0e-exclusive.lock'
# Must be invisible inside the run sandbox (evaluation, gold, supervision, raw private histories, other homes).
FORBIDDEN = ('/opt/tokkio-data0/naa/20261128/a_response', '/opt/tokkio-data0/naa/20261127',
             '/opt/tokkio-data0/naa/20261128/a_v11', '/opt/tokkio-data0/tokkio_runs', '/home',
             '/opt/tokkio-data0/naa/20261129/a_system/system_release/evaluation',
             '/opt/tokkio-data0/naa/20261129/a_system/supervision_repair',
             '/opt/tokkio-data0/naa/20261129/a_system/isolation')
# Text scan of bundle bytes: concrete private roots (a user's message may legitimately mention some /home/x path)
FORBIDDEN_TEXT = tuple(p for p in FORBIDDEN if p != '/home') + ('/home/tokkio',)
# Evaluation-side JSON keys / file names (natural words such as "gold" in a dialogue are not keys)
EVAL_KEYS = ('"needs_stratum', 'DEMAND_STRATA', 'EVALSPEC', '"reference_answer"', '"correct_answer"', '"gold"',
             '"gold_', '"stratum": "', '"official_reference', '"personal_fact_references"')
PERSONA_MARKERS = ('short_persona', 'expanded_persona', '"persona"', 'You are an AI assistant helping a user with the following persona')
RATES = dict(prefill_tok_s=5298., decode_tok_s=21.17, load_s=43., teardown_s=10.)   # measured (WP2/W3)


def jl(p):
    return SM.jl(p)


def sha(p):
    return NA.file_sha(p)


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


# ------------------------------------------------------------------ rule-stats
def cmd_rule_stats(a):
    from metacom_pm.rl1v3.journal.joint_policies import visible_rule
    dev = [json.loads(x) for x in Path(a.dev_tasks).read_text().splitlines() if x.strip()]
    rows = [json.loads(x) for x in Path(a.contracts).read_text().splitlines() if x.strip()]
    per = []
    for t in dev:
        per.append(dict(set='dev272', task_id=t['task_id'], owner=t['persona_group'], rule=visible_rule(t['user_query'])))
    for r in rows:
        q = SM.as_obj(r['task'])['user_query'] if 'task' in r else SM.as_obj(r['current'])['query']
        per.append(dict(set='PM60' if 'task' in r else 'J06', task_id=r['task_id'], owner=r['owner'], rule=visible_rule(q),
                        rs_available=bool(r['available_skill_ids'])))
    def dist(s):
        return dict(Counter(x['rule'] for x in per if x['set'] == s))
    out = dict(protocol='naa-visible-rule-stats-v1', utc=now(), rule='rl1v3.journal.joint_policies.visible_rule (unchanged)',
               inputs=dict(dev_tasks=dict(path=a.dev_tasks, sha256=sha(a.dev_tasks), n=len(dev)),
                           contracts=dict(path=a.contracts, sha256=sha(a.contracts), n=len(rows))),
               distribution={s: dist(s) for s in ('dev272', 'PM60', 'J06')},
               memory_requested={s: sum(x['rule'] in ('MS', 'MS_RS') for x in per if x['set'] == s) for s in ('dev272', 'PM60', 'J06')},
               missed_retrieval_candidates=dict(
                   dev272=sum(x['rule'] in ('STOP', 'RS') for x in per if x['set'] == 'dev272'),
                   definition=('rule did not request Memory on a PersonaMem development task (every one is posed against '
                               "the owner's history; W4-0: U0 110/272 vs No-memory 67/272). A candidate, not an error: "
                               'whether history was needed per task is judged by A with the counterfactual results')),
               rs_requested_without_available_skill=sum(x['rule'] in ('RS', 'MS_RS') and not x.get('rs_available', True)
                                                        for x in per if x['set'] == 'PM60'),
               note=('Choice frequencies are behaviour, not accuracy. J06 rows are cross-tabulated with the frozen strata '
                     'by A only; B never reads the strata.'), gold_read=False)
    NA.jdump(Path(a.out) / 'RULE_STATS.json', out)
    NA.jsonl(Path(a.out) / 'rule_decisions.private.jsonl', per)
    print(json.dumps({k: out[k] for k in ('distribution', 'memory_requested', 'missed_retrieval_candidates')}, indent=2))


# ------------------------------------------------------------------ bundle
def _qwen_files_ok(binding):
    names = ('tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja', 'vocab.json', 'merges.txt')
    for n in names:
        if sha(Path(binding.path) / n) != binding.files_sha256[n]:
            raise SystemExit('tokenizer/template file differs from the model inventory: ' + n)
    return {n: binding.files_sha256[n] for n in names}


def cmd_bundle(a):
    from metacom_pm.need_aware.agent.retrieval import BGE_QUERY_PREFIX, BGEEncoder, EmbeddingCache, RetrievalSpec
    from metacom_pm.need_aware.data.history import HistoryResolver
    from metacom_pm.need_aware.memory.writer import MemoryWriter, StoreCache, write_for_task
    from metacom_pm.rl1v3 import contracts as K
    from metacom_pm.rl1v3.io import canonical_json, decode_contract
    from metacom_pm.rl1v3.sources import source_registry as S
    t0 = time.monotonic()
    out, side = Path(a.out), Path(a.sidecar)
    if out.exists() or side.exists():
        raise SystemExit('bundle/sidecar output exists: a new identity needs a new directory')
    rows = jl(a.contracts)
    skills = jl(a.skills)
    if len(rows) != 84 or len(skills) != 1:
        raise SystemExit('expected the 84 frozen contracts and the single J06 RS procedure')
    for s in skills:
        for k in ('reading_text', 'applicability', 'procedure', 'stop_conditions', 'source_refs', 'adaptation_delta',
                  'root_cause_scope'):
            if isinstance(s.get(k), str) and s[k][:1] in '"[{':
                s[k] = json.loads(s[k])
        if not s['legally_available_independent_of_applicability'] or s['professional_approval'] is not False:
            raise SystemExit('skill availability/approval flags changed')
        if sha(a.tip35) != s['source_sha256']:
            raise SystemExit('RS procedure source bytes differ from its bound TIP35 document')
    catalog = {s['candidate_id'] for s in skills}
    if any(set(r['available_skill_ids']) != catalog for r in rows):
        raise SystemExit('all 84 contracts must share the same legal skill catalog; applicability is decided later')
    # ---- PM60: the WP2 legal stores, proven equal by a deterministic rebuild from A's runtime copy
    wp2 = Path(a.wp2_store_root)
    tmap = {json.loads(x)['task_id']: json.loads(x)['store_id'] for x in NA.store_map(wp2).read_text().splitlines()}
    cache = StoreCache(wp2 / 'stores')
    emb = EmbeddingCache(wp2 / 'embeddings', RetrievalSpec().dense_model)
    resolver, writer = HistoryResolver(a.pm_runtime_root), MemoryWriter()
    stores, vectors, pm, j06, sidecar, pools = {}, {}, [], [], [], []
    persona_texts = []
    for r in rows:
        if 'task' not in r:
            continue
        t = RuntimeTask.from_dict(SM.as_obj(r['task']))
        rebuilt = write_for_task(resolver, writer, t)
        previous = cache.get(tmap[t.task_id])
        # F3 changes file/store identity when the hidden-system exclusion hash is
        # removed. Reuse vectors only after exact equality of all legal units.
        if ([u.to_dict() for u in rebuilt.units] != [u.to_dict() for u in previous.units]
                or any(getattr(rebuilt,k)!=getattr(previous,k)
                       for k in ('owner_id','source_family','cutoff','situation'))):
            raise SystemExit('legal PM records differ from frozen WP2 supply: ' + t.task_id)
        store = rebuilt
        vec = emb.load(previous)
        if vec is None:
            raise SystemExit('no cached B1 vectors for ' + t.task_id)
        if t.current_messages:
            raise SystemExit('PM60 contract with current-session messages: recent-window rule must be revisited')
        stores[store.store_id], vectors[store.store_id] = store, vec
        hist = json.loads((Path(a.pm_runtime_root) / t.history_ref).read_text())
        if hist.get('schema_version') != 'naa-legal-history-v2':
            raise SystemExit('new system bundle requires F3 isolated legal history')
        persona_texts += [m['content'] for m in hist['messages'] if m['role'] == 'system']
        pm.append(dict(task_id=t.task_id, owner=t.persona_group, store_ref=store.store_id, query=t.user_query,
                       available_skill_ids=list(r['available_skill_ids']), cutoff_coordinate=t.cutoff,
                       history_sha256=t.history_sha256, excluded=[x['reason'] for x in store.excluded]))
    # ---- J06: AsOf registry + original envelopes
    registry = S.load(a.registry)
    env_sha = sha(a.envelopes)
    envelopes = {e['task_id']: e for e in jl(a.envelopes)}
    enc = BGEEncoder(a.encoder, threads=a.threads)
    for r in rows:
        if 'task' in r:
            continue
        if r['source_envelope_sha256'] != env_sha:
            raise SystemExit('A contract bound to different envelopes')
        e = envelopes[r['task_id']]
        prefix_d = SM.as_obj(r['availability_prefix']); cur = SM.as_obj(r['current'])
        # A's isolated runtime keeps the AsOf metadata, omitting natural-current
        # anchor text. The original envelope remains a CPU legality source only.
        if (any(e['actual_prefix'].get(k)!=v for k,v in prefix_d.items())
                or cur['query'] != e['visible_task']['query']
                or cur['task_id'] != e['visible_task']['task_id']):
            raise SystemExit('A contract differs from the original envelope: ' + r['task_id'])
        if cur['query'] != '\n'.join(x['text'] for x in cur['turns']):
            raise SystemExit('J06 query is not its visible turns')
        prefix = decode_contract(K.PrefixSpec, canonical_json(e['actual_prefix']))
        if prefix.runtime_sha256 != e['asof_runtime_sha256']:
            raise SystemExit('AsOf prefix runtime identity differs')
        store, side_rows, pool = SM.j06_store(registry, prefix, r['owner'])
        legal_file = Path(r['legal_history']['path'])
        if sha(legal_file) != r['legal_history']['sha256']:
            raise SystemExit('A legal J06 pool changed')
        legal = jl(legal_file) if legal_file.suffix == '.jsonl' else json.loads(legal_file.read_text())['records']
        expected = {(x['session'],x['coordinates']['source_turn_index']):x for x in legal}
        if len(expected) != len(store.units):raise SystemExit('J06 legal pool size differs')
        for u,source in zip(store.units,side_rows):
            record=expected[(source['session_id'],source['turn_index'])]
            if (record['original_text'] != u.original_text or record['original_text_sha256'] != u.original_text_sha256
                    or record['speaker'] != u.speaker or record['coordinates']['original_turn_index'] != source['original_turn_index']):
                raise SystemExit('J06 original text/coordinates differ')
        if store.store_id not in vectors:
            vecs = enc.encode([u.original_text for u in store.units])
            vectors[store.store_id] = {u.unit_id: v for u, v in zip(store.units, vecs)}
        stores[store.store_id] = store
        sidecar += [dict(x, task_id=r['task_id']) for x in side_rows]
        pools.append(dict(pool, task_id=r['task_id'], owner=r['owner']))
        j06.append(dict(task_id=r['task_id'], owner=r['owner'], store_ref=store.store_id, query=cur['query'],
                        available_skill_ids=list(r['available_skill_ids']), cutoff_coordinate=prefix.cutoff_rank))
    # ---- P4 constructed persistence episodes on existing legal histories (fixed order rule, no outputs)
    episodes, notes = [], []
    pm_owner_first = []
    for t in sorted(pm, key=lambda x: x['task_id']):
        if t['owner'] not in [x['owner'] for x in pm_owner_first]:
            pm_owner_first.append(t)
    j_owner_first = []
    for t in sorted(j06, key=lambda x: x['task_id']):
        if t['owner'] not in [x['owner'] for x in j_owner_first]:
            j_owner_first.append(t)
    for s in SM.P4_SCRIPTS:
        base = (pm_owner_first if s['base'] == 'pm' else j_owner_first)[s['base_index']]
        episodes.append(dict(episode_id=s['episode_id'], owner=base['owner'], store_ref=base['store_ref'],
                             turns=list(s['turns']), available_skill_ids=list(base['available_skill_ids']),
                             cutoff_coordinate=base['cutoff_coordinate'], covers=s['covers'], base_task_id=base['task_id']))
        notes.append(dict(episode_id=s['episode_id'], base_task_id=base['task_id'], owner=base['owner'], covers=s['covers'],
                          constructed=True, user_turns=list(s['turns']),
                          note='B-constructed scripted user turns over an existing legal history; A freezes the '
                               'evaluation contract before outputs; not a benchmark'))
    units, counts = SM.build_plan(pm, j06, episodes)
    if (counts['terminals'], counts['control_calls']) != (408, 96):
        raise SystemExit('plan differs from the decision: ' + json.dumps(counts))
    # ---- query vectors for every request text the plan can issue (live units are encoded in-run)
    texts = sorted({q for u in units for q in u.turns})
    qv = dict(zip(texts, enc.encode([BGE_QUERY_PREFIX + q for q in texts])))
    # ---- write
    out.mkdir(parents=True); side.mkdir(parents=True)
    NA.jsonl(out / 'plan.jsonl', [u.__dict__ for u in units])
    NA.jsonl(out / 'stores.jsonl', [dict(store_ref=k, store=v.to_dict()) for k, v in sorted(stores.items())])
    NA.jsonl(out / 'vectors.jsonl', [dict(store_ref=k, vectors=v) for k, v in sorted(vectors.items())])
    NA.jsonl(out / 'query_vectors.jsonl', [dict(text=k, vector=v) for k, v in sorted(qv.items())])
    NA.jsonl(out / 'skills.jsonl', skills)
    # ---- leak scan of exactly the bytes the run can read
    blob = b''.join((out / n).read_bytes() for n in SM.BUNDLE_FILES)
    units_all = [u for s in stores.values() for u in s.units]
    scan = dict(system_role_units=sum(u.speaker == 'system' for u in units_all),
                persona_markers={m: blob.count(m.encode()) for m in PERSONA_MARKERS},
                system_profile_texts_checked=len(persona_texts),
                system_profile_text_hits=sum(1 for p in persona_texts if p[:400].encode() in blob),
                forbidden_paths={p: blob.count(p.encode()) for p in FORBIDDEN_TEXT},
                evaluation_keys={k: blob.count(k.encode()) for k in EVAL_KEYS})
    scan['passed'] = (not scan['system_role_units'] and not any(scan['persona_markers'].values())
                      and not scan['system_profile_text_hits'] and not any(scan['forbidden_paths'].values())
                      and not any(scan['evaluation_keys'].values()))
    if not scan['passed']:
        raise SystemExit('bundle leak scan failed: ' + json.dumps(scan))
    bge = Path(a.encoder)
    meta = dict(version=SM.BUNDLE_VERSION, material=SM.MATERIAL_VERSION, plan=SM.PLAN_VERSION, utc=now(),
                files_sha256={n: sha(out / n) for n in SM.BUNDLE_FILES}, counts=counts,
                stores=dict(total=len(stores), pm=len({t['store_ref'] for t in pm}), j06=len({t['store_ref'] for t in j06})),
                inputs={k: dict(path=str(v), sha256=sha(v)) for k, v in dict(contracts=a.contracts, skills=a.skills,
                        envelopes=a.envelopes, tip35=a.tip35, registry_sources=Path(a.registry) / 'sources.jsonl',
                        registry_meta=Path(a.registry) / 'registry.json').items()},
                wp2_store_root=str(wp2), registry_version=registry.version,
                encoder=dict(path=str(bge), model=RetrievalSpec().dense_model,
                             files_sha256={p.name: sha(p) for p in sorted(bge.iterdir()) if p.is_file()}),
                retrieval=C.B1_SPEC.identity, budget=C.B1_BUDGET, recent_turns=SM.RECENT_TURNS, leak_scan=scan,
                j06_pools=dict(Counter(p['legal_session_count'] for p in pools)),
                pm_excluded=dict(Counter(x for t in pm for x in t['excluded'])),
                b1_identity_note=('same B1 ranking/packing spec as WP3/W4-0 over the same legal pool (one-shot tasks have '
                                  'no current-session messages, so the recent window excludes nothing); evidence tokens '
                                  'are counted with the Qwen native tokenizer only (W4-0 used max(Qwen, Gemma)), so '
                                  'deliveries can differ slightly: a new identity, not the W4-0 input'),
                cpu_seconds=round(time.monotonic() - t0, 1), gold_read=False)
    NA.jdump(out / 'BUNDLE.json', meta)
    NA.jsonl(side / 'j06_registry_map.private.jsonl', sidecar)
    NA.jsonl(side / 'j06_legal_pools.jsonl', pools)
    NA.jsonl(side / 'p4_construction_notes.jsonl', notes)
    NA.jdump(side / 'SIDECAR.json', dict(bundle_sha256=sha(out / 'BUNDLE.json'), files={p.name: sha(p) for p in side.iterdir()},
                                         note='mapping and construction notes for A; never mounted into the run'))
    print(json.dumps(dict(bundle_sha256=sha(out / 'BUNDLE.json'), counts=counts, leak_scan=scan['passed'],
                          j06_pools=meta['j06_pools'], cpu_seconds=meta['cpu_seconds']), indent=2))


# ------------------------------------------------------------------ manifest
class _Probe(Exception):
    pass


def probe(unit, bundle, native, skills, binding, decodes):
    """Static request hashes of turn 0 (and the self-select candidates) without any model call."""
    base = bundle.store(unit.store_ref)

    def agent_with(control):
        cap = {}
        def gen(msgs):
            cap['reply'] = msgs
            raise _Probe()
        mem = C.Memory(native.count, C.B1_BUDGET, vectors=bundle.vectors(unit.store_ref),
                       query_vectors=bundle.query_vectors())
        ag = C.CompanionAgent(C.History(unit.owner, base=base), gen, mem, skills=skills,
                              available_skill_ids=unit.available_skill_ids, policy=unit.policy,
                              recent_turns=unit.recent_turns, control=control, cutoff_coordinate=unit.cutoff_coordinate)
        return ag, cap

    def ident(msgs, decode):
        ids = native.chat_ids(msgs)
        return Q.physical_identity(binding['g_id'], msgs, ids, decode), len(ids), digest(msgs)

    rows, q = [], unit.turns[0]
    if unit.policy != 'base_self_select':
        ag, cap = agent_with(None)
        try:
            ag.step(q)
        except _Probe:
            pass
        mi, n, ms = ident(cap['reply'], decodes['reply'])
        rows.append(dict(position=SM.position_id(unit.unit_id, 0, 'reply'), unit_id=unit.unit_id, turn=0, kind='reply',
                         mode='static', model_input_sha256=mi, input_tokens=n, messages_sha256=ms))
    else:
        ctrl = {}
        def control_probe(msgs):
            ctrl['msgs'] = msgs
            return dict(text='')
        ag, cap = agent_with(control_probe)
        try:
            ag.step(q)
        except _Probe:
            pass
        mi, n, ms = ident(ctrl['msgs'], decodes['control'])
        rows.append(dict(position=SM.position_id(unit.unit_id, 0, 'control'), unit_id=unit.unit_id, turn=0,
                         kind='control', mode='static', model_input_sha256=mi, input_tokens=n, messages_sha256=ms))
        catalog = skills.catalog([s for s in unit.available_skill_ids if s in skills.records]) if skills else []
        legal = C.catalog_text(len(base.units), catalog)[1]
        cands = {}
        for act in legal:
            ag, cap = agent_with(lambda m, act=act: dict(text=act))
            try:
                ag.step(q)
            except _Probe:
                pass
            mi, n, _ = ident(cap['reply'], decodes['reply'])
            cands[act] = dict(model_input_sha256=mi, input_tokens=n)
        rows.append(dict(position=SM.position_id(unit.unit_id, 0, 'reply'), unit_id=unit.unit_id, turn=0, kind='reply',
                         mode='candidates', candidates=sorted({c['model_input_sha256'] for c in cands.values()}),
                         candidate_actions={k: v['model_input_sha256'] for k, v in cands.items()},
                         input_tokens=max(c['input_tokens'] for c in cands.values()), legal_actions=list(legal)))
    for k in range(1, len(unit.turns)):
        if unit.policy == 'base_self_select':
            rows.append(dict(position=SM.position_id(unit.unit_id, k, 'control'), unit_id=unit.unit_id, turn=k,
                             kind='control', mode='dynamic', input_tokens=None))
        rows.append(dict(position=SM.position_id(unit.unit_id, k, 'reply'), unit_id=unit.unit_id, turn=k, kind='reply',
                         mode='dynamic', input_tokens=None))
    return rows


def runtime_identity():
    from metacom_pm.need_aware.runtime.authorization import runtime_identity as rid
    return rid()


def cmd_manifest(a):
    t0 = time.monotonic()
    bundle = SM.Bundle(a.bundle)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    tok_files = _qwen_files_ok(b)
    native = M.NativeTokenizer(b)
    decodes = dict(reply=b.decode(SM.OPEN_MAX_NEW_TOKENS), control=b.decode(C.CONTROL_MAX_NEW_TOKENS))
    binding = {**b.__dict__, 'g_id': b.g_id}
    skills = C.SupportSkills(bundle.skills())
    positions = []
    for u in bundle.plan:
        positions += probe(u, bundle, native, skills, binding, decodes)
    counts = dict(bundle.meta['counts'], positions_static=sum(p['mode'] == 'static' for p in positions),
                  positions_candidates=sum(p['mode'] == 'candidates' for p in positions),
                  positions_dynamic=sum(p['mode'] == 'dynamic' for p in positions))
    if len(positions) != counts['logical_positions'] or len({p['position'] for p in positions}) != len(positions):
        raise SystemExit('position count / uniqueness')
    known = [p['input_tokens'] for p in positions if p['kind'] == 'reply' and p['input_tokens']]
    ctrl = [p['input_tokens'] for p in positions if p['kind'] == 'control' and p['input_tokens']]
    dyn_reply = max(known) + 2 * (SM.OPEN_MAX_NEW_TOKENS + 256)          # + recent exchange, bounded
    dyn_ctrl = max(ctrl) + 2 * (SM.OPEN_MAX_NEW_TOKENS + 256)
    def cost(n, new):
        return n / RATES['prefill_tok_s'] + new / RATES['decode_tok_s']
    per = []
    for p in positions:
        n = p['input_tokens'] or (dyn_reply if p['kind'] == 'reply' else dyn_ctrl)
        per.append(cost(n, decodes[p['kind']]['max_new_tokens']))
    caps = dict(max_physical_calls=a.max_physical_calls, max_gpu_seconds=a.gpu_seconds, per_model_gpu_seconds=a.gpu_seconds,
                max_attempts_per_request=2, max_retries_total=a.max_physical_calls - len(positions),
                max_model_loads_per_model=a.max_loads, load_seconds=900, request_seconds=120, consecutive_failure_stop=3,
                smoke_calls=16, smoke_max_length_stops=16, teardown_seconds=10,
                input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
    worst = (sum(per) + caps['max_retries_total'] * max(per) + a.max_loads * (RATES['load_s'] + RATES['teardown_s'])
             + len(positions) * a.cpu_overhead_s)
    out.mkdir(parents=True)
    NA.jsonl(out / 'positions.jsonl', positions)
    manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, utc=now(),
                    scope=('NAA base full-Agent development comparison (2026-11-29 decision section 3): PM60 x 4, '
                           'J06-24 x 6, P4 x 2 x 3 turns; base Qwen3.5-9B; open cap 384'),
                    bundle=dict(path=str(Path(a.bundle).resolve()), sha256=sha(Path(a.bundle) / 'BUNDLE.json')),
                    model_order=['Qwen35'], bindings={'Qwen35': {**binding, 'decode': decodes['reply']}},
                    checkpoints={'Qwen35': NA.checkpoint_headers(b)}, tokenizer_files_sha256=tok_files,
                    decode=decodes, runtime=runtime_identity(), caps=caps, counts=counts,
                    positions_file='positions.jsonl', positions_sha256=sha(out / 'positions.jsonl'),
                    positions=[{k: p.get(k) for k in ('position', 'mode', 'model_input_sha256', 'candidates')}
                               for p in positions],
                    versions=dict(companion=C.COMPANION_VERSION, control=C.CONTROL_VERSION, run=SR.SYSTEM_RUN_VERSION,
                                  material=SM.MATERIAL_VERSION, plan=SM.PLAN_VERSION, bundle=SM.BUNDLE_VERSION,
                                  request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION),
                    executor_checkout_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    order_rule='bundle plan order (groups by digest of group id; arms rotated per group)')
    manifest['scope_sha256'] = digest({k: manifest[k] for k in ('positions_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', manifest)
    def pct(v, q):
        return NA.pct(v, q) if v else None
    est = dict(manifest_sha256=digest(manifest), counts=counts, caps=caps,
               input_tokens=dict(reply=dict(p50=pct(known, .5), p95=pct(known, .95), max=max(known)),
                                 control=dict(p50=pct(ctrl, .5), p95=pct(ctrl, .95), max=max(ctrl)),
                                 dynamic_reply_bound=dyn_reply, dynamic_control_bound=dyn_ctrl),
               by_unit_family={f: dict(Counter(p['mode'] for p in positions if p['unit_id'].split('|')[0].startswith(
                   'p4-') == (f == 'P4'))) for f in ('P4', 'one-shot')},
               worst_case_gpu_s=round(worst), basis=dict(RATES, every_reply_at_cap=SM.OPEN_MAX_NEW_TOKENS,
                                                         retries_at_max=caps['max_retries_total'],
                                                         cpu_overhead_s_per_position=a.cpu_overhead_s),
               cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'MATERIALIZE_SUMMARY.json', est)
    print(json.dumps({k: est[k] for k in ('manifest_sha256', 'counts', 'input_tokens', 'worst_case_gpu_s')}, indent=2))


def load_manifest(d):
    d = Path(d)
    m = json.loads((d / 'MANIFEST.json').read_text())
    if m.get('protocol') != MANIFEST_PROTOCOL or m.get('authorized') is not False:
        raise SystemExit('not a system manifest (a manifest is never an authorization)')
    if sha(d / m['positions_file']) != m['positions_sha256']:
        raise SystemExit('positions file differs from manifest')
    return m


# ------------------------------------------------------------------ sandbox
def bwrap_argv(*, exec_root, bundle, manifest_dir, run_root, extra_ro=(), python=None, model_paths=(), encoder=None):
    py = Path(python or sys.executable)
    prefix = Path(subprocess.check_output([str(py), '-c', 'import sys;print(sys.prefix)'], text=True).strip())
    base = Path(subprocess.check_output([str(py), '-c', 'import sys;print(sys.base_prefix)'], text=True).strip())
    git_common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=exec_root, text=True).strip())
    if not git_common.is_absolute():
        git_common = (Path(exec_root) / git_common).resolve()
    argv = ['bwrap', '--die-with-parent', '--unshare-ipc', '--unshare-net', '--unshare-uts',
            '--proc', '/proc', '--dev-bind', '/dev', '/dev', '--tmpfs', '/tmp']
    for p in ('/usr', '/lib', '/lib64', '/bin', '/sbin', '/etc', '/sys'):
        if Path(p).exists():
            argv += ['--ro-bind', p, p]
    ro = [prefix, base, Path(exec_root), git_common, Path(bundle), Path(manifest_dir), *map(Path, model_paths),
          *([Path(encoder)] if encoder else []), *map(Path, extra_ro)]
    for p in [*map(Path, model_paths), *([Path(encoder)] if encoder else [])]:
        # HF cache snapshots are symlinks into ../blobs: bind the real target directories too (model data only)
        for f in Path(p).iterdir():
            if f.is_symlink():
                ro.append(f.resolve().parent)
    seen = set()
    for p in ro:
        p = Path(p).resolve()
        if str(p) in seen:
            continue
        seen.add(str(p))
        argv += ['--ro-bind', str(p), str(p)]
    Path(run_root).mkdir(parents=True, exist_ok=True)
    argv += ['--bind', str(Path(run_root).resolve()), str(Path(run_root).resolve())]
    if Path(LOCK).exists():
        argv += ['--bind', LOCK, LOCK]
    return argv


def sandbox_env(run_root, exec_root):
    r = str(Path(run_root).resolve())
    env = dict(PATH='/usr/bin:/bin', HOME=r + '/home', PYTHONPATH=str(Path(exec_root) / 'project/src'),
               PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', HF_HUB_OFFLINE='1',
               TRANSFORMERS_OFFLINE='1', TMPDIR=r + '/tmp', TMP=r + '/tmp', TEMP=r + '/tmp', HF_HOME=r + '/cache',
               HF_HUB_CACHE=r + '/cache/hub', TRANSFORMERS_CACHE=r + '/cache/tf', XDG_CACHE_HOME=r + '/cache',
               TORCH_HOME=r + '/cache/torch', TORCHINDUCTOR_CACHE_DIR=r + '/cache/inductor',
               TRITON_CACHE_DIR=r + '/cache/triton', CUDA_CACHE_PATH=r + '/cache/cuda',
               PYTHONPYCACHEPREFIX=r + '/cache/pyc', CUDA_VISIBLE_DEVICES='', NAA_SANDBOX='bwrap-v1')
    return env


def in_sandbox_checks():
    visible = [p for p in FORBIDDEN if os.path.exists(p)]
    return dict(sandbox=os.environ.get('NAA_SANDBOX'), forbidden_visible=visible,
                passed=os.environ.get('NAA_SANDBOX') == 'bwrap-v1' and not visible)


def cmd_sandbox_check(a):
    """Canary negative test: plant a canary outside the whitelist, then try to read it and every forbidden root
    from inside the exact sandbox; also prove the bundle is readable there."""
    run_root = Path(a.run_root)
    canary = Path(a.canary_dir) / 'CANARY_SHOULD_NOT_BE_READABLE.txt'
    canary.parent.mkdir(parents=True, exist_ok=True)
    token = hashlib.sha256(os.urandom(16)).hexdigest()
    canary.write_text(token)
    argv = bwrap_argv(exec_root=ROOT, bundle=a.bundle, manifest_dir=a.manifest_dir, run_root=run_root,
                      model_paths=[M.MODELS['Qwen35'].path], encoder=NA.BGE_PATH)
    probe_code = ('import json,os,sys\n'
                  'paths=json.loads(sys.argv[1]);res={}\n'
                  'for p in paths:\n'
                  '    try:\n        open(p).read(1); res[p]="READABLE"\n'
                  '    except Exception as e:\n        res[p]=type(e).__name__\n'
                  'res["bundle_readable"]=os.path.exists(sys.argv[2]+"/BUNDLE.json")\n'
                  'res["model_readable"]=os.path.exists(sys.argv[3]+"/config.json")\n'
                  'print(json.dumps(res))\n')
    targets = [str(canary), *[p + '/x' for p in FORBIDDEN],
               '/opt/tokkio-data0/naa/20261128/a_response/agent_system/evaluation/specs.private.jsonl',
               '/opt/tokkio-data0/naa/20261128/a_response/development_frozen/evaluation',
               '/opt/tokkio-data0/naa/20261128/a_response/joint_release/FREEZE.json']
    env = sandbox_env(run_root, ROOT)
    cmd = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--',
           sys.executable, '-c', probe_code, json.dumps(targets), str(Path(a.bundle).resolve()), M.MODELS['Qwen35'].path]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    res = json.loads(p.stdout) if p.returncode == 0 else dict(error=p.stderr[-2000:])
    outside = open(canary).read() == token
    passed = (p.returncode == 0 and outside and all(v != 'READABLE' for k, v in res.items() if k.startswith('/'))
              and res.get('bundle_readable') and res.get('model_readable'))
    canary.unlink()
    # the real model path's own checks, executed inside the same sandbox (read-only nvidia-smi queries, an
    # instantaneous lock acquire/release, git HEAD + cleanliness, runtime identity); no GPU memory is touched
    guard_code = ('import fcntl,json,os,subprocess,sys\n'
                  'sys.path.insert(0,sys.argv[3])\n'
                  'from metacom_pm.need_aware.runtime.backend import safe_storage_guard,safe_device_guard\n'
                  'from metacom_pm.need_aware.runtime.authorization import executor_clean,runtime_identity\n'
                  'from metacom_pm.need_aware.data.contracts import digest\n'
                  'r={}\n'
                  'r["storage"]=bool(safe_storage_guard(sys.argv[1]))\n'
                  'r["device"]=safe_device_guard(initial=True)\n'
                  'f=open(sys.argv[2],"a");fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(f,fcntl.LOCK_UN);r["lock"]=True\n'
                  'r["head"]=subprocess.check_output(["git","rev-parse","HEAD"],cwd=sys.argv[4],text=True).strip()\n'
                  'r["clean"]=executor_clean(sys.argv[4])\n'
                  'r["runtime_sha256"]=digest(runtime_identity())\n'
                  'import metacom_pm;r["code"]=metacom_pm.__file__\n'
                  'print(json.dumps(r))\n')
    for d in ('tmp', 'home', 'cache'):
        (run_root / d).mkdir(parents=True, exist_ok=True)
    g = subprocess.run([*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir',
                        str(ROOT / 'project'), '--', sys.executable, '-c', guard_code, str(run_root.resolve()), LOCK,
                        str(ROOT / 'project/src'), str(ROOT)], capture_output=True, text=True, timeout=120)
    from metacom_pm.need_aware.runtime.authorization import runtime_identity as _rid
    guards = json.loads(g.stdout) if g.returncode == 0 else dict(error=g.stderr[-2000:])
    outside_head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    guards_ok = (g.returncode == 0 and guards['storage'] and guards['lock'] and guards['head'] == outside_head
                 and guards['runtime_sha256'] == digest(_rid()) and Path(guards['code']).resolve().is_relative_to(ROOT))
    passed = bool(passed) and bool(guards_ok)
    out = dict(protocol='naa-sandbox-canary-v1', utc=now(), passed=bool(passed), canary_readable_outside=outside,
               inside=res, inside_guards=guards, guards_passed=bool(guards_ok), argv_sha256=digest(argv), argv=argv,
               scope=('filesystem namespace (bubblewrap, same uid): only the whitelisted paths exist in the run; '
                      'network namespace empty. Not a separate OS account; the host PID namespace is kept so the GPU '
                      'device guard can recognise its own process.'))
    NA.jdump(Path(a.out), out)
    print(json.dumps(dict(passed=out['passed'], inside=res), indent=2))
    if not passed:
        raise SystemExit(1)


# ------------------------------------------------------------------ admission + run
def executor_clean(root):
    from metacom_pm.need_aware.runtime.authorization import executor_clean as ec
    return ec(root)


def admit(manifest, approval, bundle_meta_sha, root):
    from metacom_pm.rl1v3.generator.limited_run import require
    require(approval.get('protocol') == APPROVAL_PROTOCOL, 'approval protocol (older approvals cannot transfer)')
    require(approval.get('authorized') is True, 'no explicit authorization')
    require(approval.get('manifest_sha256') == digest(manifest), 'approval bound to a different manifest')
    require(approval.get('bundle_sha256') == bundle_meta_sha == manifest['bundle']['sha256'], 'bundle identity')
    caps = manifest['caps']
    for k in ('max_physical_calls', 'max_gpu_seconds'):
        require(isinstance(approval.get(k), (int, float)) and 0 < approval[k] <= caps[k], 'approved ' + k)
    require(approval.get('per_model_gpu_seconds', caps['per_model_gpu_seconds']) <= caps['per_model_gpu_seconds'],
            'approved per-model seconds')
    require(approval.get('max_model_loads', 2) <= caps['max_model_loads_per_model'], 'approved loads')
    require(approval.get('models') == ['Qwen35'], 'approved model labels')
    require(approval.get('g_id') == manifest['bindings']['Qwen35']['g_id'], 'approved model identity')
    require(bool(approval.get('researcher')) and bool(approval.get('decision_evidence')), 'researcher evidence missing')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(approval.get('executor_checkout_head') == head == manifest['executor_checkout_head'], 'executor HEAD')
    clean = executor_clean(root)
    require(clean['clean'], 'executor checkout not clean (tracked, untracked or ignored executable files): ' +
            json.dumps(clean))
    rt = runtime_identity()
    require(approval.get('runtime_sha256') == digest(manifest['runtime']) == digest(rt), 'runtime/dependency identity')
    for side in ('b', 'a'):
        r = (approval.get('prerun_receipts') or {}).get(side)
        require(bool(r) and Path(r['path']).is_file() and sha(r['path']) == r['sha256'], f'{side.upper()} pre-run receipt')
    return approval


def cmd_run(a):
    from metacom_pm.need_aware.runtime.backend import NAAHFBackend, PlumbingBackend
    from metacom_pm.need_aware.runtime.ledger import Ledger
    manifest = load_manifest(a.manifest_dir)
    bundle = SM.Bundle(a.bundle)
    bsha = sha(Path(a.bundle) / 'BUNDLE.json')
    if bsha != manifest['bundle']['sha256']:
        raise SystemExit('bundle differs from manifest')
    msha = digest(manifest)
    full = {p['position']: p for p in manifest['positions']}
    if len(full) != len(manifest['positions']):
        raise SystemExit('duplicate positions')
    units = bundle.plan
    if {p for u in units for p in u.positions()} != set(full):
        raise SystemExit('bundle plan and manifest positions differ')
    b = M.ModelSpec(**{k: v for k, v in manifest['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__})
    b = M.ModelSpec(**{**b.__dict__, 'eos_token_id': tuple(b.eos_token_id), 'suppress_tokens': tuple(b.suppress_tokens)})
    if b.g_id != manifest['bindings']['Qwen35']['g_id']:
        raise SystemExit('binding identity')
    run_root = Path(a.run_root).resolve()
    if a.plumbing:
        approval = dict(models=['Qwen35'], max_physical_calls=manifest['caps']['max_physical_calls'],
                        max_gpu_seconds=manifest['caps']['max_gpu_seconds'], _sha256='plumbing-no-approval')
        native = M.NativeTokenizer(b)
        ledger = Ledger(run_root / 'plumbing', manifest_sha256=msha)
        fails = set(a.inject_failure or [])
        from metacom_pm.need_aware.runtime.backend import declared_decodes
        factory = lambda label, **kw: PlumbingBackend(manifest['bindings'][label], fail_on=fails,
                                                      decodes=declared_decodes(manifest))
        enc = _encoder(bundle) if not a.no_encoder else None
        summary = SR.run(manifest, approval, ledger, factory, units=units, bundle=bundle, out=run_root / 'plumbing_out',
                         native=native, encoder=enc, result_kind='plumbing')
        print(json.dumps(summary, indent=2)); return
    # ---- real model path: refuse before ANY device census, lock, byte read or worker spawn
    from metacom_pm.need_aware.runtime.authorization import refuse_without
    approval = refuse_without(a.approval)
    sb = in_sandbox_checks()
    if not sb['passed']:
        raise SystemExit('refused: model run must execute inside the whitelisted sandbox: ' + json.dumps(sb))
    import metacom_pm
    if not Path(metacom_pm.__file__).resolve().is_relative_to(ROOT):
        raise SystemExit('refused: code imported from outside the frozen executor checkout')
    admit(manifest, approval, bsha, ROOT)
    approval['_sha256'] = digest(approval)
    from metacom_pm.rl1v3.generator import limited_run as L
    from metacom_pm.need_aware.runtime.backend import safe_device_guard, safe_storage_guard
    import fcntl
    safe_storage_guard(run_root)
    with open(LOCK, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)            # never queue behind / preempt another GPU job
        safe_device_guard(initial=True)
        ledger = Ledger(run_root / 'model', manifest_sha256=msha)
        t0 = time.monotonic()
        files = NA.verify_model_bytes(manifest['bindings']['Qwen35'], t0 + 1800)   # all 13 incl. tokenizer/template
        ledger.add('MODEL_BYTES_VERIFIED', model_label='Qwen35', files=files, cpu_seconds=time.monotonic() - t0)
        ledger.add('ADMISSION', sandbox=sb, executor_head=approval['executor_checkout_head'],
                   runtime_sha256=approval['runtime_sha256'], bundle_sha256=bsha, approval_sha256=approval['_sha256'],
                   code_root=str(Path(metacom_pm.__file__).resolve().parent))
        native = M.NativeTokenizer(b)
        enc = _encoder(bundle)
        def factory(label, *, deadline, guard_bound_s):
            return NAAHFBackend(ROOT, manifest['bindings'][label], manifest, run_root / 'worker' / f'{label}-{int(time.time())}',
                                deadline, guard_bound_s=guard_bound_s)
        summary = SR.run(manifest, approval, ledger, factory, units=units, bundle=bundle, out=run_root / 'model_out',
                         native=native, encoder=enc, guard=lambda: safe_storage_guard(run_root), result_kind='model')
    print(json.dumps(summary, indent=2))


def _encoder(bundle):
    from metacom_pm.need_aware.agent.retrieval import BGEEncoder
    enc = bundle.meta['encoder']
    for n, h in enc['files_sha256'].items():
        if sha(Path(enc['path']) / n) != h:
            raise SystemExit('encoder file differs from the bundle binding: ' + n)
    return BGEEncoder(enc['path'], threads=4)


# ------------------------------------------------------------------ export (+ seal, cost receipt)
def cmd_export(a):
    from metacom_pm.need_aware.runtime.ledger import Ledger
    manifest = load_manifest(a.manifest_dir)
    bundle = SM.Bundle(a.bundle)
    kind = a.kind
    root = Path(a.run_root)
    ledger = Ledger(root / ('model' if kind == 'model' else 'plumbing'), manifest_sha256=digest(manifest))
    ep_path = root / ('model_out' if kind == 'model' else 'plumbing_out') / 'episodes.private.jsonl'
    eps = jl(ep_path) if ep_path.exists() else []
    out = Path(a.out)
    if out.exists():
        raise SystemExit('export exists (immutable)')
    out.mkdir(parents=True)
    by_task = {(e['unit_id'], e['turn']): e for e in eps}
    failed = {(e['unit_id'], e['turn']) for e in ledger.events if e['event'] == 'TURN_FAILED'}
    cells, rows_all = defaultdict(list), []
    for u in bundle.plan:
        if u.policy == SM.STATE_INIT:            # producer passes are not terminals; reported in the state files
            continue
        for k in range(len(u.turns)):
            e = by_task.get((u.unit_id, k))
            status = 'completed' if e else 'failed' if (u.unit_id, k) in failed else 'not_executed'
            row = dict(task_id=u.task_ids[k], unit_id=u.unit_id, family=u.family, group=u.group, policy=u.policy, turn=k,
                       constructed=u.constructed, status=status, run_id=e['run_id'] if e else None,
                       request_sha256=e['request_sha256'] if e else None, output=e['reply'] if e else None,
                       finish_reason=e['trace']['generator_call'].get('finish_reason') if e else None,
                       executed_arm=e['trace']['decision']['arm'] if e else None, result_kind=kind)
            cells[f'{u.family}|{u.policy}'].append(row); rows_all.append(row)
    files = {}
    for cell, rows in sorted(cells.items()):
        p = out / f"predictions.{cell.replace('|', '.')}.jsonl"
        NA.jsonl(p, rows)
        files[cell] = dict(path=p.name, sha256=sha(p), rows=len(rows), completed=sum(r['status'] == 'completed' for r in rows))
    NA.jsonl(out / 'episodes.private.jsonl', eps)
    extra = {}
    if any(u.policy == SM.STATE_INIT for u in bundle.plan):
        extra = export_state(root / ('model_out' if kind == 'model' else 'plumbing_out'), out)
    receipt = cost_receipt(ledger, eps, manifest)
    NA.jdump(out / 'COST_RECEIPT.json', receipt)
    summary = dict(protocol='naa-system-export-v1', result_kind=kind, final=bool(a.final), utc=now(),
                   manifest_sha256=digest(manifest), bundle_sha256=sha(Path(a.bundle) / 'BUNDLE.json'),
                   ledger_head_sha256=ledger.prev, files=files, episodes=dict(path='episodes.private.jsonl',
                   sha256=sha(out / 'episodes.private.jsonl'), rows=len(eps)),
                   cost_receipt_sha256=sha(out / 'COST_RECEIPT.json'), state_files=extra,
                   statuses=dict(Counter(r['status'] for r in rows_all)), gold_read=False,
                   scoring='A only; arm names are present here, blind review packets are built by A')
    NA.jdump(out / 'EXPORT_SUMMARY.json', summary)
    for p in out.iterdir():
        os.chmod(p, 0o444)
    print(json.dumps(dict(statuses=summary['statuses'], files=len(files), receipt={k: receipt[k] for k in (
        'physical_calls', 'gpu_seconds_total', 'loads', 'failures')}), indent=2))


def _dist(v):
    v = [x for x in v if x is not None]
    if not v:
        return None
    s = sorted(v)
    return dict(n=len(s), p50=round(statistics.median(s), 3), p95=round(s[min(len(s) - 1, int(.95 * len(s)))], 3),
                max=round(s[-1], 3), total=round(sum(s), 3))


def cost_receipt(ledger, eps, manifest):
    ev = ledger.events
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT']
    by_kind = defaultdict(list)
    for e in res:
        by_kind[e.get('kind', '?')].append(e)
    timing = defaultdict(lambda: defaultdict(list))
    fallbacks = Counter()
    for e in eps:
        t, cell = e['trace']['timing_ns'], f"{e['family']}|{e['policy']}"
        for k in ('state_render', 'decision', 'memory', 'skill_and_compose', 'generation_wall', 'write', 'reload',
                  'state_update', 'to_reply', 'terminal_without_state_update', 'terminal_total', 'first_visible'):
            if k in t:
                timing[cell][k].append(t[k] / 1e9 if t.get(k) is not None else None)
        if e['trace'].get('recovery'):
            timing[cell]['recovery'].append(e['trace']['recovery']['timing_ns']['total'] / 1e9)
        d = e['trace']['decision']
        if d['policy'] in C.SELF_SELECT:
            fallbacks[f"{cell}|{d.get('parse_failure') or 'parsed'}"] += 1
    return dict(protocol='naa-system-cost-receipt-v1', manifest_sha256=digest(manifest),
                physical_calls=ledger.physical_calls(), gpu_seconds_total=round(ledger.gpu_seconds(), 1),
                loads=dict(ledger.model_loads()), failures=sum(e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID') for e in ev),
                exhausted=sum(e['event'] == 'EXHAUSTED' for e in ev), turn_failed=sum(e['event'] == 'TURN_FAILED' for e in ev),
                stops=[e for e in ev if e['event'] in ('GLOBAL_STOP', 'MODEL_STOP')],
                smoke=[e for e in ev if e['event'] in ('SMOKE_PASSED', 'SMOKE_FAILED')],
                by_kind={k: dict(calls=len(v), length_stops=sum(x['finish_reason'] == 'length' for x in v),
                                 input_tokens=_dist([x['input_tokens'] for x in v]),
                                 output_tokens=_dist([x['output_tokens'] for x in v]),
                                 generation_s=_dist([x['generation_ns'] / 1e9 for x in v if x.get('generation_ns')]),
                                 first_token_s=_dist([x['first_token_latency_ns'] / 1e9 for x in v
                                                      if x.get('first_token_latency_ns')]))
                         for k, v in by_kind.items()},
                end_to_end_s_by_cell={c: {k: _dist(v) for k, v in d.items()} for c, d in sorted(timing.items())},
                self_select_parse=dict(fallbacks), state=state_cost(ev, eps),
                timing_scope=('worker generation + internal first-token observation; terminal_total = need decision '
                              '(incl. control call) + memory read/index + skill + compose + generation + write + reload '
                              'inside the supervisor; not a client network round trip'))


# ------------------------------------------------------------------ state-aware candidate (2026-11-29, on fb7aee61)
STATE_PROBE_OF = {'state_only': 'fixed_STOP', 'state_fixed_MS': 'fixed_MS', 'state_fixed_MS_RS': 'fixed_MS_RS',
                  'state_adaptive': 'base_self_select'}
STATE_RENDER_TOKENS_BOUND = US.RENDER_MAX_CHARS // 2        # >= 2 characters per native token (bound, not estimate)
STATE_NOTES_TOKENS_BOUND = US.MAX_ACTIVE * 60 + 200          # notes shown to the producer (30 words + id/meta each)


def cmd_state_bundle(a):
    """Derived bundle: the joint2 legal stores / vectors / query vectors / skills byte-for-byte, a new plan."""
    src, out = Path(a.from_bundle), Path(a.out)
    if out.exists():
        raise SystemExit('bundle output exists: a new identity needs a new directory')
    joint = SM.Bundle(src)
    sub = lambda p: set(json.loads(Path(p).read_text())['task_ids']) if p else None
    pm, j06 = sub(a.pm_tasks), sub(a.j06_tasks)
    stores = {u.store_ref: joint.store(u.store_ref) for u in joint.plan}
    units, counts = SM.build_state_plan(joint.plan, stores, chunk_chars=US.CHUNK_CHARS, pm_tasks=pm, j06_tasks=j06)
    out.mkdir(parents=True)
    import shutil
    for n in SM.BUNDLE_FILES:
        if n != 'plan.jsonl':
            shutil.copyfile(src / n, out / n)
            if sha(out / n) != joint.meta['files_sha256'][n]:
                raise SystemExit('copied bundle file differs: ' + n)
    NA.jsonl(out / 'plan.jsonl', [u.__dict__ for u in units])
    plan_bytes = (out / 'plan.jsonl').read_bytes()
    scan = dict(persona_markers={m: plan_bytes.count(m.encode()) for m in PERSONA_MARKERS},
                forbidden_paths={p: plan_bytes.count(p.encode()) for p in FORBIDDEN_TEXT},
                evaluation_keys={k: plan_bytes.count(k.encode()) for k in EVAL_KEYS},
                inherited_files_leak_scan=joint.meta['leak_scan']['passed'])
    scan['passed'] = (scan['inherited_files_leak_scan'] and not any(scan['persona_markers'].values())
                      and not any(scan['forbidden_paths'].values()) and not any(scan['evaluation_keys'].values()))
    if not scan['passed']:
        raise SystemExit('derived bundle leak scan failed: ' + json.dumps(scan))
    meta = {k: joint.meta[k] for k in ('material', 'encoder', 'retrieval', 'budget', 'recent_turns', 'registry_version')}
    meta.update(version=SM.BUNDLE_VERSION, plan=SM.STATE_PLAN_VERSION, utc=now(), counts=counts,
                files_sha256={n: sha(out / n) for n in SM.BUNDLE_FILES}, leak_scan=scan,
                derived_from=dict(path=str(src.resolve()), bundle_sha256=sha(src / 'BUNDLE.json')),
                subsets=dict(pm_tasks=dict(path=a.pm_tasks, sha256=sha(a.pm_tasks)) if a.pm_tasks else 'all',
                             j06_tasks=dict(path=a.j06_tasks, sha256=sha(a.j06_tasks)) if a.j06_tasks else 'all'),
                state=dict(version=US.STATE_VERSION, update=US.UPDATE_VERSION, chunk_chars=US.CHUNK_CHARS,
                           render_max_chars=US.RENDER_MAX_CHARS, max_active=US.MAX_ACTIVE,
                           producer='the frozen generator with the reply decode; user messages only'),
                joint2_pairs=SM.JOINT2_PAIRS, gold_read=False)
    NA.jdump(out / 'BUNDLE.json', meta)
    print(json.dumps(dict(bundle_sha256=sha(out / 'BUNDLE.json'), counts=counts, leak_scan=scan['passed']), indent=2))


def throughput(ledger_dir):
    """Actual rates from a sealed run ledger (B's own joint2 run): prefill tok/s, decode tok/s, per-call overhead."""
    ev = [json.loads(x) for f in sorted(Path(ledger_dir).glob('LEDGER*.jsonl')) for x in open(f)]
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT' and e.get('generation_ns') and e.get('first_token_latency_ns')]
    pre = [e['input_tokens'] / (e['first_token_latency_ns'] / 1e9) for e in res if e['input_tokens'] >= 1000]
    dec = [(e['output_tokens'] - 1) / ((e['generation_ns'] - e['first_token_latency_ns']) / 1e9) for e in res
           if e['output_tokens'] >= 32]
    gpu = max(e.get('session_elapsed_s', 0) for e in ev)
    gen = sum(e['generation_ns'] for e in res) / 1e9
    load = [e['measurement']['supervisor_load_ns'] / 1e9 for e in ev if e['event'] == 'LOAD_OK']
    tear = [e['teardown_s'] for e in ev if e['event'] == 'MODEL_SESSION_END']
    per_kind = defaultdict(list)
    for e in res:
        fam = 'P4' if e['unit_id'].startswith('p4-') else 'J06' if e['unit_id'].startswith('jtask') else 'PM60'
        per_kind[(fam, e['kind'])].append(e['output_tokens'])
    return dict(source=str(ledger_dir), results=len(res), prefill_tok_s=round(statistics.median(pre), 1),
                decode_tok_s=round(statistics.median(dec), 3), load_s=round(max(load), 1) if load else None,
                teardown_s=round(max(tear), 2) if tear else None,
                overhead_s_per_call=round((gpu - gen - sum(load) - sum(tear)) / len(res), 3),
                output_tokens_median={f'{f}|{k}': statistics.median(v) for (f, k), v in sorted(per_kind.items())})


def cmd_state_manifest(a):
    from metacom_pm.need_aware.agent import user_state as US_
    t0 = time.monotonic()
    bundle = SM.Bundle(a.bundle)
    if bundle.meta.get('plan') != SM.STATE_PLAN_VERSION:
        raise SystemExit('not a state-plan bundle')
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    tok_files = _qwen_files_ok(b)
    native = M.NativeTokenizer(b)
    decodes = dict(reply=b.decode(SM.OPEN_MAX_NEW_TOKENS), control=b.decode(C.CONTROL_MAX_NEW_TOKENS))
    binding = {**b.__dict__, 'g_id': b.g_id}
    skills = C.SupportSkills(bundle.skills())
    note_tokens = native.count(C.STATE_CONTROL_NOTE)
    positions = []
    for u in bundle.plan:
        if u.policy == SM.STATE_INIT:
            store = bundle.store(u.store_ref)
            chunks = US_.chunk_units(US_.user_units(store), u.notes['chunk_chars'])
            if [[c[0].order, c[-1].order] for c in chunks] != u.notes['chunk_orders']:
                raise SystemExit('state init chunking differs from the bundle plan')
            empty = US_.UserState(owner_id=store.owner_id, store_id=store.store_id)
            for k, ch in enumerate(chunks):
                msgs = US_.update_messages(empty, ch)
                ids = native.chat_ids(msgs)
                row = dict(position=SM.position_id(u.unit_id, k, 'state'), unit_id=u.unit_id, turn=k, kind='state',
                           chunk_messages=len(ch))
                if k == 0:
                    row.update(mode='static', model_input_sha256=Q.physical_identity(binding['g_id'], msgs, ids,
                               decodes['reply']), input_tokens=len(ids), messages_sha256=digest(msgs))
                else:
                    row.update(mode='dynamic', input_tokens=None, input_tokens_bound=len(ids) + STATE_NOTES_TOKENS_BOUND)
                positions.append(row)
            continue
        twin = SM.Unit(**{**u.__dict__, 'policy': STATE_PROBE_OF[u.policy]})
        rows = {(r['turn'], r['kind']): r for r in probe(twin, bundle, native, skills, binding, decodes)}
        r0 = rows[(0, 'reply')]
        reply0 = r0['input_tokens']
        ctrl0 = rows[(0, 'control')]['input_tokens'] if (0, 'control') in rows else None
        grow = 2 * (SM.OPEN_MAX_NEW_TOKENS + 256)
        for pid in u.positions():
            k, kind = int(pid.rsplit('|', 2)[1][1:]), pid.rsplit('|', 1)[1]
            # later turns: the recent window is ONE exchange (2 messages) for every arm, as in joint2's bound
            if kind == 'reply':
                bound = reply0 + STATE_RENDER_TOKENS_BOUND + (grow if k else 0)
            elif kind == 'control':
                bound = ctrl0 + note_tokens + STATE_RENDER_TOKENS_BOUND + (grow if k else 0)
            else:                                   # live update: the new user turn + the notes + instructions
                msg = native.count(u.turns[k]) + native.count(US_.UPDATE_SYSTEM) + 64
                bound = msg + STATE_NOTES_TOKENS_BOUND
            positions.append(dict(position=pid, unit_id=u.unit_id, turn=k, kind=kind, mode='dynamic', input_tokens=None,
                                  input_tokens_bound=bound, non_state_input_tokens=reply0 if kind == 'reply' else ctrl0))
    if len({p['position'] for p in positions}) != len(positions) or \
            {p['position'] for p in positions} != {p for u in bundle.plan for p in u.positions()}:
        raise SystemExit('position count / uniqueness / plan equality')
    over = [p['position'] for p in positions if (p['input_tokens'] or p['input_tokens_bound']) > M.COMMON_INPUT_CAP]
    rates = throughput(a.throughput_ledger)
    med = rates['output_tokens_median']

    def expected(p):
        fam = 'P4' if p['unit_id'].startswith('p4-') else 'STATE' if p['kind'] == 'state' else \
            'J06' if p['unit_id'].startswith('jtask') else 'PM60'
        n_in = p['input_tokens'] or (p['input_tokens_bound'] - STATE_RENDER_TOKENS_BOUND // 2 if p['kind'] != 'state'
                                     else p['input_tokens_bound'] - STATE_NOTES_TOKENS_BOUND // 2)
        n_out = decodes[p['kind'] if p['kind'] != 'state' else 'reply']['max_new_tokens'] if p['kind'] == 'state' \
            else med.get(f"{fam}|{p['kind']}", decodes[p['kind']]['max_new_tokens'])
        return n_in / rates['prefill_tok_s'] + n_out / rates['decode_tok_s'] + rates['overhead_s_per_call']

    def worst(p):
        n_in = p['input_tokens'] or p['input_tokens_bound']
        cap = decodes['control' if p['kind'] == 'control' else 'reply']['max_new_tokens']
        return n_in / rates['prefill_tok_s'] + cap / rates['decode_tok_s'] + rates['overhead_s_per_call']

    exp = {p['position']: expected(p) for p in positions}
    wst = {p['position']: worst(p) for p in positions}
    retries = min(a.max_retries, max(8, math.ceil(0.05 * len(positions))))
    fixed = a.max_loads * (rates['load_s'] + rates['teardown_s'] + 10)
    expected_total = sum(exp.values()) + rates['load_s'] + rates['teardown_s']
    worst_total = sum(wst.values()) + retries * max(wst.values()) + fixed
    by = defaultdict(lambda: [0, 0., 0.])
    for p in positions:
        key = ('STATE-init' if p['unit_id'].startswith('state-init|') else
               ('P4' if p['unit_id'].startswith('p4-') else 'J06' if p['unit_id'].startswith('jtask') else 'PM60')
               + '|' + p['kind'])
        by[key][0] += 1; by[key][1] += exp[p['position']]; by[key][2] += wst[p['position']]
    caps = dict(max_physical_calls=len(positions) + retries, max_gpu_seconds=float(math.ceil(worst_total / 100) * 100),
                per_model_gpu_seconds=float(math.ceil(worst_total / 100) * 100), max_attempts_per_request=2,
                max_retries_total=retries, max_model_loads_per_model=a.max_loads, load_seconds=900, request_seconds=120,
                consecutive_failure_stop=3, smoke_calls=16, smoke_max_length_stops=16, teardown_seconds=10,
                input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
    counts = dict(bundle.meta['counts'], positions_static=sum(p['mode'] == 'static' for p in positions),
                  positions_dynamic=sum(p['mode'] == 'dynamic' for p in positions),
                  by_kind=dict(Counter(p['kind'] for p in positions)))
    out.mkdir(parents=True)
    NA.jsonl(out / 'positions.jsonl', positions)
    manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, utc=now(),
                    scope=('NAA state-aware candidate, bounded development run (2026-11-29 decision on fb7aee61): '
                           'state_only / state_fixed / state_adaptive over the joint2 tasks; the original autonomous '
                           'agent and fixed arms are the sealed joint2 results (not re-run); base Qwen3.5-9B'),
                    bundle=dict(path=str(Path(a.bundle).resolve()), sha256=sha(Path(a.bundle) / 'BUNDLE.json')),
                    model_order=['Qwen35'], bindings={'Qwen35': {**binding, 'decode': decodes['reply']}},
                    checkpoints={'Qwen35': NA.checkpoint_headers(b)}, tokenizer_files_sha256=tok_files,
                    decode=decodes, runtime=runtime_identity(), caps=caps, counts=counts,
                    positions_file='positions.jsonl', positions_sha256=sha(out / 'positions.jsonl'),
                    positions=[{k: p.get(k) for k in ('position', 'mode', 'model_input_sha256', 'candidates')}
                               for p in positions],
                    versions=dict(companion=C.COMPANION_VERSION, control=C.CONTROL_VERSION,
                                  state_control=C.STATE_CONTROL_VERSION, state=US_.STATE_VERSION,
                                  state_update=US_.UPDATE_VERSION, run=SR.SYSTEM_RUN_VERSION,
                                  material=SM.MATERIAL_VERSION, plan=SM.STATE_PLAN_VERSION, bundle=SM.BUNDLE_VERSION,
                                  request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION),
                    executor_checkout_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    order_rule='P4 episodes first (smoke covers every position kind), then groups by digest; one '
                               'state-init unit before the first use of each base store')
    manifest['scope_sha256'] = digest({k: manifest[k] for k in ('positions_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', manifest)
    est = dict(manifest_sha256=digest(manifest), counts=counts, caps=caps, over_input_cap=over, throughput=rates,
               expected_gpu_s=round(expected_total), worst_case_gpu_s=round(worst_total),
               by_group={k: dict(positions=v[0], expected_s=round(v[1]), worst_s=round(v[2])) for k, v in sorted(by.items())},
               basis=dict(expected=('joint2 measured prefill/decode rates and per-call overhead; reply/control outputs '
                                    'at the joint2 median of the same family and kind; every state call at its 384 cap '
                                    '(no measurement exists); state blocks at half their token bound'),
                          worst=('every call at its output cap and input bound, all retries at the most expensive '
                                 'position, load + teardown + 10 s reserve per load')),
               cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'MATERIALIZE_SUMMARY.json', est)
    print(json.dumps({k: est[k] for k in ('manifest_sha256', 'counts', 'expected_gpu_s', 'worst_case_gpu_s',
                                           'over_input_cap', 'by_group')}, indent=1))


def export_state(run_out, out):
    """State evidence for A (private): every snapshot (init chunks, live updates) with its hash, and the init log."""
    rows = []
    for p in sorted(Path(run_out, 'states').rglob('*.json')):
        d = json.loads(p.read_text())
        rows.append(dict(path=str(p.relative_to(run_out)), sha256=d['sha256'], state=d))
    NA.jsonl(out / 'state_snapshots.private.jsonl', rows)
    files = dict(snapshots=dict(path='state_snapshots.private.jsonl', rows=len(rows),
                                sha256=sha(out / 'state_snapshots.private.jsonl')))
    init = Path(run_out, 'state_inits.private.jsonl')
    if init.exists():
        import shutil
        shutil.copyfile(init, out / 'state_inits.private.jsonl')
        files['inits'] = dict(path='state_inits.private.jsonl', sha256=sha(out / 'state_inits.private.jsonl'))
    return files


def state_cost(ev, eps):
    """Every state cost, separately: init producer calls, live updates, render/read, recovery; nothing precomputed."""
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT' and e.get('kind') == 'state']
    init = [e for e in res if str(e.get('unit_id', '')).startswith('state-init|')]
    live = [e for e in res if e not in init]
    tot = lambda v, k: sum((x.get(k) or 0) for x in v)
    upd = [e['trace']['state_update'] for e in eps if e['trace'].get('state_update')]
    rec = [e['trace']['recovery']['timing_ns'] for e in eps if e['trace'].get('recovery')]
    seen = [e['trace']['state'] for e in eps if e['trace'].get('state')]
    return dict(init_calls=len(init), init_input_tokens=tot(init, 'input_tokens'), init_output_tokens=tot(init, 'output_tokens'),
                init_generation_s=round(tot(init, 'generation_ns') / 1e9, 3),
                init_length_stops=sum(e['finish_reason'] == 'length' for e in init),
                live_update_calls=len(live), live_input_tokens=tot(live, 'input_tokens'),
                live_output_tokens=tot(live, 'output_tokens'), live_generation_s=round(tot(live, 'generation_ns') / 1e9, 3),
                live_update_wall_s=_dist([(u.get('call_wall_ns') or 0) / 1e9 for u in upd]),
                live_persist_s=_dist([u['persist_ns'] / 1e9 for u in upd]),
                recovery_s=_dist([r['total'] / 1e9 for r in rec]),
                rendered_chars=_dist([s['chars'] for s in seen]), notes_delivered=_dist([len(s['notes']) for s in seen]),
                omitted_for_length=sum(len(s['omitted']) for s in seen),
                attribution=('init calls are one production process per base store shared by the three state arms; '
                             'report them once in totals and, per arm, either fully charged or amortised -- never '
                             'dropped'))


# ------------------------------------------------------------------ launcher
def cmd_launcher(a):
    run_root = Path(a.run_root)
    if run_root.exists():
        raise SystemExit('run root exists: one launch per run root')
    run_root.mkdir(parents=True)
    exec_root = Path(a.exec_root).resolve()
    ex_py = str(Path(a.python))
    argv = bwrap_argv(exec_root=exec_root, bundle=a.bundle, manifest_dir=a.manifest_dir, run_root=run_root,
                      python=a.python, model_paths=[M.MODELS['Qwen35'].path], encoder=NA.BGE_PATH,
                      extra_ro=[a.approval, *a.receipt])
    env = sandbox_env(run_root, exec_root)
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"
    inner = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir',
             str(exec_root / 'project'), '--', 'taskset', '-c', '0-11', ex_py, 'scripts/need_aware/naa_system.py', 'run',
             '--manifest-dir', a.manifest_dir, '--bundle', a.bundle, '--run-root', str(run_root), '--approval', a.approval]
    (run_root / 'RUN.sh').write_text('#!/bin/bash\n# Sandboxed base full-Agent run (whitelisted read-only mounts).\n'
                                     'exec ' + ' '.join(q(x) for x in inner) + '\n')
    st = f'st(){{ echo "$(date -u +%FT%TZ) $1" >> {run_root}/JOB_STEPS.log; }}'
    export = (f'cd {exec_root}/project && PYTHONPATH=src CUDA_VISIBLE_DEVICES= TMPDIR={run_root}/tmp {ex_py} '
              f'scripts/need_aware/naa_system.py export --kind model --final --manifest-dir {a.manifest_dir} '
              f'--bundle {a.bundle} --run-root {run_root} --out {run_root}/export')
    (run_root / 'JOB.sh').write_text(f'''#!/bin/bash
# System run job: sandboxed GPU run -> export+seal -> A handoff marker. Never relaunches.
set -u
{st}
[ -e {run_root}/model ] && {{ st "refused: run root already used"; exit 1; }}
mkdir -p {run_root}/tmp {run_root}/home {run_root}/cache
st gpu_start; {run_root}/RUN.sh > {run_root}/console.log 2>&1; rc=$?; st "gpu_end rc=$rc"
{export} > {run_root}/export.log 2>&1; erc=$?; st "export rc=$erc"
echo "{{\\"done\\": true, \\"gpu_rc\\": $rc, \\"export_rc\\": $erc, \\"utc\\": \\"$(date -u +%FT%TZ)\\"}}" > {run_root}/SYSTEM_DONE.json
cat > {a.handoff} <<EOT
{{"protocol": "naa-system-sealed-for-a-v1", "utc": "$(date -u +%FT%TZ)", "gpu_rc": $rc, "export_rc": $erc,
 "export": "{run_root}/export", "manifest": "{a.manifest_dir}", "bundle": "{a.bundle}",
 "a_action": "score under A's frozen system evaluation contract; B has not read any gold"}}
EOT
st done
''')
    for f in ('RUN.sh', 'JOB.sh'):
        os.chmod(run_root / f, 0o755)
    print(run_root / 'JOB.sh')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest='cmd', required=True)
    r = s.add_parser('rule-stats'); r.add_argument('--dev-tasks', required=True); r.add_argument('--contracts', required=True)
    r.add_argument('--out', required=True)
    b = s.add_parser('bundle')
    for k in ('contracts', 'skills', 'wp2-store-root', 'pm-runtime-root', 'registry', 'envelopes', 'tip35', 'out', 'sidecar'):
        b.add_argument('--' + k, required=True)
    b.add_argument('--encoder', default=NA.BGE_PATH); b.add_argument('--threads', type=int, default=8)
    m = s.add_parser('manifest'); m.add_argument('--bundle', required=True); m.add_argument('--out', required=True)
    m.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    m.add_argument('--gpu-seconds', type=float, default=12000); m.add_argument('--max-physical-calls', type=int, default=550)
    m.add_argument('--cpu-overhead-s', type=float, default=0.5)
    m.add_argument('--max-loads', type=int, default=2, choices=(1, 2))
    c = s.add_parser('sandbox-check')
    for k in ('bundle', 'manifest-dir', 'run-root', 'canary-dir', 'out'):
        c.add_argument('--' + k, required=True)
    x = s.add_parser('run')
    for k in ('manifest-dir', 'bundle', 'run-root'):
        x.add_argument('--' + k, required=True)
    x.add_argument('--approval'); x.add_argument('--plumbing', action='store_true'); x.add_argument('--no-encoder', action='store_true')
    x.add_argument('--inject-failure', action='append')
    e = s.add_parser('export')
    for k in ('manifest-dir', 'bundle', 'run-root', 'out'):
        e.add_argument('--' + k, required=True)
    e.add_argument('--kind', choices=('model', 'plumbing'), required=True); e.add_argument('--final', action='store_true')
    sb = s.add_parser('state-bundle'); sb.add_argument('--from-bundle', required=True); sb.add_argument('--out', required=True)
    sb.add_argument('--pm-tasks'); sb.add_argument('--j06-tasks')
    sm = s.add_parser('state-manifest'); sm.add_argument('--bundle', required=True); sm.add_argument('--out', required=True)
    sm.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    sm.add_argument('--throughput-ledger', required=True); sm.add_argument('--max-loads', type=int, default=1, choices=(1, 2))
    sm.add_argument('--max-retries', type=int, default=40)
    l = s.add_parser('launcher')
    for k in ('exec-root', 'bundle', 'manifest-dir', 'run-root', 'approval', 'python', 'handoff'):
        l.add_argument('--' + k, required=True)
    l.add_argument('--receipt', action='append', default=[])
    a = p.parse_args()
    dict(**{'rule-stats': cmd_rule_stats, 'bundle': cmd_bundle, 'manifest': cmd_manifest, 'sandbox-check': cmd_sandbox_check,
            'run': cmd_run, 'export': cmd_export, 'launcher': cmd_launcher, 'state-bundle': cmd_state_bundle,
            'state-manifest': cmd_state_manifest})[a.cmd](a)


if __name__ == '__main__':
    main()
