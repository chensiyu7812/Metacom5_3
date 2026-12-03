import copy
import json
from pathlib import Path
import pytest

from metacom_pm.need_aware.data.resource_learning import (mcq_eligibility,new_output,
    exposure_registry,validate_training,make_runtime)
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.resource_learning import (score_rows,paired_cluster,
    holm,arm_summary,power_scenarios,summarize)


def source_row():
    return dict(incorrect_answers='["b","c","d"]',correct_answer='a',
                user_query='{"role":"user","content":"Question?"}',persona_id='7')


def test_bad_public_rows_are_explicit_exclusions():
    row=source_row();assert mcq_eligibility(row)=='eligible'
    row['incorrect_answers']='';assert mcq_eligibility(row)=='unparseable_source'
    row['incorrect_answers']='["b","c"]';assert mcq_eligibility(row)=='not_four_options'
    row['incorrect_answers']='["A","c","d"]';assert mcq_eligibility(row)=='duplicate_option'


def test_preserve_existing_and_runtime_filter_owner_hash(tmp_path):
    with pytest.raises(FileExistsError):new_output(tmp_path)
    raw=tmp_path/'raw.json';raw.write_text(json.dumps(dict(metadata=dict(persona_id=7,total_messages=3),
        chat_history=[dict(role='system',content='HIDDEN_PERSONA_CANARY'),dict(role='user',content='My own history'),dict(role='assistant',content='A reply')])) )
    x=dict(task_id='rl-train-1',source_split='train',owner_id='pm2:7',history_id='family')
    task,gold=make_runtime(source_row(),x,dict(path=str(raw),sha256=sha_file(raw)),tmp_path/'runtime')
    assert task.cutoff==3
    projection=(tmp_path/'runtime'/task.history_ref).read_text()
    assert 'HIDDEN_PERSONA_CANARY' not in projection
    records=HistoryResolver(tmp_path/'runtime').resolve(task)
    assert [r.order for r in records]==[1,2]
    changed=task.to_dict();changed['persona_group']='pm2:8'
    with pytest.raises(ValueError):HistoryResolver(tmp_path/'runtime').resolve(changed)
    (tmp_path/'runtime'/task.history_ref).write_text(projection+' ')
    with pytest.raises(ValueError):HistoryResolver(tmp_path/'runtime').resolve(task)


def test_exposure_reads_input_manifests_not_scores(tmp_path):
    runtime=tmp_path/'old/runtime';runtime.mkdir(parents=True)
    (runtime/'tasks.jsonl').write_text(json.dumps({'persona_group':'pm2:1','task_id':'old'})+'\n')
    evaluation=tmp_path/'old/evaluation';evaluation.mkdir()
    (evaluation/'tasks.jsonl').write_text('this file must not be opened')
    new=tmp_path/'resource_learning_20261202/runtime';new.mkdir(parents=True)
    (new/'tasks.jsonl').write_text(json.dumps({'persona_group':'pm2:2'})+'\n')
    assert exposure_registry(tmp_path)['owners']==['pm2:1']


def test_pairs_cannot_lose_anchor_or_cross_owner():
    a=dict(example_id='a',group_id='g',owner_id='o',split='fit',messages=[],chosen='yes',rejected='no',pair_mask=True,
           source_type='L2',anchor='a',source_ids=['s'],verification={'accepted':True})
    b=dict(a,example_id='b',anchor='b',chosen='no',rejected='yes')
    assert validate_training([a,b])['examples']==2
    with pytest.raises(ValueError):validate_training([a])
    with pytest.raises(ValueError):validate_training([a,dict(b,owner_id='other')])
    with pytest.raises(ValueError):validate_training([a,dict(b,split='tune')])
    with pytest.raises(ValueError):validate_training([a,dict(b,chosen='<|im_end|>')])
    with pytest.raises(ValueError):validate_training([
        dict(a,source_type='L1',group_id='a',family_id='same',pair_mask=False,rejected=None),
        dict(b,source_type='L1',group_id='b',family_id='same',pair_mask=False,rejected=None,owner_id='another',split='tune')])


def evaluation():
    return [dict(task_id=str(i),gold_choice_id='A',family_id='owner'+str(i//2),owner_id='owner'+str(i//2),split='diag') for i in range(8)]


def test_strict_scoring_denominators_and_separate_nonexecution():
    p=[dict(task_id='0',arm_id='A',status='completed',raw_output='Final Answer: A'),
       dict(task_id='1',arm_id='A',status='completed',raw_output='Reasoning\nFinal Answer: A'),
       dict(task_id='2',arm_id='A',status='technical_failure')]
    s=score_rows(p,evaluation(),['A']);r=arm_summary(s)
    assert r['fixed_n']==8 and r['executed_n']==3 and r['not_run_n']==5
    assert r['correct_n']==1 and r['fixed_denominator_bounds']==[1/8,6/8]
    assert s[1]['outcome']=='format_failure' and s[2]['outcome']=='technical_failure'
    with pytest.raises(ValueError):score_rows(p+p[:1],evaluation(),['A'])
    with pytest.raises(ValueError):score_rows(p,[dict(evaluation()[0],split='formal')],['A'])


def test_cluster_signflip_uses_four_owners_not_eight_questions():
    p=[dict(task_id=str(i),arm_id=a,status='completed',raw_output='Final Answer: '+('A' if a=='B' else 'B'))
       for i in range(8) for a in ['B','E']]
    scored=score_rows(p,evaluation(),['B','E']);r=paired_cluster(scored,'B','E',replicates=200)
    assert r['delta']==1 and r['ci95']==[1,1] and r['clusters']==4
    assert r['p_value']==2/16
    # The swapped contrast reverses sign, not its two-sided significance.
    rev=paired_cluster(scored,'E','B',replicates=200)
    assert rev['delta']==-1 and rev['p_value']==r['p_value']
    scored[0]['correct']=None
    r=paired_cluster(scored,'B','E',replicates=200)
    assert r['complete_pairs']==7 and r['fixed_delta_bounds']==[7/8,1]
    assert holm([.01,.04])==[.02,.04]
    assert holm([.03,None])==[.06,None]


def test_power_is_scenario_only_with_actual_cluster_sizes():
    p=power_scenarios(evaluation())['diag']
    assert p['clusters']==4 and p['tasks']==8 and p['measured_icc'] is None
    assert p['cluster_sizes']==[2,2,2,2]
    with pytest.raises(ValueError):power_scenarios([dict(evaluation()[0],split='formal')])


def test_dselect_protocol_failures_lengths_and_unknown_metadata():
    ev=[dict(r,split='select') for r in evaluation()]
    preds=[dict(task_id='0',arm_id='method:A',status='completed',raw_output='Final Answer: A',finish_reason='length',output_tokens=64),
        dict(task_id='1',arm_id='method:A',status='completed',raw_output='explanation',finish_reason='eos',output_tokens=65),
        dict(task_id='2',arm_id='method:A',status='completed',raw_output='Final Answer: B')]
    result=summarize(score_rows(preds,ev,['method:A','method:E','method:B']),['method:A','method:E','method:B'])
    out=result['partitions']['select']['reader_protocol_64']['G0']['metrics']
    assert out['format_failure_rate_completed']==1/3
    assert out['length_metadata_missing_n']==1 and out['length_truncation_rate_known']==1/2
    assert out['over_64_token_n']==1
    assert result['partitions']['select']['reader_protocol_64']['G2']['metrics']['not_run_n']==8
    assert result['partitions']['select']['comparisons'][0]['comparison']=='method:B-method:E'


def test_native_cap_repair_preserves_reference_and_whole_background():
    from types import SimpleNamespace
    from metacom_pm.need_aware.data.resource_learning_diagnostics import cap_background
    from metacom_pm.need_aware.memory.reader import Packed,render
    from metacom_pm.need_aware.agent.arms import NotEvaluable
    units=tuple(SimpleNamespace(unit_id=str(i),order=i,speaker='user' if i%2==0 else 'assistant',
        speaker_label='user' if i%2==0 else 'assistant',original_text=('REFERENCE' if i<2 else 'BACKGROUND')*8) for i in range(6))
    packed=Packed(units,tuple(str(i) for i in range(6)),(),6)
    cap=len(render(units[:4],'raw'))
    fixed,receipt=cap_background(packed,{'0','1'},len,cap)
    assert fixed.units==units[:4] and packed.units==units
    assert receipt['removed_background_ids']==['4','5'] and receipt['actual_native_tokens']<=cap
    with pytest.raises(NotEvaluable):cap_background(packed,{str(i) for i in range(6)},len,cap)
