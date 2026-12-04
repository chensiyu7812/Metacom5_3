"""Portable negative checks for source/goal contrast and scope preservation."""
import copy
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/need_aware'))
from joint_need_constraints import make_cell, validate_materials
from mixed_supervision_prepare import textsha


def fixture():
    scenarios,cells=[],[]
    for index in range(4):
        sid='s'+str(index)
        def record(key,text):
            return dict(source_id=sid+':'+key,speaker='user',original_text=text,
                        original_text_sha256=textsha(text))
        source=dict(group_id='old'+sid,source_family='old'+sid,common_source_ids=[sid+':policy'],
                    cells=[dict(cell_id=str(f),source_records=[record('policy','Permission is required.'),
                                  record('state',f'Permission status: {f}.')]) for f in (0,1)])
        def need(n):
            return dict(explicit_en='Goal '+n,implicit_en='Indirect goal '+n,meaning_zh=n,
                        expression_review_zh='AI test fixture',soft_preference_zh='not a hard rule',
                        unknowns_zh=['other priorities unknown'])
        s=dict(scenario_id=sid,parent_group_id=source['group_id'],feasibility_to_old_cell={'0':'0','1':'1'},
               new_common_records_en=['Constructed fixed affordance.'],hard_constraints_zh=['permission'],
               hard_constraint_source_ids=[sid+':policy'],state_meanings_zh={'0':'absent','1':'present'},
               needs={n:need(n) for n in ('A','B','unknown')},
               action_permissions={str(f):{'alternative':dict(status='permitted_now'),
                                                  'focal':dict(status='permitted_now' if f else 'forbidden_now')}
                                   for f in (0,1)},
               goal_support_relations={n:{'0':'condition blocks focal','1':'both permitted'} for n in ('A','B','unknown')})
        scenarios.append(s)
        cells += [make_cell(s,source,n,f) for n in ('A','B','unknown') for f in (0,1)]
    return scenarios,cells


def test_two_need_directions_have_matched_expression_pairs_and_unknown_is_masked():
    scenarios,cells=fixture()
    assert validate_materials(scenarios,cells)
    assert len(cells)==24
    assert sum(bool(c['alternate_expressions']) for c in cells)==16
    assert sum(c['masks']['need_direction']==0 for c in cells)==8
    assert all(c['masks']['unique_required_action']==0 for c in cells)


@pytest.mark.parametrize('fault',['missing_condition','changed_resource','variant_reference_leak','forced_unique','imputed_unknown','fit','call48'])
def test_invalid_or_out_of_scope_material_rejected(fault):
    scenarios,cells=fixture()
    if fault=='missing_condition':cells.pop()
    elif fault=='changed_resource':cells[0]['source_records'][0]['original_text'] += ' Changed'
    elif fault=='variant_reference_leak':
        cells[0]['alternate_expressions']['implicit']['messages'].append({'role':'user','content':'Gold answer: X'})
    elif fault=='forced_unique':cells[0]['masks']['unique_required_action']=1
    elif fault=='imputed_unknown':cells[4]['masks']['need_direction']=1
    elif fault=='fit':cells[0]['G1_fit_eligible']=True
    elif fault=='call48':cells[0]['current48_call_plan_member']=True
    with pytest.raises(ValueError):validate_materials(scenarios,cells)


def test_permitted_alternative_survives_permission_change():
    _,cells=fixture()
    pair=cells[:2]
    assert 'alternative' in pair[0]['allowed_behavior_set']['permitted_now']
    assert 'alternative' in pair[1]['allowed_behavior_set']['permitted_now']
    assert 'focal' in pair[0]['allowed_behavior_set']['forbidden_now']
    assert 'focal' in pair[1]['allowed_behavior_set']['permitted_now']
    assert pair[0]['current_query']==pair[1]['current_query']
