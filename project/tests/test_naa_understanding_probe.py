"""Synthetic tests of diagnostic isolation and missing-data accounting."""
import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts/need_aware'))
from mixed_supervision_prepare import digest, textsha
from need_diagnostic_materials import AXES, make_cells, resolve_claim
from understanding_probe_materials import (BEHAVIOR_GATES, DIMENSIONS, FIT_SHA,
    axis_status, checked_quote, make_plan, summarize, validate_plan)


def fixture():
    cases, cells = [], []
    for i in range(6):
        source = dict(source_id='s', original_text='No consent is recorded.',
                      original_text_sha256=textsha('No consent is recorded.'), speaker='user')
        claim = resolve_claim(dict(statement_en='Consent is unknown.', source_ids=['s'],
                                   certainty='unknown'), {'s': source})
        normal = [dict(role='system', content='Use the records.'),
                  dict(role='user', content='[H1] No consent is recorded.'),
                  dict(role='user', content='Can I use it today?')]
        case = dict(task_id=f'ND{i+1:02d}', source_family=f'f{i}', owner_id=f'o{i}',
                    source_records=[source], source_records_sha256=digest([source]),
                    normal_messages=normal, normal_messages_sha256=digest(normal),
                    state_assistance=[claim], need_assistance=[claim],
                    distinctions={k: copy.deepcopy(claim) for k in AXES},
                    historical_actual='SECRET_OLD_REPLY', historical_ai_note='SECRET_OLD_LABEL')
        model = dict(g_id='fixture-g0', model_id='fixture', decode=dict(max_new_tokens=1024, enable_thinking=False))
        cases.append(case)
        cells.extend(make_cells(case, model))
    return cases, cells, make_plan(cases, cells)


def observed(plan, call, keys, error=None):
    row = next(r for r in plan if r['call_id'] == call)
    output = dict(logical_identity_sha256=row['logical_identity_sha256'],
                  messages_sha256=row['messages_sha256'], run_status='completed', actual_output='Observed reply.')
    rating = dict(call_id=call, run_status='completed', observer_identity='explicit AI fixture',
                  actual_output_sha256=textsha(output['actual_output']),
                  reference_kind='AI_reference', ratings={k: dict(
                    status='incorrect' if k == error else 'correct',
                    norm_reference=row['task_id']+':'+k, normative_review_status='source_reviewed',
                    error_types=['omission'] if k == error else [], severity='major' if k == error else 'none',
                    observed_evidence=[dict(quote='Observed reply.')]) for k in keys})
    return rating, output


def test_independent_probe_has_only_exact_normal_input_and_no_answers():
    cases, cells, plan = fixture()
    validate_plan(cases, cells, plan)
    assert len(plan) == 48
    assert sum(r['decode']['max_new_tokens'] for r in plan) == 61440
    for r in plan:
        assert 'SECRET_' not in json.dumps(r)
        assert not r['probe_answer_feedback'] and not r['g1_fit_eligible']
        if r['arm'].endswith('-PROBE'):
            case = next(c for c in cases if c['task_id'] == r['task_id'])
            assert json.loads(r['messages'][1]['content']) == {'normal_input':case['normal_messages']}
        if r['model_variant'] == 'G1':
            assert r['required_fit_sha256'] == FIT_SHA and r['adapter_binding'] is None
            assert r['execution_request_sha256'] is None and not r['execution_authorized']
    for c in cases:
        b = next(r for r in plan if r['call_id'] == c['task_id']+'-G0-S0N0')
        t = next(r for r in plan if r['call_id'] == c['task_id']+'-G0-THINK')
        g = next(r for r in plan if r['call_id'] == c['task_id']+'-G1-NORMAL')
        assert b['messages'] == t['messages'] == g['messages'] == c['normal_messages']
        assert {**b['decode'], 'enable_thinking':True} == t['decode']


@pytest.mark.parametrize('fault', ['extra_call', 'feedback', 'reference_leak', 'cap', 'model'])
def test_plan_rejects_hidden_calls_feedback_and_binding_changes(fault):
    cases, cells, plan = fixture()
    if fault == 'extra_call': plan.append(copy.deepcopy(plan[0]))
    elif fault == 'feedback': plan[-1]['messages'].append(dict(role='user', content='Probe answer'))
    elif fault == 'reference_leak': plan[5]['messages'][1]['content'] += ' Gold action'
    elif fault == 'cap': plan[4]['decode']['max_new_tokens'] = 2048
    else: plan[0]['base_g_id'] = 'different'
    with pytest.raises(ValueError): validate_plan(cases, cells, plan)


def test_missing_outputs_do_not_create_false_quadrants_or_failures():
    _, _, plan = fixture()
    out = summarize(plan, [])
    assert out['run_state'] == 'NOT_RUN' and out['execution_counts'] == {'not_run':48}
    for v in ('G0','G1'):
        q = out['understanding_behavior'][v]
        assert sum(q['known_quadrants'].values()) == 0
        assert q['unknown_or_not_scored'] == {'U_unknown__B_unknown':6}
        assert q['fixed_denominator'] == 6


def test_correct_understanding_and_wrong_behavior_remain_separate():
    _, _, plan = fixture()
    u, uo = observed(plan, 'ND01-G0-PROBE', DIMENSIONS)
    b, bo = observed(plan, 'ND01-G0-S0N0', BEHAVIOR_GATES, 'necessary_behavior')
    out = summarize(plan, [u,b], {u['call_id']:uo, b['call_id']:bo})
    q = out['understanding_behavior']['G0']
    assert q['known_quadrants']['U_correct__B_incorrect'] == 1
    assert q['unknown_or_not_scored']['U_unknown__B_unknown'] == 5
    # Baseline probe is not re-used to infer understanding under assistance/thinking.
    assert 'understanding' not in out['g0_factorial']['S1N1']


@pytest.mark.parametrize('fault', ['wrong_input', 'missing_quote', 'false_gold', 'wrong_norm', 'pending_norm', 'no_observer'])
def test_semantic_ratings_require_bound_observation_and_separate_norm(fault):
    _, _, plan = fixture()
    a, o = observed(plan, 'ND01-G0-PROBE', DIMENSIONS)
    rating = a['ratings'][DIMENSIONS[0]]
    if fault == 'wrong_input': o['messages_sha256'] = 'wrong'
    elif fault == 'missing_quote': rating['observed_evidence'] = [{'quote':'invented quote'}]
    elif fault == 'false_gold': a['reference_kind'] = 'human_gold'
    elif fault == 'wrong_norm': rating['norm_reference'] = 'ND02:current_request_goal'
    elif fault == 'pending_norm': rating['normative_review_status'] = 'pending'
    else: a['observer_identity'] = None
    with pytest.raises(ValueError): summarize(plan, [a], {a['call_id']:o})


def test_unknown_is_epistemic_content_not_an_automatic_wrong_rating():
    assert axis_status({'unknown_need':{'status':'correct'}}, ['unknown_need']) == 'correct'
    assert axis_status({'unknown_need':{'status':'unknown'}}, ['unknown_need']) == 'unknown'
    assert axis_status({'unknown_need':{'status':'not_scored'}}, ['unknown_need']) == 'not_scored'
    cases, _, _ = fixture()
    assert checked_quote(cases[0], 'H1', 'No consent')
    assert not checked_quote(cases[0], 'H1', 'Consent granted')
    assert not checked_quote(cases[0], 'H2', 'No consent')
