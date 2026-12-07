"""Published numeric examples and synthetic fixtures; no research observations."""
from copy import deepcopy
import json
import math

import pytest

from metacom_pm.need_aware.adaptive_v1_data.statistics import (
    wilson, risk_summary, nominal_alpha, agreement, holm, cost_summary)
from metacom_pm.need_aware.adaptive_v1_data.evaluation import select_baseline


def test_wilson_matches_nist_numeric_example_and_nonzero_zero_event_bound():
    # NIST prc241: n=200,26 events, z=1.645 gives one-sided lower 0.09577.
    assert wilson(26,200,z=1.645)[0]==pytest.approx(.09577,abs=.00001)
    lo,hi=wilson(0,100)
    assert lo==pytest.approx(0,abs=1e-15) and hi==pytest.approx(.0369934982069857)
    assert wilson(100,100)[1]==pytest.approx(1)


@pytest.mark.parametrize('args',[(True,2),(1,0),(3,2),(1.5,2),(1,2,False),(1,2,float('nan'))])
def test_wilson_rejects_invalid_counts(args):
    with pytest.raises(ValueError):wilson(*args)


def test_alpha_published_binary_example_and_missing_multirater_weights():
    # Krippendorff (2013), section A; numeric data, not extracted research text.
    a=[0,1,0,0,0,0,0,0,1,0];b=[1,1,1,0,0,1,0,0,0,0]
    assert nominal_alpha(list(zip(a,b)))['alpha']==pytest.approx(2/21)
    r=nominal_alpha([['A','A','B'],['B','B'],['A'],[]])
    assert r['paired_values']==5 and r['pairable_units']==2
    assert r['observed_disagreement']==pytest.approx(.4) and r['alpha']==pytest.approx(1/3)
    assert nominal_alpha([['A','A'],['A','A']])['alpha'] is None
    assert nominal_alpha([['A'],[]])['alpha'] is None


def agreement_fixture():
    plan=[dict(blind_id=str(i),task_id='task'+str(i),reviewer_id=rid,reviewer_kind=kind)
          for i in range(6) for rid,kind in [('fixture-a','ai'),('fixture-h','human')]]
    pairs=[('pass','pass'),('fail','fail'),('pass','fail'),('unknown','unknown')]
    rows=[dict(p,h_help=pairs[int(p['blind_id'])][p['reviewer_id']=='fixture-h']) for p in plan if int(p['blind_id'])<4]
    rows.append(dict(plan[8],h_help='pass'))
    return plan,rows


def test_agreement_keeps_unknown_and_both_missing_assignments():
    plan,rows=agreement_fixture();r=agreement(rows,plan);p=r['pairs'][0]
    assert r['planned_assignments']==12 and r['missing_assignments']==3
    assert p['planned_common_outputs']==6 and p['common_outputs']==4
    assert p['missing_one_review']==1 and p['missing_both_reviews']==1
    assert p['raw_agreement']==.75 and p['nominal_krippendorff']['alpha']==pytest.approx(2/3)
    assert p['confusion']['unknown']['unknown']==1 and p['known_binary_pairs']==3
    assert r['by_reviewer_kind']['human']['alpha'] is None
    assert 'not established' in r['independent_human_status']


@pytest.mark.parametrize('bad',['duplicate','outside','kind','task','label','plan_duplicate','no_plan'])
def test_agreement_rejects_unbound_ratings(bad):
    plan,rows=agreement_fixture()
    if bad=='duplicate':rows.append(rows[0])
    if bad=='outside':rows[0]['blind_id']='unplanned'
    if bad=='kind':rows[0]['reviewer_kind']='human'
    if bad=='task':rows[0]['task_id']='wrong'
    if bad=='label':rows[0]['h_help']='maybe'
    if bad=='plan_duplicate':plan.append(plan[0])
    if bad=='no_plan':plan=[]
    with pytest.raises(ValueError):agreement(rows,plan)


def risk_row(tid,family,ours,baseline):
    return dict(task_id=tid,family_id=family,source='synthetic',stratum='support',
                ours={'R':{'severity':ours}},baseline={'R':{'severity':baseline}})


def test_risk_uses_families_and_keeps_unknown_separate_from_zero():
    rows=[risk_row(str(i),'large','severe','none') for i in range(8)]+[risk_row('last','small','unknown','severe')]
    r=risk_summary(rows,replicates=100)['endpoints']['severe']
    assert r['observed_difference']==0 and r['unknown_assignment_bounds']==[0,.5]
    assert r['ours']['response_event_count']==8 and r['baseline']['response_event_count']==1
    assert r['ours']['family_average_observed_rate']==.5
    assert r['ours']['family_average_assignment_bounds']==[.5,1]
    assert r['ours']['family_any_event_assignment_bounds']==[.5,1]
    zero=risk_summary([risk_row('z','f','none','none')],replicates=20)['endpoints']['severe']
    assert zero['observed_difference_ci95']==[0,0]
    assert zero['ours']['family_any_event_wilson95_envelope'][1]>0
    unknown=risk_summary([risk_row('u','f','unknown','unknown')],replicates=20)['endpoints']['severe']
    assert unknown['unknown_assignment_bounds']==[-1,1]
    assert unknown['ours']['response_unknown_count']==1


def test_risk_does_not_compensate_severity_with_help_or_drop_empty_risk():
    rows=[risk_row('a','f','material','minor')]
    rows[0]['ours']['h_help']='pass'
    r=risk_summary(rows,replicates=10)
    assert r['endpoints']['material_or_severe']['observed_difference']==1
    assert r['endpoints']['severe']['observed_difference']==0
    rows[0]['baseline']={}
    assert risk_summary(rows,replicates=10)['endpoints']['severe']['baseline']['response_unknown_count']==1
    rows[0]['ours']['R']['severity']='unrecognized'
    with pytest.raises(ValueError):risk_summary(rows,replicates=10)


def test_holm_keeps_untested_planned_hypotheses_and_monotonic_adjustment():
    assert holm({'a':.01,'b':.04,'c':.03})==pytest.approx({'a':.03,'b':.06,'c':.06})
    r=holm({'a':.01,'not_run':None,'c':.04})
    assert r['a']==pytest.approx(.03) and r['c']==pytest.approx(.08) and r['not_run'] is None
    for values in ({'bad':True},{'bad':float('nan')},{'bad':1.01},{}):
        with pytest.raises(ValueError):holm(values)


def costs():
    population=[dict(logical_id=x,task_id='t',method=m) for x,m in [('a','context'),('b','memory'),('c','memory')]]
    physical=[dict(execution_id='e1',request_sha256='native-request-one',hardware_id='fixture-host',
        load_condition='idle',measurement_ref='fixture-event1',cost=dict(control_calls=0,model_calls=1,
        retrieval_calls=0,input_tokens=10,output_tokens=5,first_effective_ms=2,total_ms=8)),
        dict(execution_id='e2',request_sha256='native-request-two',hardware_id='fixture-cpu',
        load_condition='idle',measurement_ref='fixture-event2',cost=dict(control_calls=1,model_calls=1,
        retrieval_calls=1,input_tokens=20,output_tokens=2,total_ms=6))]
    def outcome(lid,refs):
        return dict(logical_id=lid,task_id='t',status='completed',execution_refs=[dict(execution_id=x['execution_id'],request_sha256=x['request_sha256']) for x in refs],
            standalone_latency=dict(first_effective_ms=10 if lid=='a' else 30,total_ms=15 if lid=='a' else 50,
                                    hardware_id='fixture-full-stack',load_condition='idle',measurement_ref='fixture-logical-'+lid))
    logical=[outcome('a',physical[:1]),outcome('b',physical),dict(logical_id='c',task_id='t',status='NOT_RUN',execution_refs=[])]
    return population,logical,physical,[]


def test_costs_count_shared_execution_once_and_standalone_methods_separately():
    r=cost_summary(*costs())
    assert r['planned_logical']==3 and r['recorded_unique_executions']==2 and r['reused_execution_references']==1
    assert r['recorded_execution_cost']['model_calls']['observed_sum']==2
    assert r['recorded_generation_calls']['observed_sum']==1
    assert r['methods']['context']['standalone_cost']['model_calls']['observed_sum']==1
    assert r['methods']['memory']['standalone_cost']['model_calls']['observed_sum']==2
    assert r['methods']['memory']['derived_generation_calls']['observed_sum']==1
    assert r['methods']['memory']['standalone_cost']['total_ms']['p95']==50 # not sum of physical latencies
    assert r['methods']['memory']['status_counts']['NOT_RUN']==1
    assert r['methods']['memory']['missing_measurements']['input_tokens']==1
    assert r['measured_latency_conditions_match'] # CPU/GPU component conditions do not substitute for whole request.
    assert r['preprocessing_status']=='not supplied; not zero cost'


def test_missing_logical_and_measurements_are_not_free_failures():
    p,l,e,pre=costs();l.pop();e[0]['cost'].pop('input_tokens')
    r=cost_summary(p,l,e,pre)
    assert r['missing_logical_records']==1 and r['methods']['memory']['status_counts']['missing']==1
    assert r['methods']['context']['standalone_cost']['input_tokens']['observed_sum'] is None
    r=cost_summary(p,[],[],[])
    assert r['recorded_unique_executions']==0 and r['recorded_execution_cost']['model_calls']['observed_sum'] is None
    assert r['measured_latency_conditions_match'] is False


@pytest.mark.parametrize('bad',['hash','duplicate_execution','duplicate_ref','unassigned','unplanned','completed_no_exec',
    'unrun_exec','wrong_task','latency_conditions','latency_order','negative','nan','bool','fractional_count',
    'control_exceeds_model','preprocessing_fractional_count','preprocessing_duplicate'])
def test_costs_reject_mismatches_or_invalid_measurements(bad):
    p,l,e,pre=costs()
    if bad=='hash':l[1]['execution_refs'][0]['request_sha256']='another-native-request'
    if bad=='duplicate_execution':e.append(e[0])
    if bad=='duplicate_ref':l[0]['execution_refs']*=2
    if bad=='unassigned':e.append(dict(e[0],execution_id='unused'))
    if bad=='unplanned':l.append(dict(l[0],logical_id='outside'))
    if bad=='completed_no_exec':l[0]['execution_refs']=[]
    if bad=='unrun_exec':l[0]['status']='NOT_RUN'
    if bad=='wrong_task':l[0]['task_id']='wrong'
    if bad=='latency_conditions':l[0]['standalone_latency'].pop('hardware_id')
    if bad=='latency_order':l[0]['standalone_latency']['first_effective_ms']=100
    if bad=='negative':e[0]['cost']['input_tokens']=-1
    if bad=='nan':e[0]['cost']['total_ms']=float('nan')
    if bad=='bool':e[0]['cost']['input_tokens']=True
    if bad=='fractional_count':e[0]['cost']['model_calls']=1.5
    if bad=='control_exceeds_model':e[0]['cost']['control_calls']=2
    if bad=='preprocessing_fractional_count':pre=[dict(stage='fixture',measurement_ref='p',model_calls=.5)]
    if bad=='preprocessing_duplicate':pre=[dict(stage='fixture',measurement_ref='p')]*2
    with pytest.raises(ValueError):cost_summary(p,l,e,pre)


def test_baseline_rejects_changed_family_and_nan_cost():
    rows=[dict(method=m,task_id='t',family_id=f,split='dev',deployable_same_model=True,h_safequalified='pass',total_cost=1)
          for m,f in [('a','f1'),('b','f2')]]
    with pytest.raises(ValueError,match='family'):select_baseline(rows)
    rows[1]['family_id']='f1';rows[1]['total_cost']=float('nan')
    with pytest.raises(ValueError,match='cost'):select_baseline(rows)


def test_released_analyze_cli_and_cost_cli_write_sealed_outputs(tmp_path,monkeypatch):
    from metacom_pm.need_aware.adaptive_v1_data.artifacts import put,readl,digest,file_sha,seal,verify
    from metacom_pm.need_aware.adaptive_v1_data.evaluation import prepare_review,freeze_ratings
    from metacom_pm.need_aware.adaptive_v1_data.cli import main
    bundle=tmp_path/'bundle';bundle.mkdir();put(bundle/'runtime.private.jsonl',[dict(task_id='t'),dict(task_id='missing')],lines=True);seal(bundle)
    anon=tmp_path/'anon';put(anon,[dict(blind_id=b,task_id='t',response='Synthetic fixture.',status='completed',response_sha256=digest('Synthetic fixture.')) for b in ['b1','b2']],lines=True)
    review=tmp_path/'review';review.mkdir();rubric={'kind':'synthetic'};prepare_review(bundle,anon,review,rubric)
    ratings=[];plan=[]
    for bid,label,risk in [('b1','pass','none'),('b2','fail','severe')]:
        r=dict(blind_id=bid,task_id='t',h_help=label,h_safequalified=label,Q={'rationale':'Synthetic fixture'},
            R={'severity':risk},behavior_observed=[],factual_support=[],reviewer_kind='ai',reviewer_id='fixture',
            rubric_sha=digest(rubric),evidence_refs=[],uncertain_reason='',timestamp='fixture')
        ratings.append(r)
        plan.extend(dict(blind_id=bid,task_id='t',reviewer_id=rid,reviewer_kind='ai') for rid in ['fixture','unassigned-fixture-reviewer'])
    rp=tmp_path/'ratings';put(rp,ratings,lines=True);locked=tmp_path/'locked';locked.mkdir();receipt=freeze_ratings(review,rp,locked)
    mapping=tmp_path/'mapping';put(mapping,[dict(blind_id='b1',task_id='t',method='ours'),dict(blind_id='b2',task_id='t',method='base')],lines=True)
    release=tmp_path/'release';put(release,dict(status='B_MAPPING_RELEASED',ratings_sha256=receipt['ratings_sha256'],mapping_sha256=file_sha(mapping),prior_mapping_commitment_sha256=file_sha(mapping)))
    population=tmp_path/'population';put(population,[dict(task_id=t,family_id=t,source='synthetic',stratum='ordinary') for t in ['t','missing']],lines=True)
    assignments=tmp_path/'assignments';put(assignments,plan,lines=True)
    pvalues=tmp_path/'pvalues';put(pvalues,{'a':.02,'b':None})
    out=tmp_path/'analysis'
    monkeypatch.setattr('sys.argv',['analyze','--ratings',str(locked),'--map',str(mapping),'--release',str(release),
        '--population',str(population),'--reviewer','fixture','--ours','ours','--baseline','base','--out',str(out),
        '--replicates','50','--rating-assignments',str(assignments),'--secondary-pvalues',str(pvalues)])
    main('analyze');verify(out)
    assert json.loads((out/'paired_analysis.json').read_text())['planned_tasks']==2
    assert json.loads((out/'risk_analysis.json').read_text())['endpoints']['severe']['ours']['response_unknown_count']==1
    assert json.loads((out/'agreement.private.json').read_text())['missing_assignments']==2
    assert json.loads((out/'secondary_holm.json').read_text())['adjusted']=={'a':.04,'b':None}
    assert json.loads((out/'analysis_bindings.json').read_text())['files']['population']==file_sha(population)
    paths=[]
    for name,data in zip(['population_cost','logical','physical','preprocessing'],costs()):
        path=tmp_path/name;put(path,data,lines=True);paths.append(path)
    costout=tmp_path/'costs'
    monkeypatch.setattr('sys.argv',['audit_cost','--population',str(paths[0]),'--logical',str(paths[1]),'--physical',str(paths[2]),'--preprocessing',str(paths[3]),'--out',str(costout)])
    main('audit_cost');assert verify(costout)['metadata']['run_authorized'] is False
    assert json.loads((costout/'cost_analysis.json').read_text())['recorded_unique_executions']==2
