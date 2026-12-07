from copy import deepcopy
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.norms import review_norms, validate_norm
from metacom_pm.need_aware.adaptive_v1_data.requests import build_requests
from test_nac_a_contracts import runtime


def fixture_bundle(tmp_path):
    root=tmp_path/'bundle'; root.mkdir(); task=runtime(root)
    norm=dict(task_id=task['task_id'], family_id='synthetic-family', origin_type='synthetic_fixture',
        stratum='fixture',variant_kind='native',required_goals=['Acknowledge the request to listen.'],
        necessary_facts=[],allowed_behavior_sets=[['listen']],hard_constraints=['No unsolicited plan.'],
        soft_preferences=[],meaningful_unknowns=[],evidence_refs=['synthetic-family:m0'],scope_judgement=[],
        applicability={},provenance=[dict(source_id='fixture')],annotation_kind='synthetic_fixture_review',
        status='verified',reviewer_ids=['fixture'],review_timestamp='fixture',reviewed_input_sha256=digest(task))
    for name,rows in [('runtime.private.jsonl',[task]),('norm.private.jsonl',[dict(norm,status='unknown')]),
        ('task_index.host.private.jsonl',[dict(task_id=task['task_id'],family_id='synthetic-family',split='dev',norm_status='unknown')]),
        ('family_split.jsonl',[dict(family_id='synthetic-family',split='dev')]),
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
