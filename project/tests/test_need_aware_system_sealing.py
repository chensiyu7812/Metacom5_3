"""Synthetic CPU interface fixtures; never model-capability evidence."""
import copy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from metacom_pm.need_aware.data.contracts import RuntimeTask,digest,text_hash,EvidenceRecord
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.runtime_isolation import export
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,DIMENSIONS,cell_id
from metacom_pm.need_aware.agent.companion import History


def scorer():
    path=Path(__file__).parents[1]/'scripts/need_aware/score_system_v2.py'
    spec=importlib.util.spec_from_file_location('system_score_under_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_physical_attempt_binding_and_cost_overrun_are_disclosed():
    mod=scorer();cid='c';request='request';reply='synthetic'
    cells={cid:dict(arm='base_self_select')}
    attempts=[dict(attempt_id='a',cell_id=cid,run_id='test',result_kind='model',kind='terminal',
        request_sha256=request,reply_sha256=text_hash(reply),status='completed')]
    rows={cid:dict(attempt_ids=['a'],status='completed',request_sha256=request,output=reply)}
    cost=dict(run_id='test',result_kind='model',physical_attempts=1,gpu_wall_including_load_teardown=12000.1,model_loads=1)
    report=mod.verify_attempts(rows,cost,attempts,cells,'test')
    assert report['budget_violations']==['gpu_wall_including_load_teardown_over_effective_cap']
    lower={**cost,'gpu_wall_including_load_teardown':10000.1,'effective_caps':dict(max_physical_calls=550,max_gpu_seconds=10000,max_model_loads_per_model=2,max_attempts_per_request=2)}
    assert mod.verify_attempts(rows,lower,attempts,cells,'test')['budget_violations']
    bad=copy.deepcopy(attempts);bad[0]['reply_sha256']='wrong'
    with pytest.raises(ValueError,match='successful physical attempt'):mod.verify_attempts(rows,cost,bad,cells,'test')
    bad=copy.deepcopy(attempts);bad[0]['result_kind']='plumbing'
    with pytest.raises(ValueError,match='plumbing'):mod.verify_attempts(rows,cost,bad,cells,'test')
    bad=copy.deepcopy(rows);bad[cid]['attempt_ids']=[]
    with pytest.raises(ValueError):mod.verify_attempts(bad,cost,attempts,cells,'test')


def test_actual_persisted_bytes_and_own_arm_exchange(tmp_path):
    mod=scorer();task=dict(owner='o',history_family='f',user_turns=['Remember tea.','What drink?'])
    path=tmp_path/'history.jsonl';h=History('o',path=path,source_family='f')
    rows={}
    for turn,reply in enumerate(['Understood.','Tea.']):
        h.add('user',task['user_turns'][turn]);h.add('assistant',reply)
        rows[cell_id('t','fixed',turn)]=dict(output=reply)
    row=dict(trace=dict(history_file='history.jsonl',history_head=h.head(),events=[
        dict(event='history_read',source_ids=['o:live:0'],source_hashes=[text_hash('Remember tea.')])]))
    c=dict(task_id='t',arm='fixed',turn=1)
    mod.verify_writeback(task,c,row,rows,tmp_path,{'h':dict(path='history.jsonl')})
    rows[cell_id('t','fixed',0)]['output']='Other arm reply'
    with pytest.raises(ValueError,match='own-arm'):mod.verify_writeback(task,c,row,rows,tmp_path,{'h':dict(path='history.jsonl')})
    with pytest.raises(ValueError,match='original legal source'):
        mod.verify_sources(task,dict(trace=dict(events=[dict(event='history_read',source_ids=['hidden'],source_hashes=['hash'])])),{})


def test_j06_source_coordinates_are_not_renumbered_as_original():
    record=EvidenceRecord('id','owner','family','s',0,'user','U_unknown_supporter_identity',None,'text',text_hash('text'),
        dict(source_session_id='s',source_rank=2,source_turn_index=4,original_turn_index=9,char_start=0,char_end=4))
    assert record.order==0 and record.coordinates['original_turn_index']==9
    with pytest.raises(ValueError):
        EvidenceRecord(**{**record.to_dict(),'coordinates':{**record.coordinates,'source_session_id':'foreign'}})


def test_cpu_sealing_end_to_end_unknown_extremes_and_tamper(tmp_path):
    mod=scorer();old=tmp_path/'old';old.mkdir()
    hp=old/'h.json';write_json(hp,dict(owner_id='o',source_family='f',messages=[
        dict(role='system',content='HIDDEN_CANARY'),dict(role='user',content='I like tea.')]))
    rt=RuntimeTask('t','r','train','o','f','h.json',sha_file(hp),2,[],'What drink?','generation')
    mat=tmp_path/'material';export(old,{'tasks.jsonl':[rt]},mat)
    nt=json.loads((mat/'runtime/tasks.jsonl').read_text())
    task=dict(task_id='t',owner='o',history_family='f',source='PM60',task=nt,runtime_root=str(mat/'runtime'),cutoff=2,available_skill_ids=[])
    write_jsonl(mat/'runtime/tasks.private.jsonl',[task]);write_jsonl(mat/'runtime/episodes.private.jsonl',[])
    specs=[dict(task_id='t',requirements=[],prohibitions=[],personal_fact_references=[])]
    write_jsonl(mat/'evaluation/specs.private.jsonl',specs);write_json(mat/'evaluation/POLICY.json',POLICY)
    cells=[dict(cell_id=cell_id('t',a),task_id='t',arm=a,turn=0,source='PM60',owner='o',history_family='f') for a in ('fixed_B1','base_self_select')]
    write_jsonl(mat/'evaluation/cells.private.jsonl',cells)
    write_jsonl(mat/'evaluation/blind30_selection.private.jsonl',[dict(task_id='t',arms=['fixed_B1','base_self_select'],blind_pair_id='test')])
    write_json(mat/'FREEZE.json',dict(artifacts={str(p.relative_to(mat)):sha_file(p) for p in mat.rglob('*') if p.is_file() and p.name!='FREEZE.json'}))
    sealed=tmp_path/'seal';rows=[];attempts=[]
    for c in cells:
        output='Tea.';aid=c['cell_id']+'-attempt';request='request:'+c['cell_id']
        events=[dict(event=n,task_id='t',reply_sha256=text_hash(output)) for n in ('need_understood','reply_emitted','history_appended','followup_ready')]
        rows.append({**c,'run_id':'test-fixture','result_kind':'model','status':'completed','output':output,
            'request_sha256':request,'trace':dict(events=events,decision=dict(arm='MS')),'attempt_ids':[aid],
            'end_to_end_s':1.,'first_visible_s':None,'truncated':False})
        attempts.append(dict(attempt_id=aid,cell_id=c['cell_id'],run_id='test-fixture',result_kind='model',kind='terminal',
            status='completed',request_sha256=request,reply_sha256=text_hash(output)))
    write_jsonl(sealed/'results.jsonl',rows);write_jsonl(sealed/'attempts.jsonl',attempts)
    write_json(sealed/'cost.json',dict(run_id='test-fixture',result_kind='model',physical_attempts=2,gpu_wall_including_load_teardown=0.,model_loads=0))
    write_json(sealed/'manifest.json',dict(synthetic_test_only=True))
    summary=dict(final=True,result_kind='model',run_id='test-fixture',material_freeze_sha256=sha_file(mat/'FREEZE.json'),policy_sha256=digest(POLICY),
        manifest_sha256=sha_file(sealed/'manifest.json'),execution_code_sha='synthetic-fixture-only',
        files={key:dict(path=f,sha256=sha_file(sealed/f)) for key,f in [('results','results.jsonl'),('attempts','attempts.jsonl'),('cost','cost.json'),('manifest','manifest.json')]})
    write_json(sealed/'EXPORT_SUMMARY.json',summary)
    mod.run(SimpleNamespace(material=str(mat),sealed=str(sealed),out=str(tmp_path/'unknown'),ratings=None))
    report=json.loads((tmp_path/'unknown/SUMMARY.json').read_text())
    assert all(v['resolved']==0 and v['planned_success_lower']==0 and v['planned_success_upper']==1 for v in report['cells'].values())
    for value,want in [('pass',1.),('fail',0.)]:
        rp=tmp_path/(value+'.jsonl')
        write_jsonl(rp,[dict(cell_id=c['cell_id'],reply_sha256=text_hash('Tea.'),method='ai_assisted_single_review',reviewer_id='synthetic_test_only',
            dimensions={k:dict(status=value,evidence='synthetic fixture only') for k in DIMENSIONS},items={}) for c in cells])
        mod.run(SimpleNamespace(material=str(mat),sealed=str(sealed),out=str(tmp_path/value),ratings=str(rp)))
        report=json.loads((tmp_path/value/'SUMMARY.json').read_text())
        assert all(v['resolved_success']==want for v in report['cells'].values())
    summary['result_kind']='plumbing';write_json(sealed/'EXPORT_SUMMARY.json',summary)
    with pytest.raises(ValueError,match='real model seal'):
        mod.run(SimpleNamespace(material=str(mat),sealed=str(sealed),out=str(tmp_path/'reject'),ratings=None))
    summary['result_kind']='model';write_json(sealed/'EXPORT_SUMMARY.json',summary)
    (sealed/'results.jsonl').write_text('tamper')
    with pytest.raises(ValueError,match='hash changed'):
        mod.run(SimpleNamespace(material=str(mat),sealed=str(sealed),out=str(tmp_path/'reject2'),ratings=None))
