"""CPU-only synthetic automation tests; these are not real model results."""
import copy,importlib.util,json
from pathlib import Path
from types import SimpleNamespace
import pytest
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import write_json,write_jsonl,sha_file
from metacom_pm.need_aware.evaluation.system_v2 import POLICY


def module(name):
    p=Path(__file__).parents[1]/'scripts/need_aware'/f'{name}.py'
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def test_paired_latency_uses_same_complete_tasks_and_keeps_missing():
    m=module('analyze_system_seal');rows=[]
    for i,vals in enumerate([(10.,8.),(20.,12.),(None,3.),(4.,2.)]):
        for arm,v in zip(('fixed','self'),vals):
            rows.append(dict(task_id=str(i),turn=0,arm=arm,source='PM60',owner=str(i//2),history_family=str(i//2),
                status='failed' if (i,arm)==(3,'self') else 'completed',end_to_end_s=v))
    r=m.paired_cost(rows,'PM60','fixed','self','end_to_end_s')
    assert (r['planned_pairs'],r['complete_pairs'],r['paired_measurements'],r['missing_pair_measurements'])==(4,3,2,1)
    assert r['paired_mean_delta']==-5 and r['reduction_of_paired_mean']==pytest.approx(1/3)
    assert r['clusters']==1 and r['cluster_ci95_delta'] is None and not r['quality_noninferiority_established']


def test_recorded_launcher_is_parsed_without_executing(tmp_path):
    m=module('watch_system_seal');p=tmp_path/'RUN.sh'
    p.write_text("#!/bin/bash\nexec bwrap -- x --approval '/tmp/approval with spaces.json'\n")
    assert m.find_approval({},tmp_path)==Path('/tmp/approval with spaces.json')
    assert m.find_approval({'approval':'/a'},tmp_path)==Path('/a')
    p.write_text('echo malicious; python x --approval a --approval b')
    with pytest.raises(ValueError):m.find_approval({},tmp_path)


def fixture_approval(tmp_path):
    m=module('watch_system_seal');caps=dict(max_physical_calls=544,max_gpu_seconds=9859,per_model_gpu_seconds=9859,
        max_model_loads_per_model=1,max_retries_total=40)
    manifest=dict(executor_checkout_head='code',counts=dict(terminals=408,control_calls=96),caps=caps)
    a=dict(side='A',executor=dict(head='code'),data=dict(bundle_sha256='bundle'),
        execution=dict(manifest_sha256=digest(manifest),runtime_sha256='runtime',g_id='G',caps_in_manifest=caps),evaluation=dict(policy_sha256='policy'))
    ap=tmp_path/'A.json';write_json(ap,a)
    b=dict(side='B',executor=a['executor'],data=a['data'],execution=a['execution'],A_receipt_sha256=sha_file(ap))
    bp=tmp_path/'B.json';write_json(bp,b)
    approval=dict(protocol='naa-system-approval-v1',authorized=True,manifest_sha256=digest(manifest),bundle_sha256='bundle',
        executor_checkout_head='code',runtime_sha256='runtime',g_id='G',models=['Qwen35'],max_physical_calls=544,
        max_gpu_seconds=9859,max_model_loads=1,prerun_receipts=dict(a=dict(path=str(ap),sha256=sha_file(ap)),b=dict(path=str(bp),sha256=sha_file(bp))))
    return m,a,b,approval,manifest,ap,bp


def test_actual_B_concurrence_is_required_not_old_receipt(tmp_path):
    m,a,b,approval,manifest,ap,bp=fixture_approval(tmp_path)
    assert m.check_prerun(approval,a,manifest,sha_file(ap))['b']['side']=='B'
    b['data']={'bundle_sha256':'old bundle'};write_json(bp,b);approval['prerun_receipts']['b']['sha256']=sha_file(bp)
    with pytest.raises(ValueError,match='common package'):m.check_prerun(approval,a,manifest,sha_file(ap))
    b['data']=a['data'];b.pop('A_receipt_sha256');write_json(bp,b);approval['prerun_receipts']['b']['sha256']=sha_file(bp)
    with pytest.raises(ValueError,match='evaluation'):m.check_prerun(approval,a,manifest,sha_file(ap))


def test_larger_GPU_budget_and_wrong_model_rejected(tmp_path):
    m,a,b,approval,manifest,ap,bp=fixture_approval(tmp_path)
    approval['max_gpu_seconds']=10001
    with pytest.raises(ValueError,match='cap'):m.check_prerun(approval,a,manifest,sha_file(ap))
    approval['max_gpu_seconds']=9859;approval['models']=['Gemma4']
    with pytest.raises(ValueError,match='approved package'):m.check_prerun(approval,a,manifest,sha_file(ap))


@pytest.mark.parametrize('key,old_value',[('max_gpu_seconds',10000),('max_physical_calls',550),
    ('max_model_loads',2),('max_retries_total',46),('per_model_gpu_seconds',10000)])
def test_old_envelope_never_transfers_to_relaunch(tmp_path,key,old_value):
    m,a,b,approval,manifest,ap,bp=fixture_approval(tmp_path)
    approval[key]=old_value
    with pytest.raises(ValueError,match='remaining scope'):m.check_prerun(approval,a,manifest,sha_file(ap))


def test_old_stopped_event_cannot_be_received_by_new_package(tmp_path):
    m=module('watch_system_seal');manifest={'new':'manifest'}
    config=dict(manifest=str(tmp_path/'new'),bundle=str(tmp_path/'bundle'))
    marker=dict(manifest=str(tmp_path/'old'),bundle=config['bundle'],export=str(tmp_path/'export'))
    with pytest.raises(ValueError,match='manifest path'):m.check_event(config,marker,manifest)
    marker['manifest']=config['manifest']
    write_json(tmp_path/'export/EXPORT_SUMMARY.json',dict(manifest_sha256='old-manifest'))
    with pytest.raises(ValueError,match='another manifest'):m.check_event(config,marker,manifest)


def test_campaign_cost_retains_failure_without_combining_replies(tmp_path):
    m=module('watch_system_seal');prior=tmp_path/'prior.json'
    old=dict(physical_attempts=6,gpu_wall_including_load_teardown=140.6139477728866,model_loads=1)
    write_json(prior,dict(cost=old,include_in_scientific_comparisons=False,source_files_sha256={}))
    config=dict(prior_technical_run=dict(path=str(prior),sha256=sha_file(prior)),original_campaign_caps=dict(
        physical_attempts=550,gpu_wall_including_load_teardown=10000,model_loads=2))
    current=dict(physical_attempts=504,gpu_wall_including_load_teardown=5000,model_loads=1)
    m.campaign_cost(config,current,tmp_path)
    r=json.loads((tmp_path/'CAMPAIGN_COST.json').read_text())
    assert r['total']['physical_attempts']==510 and r['total']['gpu_wall_including_load_teardown']==pytest.approx(5140.6139477728866)
    assert not r['first_launch_scientific_comparison'] and not r['budget_violations']


def test_relaunch_comparison_allows_only_identity_and_remaining_caps():
    m=module('verify_system_relaunch')
    old=dict(utc='old',executor_checkout_head='old',caps=dict(max_physical_calls=550,max_gpu_seconds=10000,
        per_model_gpu_seconds=10000,max_model_loads_per_model=2,max_retries_total=46,input_cap=12000),
        positions=[dict(position=str(i),model_input_sha256='original') for i in range(504)],positions_sha256='positions',
        model_order=['Qwen35'],versions={},decode=dict(control=8,reply=384),scope_sha256='old')
    new=copy.deepcopy(old);new.update(utc='new',executor_checkout_head=m.FIX,caps=dict(old['caps'],**m.REMAINING))
    new['scope_sha256']=digest({k:new[k] for k in ('positions_sha256','model_order','caps','versions')})
    assert m.compare_manifests(old,new)['positions']==504
    for change in ('input','decode','cap'):
        bad=copy.deepcopy(new)
        if change=='input':bad['positions'][0]['model_input_sha256']='changed'
        elif change=='decode':bad['decode']['reply']=128
        else:bad['caps']['input_cap']=16000
        with pytest.raises(ValueError):m.compare_manifests(old,bad)


def test_analysis_preserves_unknown_and_does_not_invent_reviews(tmp_path):
    m=module('analyze_system_seal');seal=tmp_path/'seal';score=tmp_path/'score';mat=tmp_path/'material'
    write_json(mat/'FREEZE.json',dict(synthetic_test_only=True))
    tasks=[dict(task_id='t',owner='o',source='PM60')]
    write_jsonl(mat/'runtime/tasks.private.jsonl',tasks);write_jsonl(mat/'runtime/episodes.private.jsonl',[])
    rows=[];checks=[];arms=['fixed_B1','base_self_select']
    for arm in arms:
        cid='test-'+arm
        rows.append(dict(cell_id=cid,task_id='t',arm=arm,turn=0,status='completed',output='synthetic',trace=dict(decision=dict(arm='STOP'))))
        checks.append(dict(cell_id=cid,task_id='t',arm=arm,turn=0,status='completed',source='PM60',owner='o',history_family='f',
            reviewed=False,semantic_success='unknown',resource_review={},end_to_end_s=1.,first_visible_s=None))
    write_jsonl(seal/'rows.jsonl',rows);write_jsonl(seal/'attempts.jsonl',[])
    export=dict(final=True,result_kind='model',files={'results':dict(path='rows.jsonl',sha256=sha_file(seal/'rows.jsonl')),
        'attempts':dict(path='attempts.jsonl',sha256=sha_file(seal/'attempts.jsonl'))})
    write_json(seal/'EXPORT_SUMMARY.json',export);write_jsonl(score/'checks.private.jsonl',checks)
    write_json(score/'SUMMARY.json',dict(result_kind='model',run_id='synthetic-test',input_sha256=dict(
        seal=sha_file(seal/'EXPORT_SUMMARY.json'),material=sha_file(mat/'FREEZE.json')),cells={},cost={},cost_checks={}))
    write_jsonl(score/'blind60.private.jsonl',[dict(packet_id='X',reply_sha256='synthetic',evaluation_spec={})])
    out=tmp_path/'analysis';m.run(SimpleNamespace(sealed=seal,score=score,material=mat,out=out))
    result=json.loads((out/'SUMMARY.json').read_text())
    assert result['semantic_reviewed']==0 and result['semantic_unknown']==2
    assert result['paired'][0]['quality']['resolved_pairs']==0
    template=json.loads((out/'blind_review_template.private.jsonl').read_text())
    assert template['reviewer_id'] is None and template['not_a_completed_review']
    export['result_kind']='plumbing';write_json(seal/'EXPORT_SUMMARY.json',export)
    with pytest.raises(ValueError,match='real sealed model'):m.run(SimpleNamespace(sealed=seal,score=score,material=mat,out=tmp_path/'reject'))
