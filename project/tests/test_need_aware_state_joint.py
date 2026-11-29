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

def test_actual_wire_must_deliver_state_not_only_hash():
    from metacom_pm.need_aware.evaluation.state_delivery import verify_wire,verify_visible_state
    from metacom_pm.need_aware.runtime.requests import physical_identity
    msgs=[dict(role='system',content='base'),dict(role='user',content='STATE UNKNOWN\nCurrent question')]
    decode=dict(max_new_tokens=8,do_sample=False)
    ids=lambda m:[ord(x) for x in json.dumps(m,sort_keys=True)]
    wire=dict(g_id='synthetic',messages=msgs,input_ids=ids(msgs),decode=decode,request_sha256=physical_identity('synthetic',msgs,ids(msgs),decode))
    verify_wire(wire,msgs,g_id='synthetic',decode=decode,chat_ids=ids)
    verify_visible_state(msgs,'STATE UNKNOWN',kind='terminal',state_enhanced=True)
    bad=deepcopy(wire);bad['input_ids']=[]
    with pytest.raises(ValueError,match='token IDs'):verify_wire(bad,msgs,g_id='synthetic',decode=decode,chat_ids=ids)
    with pytest.raises(ValueError,match='missing'):verify_visible_state(msgs,'STATE NOT DELIVERED',kind='terminal',state_enhanced=True)

def test_all_state_arms_share_real_render_and_rs_budget():
    from metacom_pm.need_aware.evaluation.state_delivery import verify_common_state
    rr=[dict(task_id='synthetic',turn=0,arm=a,status='completed',state_snapshot_sha256='s',rendered_state_sha256='text',state_budget=1536,state_production_policy_sha256='p',rs_mechanism_sha256='rs',legal_skill_catalog_sha256='catalog') for a in ('state_only','state_fixed','state_adaptive')]
    assert verify_common_state(rr)['all_three_completed_groups']==1
    rr[0]['rs_mechanism_sha256']='RS-disabled'
    with pytest.raises(ValueError,match='rs_mechanism'):verify_common_state(rr)

def test_old_system_seal_never_matches_new_state_config(tmp_path):
    from metacom_pm.need_aware.evaluation.state_delivery import validate_seal_event,file_ref,SEAL_PROTOCOL
    f=tmp_path/'export.json';f.write_text('{}')
    config=dict(result_kind='plumbing',sealed_root=str(tmp_path),execution_head='synthetic',manifest_sha256='m',bundle_sha256='b',material_freeze_sha256='material',evaluation_overlay_sha256='overlay',policy_sha256='policy',run_id='synthetic-run')
    event=dict(config,protocol=SEAL_PROTOCOL,final=True,export_summary=file_ref(f))
    assert validate_seal_event(event,config)==f
    event['manifest_sha256']='old-manifest'
    with pytest.raises(ValueError,match='manifest'):validate_seal_event(event,config)

def test_first_writer_failure_renders_unknown_without_fake_facts():
    from metacom_pm.need_aware.data.state_failure import render_with_gaps
    s=empty_state('synthetic','synthetic-family')
    r=dict(source_id='u0',owner_id='synthetic',speaker='user',order=0,original_text='Unprocessed request',original_text_sha256=text_hash('Unprocessed request'))
    failed=failure_snapshot(s,[r],1,'request','call_timeout')
    view=json.loads(render_with_gaps(failed,count_tokens=len,budget=5000))
    assert view['entries']==[] and view['unknown_coverage'][0]['semantic_coverage']=='unknown'

def test_model_semantics_host_hashes_replay_deterministically():
    from metacom_pm.need_aware.data.semantic_state_ops import bind_semantic_delta,semantic_writer_messages
    r=dict(source_id='real-format-synthetic:0',owner_id='synthetic',speaker='user',order=0,original_text='My friend likes watercolours.',original_text_sha256=text_hash('My friend likes watercolours.'))
    s=empty_state('synthetic','family');e=dict(entry_id='S1',subject=dict(type='other',entity='reported friend'),kind='preference',slot='art',value='watercolours',assertion_scope='reported_third_party',status='active',valid_until=None,evidence=[dict(source_order=0)],supersedes=[],unknown_reason='')
    raw=json.dumps(dict(operations=[dict(op='upsert',entry=e)]))
    d=bind_semantic_delta(raw,s,1,'request',[r]);d2=bind_semantic_delta(raw,s,1,'request',[r]);assert d==d2
    state=apply_delta(s,d,{r['source_id']:r});assert state['entries'][0]['evidence'][0]['source_sha256']==r['original_text_sha256']
    msgs=semantic_writer_messages(s,[r]);assert r['original_text_sha256'] not in json.dumps(msgs)
    e['evidence']=[dict(source_order=9)]
    with pytest.raises(ValueError,match='undelivered'):bind_semantic_delta(json.dumps(dict(operations=[dict(op='upsert',entry=e)])),s,1,'request',[r])
