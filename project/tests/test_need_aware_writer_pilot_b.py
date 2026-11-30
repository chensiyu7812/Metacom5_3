"""Writer pilot (B, 2026-11-30, A's PR #42 scope): recorded-seed start of a bank, chain order in A's alphabet,
withdrawal plumbing, verifier helpers. CPU only; synthetic records, never model results."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

from metacom_pm.need_aware.agent import system_material as SM
from metacom_pm.need_aware.data import state_ops_v2 as S2
from metacom_pm.need_aware.data import valid_state as VS
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.data.state_failure import failure_snapshot

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware'
sys.path.insert(0, str(SCRIPTS))
import naa_system as NS  # noqa: E402
import state_v2_verify as V  # noqa: E402

OWNER, FAM = 'p-x', 'fam-x'
count = lambda s: len(s.split())


def rec(order, text):
    return dict(source_id=f'{FAM}:m{order}', owner_id=OWNER, speaker='user', order=order, original_text=text,
                original_text_sha256=text_hash(text))


RECS = {r['source_id']: r for r in (rec(1, 'I love horror films a lot.'), rec(3, 'Busy week at the office again.'))}


class Bundle:
    """The four accessors subset_plan / seed_origin use."""
    def __init__(self):
        self.plan = [SM.Unit(unit_id='bank|b1', family='P4', group='bank|b1', policy=SM.STATE_BANK, owner=OWNER,
                             store_ref='b1', turns=['bp0', 'bp1'], task_ids=['bank|b1'] * 2, available_skill_ids=[],
                             cutoff_coordinate=None),
                     SM.Unit(unit_id='g1', family='P4', group='g1', policy=SM.STATE_GROUP, owner=OWNER, store_ref='b1',
                             turns=['q0', 'q1', 'q2'], task_ids=['g1:0', 'g1:1', 'g1:2'], available_skill_ids=[],
                             cutoff_coordinate=10, notes=dict(arms=['state_adaptive', 'state_only'],
                                                              cells=dict(state_adaptive=['c0', 'c1', 'c2'], state_only=['d0', 'd1', 'd2']),
                                                              updates=['u0', 'u1', 'u2']))]

    def a_bank(self, ref):
        return dict(owner=OWNER, history_family=FAM)

    def a_writer_initial(self, ref):
        return [dict(request_blueprint_id='bp0', index=0, bank_id='b1', cutoff=2,
                     legal_user_records=[dict(source_id=f'{FAM}:m1')]),
                dict(request_blueprint_id='bp1', index=1, bank_id='b1', cutoff=4,
                     legal_user_records=[dict(source_id=f'{FAM}:m3')])]

    def a_records(self, ref):
        return dict(RECS)


def recorded_seed():
    """A whole-bank snapshot as a real old run leaves it after two FAILED chunks: no entries, two unknown ranges."""
    s = VS.empty_state(OWNER, FAM)
    s = failure_snapshot(s, [RECS[f'{FAM}:m1']], 2, 'req-a', 'model_parse_error')
    return failure_snapshot(s, [RECS[f'{FAM}:m3']], 4, 'req-b', 'model_operation_invalid')


def write_seed(tmp_path, state):
    f = tmp_path / 'seed.json'
    f.write_text(json.dumps(state))
    return dict(file='seed.json', file_sha256=hashlib.sha256(f.read_bytes()).hexdigest(), snapshot_sha256=state['snapshot_sha256'])


def selection(seed, **bank):
    return dict(protocol='naa-state-v2-diagnostic-selection-v2',
                units=[dict(unit_id='bank|b1', chunks=0, seed=seed, chain_id='pref', **bank),
                       dict(unit_id='g1', arms=['state_adaptive'], skip_updates=[2], chain_id='pref')])


def test_recorded_seed_starts_the_bank_without_calls_and_keeps_its_unknown_coverage(tmp_path):
    seed = recorded_seed()
    units = NS.subset_plan(Bundle(), selection(write_seed(tmp_path, seed)), base_dir=tmp_path)
    bank, group = units
    assert bank.turns == [] and bank.positions() == []
    assert bank.notes['seed_snapshot'] == seed and bank.notes['seed']['coverage_gaps'] == 2
    assert group.positions()[:3] == ['g1|state_adaptive|t0|control', 'g1|state_adaptive|t0|reply', 'u0|writer']
    text = S2.render(seed, count_tokens=count)                 # used as recorded: the gaps reach the Generator
    assert text.count('not processed') == 2 and '(no key items kept yet)' in text


@pytest.mark.parametrize('bad', ['file_hash', 'owner', 'partial', 'v1_protocol', 'chunks', 'reference_origin'])
def test_a_seed_that_is_not_a_recorded_whole_bank_snapshot_is_refused(tmp_path, bad):
    seed = recorded_seed()
    if bad == 'owner':
        seed = VS.empty_state('someone-else', FAM)
    if bad == 'partial':                                       # only the first chunk: not the bank's real end state
        seed = failure_snapshot(VS.empty_state(OWNER, FAM), [RECS[f'{FAM}:m1']], 2, 'req-a', 'model_parse_error')
    if bad == 'reference_origin':
        seed = {k: v for k, v in seed.items() if k != 'snapshot_sha256'} | dict(origin='cpu_reference')
        seed['snapshot_sha256'] = digest(seed)                  # a valid snapshot, but a CPU reference, never a start
    spec = write_seed(tmp_path, seed)
    sel = selection(spec)
    if bad == 'file_hash':
        spec['file_sha256'] = '0' * 64
    if bad == 'v1_protocol':
        sel['protocol'] = NS.SELECTION_PROTOCOL
    if bad == 'chunks':
        sel['units'][0]['chunks'] = 1
    with pytest.raises((SystemExit, ValueError)):
        NS.subset_plan(Bundle(), sel, base_dir=tmp_path)


def test_a_group_still_needs_its_complete_or_seeded_bank(tmp_path):
    sel = dict(protocol='naa-state-v2-diagnostic-selection-v2',
               units=[dict(unit_id='bank|b1', chunks=1), dict(unit_id='g1', arms=['state_adaptive'])])
    with pytest.raises(SystemExit, match='COMPLETE'):
        NS.subset_plan(Bundle(), sel, base_dir=tmp_path)


def test_seed_origin_must_be_the_snapshot_the_old_run_recorded_and_read(tmp_path):
    seed = recorded_seed()
    units = NS.subset_plan(Bundle(), selection(write_seed(tmp_path, seed)), base_dir=tmp_path)
    run = tmp_path / 'run' / 'model_out'
    run.mkdir(parents=True)
    rows = [dict(blueprint_id='bp0', phase='initial_history_construction', previous_sha256='e', snapshot={}, transition='model_parse_error'),
            dict(blueprint_id='bp1', phase='initial_history_construction', previous_sha256='x', snapshot=seed,
                 transition='model_operation_invalid'),
            dict(blueprint_id='u0', phase='post_reply_user_state_update', previous_sha256=seed['snapshot_sha256'], snapshot={},
                 transition='validated_delta')]
    (run / 'writers.private.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    out = NS.seed_origin(Bundle(), units, tmp_path / 'run')
    assert out[0]['origin_blueprint_id'] == 'bp1' and out[0]['read_by_origin_writers'] == [dict(index=2, blueprint_id='u0')]
    rows[1]['snapshot'] = VS.empty_state(OWNER, FAM)            # a different (constructed) state is refused
    (run / 'writers.private.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    with pytest.raises(SystemExit):
        NS.seed_origin(Bundle(), units, tmp_path / 'run')


def test_planned_sequence_is_written_in_the_chain_alphabet(tmp_path):
    units = NS.subset_plan(Bundle(), selection(write_seed(tmp_path, recorded_seed())), base_dir=tmp_path)
    seq = NS.planned_sequence(units, {'u0': 'W22', 'u1': 'W23'})
    assert seq == dict(pref=['C0', 'G0', 'W22', 'C1', 'G1', 'W23', 'C2', 'G2'])


def test_echo_retract_plumbing_hides_the_withdrawn_value_and_the_verifier_catches_reinsertion():
    m = [rec(1, 'I love horror films a lot.'), rec(3, 'Busy week at the office again.')]
    prev = VS.empty_state(OWNER, FAM)
    view = S2.writer_messages(prev, m[:1])[1]['content']
    raw = NS._echo_v2(view, retract=True)
    d, _ = S2.decode(raw, prev, 2, 'r1', m[:1], count_tokens=count)
    st = VS.apply_delta(prev, d, RECS)
    assert 'CPU plumbing value <m1>' in S2.render(st, count_tokens=count)
    raw2 = NS._echo_v2(S2.writer_messages(st, m[1:])[1]['content'], retract=True)
    assert json.loads(raw2)['ops'][0] == dict(op='retract', target='E1', src=[3])
    d2, _ = S2.decode(raw2, st, 4, 'r2', m[1:], count_tokens=count)
    st2 = VS.apply_delta(st, d2, RECS)
    text = S2.render(st2, count_tokens=count)
    assert 'CPU plumbing value <m1>' not in text and 'WITHDRAWN topic cpu-plumbing-1' in text
    assert V.withdrawn_values(st2) == ['CPU plumbing value <m1>']
    assert not [v for v in V.withdrawn_values(st2) if v in text]
    assert [v for v in V.withdrawn_values(st2) if v in text + '\n- CPU plumbing value <m1>']
    assert V.withdrawn_sources(st2) == {f'{FAM}:m1'}            # raw history may still hold it (reported limitation)


def test_outer_launcher_accepts_only_an_A_pilot_receipt_naming_this_package(tmp_path):
    import b_conditional_launch as BL
    cfg = dict(executor_head='h' * 40, manifest_file_sha256='f' * 64, manifest_sha256='c' * 64, bundle_sha256='b' * 64,
               selection_freeze_sha256='s' * 64, policy_sha256='p' * 64)
    L = object.__new__(BL.Launcher); L.cfg = cfg
    good = dict(protocol='naa-a-writer-pilot-receipt-v1', side='A', accepted=True, gpu_authorized=False,
                **{k: cfg[ck] for k, ck in BL.Launcher.PILOT_RECEIPT_KEYS})
    f = tmp_path / 'A_WRITER_PILOT_RECEIPT_FOR_B.json'
    f.write_text(json.dumps(good))
    a, bad = L.check_a_writer_pilot(f)
    assert bad == [] and a['ready']['A_receipt']['sha256'] == hashlib.sha256(f.read_bytes()).hexdigest()
    for k, v in (('gpu_authorized', True), ('accepted', False), ('execution_head', 'x' * 40), ('manifest_file_sha256', 'a9f19f12'),
                 ('protocol', 'naa-system-prerun-receipt-v1')):
        f.write_text(json.dumps(dict(good, **{k: v})))
        assert L.check_a_writer_pilot(f)[1], k
