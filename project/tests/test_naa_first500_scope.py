"""Scoped admission must not wait for or read unrelated uncompleted material."""
import json
from pathlib import Path
import pytest

from metacom_pm.need_aware.data import resource_scale_scope as S,resource_scale_screen as C
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import write_json,write_jsonl,sha_file
from metacom_pm.need_aware.agent import resource_learning as B
from metacom_pm.need_aware.evaluation import stale_bridge as E


def seal(root):
    write_json(root/'MANIFEST.json',dict(artifacts={str(p.relative_to(root)):sha_file(p) for p in root.rglob('*') if p.is_file()}))


def test_first500_compiles_from_500_materials_without_remainder_and_preserves_holds(tmp_path):
    prepared=tmp_path/'prepared';retrieval=tmp_path/'retrieval';scores=tmp_path/'scores'
    for p in (prepared,retrieval,scores):p.mkdir()
    order=['t'+str(i) for i in range(5000)];write_json(prepared/'ORDER.json',order)
    ps=[];gs=[];ss=[];mats={k:[] for k in ('C','Cn','R')}
    for i,tid in enumerate(order[:500]):
        ps.append(dict(base_task_id=tid,owner_id='o'+tid,family_id='f'+tid,g1_condition='R',categories=dict(who='self',pref_type='neutral_preferences')))
        gs.append(dict(task_id=tid,official_reply='Source reply.',source_row=i,source_record_sha256='r',
            official_reply_sha256='a',source_history_sha256='h',source_spans=[]))
        ss.append(dict(task_id=tid,priority_memory_signal=True))
        for k in mats:
            ids=['u'] if k=='C' else ['u','background']
            mats[k].append(dict(task_id=tid,condition=k,original_target_allowed=not(i==0 and k=='R'),
                reference_complete=not(i==0 and k=='R'),native={'max_sequence_tokens':200 if k=='C' else 8200},
                native_evidence_tokens=100 if k=='C' else 8100,source_ids=ids,reference_source_ids=['u'],
                messages=[dict(role='user',content='source '+k)],messages_sha256=k))
    write_jsonl(prepared/'evaluation/candidates.private.jsonl',ps);write_jsonl(prepared/'evaluation/screen_gold.private.jsonl',gs);seal(prepared)
    psha=sha_file(prepared/'MANIFEST.json')
    for k,rows in mats.items():write_jsonl(retrieval/(k+'.private.jsonl'),rows)
    write_json(retrieval/'SUMMARY.json',dict(screen_scope='first500',prepared_manifest_sha256=psha,
        pack_version=B.PACK_VERSION['native_render'],ordered_task_ids_sha256=digest(order[:500]),
        material_files={k:k+'.private.jsonl' for k in mats}));seal(retrieval)
    write_jsonl(scores/'screen_scores.private.jsonl',ss)
    write_json(scores/'SUMMARY.json',dict(prepared_manifest_sha256=psha,first500={'arms':{'N':{'observed':500},'C':{'observed':500}}}));seal(scores)
    prior=tmp_path/'pre.json';audit=tmp_path/'post.json'
    write_json(prior,dict(prepared_manifest_sha256=psha,phase='pre_screen',withheld_task_ids=['t1']))
    write_json(audit,dict(prepared_manifest_sha256=psha,screen_scores_manifest_sha256=sha_file(scores/'MANIFEST.json'),
        phase='post_screen',decision='proceed_with_filters',withheld_task_ids=[]))
    out=tmp_path/'fit';r=C.compile_pairs(prepared,retrieval,scores,audit,out,pre_screen_audit=prior,scope='first500')
    assert r['actual_memory_base_tasks']==498 and r['paired_contract']['rows']==498
    assert not (prepared/'materials').exists()  # no fallback to previous 5,000 C/Cn files
    g1=C.jsonl(out/'G1.fit.jsonl');clean=C.jsonl(out/'Gclean.fit.jsonl')
    assert [r['example_id'] for r in g1]==[r['example_id'] for r in clean]
    assert not {'t0','t1'}&{r['example_id'] for r in g1}
    assert all(a['chosen']==b['chosen'] for a,b in zip(g1,clean))


def test_scoped_material_rejects_wrong_order_parent_and_packer():
    summary=dict(prepared_manifest_sha256='p',pack_version=B.PACK_VERSION['native_render'],ordered_task_ids_sha256=digest(['a','b']))
    rows=[{'task_id':'a'},{'task_id':'b'}];S.validate_scope(summary,rows,['a','b'],'p')
    for s,rs in [(summary,rows[::-1]),(dict(summary,prepared_manifest_sha256='other'),rows),(dict(summary,pack_version='old_tail_crop'),rows)]:
        with pytest.raises(ValueError):S.validate_scope(s,rs,['a','b'],'p')


def test_small_pilot_supplement_order_reaches_esc_and_no_memory_before_catalog_tail():
    rows=[dict(example_id=str(i),supplement_role='legacy_memory') for i in range(64)]
    rows += [dict(example_id='esc',supplement_role='ordinary_ESC'),dict(example_id='generic',supplement_role='ordinary_no_memory')]
    assert [r['example_id'] for r in C.supplement_order(rows)[:2]]==['esc','generic']


def test_stale_runtime_never_contains_hidden_state_or_labels_and_is_not_fit():
    record=dict(uid='u',haystack_session=[],probing_queries={k:'query' for k in E.DIMENSIONS},
        M_old='SECRET_OLD',M_new='SECRET_NEW',explanation='SECRET_REASON',relevant_session_index=[2,4],type='T1')
    runtime,gold=E.separate_record(record)
    assert 'SECRET_' not in json.dumps(runtime) and runtime['split']=='external_eval' and not runtime['training_allowed']
    assert gold['M_old']=='SECRET_OLD' and gold['relevant_session_index']==[2,4]


def test_external_judgments_keep_dimensions_and_missing_distinct():
    r=E.summarize_judgments([dict(uid='u',type='T1',judgment={'dim1_eval':{'pass':True},'dim2_eval':{'pass':False},'dim3_eval':{'pass':'true'}})])
    d=r['by_conflict_type']['T1']
    assert d['state_resolution']['pass_fraction']==1 and d['premise_resistance']['pass_fraction']==0
    assert d['implicit_policy_adaptation']['pass_fraction'] is None
    assert r['insufficient_evidence_behavior_score'] is None and r['executed_tool_action_score'] is None
