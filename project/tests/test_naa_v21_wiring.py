"""NAA v2.1 thin wiring (B): R0/R1/R* rendering on the same pack, explicit v2.1 reader config, R* never in training,
strict G1/G2 comparison, ranking-signal probe statistics. Plumbing tests only; they show no capability."""
import hashlib
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))

from metacom_pm.need_aware.memory import reader as R  # noqa: E402
from metacom_pm.need_aware.memory.writer import MemoryUnit  # noqa: E402


def _u(i, text, *, user=True, reported_at=None, session=None):
    coords = (dict(source_session_id=session, source_rank=0, source_turn_index=i, original_turn_index=i, char_start=0, char_end=len(text))
              if session is not None else dict(message_index=i, char_start=0, char_end=len(text)))
    return MemoryUnit(unit_id=f'u{i}', owner_id='o', source_family='f', order=i, speaker='user' if user else 'assistant',
                      speaker_label='current user' if user else 'earlier supporter (identity not established)', situation='s',
                      is_current_user=user, speaker_role='current_user' if user else 'earlier_assistant_unestablished',
                      fact_subject='not_determined', preference_holder='not_determined', third_party_mention=False,
                      statement_kind='verbatim_statement', reported_at=reported_at, time_basis='message_order_only_no_wall_clock',
                      status='reported', constraint_candidates=(), original_text=text,
                      original_text_sha256=hashlib.sha256(text.encode()).hexdigest(), coordinates=coords)


FLAT = [_u(3, 'I adopted a beagle named Max.'), _u(7, 'Nice! Dogs need walks.', user=False)]
DATED = [_u(3, 'I moved to Leeds.', reported_at='2026-02-01', session='sessA'), _u(9, 'I moved back to York.', reported_at='2026-05-10', session='sessB')]


def test_r1_equals_r0_byte_for_byte_without_real_metadata():
    assert R.render(FLAT, 'meta') == R.render(FLAT, 'raw')
    assert R.metadata_coverage(FLAT) == dict(records=2, with_session=0, with_reported_date=0, distinct_sessions=0)


def test_r1_adds_only_real_session_alias_and_reported_date():
    t = R.render(DATED, 'meta')
    assert '[H1] (message 3; said by: current user; session S1; reported 2026-02-01) I moved to Leeds.' in t
    assert 'session S2; reported 2026-05-10' in t and 'sessA' not in t           # anonymous alias, no real id
    assert R.META_HEADER_NOTE in t and t.startswith(R.RAW_HEADER)
    assert R.render(DATED, 'raw') == '\n'.join([R.RAW_HEADER] + [R.record_line(f'H{k + 1}', u) for k, u in enumerate(DATED)])


def test_rstar_notes_cite_delivered_records_only_and_carry_no_answer():
    notes = [dict(units=['u9'], status='current', text='The latest stated home city is York (moved back).')]
    t = R.render(DATED, 'rstar', notes)
    assert t.startswith(R.render(DATED, 'meta')) and '- [H2] current: The latest stated home city is York' in t
    with pytest.raises(ValueError):
        R.render(DATED, 'rstar', [dict(units=['u99'], status='current', text='x')])
    with pytest.raises(ValueError):
        R.render(DATED, 'rstar', [dict(units=['u9'], status='current', text='The correct answer is option (b).')])
    with pytest.raises(ValueError):
        R.render(DATED, 'rstar', [dict(units=['u9'], status='settled', text='x')])


def test_trace_reports_view_version_coverage_and_diagnostic_flag():
    p = R.Packed(units=tuple(DATED), priority_ids=('u3', 'u9'), skipped_over_budget=(), tokens=10)
    assert 'view_version' not in R.trace(p, 'raw')
    tm = R.trace(p, 'meta'); assert tm['view_version'] == R.META_VERSION and tm['metadata_coverage']['with_reported_date'] == 2
    ts = R.trace(p, 'rstar', [dict(units=['u3'], status='historical', text='Leeds was an earlier home.')])
    assert ts['diagnostic_only'] is True and ts['rendered_sha256'] != tm['rendered_sha256']


def test_behavior_default_view_unchanged_and_rstar_needs_notes():
    from metacom_pm.need_aware.agent import behavior as B
    with pytest.raises(ValueError):
        B._views('rstar', None)
    with pytest.raises(ValueError):
        B._views('meta', [dict(units=['u3'], status='current', text='x')])
    B._views('raw', None); B._views('meta', None)


def test_common_pack_never_truncates_for_metadata():
    from metacom_pm.need_aware.agent import resource_learning as RL
    p = R.Packed(units=tuple(DATED), priority_ids=('u3', 'u9'), skipped_over_budget=(), tokens=0)
    count = lambda s: len(s.split())
    t = RL.view_tokens(p, count, ('raw', 'meta'))
    assert t['meta'] > t['raw']
    assert RL.common_pack_check(p, count, ('raw', 'meta'), budget=t['meta']) == t
    with pytest.raises(RL.NotEvaluable):
        RL.common_pack_check(p, count, ('raw', 'meta'), budget=t['meta'] - 1)    # N/A, never a dropped record


def test_v21_reader_config_equals_the_trainer_and_excludes_gclean():
    import resource_learning_run as RLR
    v1, v21 = RLR.reader_cfg('G2'), RLR.reader_cfg('G2', 'v21')
    assert {k: v for k, v in v21.items() if k != 'plan_config'} == v1 and v21['plan_config'].startswith('naa-v2.1:')
    assert v21['pair_weight'] == 0.1 and v21['margin'] == 0.5
    with pytest.raises(SystemExit):
        RLR.reader_cfg('Gclean', 'v21')


def test_rstar_rows_are_refused_for_training():
    import resource_learning_run as RLR
    ok = dict(example_id='a', messages=[dict(role='user', content=R.render(DATED, 'meta'))])
    RLR.refuse_rstar([ok])
    bad = dict(example_id='b', messages=[dict(role='user', content=R.render(DATED, 'rstar', [dict(units=['u3'], status='historical', text='Leeds earlier.')]))])
    with pytest.raises(Exception):
        RLR.refuse_rstar([ok, bad])


def test_probe_pair_stats_measures_margin_lengths_and_dilution():
    import resource_learning_run as RLR
    s = RLR.probe_pair_stats(-1.0, -1.2, [1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 9, 5, 6, 7, 8], 0.5)
    assert math.isclose(s['margin'], 0.2) and math.isclose(s['pair_term'], math.log1p(math.exp(0.3)))
    assert s['differing_tokens'] == 1 and s['differing_fraction'] == 0.125 and s['length_ratio'] == 1.0


def _rc(method, sha, **over):
    r = dict(method=method, scope='full', train_data_sha256='d', base_g_id='g', init_adapter_sha256='i', adapter_config_sha256='c',
             order_sha256='o', train_config_sha256='t', adapter=dict(adapter_sha256=sha),
             trainer=dict(steps=4, complete=True, realised=dict(lr=[1e-4] * 4), tokens=dict(rejected_forwards=10), cfg=dict(method=method, lr=1)))
    r.update(over); return r


def test_g1_g2_comparison_is_strict():
    from metacom_pm.need_aware.runtime import training as T
    assert T.validate_reader_comparison([_rc('G1', 'a'), _rc('G2', 'b')]) == dict(matched_steps=4)
    with pytest.raises(T.ContractError):
        T.validate_reader_comparison([_rc('G1', 'a'), _rc('G2', 'b', order_sha256='other')])
    g2 = _rc('G2', 'b'); g2['trainer'] = dict(g2['trainer'], tokens=dict(rejected_forwards=9))
    with pytest.raises(T.ContractError):
        T.validate_reader_comparison([_rc('G1', 'a'), g2])                       # negative-forward parity


def test_probe_admission_binds_kind_data_pairs():
    import resource_learning_run as RLR
    ap = dict(protocol=RLR.TRAIN_APPROVAL_PROTOCOL, authorized=True, kind=RLR.PROBE_KIND, executor_checkout_head='h', fit_sha256='f',
              approved_pairs=['a', 'b'], runtime_sha256='r', base_sha256='b', max_gpu_seconds=600, researcher='x', decision_evidence='y')
    assert all(RLR.probe_admission(ap, head='h', clean=True, fit_sha='f', pairs=['a', 'b'], runtime_sha='r', base_sha='b').values())
    assert not RLR.probe_admission(dict(ap, kind='reader'), head='h', clean=True, fit_sha='f', pairs=['a', 'b'], runtime_sha='r', base_sha='b')['kind']
    assert not RLR.probe_admission(ap, head='h', clean=True, fit_sha='f', pairs=['a'], runtime_sha='r', base_sha='b')['pairs']
