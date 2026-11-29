"""State joint policy/source regression tests; no model outputs or GPU."""
from copy import deepcopy
import pytest
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.valid_state import empty_state,apply_delta,render_state,parse_writer_delta,verify_snapshot
from metacom_pm.need_aware.data.state_failure import failure_snapshot
from metacom_pm.need_aware.evaluation.state_joint_policy import POLICY,DERIVED,corrected
from metacom_pm.need_aware.evaluation.state_v1 import POLICY as OLD
import json


def test_primary_preserved_secondary_added():
    assert POLICY['primary']==OLD['primary']
    assert POLICY['secondary']==OLD['secondary']+[['state_only','state_adaptive']]

def test_source_failure_does_not_destroy_snapshot_or_block_next_writer():
    r=dict(source_id='synthetic:0',owner_id='synthetic',order=0,speaker='user',original_text='Only a quiet activity please.',original_text_sha256=text_hash('Only a quiet activity please.'))
    evidence=dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],char_start=0,char_end=len(r['original_text']),quote=r['original_text'])
    e=dict(entry_id='old',subject=dict(type='self',entity='synthetic'),speaker='user',kind='constraint',slot='activity',value='quiet',assertion_scope='explicit_user_statement',status='active',valid_from=0,valid_until=None,evidence=[evidence],supersedes=[],unknown_reason='')
    s=empty_state('synthetic','synthetic-family');s=apply_delta(s,parse_writer_delta(json.dumps(dict(operations=[dict(op='upsert',entry=e)])),s,1,'synthetic-request-0'),{r['source_id']:r});old=deepcopy(s)
    new=dict(r,source_id='synthetic:2',order=2,original_text='Forget that constraint.',original_text_sha256=text_hash('Forget that constraint.'))
    failed=failure_snapshot(s,[new],3,'synthetic-request-1','model_parse_error')
    assert s==old and failed['last_valid_snapshot_sha256']==old['snapshot_sha256']
    assert 'quiet' not in render_state(failed,count_tokens=len,budget=5000)
    assert failed['coverage_gaps'][0]['semantic_coverage']=='unknown'
    # A subsequent scheduled NONE is valid. It cannot silently remove the gap.
    later=apply_delta(failed,parse_writer_delta('{"operations": []}',failed,4,'synthetic-request-2'),{})
    verify_snapshot(later);assert later['coverage_gaps']==failed['coverage_gaps']

def test_integrity_failure_is_not_a_model_failure():
    s=empty_state('a','f');r=dict(source_id='r',owner_id='b',order=0,speaker='user',original_text='x',original_text_sha256=text_hash('x'))
    with pytest.raises(ValueError,match='integrity'):failure_snapshot(s,[r],1,'request','model_parse_error')
    bad=deepcopy(s);bad['owner']='tampered'
    with pytest.raises(ValueError,match='changed'):failure_snapshot(bad,[],1,'r','call_failed')

@pytest.mark.parametrize('tid',list(DERIVED))
def test_derived_current_goal_does_not_require_old_extra_recital(tid):
    sp=dict(task_id=tid,requirements=[dict(id='s1',criterion='grounded'),dict(id='s2',criterion='old generic next step')],personal_fact_references=[dict(id='f1',claim='context'),dict(id='f2',claim='optional old detail')])
    old=deepcopy(sp);new=corrected(sp);assert sp==old
    assert new['requirements'][1]['criterion']==DERIVED[tid]['help']
    if 'drop_fact_ids' in DERIVED[tid]:assert [x['id'] for x in new['personal_fact_references']]==['f1']
