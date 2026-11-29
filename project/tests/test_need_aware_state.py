"""Joint state integration (A material contract + B runtime, 2026-11-30). CPU only. Scripted backends keep the
real worker's admission rules; nothing here is a model result, and no scripted operation is evidence that the
real generator writes good state."""
import json

import pytest

from test_need_aware_system import SKILL, FakeNative, base_store, count
from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.agent import system_material as SM
from metacom_pm.need_aware.agent import system_run as SR
from metacom_pm.need_aware.data import valid_state as VS
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.runtime import hf_worker as HW
from metacom_pm.need_aware.runtime import models as M
from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes, kind_decodes
from metacom_pm.need_aware.runtime.ledger import Ledger
from metacom_pm.need_aware.runtime.requests import physical_identity
from metacom_pm.rl1v3.generator.limited_run import AdmissionError

OWNER = 'pm2:7'


def rec(order, text, *, sid=None, role='user'):
    return dict(source_id=sid or f'r{order}', owner_id=OWNER, speaker=role, order=order, original_text=text,
                original_text_sha256=text_hash(text))


from metacom_pm.need_aware.data import semantic_state_ops as SO
from metacom_pm.need_aware.data import state_failure as SF


def entry(i, order, quote=None, **kw):
    e = dict(entry_id=f'S{i}', subject=dict(type='self', entity='self'), kind='preference', slot=f'slot{i}', value=f'value {i}',
             assertion_scope='explicit_user_statement', status='active', valid_until=None,
             evidence=[dict(source_order=order, **({'quote': quote} if quote else {}))], supersedes=[], unknown_reason='')
    e.update(kw)
    return dict(op='upsert', entry=e)


def step(prev, ops, delivered, cutoff=20, count=lambda s: len(s.split()), budget=SO.VISIBLE_BUDGET):
    """Exactly the B runtime transition (system_run._writer) for a completed call."""
    raw = json.dumps(dict(operations=ops))
    try:
        d = SO.bounded_decoder(count, budget=budget)(raw, prev, cutoff, 'req', delivered)
        return VS.apply_delta(prev, d, {r['source_id']: r for r in delivered}), None
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        reason = SF.classify_failure(exc)
        return SF.failure_snapshot(prev, delivered, cutoff, 'req', reason), reason


# ------------------------------------------------------------------ A codec + capacity + frozen failure policy
def test_host_binds_exact_quotes_and_ambiguity_is_an_atomic_failure():
    a = rec(1, 'I love hiking. I love hiking in summer most.')
    s0 = VS.empty_state(OWNER, 'f')
    s, why = step(s0, [entry(1, 1, 'in summer most')], [a])
    ev = s['entries'][0]['evidence'][0]
    assert why is None and a['original_text'][ev['char_start']:ev['char_end']] == 'in summer most'
    assert ev['source_sha256'] == a['original_text_sha256'] and s['entries'][0]['subject']['entity'] == OWNER
    for bad in ([entry(2, 1, 'I love hiking')], [entry(2, 1, 'not in it')], [entry(2, 9)],
                [entry(2, 1, subject=dict(type='unknown', entity='x'))], [entry(2, 1, assertion_scope='quoted_draft')]):
        f, why = step(s, bad, [a])
        assert why == 'model_operation_invalid' and f['coverage_gaps'][-1]['semantic_coverage'] == 'unknown'
        assert f['last_valid_snapshot_sha256'] == s['snapshot_sha256'] and all(e['status'] == 'unknown' for e in f['entries'])
    raw_bad = SF.failure_snapshot(s0, [a], 20, 'req', SF.classify_failure(json.JSONDecodeError('x', 'x', 0)))
    assert raw_bad['coverage_gaps'][0]['reason'] == 'model_parse_error'


def test_capacity_limit_is_one_rule_for_runtime_and_replay():
    rs = [rec(i, f'fact number {i} here') for i in range(1, 15)]
    s, why = step(VS.empty_state(OWNER, 'f'), [entry(i, i) for i in range(1, 14)], rs)
    assert why == 'model_operation_invalid' and not s['entries']                # 13 usable > 12 -> atomic failure
    s, why = step(VS.empty_state(OWNER, 'f'), [entry(i, i) for i in range(1, 4)], rs[:3], budget=40)
    assert why == 'model_operation_invalid'
    s, why = step(VS.empty_state(OWNER, 'f'), [entry(i, i) for i in range(1, 13)], rs)
    assert why is None and len(s['entries']) == 12
    s2, why = step(s, [dict(op='archive', entry_id='S1', reason='capacity'), entry(13, 13)], rs)
    assert why is None and sum(e['status'] in ('active', 'unknown') for e in s2['entries']) == 12


def test_withdrawal_tombstone_and_failed_update_never_assert_old_values():
    a, b = rec(1, 'I love horror films.'), rec(3, 'Please forget my film taste.')
    s, _ = step(VS.empty_state(OWNER, 'f'), [entry(1, 1, 'horror films', slot='films', value='loves horror films')], [a])
    t = dict(op='retract', entry_id='T1', subject=dict(type='self', entity='self'), slot='films',
             evidence=[dict(source_order=3, quote='forget my film taste')])
    s2, why = step(s, [t], [b])
    shown = SF.render_with_gaps(s2, count_tokens=len, budget=10 ** 6)
    assert why is None and 'horror' not in shown and 'Do not use or redisclose' in shown
    f, why = step(s, [dict(op='retract', entry_id='T1', subject=dict(type='self', entity='self'), slot='films',
                           evidence=[dict(source_order=3, quote='forget my tastes')])], [b])     # bad quote: atomic failure
    shown = SF.render_with_gaps(f, count_tokens=len, budget=10 ** 6)
    assert why == 'model_operation_invalid' and 'loves horror films' not in shown and 'unknown_coverage' in shown


# ------------------------------------------------------------------ real worker: three frozen decodes by call kind
class Reached(Exception):
    pass


class Clock:
    boot_id = 'x'

    def stamp(self):
        return 0


class Tok:
    def apply_chat_template(self, *a, **k):
        raise Reached('admission passed')


B = M.QWEN35
TABLE = dict(control=B.decode(8), reply=B.decode(384), writer=B.decode(1536))


def wreq(decode, kind=None):
    msgs, ids = [{'role': 'user', 'content': 'x'}], [1, 2]
    r = dict(request_sha256=physical_identity(B.g_id, msgs, ids, decode), g_id=B.g_id, messages=msgs, input_ids=ids,
             decode=decode)
    if kind:
        r['kind'] = kind
    return json.loads(json.dumps(r))


def wstate(kinds):
    return dict(torch=None, tok=Tok(), model=None, spec=json.loads(json.dumps(dict(g_id=B.g_id, decode=TABLE['writer']))),
                decodes=json.loads(json.dumps(list(TABLE.values()))), kind_decodes=json.loads(json.dumps(kinds)), inferences=0)


def test_real_worker_binds_each_call_kind_to_its_own_frozen_decode():
    cmd = lambda d, k=None: dict(request=wreq(d, k), input_cap=12000, backend_cap=16384)
    for k, d in TABLE.items():
        with pytest.raises(Reached):
            HW._generate(wstate(TABLE), cmd(d, k), Clock())
    for k, d in (('control', TABLE['reply']), ('reply', TABLE['writer']), ('writer', TABLE['reply']),
                 ('control', TABLE['writer'])):
        with pytest.raises(AdmissionError, match='decode differs'):                   # no kind may borrow another cap
            HW._generate(wstate(TABLE), cmd(d, k), Clock())
    with pytest.raises(AdmissionError, match='decode differs'):                       # kind missing under a table
        HW._generate(wstate(TABLE), cmd(TABLE['reply']), Clock())
    with pytest.raises(AdmissionError, match='decode differs'):                       # kind tag without a table
        HW._generate(wstate({}), cmd(TABLE['reply'], 'reply'), Clock())
    bad = dict(TABLE, reply=dict(TABLE['reply'], do_sample=True))
    with pytest.raises(AdmissionError, match='kind decode table'):
        HW._load(dict(spec=dict(decode=TABLE['writer']), runtime={}, decodes=list(TABLE.values()), kind_decodes=bad), Clock())
    p = PlumbingBackend(dict(decode=TABLE['writer']), decodes=list(TABLE.values()), kinds=TABLE); p.load(1)
    assert p.generate(wreq(TABLE['control'], 'control'), 1)['plumbing']
    with pytest.raises(AdmissionError, match='decode differs'):                       # the stand-in applies the same rule
        p.generate(wreq(TABLE['reply'], 'control'), 1)
    m = dict(decode=TABLE, decode_by_kind=True)
    assert kind_decodes(m) == TABLE and declared_decodes(m) == [TABLE['control'], TABLE['reply'], TABLE['writer']]
    assert kind_decodes(dict(decode=TABLE)) == {}                                     # joint2-style manifests unchanged


# ------------------------------------------------------------------ arms
def test_state_arms_share_selector_and_state_and_override_only_raw_memory(tmp_path):
    task, store = base_store(tmp_path)
    text = '{"entries": ["example state"]}'
    seen = {}
    for pol, action in (('state_only', 'MS_RS'), ('state_fixed', 'RS'), ('state_adaptive', 'MS'), ('base_self_select', 'MS')):
        cap, ctrl = [], []
        st = pol != 'base_self_select'
        ag = C.CompanionAgent(C.History(task.persona_group, base=store), lambda m: (cap.append(m), dict(text='ok'))[1],
                              C.Memory(count, C.B1_BUDGET), skills=C.SupportSkills([SKILL]), available_skill_ids=['jrs:1'],
                              policy=pol, control=lambda m, a=action: (ctrl.append(m), dict(text=a))[1],
                              state_text=text if st else None, state_sha256='s' if st else None)
        r = ag.step('Suggest a hobby.')
        d = r['trace']['decision']
        seen[pol] = (d['controller_action'], d['memory'], d['support'], bool(r['trace']['memory_ids']), r['trace']['skill_id'])
        if st:
            assert text in ctrl[0][0]['content'] and cap[0][-1]['content'].startswith(C.STATE_HEADER + '\n' + text)
            assert r['trace']['state']['rendered'] == text
        else:
            assert text not in ctrl[0][0]['content'] and text not in cap[0][-1]['content'] and r['trace']['state'] is None
    assert seen == {'state_only': ('MS_RS', False, True, False, 'jrs:1'), 'state_fixed': ('RS', True, True, True, 'jrs:1'),
                    'state_adaptive': ('MS', True, False, True, None), 'base_self_select': ('MS', True, False, True, None)}


# ------------------------------------------------------------------ driver on a synthetic A-like material
class JointBundle:
    def __init__(self, store, records, bank, winit, wupd):
        self.s, self.r, self.b, self.wi, self.wu = store, records, bank, winit, wupd

    def store(self, ref): return self.s
    def vectors(self, ref): return None
    def query_vectors(self): return {}
    def skills(self): return [SKILL]
    def a_records(self, ref): return dict(self.r)
    def a_bank(self, ref): return self.b
    def a_writer_initial(self, ref): return list(self.wi)
    def a_writer_updates(self, uid): return [w for w in self.wu if w['unit_id'] == uid]


def material(tmp_path):
    task, store = base_store(tmp_path)
    records = {u.unit_id: dict(source_id=u.unit_id, owner_id=u.owner_id, speaker=u.speaker, order=u.order,
                               original_text=u.original_text, original_text_sha256=u.original_text_sha256) for u in store.units}
    users = [r for r in records.values() if r['speaker'] == 'user']
    bank = dict(bank_id='bank0', owner=OWNER, history_family='fam', cutoff=store.cutoff, chunks=1)
    winit = [dict(request_blueprint_id='w-init', bank_id='bank0', index=0, cutoff=store.cutoff, phase='initial_history_construction',
                  legal_user_records=[dict(source_id=r['source_id'], source_sha256=r['original_text_sha256'],
                                           order=r['order'], text=r['original_text']) for r in users])]
    tasks = [dict(unit_id='state-regression:x', owner=OWNER, history_family='fam', bank_id='bank0', cutoff=store.cutoff,
                  user_turns=['I hate loud noise.', 'Hi there, how are you?', 'Plan my Saturday.'], recent_turns=2, available_skill_ids=['jrs:1']),
             dict(unit_id='state:main', owner=OWNER, history_family='fam', bank_id='bank0', cutoff=store.cutoff,
                  user_turns=['Any dinner idea?'], recent_turns=2, available_skill_ids=['jrs:1'])]
    wupd = [dict(request_blueprint_id=f'w-{t["unit_id"]}-{k}', unit_id=t['unit_id'], turn=k, source_order=store.cutoff + 2 * k,
                 phase='post_reply_user_state_update',
                 user_sha256=text_hash(q)) for t in tasks for k, q in enumerate(t['user_turns'])]
    plan = []
    for t in tasks:
        for k in range(len(t['user_turns'])):
            for arm in SM.ARM_POLICY:
                reuse = arm == 'original_adaptive' and t['unit_id'].startswith('state-regression:')
                plan.append(dict(cell_id=digest([t['unit_id'], arm, k]), task_id=t['unit_id'], turn=k, arm=arm,
                                 execution='reuse_prior_sealed' if reuse else 'new_request'))
    units, counts = SM.build_joint_state_plan(tasks, [bank], winit, wupd, plan)
    return units, counts, JointBundle(store, records, bank, winit, wupd)


def joint_run(tmp_path, backend_cls=None, tamper=None, physical_cap=None):
    import sys
    from test_need_aware_system import SCRIPTS
    sys.path.insert(0, str(SCRIPTS))
    import naa_system as NS
    units, counts, bundle = material(tmp_path)
    pos = [p for u in units for p in u.positions()]
    b = M.QWEN35
    binding = {**b.__dict__, 'g_id': b.g_id, 'decode': TABLE['writer']}
    caps = dict(max_physical_calls=len(pos) + 4, max_gpu_seconds=100, per_model_gpu_seconds=100, max_attempts_per_request=2,
                max_retries_total=4, max_model_loads_per_model=2, load_seconds=10, request_seconds=10,
                consecutive_failure_stop=3, smoke_calls=16, smoke_max_length_stops=16, teardown_seconds=1,
                input_cap=12000, backend_cap=16384)
    manifest = dict(caps=caps, positions=[dict(position=p, mode='dynamic', model_input_sha256=None, candidates=None) for p in pos],
                    counts=dict(logical_positions=len(pos)), model_order=['Qwen35'], bindings={'Qwen35': binding},
                    decode=TABLE, decode_by_kind=True)
    ledger = Ledger(tmp_path / 'ledger', manifest_sha256=digest(manifest))
    cls = backend_cls or NS.ScriptedWriterPlumbing
    factory = lambda label, **kw: cls(binding, decodes=declared_decodes(manifest), kinds=kind_decodes(manifest))
    approval = dict(models=['Qwen35'], max_physical_calls=physical_cap or caps['max_physical_calls'], max_gpu_seconds=100)
    real = VS.save_snapshot
    if tamper:
        def save(path, state):  # noqa: E306
            real(path, state)
            if tamper(path):
                d = json.loads(open(path).read()); d['entries'] = []
                open(path, 'w').write(json.dumps(d))
        VS.save_snapshot = save
    try:
        s = SR.run(manifest, approval, ledger, factory, units=units, bundle=bundle, out=tmp_path / 'out',
                   native=FakeNative(), result_kind='plumbing')
    finally:
        VS.save_snapshot = real
    out = tmp_path / 'out'
    rd = lambda n: [json.loads(x) for x in (out / n).read_text().splitlines()] if (out / n).exists() else []
    return s, ledger, units, counts, rd('episodes.private.jsonl'), rd('writers.private.jsonl')


def test_plan_counts_order_and_cell_identity(tmp_path):
    units, counts, _ = material(tmp_path)
    assert [u.policy for u in units] == ['state_bank', 'state_group', 'state_group']
    assert units[1].unit_id == 'state-regression:x' and 'original_adaptive' not in units[1].notes['arms']
    assert counts == dict(counts, new_terminals=13, control_calls=13, initial_writer_calls=1, update_writer_calls=4,
                          logical_positions=1 + 3 * 7 + 9)
    assert units[1].positions()[6] == SM.writer_position('w-state-regression:x-0')


def test_driver_shared_updates_and_every_arm_turn_from_reloaded_objects(tmp_path):
    s, ledger, units, counts, eps, writers = joint_run(tmp_path)
    assert s['status'] == 'FINISHED' and s['physical_calls'] == counts['logical_positions']
    assert [w['blueprint_id'] for w in writers][:2] == ['w-init', 'w-state-regression:x-0'] and len(writers) == 5
    snaps = {w['blueprint_id']: w['snapshot'] for w in writers}
    assert {w['transition'] for w in writers} == {'validated_delta'}
    reg = sorted((e for e in eps if e['unit_id'] == 'state-regression:x'), key=lambda e: (e['turn'], e['arm']))
    assert len(reg) == 9 and all(e['trace']['recovery']['executed_by'] == 'objects rebuilt from disk for this turn' for e in reg)
    for e in reg:
        expect = snaps['w-init'] if e['turn'] == 0 else snaps[f'w-state-regression:x-{e["turn"] - 1}']
        assert e['trace']['state']['snapshot_sha256'] == expect['snapshot_sha256']
        assert e['trace']['state']['rendered'] == SF.render_with_gaps(expect, count_tokens=FakeNative().count, budget=SO.VISIBLE_BUDGET)
        assert e['trace']['state']['rendered'] in e['trace']['decision']['control_messages'][0]['content']
        assert e['trace']['state']['rendered'] in e['reply_messages'][-1]['content']
    t2 = json.loads(next(e for e in reg if e['turn'] == 2)['trace']['state']['rendered'])
    assert {'state-regression:x:u0', 'state-regression:x:u1'} <= {s for x in t2['entries'] for s in x['source_ids']}
    w0 = next(w for w in writers if w['blueprint_id'] == 'w-state-regression:x-0')
    assert w0['wire']['decode']['max_new_tokens'] == 1536 and w0['wire']['input_ids']
    by_arm = {(e['arm'], e['turn']): e for e in reg}
    assert not any(by_arm[('state_only', k)]['trace']['memory_ids'] for k in range(3))
    assert all(by_arm[('state_fixed', k)]['trace']['memory_ids'] for k in range(3))
    live = [x for k in range(3) for x in by_arm[('state_fixed', k)]['trace']['memory_ids'] if x.startswith('state-regression:x:')]
    assert set(live) <= {'state-regression:x:u0', 'state-regression:x:state_fixed:a0'}   # A's legal live ids
    main = [e for e in eps if e['unit_id'] == 'state:main']
    orig = next(e for e in main if e['arm'] == 'original_adaptive')
    assert orig['trace']['state'] is None and orig['policy'] == 'base_self_select' and len(main) == 4
    kinds = {e['kind']: e['max_new_tokens'] for e in ledger.events if e['event'] == 'ATTEMPT_START'}
    assert kinds == dict(writer=1536, control=8, reply=384)
    res = [e for e in ledger.events if e['event'] == 'ATTEMPT_RESULT'][:16]
    assert {e['kind'] for e in res} == {'writer', 'control', 'reply'} and any(e['turn'] == 1 and e['kind'] == 'reply' for e in res)


class BrokenUpdate:
    """The update after turn 0 of the regression unit returns unusable output; everything else is the echo stand-in."""

    def __init__(self, spec, **kw):
        import naa_system as NS
        self.inner = NS.ScriptedWriterPlumbing(spec, **kw)
        self.load, self.close = self.inner.load, self.inner.close

    def generate(self, request, seconds):
        out = self.inner.generate(request, seconds)
        if request.get('kind') == 'writer' and 'I hate loud noise.' in request['messages'][1]['content'] \
                and 'cpu' in request['messages'][1]['content']:
            out['text'] = 'Sure! Here is the state.'
        return out


def test_writer_failure_is_uncovered_and_does_not_stop_other_tasks(tmp_path):
    s, ledger, units, counts, eps, writers = joint_run(tmp_path, backend_cls=BrokenUpdate)
    assert s['status'] == 'FINISHED' and len(eps) == 13
    bad = next(w for w in writers if w['blueprint_id'] == 'w-state-regression:x-0')
    assert bad['transition'] == 'model_parse_error' and bad['snapshot']['coverage_gaps'][-1]['source_ids'] == ['state-regression:x:u0']
    t1 = next(e for e in eps if e['unit_id'] == 'state-regression:x' and e['turn'] == 1)
    shown = json.loads(t1['trace']['state']['rendered'])
    assert shown['unknown_coverage'][-1]['reason'] == 'model_parse_error'
    assert all(x['status'] == 'unknown' for x in shown['entries'])             # old values no longer asserted


def test_next_turn_reads_the_disk_not_memory(tmp_path):
    s, ledger, *_ = joint_run(tmp_path, tamper=lambda p: p.name == 't1.json')
    assert s['status'] == 'STOPPED' and 'recovery integrity' in s['stop']['reason']


class AllWritersFail:
    """Every writer output is unusable text; control/reply are the plain stand-in (real admission rules)."""

    def __init__(self, spec, **kw):
        self.inner = PlumbingBackend(spec, **kw)
        self.load, self.close = self.inner.load, self.inner.close

    def generate(self, request, seconds):
        return self.inner.generate(request, seconds)


def test_every_writer_failing_still_completes_every_cell_with_visible_unknown_ranges(tmp_path):
    s, ledger, units, counts, eps, writers = joint_run(tmp_path, backend_cls=AllWritersFail)
    assert s['status'] == 'FINISHED' and len(eps) == counts['new_terminals']
    assert {w['transition'] for w in writers} == {'model_parse_error'}
    last = max((e for e in eps if e['unit_id'] == 'state-regression:x'), key=lambda e: e['turn'])
    shown = json.loads(last['trace']['state']['rendered'])
    assert len(shown['unknown_coverage']) == 3 and all(set(g) == {'reason', 'first_order', 'last_order', 'semantic_coverage', 'messages'}
                                                      for g in shown['unknown_coverage'])


def test_a_stopped_run_exports_unexecuted_writers_exactly_as_a_replays_them(tmp_path):
    """Hard stop after a few calls: B's exported snapshots for never-run writers equal A's replay."""
    import sys
    from test_need_aware_system import SCRIPTS
    sys.path.insert(0, str(SCRIPTS))
    import naa_system as NS
    from metacom_pm.need_aware.evaluation.state_joint_replay import replay
    units, counts, bundle = material(tmp_path)
    task_rows = [dict(unit_id=u.unit_id, owner=u.owner, bank_id='bank0', cutoff=u.cutoff_coordinate, user_turns=u.turns,
                      history_family='fam') for u in units if u.policy == SM.STATE_GROUP]
    bundle._winit, bundle._wupd, bundle.a_tasks = bundle.wi, bundle.wu, task_rows
    s, ledger, *_ , writers = joint_run(tmp_path / 'run', physical_cap=6)
    assert s['status'] == 'STOPPED' and 'physical call cap' in s['stop']['reason']
    done = {w['blueprint_id']: w for w in writers}
    missing = NS._unexecuted_writer_snapshots(bundle, done)
    assert missing and set(missing).isdisjoint(done)
    mat = tmp_path / 'mat' / 'runtime'
    (mat / 'histories').mkdir(parents=True)
    (mat / 'histories' / 'h.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in bundle.r.values()))
    (mat / 'banks.private.jsonl').write_text(json.dumps(dict(bundle.b, history_file='histories/h.jsonl')) + '\n')
    (mat / 'writer_initial.private.jsonl').write_text(''.join(json.dumps(w) + '\n' for w in bundle.wi))
    (mat / 'writer_updates.private.jsonl').write_text(''.join(json.dumps(w) + '\n' for w in bundle.wu))
    rows = {}
    for w in bundle.wi + bundle.wu:
        bid = w['request_blueprint_id']
        rows[bid] = done[bid] if bid in done else dict(status='not_executed', snapshot=missing[bid], messages=None)
    _, _, checks, _ = replay(tmp_path / 'mat', {t['unit_id']: t for t in task_rows}, rows,
                             messages_builder=SO.semantic_writer_messages, decoder=SO.bounded_decoder(FakeNative().count))
    assert {c['technical_state'] for c in checks} >= {'not_executed_budget'}


# ------------------------------------------------------------------ joint fixes 2026-11-30 (researcher on PR #40)
def test_malformed_model_json_is_always_an_ordinary_model_failure():
    a = rec(1, 'I prefer quiet mornings.')
    s0 = VS.empty_state(OWNER, 'f')
    good = entry(1, 1, 'quiet mornings')['entry']
    shapes = ['[]', '"x"', '{"operations": {}}', '{"operations": [1]}', '{"operations": ["upsert"]}',
              '{"operations": [{"op": 3}]}', '{"operations": [{"op": "upsert", "entry": "x"}]}',
              '{"operations": [{"op": "upsert", "entry": []}]}', '[' * 5000 + ']' * 5000,
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, subject='self'))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, subject=['self']))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, evidence='m1'))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, evidence=[1]))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, supersedes=[{'a': 1}]))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, kind=['goal']))])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, valid_until='soon'))])),
              json.dumps(dict(operations=[dict(op='retract', entry_id='T', subject='self', slot='s', evidence=[dict(source_order=1)])])),
              json.dumps(dict(operations=[dict(op='retract', entry_id=['T'], subject={'type': 'self', 'entity': 'self'}, slot='s',
                                               evidence=[dict(source_order=1)])])),
              json.dumps(dict(operations=[dict(op='archive', entry_id={'x': 1}, reason='r')])),
              json.dumps(dict(operations=[dict(op='upsert', entry=dict(good, entry_id={'nested': [[[1]]]}))]))]
    dec = SO.bounded_decoder(len)
    for raw in shapes:
        try:
            d = dec(raw, s0, 20, 'req', [a])
            VS.apply_delta(s0, d, {'r1': a})
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            assert SF.classify_failure(exc) in ('model_parse_error', 'model_operation_invalid'), raw[:60]
        else:
            raise AssertionError('accepted malformed output: ' + raw[:60])


def test_writer_input_carries_compact_gaps_and_one_currency_note():
    rs = [rec(i, f'message number {i}') for i in range(1, 40)]
    s, _ = step(VS.empty_state(OWNER, 'f'), [entry(1, 1)], rs[:1])
    for k in range(3):                                  # three failed chunks of 13 messages each
        s = SF.failure_snapshot(s, rs[13 * k:13 * k + 13], 60 + k, f'req{k}', 'model_parse_error')
    e = s['entries'][0]
    assert e['status'] == 'unknown' and e['unknown_reason'].count(SF.CURRENCY_NOTE.strip()) == 1
    payload = json.loads(SO.semantic_writer_messages(s, [rec(70, 'next')])[1]['content'])
    assert [set(g) for g in payload['unknown_coverage']] == [{'reason', 'first_order', 'last_order', 'semantic_coverage', 'messages'}] * 3
    assert 'r5' not in json.dumps(payload['unknown_coverage']) and payload['unknown_coverage'][0]['messages'] == 13
    assert len(s['coverage_gaps'][0]['source_ids']) == 13                            # audit detail kept in the snapshot


def test_launcher_always_seals_even_if_ledger_reading_and_smoke_statistics_fail(tmp_path):
    import sys
    from test_need_aware_system import SCRIPTS
    sys.path.insert(0, str(SCRIPTS))
    import b_conditional_launch as BL
    run = tmp_path / 'run'; (run / 'model').mkdir(parents=True); (run / 'export').mkdir()
    (run / 'model/LEDGER.001.jsonl').write_text('{"event": "SMOKE_PASSED"}\n{"event": "ATTEMPT_ST')   # half-written line
    (run / 'RAW_SEAL_MARKER.json').write_text('{"gpu_rc": 0, "export_rc": 0}')
    (run / 'export/EXPORT_SUMMARY.json').write_text('{"result_kind": "model", "run_id": "r1", "manifest_sha256": "m"}')
    assert [e['event'] for e in BL.ledger_events(run)] == ['SMOKE_PASSED']
    L = BL.Launcher.__new__(BL.Launcher)
    L.cfg = dict(sealed_protocol='naa-state-joint-sealed-v1', approval_out=str(tmp_path / 'AP.json'), manifest_dir='m',
                 manifest_sha256='c', bundle='b', bundle_sha256='bs', export_command='joint-state-export', executor_head='h',
                 manifest_file_sha256='mf', material_freeze_sha256='mat', evaluation_overlay_sha256='ov', policy_sha256='pol',
                 execution_code_sha='h', sealed_event=str(tmp_path / 'SEALED.json'))
    seen = []
    L.status = lambda state, **kw: seen.append(state)
    L.smoke_coverage = lambda run_root, m: (_ for _ in ()).throw(KeyError('broken smoke statistics'))

    class Job:
        n, returncode = 0, 0
        def poll(self):
            self.n += 1
            return None if self.n < 3 else 0

    assert L.watch_and_seal(Job(), run, {}, dict(prerun_receipts={}), 'ap', run / 'RAW_SEAL_MARKER.json', poll_seconds=0) == 0
    ev = json.loads((tmp_path / 'SEALED.json').read_text())
    assert ev['final'] is True and ev['run_id'] == 'r1' and ev['protocol'] == 'naa-state-joint-sealed-v1'
    assert any('smoke coverage not recorded' in n for n in ev['observer_notes']) and seen[-1] == 'sealed_handed_to_A'
