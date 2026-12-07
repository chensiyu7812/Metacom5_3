import json
import pytest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest,file_sha,new_dir,put,readl,seal
from metacom_pm.need_aware.adaptive_v1_data.continuations import materialize_continuations
from metacom_pm.need_aware.adaptive_v1_data.contracts import resolve


def fixture(tmp,split='fit',excluded=False):
    b=new_dir(tmp/'b');messages=[dict(role='system',content='fixture')]+[
        dict(role='user' if i%2==0 else 'assistant',content='past'+str(i)) for i in range(5)]
    c=dict(candidate_id='t-native',task_id='t',source_id='s',family_id='f',split=split,source_turn=5,
        origin_type='native_human',exposure='verified_unexposed',messages=messages,response='FUTURE_TARGET_MARKER')
    src=dict(source_id='s',dataset='ESConv',owner_id='s',family_id='f',content_sha256='source-sha')
    for name,rows in [('native_candidates.private.jsonl',[c]),('source_index.private.jsonl',[src]),
        ('family_split.jsonl',[dict(family_id='f',split=split)]),('runtime.private.jsonl',[]),
        ('norm.private.jsonl',[]),('task_index.host.private.jsonl',[]),('group.private.jsonl',[]),
        ('exposure_exclusions.host.private.jsonl',[dict(family_id='f')] if excluded else [])]:
        put(b/name,rows,lines=True)
    seal(b,audiences={'runtime.private.jsonl':'B_runtime'})
    x={k:c[k] for k in ['candidate_id','task_id','source_id','family_id','source_turn','messages']}
    x['messages_sha256']=digest(messages);p=tmp/'selected';put(p,[x],lines=True)
    return b,p


def test_strict_past_prefix_and_idempotent_reuse(tmp_path):
    b,p=fixture(tmp_path);sha=file_sha(b/'manifest.json');out=new_dir(tmp_path/'out')
    rec=materialize_continuations(b,p,out);assert rec['new_runtime_rows']==1 and rec['new_targets_admitted']==0
    t=readl(out/'runtime.private.jsonl')[0];history=resolve(t,'f',out)
    assert len(history)==4 and t['cutoff']==4 and t['current_messages'][-1]['content']=='past4'
    assert 'past4' not in (out/t['history_ref']).read_text()
    assert 'FUTURE_TARGET_MARKER' not in (out/t['history_ref']).read_text()+json.dumps(t)
    assert file_sha(b/'manifest.json')==sha
    out2=new_dir(tmp_path/'out2');r2=materialize_continuations(out,p,out2)
    assert r2['existing_runtime_rows_reused']==1 and r2['new_runtime_rows']==0
    assert (out2/'runtime.private.jsonl').read_bytes()==(out/'runtime.private.jsonl').read_bytes()
    assert len(readl(out2/'continuation_bindings.host.private.jsonl'))==1


@pytest.mark.parametrize('case',['dev','excluded','changed_input','changed_cutoff'])
def test_rejects_source_or_input_drift(tmp_path,case):
    b,p=fixture(tmp_path,split='dev' if case=='dev' else 'fit',excluded=case=='excluded')
    xs=readl(p)
    if case=='changed_input':xs[0]['messages'][-1]['content']='injected target'
    if case=='changed_cutoff':xs[0]['source_turn']=6
    if case in ['changed_input','changed_cutoff']:
        p.unlink();put(p,xs,lines=True)
    with pytest.raises(ValueError):materialize_continuations(b,p,new_dir(tmp_path/'out'))


@pytest.mark.parametrize('changed',[False,True])
def test_archived_history_without_runtime_requires_exact_reuse(tmp_path,changed):
    b,p=fixture(tmp_path)
    c=readl(b/'native_candidates.private.jsonl')[0]
    msgs=c['messages'][1:-1]
    if changed:msgs[0]['content']='different archived source'
    put(b/'histories/t.json',dict(owner_id='s',source_family='f',messages=msgs))
    # Re-seal only this synthetic fixture before invoking the production builder.
    (b/'manifest.json').unlink();seal(b)
    out=new_dir(tmp_path/'out')
    if changed:
        with pytest.raises(ValueError,match='collides'):materialize_continuations(b,p,out)
    else:
        materialize_continuations(b,p,out)
        assert (out/'histories/t.json').read_bytes()==(b/'histories/t.json').read_bytes()
