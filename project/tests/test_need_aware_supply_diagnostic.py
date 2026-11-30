"""Request-boundary regression only; these are NOT generated answers or quality results."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest


spec = spec_from_file_location('supply_a', Path(__file__).parents[1] / 'scripts/need_aware/prepare_supply_diagnostic_a.py')
A = module_from_spec(spec)
spec.loader.exec_module(A)


def fixture():
    query = 'Current question'
    skill = dict(reading_text='Exact original procedure')
    common = A.C.SKILL_HEADER + '\n' + skill['reading_text'] + '\n\nCurrent request from the user:\n' + query
    head = [dict(role='system', content='Original common prompt'),
            dict(role='user', content='Previous user'), dict(role='assistant', content='Actual old response')]
    context = head + [dict(role='user', content=common)]
    actual = head + [dict(role='user', content=A.C.STATE_HEADER_V2 + '\nnot processed: 5 ranges\n\n' + common)]
    fixed = head + [dict(role='user', content='Legal quoted raw record\n\n' + common)]
    return query, skill, actual, context, fixed


def test_exact_common_context_and_rs_retained():
    q, s, actual, context, fixed = fixture()
    A.check_messages(actual, actual, context, fixed, query=q, skill=s)


@pytest.mark.parametrize('part', ['system', 'recent', 'rs', 'gap'])
def test_confounded_context_is_rejected(part):
    q, s, actual, context, fixed = fixture()
    context = deepcopy(context)
    if part == 'system':
        context[0]['content'] += ' changed guidance'
    elif part == 'recent':
        context[2]['content'] = 'A newly generated counterfactual reply'
    elif part == 'rs':
        context[-1]['content'] = 'Current request from the user:\n' + q
    else:
        context[-1]['content'] = 'not processed: 5 ranges\n\n' + context[-1]['content']
    with pytest.raises(ValueError):
        A.check_messages(actual, actual, context, fixed, query=q, skill=s)


def test_fixed_predecessor_is_actual_old_same_chain():
    unit = SimpleNamespace(unit_id='chain', turns=['q0', 'q1', 'q2'], recent_turns=2)
    earlier = [dict(unit_id='chain', turn=0, reply='actual0'), dict(unit_id='chain', turn=1, reply='actual1')]
    cell = dict(turn=2, reply_messages=[dict(role='system', content='s'),
        dict(role='user', content='q1'), dict(role='assistant', content='actual1'), dict(role='user', content='q2')])
    assert A.fixed_context(unit, cell, earlier) == cell['reply_messages'][1:-1]
    for changed in ([dict(earlier[0], unit_id='foreign'), earlier[1]],
                    [earlier[0], dict(earlier[1], reply='new1')], earlier[:1]):
        with pytest.raises(ValueError):
            A.fixed_context(unit, cell, changed)


def test_exported_history_prefix_does_not_gain_future_turns():
    h = SimpleNamespace(turns=[dict(index=0, role='user', text='old')])
    frozen = A.history_prefix(h)
    h.turns.append(dict(index=1, role='assistant', text='future'))
    h.turns[0]['text'] = 'mutated'
    assert frozen == [dict(index=0, role='user', text='old')]
