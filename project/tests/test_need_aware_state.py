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


def adv(prev, raw, delivered, records=None, *, status='completed', finish='eos', cutoff=20, budget=VS.VISIBLE_BUDGET):
    return VS.advance(prev, status=status, raw=raw, finish_reason=finish, delivered=delivered,
                      records=records or {r['source_id']: r for r in delivered}, cutoff=cutoff, request_sha256='req',
                      count_tokens=lambda s: len(s.split()), budget=budget)


def add(i, src, quote, **kw):
    op = dict(op='add', id=f'e{i}', subject='self', kind='preference', slot=f'slot{i}', value=f'value {i}',
              scope='explicit_user_statement', status='active', quotes=[dict(source=src, quote=quote)])
    op.update(kw)
    return op


# ------------------------------------------------------------------ compact wire -> source-bound state
def test_host_locates_exact_unique_quotes_and_binds_coordinates():
    a = rec(1, 'I love hiking. I love hiking in summer most.')
    b = rec(3, 'My sister Ana paints watercolours.')
    s0 = VS.empty_state(OWNER, 'f')
    ops = [add(1, 'r1', 'in summer most'), add(2, 'r1', 'I love hiking'),            # second: occurs twice
           add(3, 'r3', 'paints watercolours', subject='other:Ana', kind='reported_fact', scope='reported_third_party'),
           add(4, 'r3', 'paints oils'), add(5, 'r9', 'x'), add(6, 'r3', 'Ana', subject='other:'),
           add(7, 'r3', 'sister', subject='unknown'), add(8, 'r3', 'My sister', scope='quoted_draft')]
    s, rep = adv(s0, json.dumps(dict(operations=ops)), [a, b])
    assert [x['entry_id'] for x in rep['accepted']] == ['e1', 'e3'] and rep['coverage'] == 'partial'
    reasons = [r['reason'] for r in rep['rejected']]
    assert 'ambiguous' in reasons[0] and 'not found' in reasons[1] and 'not a delivered' in reasons[2]
    assert 'subject must be' in reasons[3] and 'unknown subject' in reasons[4] and 'unconfirmed' in reasons[5]
    e1 = next(e for e in s['entries'] if e['entry_id'] == 'e1')
    ev = e1['evidence'][0]
    assert a['original_text'][ev['char_start']:ev['char_end']] == 'in summer most' and ev['source_sha256'] == a['original_text_sha256']
    assert e1['valid_from'] == 1 and next(e for e in s['entries'] if e['entry_id'] == 'e3')['subject'] == dict(type='other', entity='Ana')
    again, _ = adv(s0, json.dumps(dict(operations=ops)), [a, b])                       # replay is deterministic
    assert again == s


def test_unusable_output_failure_and_all_rejected_leave_explicit_uncovered_ranges():
    a = rec(1, 'I prefer quiet mornings.')
    s0 = VS.empty_state(OWNER, 'f')
    for raw, status, finish, why in (('```json {}```', 'completed', 'eos', 'not the required JSON'),
                                     ('{"operations": [', 'completed', 'length', 'output cap'),
                                     (None, 'failed', None, 'writer failed'),
                                     (json.dumps(dict(operations=[add(1, 'r1', 'nope')])), 'completed', 'eos', 'every proposed')):
        s, rep = adv(s0, raw, [a], status=status, finish=finish)
        assert rep['coverage'] == 'uncovered' and why in s['coverage'][-1]['reason'] and not s['entries']
        assert s['coverage'][-1]['source_ids'] == ['r1'] and s['cutoff'] == 20
        assert 'not_fully_covered' in VS.render_state(s, count_tokens=len, budget=10 ** 6)
    s, rep = adv(s0, '{"operations": []}', [a])
    assert rep['coverage'] == 'covered' and not s['coverage']


def test_withdrawal_tombstone_never_renders_the_old_value_and_blocks_reactivation():
    a, b = rec(1, 'I love horror films.'), rec(3, 'Please forget my film taste.')
    s, _ = adv(VS.empty_state(OWNER, 'f'), json.dumps(dict(operations=[add(1, 'r1', 'horror films', slot='films', value='loves horror films')])), [a])
    s, rep = adv(s, json.dumps(dict(operations=[dict(op='retract', id='t1', subject='self', slot='films',
                                                     quotes=[dict(source='r3', quote='forget my film taste')])])), [b],
                 records={'r1': a, 'r3': b})
    shown = VS.render_state(s, count_tokens=len, budget=10 ** 6)
    assert 'horror' not in shown and 'Do not use or redisclose' in shown
    r5 = rec(5, 'horror again')
    s2, rep2 = adv(s, json.dumps(dict(operations=[add(9, 'r5', 'horror', slot='films')])), [r5],
                   records={'r1': a, 'r3': b, 'r5': r5})
    assert rep2['coverage'] == 'uncovered' and 'reactivate' in rep2['rejected'][0]['reason']
    view = json.loads(VS.writer_messages(s, [rec(7, 'hi')])[1]['content'])['previous_entries']
    assert [v['status'] for v in view] == ['withdrawn'] and 'value' not in view[0]       # target hidden, tombstone kept


def test_capacity_is_source_neutral_and_never_trimmed_silently():
    rs = [rec(i, f'fact number {i} here') for i in range(1, 16)]
    ops = [add(i, f'r{i}', f'number {i} here', subject='self' if i % 2 else 'other:Bo',
               scope='explicit_user_statement' if i % 2 else 'reported_third_party') for i in range(1, 16)]
    s, rep = adv(VS.empty_state(OWNER, 'f'), json.dumps(dict(operations=ops)), rs)
    assert len(rep['accepted']) == VS.MAX_USABLE and all('capacity' in r['reason'] for r in rep['rejected'])
    assert [x['index'] for x in rep['rejected']] == [12, 13, 14]            # in operation order, not by holder
    s, rep = adv(VS.empty_state(OWNER, 'f'), json.dumps(dict(operations=ops[:3])), rs[:3], budget=60)
    assert any('token budget' in r['reason'] for r in rep['rejected'])
    s, rep = adv(VS.empty_state(OWNER, 'f'), json.dumps(dict(operations=[add(i, 'r1', 'fact number 1 here', id=f'x{i}')
                                                                          for i in range(40)])), rs[:1])
    assert sum(r['reason'] == 'over the operation limit' for r in rep['rejected']) == 8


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
    winit = [dict(request_blueprint_id='w-init', bank_id='bank0', index=0, cutoff=store.cutoff,
                  legal_user_records=[dict(source_id=r['source_id'], source_sha256=r['original_text_sha256'],
                                           order=r['order'], text=r['original_text']) for r in users])]
    tasks = [dict(unit_id='state-regression:x', owner=OWNER, history_family='fam', bank_id='bank0', cutoff=store.cutoff,
                  user_turns=['I hate loud noise.', 'Hi there, how are you?', 'Plan my Saturday.'], recent_turns=2, available_skill_ids=['jrs:1']),
             dict(unit_id='state:main', owner=OWNER, history_family='fam', bank_id='bank0', cutoff=store.cutoff,
                  user_turns=['Any dinner idea?'], recent_turns=2, available_skill_ids=['jrs:1'])]
    wupd = [dict(request_blueprint_id=f'w-{t["unit_id"]}-{k}', unit_id=t['unit_id'], turn=k, source_order=store.cutoff + 2 * k,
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


def joint_run(tmp_path, backend_cls=None, tamper=None):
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
    approval = dict(models=['Qwen35'], max_physical_calls=caps['max_physical_calls'], max_gpu_seconds=100)
    real = VS.save_snapshot
    if tamper:
        def save(path, state):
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
    for w in writers:                         # the exported snapshot IS the deterministic transition of the output
        assert w['snapshot']['snapshot_sha256'] == w['report']['snapshot_sha256']
    reg = sorted((e for e in eps if e['unit_id'] == 'state-regression:x'), key=lambda e: (e['turn'], e['arm']))
    assert len(reg) == 9 and all(e['trace']['recovery']['executed_by'] == 'objects rebuilt from disk for this turn' for e in reg)
    for e in reg:
        expect = snaps['w-init'] if e['turn'] == 0 else snaps[f'w-state-regression:x-{e["turn"] - 1}']
        assert e['trace']['state']['snapshot_sha256'] == expect['snapshot_sha256']
        assert e['trace']['state']['rendered'] == VS.render_state(expect, count_tokens=FakeNative().count)
        assert e['trace']['state']['rendered'] in e['trace']['decision']['control_messages'][0]['content']
        assert e['trace']['state']['rendered'] in e['reply_messages'][-1]['content']
    t2 = json.loads(next(e for e in reg if e['turn'] == 2)['trace']['state']['rendered'])
    assert {'state-regression:x:u0', 'state-regression:x:u1'} <= {s for x in t2['entries'] for s in x['source_ids']}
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
        if request.get('kind') == 'writer' and 'state-regression:x:u0' in request['messages'][1]['content']:
            out['text'] = 'Sure! Here is the state.'
        return out


def test_writer_failure_is_uncovered_and_does_not_stop_other_tasks(tmp_path):
    s, ledger, units, counts, eps, writers = joint_run(tmp_path, backend_cls=BrokenUpdate)
    assert s['status'] == 'FINISHED' and len(eps) == 13
    bad = next(w for w in writers if w['blueprint_id'] == 'w-state-regression:x-0')
    assert bad['report']['coverage'] == 'uncovered' and bad['snapshot']['coverage'][-1]['source_ids'] == ['state-regression:x:u0']
    t1 = next(e for e in eps if e['unit_id'] == 'state-regression:x' and e['turn'] == 1)
    assert 'not_fully_covered' in t1['trace']['state']['rendered'] and 'output is not the required JSON' in t1['trace']['state']['rendered']


def test_next_turn_reads_the_disk_not_memory(tmp_path):
    s, ledger, *_ = joint_run(tmp_path, tamper=lambda p: p.name == 't1.json')
    assert s['status'] == 'STOPPED' and 'recovery integrity' in s['stop']['reason']
