from copy import deepcopy
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.norms import review_norms, validate_norm
from metacom_pm.need_aware.adaptive_v1_data.requests import build_requests
from test_nac_a_contracts import runtime


def fixture_bundle(tmp_path, split='dev'):
    root=tmp_path/'bundle'; root.mkdir(); task=runtime(root)
    norm=dict(task_id=task['task_id'], family_id='synthetic-family', origin_type='synthetic_fixture',
        stratum='fixture',variant_kind='native',required_goals=['Acknowledge the request to listen.'],
        necessary_facts=[],allowed_behavior_sets=[['listen']],hard_constraints=['No unsolicited plan.'],
        soft_preferences=[],meaningful_unknowns=[],evidence_refs=['synthetic-family:m0'],scope_judgement=[],
        applicability={},provenance=[dict(source_id='fixture')],annotation_kind='synthetic_fixture_review',
        status='verified',reviewer_ids=['fixture'],review_timestamp='fixture',reviewed_input_sha256=digest(task))
    for name,rows in [('runtime.private.jsonl',[task]),('norm.private.jsonl',[dict(norm,status='unknown')]),
        ('task_index.host.private.jsonl',[dict(task_id=task['task_id'],family_id='synthetic-family',split=split,norm_status='unknown')]),
        ('family_split.jsonl',[dict(family_id='synthetic-family',split=split)]),
        ('group.private.jsonl',[dict(family_id='synthetic-family',anchor_ids=[task['task_id']],contrast_edges=[])])]:
        put(root/name,rows,lines=True)
    seal(root,audiences={'runtime.private.jsonl':'B_runtime','history.json':'B_runtime'})
    path=tmp_path/'reviews.jsonl';put(path,[norm],lines=True)
    return root,path,task,norm


def test_review_and_controlled_groups_retain_split_and_hide_norm(tmp_path):
    bundle,reviews,task,norm=fixture_bundle(tmp_path)
    variants=[]
    for kind,query,behaviors in [('change','Please help me plan one next step.',['suggest','conditional']),
                                 ('keep','Please listen. My mug is blue.',['listen'])]:
        variants.append(dict(variant_id=kind,anchor_id=task['task_id'],anchor_input_sha256=digest(task),kind=kind,
            user_query=query,rationale='Explicit synthetic fixture contrast.',author_ids=['fixture'],
            norm_overrides=dict(required_goals=['Respond to the explicit current goal.'],allowed_behavior_sets=[behaviors]),
            status='verified',review_timestamp='fixture',comparable_behavior_ids=['practical_plan'],
            direction_or_allowed_sets=dict(a=['listen'],b=behaviors),confidence='fixture'))
    vpath=tmp_path/'variants.jsonl';put(vpath,variants,lines=True)
    out=tmp_path/'out';out.mkdir(); result=review_norms(bundle,reviews,vpath,out)
    assert result['complete_change_keep_groups']==1 and result['runtime_rows']==3
    assert all(r['split']=='dev' for r in readl(out/'task_index.host.private.jsonl'))
    assert verify(out)['files']['norm.private.jsonl']['audience']=='A_only'
    assert (bundle/'family_split.jsonl').read_bytes()==(out/'family_split.jsonl').read_bytes()
    requests=tmp_path/'requests';requests.mkdir()
    assert build_requests(out,'g_train_eval',requests)['logical_outputs']==6
    # Later source reviews preserve prior edit provenance and groups in a new seal.
    later=tmp_path/'later';later.mkdir();again=review_norms(out,reviews,None,later)
    assert again['controlled_variants']==2 and again['native_tasks']==1
    assert len(readl(later/'controlled_edits.private.jsonl'))==2
    assert (out/'manifest.json').exists() and verify(out)


@pytest.mark.parametrize('kind',['hash','owner','future_ref','control_promotion','no_behavior','no_review'])
def test_review_rejects_invalid_evidence_and_admission(tmp_path,kind):
    _,_,task,norm=fixture_bundle(tmp_path)
    if kind=='hash':task['user_query']='changed'
    if kind=='owner':task['owner_id']='someone-else'
    if kind=='future_ref':norm['evidence_refs'].append('synthetic-family:m999')
    if kind=='control_promotion':norm['applicability']['skill6_controls_verified']=True
    if kind=='no_behavior':norm['allowed_behavior_sets']=[]
    if kind=='no_review':norm['reviewer_ids']=[]
    with pytest.raises(ValueError):validate_norm(norm,task,'synthetic-family')


def test_variant_cannot_reassign_family(tmp_path):
    bundle,reviews,task,_=fixture_bundle(tmp_path)
    v=dict(variant_id='bad',anchor_id=task['task_id'],anchor_input_sha256=digest(task),kind='change',
        user_query='Please plan.',rationale='fixture',author_ids=['fixture'],norm_overrides={'family_id':'new-family'})
    path=tmp_path/'variants.jsonl';put(path,[v],lines=True);out=tmp_path/'out';out.mkdir()
    with pytest.raises(ValueError,match='override'):review_norms(bundle,reviews,path,out)


@pytest.mark.parametrize('bad_reference',[False,True])
def test_explicit_variants_can_contrast_without_forcing_native_direction(tmp_path,bad_reference):
    bundle,reviews,task,norm=fixture_bundle(tmp_path)
    def variant(identity,kind,query,compare=None):
        return dict(variant_id=identity,anchor_id=task['task_id'],anchor_input_sha256=digest(task),
            kind=kind,user_query=query,rationale='Synthetic explicit request change.',author_ids=['fixture'],
            norm_overrides={},status='verified',review_timestamp='fixture',
            comparable_behavior_ids=['fixture-help'],direction_or_allowed_sets={'fixture':True},
            confidence='fixture',mask_reason='Native request comparison unresolved.' if kind=='ambiguous' else None,
            compare_to_variant_id=compare)
    first=variant('listen','ambiguous','For now, please listen without advice.')
    second=variant('plan','change','For now, suggest a concrete next step.',
                   'not-created' if bad_reference else 'listen')
    path=tmp_path/'variants.jsonl';put(path,[first,second],lines=True)
    out=tmp_path/'out';out.mkdir()
    if bad_reference:
        with pytest.raises(ValueError,match='preceding variant'):review_norms(bundle,reviews,path,out)
        return
    review_norms(bundle,reviews,path,out)
    edges=readl(out/'group.private.jsonl')[0]['contrast_edges']
    assert edges[0]['mask_reason'] and edges[0]['kind']=='ambiguous'
    assert edges[1]['a']==edges[0]['b'] and edges[1]['a']!=task['task_id']
    assert edges[1]['evidence_refs'][0]=='current:'+edges[0]['b']
    # References to an earlier sealed edit survive a later additive review.
    later=tmp_path/'later';later.mkdir();v2=tmp_path/'later-variant.jsonl'
    put(v2,[variant('keep','keep','Please just listen; no advice this time.','listen')],lines=True)
    result=review_norms(out,reviews,v2,later)
    assert result['complete_change_keep_groups']==1 and result['controlled_variants']==3


def test_fit_memory_requests_match_available_resources(tmp_path):
    bundle,reviews,_,_=fixture_bundle(tmp_path,split='fit')
    out=tmp_path/'norms';out.mkdir();review_norms(bundle,reviews,None,out)
    request_dir=tmp_path/'requests';request_dir.mkdir()
    result=build_requests(out,'fit_memory',request_dir,split='fit')
    assert result['logical_outputs']==2 and result['run_authorized'] is False
    rows=readl(request_dir/'logical_requests.private.jsonl')
    assert {r['arm'] for r in rows}=={'L0','L1M'}
    with pytest.raises(ValueError,match='fit split'):
        build_requests(out,'fit_memory',tmp_path/'bad',split='dev')


def test_selected_requests_omit_old_tasks_but_keep_partial_exclusion(tmp_path):
    bundle,reviews,task,_=fixture_bundle(tmp_path,split='fit')
    variants=[]
    for identity,status in [('new','verified'),('partial','partial')]:
        variants.append(dict(variant_id=identity,anchor_id=task['task_id'],
            anchor_input_sha256=digest(task),kind='keep' if status=='verified' else 'ambiguous',
            user_query='Please listen to this '+identity+' synthetic fixture request.',
            rationale='Synthetic input selection fixture.',author_ids=['fixture'],norm_overrides={},
            status=status,review_timestamp='fixture',comparable_behavior_ids=['listen'],
            direction_or_allowed_sets={'a':['listen'],'b':['listen']},confidence='fixture',
            mask_reason='Unresolved synthetic condition.' if status=='partial' else None))
    path=tmp_path/'variants.jsonl';put(path,variants,lines=True)
    out=tmp_path/'norms';out.mkdir();review_norms(bundle,reviews,path,out)
    norms={r['task_id']:r for r in readl(out/'norm.private.jsonl')}
    selection=[tid for tid in norms if tid!=task['task_id']]
    all_out=tmp_path/'all';all_out.mkdir();build_requests(out,'fit_memory',all_out,split='fit')
    selected_out=tmp_path/'selected';selected_out.mkdir()
    receipt=build_requests(out,'fit_memory',selected_out,split='fit',task_ids=selection)
    assert receipt['selection_requested_tasks']==2 and receipt['logical_outputs']==2
    assert receipt['selection_task_ids_sha256']==digest(sorted(selection))
    assert readl(selected_out/'logical_requests.private.jsonl')==[
        r for r in readl(all_out/'logical_requests.private.jsonl') if r['task_id'] in selection]
    assert readl(selected_out/'excluded.private.jsonl')==[
        dict(task_id=tid,reason='norm_not_verified') for tid in selection if norms[tid]['status']=='partial']
    assert receipt['run_authorized'] is False


@pytest.mark.parametrize('bad',['empty','duplicate','unknown','not_list','not_string','limit','wrong_split'])
def test_explicit_request_selection_rejects_ambiguous_population(tmp_path,bad):
    bundle,_,task,_=fixture_bundle(tmp_path,split='fit')
    tid=task['task_id'];selection=[tid];limit=None;split='fit'
    if bad=='empty':selection=[]
    if bad=='duplicate':selection=[tid,tid]
    if bad=='unknown':selection=['missing-task']
    if bad=='not_list':selection=tid
    if bad=='not_string':selection=[None]
    if bad=='limit':limit=1
    if bad=='wrong_split':split='dev'
    out=tmp_path/'invalid';out.mkdir()
    with pytest.raises(ValueError,match='task selection'):
        build_requests(bundle,'g_train_eval',out,split=split,limit=limit,task_ids=selection)
    assert not list(out.iterdir())


def test_cli_null_selection_cannot_fall_back_to_all_tasks(tmp_path,monkeypatch):
    from metacom_pm.need_aware.adaptive_v1_data.cli import main
    bundle,_,_,_=fixture_bundle(tmp_path,split='fit')
    selection=tmp_path/'selection.json';put(selection,None)
    out=tmp_path/'requests'
    monkeypatch.setattr('sys.argv',['build_requests','--bundle',str(bundle),
        '--out',str(out),'--experiment','fit_memory','--split','fit','--task-ids',str(selection)])
    with pytest.raises(SystemExit) as error:main('build_requests')
    assert error.value.code==2 and not list(out.iterdir())
