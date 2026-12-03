"""Safety-critical CPU contracts for fixed screening and matched natural data."""
from copy import deepcopy
from dataclasses import replace
import json
import pytest

from metacom_pm.need_aware.data import resource_scale as S,resource_scale_screen as C
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime.requests import physical_identity
from metacom_pm.need_aware.runtime import training as T
from metacom_pm.need_aware.agent import native_budget as NB
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.memory.writer import MemoryWriter,write_for_task
from test_need_aware_agent import runtime


def candidate(n,family):
    return dict(source_row=n,source_split='train',partition='fit',family_id=family,source_status='available',
        mcq_eligibility='eligible',direct_status='located_unique',categories={'sensitive_info':'False'},
        source_provided_response='A source reply.',query='question '+str(n),snippet_hash=str(n))


def test_sampling_reclaimed_fit_is_order_independent_and_protected_families_cannot_enter():
    rows=[candidate(i,'held' if i<3 else 'f'+str(i%3)) for i in range(18)]
    a,counts=S.ordered_candidates(rows,{'held'});b,_=S.ordered_candidates(list(reversed(rows)),{'held'})
    assert a==b and counts=={'protected_family':3}
    assert len({r['family_id'] for r in a[:3]})==3
    assert not any(r['family_id']=='held' for r in a)


def test_full_render_budget_preserves_reference_and_raises_on_unfittable_reference(tmp_path):
    task,resolver=runtime(tmp_path);store=write_for_task(resolver,MemoryWriter(),task)
    units=tuple(sorted(store.units,key=lambda u:u.order));packed=R.Packed(units,(),(),1)
    protected=[units[0].unit_id];firstblock=units[:2]
    budget=len(R.render(firstblock,'raw'))
    fixed,receipt=NB.enforce(packed,len,budget,protected=protected)
    assert protected[0] in {u.unit_id for u in fixed.units}
    assert fixed.tokens<=budget and receipt['removed_background_ids'] and receipt['proposal_tokens']==1
    with pytest.raises(ValueError):NB.enforce(packed,len,1,protected=protected)
    with pytest.raises(ValueError):NB.enforce(packed,len,budget,trim=False)


def screen_fixture():
    requests=[]
    for arm in ('N','C'):
        r=dict(task_id='t',arm='diag:'+arm,model_label='Qwen35',logical_id='t|diag:'+arm+'|Qwen35',
            g_id='bound-model',messages=[dict(role='user',content=arm)],input_ids=[ord(arm)],decode={'max_new_tokens':64})
        r['request_sha256']=physical_identity(r['g_id'],r['messages'],r['input_ids'],r['decode']);requests.append(r)
    gold=[dict(task_id='t',screen_rank=0,gold_choice_id='A')]
    def event(r,text,**kw):
        return dict(event='ATTEMPT_RESULT',**{k:r[k] for k in ('task_id','arm','model_label','logical_id','request_sha256')},
                    input_tokens=1,output_tokens=5,text=text,finish_reason='eos',plumbing=False,**kw)
    return requests,gold,event


def test_format_failure_missing_and_length_stop_never_count_as_n_wrong():
    req,gold,event=screen_fixture();yes=event(req[1],'Final Answer: A')
    for no in [None,event(req[0],'A'),dict(event(req[0],'Final Answer: B'),finish_reason='length',output_tokens=64)]:
        result,summary=C.score_records(req,gold,[yes]+([no] if no else []))
        assert not result[0]['priority_memory_signal']
        assert summary['all']['tasks']==1
    result,_=C.score_records(req,gold,[event(req[0],'Final Answer: B'),yes])
    assert result[0]['priority_memory_signal'] and not result[0]['sufficient_evidence_gold']
    eos_at_cap=dict(event(req[0],'Final Answer: B'),output_tokens=64)
    result,_=C.score_records(req,gold,[eos_at_cap,yes])
    assert result[0]['N']['cap_reached'] and not result[0]['N']['length_truncated']


def test_screen_refuses_other_request_or_plumbing_and_first_result_wins():
    req,gold,event=screen_fixture();yes=event(req[1],'Final Answer: A')
    for wrong in [dict(yes,request_sha256='unbound'),dict(yes,model_label='other'),dict(yes,plumbing=True)]:
        with pytest.raises(ValueError):C.score_records(req,gold,[wrong])
    no=event(req[0],'Final Answer: B')
    result,s=C.score_records(req,gold,[no,event(req[0],'Final Answer: A'),yes])
    assert result[0]['priority_memory_signal'] and s['successful_attempts_including_retries']==3
    changed=deepcopy(req);changed[0]['messages'][0]['content']='changed'
    with pytest.raises(ValueError):C.score_records(changed,gold,[])


def pair_fixture():
    p=dict(base_task_id='t',owner_id='pm2:1',family_id='f')
    g=dict(task_id='t',official_reply='The original source reply.',source_row=1,source_record_sha256='r',
        official_reply_sha256='a',source_history_sha256='h',source_spans=[])
    m=dict(task_id='t',original_target_allowed=True,reference_complete=True,condition='Cn',
        native={'max_sequence_tokens':8200},native_evidence_tokens=8100,messages=[dict(role='user',content='history and request')],
        source_ids=['u'],reference_source_ids=['u'],messages_sha256='m')
    return p,g,m,dict(m,condition='C',native={'max_sequence_tokens':500}),dict(task_id='t',priority_memory_signal=True)


def test_matched_targets_group_order_and_missing_retrieval_target_withholding():
    p,g,m,c,s=pair_fixture();one,clean=C.pair_rows(p,g,m,c,s,'audit')
    assert one['chosen']==clean['chosen'] and one['group_id']==clean['group_id']==one['example_id']==clean['example_id']
    assert one['native']!=clean['native'] and one['messages']==clean['messages']  # fixture; source differences carry no label
    T.validate_fit_rows([one]);T.validate_fit_rows([clean])
    with pytest.raises(ValueError):C.pair_rows(p,g,dict(m,original_target_allowed=False,reference_complete=False),c,s,'audit')
    with pytest.raises(ValueError):C.pair_rows(p,g,m,c,dict(s,priority_memory_signal=False),'audit')


def test_gclean_uses_existing_sft_objective_without_pair_loss():
    torch=pytest.importorskip('torch');a=torch.tensor(8.);b=torch.tensor(-1.);c=torch.tensor(-3.)
    assert 'Gclean' in T.READER_METHODS
    args=dict(weight=10.,margin=1.,n_valid=1)
    assert T.reader_step_loss(a,4.,b,c,method='Gclean',**args)==T.reader_step_loss(a,4.,b,c,method='G1',**args)==2.
    assert T.reader_step_loss(a,4.,b,c,method='G2',**args)>2.


def test_compiler_rejects_pre_screen_audit_and_unobserved_first500(tmp_path):
    roots=[tmp_path/x for x in ('prepared','retrieval','scores')]
    for root in roots:
        root.mkdir();(root/'MANIFEST.json').write_text('{"artifacts":{}}')
    prepared,retrieval,scores=roots;psha=C.sha_file(prepared/'MANIFEST.json')
    prior=tmp_path/'prior.json';prior.write_text(json.dumps(dict(prepared_manifest_sha256=psha,phase='pre_screen',withheld_task_ids=['known_bad'])))
    audit=tmp_path/'audit.json';audit.write_text(json.dumps(dict(prepared_manifest_sha256=psha,phase='pre_screen',decision='proceed_screening_only')))
    args=dict(prepared=prepared,retrieval=retrieval,scores=scores,audit=audit,out=tmp_path/'out',pre_screen_audit=prior,scope='first500')
    with pytest.raises(ValueError,match='source audit'):C.compile_pairs(**args)
    audit.write_text(json.dumps(dict(prepared_manifest_sha256=psha,phase='post_screen',decision='proceed_with_filters',screen_scores_manifest_sha256=C.sha_file(scores/'MANIFEST.json'))))
    (scores/'SUMMARY.json').write_text(json.dumps(dict(prepared_manifest_sha256=psha,first500={'arms':{'N':{'observed':0},'C':{'observed':0}}})))
    (retrieval/'SUMMARY.json').write_text(json.dumps(dict(prepared_manifest_sha256=psha)))
    with pytest.raises(ValueError,match='fixed screening stage'):C.compile_pairs(**args)
    assert not (tmp_path/'out').exists()
