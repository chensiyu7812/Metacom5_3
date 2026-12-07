import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, readl, verify
from metacom_pm.need_aware.adaptive_v1_data.skills import prepare_controls, HEADINGS, REVIEW_FIELDS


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
