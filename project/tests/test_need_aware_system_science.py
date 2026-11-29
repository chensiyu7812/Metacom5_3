"""Small CPU regressions for new reporting; synthetic cases are not model evidence."""
import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts/need_aware'
sys.path.insert(0,str(SCRIPTS))
spec=importlib.util.spec_from_file_location('science_report',SCRIPTS/'analyze_system_science.py')
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_unknown_and_unreviewed_do_not_disappear():
    got=mod.quality([dict(semantic_success=s,reviewed=r) for s,r in
                     [('pass',True),('fail',True),('unknown',True),('unknown',False)]])
    assert got['resolved']==2 and got['reviewed']==3
    assert got['reviewed_unknown']==1 and got['unreviewed']==1
    assert got['success_bounds']==[.25,.75]


def test_complete_pairs_are_not_independent_arm_denominators():
    rows=[]
    for tid,arm,status in [('1','fixed','pass'),('1','self','fail'),('2','fixed','unknown'),('2','self','pass')]:
        rows.append(dict(task_id=tid,turn=0,source='s',arm=arm,status='completed',
                         semantic_success=status,owner=tid,history_family=tid))
    got=mod.paired(rows,'s','fixed','self')
    assert (got['complete_pairs'],got['resolved_pairs'],got['regressions'])==(2,1,1)
    assert got['paired_difference']==-1
    assert got['difference_bounds_complete']==[-1,0]


def test_resource_counterfactual_cannot_come_from_other_task():
    r=dict(cell_id='a',arm='base_self_select',output='reply',trace={'decision':{'arm':'STOP'}})
    resources={'a':dict(reply_sha256=mod.hashlib.sha256(b'reply').hexdigest(),action='STOP',
                       judgments={k:dict(status='no',evidence='synthetic',counterfactual_cell_ids=['b']) for k in mod.RESOURCE_ITEMS})}
    cells={'a':dict(task_id='one',turn=0),'b':dict(task_id='two',turn=0)}
    with pytest.raises(ValueError,match='same-task'):
        mod.verify_resources(resources,{'a':r},cells)


def test_zero_and_missing_success_are_distinct():
    assert mod.quality([])['success_resolved'] is None
    assert mod.quality([dict(semantic_success='fail',reviewed=True)])['success_resolved']==0
