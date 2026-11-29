import copy
import json
from dataclasses import replace
import pytest
from metacom_pm.need_aware.data.contracts import RuntimeTask,digest,text_hash
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.runtime_isolation import export
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.system_v2 import DIMENSIONS,validate_rating,paired,aggregate


def fixture_task(tmp_path):
    runtime=tmp_path/'old';runtime.mkdir()
    p=runtime/'history.json';p.write_text(json.dumps(dict(owner_id='owner',source_family='family',messages=[
        dict(role='system',content='HIDDEN_PERSONA_CANARY gold=C who=others'),
        dict(role='user',content='My friend likes tea.'),dict(role='assistant',content='Understood.'),
        dict(role='user',content='FUTURE_CANARY')])) )
    t=RuntimeTask('t','revision','train','owner','family','history.json',sha_file(p),3,[],'What did my friend like?','generation')
    return runtime,t


def test_runtime_projection_preserves_original_coordinates_and_excludes_canaries(tmp_path):
    runtime,t=fixture_task(tmp_path);old=p=runtime/'history.json';old_bytes=p.read_bytes()
    out=tmp_path/'new';report=export(runtime,{'tasks.jsonl':[t]},out)
    new=RuntimeTask.from_dict(json.loads((out/'runtime/tasks.jsonl').read_text()))
    r=HistoryResolver(out/'runtime').resolve(new)
    assert [x.order for x in r]==[1,2] and [x.source_id for x in r]==['family:m1','family:m2']
    assert all(x.speaker in ('user','assistant') for x in r)
    joined=''.join(f.read_text() for f in (out/'runtime').rglob('*') if f.is_file())
    assert 'CANARY' not in joined and 'gold' not in joined and 'who' not in joined
    assert old.read_bytes()==old_bytes and report['legal_evidence_equal']
    with pytest.raises(FileExistsError):export(runtime,{'tasks.jsonl':[t]},out)
    obj=json.loads((out/'runtime'/new.history_ref).read_text());obj['messages'][0]['gold']='A'
    (out/'runtime'/new.history_ref).write_text(json.dumps(obj))
    bad=replace(new,history_sha256=sha_file(out/'runtime'/new.history_ref))
    with pytest.raises(ValueError,match='unexpected message'):HistoryResolver(out/'runtime').resolve(bad)


def test_shorter_or_future_prefix_must_get_own_file(tmp_path):
    root,t=fixture_task(tmp_path);out=tmp_path/'new';export(root,{'tasks.jsonl':[t]},out)
    new=RuntimeTask.from_dict(json.loads((out/'runtime/tasks.jsonl').read_text()))
    for cutoff in (2,4):
        with pytest.raises(ValueError,match='exactly this task prefix'):HistoryResolver(out/'runtime').resolve(replace(new,cutoff=cutoff))


def test_semantic_unknown_and_score_extremes_are_not_trace_success():
    def rating(value):return dict(reply_sha256=text_hash('reply'),reviewer_id='test-only',method='ai_assisted_single_review',
        dimensions={k:dict(status=value,evidence='synthetic testing only') for k in DIMENSIONS})
    assert validate_rating(rating('pass'),'reply')=='pass'
    assert validate_rating(rating('fail'),'reply')=='fail'
    assert validate_rating(rating('unknown'),'reply')=='unknown'
    bad=rating('pass');bad['dimensions']['fact_correctness']['evidence']=''
    with pytest.raises(ValueError):validate_rating(bad,'reply')
    for value,want in [('pass',1.),('fail',0.),('unknown',0.)]:
        rr=[dict(task_id=str(i),turn=0,arm='a',owner=str(i//2),history_family=str(i//2),source='PM60',status='completed',
                 semantic_success=value,reviewed=value!='unknown',end_to_end_s=1.,first_visible_s=None) for i in range(6)]
        result=aggregate(rr)['PM60/a'];assert result['planned_success_lower']==want
        if value=='unknown':assert result['resolved']==0 and result['resolved_success'] is None


def test_pairing_respects_same_tasks_and_unknowns():
    rows=[]
    for i,vals in enumerate([('fail','pass'),('pass','fail'),('unknown','pass'),('pass','pass')]):
        for a,v in zip(('fixed','self'),vals):rows.append(dict(task_id=str(i),turn=0,arm=a,source='PM60',owner=str(i),history_family=str(i),status='completed',semantic_success=v))
    r=paired(rows,'PM60','fixed','self')
    assert r['complete_pairs']==4 and r['resolved_pairs']==3 and r['repairs']==r['regressions']==1
    assert r['difference_bounds_complete']==[-.25,.25]
