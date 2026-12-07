from copy import deepcopy
import pytest

from metacom_pm.need_aware.adaptive_v1_data.public_sources import wildfeedback_index, WF_REVISION
from metacom_pm.need_aware.adaptive_v1_data.wildfeedback import reconcile_rows, candidate_rows, validate_release
from metacom_pm.need_aware.adaptive_v1_data.families import allocate
from metacom_pm.need_aware.adaptive_v1_data.supervision import bind_source_provenance, admit
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest


def fixture():
    rows=[dict(conversations=[{'from':'human','value':'Synthetic request '+str(i)}],
               chosen={'from':'gpt','value':'Synthetic released response '+str(i)},
               rejected={'from':'gpt','value':'Synthetic alternative '+str(i)}) for i in range(4)]
    index=wildfeedback_index(rows,revision=WF_REVISION)
    links=[dict(preference_row_index=i,matched_original_idx=[str(i)],component_exposure_overlap=False) for i in range(4)]
    originals=[dict(original_idx=str(i),incomplete_history_observed=False,exposure='not_in_recovered_screening_keys') for i in range(4)]
    return rows,index,links,originals


def test_unresolved_exposed_and_cross_source_components_never_enter_fit():
    rows,index,links,originals=fixture()
    links[1]['matched_original_idx']=[]
    links[2]['component_exposure_overlap']=True
    edges=[dict(a=index[0]['source_id'],b=index[1]['source_id'])]
    sources=reconcile_rows(index,links,originals,edges,check={'scope':'fixture'})
    allocation=allocate(sources,dev_count=0,fit_count=4)
    candidates=candidate_rows(rows,sources,allocation)
    assert len(candidates)==1 and candidates[0]['source_id']==index[3]['source_id']
    assert sources[0]['excluded_reasons']==sources[1]['excluded_reasons']
    cross=edges+[dict(a=index[3]['source_id'],b='existing-esconv-fixture')]
    blocked=reconcile_rows(index,links,originals,cross,check={})
    assert candidate_rows(rows,blocked,allocate(blocked,dev_count=0,fit_count=4))==[]


def test_original_key_closure_and_unchanged_source_target_with_distinct_owner():
    rows,index,links,originals=fixture();links[1]['matched_original_idx']=['0']
    sources=reconcile_rows(index,links,originals,[],check={'scope':'fixture'})
    assert sources[0]['family_id']==sources[1]['family_id']
    allocation=allocate(sources,dev_count=1,fit_count=2)
    candidates=candidate_rows(rows,sources,allocation)
    for c in candidates:
        offset=int(c['source_id'].rsplit(':',1)[1])
        assert c['response']==rows[offset]['chosen']['value']
        assert c['source_only'] and c['semantic_admission']=='pending' and 'rejected' not in c
        assert c['messages'][-1]['content']==rows[offset]['conversations'][-1]['value']
    c=bind_source_provenance(candidates,sources)[0]
    review=dict(candidate_id=c['candidate_id'],messages_sha256=digest(c['messages']),response_sha256=digest(c['response']),
                reviewer_kind='ai',reviewer_id='fixture',rationale='Synthetic fixture only.',verdict='qualified',
                material_error=False,complete=True,evidence_refs=['fixture'])
    fit,_=admit([c],[review],allocation)
    assert fit[0]['origin']['owner_id'].startswith('wildfeedback-original:')
    assert fit[0]['origin']['owner_id']!=fit[0]['origin']['source_id']
    assert fit[0]['pair_mask'] is False
    changed=dict(c,owner_id='another-owner')
    with pytest.raises(ValueError,match='owner'):bind_source_provenance([changed],sources)


def test_incomplete_history_or_missing_linkage_not_cleared():
    _,index,links,originals=fixture();originals[0]['incomplete_history_observed']=True
    sources=reconcile_rows(index,links,originals,[],check={})
    assert sources[0]['exposure']=='quarantined_component'
    with pytest.raises(ValueError,match='linkage'):reconcile_rows(index,links[:-1],originals,[],check={})


def test_split_metadata_must_match_pinned_release_and_all_train_rows():
    metadata=dict(pinned_repository={'response':{'id':'microsoft/WildFeedback','sha':WF_REVISION}},
        splits={'response':{'splits':[{'dataset':'microsoft/WildFeedback','config':'wildfeedback','split':'train'}]}},
        preference_info={'response':{'dataset_info':{'splits':{'train':{'num_examples':4}}},'partial':False}})
    validate_release(metadata,4)
    with pytest.raises(ValueError,match='row count'):validate_release(metadata,5)
    bad=deepcopy(metadata);bad['pinned_repository']['response']['sha']='wrong'
    with pytest.raises(ValueError,match='pinned'):validate_release(bad,4)
