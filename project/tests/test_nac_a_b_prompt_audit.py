import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, new_dir, put, seal
from metacom_pm.need_aware.adaptive_v1_data.b_prompt_audit import audit_stage
from metacom_pm.rl1v3.semcap.identity import SAME_AGENT_NOTE, IMPORTED_HUMAN


def fixture(tmp_path, *, extra_plan=False):
    rt=new_dir(tmp_path/'rt');stage=new_dir(tmp_path/'stage')
    task=dict(task_id='t',history_sha256='fixture')
    put(rt/'runtime.private.jsonl',[task],lines=True)
    texts={'C_skill':'matched method','D_memory_skill':'matched method','E_memory_generic':'generic method','F_memory_mismatched':'alternative method'}
    arms=['A_context','B_memory',*texts]
    resources={a:[a+'.txt'] if a in texts else [] for a in arms}
    for a,text in texts.items():(rt/(a+'.txt')).write_text(text+'\n')
    put(rt/'skill6_cases.host.private.jsonl',[dict(task_id='t',arm_resources=resources)],lines=True);seal(rt)
    rsha=file_sha(rt/'manifest.json')
    identity=[dict(task_id='t',runtime_package_manifest_sha256=rsha,runtime_sha256=digest(task),history_sha256='fixture',situation=IMPORTED_HUMAN)]
    requests=[]
    for a in arms:
        parts=[]
        if a!='A_context':parts+=['rule state']
        if a not in ('A_context','C_skill'):parts+=['fixed memory']
        if a in texts:parts+=[texts[a]]
        if extra_plan and a=='E_memory_generic':parts+=['extra hidden plan']
        parts+=['current request']
        msgs=[dict(role='system',content=SAME_AGENT_NOTE),dict(role='assistant',content='Source supporter'),dict(role='user',content='\n\n'.join(parts))]
        requests.append(dict(logical_id=a,task_id='t',kind='final',arm=a+':final',messages=msgs,
            messages_sha256=digest(msgs),input_ids=[1,2],input_ids_sha256=digest([1,2]),decode={'max':5},g_id='mock'))
    put(stage/'requests.private.jsonl',requests,lines=True)
    put(stage/'MANIFEST.json',dict(requests_file='requests.private.jsonl',requests_sha256=file_sha(stage/'requests.private.jsonl')))
    put(stage/'STAGE.json',dict(code_head='fixture',provenance={'a_runtime_manifest_sha256':rsha}))
    return stage,rt,identity


def test_separates_shared_source_error_primary_delivery_and_secondary_scaffold(tmp_path):
    stage,rt,identity=fixture(tmp_path)
    r=audit_stage(stage,rt,identity,skill6=True,chat_ids=lambda m:[1,2],count_tokens=lambda t:len(t.split()))
    assert r['source_frame_conflicts']['same_agent_system']==6
    assert r['source_frame_conflicts']['native_imported_assistant']==6
    c=r['skill_comparisons'][0]
    assert c['primary_nonmethod_equal'] and c['all_decode_equal'] and not c['c_minus_method_equals_a']


def test_detects_extra_nonmethod_change_and_native_id_mismatch(tmp_path):
    stage,rt,identity=fixture(tmp_path,extra_plan=True)
    r=audit_stage(stage,rt,identity,skill6=True)
    assert not r['skill_comparisons'][0]['primary_nonmethod_equal']
    with pytest.raises(ValueError,match='tokenizer'):audit_stage(stage,rt,identity,chat_ids=lambda m:[9])
