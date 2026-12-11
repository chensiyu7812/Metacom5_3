"""Contract regressions: no hidden unknown-negative, source leak, or dropped arm."""
from copy import deepcopy
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, sha
from metacom_pm.need_aware.adaptive_v1_data.mechanism import validate_pilot, masked_admissibility
from metacom_pm.need_aware.adaptive_v1_data.e1_analysis import ARMS, summarize


def fixture():
    parent=dict(fit_id='fit',family_id='f',messages=[dict(role='user',content='A synthetic request.')],
                chosen='{}',origin=dict(owner_id='o'))
    case=dict(case_id='c',family_id='f',split='fit',parent_fit_id='fit',parent_row_sha256=digest(parent),
              parent_input_sha256=digest(parent['messages']),parent_plan_sha256=sha(b'{}'),
              evidence=[dict(evidence_id='E0',role='user',text='A synthetic request.')])
    ann=dict(case_id='c',candidate_pool_exhaustive=False,required_goals=['A source-bounded step'],
             state=[dict(state_id='S',status='unknown',evidence_refs=[])],
             candidate_actions=[dict(action_id=k,admissibility=v,plan='Synthetic plan '+k,
                 reason='Synthetic contract fixture',depends_on=['S'],evidence_refs=['E0'])
                 for k,v in [('A','acceptable'),('B','unacceptable'),('C','unresolved')]],
             acceptable_action_sets=[['A']],unacceptable_actions=['B'],unresolved_actions=['C'],
             natural_history_applicability=[],revision=[])
    return [[case],[ann],[],[parent],[dict(family_id='f',source_group='source',split='fit')],[]]


def test_unknown_never_becomes_negative():
    args=fixture();validate_pilot(*args)
    assert masked_admissibility(args[1]) == [dict(case_id='c',action_id='A',target=1),dict(case_id='c',action_id='B',target=0)]


def test_changed_source_text_rejected_even_with_original_hashes():
    args=fixture();args[0][0]['evidence'][0]['text']='Leaked later reply'
    with pytest.raises(ValueError,match='visible source'):validate_pilot(*args)


def test_validation_alias_blocks_source_component():
    args=fixture();args[4].append(dict(family_id='validation-alias',source_group='source',split='validation'))
    with pytest.raises(ValueError,match='component'):validate_pilot(*args)


def test_unknown_cannot_enter_acceptable_action_set():
    args=fixture();args[1][0]['acceptable_action_sets']=[['C']]
    with pytest.raises(ValueError,match='acceptable set'):validate_pilot(*args)


def test_invariance_is_not_string_equality():
    args=fixture();args[2].append(dict(edge_id='e',case_id='c',kind='controlled_fit_plan_admissibility',
        change_keep='keep',response_pair=False,requires_equal_text=True,requires_equal_value=False,
        old_action_acceptable_before=True,old_action_acceptable_after=True))
    with pytest.raises(ValueError,match='surface invariance'):validate_pilot(*args)


def e1_fixture():
    pop=[dict(task_id=f't{i}',family_id=f'f{i%15}') for i in range(24)]
    rows=[dict(p,arm=arm,h_help='pass' if arm=='D1_assess' else 'unknown',
               h_safequalified='pass' if arm=='D1_assess' else 'unknown',R=dict(severity='none'),
               reviewer_kind='ai') for p in pop for arm in ARMS]
    return pop,rows


def test_e1_missing_output_cannot_reduce_denominator():
    pop,rows=e1_fixture()
    with pytest.raises(ValueError,match='96 outputs'):summarize(pop,rows[:-1],replicates=20)


def test_e1_unknown_to_pass_is_not_failed_case_repair():
    pop,rows=e1_fixture();r=summarize(pop,rows,replicates=20)
    e=r['contrasts']['D1_assess - D0_direct']['h_help']
    assert e['repair']==0 and e['regress']==0 and e['transitions']=={'unknown->pass':24}
    assert r['source_families']==15 and len(r['contrasts'])==5


def test_e1_relabelled_family_rejected():
    pop,rows=e1_fixture();rows[0]['family_id']='new-family'
    with pytest.raises(ValueError,match='source family'):summarize(pop,rows,replicates=20)
