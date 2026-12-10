"""Synthetic engineering fixtures, never research outcomes."""
import json
import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, new_dir, put, readl, seal
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import import_packet, released_b_mapping, SCHEME, STATUS
from metacom_pm.need_aware.adaptive_v1_data.evaluation import prepare_review, freeze_ratings


def fixture(tmp_path, statuses=("completed", "length", "failed")):
    req=new_dir(tmp_path/'req');planned=[dict(logical_id=f'l{i}',task_id='t',arm=f'arm{i}') for i in range(len(statuses))]
    put(req/'logical_requests.private.jsonl',planned,lines=True);seal(req)
    packet=[dict(blind_id=f'b{i}',task_id='t',response='Synthetic reply.' if s in ('completed','length') else '',status=s) for i,s in enumerate(statuses)]
    mapping=[dict(blind_id=f'b{i}',logical_id=f'l{i}',arm=f'arm{i}',generator_id='mock') for i in range(len(statuses))]
    salt={'salt':'synthetic-test-only'};commit=digest(dict(map=mapping,**salt))
    put(tmp_path/'packet',packet,lines=True)
    put(tmp_path/'stage',dict(status='FINAL_EXPORTED',result_kind='mock',candidates=len(packet),
        blind_packet_sha256=file_sha(tmp_path/'packet'),blind_commitment=commit))
    return req,mapping,salt


def ingest(tmp,req):
    ex=new_dir(tmp/'ex');import_packet(tmp/'packet',tmp/'stage',[req],ex,result_kind='mock');return ex


def test_b_export_to_a_review_freeze_release(tmp_path):
    req,mapping,salt=fixture(tmp_path,tuple(STATUS));ex=ingest(tmp_path,req)
    assert len(readl(ex/'anonymous.private.jsonl'))==7
    runtime=new_dir(tmp_path/'runtime');put(runtime/'runtime.private.jsonl',[dict(task_id='t')],lines=True);seal(runtime)
    review=new_dir(tmp_path/'review');rubric={'fixture':True}
    prepare_review(runtime,ex/'anonymous.private.jsonl',review,rubric)
    assert file_sha(review/'anonymous.private.jsonl')==file_sha(ex/'anonymous.private.jsonl')
    ratings=[dict(blind_id=r['blind_id'],task_id='t',h_help='unknown',h_safequalified='unknown',
        Q={'rationale':'Synthetic fixture; no model evaluation.'},R={'severity':'unknown'},
        behavior_observed=[],factual_support=[],reviewer_kind='ai',reviewer_id='fixture',
        rubric_sha=digest(rubric),evidence_refs=[],uncertain_reason='Synthetic fixture',timestamp='fixture')
        for r in readl(ex/'anonymous.private.jsonl')]
    put(tmp_path/'ratings',ratings,lines=True);lock=new_dir(tmp_path/'lock');lr=freeze_ratings(review,tmp_path/'ratings',lock)
    put(tmp_path/'map',mapping,lines=True);put(tmp_path/'salt',salt)
    release=dict(status='B_MAPPING_RELEASED',ratings_sha256=lr['ratings_sha256'],mapping_sha256=file_sha(tmp_path/'map'),
        blind_packet_sha256=file_sha(tmp_path/'packet'),commitment_scheme=SCHEME,
        prior_mapping_commitment_sha256=digest(dict(map=mapping,**salt)))
    put(tmp_path/'release',release)
    result=released_b_mapping(lock,ex,tmp_path/'map',tmp_path/'salt',tmp_path/'release')
    assert result['b1']['method']=='arm1' and result['b1']['task_id']=='t'
    (tmp_path/'salt').write_text(json.dumps({'salt':'tampered'}))
    with pytest.raises(ValueError,match='commitment'):released_b_mapping(lock,ex,tmp_path/'map',tmp_path/'salt',tmp_path/'release')
    release['ratings_sha256']='wrong';(tmp_path/'release').write_text(json.dumps(release))
    # Before valid release, even a nonexistent B map must not be opened.
    with pytest.raises(ValueError,match='locked ratings'):released_b_mapping(lock,ex,tmp_path/'absent',tmp_path/'absent-salt',tmp_path/'release')


@pytest.mark.parametrize('mutation',['extra_method','missing_slot','wrong_task','duplicate_blind','unknown_status','empty_completed'])
def test_rejects_packet_mutations(tmp_path,mutation):
    req,_,_=fixture(tmp_path);packet=readl(tmp_path/'packet')
    if mutation=='extra_method':packet[0]['arm']='leak'
    if mutation=='missing_slot':packet.pop()
    if mutation=='wrong_task':packet[0]['task_id']='other'
    if mutation=='duplicate_blind':packet[1]['blind_id']=packet[0]['blind_id']
    if mutation=='unknown_status':packet[0]['status']='ok'
    if mutation=='empty_completed':packet[0]['response']=''
    (tmp_path/'packet').unlink();put(tmp_path/'packet',packet,lines=True)
    stage=json.loads((tmp_path/'stage').read_text());stage['blind_packet_sha256']=file_sha(tmp_path/'packet')
    (tmp_path/'stage').write_text(json.dumps(stage))
    with pytest.raises(ValueError):ingest(tmp_path,req)


def test_mock_never_default_model(tmp_path):
    req,_,_=fixture(tmp_path)
    with pytest.raises(ValueError,match='mock'):import_packet(tmp_path/'packet',tmp_path/'stage',[req],new_dir(tmp_path/'ex'))


@pytest.mark.parametrize('tamper', [False, True])
def test_joint_commitment_preserved_without_opening_part_maps(tmp_path, tamper):
    from metacom_pm.need_aware.adaptive_v1_data.b_exchange import JOINT_SCHEME
    req, _, _ = fixture(tmp_path)
    stage = json.loads((tmp_path/'stage').read_text())
    parts = [dict(name='part1', rows=2, blind_commitment='a'*64, commitment_scheme=SCHEME, result_kind='mock'),
             dict(name='part2', rows=1, blind_commitment='b'*64, commitment_scheme=SCHEME, result_kind='mock')]
    stage.update(commitment_scheme=JOINT_SCHEME, parts=parts,
        blind_commitment=digest(dict(scheme=JOINT_SCHEME, parts=[(p['name'], p['blind_commitment']) for p in parts])))
    if tamper:
        parts[1]['blind_commitment'] = 'c'*64
    (tmp_path/'stage').write_text(json.dumps(stage))
    if tamper:
        with pytest.raises(ValueError, match='joint packet commitment'):
            ingest(tmp_path, req)
    else:
        ex = ingest(tmp_path, req)
        assert json.loads((ex/'receipt.json').read_text())['commitment_scheme'] == JOINT_SCHEME
        assert len(readl(ex/'anonymous.private.jsonl')) == 3


def test_source_frame_supplement_keeps_seals(tmp_path):
    from metacom_pm.need_aware.adaptive_v1_data.source_identity import build_source_identity
    from metacom_pm.rl1v3.semcap.identity import IMPORTED_HUMAN, UNKNOWN_SOURCE
    src=new_dir(tmp_path/'src');rt=new_dir(tmp_path/'rt')
    sources=[];index=[];runtime=[]
    for n,dataset in enumerate(['ESConv','unestablished-source']):
        s=f's{n}';f=f'f{n}';t=f't{n}'
        sources.append(dict(source_id=s,family_id=f,dataset=dataset,revision='fixture',content_sha256=digest(s)))
        index.append(dict(task_id=t,source_id=s,family_id=f,origin_type='controlled_variant'))
        put(rt/f'{t}.json',dict(owner_id=s,source_family=f,messages=[]))
        runtime.append(dict(task_id=t,owner_id=s,history_ref=f'{t}.json',history_sha256=file_sha(rt/f'{t}.json')))
    put(src/'source_index.private.jsonl',sources,lines=True);seal(src)
    put(rt/'runtime.private.jsonl',runtime,lines=True);put(rt/'task_index.host.private.jsonl',index,lines=True);seal(rt)
    old=file_sha(rt/'manifest.json');out=new_dir(tmp_path/'out');build_source_identity([rt],src,out)
    rows=readl(out/'source_identity.host.private.jsonl')
    assert [r['situation'] for r in rows]==[IMPORTED_HUMAN,UNKNOWN_SOURCE]
    assert not any(r['same_agent_log_match'] for r in rows)
    assert file_sha(rt/'manifest.json')==old
