"""Synthetic engineering fixtures only; never counted as research data."""
from dataclasses import replace
from copy import deepcopy
import json

import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, put, readl, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import resolve
from metacom_pm.need_aware.adaptive_v1_data.norms import review_norms
from metacom_pm.need_aware.adaptive_v1_data.controlled_history import prepare_history, variant_task_id
from metacom_pm.need_aware.data.contracts import RuntimeTask, text_hash
from metacom_pm.need_aware.data.history import HistoryResolver
from test_nac_a_norms import fixture_bundle


def history_variant(task, identity='changed', **extra):
    return dict(variant_id=identity,anchor_id=task['task_id'],anchor_input_sha256=digest(task),
        kind='change',user_query=task['user_query'],rationale='Synthetic previous reported result changes.',
        author_ids=['fixture'],norm_overrides={},status='verified',review_timestamp='fixture',
        comparable_behavior_ids=['reported_result'],direction_or_allowed_sets={'fixture':True},
        confidence='fixture',current_pair_invariant=True,history_edits=[dict(message_index=0,
            original_text_sha256=text_hash('I tried walking; I did not find it helpful.'),
            content='I tried walking and found it helpful this time.')],**extra)


def test_history_groups_preserve_current_and_scope_and_old_seals(tmp_path):
    bundle,reviews,task,_=fixture_bundle(tmp_path,split='fit')
    original=(bundle/'manifest.json').read_bytes()
    change=history_variant(task)
    keep=history_variant(task,'equivalent',compare_to_variant_id='changed')
    keep['kind']='keep';keep['history_edits'][0]['content']='Walking helped me on this occasion.'
    path=tmp_path/'variants';put(path,[change,keep],lines=True)
    out=tmp_path/'out';out.mkdir();receipt=review_norms(bundle,reviews,path,out)
    assert receipt['complete_change_keep_groups']==1
    assert receipt['controlled_history_variants']==2 and receipt['history_edges_with_fixed_current']==2
    tasks=readl(out/'runtime.private.jsonl');assert tasks[0]==task
    assert all(t['current_messages']==task['current_messages'] and t['allowed_scope']==task['allowed_scope'] for t in tasks)
    assert len({t['history_sha256'] for t in tasks})==3
    bindings=readl(out/'history_edit_bindings.host.private.jsonl')
    assert all(not b['observed_user_feedback'] for b in bindings)
    assert verify(out)['files']['history_edit_bindings.host.private.jsonl']['audience']=='A_only'
    assert all(verify(out)['files'][t['history_ref']]['audience']=='B_runtime' for t in tasks[1:])
    assert (out/'family_split.jsonl').read_bytes()==(bundle/'family_split.jsonl').read_bytes()
    assert (bundle/'manifest.json').read_bytes()==original and verify(bundle)
    # Same native source IDs in alternative evidence cannot collide in one resolver cache.
    resolver=HistoryResolver(out)
    native=RuntimeTask(task_id=task['task_id'],dataset_revision='fixture',split='train',
        persona_group=task['owner_id'],source_family='synthetic-family',history_ref=task['history_ref'],
        history_sha256=task['history_sha256'],cutoff=task['cutoff'],
        current_messages=task['current_messages'],user_query=task['user_query'],task_mode='generation')
    texts=[]
    for row in tasks:
        rec=resolver.resolve(replace(native,task_id=row['task_id'],history_ref=row['history_ref'],history_sha256=row['history_sha256']))[0]
        assert rec.source_id=='synthetic-family:m0';texts.append(rec.original_text)
    assert len(set(texts))==3
    # A later additive run can refer to a previously sealed historical variant.
    later=tmp_path/'later';later.mkdir()
    v=history_variant(task,'later',compare_to_variant_id='changed');v['kind']='keep'
    path2=tmp_path/'later_variants';put(path2,[v],lines=True)
    review_norms(out,reviews,path2,later)
    assert len(readl(later/'history_edit_bindings.host.private.jsonl'))==3
    assert readl(later/'group.private.jsonl')[0]['contrast_edges'][-1]['a']==variant_task_id(change)


@pytest.mark.parametrize('bad',['empty','duplicate','future','bool_index','hash','unchanged',
    'assistant','recent_context','context_mismatch','no_invariance','changed_current','unmasked_anchor'])
def test_history_edits_reject_unbound_or_conflicting_evidence(tmp_path,bad):
    bundle,_,task,_=fixture_bundle(tmp_path)
    v=history_variant(task);comparison=deepcopy(task);edited=deepcopy(task)
    if bad=='empty':v['history_edits']=[]
    if bad=='duplicate':v['history_edits']*=2
    if bad=='future':v['history_edits'][0]['message_index']=task['cutoff']
    if bad=='bool_index':v['history_edits'][0]['message_index']=False
    if bad=='hash':v['history_edits'][0]['original_text_sha256']='wrong'
    if bad=='unchanged':v['history_edits'][0]['content']='I tried walking; I did not find it helpful.'
    if bad=='assistant':
        # Resealed synthetic source fixture, not mutation of a research artifact.
        from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha
        obj=json.loads((bundle/'history.json').read_text());obj['messages'][0]['role']='assistant'
        put(bundle/'assistant.json',obj);task['history_ref']='assistant.json';task['history_sha256']=file_sha(bundle/'assistant.json')
    if bad=='recent_context':
        task['current_messages'].insert(0,dict(role='user',content='I tried walking; I did not find it helpful.'))
        edited=deepcopy(task);comparison=deepcopy(task)
    if bad=='context_mismatch':task['current_messages'].insert(0,dict(role='user',content='Not the history suffix.'))
    if bad=='no_invariance':v.pop('current_pair_invariant')
    if bad=='changed_current':edited['user_query']='Changed request'
    if bad=='unmasked_anchor':v['current_pair_invariant']=False
    out=tmp_path/'out';out.mkdir()
    with pytest.raises(ValueError):prepare_history(task,edited,'synthetic-family',v,comparison,bundle,out)
    assert not list(out.iterdir())


def test_controlled_current_may_be_established_only_on_masked_native_edge(tmp_path):
    bundle,reviews,task,_=fixture_bundle(tmp_path)
    a=history_variant(task,'a');a.update(kind='ambiguous',user_query='Would another walk fit my reported experience?',
        current_pair_invariant=False,mask_reason='Native goal was changed; no native direction assumed.')
    b=history_variant(task,'b',compare_to_variant_id='a');b['user_query']=a['user_query']
    b['history_edits'][0]['content']='Walking made me feel worse on that occasion.'
    path=tmp_path/'variants';put(path,[a,b],lines=True);out=tmp_path/'out';out.mkdir()
    review_norms(bundle,reviews,path,out)
    tasks=readl(out/'runtime.private.jsonl')
    assert tasks[1]['current_messages']==tasks[2]['current_messages']!=tasks[0]['current_messages']
    edges=readl(out/'group.private.jsonl')[0]['contrast_edges']
    assert edges[0]['mask_reason'] and edges[1]['a']==tasks[1]['task_id']
    assert not edges[1]['mask_reason']


def test_legal_projection_can_be_source_for_another_version_without_future_text(tmp_path):
    bundle,reviews,task,_=fixture_bundle(tmp_path)
    v=history_variant(task);path=tmp_path/'variants';put(path,[v],lines=True)
    out=tmp_path/'out';out.mkdir();review_norms(bundle,reviews,path,out)
    old=readl(out/'runtime.private.jsonl')[-1]
    new=deepcopy(old);new['task_id']='another-controlled-task'
    spec=history_variant(old);spec['history_edits'][0]['original_text_sha256']=resolve(old,'synthetic-family',out)[0].original_text_sha256
    spec['history_edits'][0]['content']='It helped a little on that occasion.'
    dest=tmp_path/'projection';dest.mkdir()
    prepare_history(old,new,'synthetic-family',spec,old,out,dest)
    records=resolve(new,'synthetic-family',dest)
    assert all(r.order<new['cutoff'] for r in records) and len(records)==1
