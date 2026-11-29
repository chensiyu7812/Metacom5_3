"""End-to-end synthetic scorer fixtures; not generated replies or ability results."""
import json
from pathlib import Path
import pytest
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.data.valid_state import empty_state,writer_messages,advance,render_state
from metacom_pm.need_aware.evaluation.state_v1 import POLICY,ARMS
from metacom_pm.need_aware.evaluation.system_v2 import DIMENSIONS
from metacom_pm.need_aware.evaluation.state_seal import score


def dump(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x)+'\n')
def lines(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(''.join(json.dumps(r)+'\n' for r in x))
def fixture(tmp):
    m=tmp/'material';s=tmp/'sealed';tid='synthetic';bank='synthetic-bank';owner='synthetic-owner'
    r=dict(source_id='r0',owner_id=owner,order=0,speaker='user',original_text='I like painting.',original_text_sha256=text_hash('I like painting.'))
    unit=dict(unit_id=tid,owner=owner,history_family='synthetic-family',bank_id=bank,history_file='histories/b.jsonl',cutoff=1,user_turns=['Hello.'],available_skill_ids=[])
    lines(m/'runtime/tasks.private.jsonl',[unit]);lines(m/'runtime/histories/b.jsonl',[r])
    lines(m/'runtime/banks.private.jsonl',[dict(bank_id=bank,owner=owner,history_family='synthetic-family',history_file='histories/b.jsonl')])
    cells=[dict(cell_id=digest([tid,a,0]),task_id=tid,arm=a,turn=0,source='state_main',construction='original_PM',owner=owner,history_family='synthetic-family') for a in ARMS]
    lines(m/'evaluation/cells.private.jsonl',cells);lines(m/'evaluation/tasks.private.jsonl',[dict(task_id=tid,turn=0,requirements=[dict(id='help',criterion='Respond to greeting')])]);lines(m/'evaluation/state_fidelity_targets.private.jsonl',[]);dump(m/'evaluation/POLICY.json',POLICY)
    initial=dict(request_blueprint_id='writer0',phase='initial_history_construction',bank_id=bank,index=0,legal_user_records=[dict(source_id='r0')],cutoff=1)
    update=dict(request_blueprint_id='writer1',phase='post_reply_user_state_update',unit_id=tid,turn=0,source_order=1)
    lines(m/'runtime/writer_initial.private.jsonl',[initial]);lines(m/'runtime/writer_updates.private.jsonl',[update])
    dump(m/'FREEZE.json',dict(artifacts={str(p.relative_to(m)):sha_file(p) for p in m.rglob('*') if p.is_file()}))
    attempts=[];writers=[];prev=empty_state(owner,'synthetic-family');raw='{"operations": []}';snap0=None
    def attempt(key,kind,reply):
        aid=key+':'+kind;rs='synthetic-request:'+aid
        attempts.append(dict(attempt_id=aid,logical_id=key,kind=kind,result_kind='model',run_id='synthetic-run',status='completed',request_sha256=rs,reply_sha256=text_hash(reply),input_tokens=8,output_tokens=3,generation_s=.01))
        return aid,rs
    u=dict(source_id=tid+':u0',owner_id=owner,order=1,speaker='user',original_text='Hello.',original_text_sha256=text_hash('Hello.'))
    for i,rec in enumerate((r,u)):
        key='writer'+str(i);aid,rs=attempt(key,'state_writer',raw);messages=writer_messages(prev,[rec])
        now,_=advance(prev,status='completed',raw=raw,finish_reason='eos',delivered=[rec],records={x['source_id']:x for x in ((r,) if i==0 else (r,u))},
                      cutoff=i+1,request_sha256=rs,count_tokens=len)
        writers.append(dict(blueprint_id=key,result_kind='model',run_id='synthetic-run',status='completed',output=raw,finish_reason='eos',request_sha256=rs,messages=messages,messages_sha256=digest(messages),snapshot=now,attempt_ids=[aid]))
        prev=now
        if i==0:snap0=now
    rows=[];shown=render_state(snap0,count_tokens=len)
    for c in cells:
        aid,rs=attempt(c['cell_id'],'terminal','Hello!');control,_=attempt(c['cell_id'],'control','STOP')
        st=c['arm']!='original_adaptive'
        rows.append(dict(c,result_kind='model',run_id='synthetic-run',status='completed',request_sha256=rs,output='Hello!',attempt_ids=[control,aid],
            trace=dict(controller_action='STOP',controller_raw='STOP',controller_parse_failure=None,controller_fallback=False,
                state_rendered=shown if st else None,state_rendered_sha256=text_hash(shown) if st else None,
                control_messages=[dict(role='system',content='selector '+(shown if st else ''))],
                reply_messages=[dict(role='user',content=(shown+' ' if st else '')+'Hello.')],
                state_snapshot_sha256=snap0['snapshot_sha256'] if c['arm']!='original_adaptive' else None,
                history_read=[dict(source_id='r0',source_sha256=r['original_text_sha256'])] if c['arm']=='state_fixed' else [],skill_read=[])))
    for name,rr in [('results',rows),('writers',writers),('attempts',attempts)]:lines(s/(name+'.jsonl'),rr)
    dump(s/'cost.json',dict(run_id='synthetic-run',physical_attempts=len(attempts),gpu_seconds=0,model_loads=0))
    dump(s/'manifest.json',dict(synthetic_test_fixture=True))
    files={k:dict(path=k+ext,sha256=sha_file(s/(k+ext))) for k,ext in [('results','.jsonl'),('writers','.jsonl'),('attempts','.jsonl'),('cost','.json'),('manifest','.json')]}
    head=dict(final=True,result_kind='model',run_id='synthetic-run',material_freeze_sha256=sha_file(m/'FREEZE.json'),policy_sha256=digest(POLICY),manifest_sha256=files['manifest']['sha256'],execution_code_sha='synthetic-code',files=files)
    dump(s/'EXPORT_SUMMARY.json',head)
    binding={k:head[k] for k in ('material_freeze_sha256','policy_sha256','manifest_sha256','execution_code_sha')};binding['caps']=dict(max_physical_attempts=20,max_gpu_seconds=1,max_model_loads=1,max_retries=0)
    return m,s,binding,cells

@pytest.mark.parametrize('status',['pass','fail'])
def test_full_scorer_has_no_quality_ceiling(tmp_path,status):
    m,s,b,cells=fixture(tmp_path)
    ratings=[dict(cell_id=c['cell_id'],reply_sha256=text_hash('Hello!'),method='ai_assisted_single_review',reviewer_id='SYNTHETIC TEST ONLY',dimensions={d:dict(status=status,evidence='synthetic test') for d in DIMENSIONS},items={'requirements:help':dict(status=status,evidence='synthetic test')}) for c in cells]
    summary,checks,_,_=score(m,s,b,ratings,count_tokens=len)
    assert all(c['semantic_success']==status for c in checks)
    assert all(v['semantic'].get(status)==1 for v in summary['cells'].values())
    assert not summary['budget_violations']

def test_no_review_is_unknown_and_binding_is_strict(tmp_path):
    m,s,b,_=fixture(tmp_path);summary,checks,_,_=score(m,s,b,count_tokens=len)
    assert all(r['semantic_success']=='unknown' for r in checks)
    b['manifest_sha256']='wrong'
    with pytest.raises(ValueError,match='binding'):score(m,s,b,count_tokens=len)

def test_bad_writer_json_preserves_failed_proposal_in_replay(tmp_path):
    from metacom_pm.need_aware.evaluation.state_seal import replay_writers,jl
    m,s,_,_=fixture(tmp_path)
    units={r['unit_id']:r for r in jl(m/'runtime/tasks.private.jsonl')};w={r['blueprint_id']:r for r in jl(s/'writers.jsonl')}
    w['writer0'].update(output='not JSON',snapshot=None);w['writer1'].update(status='not_executed',snapshot=None)
    with pytest.raises(ValueError,match='reconstructed'):replay_writers(m,units,w,len)     # no snapshot cannot hide it
    prev=empty_state('synthetic-owner','synthetic-family');r0=json.loads((m/'runtime/histories/b.jsonl').read_text())
    gap,_=advance(prev,status='completed',raw='not JSON',finish_reason='eos',delivered=[r0],records={'r0':r0},cutoff=1,
                  request_sha256=w['writer0']['request_sha256'],count_tokens=len)
    w['writer0']['snapshot']=gap
    _,prior,checks,_=replay_writers(m,units,w,len)
    assert checks[0]['technical_state']=='completed/uncovered' and prior[('synthetic',0)]['coverage'][0]['kind']=='uncovered'

def test_old_reference_reused_without_physical_regeneration(tmp_path):
    from metacom_pm.need_aware.evaluation.state_seal import jl
    m,s,b,cells=fixture(tmp_path);cid=cells[0]['cell_id'];cells[0]['execution']='reuse_prior_sealed'
    rows=jl(s/'results.jsonl');old=rows.pop(0);old['run_id']='old-synthetic-run'
    lines(m/'evaluation/cells.private.jsonl',cells)
    lines(m/'evaluation/reused_original_results.private.jsonl',[dict(cell_id=cid,original_cell_id=cid,original=old,original_reply_sha256=text_hash(old['output']))])
    lines(s/'results.jsonl',rows);aa=[x for x in jl(s/'attempts.jsonl') if x['logical_id']!=cid];lines(s/'attempts.jsonl',aa)
    cost=json.loads((s/'cost.json').read_text());cost['physical_attempts']=len(aa);dump(s/'cost.json',cost)
    dump(m/'FREEZE.json',dict(artifacts={str(p.relative_to(m)):sha_file(p) for p in m.rglob('*') if p.is_file() and p.name!='FREEZE.json'}))
    head=json.loads((s/'EXPORT_SUMMARY.json').read_text())
    for v in head['files'].values():v['sha256']=sha_file(s/v['path'])
    head['material_freeze_sha256']=b['material_freeze_sha256']=sha_file(m/'FREEZE.json');dump(s/'EXPORT_SUMMARY.json',head)
    summary,checks,_,_=score(m,s,b,count_tokens=len)
    assert summary['reused_old_replies']==1 and summary['new_reply_positions']==3
    assert len(checks)==4 and summary['physical_attempt_kinds']['terminal']==3
