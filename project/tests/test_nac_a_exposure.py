from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import put, readl, seal, file_sha, verify
from metacom_pm.need_aware.adaptive_v1_data.exposure import duplicate_links, reconcile_exposure


def test_duplicate_exclusion_finds_long_near_copy_not_common_greeting():
    text=' '.join('word'+str(i) for i in range(160))
    native=lambda sid,t:dict(source_id=sid,messages=[dict(role='user',content=t)])
    links=duplicate_links([native('a',text),native('b',text+' slight update'),native('c','Hello there')])
    assert len(links)==1 and {links[0]['a'],links[0]['b']}=={'a','b'}


def test_reconciliation_preserves_old_seal_and_unrelated_fit(tmp_path,monkeypatch):
    inventory=tmp_path/'inventory';inventory.mkdir();bundle=tmp_path/'bundle';bundle.mkdir()
    sources=[dict(source_id='s'+str(i),owner_id='o'+str(i),derived_from=[]) for i in range(19)]
    put(inventory/'source_index.private.jsonl',sources,lines=True)
    put(inventory/'esconv_train.private.jsonl',[dict(source_id=r['source_id'],messages=[dict(role='user',content='synthetic '+r['source_id'])]) for r in sources],lines=True)
    seal(inventory)
    registry=tmp_path/'registry.jsonl'
    put(registry,[dict(audit_id=source+str(i),source=source,original_key='s'+str(i))
        for source,n in [('ESConv',18),('WildFeedback',30),('MSC',12)] for i in range(n)],lines=True)
    src=tmp_path/'source';src.write_text('synthetic fixture');forbidden=tmp_path/'forbidden';forbidden.write_text('')
    monkeypatch.setattr('metacom_pm.need_aware.adaptive_v1_data.exposure.ES_SHA',file_sha(src))
    config=tmp_path/'config.json';put(config,dict(inputs={
        'esconv':dict(path=str(src),sha256=file_sha(src)),
        'forbidden_owners':dict(path=str(forbidden),sha256=file_sha(forbidden))}))
    for rel,rows in {
        'family_split.jsonl':[dict(family_id='f'+str(i),connected_ids=['s'+str(i)],split='fit',reason='fixture',manifest_sha256='fixture') for i in range(19)],
        'task_index.host.private.jsonl':[dict(task_id='t'+str(i),family_id='f'+str(i),split='fit',source_id='s'+str(i)) for i in [0,18]],
        'runtime.private.jsonl':[dict(task_id='t'+str(i),history_ref='histories/h'+str(i)+'.json') for i in [0,18]],
        'norm.private.jsonl':[], 'group.private.jsonl':[],
        'native_candidates.private.jsonl':[dict(task_id='t'+str(i),family_id='f'+str(i),source_id='s'+str(i)) for i in [0,18]],
        'fit.private.jsonl':[dict(fit_id='kept',family_id='f18',chosen='Synthetic unaffected target.')],
        'reader_fit.private.jsonl':[dict(example_id='kept',source_family='f18',chosen='Synthetic unaffected target.')],
        'source_index.private.jsonl':[dict(r,family_id='f'+str(i),exposure='legacy60_coordinates_unresolved') for i,r in enumerate(sources)]
    }.items():put(bundle/rel,rows,lines=True)
    for i in [0,18]:put(bundle/f'histories/h{i}.json',dict(source_family='f'+str(i)))
    seal(bundle); before=file_sha(bundle/'manifest.json');fit_before=(bundle/'fit.private.jsonl').read_bytes()
    out=tmp_path/'out';out.mkdir();result=reconcile_exposure(bundle,inventory,registry,config,out)
    assert result['removed_rows']['runtime.private.jsonl']==1
    assert result['runtime_rows']==1 and result['blocked_families']==18
    assert readl(out/'family_split.jsonl')[0]['split']=='locked'
    assert (out/'fit.private.jsonl').read_bytes()==fit_before
    assert file_sha(bundle/'manifest.json')==before and verify(bundle)
    assert not (out/'histories/h0.json').exists() and (out/'histories/h18.json').exists()
