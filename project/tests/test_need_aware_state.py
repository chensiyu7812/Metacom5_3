"""State-aware candidate (2026-11-29 decision on fb7aee61): user-state layer, state arms, driver recovery.
CPU only. Scripted backends are stand-ins that keep the real worker's admission rule; nothing here is a model
result, and no scripted operation is evidence that the real generator writes good notes."""
import json

import pytest

from test_need_aware_system import SKILL, FakeNative, base_store, count, gen_recorder, system_fixture
from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.agent import system_material as SM
from metacom_pm.need_aware.agent import system_run as SR
from metacom_pm.need_aware.agent import user_state as US
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime import hf_worker as HW
from metacom_pm.need_aware.runtime import models as M
from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes
from metacom_pm.need_aware.runtime.ledger import Ledger


def fresh(store):
    return US.UserState(owner_id=store.owner_id, store_id=store.store_id)


def users(store):
    return US.user_units(store)


# ------------------------------------------------------------------ state operations
def test_operations_cite_delivered_user_messages_only(tmp_path):
    _, store = base_store(tmp_path)
    u = users(store)
    assert [x.order for x in u] == [1, 3, 5] and all(x.is_current_user for x in u)
    st = fresh(store)
    out = st.apply('ADD preference user m1: likes hiking in the Alps in summer\n'
                   'ADD preference user m2: an assistant line is never a source\n'
                   'ADD goal other m3: friend wants ramen\n'
                   'I think the user likes ramen\n'
                   'SUPERSEDE S9 m3', u, all_user_units=u, finish_reason='eos')
    assert [a['op'] for a in out['applied']] == ['ADD', 'ADD']
    assert [r['reason'] for r in out['rejected']] == ['cites_message_outside_delivered_user_messages',
                                                     'unparseable_line', 'unknown_or_inactive_note']
    assert st.notes[0]['sources'] == [u[0].unit_id] and st.notes[0]['source_hashes'] == [u[0].original_text_sha256]
    text, seen = st.render()
    assert "the user's own" in text and 'about another person, not the user' in text and seen['notes'] == ['S1', 'S2']


def test_withdrawal_removes_note_text_and_never_renders_it(tmp_path):
    _, store = base_store(tmp_path)
    u = users(store)
    st = fresh(store)
    st.apply('ADD preference user m3: favourite food is ramen with extra garlic', u[:2], all_user_units=u[:2],
             finish_reason='eos')
    st.apply('WITHDRAW S1 m5', u[2:], all_user_units=u, finish_reason='eos')
    note = st.notes[0]
    assert note['status'] == 'withdrawn' and note['text'] is None and note['text_sha256']      # tombstone only
    text, seen = st.render()
    assert 'ramen' not in text and 'garlic' not in text and 'message 3' in text and 'do not use it' in text
    assert seen['withdrawn_sources'] == [u[1].unit_id] and not seen['notes']
    # a later ADD resting on the withdrawn message is refused; the raw message itself is NOT deleted anywhere
    r = st.apply('ADD preference user m3: ramen again', u[:2], all_user_units=u, finish_reason='eos')
    assert r['rejected'][0]['reason'] == 'cites_withdrawn_message'
    assert any(x.unit_id == u[1].unit_id for x in store.units)
    # withdrawing a MESSAGE tombstones every note that cites it
    st2 = fresh(store)
    st2.apply('ADD preference user m1: hikes in the Alps', u, all_user_units=u, finish_reason='eos')
    st2.apply('WITHDRAW m1 m5', u[2:], all_user_units=u, finish_reason='eos')
    assert st2.notes[0]['status'] == 'withdrawn' and 'Alps' not in st2.render()[0]


def test_supersede_records_the_change_and_truncated_last_line_is_not_trusted(tmp_path):
    _, store = base_store(tmp_path)
    u = users(store)
    st = fresh(store)
    st.apply('ADD preference user m1: loves hiking', u[:1], all_user_units=u[:1], finish_reason='eos')
    st.apply('SUPERSEDE S1 m5\nADD preference user m5: busy, little time for hikes\nADD goal user m5: finish the',
             u[2:], all_user_units=u, finish_reason='length')
    assert st.notes[0]['status'] == 'superseded' and st.notes[0]['closed_at'] == 5
    assert st.log[-1]['rejected'] == [dict(line='ADD goal user m5: finish the', reason='truncated_at_output_cap')]
    text = st.render()[0]
    assert 'no longer holds since message 5' in text and 'busy, little time' in text
    # a wholly unparseable producer output keeps the range explicitly unknown
    st.apply('Sure! Here are the notes.', u, all_user_units=u, finish_reason='eos')
    assert st.coverage[-1]['status'] == 'unparsed' and 'unknown here' in st.render()[0]


def test_render_bound_and_deterministic_chunks(tmp_path):
    _, store = base_store(tmp_path)
    u = users(store)
    st = fresh(store)
    for i in range(US.MAX_ACTIVE + 2):
        st.apply(f'ADD preference {"other" if i % 3 else "user"} m1: note number {i} ' + 'word ' * 20, u,
                 all_user_units=u, finish_reason='eos')
    assert len(st.active()) == US.MAX_ACTIVE and st.log[-1]['rejected'][0]['reason'] == 'state_full'
    text, seen = st.render(max_chars=1500)
    assert len(text) <= 1500 and seen['omitted'] and 'omitted here for length' in text
    assert US.chunk_units(u, 60) == US.chunk_units(u, 60) and sum(map(len, US.chunk_units(u, 60))) == 3
    assert all(len(c) == 1 for c in US.chunk_units(u, 10))          # a long message is its own chunk, never cut


def test_snapshot_hash_and_history_binding(tmp_path):
    task, store = base_store(tmp_path)
    st = fresh(store)
    sha, _ = US.save(st, tmp_path / 's0.json')
    assert US.load(tmp_path / 's0.json', store_id=store.store_id).sha256() == sha
    with pytest.raises(ValueError, match='already exists'):
        US.save(st, tmp_path / 's0.json')
    d = json.loads((tmp_path / 's0.json').read_text()); d['notes'] = [dict(id='S1')]
    (tmp_path / 'bad.json').write_text(json.dumps(d))
    with pytest.raises(ValueError, match='hash mismatch'):
        US.load(tmp_path / 'bad.json')
    h = C.History(task.persona_group, path=tmp_path / 'h.jsonl', base=store)
    h.add('user', 'hi'); h.add('assistant', 'hello')
    with pytest.raises(ValueError, match='not bound to this history'):
        US.load(tmp_path / 's0.json', store_id=store.store_id, history=h)


# ------------------------------------------------------------------ state arms
def scripted_state(store, text='ADD constraint user m1: afraid of heights'):
    st = fresh(store)
    st.apply(text, users(store), all_user_units=users(store), finish_reason='eos')
    return st


def test_state_arms_share_the_block_and_differ_only_in_reading(tmp_path):
    task, store = base_store(tmp_path)
    seen, reads = {}, {}
    for pol in ('state_only', 'state_fixed_MS', 'state_fixed_MS_RS', 'state_adaptive'):
        cap, ctrl = [], []
        mem = C.Memory(count, C.B1_BUDGET)
        n = [0]
        orig = mem.read
        mem.read = lambda s, q, orig=orig: (n.__setitem__(0, n[0] + 1), orig(s, q))[1]
        ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder(cap), mem,
                              skills=C.SupportSkills([SKILL]), available_skill_ids=['jrs:1'], policy=pol,
                              control=lambda m: (ctrl.append(m), dict(text='STOP'))[1], state=scripted_state(store))
        r = ag.step('Suggest a weekend hobby for me.')
        seen[pol] = cap[0][-1]['content']
        reads[pol] = (n[0], r['trace']['skill_id'], len(ctrl))
        if pol == 'state_adaptive':
            assert 'afraid of heights' in ctrl[0][0]['content'] and C.STATE_CONTROL_NOTE in ctrl[0][0]['content']
            assert r['trace']['decision']['control_version'] == C.STATE_CONTROL_VERSION
    block = scripted_state(store).render()[0]
    assert all(v.startswith(block) for v in seen.values())
    assert reads == {'state_only': (0, None, 0), 'state_fixed_MS': (1, None, 0), 'state_fixed_MS_RS': (1, 'jrs:1', 0),
                     'state_adaptive': (0, None, 1)}
    # the original selector never sees a state; a state arm cannot run without one
    with pytest.raises(ValueError, match='exactly the state arms'):
        C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder([]), C.Memory(count, C.B1_BUDGET),
                         policy='base_self_select', state=scripted_state(store))
    with pytest.raises(ValueError, match='exactly the state arms'):
        C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder([]), C.Memory(count, C.B1_BUDGET),
                         policy='state_only')


# ------------------------------------------------------------------ driver: real admission, write-back, recovery
class Scripted(PlumbingBackend):
    """Plumbing with the real worker's decode admission; answers state calls with operations derived from the
    delivered message references (generic, not task-specific) and control calls with MS."""

    def generate(self, request, seconds):
        out = super().generate(request, seconds)
        msgs = request['messages']
        if msgs[0]['content'] == US.UPDATE_SYSTEM:
            refs = [ln.split(']')[0][2:] for ln in msgs[1]['content'].splitlines() if ln.startswith('[m')]
            ops = []
            for r in refs:
                line = next(ln for ln in msgs[1]['content'].splitlines() if ln.startswith(f'[m{r}]'))
                if 'forget' in line.lower():
                    ops.append(f'WITHDRAW m{int(r) - 2} m{r}')
                else:
                    ops.append(f'ADD preference user m{r}: said at {r}')
            out['text'] = '\n'.join(ops) or 'NONE'
        elif request['decode']['max_new_tokens'] == 4:
            out['text'] = 'MS'
        return out


def state_run(tmp_path, turns, *, tamper=None, decodes=True):
    manifest, unit, bundle = system_fixture(tmp_path, policy='fixed_MS', turns=turns)
    store = bundle.store('s')
    units, counts = SM.build_state_plan([unit], {'s': store}, chunk_chars=60)
    pos = [p for u in units for p in u.positions()]
    manifest = dict(manifest, positions=[dict(position=p, mode='dynamic', model_input_sha256=None, candidates=None)
                                         for p in pos], counts=dict(logical_positions=len(pos)))
    manifest['caps'] = dict(manifest['caps'], max_physical_calls=len(pos) + 2)
    manifest['bindings'] = {'Qwen35': dict(manifest['bindings']['Qwen35'], decode=manifest['decode']['reply'])}
    ledger = Ledger(tmp_path / 'ledger', manifest_sha256=digest(manifest))
    factory = lambda label, **kw: Scripted(manifest['bindings'][label],
                                           decodes=declared_decodes(manifest) if decodes else ())
    approval = dict(models=['Qwen35'], max_physical_calls=len(pos) + 2, max_gpu_seconds=100)
    if tamper:
        real = US.save

        def save(st, path):
            r = real(st, path)
            if tamper(path):
                d = json.loads(open(path).read()); d['notes'] = []
                open(path, 'w').write(json.dumps(d))
            return r
        US.save = save
    try:
        s = SR.run(manifest, approval, ledger, factory, units=units, bundle=bundle, out=tmp_path / 'out',
                   native=FakeNative(), result_kind='plumbing')
    finally:
        if tamper:
            US.save = real
    eps = [json.loads(x) for x in (tmp_path / 'out/episodes.private.jsonl').read_text().splitlines()] \
        if (tmp_path / 'out/episodes.private.jsonl').exists() else []
    return s, ledger, units, counts, eps


def test_plan_puts_one_shared_init_before_first_use(tmp_path):
    manifest, unit, bundle = system_fixture(tmp_path, turns=('a', 'b', 'c'))
    unit.family = 'P4'; unit.group = 'p4-new-record'
    units, counts = SM.build_state_plan([unit], {'s': bundle.store('s')},
                                        chunk_chars=60)
    assert units[0].policy == SM.STATE_INIT and [u.policy for u in units[1:]] and len(units) == 4
    assert counts == dict(counts, init_units=1, terminals=9, control_calls=3, live_state_updates=6)
    assert units[0].positions() == [f'{units[0].unit_id}|t{k}|state' for k in range(len(units[0].turns))]
    ad = next(u for u in units if u.policy == 'state_adaptive')
    assert ad.positions() == [f'{ad.unit_id}|t0|control', f'{ad.unit_id}|t0|reply', f'{ad.unit_id}|t0|state',
                              f'{ad.unit_id}|t1|control', f'{ad.unit_id}|t1|reply', f'{ad.unit_id}|t1|state',
                              f'{ad.unit_id}|t2|control', f'{ad.unit_id}|t2|reply']
    assert ad.notes['joint2_pair'] == 'base_self_select'
    with pytest.raises(ValueError, match='subset'):
        SM.build_state_plan([unit], {'s': bundle.store('s')}, pm_tasks={'x'})


def test_driver_writes_back_updates_state_and_runs_next_turn_from_reloaded_objects(tmp_path):
    s, ledger, units, counts, eps = state_run(tmp_path, ('I hate loud noise.', 'Hi', 'Plan my Saturday.'))
    assert s['status'] == 'FINISHED' and s['physical_calls'] == counts['logical_positions'] and s['loads'] == {'Qwen35': 1}
    init = [e for e in ledger.events if e['event'] == 'STATE_INIT_DONE']
    assert len(init) == 1 and init[0]['chunks'] == len(units[0].turns) and init[0]['active_notes'] == 3
    for pol in SM.STATE_ARMS['J06']:                    # the fixture unit is a J06 task
        rows = sorted((e for e in eps if e['policy'] == pol), key=lambda e: e['turn'])
        assert [e['turn'] for e in rows] == [0, 1, 2]
        t0, t1, t2 = (e['trace'] for e in rows)
        # every turn is executed by objects rebuilt from disk, bound to the snapshot the previous turn wrote
        assert all(t['recovery']['executed_by'] == 'objects rebuilt from disk for this turn' for t in (t0, t1, t2))
        assert t1['recovery']['state_sha256'] == t0['state_update']['state_sha256'] == t1['state']['state_sha256']
        assert t2['recovery']['history_turns'] == 4 and t2['recovery']['state_live_turns'] == 4
        assert t0['state_update']['status'] == 'parsed' and t2['state_update'] is None      # last turn: nothing reads it
        # the user turn written back at turn 0 is in the state that turn 2 reads (outside the 2-message window)
        live0 = f"{unit_owner(eps)}:live:0"
        assert live0 in t2['state']['sources']
        ev = [x['event'] for x in t1['events']]
        assert ev.index('state_read') < ev.index('reply_emitted') < ev.index('state_updated') < ev.index('followup_ready')
    kinds = [e['kind'] for e in ledger.events if e['event'] == 'ATTEMPT_RESULT']
    assert kinds.count('state') == counts['init_state_calls'] + counts['live_state_updates'] and 'control' in kinds


def unit_owner(eps):
    return eps[0]['owner']


def test_recovery_reads_the_disk_not_memory(tmp_path):
    s, ledger, *_ = state_run(tmp_path, ('I hate loud noise.', 'Hi'), tamper=lambda p: p.name == 'turn-0.json')
    assert s['status'] == 'STOPPED' and 'recovery integrity' in s['stop']['reason']


def test_state_plan_passes_the_real_worker_admission_and_fails_without_declared_decodes(tmp_path):
    s, ledger, *_ = state_run(tmp_path / 'ok', ('a', 'b'))
    assert s['status'] == 'FINISHED'
    s, ledger, *_ = state_run(tmp_path / 'no', ('a', 'b'), decodes=False)
    assert s['status'] == 'STOPPED' and any(e['event'] == 'ATTEMPT_FAILED' and 'decode differs' in e['error']
                                            for e in ledger.events)
    # the decodes the state plan uses are exactly the two already-verified ones: reply (state + reply) and control
    b = M.QWEN35
    reply, control = b.decode(384), b.decode(8)
    assert HW.decode_admitted(reply, reply, ()) and HW.decode_admitted(control, reply, [control, reply])


def test_withdrawal_in_a_live_turn_reaches_the_next_turn_without_its_content(tmp_path):
    s, ledger, units, counts, eps = state_run(tmp_path, ('I adore spicy food.', 'Please forget what I said about food.',
                                                         'Dinner ideas?'))
    assert s['status'] == 'FINISHED'
    t2 = next(e for e in eps if e['policy'] == 'state_only' and e['turn'] == 2)['trace']
    owner = eps[0]['owner']
    assert f'{owner}:live:0' in t2['state']['withdrawn_sources'] and f'{owner}:live:0' not in t2['state']['sources']
