"""NAA v2.1 G1 mixed-supervision compile (researcher 12-03): only admitted candidates, exact sealed outputs, B normal inputs,
unchanged source labels, no length-stopped target, step composition = the trainer's own plan, G0/G1 single-adapter comparison,
dev inputs never fit / offline. Plumbing tests; no capability."""
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))

import resource_learning_run as RLR  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest  # noqa: E402
from metacom_pm.need_aware.memory import reader as R  # noqa: E402
from metacom_pm.need_aware.runtime import training as T  # noqa: E402

SYS = dict(role='system', content='You are a helpful assistant.')


def _out(eid, text, arm='H0', req=None, finish='stop'):
    return dict(example_id=eid, arm=arm, request_sha256=req or 'req:' + eid, output=text,
                output_sha256=hashlib.sha256(text.encode()).hexdigest(), finish_reason=finish)


def _world(n=3, *, admit=True, pair_view=None):
    views, normals, pos, neg, sealed = {}, {}, [], [], {}
    for i in range(n):
        vid = f'v{i}'
        msgs = [SYS, dict(role='user', content=f'records {i}'), dict(role='user', content=f'request {i}')]
        views[vid] = dict(view_id=vid, owner_id=f'o{i}', records=[dict(source_id=f'{vid}:e:0')])
        normals[vid] = dict(view_id=vid, R1_messages=msgs)
        ch = _out(f'{vid}|H2', f'good reply {i}', arm='H2')
        sealed[ch['request_sha256']] = dict(output=ch['output'], finish_reason='stop')
        c = dict(view_id=vid, group_id=vid, source_family=f'f{i}', source_category='MemCalib', split='fit', mode='natural',
                 student_R1_messages=msgs, student_R1_messages_sha256=digest(msgs), chosen=ch, rejected=None,
                 proposed_pair_mask=False, train_admitted=admit, human_judgement=dict(decision='accept') if admit else None)
        if vid == pair_view:
            bad = _out(f'{vid}|H0', f'bad reply {i}')
            sealed[bad['request_sha256']] = dict(output=bad['output'], finish_reason='stop')
            c.update(rejected=bad, proposed_pair_mask=True)
            neg.append(dict(view_id=vid, rejected=bad, train_admitted=admit, human_judgement=dict(decision='error') if admit else None))
        pos.append(c)
    return dict(positives=pos, negatives=neg, views=views, normals=normals, sealed=sealed)


def _aux(view='v0', u='C', label='Control', admit=True):
    return dict(view_id=view, source_family='f0', mode='atom_label', natural_target=False, rejected=[], pair_mask=False,
                original_atom=dict(atom_id='atom_001', u_star=u), original_row_sha256='x', chosen=label,
                messages=[dict(role='user', content='Assign the use level. Return only the label.')],
                train_admitted=admit, admission_basis='researcher: unchanged source labels' if admit else None)


def test_only_admitted_rows_enter_and_plan_only_counts_all():
    w = _world(3, admit=False)
    rows, held = RLR.compile_fit_v21(auxiliary=[_aux(admit=False)], support=[], **w)
    assert rows == [] and held == dict(natural_not_admitted=3, atom_label_not_admitted=1)
    rows, held = RLR.compile_fit_v21(auxiliary=[_aux(admit=False)], support=[], plan_only=True, **w)
    assert len(rows) == 4 and not held and all(r['provenance']['planning_only'] for r in rows)


def test_rows_pass_the_existing_fit_contract_and_use_the_normal_input():
    w = _world(3, pair_view='v1')
    rows, held = RLR.compile_fit_v21(auxiliary=[_aux()], support=[], **w)
    T.validate_fit_rows(rows)
    RLR.refuse_rstar(rows)
    nat = {r['provenance']['view_id']: r for r in rows if r['mode'] == 'natural'}
    assert nat['v0']['messages'] == w['normals']['v0']['R1_messages'] and nat['v0']['chosen'] == 'good reply 0'
    assert nat['v1']['pair_mask'] and nat['v1']['rejected'] == ['bad reply 1'] and not nat['v0']['pair_mask']
    assert {r['mode'] for r in rows} == {'natural', 'atom_label'} and held == {}


def test_target_must_be_the_exact_sealed_output_and_not_length_stopped():
    w = _world(1)
    w['sealed'][w['positives'][0]['chosen']['request_sha256']]['output'] = 'edited'
    with pytest.raises(T.ContractError, match='sealed output'):
        RLR.compile_fit_v21(auxiliary=[], support=[], **w)
    w = _world(1)
    w['sealed'][w['positives'][0]['chosen']['request_sha256']]['finish_reason'] = 'length'
    with pytest.raises(T.ContractError, match='length-stopped'):
        RLR.compile_fit_v21(auxiliary=[], support=[], **w)


def test_student_input_must_be_b_normal_input():
    w = _world(1)
    w['positives'][0]['student_R1_messages'] = w['positives'][0]['student_R1_messages'][:-1] + [
        dict(role='user', content='x\n\n' + R.GUIDANCE_HEADER)]
    with pytest.raises(T.ContractError, match='NORMAL_INPUTS'):
        RLR.compile_fit_v21(auxiliary=[], support=[], **w)


def test_negative_needs_its_own_admission_and_l2_needs_two_paired_sides():
    w = _world(2, pair_view='v0')
    w['negatives'][0]['train_admitted'] = False
    rows, held = RLR.compile_fit_v21(auxiliary=[], support=[], **w)
    assert not any(r['pair_mask'] for r in rows) and held == dict(pair_negative_not_admitted=1)
    w = _world(2, pair_view='v0')
    w2 = _world(2, pair_view='v1')
    w['positives'][1] = w2['positives'][1]; w['negatives'] += w2['negatives']; w['sealed'].update(w2['sealed'])
    for c in w['positives']:
        c['group_id'] = 'g'
    rows, _ = RLR.compile_fit_v21(auxiliary=[], support=[], **w)
    assert [r['source_type'] for r in rows] == ['L2', 'L2']
    T.validate_fit_rows(rows)


def test_atom_label_must_be_the_unchanged_source_label():
    with pytest.raises(T.ContractError, match='unchanged source label'):
        RLR.compile_fit_v21(auxiliary=[_aux(u='A', label='Control')], support=[], **_world(1))


def test_support_rows_capped_at_twenty_percent():
    sup = [dict(example_id=f's{i}', source_type='L3', split='fit', owner_id=f'so{i}', source_family=f'sf{i}',
                messages=[dict(role='user', content=f'hi {i}')], chosen=f'reply {i}', verification={}) for i in range(2)]
    with pytest.raises(T.ContractError, match='exceed'):
        RLR.compile_fit_v21(auxiliary=[], support=sup, **_world(3))
    rows, _ = RLR.compile_fit_v21(auxiliary=[], support=sup[:1], **_world(4))
    assert sum(r['mode'] == 'support' for r in rows) == 1 and rows[-1]['source_type'] == 'L3'


def test_composition_is_the_trainer_plan_and_shares_are_token_weighted():
    rows = [dict(example_id=f'n{i}', group_id=f'n{i}', mode='natural', pair_mask=False) for i in range(25)]
    rows += [dict(example_id=f'a{i}', group_id=f'a{i}', mode='atom_label', pair_mask=False) for i in range(100)]
    enc = {r['example_id']: dict(chosen=SimpleNamespace(target_tokens=200 if r['mode'] == 'natural' else 2, input_ids=[0] * 600),
                                 rejected=[]) for r in rows}
    cfg = dict(gradient_accumulation=16, seed=17, epochs=2, warmup_ratio=.05)
    plan, steps = RLR.fit_composition(rows, enc, cfg)
    assert plan['total_steps'] == len(steps) == 16 and plan['total_steps'] < T.SMOKE_STEPS
    assert sum(s['rows'] for s in steps) == 2 * 125
    for s in steps:
        assert abs(sum(s['sft_share_by_mode'].values()) - 1) < 1e-3
        if s['rows_by_mode'].get('natural'):
            assert s['sft_share_by_mode']['natural'] > s['rows_by_mode']['natural'] / s['rows']


def test_g0_g1_single_adapter_comparison():
    rec = dict(method='G1', scope='full', trainer=dict(complete=True, steps=16, tokens={}))
    c = RLR.adapted_comparison([rec], ('G1',))
    assert c['methods'] == ['G0', 'G1'] and c['G2'] == 'NOT_RUN'
    with pytest.raises(T.ContractError):
        RLR.adapted_comparison([dict(rec, scope='smoke')], ('G1',))
    with pytest.raises(T.ContractError):
        RLR.adapted_comparison([dict(rec, trainer=dict(complete=False, steps=10, tokens={}))], ('G1',))


def test_dev_messages_never_fit_or_offline():
    m = [SYS, dict(role='user', content='r'), dict(role='user', content='q')]
    t = dict(task_id='d1', split='Open-dev', messages_by_representation=dict(raw=m, meta=m))
    assert RLR.dev_messages(t) == {'dev:R0': m, 'dev:R1': m}
    with pytest.raises(T.ContractError):
        RLR.dev_messages(dict(t, split='fit'))
    bad = [SYS, dict(role='user', content='r\n\n' + R.RSTAR_HEADER), dict(role='user', content='q')]
    with pytest.raises(T.ContractError):
        RLR.dev_messages(dict(t, messages_by_representation=dict(raw=m, meta=bad)))
