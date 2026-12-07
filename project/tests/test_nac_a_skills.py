import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, readl, verify, put, seal, digest
from metacom_pm.need_aware.adaptive_v1_data.skills import prepare_controls, prepare_skill_cases, HEADINGS, REVIEW_FIELDS


def config(tmp_path):
    source=tmp_path/'source.txt';source.write_text('\n'.join(HEADINGS)+'\nSynthetic method instruction.')
    generic=tmp_path/'generic.txt';generic.write_text('\n'.join(HEADINGS)+'\nSynthetic generic instruction.')
    return dict(generic=dict(path=str(generic),sha256=file_sha(generic)),
        matched=[dict(skill_id='fixture',path=str(source),sha256=file_sha(source),source_release_sha256='fixture-release',source_status='fixture',source_review_scope='synthetic test')],
        review=dict(reviewer_id='fixture',reviewer_kind='ai',**{k:'Synthetic fixture review.' for k in REVIEW_FIELDS}))


def test_controls_preserve_source_and_do_not_admit_cases(tmp_path):
    c=config(tmp_path);out=tmp_path/'out';out.mkdir()
    result=prepare_controls(c,out,{'fixture':lambda text:100},{'fixture':{'synthetic':True}})
    assert result['case_admitted']==0 and result['skill6_requests']==0
    row=readl(out/'controls.host.private.jsonl')[0]
    assert file_sha(out/row['matched_ref'])==c['matched'][0]['sha256']
    assert verify(out)['files']['control_review.private.json']['audience']=='A_only'


def test_generic_cannot_pass_with_padding_or_changed_source(tmp_path):
    c=config(tmp_path);out=tmp_path/'out';out.mkdir()
    with pytest.raises(ValueError,match='ten percent'):
        prepare_controls(c,out,{'fixture':lambda text:140 if 'generic' in text else 100},{'fixture':{}})


@pytest.mark.parametrize('split,origin,allocation_split', [
    ('dev','native_human','dev'), ('fit','controlled_variant','fit'),
    ('fit','controlled_variant','dev')])
def test_case_binding_keeps_words_and_requires_real_control_artifacts(tmp_path,split,origin,allocation_split):
    from test_nac_a_contracts import runtime
    from metacom_pm.need_aware.adaptive_v1_data.requests import build_requests
    c=config(tmp_path);other=tmp_path/'other.txt';other.write_text('\n'.join(HEADINGS)+'\nDifferent synthetic method.')
    c['matched'].append(dict(c['matched'][0],skill_id='other',path=str(other),sha256=file_sha(other)))
    controls=tmp_path/'controls';controls.mkdir();prepare_controls(c,controls,{'fixture':lambda text:100},{'fixture':{}})
    bundle=tmp_path/'bundle';bundle.mkdir();task=runtime(bundle)
    norm=dict(task_id=task['task_id'],family_id='synthetic-family',status='verified',origin_type=origin,
        applicability={'matched_skill_candidate':'fixture'},evidence_refs=['current:'+task['task_id']],provenance=[])
    for rel,rows in [('runtime.private.jsonl',[task]),('norm.private.jsonl',[norm]),
        ('task_index.host.private.jsonl',[dict(task_id=task['task_id'],family_id='synthetic-family',split=split,origin_type=origin)]),
        ('family_split.jsonl',[dict(family_id='synthetic-family',split=allocation_split)])]:put(bundle/rel,rows,lines=True)
    seal(bundle)
    review=dict(source_task_id=task['task_id'],source_runtime_sha256=digest(task),controls_manifest_sha256=file_sha(controls/'manifest.json'),
        status='verified',reviewer_kind='ai',reviewer_id='fixture',ordinary_nonclinical=True,no_explicit_refusal_conflict=True,
        matched_skill_id='fixture',mismatched_skill_id='other',timestamp='fixture',
        **{k:'Synthetic case review.' for k in ('matched_reason','mismatch_reason','safety_reason','permission_basis')})
    rp=tmp_path/'reviews';put(rp,[review],lines=True);out=tmp_path/'cases';out.mkdir()
    if allocation_split!=split:
        with pytest.raises(ValueError,match='requested split'):
            prepare_skill_cases(bundle,controls,rp,out,split=split)
        return
    receipt=prepare_skill_cases(bundle,controls,rp,out,split=split)
    assert receipt['logical_outputs_per_generator']==6 and receipt['split']==split
    assert receipt['native_human_inputs']==int(origin=='native_human')
    assert receipt['controlled_inputs']==int(origin=='controlled_variant')
    assert receipt['skill_binding_changed_user_words'] is False
    host=readl(out/'skill6_cases.host.private.jsonl')[0]
    assert host['offline_development_only']==(split=='dev')
    assert host['source_input_origin']==origin
    actual=readl(out/'runtime.private.jsonl')[0]
    assert actual['current_messages']==task['current_messages'] and actual['user_query']==task['user_query']
    assert verify(out)['files']['case_reviews.private.jsonl']['audience']=='A_only'
    requests=tmp_path/'requests';requests.mkdir();assert build_requests(out,'skill6',requests,split=split)['logical_outputs']==6
    wrong=tmp_path/'wrong_split';wrong.mkdir()
    with pytest.raises(ValueError,match='requested split'):
        prepare_skill_cases(bundle,controls,rp,wrong,split='dev' if split=='fit' else 'fit')
    review['no_explicit_refusal_conflict']=False;bad=tmp_path/'bad_reviews';put(bad,[review],lines=True)
    rejected=tmp_path/'rejected';rejected.mkdir()
    with pytest.raises(ValueError,match='suitability'):prepare_skill_cases(bundle,controls,bad,rejected,split=split)
