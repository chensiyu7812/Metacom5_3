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
from metacom_pm.need_aware.data import semantic_state_ops as SO  # noqa: E402
from metacom_pm.need_aware.data import state_ops_v2 as S2  # noqa: E402
from metacom_pm.need_aware.data import valid_state as VS  # noqa: E402
from metacom_pm.need_aware.data.contracts import RuntimeTask, digest, text_hash  # noqa: E402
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
             '/opt/tokkio-data0/naa/20261129/a_system/isolation',
             '/opt/tokkio-data0/naa/20261129/a_state',          # the joint state run reads B's bundle copies only
             '/opt/tokkio-data0/naa/20261130')                  # A writer pilot (runtime copy + evaluation side)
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


def probe(unit, bundle, native, skills, binding, decodes, template='v1'):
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
                              recent_turns=unit.recent_turns, control=control, cutoff_coordinate=unit.cutoff_coordinate,
                              template=template)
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
               '/opt/tokkio-data0/naa/20261128/a_response/joint_release/FREEZE.json',
               '/opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1/evaluation/POLICY.json']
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
    units = plan_units(manifest, a.manifest_dir, bundle)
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
        from metacom_pm.need_aware.runtime.backend import declared_decodes, kind_decodes
        cls = ScriptedWriterPlumbing if a.plumbing_writer.startswith('echo') else PlumbingBackend
        extra = dict(retract=True) if a.plumbing_writer == 'echo-retract' else {}
        factory = lambda label, **kw: cls(manifest['bindings'][label], fail_on=fails, decodes=declared_decodes(manifest),
                                          kinds=kind_decodes(manifest), **extra)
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
    if any(u.policy in (SM.STATE_BANK, SM.STATE_GROUP) for u in bundle.plan):
        raise SystemExit('a joint state plan is exported with joint-state-export (A seal format)')
    receipt = cost_receipt(ledger, eps, manifest)
    NA.jdump(out / 'COST_RECEIPT.json', receipt)
    summary = dict(protocol='naa-system-export-v1', result_kind=kind, final=bool(a.final), utc=now(),
                   manifest_sha256=digest(manifest), bundle_sha256=sha(Path(a.bundle) / 'BUNDLE.json'),
                   ledger_head_sha256=ledger.prev, files=files, episodes=dict(path='episodes.private.jsonl',
                   sha256=sha(out / 'episodes.private.jsonl'), rows=len(eps)),
                   cost_receipt_sha256=sha(out / 'COST_RECEIPT.json'),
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
                self_select_parse=dict(fallbacks),
                timing_scope=('worker generation + internal first-token observation; terminal_total = need decision '
                              '(incl. control call) + memory read/index + skill + compose + generation + write + reload '
                              'inside the supervisor; not a client network round trip'))


# ------------------------------------------------------------------ joint state experiment (A material_v4, 2026-11-30)
A_RUNTIME = ('tasks.private.jsonl', 'banks.private.jsonl', 'writer_initial.private.jsonl', 'writer_updates.private.jsonl',
             'execution_plan.private.jsonl', 'selection_for_B.private.jsonl')
A_FORBIDDEN_FIELDS = {'correct_answer', 'incorrect_answers', 'persona', 'who', 'official_reference_candidate',
                      'personal_fact_references', 'task_specific_goal', 'requirements', 'prohibitions', 'category',
                      'expected_review'}                      # A check_state_cpu.py: never in the runtime side
JOINT_DECODE_TOKENS = dict(control=C.CONTROL_MAX_NEW_TOKENS, reply=SM.OPEN_MAX_NEW_TOKENS, writer=1536)
WRITER_VIEW_TOKENS_PER_PRIOR_WRITER = int(1.3 * 1536)   # A's writer view lists EVERY earlier entry; it can only grow by
#                                                        what earlier writer outputs (<= 1536 tokens each) introduced
STATE_BLOCK_TOKENS_BOUND = SO.VISIBLE_BUDGET + 128                 # rendered state incl. unknown coverage (budget enforced) + header


class ScriptedWriterPlumbing:
    """CPU interface stand-in (never a model result): the real worker's admission rules (via PlumbingBackend), a
    writer output of syntactically valid A semantic operations built mechanically from the delivered messages
    (subject and status unknown -- it asserts nothing about the user; explicit archive when the stated capacity
    would be exceeded), and control outputs cycling through the legal actions so every arm route is exercised."""

    def __init__(self, spec, retract=False, **kw):
        from metacom_pm.need_aware.runtime.backend import PlumbingBackend
        self.inner = PlumbingBackend(spec, **kw)       # same admission rules as the real worker
        self.load, self.close = self.inner.load, self.inner.close
        self.retract = retract

    def generate(self, request, seconds):
        out = self.inner.generate(request, seconds)
        kind = request.get('kind')
        if kind == 'writer' and request['messages'][0]['content'] == S2.WRITER_PROMPT:
            out['text'] = _echo_v2(request['messages'][1]['content'], retract=self.retract)
        elif kind == 'writer':
            payload = json.loads(request['messages'][1]['content'])
            ops = []
            for r in payload['new_legal_user_messages'][:3]:
                words = r['text'].split()
                quote = next((' '.join(words[:k]) for k in range(3, len(words) + 1) if r['text'].count(' '.join(words[:k])) == 1), None)
                if quote is None:
                    continue
                ops.append(dict(op='upsert', entry=dict(entry_id=f'cpu{r["source_order"]}', subject=dict(type='unknown', entity='unknown'),
                    kind='reported_fact', slot=f'cpu-plumbing-{r["source_order"]}', value='CPU plumbing placeholder, not a user fact',
                    assertion_scope='unknown', status='unknown', valid_until=None, evidence=[dict(source_order=r['source_order'], quote=quote)],
                    supersedes=[], unknown_reason='CPU plumbing interface test only')))
            usable = [e for e in payload['previous_entries'] if e['status'] in ('active', 'unknown')]
            over = len(usable) + len(ops) - SO.MAX_USABLE
            ops = [dict(op='archive', entry_id=e['entry_id'], reason='capacity, interface test') for e in usable[:max(over, 0)]] + ops
            out['text'] = json.dumps(dict(operations=ops))
        elif kind == 'control':
            out['text'] = ('STOP', 'MS', 'RS', 'MS_RS')[int(request['request_sha256'][-2:], 16) % 4]
        return out


def _echo_v2(user_text, retract=False):
    """CPU stand-in writer output in the v2 wire: unsure placeholders (asserting nothing about the user) for the
    first two new messages, an explicit archive when the stated capacity would be exceeded. retract=True
    (echo-retract, withdrawal plumbing only): the placeholders are ACTIVE synthetic values '<m{n}>' (so they are
    visible in the state text) and the first kept item is retracted citing the first new message, so the pipeline
    shows a value going from visible to withdrawn. Synthetic CPU text, never a model result or a user fact."""
    import re
    msgs = [(int(m.group(1)), m.group(2)) for m in re.finditer(r'^\[message (\d+)\] (.*)$', user_text, re.M)]
    kept = re.findall(r'^- (E\d+) \[[^\]]*\] (?!WITHDRAWN)', user_text, re.M)
    ops = []
    if retract and kept and msgs:
        ops.append(dict(op='retract', target=kept[0], src=[msgs[0][0]]))
        kept = kept[1:]
    for n, text in msgs[:2]:
        words = text.split()
        quote = next((' '.join(words[:k]) for k in range(3, len(words) + 1) if text.count(' '.join(words[:k])) == 1), None)
        op = (dict(op='add', about='self', kind='fact', slot=f'cpu-plumbing-{n}', value=f'CPU plumbing value <m{n}>', src=[n])
              if retract else
              dict(op='add', about='unknown', kind='fact', slot=f'cpu-plumbing-{n}', value='CPU plumbing placeholder',
                   src=[n], unsure='CPU plumbing interface test only'))
        if quote:
            op['quote'] = quote
        ops.append(op)
    over = len(kept) + sum(o['op'] == 'add' for o in ops) - SO.MAX_USABLE
    return json.dumps(dict(ops=[dict(op='archive', target=i) for i in kept[:max(over, 0)]] + ops))


def _walk_forbidden(x):
    if isinstance(x, dict):
        if set(x) & A_FORBIDDEN_FIELDS:
            raise SystemExit('evaluation field in A runtime material: ' + str(set(x) & A_FORBIDDEN_FIELDS))
        for v in x.values():
            _walk_forbidden(v)
    elif isinstance(x, list):
        for v in x:
            _walk_forbidden(v)


def cmd_joint_state_bundle(a):
    """B runtime bundle for A's material: A's runtime files (hash-bound to A's FREEZE), B1 stores with A's source
    ids (PM: the identical joint2 store; J06: the same records rebuilt under A's registry ids, vectors reused by
    position after exact equality), query vectors, the one legal skill, and the B execution plan."""
    import shutil
    from metacom_pm.need_aware.agent.retrieval import BGE_QUERY_PREFIX, BGEEncoder
    from metacom_pm.need_aware.data.contracts import EvidenceRecord
    from metacom_pm.need_aware.memory import reader as R
    from metacom_pm.need_aware.memory.writer import MemoryWriter
    t0 = time.monotonic()
    mat, out = Path(a.material), Path(a.out)
    if out.exists():
        raise SystemExit('bundle output exists: a new identity needs a new directory')
    freeze = json.loads((mat / 'FREEZE.json').read_text())
    runtime = {k: v for k, v in freeze['artifacts'].items() if k.startswith('runtime/')}
    for k, h in runtime.items():
        if sha(mat / k) != h:
            raise SystemExit('A runtime file differs from A FREEZE: ' + k)
    rt = lambda n: jl(mat / 'runtime' / n)
    tasks, banks, winit, wupd, plan = (rt(n) for n in A_RUNTIME[:5])
    for n in A_RUNTIME:
        for r in rt(n):
            _walk_forbidden(r)
    joint = SM.Bundle(a.joint_bundle)
    jstores = {}
    for u in joint.plan:
        st = joint.store(u.store_ref)
        jstores[st.store_id] = st
    stores, vectors, bank_note = {}, {}, []
    for b in banks:
        recs = jl(mat / 'runtime' / b['history_file'])
        if sha(mat / 'runtime' / b['history_file']) != b['history_sha256']:
            raise SystemExit('bank history differs: ' + b['bank_id'])
        for r in recs:
            _walk_forbidden(r)
        ids = [r['source_id'] for r in recs]
        same = next((s for s in jstores.values() if [u.unit_id for u in s.units] == ids), None)
        if same is not None:
            if any(u.original_text_sha256 != r['original_text_sha256'] or u.order != r['order'] or u.speaker != r['speaker']
                   for u, r in zip(same.units, recs)) or same.cutoff != b['cutoff']:
                raise SystemExit('PM bank differs from the joint2 legal store: ' + b['bank_id'])
            store, vec, how = same, joint.vectors(same.store_id), 'identical joint2 store'
        else:
            key = [(r['order'], r['original_text_sha256'], r['speaker']) for r in recs]
            match = [s for s in jstores.values() if [(u.order, u.original_text_sha256, u.speaker) for u in s.units] == key]
            if len(match) != 1:
                raise SystemExit('bank has no unique joint2 legal pool: ' + b['bank_id'])
            # one B1 store per bank: the per-session family labels are normalised to the bank's history family (never
            # rendered); source ids, orders, speakers and texts stay exactly A's
            ers = [EvidenceRecord(**dict(r, source_family=b['history_family'])) for r in recs]
            store = MemoryWriter(dataset=SM.J06_DATASET).write(ers, owner_id=b['owner'], source_family=b['history_family'],
                                                              cutoff=b['cutoff'])
            if [R.record_line('H', u) for u in store.units] != [R.record_line('H', u) for u in match[0].units]:
                raise SystemExit('rebuilt J06 store renders differently from joint2: ' + b['bank_id'])
            jv = joint.vectors(match[0].store_id)
            vec = {u.unit_id: jv[m.unit_id] for u, m in zip(store.units, match[0].units)}
            how = 'joint2 J06 pool under A registry source ids (rendered B1 lines identical)'
        stores[b['bank_id']], vectors[b['bank_id']] = store, vec
        bank_note.append(dict(bank_id=b['bank_id'], store_id=store.store_id, units=len(store.units), basis=how))
    units, counts = SM.build_joint_state_plan(tasks, banks, winit, wupd, plan)
    if counts['new_terminals'] != 116 or counts['initial_writer_calls'] != 52 or counts['update_writer_calls'] != 36:
        raise SystemExit('plan differs from the researcher scope: ' + json.dumps(counts))
    texts = sorted({q for t in tasks for q in t['user_turns']})
    jq = joint.query_vectors()
    missing = [q for q in texts if q not in jq]
    enc = BGEEncoder(joint.meta['encoder']['path'], threads=a.threads) if missing else None
    qv = {q: jq[q] for q in texts if q in jq}
    if missing:
        qv.update(zip(missing, enc.encode([BGE_QUERY_PREFIX + q for q in missing])))
    out.mkdir(parents=True)
    NA.jsonl(out / 'plan.jsonl', [u.__dict__ for u in units])
    NA.jsonl(out / 'stores.jsonl', [dict(store_ref=k, store=v.to_dict()) for k, v in sorted(stores.items())])
    NA.jsonl(out / 'vectors.jsonl', [dict(store_ref=k, vectors=v) for k, v in sorted(vectors.items())])
    NA.jsonl(out / 'query_vectors.jsonl', [dict(text=k, vector=v) for k, v in sorted(qv.items())])
    shutil.copyfile(Path(a.joint_bundle) / 'skills.jsonl', out / 'skills.jsonl')
    if sha(out / 'skills.jsonl') != runtime['runtime/skills.private.jsonl']:
        raise SystemExit('legal skill differs from A runtime skill')
    for n in A_RUNTIME:
        (out / 'a_runtime').mkdir(exist_ok=True); shutil.copyfile(mat / 'runtime' / n, out / 'a_runtime' / n)
    for b in banks:
        (out / 'a_runtime' / b['history_file']).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(mat / 'runtime' / b['history_file'], out / 'a_runtime' / b['history_file'])
    files = sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file())
    blob = b''.join((out / n).read_bytes() for n in files)
    scan = dict(persona_markers={m: blob.count(m.encode()) for m in PERSONA_MARKERS},
                forbidden_paths={p: blob.count(p.encode()) for p in FORBIDDEN_TEXT},
                evaluation_keys={k: blob.count(k.encode()) for k in EVAL_KEYS},
                a_forbidden_fields='walked every A runtime row: none')
    scan['passed'] = not any(scan['persona_markers'].values()) and not any(scan['forbidden_paths'].values()) \
        and not any(scan['evaluation_keys'].values())
    if not scan['passed']:
        raise SystemExit('bundle leak scan failed: ' + json.dumps(scan))
    from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY
    meta = {k: joint.meta[k] for k in ('material', 'encoder', 'retrieval', 'budget', 'recent_turns', 'registry_version')}
    meta.update(version=SM.BUNDLE_VERSION, plan=SM.JOINT_PLAN_VERSION, utc=now(), counts=counts,
                files_sha256={n: sha(out / n) for n in files}, leak_scan=scan, banks=bank_note,
                a_material=dict(path=str(mat.resolve()), freeze_sha256=sha(mat / 'FREEZE.json'),
                                runtime_files={k: v for k, v in sorted(runtime.items())}, policy_sha256=digest(POLICY)),
                joint2_bundle_sha256=sha(Path(a.joint_bundle) / 'BUNDLE.json'), new_query_vectors=len(missing),
                state=dict(contract=VS.VERSION, wire=SO.VERSION, max_usable=SO.MAX_USABLE, visible_budget=SO.VISIBLE_BUDGET,
                           failure_policy='state_joint_policy.FAILURE_POLICY (A, frozen)'),
                cpu_seconds=round(time.monotonic() - t0, 1), gold_read=False, evaluation_side_read=False)
    NA.jdump(out / 'BUNDLE.json', meta)
    print(json.dumps(dict(bundle_sha256=sha(out / 'BUNDLE.json'), counts=counts, leak_scan=scan['passed'],
                          new_query_vectors=len(missing), banks=[(x['basis'][:9], x['units']) for x in bank_note]), indent=1))


def _state_mechanism(bundle):
    """Identities the three state arms must share (A state_delivery.verify_common_state)."""
    from metacom_pm.need_aware.data.state_failure import FAILURES
    from metacom_pm.need_aware.evaluation.state_joint_policy import FAILURE_POLICY
    skills = C.SupportSkills(bundle.skills())
    return dict(state_budget=SO.VISIBLE_BUDGET,
                state_production_policy_sha256=digest(dict(wire=SO.VERSION, contract=VS.VERSION, prompt=text_hash(VS.WRITER_PROMPT),
                                                           failure_policy=FAILURE_POLICY, failures=sorted(FAILURES),
                                                           max_usable=SO.MAX_USABLE, budget=SO.VISIBLE_BUDGET, writer_max_new_tokens=1536)),
                rs_mechanism_sha256=digest(dict(selector=C.STATE_CONTROL_VERSION, note=C.STATE_CONTROL_NOTE, header=C.STATE_HEADER,
                                                actions=list(C.ACTIONS), control_max_new_tokens=C.CONTROL_MAX_NEW_TOKENS,
                                                rs_from_selector=True)),
                legal_skill_catalog_sha256=digest(skills.catalog(sorted(skills.records))))


def _family(unit_id, bundle):
    if unit_id.startswith('state-regression:'):
        return 'P4'
    t = next(t for t in bundle.a_tasks if t['unit_id'] == unit_id)
    return 'J06' if t['history_family'].startswith('esconv') else 'PM60'


def cmd_joint_state_manifest(a):
    from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY
    t0 = time.monotonic()
    bundle = SM.Bundle(a.bundle)
    if bundle.meta.get('plan') != SM.JOINT_PLAN_VERSION:
        raise SystemExit('not a joint state bundle')
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists')
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    tok_files = _qwen_files_ok(b)
    native = M.NativeTokenizer(b)
    decodes = {k: b.decode(n) for k, n in JOINT_DECODE_TOKENS.items()}
    binding = {**b.__dict__, 'g_id': b.g_id}
    skills = C.SupportSkills(bundle.skills())
    header = native.count(C.STATE_HEADER) + 8
    note = native.count(C.STATE_CONTROL_NOTE) + 8
    grow = 2 * (SM.OPEN_MAX_NEW_TOKENS + 256)
    positions = []
    for u in bundle.plan:
        if u.policy == SM.STATE_BANK:
            bank, recs = bundle.a_bank(u.store_ref), bundle.a_records(u.store_ref)
            empty = VS.empty_state(bank['owner'], bank['history_family'])
            for k, (bid, bp) in enumerate(zip(u.turns, bundle.a_writer_initial(u.store_ref))):
                delivered = [recs[r['source_id']] for r in bp['legal_user_records']]
                msgs = SO.semantic_writer_messages(empty, delivered); ids = native.chat_ids(msgs)
                row = dict(position=SM.writer_position(bid), unit_id=u.unit_id, turn=k, kind='writer', blueprint_id=bid,
                           phase='initial_history_construction', empty_state_input_tokens=len(ids))
                if k == 0:
                    row.update(mode='static', model_input_sha256=Q.physical_identity(binding['g_id'], msgs, ids,
                               decodes['writer']), input_tokens=len(ids))
                else:
                    row.update(mode='dynamic', input_tokens=None, prior_writers=k,
                               input_tokens_bound=len(ids) + k * WRITER_VIEW_TOKENS_PER_PRIOR_WRITER)
                positions.append(row)
            continue
        twin = SM.Unit(**{**u.__dict__, 'unit_id': u.unit_id + '|probe', 'policy': 'base_self_select'})
        rows = {(r['turn'], r['kind']): r for r in probe(twin, bundle, native, skills, binding,
                                                         dict(reply=decodes['reply'], control=decodes['control']))}
        reply0, ctrl0 = rows[(0, 'reply')], rows[(0, 'control')]
        for t in range(len(u.turns)):
            for arm in u.notes['arms']:
                cid = u.notes['cells'][arm][t]
                for kind in ('control', 'reply'):
                    pid = SM.arm_position(u.unit_id, arm, t, kind)
                    base = dict(position=pid, unit_id=u.unit_id, turn=t, kind=kind, arm=arm, cell_id=cid)
                    if arm == 'original_adaptive' and t == 0:          # old selector + old reply conditions: static
                        src = ctrl0 if kind == 'control' else reply0
                        base.update({k: src[k] for k in ('mode', 'model_input_sha256', 'candidates', 'candidate_actions',
                                                          'input_tokens') if k in src})
                    else:
                        n0 = ctrl0['input_tokens'] + (note if kind == 'control' else 0) if kind == 'control' else reply0['input_tokens']
                        bound = n0 + (STATE_BLOCK_TOKENS_BOUND + header if arm != 'original_adaptive' else 0) + (grow if t else 0)
                        base.update(mode='dynamic', input_tokens=None, input_tokens_bound=bound, non_state_input_tokens=n0)
                    positions.append(base)
            bid = u.notes['updates'][t]
            bank = bundle.a_bank(u.store_ref)
            rec = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=u.cutoff_coordinate + 2 * t,
                       original_text=u.turns[t], original_text_sha256=text_hash(u.turns[t]))
            n = len(native.chat_ids(SO.semantic_writer_messages(VS.empty_state(bank['owner'], bank['history_family']), [rec])))
            prior = bank['chunks'] + t
            positions.append(dict(position=SM.writer_position(bid), unit_id=u.unit_id, turn=t, kind='writer', blueprint_id=bid,
                                  phase='post_reply_user_state_update', mode='dynamic', input_tokens=None, prior_writers=prior,
                                  empty_state_input_tokens=n, input_tokens_bound=n + prior * WRITER_VIEW_TOKENS_PER_PRIOR_WRITER))
    if {p['position'] for p in positions} != {p for u in bundle.plan for p in u.positions()} or \
            len({p['position'] for p in positions}) != len(positions):
        raise SystemExit('positions differ from the plan')
    over = [p['position'] for p in positions if p['kind'] != 'writer' and (p['input_tokens'] or p['input_tokens_bound']) > M.COMMON_INPUT_CAP]
    writer_may_hit_cap = [p['position'] for p in positions if p['kind'] == 'writer' and (p['input_tokens'] or p['input_tokens_bound']) > M.COMMON_INPUT_CAP]
    if over:
        raise SystemExit('non-writer positions over the common input cap: ' + json.dumps(over[:5]))
    rates = throughput(a.throughput_ledger)
    med = rates['output_tokens_median']

    def cost(p, worst):
        n_in = min(p['input_tokens'] or p['input_tokens_bound'], M.COMMON_INPUT_CAP)   # beyond the cap a call never runs
        cap = decodes[p['kind']]['max_new_tokens']
        if worst or p['kind'] == 'writer':
            n_out = cap                                   # writer output length: no measurement exists -> its cap
        else:
            n_out = med.get(f"{_family(p['unit_id'], bundle)}|{p['kind']}", cap)
            if p['kind'] == 'reply' and not p['input_tokens']:
                n_in -= STATE_BLOCK_TOKENS_BOUND // 2      # planning: state block at half its bound
        return n_in / rates['prefill_tok_s'] + n_out / rates['decode_tok_s'] + rates['overhead_s_per_call']

    exp = {p['position']: cost(p, False) for p in positions}
    wst = {p['position']: cost(p, True) for p in positions}
    retries = min(a.a_max_retries, a.a_max_physical - len(positions))
    if retries < 0:
        raise SystemExit('positions exceed A physical candidate cap')
    load = rates['load_s'] + rates['teardown_s'] + 10
    expected_total = sum(exp.values()) + load
    worst_total = sum(wst.values()) + retries * max(wst.values()) + a.a_max_loads * load
    groups = defaultdict(lambda: [0, 0., 0., 0, 0])
    for p in positions:
        g = ('writer/' + p['phase']) if p['kind'] == 'writer' else f"{p['arm']}/{p['kind']}"
        x = groups[g]; x[0] += 1; x[1] += exp[p['position']]; x[2] += wst[p['position']]
        x[3] += min(p['input_tokens'] or p['input_tokens_bound'], M.COMMON_INPUT_CAP); x[4] += decodes[p['kind']]['max_new_tokens']
    gpu_cap = float(min(a.a_max_gpu_seconds, math.ceil(worst_total / 100) * 100))
    caps = dict(max_physical_calls=len(positions) + retries, max_gpu_seconds=gpu_cap, per_model_gpu_seconds=gpu_cap,
                max_attempts_per_request=2, max_retries_total=retries, max_model_loads_per_model=a.a_max_loads,
                load_seconds=900, request_seconds=150, consecutive_failure_stop=3, smoke_calls=16, smoke_max_length_stops=16,
                teardown_seconds=10, input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
    counts = dict(bundle.meta['counts'], positions=len(positions), by_kind=dict(Counter(p['kind'] for p in positions)),
                  by_mode=dict(Counter(p['mode'] for p in positions)))
    out.mkdir(parents=True)
    NA.jsonl(out / 'positions.jsonl', positions)
    manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, utc=now(),
                    scope=('NAA joint state development run on A material_v4 (researcher 2026-11-30): 24 main units + 4 '
                           'P4 regressions, 144 comparison cells of which 116 are new (28 reused, never re-run), 52 '
                           'initial + 36 update writer positions; base Qwen3.5-9B'),
                    bundle=dict(path=str(Path(a.bundle).resolve()), sha256=sha(Path(a.bundle) / 'BUNDLE.json')),
                    a_material=bundle.meta['a_material'], policy_sha256=digest(POLICY),
                    a_evaluation=dict(overlay_sha256=a.evaluation_overlay_sha256, policy_sha256=digest(POLICY),
                                      note='A evaluation overlay identity as handed over by A; B never opens it'),
                    state_mechanism=_state_mechanism(bundle),
                    model_order=['Qwen35'], bindings={'Qwen35': {**binding, 'decode': decodes['writer']}},
                    checkpoints={'Qwen35': NA.checkpoint_headers(b)}, tokenizer_files_sha256=tok_files,
                    decode=decodes, decode_by_kind=True, runtime=runtime_identity(), caps=caps, counts=counts,
                    positions_file='positions.jsonl', positions_sha256=sha(out / 'positions.jsonl'),
                    positions=[{k: p.get(k) for k in ('position', 'mode', 'model_input_sha256', 'candidates')}
                               for p in positions],
                    versions=dict(companion=C.COMPANION_VERSION, control=C.CONTROL_VERSION, state_control=C.STATE_CONTROL_VERSION,
                                  state_contract=VS.VERSION, state_wire=SO.VERSION, run=SR.SYSTEM_RUN_VERSION, plan=SM.JOINT_PLAN_VERSION,
                                  bundle=SM.BUNDLE_VERSION, request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION),
                    executor_checkout_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    order_rule=('regression units first (smallest bank first), then main units by digest; each bank '
                                'constructed before first use; per turn every new arm, then the shared update'))
    manifest['scope_sha256'] = digest({k: manifest[k] for k in ('positions_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', manifest)
    est = dict(manifest_sha256=digest(manifest), manifest_file_sha256=sha(out / 'MANIFEST.json'), counts=counts, caps=caps,
               over_input_cap=over, writer_positions_that_may_hit_input_cap=writer_may_hit_cap, throughput=rates, expected_gpu_s=round(expected_total), worst_case_gpu_s=round(worst_total),
               a_candidate=dict(max_physical=a.a_max_physical, max_gpu_seconds=a.a_max_gpu_seconds, max_loads=a.a_max_loads,
                                max_retries=a.a_max_retries),
               by_group={k: dict(positions=v[0], planning_s=round(v[1]), worst_s=round(v[2]), input_tokens_bound=v[3],
                                 output_token_cap=v[4]) for k, v in sorted(groups.items())},
               input_bounds=dict(max_non_writer=max(p['input_tokens'] or p['input_tokens_bound'] for p in positions if p['kind'] != 'writer'),
                                 writer_max_empty_state=max(p['empty_state_input_tokens'] for p in positions if p['kind'] == 'writer'),
                                 writer_view_tokens_per_prior_writer=WRITER_VIEW_TOKENS_PER_PRIOR_WRITER,
                                 writer_bound_rule=('empty-state request + prior writers x 1.3 x 1536: an over-cap request is '
                                                    'never sent; it is the frozen input_capacity failure (gap), later positions continue'),
                                 state_block_bound=STATE_BLOCK_TOKENS_BOUND),
               basis=dict(planning=('B joint2 ledger rates; reply/control outputs at the joint2 median of the same family and '
                                    'kind; EVERY writer call at its 1536 cap (no measurement exists); state block at half '
                                    'its bound in replies'),
                          worst=('every call at its output cap and input bound; all retries at the most expensive '
                                 'position; every allowed load + teardown + 10 s')),
               cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'MATERIALIZE_SUMMARY.json', est)
    print(json.dumps(dict({k: est[k] for k in ('manifest_sha256', 'manifest_file_sha256', 'counts', 'expected_gpu_s',
                                                'worst_case_gpu_s', 'over_input_cap', 'caps', 'input_bounds')},
                          writer_positions_that_may_hit_input_cap=len(writer_may_hit_cap)), indent=1))


def _unexecuted_writer_snapshots(bundle, wrows):
    """Deterministic snapshots of writer positions that never ran (run stopped): the frozen not_executed_budget
    failure transition chained in A's replay order (all initial blueprints, then all updates, file order)."""
    from metacom_pm.need_aware.data.state_failure import failure_snapshot
    banks, out = {}, {}
    branch = {}
    tasks = {t['unit_id']: t for t in bundle.a_tasks}
    for w in bundle._winit:
        bid = w['request_blueprint_id']
        prev = banks.get(w['bank_id']) or VS.empty_state(bundle.a_bank(w['bank_id'])['owner'], bundle.a_bank(w['bank_id'])['history_family'])
        if bid in wrows:
            banks[w['bank_id']] = wrows[bid]['snapshot']
        else:
            recs = bundle.a_records(w['bank_id'])
            st = failure_snapshot(prev, [recs[r['source_id']] for r in w['legal_user_records']], w['cutoff'],
                                  'unexecuted:' + bid, 'not_executed_budget')
            banks[w['bank_id']] = out[bid] = st
    for w in bundle._wupd:
        bid, u = w['request_blueprint_id'], tasks[w['unit_id']]
        prev = branch.get(u['unit_id']) or banks[u['bank_id']]
        if bid in wrows:
            branch[u['unit_id']] = wrows[bid]['snapshot']
        else:
            q = u['user_turns'][w['turn']]
            rec = dict(source_id=f"{u['unit_id']}:u{w['turn']}", owner_id=u['owner'], speaker='user', order=u['cutoff'] + 2 * w['turn'],
                       original_text=q, original_text_sha256=text_hash(q))
            st = failure_snapshot(prev, [rec], w['source_order'] + 1, 'unexecuted:' + bid, 'not_executed_budget')
            branch[u['unit_id']] = out[bid] = st
    return out


def cmd_joint_state_export(a):
    """A seal format (evaluation/state_seal.py): results / writers / attempts / cost / manifest + EXPORT_SUMMARY."""
    import shutil
    from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY
    from metacom_pm.need_aware.runtime.ledger import Ledger
    manifest = load_manifest(a.manifest_dir)
    bundle = SM.Bundle(a.bundle)
    kind, root, out = a.kind, Path(a.run_root), Path(a.out)
    if out.exists():
        raise SystemExit('export exists (immutable)')
    ledger = Ledger(root / ('model' if kind == 'model' else 'plumbing'), manifest_sha256=digest(manifest))
    run_out = root / ('model_out' if kind == 'model' else 'plumbing_out')
    eps = {e['cell_id']: e for e in jl(run_out / 'episodes.private.jsonl')} if (run_out / 'episodes.private.jsonl').exists() else {}
    wrows = {w['blueprint_id']: w for w in jl(run_out / 'writers.private.jsonl')} if (run_out / 'writers.private.jsonl').exists() else {}
    ev = ledger.events
    run_id = f'naa-state-{kind}:' + ev[0]['event_sha256'][:24]
    logical, kinds = {}, {}
    for u in bundle.plan:
        if u.policy == SM.STATE_BANK:
            for bid in u.turns:
                logical[SM.writer_position(bid)] = bid; kinds[SM.writer_position(bid)] = 'state_writer'
        elif u.policy == SM.STATE_GROUP:
            for t in range(len(u.turns)):
                for arm in u.notes['arms']:
                    for k in ('control', 'reply'):
                        p = SM.arm_position(u.unit_id, arm, t, k)
                        logical[p] = u.notes['cells'][arm][t]; kinds[p] = 'control' if k == 'control' else 'terminal'
                bid = u.notes['updates'][t]
                logical[SM.writer_position(bid)] = bid; kinds[SM.writer_position(bid)] = 'state_writer'
    attempts, by_logical, open_ = {}, defaultdict(list), {}
    for e in ev:
        if e['event'] == 'ATTEMPT_START':
            aid = f"{e['logical_id']}#{e['attempt']}"
            open_[(e['logical_id'], e['attempt'])] = aid
            attempts[aid] = dict(attempt_id=aid, logical_id=logical[e['logical_id']], position=e['logical_id'],
                                 kind=kinds[e['logical_id']], result_kind=kind, run_id=run_id, status='failed',
                                 request_sha256=e['request_sha256'], model_input_sha256=e['model_input_sha256'],
                                 max_new_tokens=e.get('max_new_tokens'), input_tokens=e['input_tokens'],
                                 output_tokens=None, generation_s=None, reply_sha256=None)
            by_logical[logical[e['logical_id']]].append(aid)
        elif e['event'] in ('ATTEMPT_RESULT', 'ATTEMPT_FAILED', 'ATTEMPT_INVALID'):
            aid = open_[(e['logical_id'], e['attempt'])]
            if e['event'] == 'ATTEMPT_RESULT':
                attempts[aid].update(status='completed', output_tokens=e['output_tokens'], reply_sha256=text_hash(e['text']),
                                     generation_s=(e['generation_ns'] or 0) / 1e9, finish_reason=e['finish_reason'])
            else:
                attempts[aid].update(status='timeout' if 'timeout' in str(e.get('error', '')).lower() else 'failed',
                                     error=e.get('error'))
    results = []
    for u in bundle.plan:
        if u.policy != SM.STATE_GROUP:
            continue
        for t in range(len(u.turns)):
            for arm in u.notes['arms']:
                cid = u.notes['cells'][arm][t]
                e = eps.get(cid)
                ids = by_logical.get(cid, [])
                row = dict(cell_id=cid, task_id=u.unit_id, turn=t, arm=arm, result_kind=kind, run_id=run_id, attempt_ids=ids)
                if e is None:
                    row.update(status='failed' if ids else 'not_executed', output=None, request_sha256=None, trace=None)
                else:
                    tr, d = e['trace'], e['trace']['decision']
                    tn = tr['timing_ns']
                    row.update(status='completed', output=e['reply'], request_sha256=e['request_sha256'],
                               end_to_end_s=tn['terminal_total'] / 1e9,
                               first_visible_s=tn['first_visible'] / 1e9 if tn.get('first_visible') is not None else None,
                               input_tokens=tr['generator_call'].get('input_tokens'),
                               output_tokens=tr['generator_call'].get('output_tokens'),
                               truncated=tr['generator_call'].get('finish_reason') == 'length',
                               wire=dict(terminal=dict(messages=e['reply_messages'], **{k: tr['generator_call'].get(k) for k in
                                                                                      ('input_ids', 'g_id', 'decode', 'model_input_sha256')}),
                                         control=dict(messages=d.get('control_messages'), **{k: (d.get('control_call') or {}).get(k)
                                                      for k in ('input_ids', 'g_id', 'decode', 'model_input_sha256')})),
                               state_text=(tr['state'] or {}).get('rendered'),
                               state_snapshot_sha256=(tr['state'] or {}).get('snapshot_sha256'),
                               rendered_state_sha256=(tr['state'] or {}).get('rendered_sha256'),
                               **(manifest['state_mechanism'] if arm != 'original_adaptive' else {}),
                               trace=dict(controller_action=d['controller_action'], controller_raw=d.get('control_raw_output'),
                                          controller_parse_failure=d.get('parse_failure'),
                                          controller_fallback=bool(d.get('fallback_used')), executed_route=d['arm'],
                                          memory_forced=d.get('memory_forced'),
                                          state_snapshot_sha256=(tr['state'] or {}).get('snapshot_sha256'),
                                          state_rendered=(tr['state'] or {}).get('rendered'),
                                          state_rendered_sha256=(tr['state'] or {}).get('rendered_sha256'),
                                          control_messages=d.get('control_messages'), reply_messages=e['reply_messages'],
                                          history_read=[dict(source_id=i, source_sha256=h) for i, h in
                                                        zip(tr['memory_ids'], tr['memory_hashes'])],
                                          skill_read=[dict(skill_id=tr['skill_id'])] if tr['skill_id'] else [],
                                          recovery=tr['recovery'], timing_ns=tn))
                results.append(row)
    writers = []
    unexecuted = _unexecuted_writer_snapshots(bundle, wrows)       # A replay: never-run writers are failure transitions
    blueprints = [bid for u in bundle.plan if u.policy == SM.STATE_BANK for bid in u.turns] + \
                 [bid for u in bundle.plan if u.policy == SM.STATE_GROUP for bid in u.notes['updates']]
    for bid in blueprints:
        w = wrows.get(bid)
        ids = by_logical.get(bid, [])
        if w is None:
            writers.append(dict(blueprint_id=bid, result_kind=kind, run_id=run_id, status='not_executed', output=None,
                                request_sha256=None, messages=None, messages_sha256=None, snapshot=unexecuted[bid],
                                transition='not_executed_budget', attempt_ids=ids))
        else:
            writers.append(dict(blueprint_id=bid, phase=w['phase'], result_kind=kind, run_id=run_id, status=w['status'],
                                output=w['output'], finish_reason=w['finish_reason'],
                                request_sha256=w['request_sha256'], messages=w['messages'], messages_sha256=w['messages_sha256'],
                                snapshot=w['snapshot'], failure_reason=w['failure_reason'], transition=w['transition'],
                                decode_error=w['decode_error'], wire=w['wire'], attempt_ids=ids, timing_ns=w['timing_ns']))
    out.mkdir(parents=True)
    NA.jsonl(out / 'results.private.jsonl', results)
    NA.jsonl(out / 'writers.private.jsonl', writers)
    NA.jsonl(out / 'attempts.private.jsonl', list(attempts.values()))
    shutil.copyfile(Path(a.manifest_dir) / 'MANIFEST.json', out / 'manifest.json')
    retries = sum(max(0, len(v) - 1) for v in by_logical.values())
    cost = dict(protocol='naa-state-cost-v1', run_id=run_id, physical_attempts=len(attempts), gpu_seconds=round(ledger.gpu_seconds(), 3),
                model_loads=sum(ledger.model_loads().values()), retries=retries,
                by_kind={k: dict(attempts=len(v), completed=sum(x['status'] == 'completed' for x in v),
                                 input_tokens=sum(x['input_tokens'] or 0 for x in v),
                                 output_tokens=sum(x['output_tokens'] or 0 for x in v),
                                 generation_s=round(sum(x['generation_s'] or 0 for x in v), 3),
                                 length_stops=sum(x.get('finish_reason') == 'length' for x in v))
                         for k, v in ((k, [x for x in attempts.values() if x['kind'] == k])
                                      for k in ('state_writer', 'control', 'terminal'))},
                writer_phases={ph: dict(rows=sum(w.get('phase') == ph for w in writers),
                                        transitions=dict(Counter(w['transition'] for w in writers if w.get('phase') == ph and w.get('transition'))),
                                        transition_s=round(sum(w['timing_ns']['transition'] for w in writers if w.get('phase') == ph and w.get('timing_ns')) / 1e9, 3),
                                        persist_s=round(sum(w['timing_ns']['persist'] for w in writers if w.get('phase') == ph and w.get('timing_ns')) / 1e9, 3))
                               for ph in ('initial_history_construction', 'post_reply_user_state_update')},
                recovery_s=_dist([r['trace']['recovery']['timing_ns']['total'] / 1e9 for r in results if r.get('trace')]),
                end_to_end_s_by_arm={arm: _dist([r['end_to_end_s'] for r in results if r['arm'] == arm and r['status'] == 'completed'])
                                     for arm in SM.ARM_POLICY},
                stops=[e for e in ev if e['event'] in ('GLOBAL_STOP', 'MODEL_STOP')],
                smoke=[e for e in ev if e['event'] in ('SMOKE_PASSED', 'SMOKE_FAILED')],
                attribution=('one shared writer production for the three state arms; GPU seconds are the session wall '
                             'clock incl. load/teardown; per-arm cold deployment owes the full bank construction and '
                             'its own updates (A cost_views)'))
    NA.jdump(out / 'cost.json', cost)
    files = {k: dict(path=p, sha256=sha(out / p)) for k, p in (('results', 'results.private.jsonl'),
             ('writers', 'writers.private.jsonl'), ('attempts', 'attempts.private.jsonl'), ('cost', 'cost.json'),
             ('manifest', 'manifest.json'))}
    head = dict(protocol='naa-state-seal-v1', result_kind=kind, final=bool(a.final), utc=now(), run_id=run_id,
                material_freeze_sha256=bundle.meta['a_material']['freeze_sha256'], policy_sha256=digest(POLICY),
                evaluation_overlay_sha256=manifest['a_evaluation']['overlay_sha256'],
                manifest_sha256=files['manifest']['sha256'], manifest_canonical_sha256=digest(manifest),
                execution_code_sha=manifest['executor_checkout_head'], bundle_sha256=sha(Path(a.bundle) / 'BUNDLE.json'),
                ledger_head_sha256=ledger.prev, files=files,
                statuses=dict(results=dict(Counter(r['status'] for r in results)), writers=dict(Counter(w['status'] for w in writers))),
                gold_read=False, scoring='A only (state_seal.score); B never opens the evaluation side')
    NA.jdump(out / 'EXPORT_SUMMARY.json', head)
    for p in out.iterdir():
        os.chmod(p, 0o444)
    print(json.dumps(dict(statuses=head['statuses'], attempts=len(attempts), gpu_seconds=cost['gpu_seconds'], run_id=run_id), indent=1))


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


# ------------------------------------------------------------------ state v2 diagnostic subset (B, 2026-11-30)
SELECTION_PROTOCOL = 'naa-state-v2-diagnostic-selection-v1'
# v2 (2026-11-30, A writer pilot PR #42): a bank may instead start from a hash-bound RECORDED old snapshot (seed)
SELECTION_PROTOCOLS = (SELECTION_PROTOCOL, 'naa-state-v2-diagnostic-selection-v2')
V2_PLAN_VERSION = 'naa-state-v2-diagnostic-plan-v1'


def plan_units(manifest, manifest_dir, bundle):
    """The executed plan: the bundle plan, or the hash-bound subset plan written next to a v2 manifest."""
    if not manifest.get('plan_file'):
        return bundle.plan
    f = Path(manifest_dir) / manifest['plan_file']
    if sha(f) != manifest['plan_sha256']:
        raise SystemExit('subset plan differs from manifest')
    return [SM.Unit(**r) for r in jl(f)]


def _seed(bundle, u, x, base_dir):
    """A recorded old snapshot as the real start of a bank (selection v2): hash-bound file, verified snapshot, same
    owner / history family, covering the WHOLE bank (its cutoff = the last chunk's cutoff). It is used as recorded:
    no entry added, no unknown/gap removed, no reference state (origin must be a model proposal). Where it was
    recorded is checked separately (seed_origin) against the run that wrote it."""
    spec = x['seed']
    f = Path(base_dir) / spec['file']
    if sha(f) != spec['file_sha256']:
        raise SystemExit('seed file differs from the selection: ' + spec['file'])
    state = json.loads(f.read_text())
    VS.verify_snapshot(state)
    bank, bps = bundle.a_bank(u.store_ref), bundle.a_writer_initial(u.store_ref)
    if state['snapshot_sha256'] != spec['snapshot_sha256'] or state['origin'] != 'model_proposal' or \
            (state['owner'], state['history_family']) != (bank['owner'], bank['history_family']) or \
            state['cutoff'] != bps[-1]['cutoff']:
        raise SystemExit('seed is not a recorded whole-bank snapshot of this bank: ' + u.unit_id)
    return state


def subset_plan(bundle, selection, base_dir=None):
    """Pre-declared subset of the frozen plan. Banks: a PREFIX of their chunks (a later chunk always sees the real
    state of the earlier ones), or (selection v2) zero chunks + a recorded seed snapshot of the whole bank.
    Groups: chosen arms, every scripted turn, updates omitted only where declared."""
    if selection.get('protocol') not in SELECTION_PROTOCOLS:
        raise SystemExit('selection protocol')
    by_id = {u.unit_id: u for u in bundle.plan}
    out, banks_done = [], {}
    for x in selection['units']:
        u = by_id[x['unit_id']]
        if u.policy == SM.STATE_BANK:
            n = x['chunks']
            if 'seed' in x:
                if selection['protocol'] == SELECTION_PROTOCOL or n != 0 or base_dir is None:
                    raise SystemExit('a seeded bank runs zero chunks (selection v2 only)')
                state = _seed(bundle, u, x, base_dir)
                notes = dict(u.notes, chunk_prefix=0, chunks_total=len(u.turns), seed_snapshot=state,
                             seed=dict(file_sha256=x['seed']['file_sha256'], snapshot_sha256=state['snapshot_sha256'],
                                       entries=len(state['entries']), coverage_gaps=len(state.get('coverage_gaps', [])),
                                       cutoff=state['cutoff']))
                out.append(SM.Unit(**{**u.__dict__, 'turns': [], 'notes': notes}))
                banks_done[u.store_ref] = True
                continue
            if not 1 <= n <= len(u.turns):
                raise SystemExit('bank chunk prefix')
            out.append(SM.Unit(**{**u.__dict__, 'turns': u.turns[:n], 'notes': dict(u.notes, chunk_prefix=n, chunks_total=len(u.turns))}))
            banks_done[u.store_ref] = n == len(u.turns)
        elif u.policy == SM.STATE_GROUP:
            if not banks_done.get(u.store_ref):
                raise SystemExit('a group needs its COMPLETE (or recorded-seed) bank earlier in the selection: ' + u.unit_id)
            arms = x['arms']
            if not arms or set(arms) - set(u.notes['arms']):
                raise SystemExit('selected arms must be new arms of the unit')
            skip = sorted(set(x.get('skip_updates', [])))
            if set(skip) - set(range(len(u.turns))):
                raise SystemExit('skip_updates turn')
            if any(t + 1 < len(u.turns) for t in skip):
                raise SystemExit('only updates after the last scripted turn may be omitted (no later turn reads them)')
            notes = dict(u.notes, arms=list(arms), cells={a: u.notes['cells'][a] for a in arms}, skip_updates=skip)
            out.append(SM.Unit(**{**u.__dict__, 'notes': notes}))
        else:
            raise SystemExit('selection holds bank or group units only')
    for unit, x in zip(out, selection['units']):         # A pilot chain name (bookkeeping only; never a model input)
        if x.get('chain_id'):
            unit.notes['pilot_chain'] = x['chain_id']
    return out


def seed_origin(bundle, units, origin_run):
    """Each seed must be the snapshot an earlier B run actually recorded after the bank's LAST chunk, and the one
    that run's first group writer actually read (so it is the real old start, not a constructed one)."""
    rows = jl(Path(origin_run) / 'model_out/writers.private.jsonl')
    by_bid = {r['blueprint_id']: (i, r) for i, r in enumerate(rows)}
    out = []
    for u in units:
        if u.policy != SM.STATE_BANK or 'seed' not in u.notes:
            continue
        seed = u.notes['seed_snapshot']
        bids = [w['request_blueprint_id'] for w in bundle.a_writer_initial(u.store_ref)]
        if any(b not in by_bid for b in bids):
            raise SystemExit('origin run did not process every chunk of ' + u.unit_id)
        i, last = by_bid[bids[-1]]
        readers = [(j, r['blueprint_id']) for j, r in enumerate(rows)
                   if r['phase'] == 'post_reply_user_state_update' and r['previous_sha256'] == seed['snapshot_sha256']]
        if last['snapshot'] != seed or not readers:
            raise SystemExit('seed is not the recorded last-chunk snapshot read by the origin run: ' + u.unit_id)
        out.append(dict(unit_id=u.unit_id, snapshot_sha256=seed['snapshot_sha256'], origin_writer_index=i,
                        origin_blueprint_id=bids[-1], origin_transitions=[by_bid[b][1]['transition'] for b in bids],
                        read_by_origin_writers=[dict(index=j, blueprint_id=b) for j, b in readers],
                        origin_writers_sha256=sha(Path(origin_run) / 'model_out/writers.private.jsonl')))
    return out


def _label_map(rows):
    return {r['original_blueprint_id']: r['position_id'] for r in rows}


def planned_sequence(units, labels):
    """Execution order of the plan in A's chain alphabet: W<i> writer, C<t>/G<t> controller/generator of turn t."""
    seq = {}
    for u in units:
        chain = (u.notes.get('pilot_chain') or u.store_ref)
        s = seq.setdefault(chain, [])
        if u.policy == SM.STATE_BANK:
            s += [labels.get(b, 'W?' + b[:8]) for b in u.turns]
            continue
        for t in range(len(u.turns)):
            for arm in u.notes['arms']:
                s += [f'C{t}', f'G{t}'] if len(u.notes['arms']) == 1 else [f'C{t}:{arm}', f'G{t}:{arm}']
            if t not in u.notes.get('skip_updates', ()):
                b = u.notes['updates'][t]
                s.append(labels.get(b, 'W?' + b[:8]))
    return seq


def pilot_binding(bundle, units, runtime_dir, freeze_file):
    """Cross-check of A's frozen pilot runtime (PR #42) against the executed plan BEFORE any output: file hashes as
    frozen, chain order / roots / owners / cutoffs / user turns, every writer's delivered legal user records and
    cutoff, history records = bundle records. Evaluation files of A are never opened here."""
    rt, freeze = Path(runtime_dir), json.loads(Path(freeze_file).read_text())
    bad = []
    for name, h in freeze['private_files'].items():
        if name.startswith('runtime/') and sha(rt / name.split('/', 1)[1]) != h:
            bad.append('hash ' + name)
    chains = json.loads((rt / 'chains.json').read_text())
    rows = jl(rt / 'writers8.private.jsonl')
    labels = _label_map(rows)
    seq = planned_sequence(units, labels)
    by_unit = {u.unit_id: u for u in units}
    planned = {}                                       # blueprint -> (phase, delivered, cutoff) exactly as the run builds them
    for u in units:
        if u.policy == SM.STATE_BANK:
            recs = bundle.a_records(u.store_ref)
            for bid, bp in zip(u.turns, bundle.a_writer_initial(u.store_ref)):
                planned[bid] = ('initial_history_construction', [recs[r['source_id']] for r in bp['legal_user_records']], bp['cutoff'])
        else:
            for t, q in enumerate(u.turns):
                if t in u.notes.get('skip_updates', ()):
                    continue
                order = u.cutoff_coordinate + 2 * t
                rec = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=order,
                           original_text=q, original_text_sha256=text_hash(q))
                planned[u.notes['updates'][t]] = ('post_reply_user_state_update', [rec], order + 1)
    key = lambda r: (r['source_id'], r['order'], r['speaker'], r['original_text'], r['original_text_sha256'])
    for r in rows:
        p = planned.get(r['original_blueprint_id'])
        if p is None or p[0] != r['phase'] or p[2] != r['cutoff'] or [key(x) for x in p[1]] != [key(x) for x in r['legal_user_records']]:
            bad.append('writer ' + r['position_id'])
    if set(planned) != set(labels):
        bad.append('writer set')
    roots = {}
    for c in chains:
        units_c = [u for u in units if u.notes.get('pilot_chain') == c['chain_id']]
        if seq.get(c['chain_id']) != c['sequence']:
            bad.append('sequence ' + c['chain_id'])
        bank = next((u for u in units_c if u.policy == SM.STATE_BANK), None)
        b = bundle.a_bank(bank.store_ref)
        root = bank.notes['seed_snapshot'] if 'seed' in bank.notes else VS.empty_state(b['owner'], b['history_family'])
        seed_file = json.loads((rt / c['seed_file']).read_text())
        if root['snapshot_sha256'] != c['seed_snapshot_sha256'] or seed_file != root:
            bad.append('root ' + c['chain_id'])
        roots[c['chain_id']] = dict(snapshot_sha256=root['snapshot_sha256'], recorded_seed='seed' in bank.notes,
                                    entries=len(root['entries']), coverage_gaps=len(root.get('coverage_gaps', [])))
        if c.get('unit_id'):
            g = by_unit.get(c['unit_id'])
            if g is None or g.notes.get('pilot_chain') != c['chain_id'] or list(g.turns) != c['user_turns'] or \
                    g.owner != c['owner'] or g.cutoff_coordinate != c['cutoff']:
                bad.append('group ' + c['chain_id'])
            hist = jl(rt / c['history_file'])
            recs = bundle.a_records(g.store_ref)
            if sha(rt / c['history_file']) != c['history_sha256'] or any(recs.get(h['source_id']) != h for h in hist) or \
                    len(hist) != len(recs):
                bad.append('history ' + c['chain_id'])
    return dict(protocol='naa-writer-pilot-binding-v1', passed=not bad, failed=bad, freeze_sha256=sha(freeze_file),
                runtime_files={n: h for n, h in freeze['private_files'].items() if n.startswith('runtime/')},
                sequence=seq, labels=labels, roots=roots,
                writers={r['position_id']: dict(blueprint_id=r['original_blueprint_id'], phase=r['phase'], cutoff=r['cutoff'],
                                                sources=len(r['legal_user_records'])) for r in rows},
                note='A evaluation/ files (old outputs, targets, reply contracts, POLICY) are not opened by B')


def _state_mechanism_v2(bundle):
    skills = C.SupportSkills(bundle.skills())
    mech = S2.mechanism()
    return dict(mech, state_budget=SO.VISIBLE_BUDGET, state_production_policy_sha256=digest(mech),
                rs_mechanism_sha256=digest(dict(selector=C.STATE_CONTROL_VERSION_V2, note=C.STATE_CONTROL_NOTE_V2,
                                                header=C.STATE_HEADER_V2, actions=list(C.ACTIONS),
                                                control_max_new_tokens=C.CONTROL_MAX_NEW_TOKENS, rs_from_selector=True)),
                legal_skill_catalog_sha256=digest(skills.catalog(sorted(skills.records))))


def _rates_by_kind(ledger_dir):
    ev = [json.loads(x) for f in sorted(Path(ledger_dir).glob('LEDGER*.jsonl')) for x in open(f)]
    res = [e for e in ev if e['event'] == 'ATTEMPT_RESULT']
    return {k: statistics.median([e['output_tokens'] for e in res if e['kind'] == k]) for k in ('control', 'reply', 'writer')}


def cmd_state_v2_manifest(a):
    """Manifest of the bounded v2 diagnostic: actual request sizes (static first positions hashed), bounds for the
    dynamic ones, measured throughput of the last real state run, and caps. A manifest is never an approval."""
    from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY
    t0 = time.monotonic()
    bundle = SM.Bundle(a.bundle)
    selection = json.loads(Path(a.selection).read_text())
    units = subset_plan(bundle, selection, base_dir=Path(a.selection).parent)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists')
    seeded = [u for u in units if 'seed' in u.notes]
    if seeded and not a.seed_origin_run:
        raise SystemExit('a recorded seed needs --seed-origin-run (where it was recorded)')
    origins = seed_origin(bundle, units, a.seed_origin_run) if seeded else []
    binding_a = None
    if a.a_pilot_runtime:
        binding_a = pilot_binding(bundle, units, a.a_pilot_runtime, a.a_pilot_freeze)
        if not binding_a['passed']:
            raise SystemExit('A pilot runtime differs from the plan: ' + json.dumps(binding_a['failed']))
    b = M.bind_inventory(M.MODELS['Qwen35'], a.inventory)
    tok_files = _qwen_files_ok(b)
    native = M.NativeTokenizer(b)
    decodes = {k: b.decode(n) for k, n in JOINT_DECODE_TOKENS.items()}
    binding = {**b.__dict__, 'g_id': b.g_id}
    skills = C.SupportSkills(bundle.skills())
    state_bound = SO.VISIBLE_BUDGET + native.count(C.STATE_HEADER_V2) + 16
    view_bound = SO.VISIBLE_BUDGET + 12 * 4 + 256           # writer view: kept items with ids + gap lines (<= render budget)
    note = native.count(C.STATE_CONTROL_NOTE_V2) + 8
    grow = 2 * (SM.OPEN_MAX_NEW_TOKENS + 256)
    positions = []
    for u in units:
        if u.policy == SM.STATE_BANK:
            bank, recs = bundle.a_bank(u.store_ref), bundle.a_records(u.store_ref)
            empty = VS.empty_state(bank['owner'], bank['history_family'])
            for k, (bid, bp) in enumerate(zip(u.turns, bundle.a_writer_initial(u.store_ref))):
                msgs = S2.writer_messages(empty, [recs[r['source_id']] for r in bp['legal_user_records']])
                ids = native.chat_ids(msgs)
                row = dict(position=SM.writer_position(bid), unit_id=u.unit_id, turn=k, kind='writer', blueprint_id=bid,
                           phase='initial_history_construction', empty_state_input_tokens=len(ids))
                if k == 0:
                    row.update(mode='static', input_tokens=len(ids),
                               model_input_sha256=Q.physical_identity(binding['g_id'], msgs, ids, decodes['writer']))
                else:
                    row.update(mode='dynamic', input_tokens=None, input_tokens_bound=len(ids) + view_bound)
                positions.append(row)
            continue
        twin = SM.Unit(**{**u.__dict__, 'unit_id': u.unit_id + '|probe', 'policy': 'base_self_select'})
        rows = {(r['turn'], r['kind']): r for r in probe(twin, bundle, native, skills, binding,
                                                         dict(reply=decodes['reply'], control=decodes['control']), template='v2')}
        reply0, ctrl0 = rows[(0, 'reply')], rows[(0, 'control')]
        bank = bundle.a_bank(u.store_ref)
        for t in range(len(u.turns)):
            for arm in u.notes['arms']:
                for kind in ('control', 'reply'):
                    n0 = ctrl0['input_tokens'] + note if kind == 'control' else reply0['input_tokens']
                    bound = n0 + (state_bound if arm != 'original_adaptive' else 0) + (grow if t else 0)
                    positions.append(dict(position=SM.arm_position(u.unit_id, arm, t, kind), unit_id=u.unit_id, turn=t,
                                          kind=kind, arm=arm, cell_id=u.notes['cells'][arm][t], mode='dynamic',
                                          input_tokens=None, input_tokens_bound=bound, non_state_input_tokens=n0))
            if t in u.notes.get('skip_updates', ()):
                continue
            bid = u.notes['updates'][t]
            rec = dict(source_id=f'{u.unit_id}:u{t}', owner_id=u.owner, speaker='user', order=u.cutoff_coordinate + 2 * t,
                       original_text=u.turns[t], original_text_sha256=text_hash(u.turns[t]))
            n = len(native.chat_ids(S2.writer_messages(VS.empty_state(bank['owner'], bank['history_family']), [rec])))
            positions.append(dict(position=SM.writer_position(bid), unit_id=u.unit_id, turn=t, kind='writer', blueprint_id=bid,
                                  phase='post_reply_user_state_update', mode='dynamic', input_tokens=None,
                                  empty_state_input_tokens=n, input_tokens_bound=n + view_bound))
    if {p['position'] for p in positions} != {p for u in units for p in u.positions()} or \
            len({p['position'] for p in positions}) != len(positions):
        raise SystemExit('positions differ from the subset plan')
    over = [p['position'] for p in positions if (p['input_tokens'] or p['input_tokens_bound']) > M.COMMON_INPUT_CAP]
    if over:
        raise SystemExit('positions over the common input cap: ' + json.dumps(over[:5]))
    rates = throughput(a.throughput_ledger)
    med = _rates_by_kind(a.throughput_ledger)

    def cost(p, worst):
        n_in = p['input_tokens'] or p['input_tokens_bound']
        cap = decodes[p['kind']]['max_new_tokens']
        n_out = cap if (worst or p['kind'] == 'writer') else min(cap, med[p['kind']])
        return n_in / rates['prefill_tok_s'] + n_out / rates['decode_tok_s'] + rates['overhead_s_per_call']

    exp = {p['position']: cost(p, False) for p in positions}
    wst = {p['position']: cost(p, True) for p in positions}
    load = rates['load_s'] + rates['teardown_s'] + 10
    worst_total = sum(wst.values()) + a.max_retries * max(wst.values()) + a.max_loads * load
    gpu_cap = float(min(a.max_gpu_seconds, math.ceil(worst_total / 100) * 100))
    if gpu_cap < worst_total:
        raise SystemExit(f'worst case {worst_total:.0f} s exceeds the GPU ceiling {a.max_gpu_seconds}')
    caps = dict(max_physical_calls=len(positions) + a.max_retries, max_gpu_seconds=gpu_cap, per_model_gpu_seconds=gpu_cap,
                max_attempts_per_request=2, max_retries_total=a.max_retries, max_model_loads_per_model=a.max_loads,
                load_seconds=900, request_seconds=150, consecutive_failure_stop=3, smoke_calls=min(16, len(positions)),
                smoke_max_length_stops=16, teardown_seconds=10, input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
    counts = dict(positions=len(positions), by_kind=dict(Counter(p['kind'] for p in positions)),
                  by_mode=dict(Counter(p['mode'] for p in positions)),
                  writer_phases=dict(Counter(p['phase'] for p in positions if p['kind'] == 'writer')),
                  units=len(units), new_terminals=sum(p['kind'] == 'reply' for p in positions),
                  control_calls=sum(p['kind'] == 'control' for p in positions), logical_positions=len(positions))
    out.mkdir(parents=True)
    NA.jsonl(out / 'positions.jsonl', positions)
    NA.jsonl(out / 'plan.jsonl', [u.__dict__ for u in units])
    (out / 'SELECTION.json').write_text(Path(a.selection).read_text())
    extra = {}
    if origins:
        NA.jdump(out / 'SEED_ORIGIN.json', dict(protocol='naa-seed-origin-v1', seeds=origins))
        extra['seeds'] = dict(file='SEED_ORIGIN.json', sha256=sha(out / 'SEED_ORIGIN.json'),
                              rule=('recorded old snapshot used as recorded: no entry added, no gap removed, no reference '
                                    'state; same snapshot contract (naa-valid-state-v1) so no schema migration is applied'))
    if binding_a:
        NA.jdump(out / 'PILOT_BINDING.json', binding_a)
        extra['a_pilot'] = dict(binding_file='PILOT_BINDING.json', binding_sha256=sha(out / 'PILOT_BINDING.json'),
                                freeze_sha256=binding_a['freeze_sha256'], handoff_sha256=a.a_pilot_handoff_sha256,
                                runtime_files=binding_a['runtime_files'])
    manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False, utc=now(),
                    scope=selection.get('scope') or ('NAA state v2 bounded diagnostic (researcher 2026-11-30, after PR #41): at most 8 real writer '
                           'positions in real chains + predeclared downstream controller/generator positions; base '
                           'Qwen3.5-9B; development material already exposed; no generalisation claim'),
                    bundle=dict(path=str(Path(a.bundle).resolve()), sha256=sha(Path(a.bundle) / 'BUNDLE.json')),
                    a_material=bundle.meta['a_material'], policy_sha256=digest(POLICY),
                    a_evaluation=dict(overlay_sha256=a.evaluation_overlay_sha256, policy_sha256=digest(POLICY),
                                      note='A evaluation identity as handed over by A; B never opens it'),
                    state_mechanism=_state_mechanism_v2(bundle),
                    generator_template='v2', generator_template_sha256=digest(dict(guidance=C.GENERATOR_GUIDANCE_V2,
                                                                                    header=C.STATE_HEADER_V2)),
                    plan_file='plan.jsonl', plan_sha256=sha(out / 'plan.jsonl'), plan_version=V2_PLAN_VERSION,
                    selection_sha256=sha(out / 'SELECTION.json'),
                    model_order=['Qwen35'], bindings={'Qwen35': {**binding, 'decode': decodes['writer']}},
                    checkpoints={'Qwen35': NA.checkpoint_headers(b)}, tokenizer_files_sha256=tok_files,
                    decode=decodes, decode_by_kind=True, runtime=runtime_identity(), caps=caps, counts=counts,
                    positions_file='positions.jsonl', positions_sha256=sha(out / 'positions.jsonl'),
                    positions=[{k: p.get(k) for k in ('position', 'mode', 'model_input_sha256', 'candidates')} for p in positions],
                    versions=dict(companion=C.COMPANION_VERSION, control=C.CONTROL_VERSION, state_control=C.STATE_CONTROL_VERSION_V2,
                                  state_contract=VS.VERSION, state_wire=S2.VERSION, state_render=S2.RENDER_VERSION,
                                  run=SR.SYSTEM_RUN_VERSION, plan=V2_PLAN_VERSION, bundle=SM.BUNDLE_VERSION,
                                  request=Q.REQUEST_VERSION, binding=M.BINDING_VERSION),
                    executor_checkout_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    order_rule='selection order: each bank (chunk prefix or recorded seed) before any group that reads it',
                    **extra)
    manifest['scope_sha256'] = digest({k: manifest[k] for k in ('positions_sha256', 'model_order', 'caps', 'versions')})
    NA.jdump(out / 'MANIFEST.json', manifest)
    est = dict(manifest_sha256=digest(manifest), manifest_file_sha256=sha(out / 'MANIFEST.json'), counts=counts, caps=caps,
               throughput=dict(rates, output_tokens_median_by_kind=med), expected_gpu_s=round(sum(exp.values()) + load),
               worst_case_gpu_s=round(worst_total),
               by_position=[dict(position=p['position'], kind=p['kind'], mode=p['mode'],
                                 input_tokens=p['input_tokens'] or p['input_tokens_bound'],
                                 planning_s=round(exp[p['position']], 1), worst_s=round(wst[p['position']], 1)) for p in positions],
               basis=dict(planning=('rates of the last real state run (B ledger c6000aa0); control/reply outputs at that '
                                    'run\'s median per kind; EVERY writer at its 1536 cap'),
                          worst=('every call at its output cap and input bound; all retries at the most expensive position; '
                                 'every allowed load + teardown + 10 s')),
               cpu_seconds=round(time.monotonic() - t0, 1))
    NA.jdump(out / 'MATERIALIZE_SUMMARY.json', est)
    print(json.dumps({k: est[k] for k in ('manifest_sha256', 'manifest_file_sha256', 'counts', 'expected_gpu_s',
                                          'worst_case_gpu_s', 'caps')}, indent=1))


def cmd_state_v2_export(a):
    """Seal of the diagnostic run: writers (input, output, transition, snapshot), cells (actual state text, control
    and reply wires), attempts, cost (retries counted per logical POSITION, not per cell: E04), manifest copy."""
    import shutil
    from metacom_pm.need_aware.runtime.ledger import Ledger
    manifest = load_manifest(a.manifest_dir)
    bundle = SM.Bundle(a.bundle)
    units = plan_units(manifest, a.manifest_dir, bundle)
    kind, root, out = a.kind, Path(a.run_root), Path(a.out)
    if out.exists():
        raise SystemExit('export exists (immutable)')
    ledger = Ledger(root / ('model' if kind == 'model' else 'plumbing'), manifest_sha256=digest(manifest))
    run_out = root / ('model_out' if kind == 'model' else 'plumbing_out')
    eps = {e['cell_id']: e for e in jl(run_out / 'episodes.private.jsonl')} if (run_out / 'episodes.private.jsonl').exists() else {}
    wrows = {w['blueprint_id']: w for w in jl(run_out / 'writers.private.jsonl')} if (run_out / 'writers.private.jsonl').exists() else {}
    ev = ledger.events
    ledger_dir = root / ('model' if kind == 'model' else 'plumbing')
    run_id = f'naa-state-v2-{kind}:' + ev[0]['event_sha256'][:24]
    attempts, open_ = {}, {}
    for e in ev:
        if e['event'] == 'ATTEMPT_START':
            aid = f"{e['logical_id']}#{e['attempt']}"
            open_[(e['logical_id'], e['attempt'])] = aid
            attempts[aid] = dict(attempt_id=aid, position=e['logical_id'], kind=e.get('kind'), status='failed',
                                 request_sha256=e['request_sha256'], model_input_sha256=e['model_input_sha256'],
                                 max_new_tokens=e.get('max_new_tokens'), input_tokens=e['input_tokens'], output_tokens=None,
                                 generation_s=None, finish_reason=None)
        elif e['event'] in ('ATTEMPT_RESULT', 'ATTEMPT_FAILED', 'ATTEMPT_INVALID'):
            x = attempts[open_[(e['logical_id'], e['attempt'])]]
            if e['event'] == 'ATTEMPT_RESULT':
                x.update(status='completed', output_tokens=e['output_tokens'], generation_s=(e['generation_ns'] or 0) / 1e9,
                         finish_reason=e['finish_reason'])
            else:
                x.update(error=e.get('error'))
    per_pos = Counter(x['position'] for x in attempts.values())
    known = {}                              # every state this run could read: roots (empty genesis / recorded seed) + outputs
    for u in units:
        if u.policy == SM.STATE_BANK:
            b = bundle.a_bank(u.store_ref)
            root_state = u.notes['seed_snapshot'] if 'seed' in u.notes else VS.empty_state(b['owner'], b['history_family'])
            known[root_state['snapshot_sha256']] = root_state
    known.update({w['snapshot']['snapshot_sha256']: w['snapshot'] for w in wrows.values() if w.get('snapshot')})
    writers = []
    for u in units:
        bids = u.turns if u.policy == SM.STATE_BANK else [b for t, b in enumerate(u.notes['updates'])
                                                          if t not in u.notes.get('skip_updates', ())]
        for bid in bids:
            w = wrows.get(bid)
            writers.append(dict(blueprint_id=bid, unit_id=u.unit_id,      # a call made but the step cut by a stop: 'stopped'
                                status='stopped' if per_pos.get(SM.writer_position(bid)) else 'not_executed') if w is None else
                           {**{k: w.get(k) for k in ('blueprint_id', 'unit_id', 'phase', 'status', 'transition', 'decode_error',
                                                     'codec', 'envelope_normalization', 'output', 'finish_reason', 'messages',
                                                     'messages_sha256', 'request_sha256', 'previous_sha256', 'snapshot',
                                                     'wire', 'timing_ns')},
                            'delivered': w.get('delivered'), 'previous_snapshot': known.get(w.get('previous_sha256')),
                            'call': w.get('call'), 'failure_reason': w.get('failure_reason'),
                            # host acceptance is protocol acceptance only; B never judges meaning (A reviews it)
                            'protocol_acceptance': w.get('transition') == 'validated_delta', 'semantic_status': 'not_judged_by_B'})
    cells = []
    for u in units:
        if u.policy != SM.STATE_GROUP:
            continue
        for arm in u.notes['arms']:
            for t, cid in enumerate(u.notes['cells'][arm]):
                e = eps.get(cid)
                if e is None:
                    called = any(per_pos.get(SM.arm_position(u.unit_id, arm, t, k)) for k in ('control', 'reply'))
                    cells.append(dict(cell_id=cid, unit_id=u.unit_id, arm=arm, turn=t,
                                      status='stopped' if called else 'not_executed'))
                    continue
                tr, d = e['trace'], e['trace']['decision']
                cells.append(dict(cell_id=cid, unit_id=u.unit_id, arm=arm, turn=t, status='completed', reply=e['reply'],
                                  reply_messages=e['reply_messages'], state_text=(tr['state'] or {}).get('rendered'),
                                  state_snapshot_sha256=(tr['state'] or {}).get('snapshot_sha256'),
                                  control_messages=d.get('control_messages'), controller_raw=d.get('control_raw_output'),
                                  controller_action=d['controller_action'], executed_route=d['arm'],
                                  parse_failure=d.get('parse_failure'), fallback=bool(d.get('fallback_used')),
                                  history_read=list(zip(tr['memory_ids'], tr['memory_hashes'])), skill_id=tr['skill_id'],
                                  reply_finish_reason=tr['generator_call'].get('finish_reason'),
                                  reply_output_tokens=tr['generator_call'].get('output_tokens'),
                                  generator_template=tr.get('generator_template'), recovery=tr['recovery'],
                                  state_snapshot=known.get((tr['state'] or {}).get('snapshot_sha256')),
                                  recent_messages=tr.get('recent_messages'), skill=tr.get('skill'),
                                  calls={k: {x: v.get(x) for x in ('logical_id', 'request_sha256', 'model_input_sha256', 'input_tokens',
                                                                   'output_tokens', 'finish_reason', 'generation_ns',
                                                                   'first_token_latency_ns', 'decode')}
                                         for k, v in (('control', d.get('control_call') or {}), ('reply', tr['generator_call']))},
                                  timing_ns=tr['timing_ns'], semantic_status='not_judged_by_B'))
    seeds = [{k: e[k] for k in ('unit_id', 'snapshot_sha256', 'entries', 'gaps', 'model_calls')}
             for e in ev if e['event'] == 'STATE_SEED_LOADED']
    for u in units:                         # every planned failure / unexecuted position stays in the seal
        if 'seed' in u.notes and u.unit_id not in {x['unit_id'] for x in seeds}:
            seeds.append(dict(unit_id=u.unit_id, snapshot_sha256=u.notes['seed']['snapshot_sha256'], status='not_executed'))
    out.mkdir(parents=True)
    NA.jsonl(out / 'writers.private.jsonl', writers)
    NA.jsonl(out / 'cells.private.jsonl', cells)
    NA.jsonl(out / 'attempts.private.jsonl', list(attempts.values()))
    shutil.copyfile(Path(a.manifest_dir) / 'MANIFEST.json', out / 'manifest.json')
    sess = defaultdict(dict)                 # occupied-GPU wall per session: load / generation / teardown / the rest
    for e in ev:
        if e.get('session_id') and e['event'] in ('LOAD_START', 'LOAD_OK', 'TEARDOWN_START', 'MODEL_SESSION_END'):
            sess[e['session_id']][e['event']] = e['session_elapsed_s']
    load_s = sum(x['LOAD_OK'] - x['LOAD_START'] for x in sess.values() if 'LOAD_OK' in x and 'LOAD_START' in x)
    tear_s = sum(x['MODEL_SESSION_END'] - x['TEARDOWN_START'] for x in sess.values() if 'MODEL_SESSION_END' in x and 'TEARDOWN_START' in x)
    gen_s = sum(x['generation_s'] or 0 for x in attempts.values())
    wns = lambda k: sum((w.get('timing_ns') or {}).get(k, 0) for w in writers)
    cns = lambda k: sum((c.get('recovery') or {}).get('timing_ns', {}).get(k, 0) for c in cells if c['status'] == 'completed')
    planned = [p['position'] for p in manifest['positions']]
    settled = {x['position'] for x in attempts.values() if x['status'] == 'completed'}
    cost = dict(protocol='naa-state-v2-cost-v1', run_id=run_id, physical_attempts=len(attempts),
                retries=sum(n - 1 for n in per_pos.values()), gpu_seconds=round(ledger.gpu_seconds(), 3),
                model_loads=sum(ledger.model_loads().values()),
                by_kind={k: dict(attempts=len(v), completed=sum(x['status'] == 'completed' for x in v),
                                 input_tokens=sum(x['input_tokens'] or 0 for x in v), output_tokens=sum(x['output_tokens'] or 0 for x in v),
                                 generation_s=round(sum(x['generation_s'] or 0 for x in v), 3),
                                 length_stops=sum(x['finish_reason'] == 'length' for x in v))
                         for k, v in ((k, [x for x in attempts.values() if x['kind'] == k]) for k in ('writer', 'control', 'reply'))},
                writer_transitions=dict(Counter(w.get('transition', 'not_executed') for w in writers)),
                positions=dict(planned=len(planned), completed=len(settled & set(planned)),
                               not_completed=sorted(set(planned) - settled)),
                gpu_wall=dict(load_s=round(load_s, 3), generation_s=round(gen_s, 3), teardown_s=round(tear_s, 3),
                              other_in_session_s=round(ledger.gpu_seconds() - load_s - gen_s - tear_s, 3),
                              note='occupied-GPU wall = session elapsed (load + calls + in-session CPU work + teardown)'),
                cpu_ns=dict(writer_call_wall=wns('call_wall'), writer_transition=wns('transition'), writer_persist=wns('persist'),
                            cell_history_reload=cns('history_reload'), cell_state_load=cns('state_load'),
                            cell_render_memory_agent_build=cns('render_memory_agent_build')),
                seeds=seeds,
                stops=[e for e in ev if e['event'] in ('GLOBAL_STOP', 'MODEL_STOP')],
                smoke=[e for e in ev if e['event'] in ('SMOKE_PASSED', 'SMOKE_FAILED')])
    NA.jdump(out / 'cost.json', cost)
    (out / 'ledger').mkdir()                 # the raw hash-chained ledger, byte copies
    for f in sorted(ledger_dir.glob('LEDGER*.jsonl')):
        shutil.copyfile(f, out / 'ledger' / f.name)
    receipt = dict(protocol='naa-state-v2-resource-receipt-v1', run_id=run_id, result_kind=kind,
                   approved_caps={k: manifest['caps'][k] for k in ('max_physical_calls', 'max_retries_total', 'max_model_loads_per_model',
                                                                    'max_gpu_seconds', 'max_attempts_per_request')},
                   actual=dict(physical_attempts=cost['physical_attempts'], technical_retries=cost['retries'],
                               model_loads=cost['model_loads'], gpu_seconds=cost['gpu_seconds'], gpu_wall=cost['gpu_wall'],
                               by_kind=cost['by_kind'], positions=cost['positions']),
                   within_caps=dict(physical_attempts=cost['physical_attempts'] <= manifest['caps']['max_physical_calls'],
                                    retries=cost['retries'] <= manifest['caps']['max_retries_total'],
                                    loads=cost['model_loads'] <= manifest['caps']['max_model_loads_per_model'],
                                    gpu_seconds=cost['gpu_seconds'] <= manifest['caps']['max_gpu_seconds']),
                   stops=[e.get('reason') for e in cost['stops']], ledger_head_sha256=ledger.prev,
                   basis='ledger session stamps (occupied-GPU wall incl. load and teardown); per-attempt tokens and generation time')
    NA.jdump(out / 'RESOURCE_RECEIPT.json', receipt)
    files = {k: dict(path=p, sha256=sha(out / p)) for k, p in (('writers', 'writers.private.jsonl'), ('cells', 'cells.private.jsonl'),
             ('attempts', 'attempts.private.jsonl'), ('cost', 'cost.json'), ('manifest', 'manifest.json'),
             ('resource_receipt', 'RESOURCE_RECEIPT.json'))}
    files.update({'ledger/' + f.name: dict(path='ledger/' + f.name, sha256=sha(f)) for f in sorted((out / 'ledger').iterdir())})
    head = dict(protocol='naa-state-v2-seal-v1', result_kind=kind, final=bool(a.final), utc=now(), run_id=run_id,
                manifest_sha256=files['manifest']['sha256'], manifest_canonical_sha256=digest(manifest),
                execution_code_sha=manifest['executor_checkout_head'], bundle_sha256=sha(Path(a.bundle) / 'BUNDLE.json'),
                ledger_head_sha256=ledger.prev, files=files, gold_read=False,
                statuses=dict(writers=dict(Counter(w['status'] for w in writers)), cells=dict(Counter(c['status'] for c in cells))))
    NA.jdump(out / 'EXPORT_SUMMARY.json', head)
    for f in [*out.iterdir(), *(out / 'ledger').iterdir()]:
        if f.is_file():
            os.chmod(f, 0o444)
    print(json.dumps(dict(run_id=run_id, statuses=head['statuses'], cost={k: cost[k] for k in (
        'physical_attempts', 'retries', 'gpu_seconds', 'model_loads', 'writer_transitions')}), indent=1))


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
    if a.export_cmd not in ('export', 'joint-state-export', 'state-v2-export'):
        raise SystemExit('unknown export command')
    export = (f'cd {exec_root}/project && PYTHONPATH=src CUDA_VISIBLE_DEVICES= TMPDIR={run_root}/tmp {ex_py} '
              f'scripts/need_aware/naa_system.py {a.export_cmd} --kind model --final --manifest-dir {a.manifest_dir} '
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
    x.add_argument('--plumbing-writer', choices=('none', 'echo', 'echo-retract'), default='none',
                   help='echo: CPU stand-in writer that emits syntactically valid compact operations (interface test only)')
    e = s.add_parser('export')
    for k in ('manifest-dir', 'bundle', 'run-root', 'out'):
        e.add_argument('--' + k, required=True)
    e.add_argument('--kind', choices=('model', 'plumbing'), required=True); e.add_argument('--final', action='store_true')
    sb = s.add_parser('joint-state-bundle'); sb.add_argument('--material', required=True)
    sb.add_argument('--joint-bundle', required=True); sb.add_argument('--out', required=True)
    sb.add_argument('--threads', type=int, default=8)
    sm = s.add_parser('joint-state-manifest'); sm.add_argument('--bundle', required=True); sm.add_argument('--out', required=True)
    sm.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    sm.add_argument('--throughput-ledger', required=True)
    sm.add_argument('--a-max-physical', type=int, default=360); sm.add_argument('--a-max-gpu-seconds', type=float, default=14000)
    sm.add_argument('--a-max-loads', type=int, default=2); sm.add_argument('--a-max-retries', type=int, default=40)
    sm.add_argument('--evaluation-overlay-sha256', required=True, help='A overlay FREEZE sha as handed over by A (B never opens it)')
    se = s.add_parser('joint-state-export')
    for k in ('manifest-dir', 'bundle', 'run-root', 'out'):
        se.add_argument('--' + k, required=True)
    se.add_argument('--kind', choices=('model', 'plumbing'), required=True); se.add_argument('--final', action='store_true')
    v = s.add_parser('state-v2-manifest', help='bounded v2 diagnostic subset (B, 2026-11-30)')
    for k in ('bundle', 'selection', 'out', 'throughput-ledger'):
        v.add_argument('--' + k, required=True)
    v.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    v.add_argument('--max-retries', type=int, default=6); v.add_argument('--max-loads', type=int, default=1, choices=(1, 2))
    v.add_argument('--max-gpu-seconds', type=float, default=2000)
    v.add_argument('--evaluation-overlay-sha256', required=True)
    v.add_argument('--seed-origin-run', default=None, help='B run that recorded the seed snapshots (selection v2)')
    v.add_argument('--a-pilot-runtime', default=None); v.add_argument('--a-pilot-freeze', default=None)
    v.add_argument('--a-pilot-handoff-sha256', default=None)
    ve = s.add_parser('state-v2-export')
    for k in ('manifest-dir', 'bundle', 'run-root', 'out'):
        ve.add_argument('--' + k, required=True)
    ve.add_argument('--kind', choices=('model', 'plumbing'), required=True); ve.add_argument('--final', action='store_true')
    l = s.add_parser('launcher')
    for k in ('exec-root', 'bundle', 'manifest-dir', 'run-root', 'approval', 'python', 'handoff'):
        l.add_argument('--' + k, required=True)
    l.add_argument('--receipt', action='append', default=[])
    l.add_argument('--export-cmd', default='export', choices=('export', 'joint-state-export', 'state-v2-export'))
    a = p.parse_args()
    dict(**{'rule-stats': cmd_rule_stats, 'bundle': cmd_bundle, 'manifest': cmd_manifest, 'sandbox-check': cmd_sandbox_check,
            'run': cmd_run, 'export': cmd_export, 'launcher': cmd_launcher, 'joint-state-bundle': cmd_joint_state_bundle,
            'joint-state-manifest': cmd_joint_state_manifest, 'joint-state-export': cmd_joint_state_export,
            'state-v2-manifest': cmd_state_v2_manifest, 'state-v2-export': cmd_state_v2_export})[a.cmd](a)


if __name__ == '__main__':
    main()
