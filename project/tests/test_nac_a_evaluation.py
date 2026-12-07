import pytest

from metacom_pm.need_aware.adaptive_v1_data.evaluation import paired, group_metrics, paired_power, select_baseline, validate_rating


def row(tid,family,base,ours,stratum='support'):
    return dict(task_id=tid,family_id=family,source='synthetic_fixture',stratum=stratum,
        baseline=dict(h_help=base,h_safequalified=base),ours=dict(h_help=ours,h_safequalified=ours))


def test_family_equal_weight_not_view_count():
    rows=[row(str(i),'big','fail','pass') for i in range(8)]+[row('z','small','pass','fail')]
    r=paired(rows,replicates=100)
    assert r['primary_difference']==0 and r['source_families']==2
    assert r['repair']==8 and r['regress']==1


def test_unknowns_retained_and_bounded():
    r=paired([row('a','f1','pass','unknown'),row('b','f2','unknown','pass')],replicates=100)
    assert r['primary_difference']==0 and r['planned_tasks']==2
    assert r['unknown_assignment_bounds']==[-.5,.5]
    assert r['repair']==0 and r['regress']==0
    assert 'mcnemar_p' not in r


def test_strata_weights_and_reproducibility():
    rows=[row('a','f1','fail','pass','a'),row('b','f2','pass','fail','b')]
    a=paired(rows,weights={'a':.75,'b':.25},replicates=100)
    assert a['primary_difference']==.5
    assert a==paired(rows,weights={'a':.75,'b':.25},replicates=100)


def test_duplicate_and_cross_stratum_family_rejected():
    with pytest.raises(ValueError):paired([row('a','f','pass','pass')]*2,replicates=10)
    with pytest.raises(ValueError):paired([row('a','f','pass','pass','a'),row('b','f','pass','pass','b')],replicates=10)


def test_gas_needs_both_change_and_keep_and_retains_unknown():
    rows=[dict(family_id='a',kind='change',verdict='correct',evaluable=True),
          dict(family_id='a',kind='keep',verdict='unknown',evaluable=True),
          dict(family_id='b',kind='change',verdict='correct',evaluable=True)]
    result=group_metrics(rows)
    assert result['gas_eligible_families']==1 and result['gas_confirmed']==0


def test_power_planning_not_claimed_actual_result():
    assert paired_power()==234


def test_baseline_tie_chooses_cost_and_rejects_test():
    rows=[dict(method=m,task_id='t',family_id='f',split='dev',deployable_same_model=True,
               h_safequalified='pass',total_cost=c) for m,c in [('deep',3),('simple',1)]]
    assert select_baseline(rows)['method']=='simple'
    rows[0]['split']='test'
    with pytest.raises(ValueError):select_baseline(rows)
