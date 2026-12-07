"""Synthetic diagnostic material only; no source dialogue or model calls."""
from copy import deepcopy
import json
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.attribution import prepare_attribution, validate_attribution_binding
from metacom_pm.need_aware.adaptive_v1_data.requests import build_requests
from metacom_pm.need_aware.runtime.requests import physical_identity


def source(tmp_path, *, split='dev'):
    from test_nac_a_contracts import runtime
    root=tmp_path/'source';root.mkdir();t=runtime(root);sid=t['allowed_scope']['source_ids'][0]
    norm=dict(task_id=t['task_id'],family_id='synthetic-family',origin_type='controlled_variant',stratum='support',
        variant_kind='fixture',required_goals=['Respect the request.'],necessary_facts=[],allowed_behavior_sets=[['listen']],
        hard_constraints=[],soft_preferences=[],meaningful_unknowns=[],evidence_refs=[sid],scope_judgement=[],
        applicability={},provenance=['synthetic'],annotation_kind='synthetic_ai',status='verified',
        reviewer_ids=['fixture'],review_timestamp='synthetic',reviewed_input_sha256=digest(t))
    state=dict(task_id=t['task_id'],observation_sha=digest(t),fast=dict(goal='Listen.',situation='A request to listen.',
        affect='unknown',need=['listen'],readiness='request received',constraints=[],gaps=[],unknowns=[]),slow_refs=[sid],
        claims=[dict(claim_id='c',subject='user',attribute='reported_experience',value='Walking was not helpful.',
                     assertion_kind='report',source_ids=[sid],report_order=0,event_time=None,
                     scope='this_diagnostic_request',validity='historical',relations=[])],
        source_status='source_reviewed_intervention',parser_status='authored_structured',model_id=None,version='nac-a-attribution-state-v1')
    plan=dict(task_id=t['task_id'],level='L1M',memory_refs=[sid],skill_ids=[],needs=['listen'],behavior_moves=['listen'],
        action_conditions=['Acknowledge the request without a new activity plan.'],avoid=['Do not prescribe walking.'],uncertain=[],
        route_features_sha=digest(t),decision_version='nac-a-attribution-plan-v1',reason_codes=['source_reviewed_intervention'],
        legal=True,fallback_reason=None,model_call_count=0)
    native=dict(logical_id='old-logical',g_id='synthetic-generator',messages=t['current_messages'],input_ids=[1,2],decode={'max_new_tokens':8})
    put(root/'legacy/native.json',native)
    base=dict(task_id=t['task_id'],runtime_sha256=digest(t),legacy_native_sha256=digest(native),logical_id='old-logical',
        model_input_sha256=physical_identity(native['g_id'],native['messages'],native['input_ids'],native['decode']),native_resource_refs=['legacy/native.json'])
    for name,rows in [('runtime.private.jsonl',[t]),('norm.private.jsonl',[norm]),('baseline_identity.host.private.jsonl',[base]),
        ('task_index.host.private.jsonl',[dict(task_id=t['task_id'],family_id='synthetic-family',split=split)]),
        ('family_split.jsonl',[dict(family_id='synthetic-family',split=split)])]:put(root/name,rows,lines=True)
    seal(root,audiences={'history.json':'B_runtime','legacy/native.json':'B_host_only'})
    review=dict(source_task_id=t['task_id'],runtime_sha256=digest(t),status='verified',reviewer_kind='ai',reviewer_id='fixture',
        timestamp='synthetic',source_reason='Synthetic source check.',evidence_ids=[sid],state=state,plan=plan,skill_resources={})
    return root,t,review


def build(tmp_path, root, review):
    rp=tmp_path/'review.jsonl';put(rp,[review],lines=True)
    out=tmp_path/'cases';out.mkdir();receipt=prepare_attribution(root,rp,out)
    return out,receipt


def test_cumulative_interventions_export_and_request_identity(tmp_path,monkeypatch):
    root,t,review=source(tmp_path);out,receipt=build(tmp_path,root,review)
    assert receipt['logical_new_finals']==4 and receipt['baseline_reuse_approved']==0
    case=readl(out/'attribution_cases.host.private.jsonl')[0];task=readl(out/'runtime.private.jsonl')[0]
    assert task['current_messages']==t['current_messages'] and task['task_id']!=t['task_id']
    assert case['arm_resources']['D_verified_plan']==case['arm_resources']['E_strong_G']
    payload=json.loads((out/case['payload_refs']['state']).read_text())
    assert payload['model_id'] is None and payload['observation_sha']==digest(task)
    req=tmp_path/'requests';req.mkdir();assert build_requests(out,'attribution',req)['logical_outputs']==4
    assert all(r['status']=='NOT_RUN' for r in readl(req/'logical_requests.private.jsonl'))
    from metacom_pm.need_aware.adaptive_v1_data.cli import main
    handoff=tmp_path/'export'
    monkeypatch.setattr('sys.argv',['make_handoff','--bundle',str(out),'--out',str(handoff)])
    main('make_handoff')
    assert not (handoff/'norm.private.jsonl').exists()
    assert not (handoff/'intervention_reviews.private.jsonl').exists()
    validate_attribution_binding(handoff,verify(handoff),task,[case])
    assert readl(handoff/'baseline_identity.host.private.jsonl')[0]['reuse_approved'] is False


@pytest.mark.parametrize('fault',['fit','input_sha','source_id','report_order','state_model','hidden_label','skill','illegal','calls','empty_plan','a_only_resource'])
def test_reject_invalid_intervention_before_sealing(tmp_path,fault):
    root,t,r=source(tmp_path,split='fit' if fault=='fit' else 'dev')
    if fault=='input_sha':r['runtime_sha256']='different'
    if fault=='source_id':r['state']['claims'][0]['source_ids']=['not-visible']
    if fault=='report_order':r['state']['claims'][0]['report_order']=1
    if fault=='state_model':r['state']['model_id']='pretend-prediction'
    if fault=='hidden_label':r['state']['fast']['gold']='private'
    if fault=='skill':r['plan']['skill_ids']=['not-permitted']
    if fault=='illegal':r['plan']['legal']=False
    if fault=='calls':r['plan']['model_call_count']=1
    if fault=='empty_plan':r['plan']['action_conditions']=[]
    if fault=='a_only_resource':r['skill_resources']={'fake':'norm.private.jsonl'}
    with pytest.raises(ValueError):build(tmp_path,root,r)
    assert not (tmp_path/'cases/manifest.json').exists()


def test_requests_require_payload_binding_not_just_verified_flag(tmp_path):
    root,t,r=source(tmp_path);out,_=build(tmp_path,root,r)
    manifest=verify(out);task=readl(out/'runtime.private.jsonl')[0];case=readl(out/'attribution_cases.host.private.jsonl')[0]
    bad=deepcopy(case);bad['arm_resources']['E_strong_G']=bad['arm_resources']['B_legal_evidence']
    with pytest.raises(ValueError,match='cumulative'):validate_attribution_binding(out,manifest,task,[bad])
    bad=deepcopy(case);bad['payload_sha256']['state']='changed'
    with pytest.raises(ValueError,match='resource'):validate_attribution_binding(out,manifest,task,[bad])
    req=tmp_path/'fit_requests';req.mkdir()
    with pytest.raises(ValueError,match='development-only'):build_requests(out,'attribution',req,split='fit')


def test_changed_review_gets_new_task_and_logical_ids(tmp_path):
    first=tmp_path/'first';first.mkdir();root,t,r=source(first);a,_=build(first,root,r)
    second=tmp_path/'second';second.mkdir();r2=deepcopy(r);r2['plan']['avoid'].append('No promises.')
    b,_=build(second,root,r2)
    assert readl(a/'runtime.private.jsonl')[0]['task_id']!=readl(b/'runtime.private.jsonl')[0]['task_id']


def test_baseline_native_mismatch_is_not_approved(tmp_path):
    root,t,r=source(tmp_path)
    base=readl(root/'baseline_identity.host.private.jsonl');base[0]['model_input_sha256']='wrong'
    # Create a new parent seal as a malformed synthetic input, preserving original.
    bad=tmp_path/'bad';bad.mkdir()
    for p in root.rglob('*'):
        if not p.is_file() or p.name=='manifest.json':continue
        rel=p.relative_to(root);(bad/rel).parent.mkdir(exist_ok=True)
        if p.name=='baseline_identity.host.private.jsonl':put(bad/rel,base,lines=True)
        else:(bad/rel).write_bytes(p.read_bytes())
    seal(bad,audiences={'history.json':'B_runtime','legacy/native.json':'B_host_only'})
    with pytest.raises(ValueError,match='native identity'):build(tmp_path,bad,r)
