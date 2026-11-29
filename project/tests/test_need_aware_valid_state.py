"""Synthetic contract tests, never model ability evidence."""
import json
from copy import deepcopy
import pytest
from metacom_pm.need_aware.data.contracts import text_hash,digest
from metacom_pm.need_aware.data.valid_state import (VERSION,empty_state,apply_delta,render_state,
    writer_messages,advance,save_snapshot,verify_snapshot)
from metacom_pm.need_aware.evaluation.state_v1 import route_contract,evaluate_state_entry,evaluate_response

OWNER='synthetic-owner'
def record(i,text,role='user'):
    return dict(source_id=f'r{i}',owner_id=OWNER,order=i,speaker=role,original_text=text,original_text_sha256=text_hash(text))
def entry(r,**kw):
    e=dict(entry_id='e'+str(r['order']),subject=dict(type='self',entity=OWNER),speaker='user',kind='preference',slot='genre',value=r['original_text'],assertion_scope='explicit_user_statement',status='active',valid_from=r['order'],valid_until=None,evidence=[dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],char_start=0,char_end=len(r['original_text']),quote=r['original_text'])],supersedes=[],unknown_reason='')
    e.update(kw);return e

def delta(s,ops,cutoff=10):
    return dict(protocol=VERSION,owner=s['owner'],history_family=s['history_family'],previous_sha256=s['snapshot_sha256'],
                cutoff=cutoff,origin=s['origin'],request_sha256='synthetic-request',operations=ops)
def test_update_retraction_and_source_chain(tmp_path):
    a,b,c=record(0,'I like horror.'),record(2,'Now only light comedy.'),record(4,'Forget my film preference.')
    records={r['source_id']:r for r in (a,b,c)};s=empty_state(OWNER,'family',origin='cpu_contract_probe')
    s=apply_delta(s,delta(s,[dict(op='upsert',entry=entry(a))]),records)
    s=apply_delta(s,delta(s,[dict(op='upsert',entry=entry(b,supersedes=['e0']))]),records)
    assert s['entries'][0]['status']=='superseded'
    t=dict(op='retract',entry_id='t4',subject=dict(type='self',entity=OWNER),slot='genre',evidence=entry(c)['evidence'])
    s=apply_delta(s,delta(s,[t]),records)
    visible=render_state(s,count_tokens=len,budget=5000,allow_cpu_probe=True)
    assert 'withdrawn' in visible and 'light comedy' not in visible and 'I like horror' not in visible
    with pytest.raises(ValueError,match='CPU/reference'):render_state(s,count_tokens=len)
    with pytest.raises(ValueError,match='reactivate'):apply_delta(s,delta(s,[dict(op='upsert',entry=entry(c,entry_id='bad'))]),records)
    path=tmp_path/'snapshot.json';save_snapshot(path,s);verify_snapshot(json.loads(path.read_text()))
    with pytest.raises(FileExistsError):save_snapshot(path,s)

@pytest.mark.parametrize('fault',['assistant','hash','future','owner','quote','draft','inference','subject'])
def test_invalid_facts_fail_closed(fault):
    r=record(0,'My friend likes painting.');e=entry(r);s=empty_state(OWNER,'family')
    if fault=='assistant':r['speaker']='assistant'
    if fault=='hash':r['original_text']='changed'
    if fault=='future':r['order']=11
    if fault=='owner':r['owner_id']='someone-else'
    if fault=='quote':e['evidence'][0]['quote']='not the source'
    if fault=='draft':e['assertion_scope']='quoted_draft'
    if fault=='inference':e['assertion_scope']='implicit_inference'
    if fault=='subject':e['subject']={'type':'unknown','entity':'unknown'}
    with pytest.raises(ValueError):apply_delta(s,delta(s,[dict(op='upsert',entry=e)]),{r['source_id']:r})

def test_unknown_not_fact_budget_and_no_future_query():
    r=record(0,'A draft about someone.');e=entry(r,status='unknown',assertion_scope='quoted_draft',unknown_reason='holder uncertain')
    s=empty_state(OWNER,'f');s=apply_delta(s,delta(s,[dict(op='upsert',entry=e)]),{'r0':r})
    visible=render_state(s,count_tokens=len,budget=5000)
    assert e['value'] not in visible and 'holder uncertain' in visible
    with pytest.raises(ValueError,match='budget'):render_state(s,count_tokens=len,budget=1)
    msgs=writer_messages(empty_state(OWNER,'f'),[r]);assert len(msgs)==2
    assert 'evaluation_query' not in json.dumps(msgs)
    bad,report=advance(s,status='completed',raw='```json\n{}\n```',finish_reason='eos',delivered=[r],records={'r0':r},
                       cutoff=10,request_sha256='x',count_tokens=len)
    assert report['coverage']=='uncovered' and bad['entries']==s['entries'] and bad['coverage'][-1]['source_ids']==['r0']
    assert evaluate_state_entry(e)['semantic_fidelity']=='unknown'

def test_arm_contracts_and_no_plumbing_scores():
    assert route_contract('state_only','MS_RS')==dict(memory=False,support=True,state_visible=True,memory_intervention=True)
    assert route_contract('state_fixed','STOP')['memory']
    with pytest.raises(ValueError,match='plumbing'):evaluate_response({},dict(result_kind='cpu_contract_probe'),{})

def test_capacity_archival_is_explicit_not_withdrawal():
    r=record(0,'I like horror.');s=empty_state(OWNER,'f');records={'r0':r}
    s=apply_delta(s,delta(s,[dict(op='upsert',entry=entry(r))]),records)
    s=apply_delta(s,delta(s,[dict(op='archive',entry_id='e0',reason='bounded state capacity')]),records)
    assert s['entries'][0]['status']=='archived' and 'horror' not in render_state(s,count_tokens=len,budget=5000)
    with pytest.raises(ValueError,match='lifecycle'):apply_delta(s,delta(s,[dict(op='upsert',entry=entry(r,entry_id='bad',status='withdrawn'))]),records)
