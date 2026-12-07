import copy
import json
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, new_dir, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import validate_runtime, resolve, reader_rows
from metacom_pm.need_aware.adaptive_v1_data.families import allocate, components
from metacom_pm.need_aware.adaptive_v1_data.supervision import admit, bind_source_provenance


def runtime(tmp_path):
    put(tmp_path/'history.json',dict(owner_id='synthetic-owner',source_family='synthetic-family',messages=[dict(role='user',content='I tried walking; I did not find it helpful.')]))
    return dict(schema_version='nac-runtime-v1',task_id='synthetic-task',owner_id='synthetic-owner',cutoff=1,
        history_ref='history.json',history_sha256=file_sha(tmp_path/'history.json'),
        current_messages=[dict(role='user',content='Please listen.')],user_query='Please listen.',
        available_resource_catalog=dict(memory_available=True,skill_ids=[]),
        allowed_scope=dict(owner_id='synthetic-owner',cutoff=1,source_ids=['synthetic-family:m0'],revoked_source_ids=[],skill_ids=[]),
        budget=dict(max_evidence_expansions=1,max_pre_calls=2))


def test_history_uses_existing_resolver(tmp_path):
    row=runtime(tmp_path)
    records=resolve(row,'synthetic-family',tmp_path)
    assert len(records)==1 and records[0].speaker=='user'
    assert records[0].original_text.endswith('helpful.')


@pytest.mark.parametrize('field',['gold','expected','reference','chosen','rejected','future','review_score','variant_label'])
def test_nested_labels_rejected(tmp_path,field):
    row=runtime(tmp_path);row['available_resource_catalog'][field]=False
    with pytest.raises(ValueError):validate_runtime(row)


@pytest.mark.parametrize('kind',['owner','cutoff','revoked','skill','path','unknown_field'])
def test_scope_failures(tmp_path,kind):
    row=runtime(tmp_path)
    if kind=='owner':row['allowed_scope']['owner_id']='different'
    if kind=='cutoff':row['cutoff']=0
    if kind=='revoked':row['allowed_scope']['revoked_source_ids']=['synthetic-family:m0']
    if kind=='skill':row['available_resource_catalog']['skill_ids']=['unauthorized']
    if kind=='path':row['history_ref']='../escape.json'
    if kind=='unknown_field':row['extra']=True
    with pytest.raises(ValueError):resolve(row,'synthetic-family',tmp_path)


def test_transitive_family_closure_protects_all():
    rows=[dict(source_id='a',owner_id='one',fingerprints=['x'],derived_from=[],inherited_split='dev'),
          dict(source_id='b',owner_id='two',fingerprints=['x','y'],derived_from=[]),
          dict(source_id='c',owner_id='three',fingerprints=['y'],derived_from=[])]
    assert len(components(rows))==1
    result=allocate(rows,dev_count=0,fit_count=3)
    assert result[0]['split']=='locked' and len(result[0]['connected_ids'])==3


def test_inherited_fit_never_becomes_dev():
    rows=[dict(source_id='old',owner_id='one',inherited_split='fit'),dict(source_id='new',owner_id='two')]
    result=allocate(rows,dev_count=1,fit_count=0)
    assert {r['connected_ids'][0]:r['split'] for r in result}=={'old':'fit','new':'dev'}


def test_seal_detects_changes_and_put_never_overwrites(tmp_path):
    put(tmp_path/'a.json',{'synthetic':True});seal(tmp_path)
    assert verify(tmp_path)['no_run'] is True
    with pytest.raises(FileExistsError):put(tmp_path/'a.json',{})
    (tmp_path/'a.json').write_text('{}')
    with pytest.raises(ValueError):verify(tmp_path)


def test_jsonl_unicode_separators_are_content_not_record_boundaries(tmp_path):
    rows=[dict(text='Synthetic A\u2028B\u2029C\u0085D'),dict(text='Next record')]
    put(tmp_path/'rows.jsonl',rows,lines=True)
    assert readl(tmp_path/'rows.jsonl')==rows
    assert seal(tmp_path)['files']['rows.jsonl']['rows']==2
    assert verify(tmp_path)


def candidate_review():
    c=dict(candidate_id='fixture',task_id='t',family_id='f',split='fit',messages=[dict(role='user',content='Hello')],
           response='Hello there.',source_id='o',origin_type='synthetic_fixture',exposure='prior_fit')
    r=dict(candidate_id='fixture',response_sha256=digest(c['response']),messages_sha256=digest(c['messages']),
           reviewer_kind='ai',reviewer_id='synthetic',rationale='fixture',verdict='qualified',material_error=False,
           complete=True,evidence_refs=['o:m0'])
    return c,r


def test_supervision_reader_bridge_and_holdout_rejection():
    c,r=candidate_review();alloc=[dict(family_id='f',split='fit')]
    fit,_=admit([c],[r],alloc)
    assert reader_rows(fit,alloc)[0]['chosen']=='Hello there.'
    with pytest.raises(ValueError):reader_rows(fit,[dict(family_id='f',split='dev')])


def test_sealed_source_lineage_survives_admission_without_rewriting():
    c,r=candidate_review()
    source=dict(source_id='o',family_id='f',exposure='prior_fit',revision='fixture-revision',
                content_sha256=digest('fixture-source'),exposure_check={'scope':'fixture'})
    bound=bind_source_provenance([c],[source])
    fit,_=admit(bound,[r],[dict(family_id='f',split='fit')])
    assert fit[0]['chosen']==c['response'] and fit[0]['messages']==c['messages']
    assert fit[0]['origin']['source_revision']=='fixture-revision'
    assert fit[0]['origin']['source_content_sha256']==source['content_sha256']
    assert fit[0]['origin']['exposure_check']=={'scope':'fixture'}
    assert 'source_revision' not in c


@pytest.mark.parametrize('key,value', [('family_id','other'),('exposure','unknown'),
                                     ('source_revision','other'),('source_content_sha256','wrong')])
def test_source_lineage_rejects_reassigned_candidate(key,value):
    c,_=candidate_review()
    source=dict(source_id='o',family_id='f',exposure='prior_fit',revision='fixture-revision',
                content_sha256=digest('fixture-source'))
    c[key]=value
    with pytest.raises(ValueError):bind_source_provenance([c],[source])


@pytest.mark.parametrize('kind',['exposure','tampered_target','dev','reasonable_alternative'])
def test_admission_does_not_invent_truth(kind):
    c,r=candidate_review();cs=[c]
    if kind=='exposure':c['exposure']='legacy60_coordinates_unresolved'
    if kind=='tampered_target':c['response']='Changed after review'
    if kind=='dev':c['split']='dev'
    if kind=='reasonable_alternative':
        n=dict(c,candidate_id='n',response='Hi!',source_only=False);cs.append(n)
        r.update(strictly_worse_candidate_id='n',pair_rationale='not enough',alternative_is_reasonable=True)
    with pytest.raises(ValueError):admit(cs,[r],[dict(family_id='f',split='fit')])
