"""Synthetic lineage migration: exact content retention and protected-split refusal."""
from copy import deepcopy
import json
import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import resolve
from metacom_pm.need_aware.adaptive_v1_data.lineage import link_unreviewed_fit


def fixture(tmp_path, fault=None):
    from test_nac_a_contracts import runtime
    b=tmp_path/'bundle';b.mkdir();base=runtime(b)
    tasks=[];norms=[];index=[];sources=[];allocation=[];groups=[];candidates=[]
    for k in ('a','b','unrelated'):
        family='fixture-family-'+k;owner='fixture-owner-'+k;sid='fixture-source-'+k
        split='dev' if k=='unrelated' or (fault=='dev' and k=='b') else 'fit'
        task=deepcopy(base);task.update(task_id='task-'+k,owner_id=owner,history_ref='history-'+k+'.json')
        task['allowed_scope'].update(owner_id=owner,source_ids=[family+':m0'])
        # A family-like token in literal dialogue must never be rewritten.
        history=dict(owner_id=owner,source_family=family,messages=[dict(role='user',content='Synthetic literal '+family)])
        put(b/task['history_ref'],history);task['history_sha256']=file_sha(b/task['history_ref']);tasks.append(task)
        norms.append(dict(task_id=task['task_id'],family_id=family,status='verified' if fault=='norm' and k=='a' else 'unknown',reviewer_ids=[],evidence_refs=[family+':m0']))
        index.append(dict(task_id=task['task_id'],family_id=family,source_id=sid,split=split,origin_type='controlled_variant' if fault=='controlled' and k=='a' else 'native_human'))
        sources.append(dict(source_id=sid,owner_id=owner,family_id=family,fingerprints=[],derived_from=[]))
        allocation.append(dict(family_id=family,connected_ids=[sid],split=split))
        groups.append(dict(family_id=family,anchor_ids=[task['task_id']],contrast_edges=[dict(kind='keep')] if fault=='group' and k=='a' else [],status='pending'))
        candidates.append(dict(candidate_id='candidate-'+k,task_id=task['task_id'],family_id=family,source_id=sid,split=split,messages=history['messages'],response='Unchanged synthetic target.'))
    for name,rows in [('runtime.private.jsonl',tasks),('norm.private.jsonl',norms),('task_index.host.private.jsonl',index),('source_index.private.jsonl',sources),('family_split.jsonl',allocation),('group.private.jsonl',groups),('native_candidates.private.jsonl',candidates),('fit.private.jsonl',[dict(family_id='fixture-family-a')] if fault=='fit_target' else [])]:
        put(b/name,rows,lines=True)
    seal(b,audiences={t['history_ref']:'B_runtime' for t in tasks})
    guard=tmp_path/'guard';guard.mkdir();f=guard/'forbidden_owners.private.txt';f.write_text('fixture-owner-unrelated\n'+('fixture-owner-a\n' if fault=='protected' else ''));seal(guard)
    review=dict(link_id='synthetic-link',source_ids=['fixture-source-a','fixture-source-b'],status='reviewed_link',reviewer_kind='ai',reviewer_id='fixture',rationale='Synthetic conservative story link, not real user identity.',timestamp='fixture',same_real_person_proven=False,parent_manifest_sha256=file_sha(b/'manifest.json'),source_row_sha256={r['source_id']:digest(r) for r in sources[:2]})
    if fault=='fingerprint':review['source_row_sha256']['fixture-source-a']='wrong'
    links=tmp_path/'links.jsonl';put(links,[review],lines=True)
    prior=tmp_path/'prior.jsonl';put(prior,[dict(candidate_id='candidate-a')] if fault=='reviewed' else [],lines=True)
    return b,links,prior,guard


def test_link_rebinds_family_and_history_without_rewriting_text_or_unrelated_rows(tmp_path):
    b,links,prior,guard=fixture(tmp_path);out=tmp_path/'out';out.mkdir()
    receipt=link_unreviewed_fit(b,links,prior,guard,out)
    assert receipt['linked_old_families']==2 and receipt['resulting_components']==1
    assert receipt['rebound_runtime_tasks']==2 and not receipt['split_reassigned']
    old=readl(b/'runtime.private.jsonl');new=readl(out/'runtime.private.jsonl')
    assert old[2]==new[2] and old[0]!=new[0]
    index={x['task_id']:x for x in readl(out/'task_index.host.private.jsonl')}
    for task in new:
        records=resolve(task,index[task['task_id']]['family_id'],out)
        assert records[0].original_text=='Synthetic literal fixture-family-'+task['task_id'].split('-',1)[1]
    prior_candidates=readl(b/'native_candidates.private.jsonl');new_candidates=readl(out/'native_candidates.private.jsonl')
    assert new_candidates[0]['family_id']==new_candidates[1]['family_id']
    for old_c,new_c in zip(prior_candidates,new_candidates):
        assert old_c['messages']==new_c['messages'] and old_c['response']==new_c['response']
    assert readl(out/'family_split.jsonl')[-1]['split']=='fit'
    assert verify(out)['files']['source_link_reviews.private.jsonl']['audience']=='A_only'
    verify(b)


@pytest.mark.parametrize('fault',['dev','protected','reviewed','norm','controlled','group','fit_target','fingerprint'])
def test_unreviewed_fit_repair_cannot_silently_migrate_reviewed_or_protected_data(tmp_path,fault):
    b,links,prior,guard=fixture(tmp_path,fault);out=tmp_path/'out';out.mkdir()
    with pytest.raises(ValueError):link_unreviewed_fit(b,links,prior,guard,out)
