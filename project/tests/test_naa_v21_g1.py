"""NAA v2.1 G1 mixed-supervision compile (researcher 12-03): only admitted candidates, exact sealed outputs, B normal inputs,
unchanged source labels, no length-stopped target, step composition = the trainer's own plan, G0/G1 single-adapter comparison,
dev inputs never fit / offline. Plumbing tests; no capability."""
import hashlib
import json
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


# ---- researcher 12-04: verify A's own mixed fit (aux + human-admitted natural / minimal revision), DEV44 adapter, T1 budget
R1 = [SYS, dict(role='user', content='Records.\n[H1] (message 0) The user likes tea.'), dict(role='user', content='Plan a drink.')]
TX = RLR.textsha


def _vworld():
    views = {'v0': dict(view_id='v0', owner_id='o0', source_family='f0', records=[dict(source_id='v0:e:0')])}
    normals = {'v0': dict(view_id='v0', R1_messages=R1, R1_messages_sha256=digest(R1))}
    return views, normals


def _aux_row(mode='restored_source_atom', chosen='Control', u='C', text='The user likes tea.', suffix=None):
    head = RLR.AUX_TASK_HEADER[mode]
    tail = suffix or (f'{head} assign one use level. Return only the label.\nAtomic memory statement:\n{text}'
                      if mode != 'state_behavior_qa' else f'{head} answer with five fields.')
    return dict(example_id='a1', group_id='a1', owner_id='o0', source_family='f0', split='fit', mode=mode, natural_target=False,
                source_ids=['v0:e:0'], source_type='L1', rejected=[], pair_mask=False, chosen=chosen,
                messages=R1[:-1] + [dict(role='user', content=R1[-1]['content'] + '\n\n' + tail)],
                provenance=dict(view_id='v0', normal_messages_sha256=digest(R1), original_atom=dict(u_star=u, text=text)),
                verification=dict(accepted=True, human_judgement=False))


def _nat_world(chosen='A good plan.', finish='stop', arm='guide:H2', revision=None, decision='accept', neg=None):
    views, normals = _vworld()
    sealed = {'v0': [dict(arm=arm, output=revision['original_output'] if revision else chosen, finish=finish, request_sha256='q',
                          output_sha256=TX(revision['original_output'] if revision else chosen))]}
    if neg:
        sealed['v0'].append(dict(arm='guide:H0', output=neg, output_sha256=TX(neg), finish='stop', request_sha256='q0'))
    rid = 'R01' if revision else 'N01'
    packet = [dict(review_id=rid, view_id='v0', normal_messages_sha256=digest(R1), chosen=dict(output_sha256=TX(chosen)))]
    dec = dict(review_id=rid, view_id='v0', messages_sha256=digest(R1), output_sha256=TX(chosen), positive=decision,
               negative='accept' if neg else 'not_applicable', negative_output_sha256=TX(neg) if neg else None, notes='checked')
    export = dict(schema=RLR.HUMAN_REVIEW_SCHEMA, packet_sha256=RLR.mixed_packet_digest(packet), decisions=[dec])
    row = dict(example_id='mixed-natural-' + rid, group_id='mixed-natural-v0', owner_id='o0', source_family='f0', split='fit',
               mode='natural', natural_target=True, source_ids=['v0:e:0'], source_type='L1', messages=R1, chosen=chosen,
               rejected=[neg] if neg else [], pair_mask=bool(neg),
               target_origin='minimal_revision' if revision else 'original',
               verification=dict(accepted=True, human_judgement=True, reviewer='reviewer', reviewed_at='t'),
               provenance=dict(view_id='v0', review_id=rid, human_export_sha256='EXP', output_sha256=TX(chosen),
                               original_output_sha256=revision['original_output_sha256'] if revision else None,
                               counts_as_original_model_success=not revision))
    kw = dict(views=views, normals=normals, sealed=sealed, revisions={rid: revision} if revision else {},
              reviews={'EXP': export}, packets={export['packet_sha256']: packet})
    return row, kw


def test_auxiliary_rows_are_r1_plus_task_with_unchanged_labels():
    views, normals = _vworld()
    kw = dict(views=views, normals=normals, sealed={}, revisions={}, reviews={}, packets={})
    qa = _aux_row('state_behavior_qa', chosen=json.dumps(dict(state='s', applicability='a', next_action='n', uncertainty='u',
                                                                evidence=['H1', 'Current request'])))
    assert RLR.verify_fit_v21([_aux_row(), qa], **kw) == {'auxiliary|restored_source_atom': 1, 'auxiliary|state_behavior_qa': 1}
    for bad, msg in ((_aux_row(chosen='Ignore'), 'unchanged source label'),
                     (_aux_row(suffix='Answer: Control'), 'auxiliary task'),
                     (dict(_aux_row(), owner_id='f0x'), 'owner_id'),
                     (_aux_row('state_behavior_qa', chosen=json.dumps(dict(state='s', applicability='a', next_action='n',
                                                                            uncertainty='u', evidence=['H9']))), 'visible')):
        with pytest.raises(T.ContractError, match=msg):
            RLR.verify_fit_v21([bad], **kw)


def test_natural_original_needs_human_acceptance_and_exact_unstopped_sealed_output():
    row, kw = _nat_world()
    assert RLR.verify_fit_v21([row], **kw) == {'natural|admission_human': 1, 'natural|original': 1, 'natural|original_guide:H2': 1}
    row, kw = _nat_world(finish='length')
    with pytest.raises(T.ContractError, match='not length-stopped'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world(decision='pending')
    with pytest.raises(T.ContractError, match='acceptance does not bind'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world()
    row['owner_id'] = 'f0'          # A's admit owner=source_family differs from the view owner (implicit views)
    with pytest.raises(T.ContractError, match='owner_id'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world()
    row['verification']['human_judgement'] = False
    with pytest.raises(T.ContractError, match='recorded admission'):
        RLR.verify_fit_v21([row], **kw)


def test_minimal_revision_keeps_its_identity_and_reproduces_from_the_sealed_original():
    orig = 'Try green tea. Then rest. Also the'
    rev = dict(review_id='R01', view_id='v0', original_output=orig, original_output_sha256=TX(orig),
               edits=[dict(old=' Also the', new='', start_in_intermediate=orig.index(' Also the'))],
               chosen=dict(output='Try green tea. Then rest.'))
    assert RLR.apply_revision(orig, rev['edits']) == 'Try green tea. Then rest.'
    row, kw = _nat_world(chosen='Try green tea. Then rest.', finish='length', revision=rev)
    facts = RLR.verify_fit_v21([row], **kw)
    assert facts['natural|minimal_revision'] == 1 and facts['natural|revised_original_guide:H2_length'] == 1
    row['provenance']['counts_as_original_model_success'] = True
    with pytest.raises(T.ContractError, match='own identity'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world(chosen='Try green tea.', revision=dict(rev, chosen=dict(output='Try green tea.')))
    with pytest.raises(T.ContractError, match='minimal edit'):
        RLR.verify_fit_v21([row], **kw)
    with pytest.raises(T.ContractError, match='unique span'):
        RLR.apply_revision('a a', [dict(old='a', new='b', start_in_intermediate=0)])


def test_admitted_negative_is_the_views_sealed_h0_output_and_one_target_per_view():
    row, kw = _nat_world(neg='Coffee is best.')
    assert RLR.verify_fit_v21([row], **kw)['natural|admitted_negative'] == 1
    kw['reviews']['EXP']['decisions'][0]['negative'] = 'pending'
    with pytest.raises(T.ContractError, match='negative'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world()
    with pytest.raises(T.ContractError, match='one natural target per view'):
        RLR.verify_fit_v21([row, dict(row, example_id='dup')], **kw)


def test_dev_runtime44_rows_map_to_the_dev_interface_and_never_carry_references():
    m = [SYS, dict(role='user', content='r'), dict(role='user', content='q')]
    row = dict(view_id='d1', split='complex-natural-dev', owner_id='o', source_family='f', group_id='g', source_category='implicit',
               R0_messages=m, R1_messages=m, provenance={})
    t = RLR.dev_task(row)
    assert t['task_id'] == 'd1' and RLR.dev_messages(t) == {'dev:R0': m, 'dev:R1': m}
    with pytest.raises(T.ContractError, match='references'):
        RLR.dev_task(dict(row, reference='gold text'))


def test_t1_budget_reproduces_the_joint_request_rule():
    rec = dict(load_s=26.0, peak_reserved_bytes=24.86 * 2 ** 30, trainer=dict(smoke=dict(throughput=dict(max_seq_tokens=8330))))
    steps = [dict(step_tokens=181068, seconds=285.4)] + [dict(step_tokens=1587.3 * 100, seconds=100.)] * 19
    b = RLR.t1_budget(86364, 264, rec, steps, 1200)
    assert (b['expected_s'], b['upper_s'], b['worst_s'], b['covered']) == (262, 689, 1161, True)
    assert not RLR.t1_budget(192278, 270, rec, steps, 1200)['covered']


def test_support_rows_are_unchanged_reused_l3_rows_bound_by_the_reuse_review():
    src = dict(example_id='esc-1', group_id='esc', owner_id='esc', source_family='esc', split='fit', source_type='L3',
               messages=[dict(role='user', content='hi')], chosen='I hear you.', rejected=[], pair_mask=False, source_ids=['esc:t0'],
               provenance=dict(dialogue_id='esc'), verification=dict(accepted=True))
    row = dict(src, mode='support', natural_target=True, source_category='ESConv',
               provenance=dict(src['provenance'], reused_source_row_sha256=digest(src), reuse_review_sha256='r'))
    rev = dict(example_id='esc-1', source_row_sha256=digest(src), target_sha256=TX(src['chosen']), messages_sha256=digest(src['messages']),
               admission_basis='researcher-authorized existing support protection reuse')
    row2, kw = _nat_world()
    kw.update(supports={'esc-1': src}, support_reviews={'esc-1': rev})
    rows = [row2, row] + [dict(_aux_row(), example_id=f'a{i}') for i in range(3)]
    assert RLR.verify_fit_v21(rows, **kw)['support|reused_L3'] == 1
    with pytest.raises(T.ContractError, match='differs from its reused source'):
        RLR.verify_fit_v21([row2, dict(row, chosen='Edited.')] + rows[2:], **kw)
    with pytest.raises(T.ContractError, match='exceed'):
        RLR.verify_fit_v21([row2, row], **kw)


# ---- researcher 12-04 (length 1024): recovery identity, prefix relation, AI admission
def test_recovery_changes_only_max_new_tokens_and_selects_each_length_stop_once():
    d = dict(do_sample=False, max_new_tokens=384, seed=0)
    assert RLR.recovery_decode(d) == dict(d, max_new_tokens=1024)
    with pytest.raises(T.ContractError):
        RLR.recovery_decode(dict(d, max_new_tokens=1024))
    reqs = [dict(logical_id='v|guide:H0|Qwen35', request_sha256='a'), dict(logical_id='v|guide:H2|Qwen35', request_sha256='b')]
    preds = [dict(logical_id='v|guide:H0|Qwen35', request_sha256='a', status='completed', finish_reason='length', output='x'),
             dict(logical_id='v|guide:H2|Qwen35', request_sha256='b', status='completed', finish_reason='eos', output='y')]
    assert [r['request_sha256'] for r, _ in RLR.length_stopped_qwen(reqs, preds)] == ['a']
    with pytest.raises(T.ContractError):
        RLR.length_stopped_qwen(reqs, [dict(preds[0], request_sha256='z')])


def test_prefix_relation_is_observed_not_assumed():
    assert RLR.prefix_relation('abc', 'abcdef')['new_extends_old']
    r = RLR.prefix_relation('abc', 'abX def')
    assert not r['new_extends_old'] and r['common_prefix_chars'] == 2


def _ai(kw, row, **dec):
    ex = kw['reviews'].pop('EXP')
    ex = dict(ex, schema=RLR.AI_REVIEW_SCHEMA, reviewer_kind='AI', decisions=[{**ex['decisions'][0], 'source_basis': ['v0:e:0'], **dec}])
    kw['reviews']['AIX'] = ex
    row['verification'] = dict(accepted=True, admission='ai', human_judgement=False, reviewer='A (Codex) AI review', reviewed_at='t')
    row['provenance'].pop('human_export_sha256'); row['provenance']['ai_review_export_sha256'] = 'AIX'
    return row, kw


def test_ai_admission_is_declared_and_never_poses_as_human():
    row, kw = _nat_world()
    kw['reviews']['EXP']['schema'] = RLR.HUMAN_REVIEW_SCHEMA
    assert RLR.verify_fit_v21([row], **kw)['natural|admission_human'] == 1
    row, kw = _nat_world(); row, kw = _ai(kw, row)
    assert RLR.verify_fit_v21([row], **kw)['natural|admission_ai'] == 1
    bad = dict(row, verification=dict(row['verification'], human_judgement=True))
    with pytest.raises(T.ContractError, match='never a human'):
        RLR.verify_fit_v21([bad], **kw)
    row, kw = _nat_world(); row, kw = _ai(kw, row, source_basis=[])
    with pytest.raises(T.ContractError, match='source basis'):
        RLR.verify_fit_v21([row], **kw)
    row, kw = _nat_world()          # a human-claimed row whose export is declared AI
    kw['reviews']['EXP'].update(schema=RLR.HUMAN_REVIEW_SCHEMA, reviewer_kind='AI')
    with pytest.raises(T.ContractError, match='actual human review'):
        RLR.verify_fit_v21([row], **kw)


def test_length_recovered_target_keeps_its_own_identity():
    row, kw = _nat_world(chosen='A full plan.')
    kw['reviews']['EXP']['schema'] = RLR.HUMAN_REVIEW_SCHEMA
    kw['sealed']['v0'] = [dict(arm='guide:H2', output='A full', output_sha256=TX('A full'), finish='length', request_sha256='q384'),
                          dict(arm='guide:H2:L1024', output='A full plan.', output_sha256=TX('A full plan.'), finish='stop',
                               request_sha256='q1024', recovered_from='q384')]
    with pytest.raises(T.ContractError, match='384 output'):           # a recovered output never passes as the 384 original
        RLR.verify_fit_v21([row], **kw)
    row.update(target_origin=RLR.LENGTH_RECOVERY_ORIGIN)
    row['provenance'].update(chosen_request_sha256='q1024', recovered_from_request_sha256='q384')
    assert RLR.verify_fit_v21([row], **kw)['natural|length_recovery_1024'] == 1
    row['provenance']['recovered_from_request_sha256'] = 'other'
    with pytest.raises(T.ContractError, match='own sealed'):
        RLR.verify_fit_v21([row], **kw)
