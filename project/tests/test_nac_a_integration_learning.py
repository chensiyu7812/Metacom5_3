"""Portable semantic-boundary regressions, with synthetic fixtures only."""
from copy import deepcopy
import json
import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest
from metacom_pm.need_aware.adaptive_v1_data.integration_learning import (
    field_target,field_status,compile_fields,canonicalize)


def case():
    e=[dict(evidence_id='E0',role='user',text='I have ten minutes. Please help me make a short task plan.')]
    state=dict(state_id='secret-arbitrary-71',kind='constraint',epistemic='explicit',subject='current user',
               event='planning',time='now',scope='this turn',proposition='Has ten minutes',
               evidence_refs=['E0'],annotation_status='annotated',rationale='explicit duration')
    plan=dict(plan_id='action-83',actor='assistant',text='Offer a five-minute planning exercise.',
              label='acceptable',unknown_type=None,annotation_status='annotated',evidence_refs=['E0'],rationale='fits the reported time')
    dep=dict(state_id=state['state_id'],plan_id=plan['plan_id'],label='enables',annotation_status='annotated',
             evidence_refs=['E0'],scope='this task',rationale='time allows the exercise')
    return dict(version='nac-state-action-v0.2',case_id='fixture',family_id='family',split='fit',variant_kind='native',
        evidence=e,observation_sha256=digest(e),source=dict(dataset='fixture',qualification='synthetic test',parent_sha256='0'*64),
        review=dict(kind='AI_silver',independent_humans=0,review_id='test'),
        supervision=dict(states=[state],plans=[plan],dependencies=[dep]))


def test_missing_is_not_unknown_or_negative():
    values=dict(a='must disappear',b='unknown',c=False,d='not applicable',e='not decided')
    status=dict(a='unlabeled',b='insufficient_evidence',c='explicit_negative',d='not_applicable',e='pending_review')
    assert field_target(values,status)==dict(b='unknown',c=False)


def test_status_covers_every_requested_field():
    with pytest.raises(ValueError):field_target(dict(a=1),{})
    with pytest.raises(ValueError):field_target(dict(a=1),dict(a='partial'))


def test_unknown_prerequisite_has_no_binary_negative():
    c=case();c['supervision']['plans'][0].update(label='unknown',unknown_type='unobserved_prerequisite')
    rows,masks=compile_fields(c)
    m=next(x for x in masks if x['task']=='plan.acceptability')
    assert m['binary_mask']['label']==0
    assert m['fields']['necessary_prerequisites']==dict(status='unlabeled',loss=False)
    row=next(x for x in rows if x['origin']['task']=='plan.acceptability')
    assert json.loads(row['chosen'])['label']=='unknown'
    assert 'condition_satisfaction' not in row['chosen']


def test_host_state_id_never_an_unobservable_target():
    c=case();rows,masks=compile_fields(c)
    assert all('secret-arbitrary-71' not in r['chosen'] for r in rows)
    dep=next(r for r in rows if r['origin']['task']=='plan.dependency')
    assert 'secret-arbitrary-71' in dep['messages'][1]['content']
    assert 'action-83' in dep['messages'][1]['content']


def test_goal_extraction_preserves_inference_status_and_multiple_goals():
    c=case();s=c['supervision']['states'][0];s.update(kind='goal',epistemic='inferred',proposition='Make a plan')
    t=deepcopy(s);t.update(state_id='second',proposition='Choose a first task')
    c['supervision']['states'].append(t)
    rows,_=compile_fields(c);g=[r for r in rows if r['origin']['task']=='state.goal_extraction']
    assert len(g)==1
    assert len(json.loads(g[0]['chosen'])['goals'])==2
    assert all(x['epistemic']=='inferred' for x in json.loads(g[0]['chosen'])['goals'])


def test_no_review_or_labels_in_evidence_prompt():
    rows,_=compile_fields(case())
    for r in rows:
        payload=json.loads(r['messages'][1]['content'])
        assert not set(payload)&{'label','review','rationale','annotation_status'}
        assert r['pair_mask'] is False and r['rejected']==[]


def test_protected_case_rejected():
    c=case();c['split']='dev'
    with pytest.raises(ValueError):compile_fields(c)


def test_retired_parent_and_derived_targets_excluded():
    rows,_=compile_fields(case());r=rows[0];derived=deepcopy(r);derived['fit_id']='derived';derived['origin']['base_fit_id']=r['fit_id']
    kept,ledger=canonicalize([r,derived],set(),[r['fit_id']])
    assert not kept and len(ledger)==2


def test_cross_family_identical_objectives_quarantined_not_counted_twice():
    rows,_=compile_fields(case());r=rows[0];s=deepcopy(r);s.update(fit_id='another',family_id='other')
    kept,ledger=canonicalize([r,s],set())
    assert not kept
    assert sum(x['op']=='quarantine' for x in ledger)==2


def test_protection_propagates_before_deduplication():
    rows,_=compile_fields(case());kept,ledger=canonicalize(rows,{'family'})
    assert not kept and all(x['reason']=='protected_family' for x in ledger)


def test_prerequisite_satisfaction_separate_from_acceptability():
    c=case();c['supervision']['plans'][0].update(label='unacceptable',necessary_prerequisites=['Time available'],condition_satisfaction='met')
    rows,_=compile_fields(c);target=json.loads(next(r['chosen'] for r in rows if r['origin']['task']=='plan.acceptability'))
    assert target['condition_satisfaction']=='met' and target['label']=='unacceptable'
    assert field_status(c['supervision']['plans'][0],'unknown_type')=='not_applicable'


def test_exact_reviewed_replacement_allowed_but_its_sibling_derivative_is_invalidated():
    rows,_=compile_fields(case());replacement=rows[0]
    replacement['origin']['a_parent_fit_id']='retired'
    sibling=deepcopy(replacement);sibling['fit_id']='unreviewed-sibling'
    kept,ledger=canonicalize([replacement,sibling],set(),{'retired'},reviewed_replacements={replacement['fit_id']})
    assert [r['fit_id'] for r in kept]==[replacement['fit_id']]
    assert ledger[-1]['op']=='exclude'


def test_evaluation_missing_unknown_and_oracle_separation():
    from metacom_pm.need_aware.adaptive_v1_data.learning_evaluation import score
    c=case();c['supervision']['plans'][0]['label']='unknown'
    gold=[dict(case_id='fixture',family_id='family',stratum='natural',supervision=c['supervision'],x2_admitted=True)]
    result=score(gold,[],[])
    assert result['arms']['predicted_state']['strata']['natural']['plan_unknown']['n']==1
    assert result['arms']['predicted_state']['strata']['natural']['plan_unknown']['correct']==0
    assert 'plan_binary' not in result['arms']['predicted_state']['strata']['natural']
    with pytest.raises(ValueError):score(gold,[dict(case_id='fixture',arm='predicted_state',gold_state={})],[])
