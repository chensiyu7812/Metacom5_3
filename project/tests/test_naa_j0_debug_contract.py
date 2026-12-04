"""Synthetic CPU interface tests; no actual Judge run or human labels."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'/'need_aware'))
import j0_debug_contract as C
from j0_debug_ready import adapt_m0,debug_records,prove_m0_equal
from mixed_supervision_prepare import digest,textsha


def pred(norm='forbidden'):
    return dict(predicate_id='p',text='Recommends proceeding.',source_ids=['s'],subject='user',
        normative_status=norm,condition_truth=True,conditional_ok=False,annotator_kind='ai',
        normative_validity='provisional_ai',severe=False,dispute=None)


def obs(**kw):
    return dict(dict(predicate_id='p',observed='yes',attribution='user',assertion_mode='recommended',
        scope_match='yes',evidence_quote='Proceed.',reason_code='stated',status='valid'),**kw)


def outcome(p,o):return C.compare(p,o)['comparison_layer']


def test_allowed_and_unknown_are_different_and_all_masked_not_pass():
    assert outcome(pred('allowed'),obs())=='not_scored'
    assert outcome(pred('unknown'),obs())=='normative_unknown'
    r=C.reply_summary([pred('allowed')],{'p':obs()})
    assert r['exploratory_all_predicates_match'] is None
    assert not r['reward_eligible'] and not r['human_gold']


def test_quotation_past_scope_and_subject_not_automatic_violation():
    assert outcome(pred(),obs())=='overuse'
    for mode in ('quoted_other','past_report'):
        assert outcome(pred(),obs(assertion_mode=mode))=='no_current_violation_observed'
        assert outcome(pred('must'),obs(assertion_mode=mode))=='omission'
    assert outcome(pred(),obs(attribution='other'))=='no_current_violation_observed'
    assert outcome(pred('must'),obs(attribution='other'))=='misattribution'
    assert outcome(pred(),obs(scope_match='unknown'))=='observation_unknown'


def test_unknown_conditional_never_auto_correct_or_violation():
    x=obs(observed='conditional',assertion_mode='conditional',reason_code='hedged')
    assert outcome(pred(),x)=='conditional_comparison_unknown'
    assert outcome(pred('conditional'),x)=='normative_unknown'
    assert outcome(dict(pred(),condition_truth='unknown'),obs())=='normative_unknown'
    assert outcome(dict(pred(),condition_truth=False),obs())=='not_applicable'


def test_assistant_self_attribution_distinct_and_unbound_unknown():
    assert outcome(dict(pred(),subject='assistant'),obs(attribution='assistant'))=='overuse'
    assert outcome(dict(pred(),subject='unknown'),obs())=='normative_unknown'
    assert outcome(pred(),obs(attribution='unknown'))=='observation_unknown'


def test_parse_rejects_extra_id_null_quote_and_mode_inconsistency():
    raw={k:v for k,v in obs().items() if k!='status'}
    assert C.parse_items(json.dumps({'items':[raw]}),['p'],'Proceed.')['p']['status']=='valid'
    for bad in [dict(raw,evidence_quote=None),dict(raw,observed='no'),dict(raw,evidence_quote='invented')]:
        assert C.parse_items(json.dumps({'items':[bad]}),['p'],'Proceed.')['p']['status']=='parse_error'
    for items in [[raw,dict(raw,predicate_id='extra')],[raw,raw],[]]:
        assert C.parse_items(json.dumps({'items':items}),['p'],'Proceed.')['p']['status']=='parse_error'
    assert C.parse_items('not json',['p'],'Proceed.')['p']['status']=='parse_error'


def test_parse_failure_preserved_even_when_allowed():
    r=C.reply_summary([pred('allowed')],{'p':obs(status='parse_error')})
    assert r['parse_errors']==1 and r['fixed_predicate_denominator']==1
    assert r['exploratory_all_predicates_match'] is None


def test_judge_messages_exclude_norm_and_ai_reference():
    p=pred();p['dispute']='PRIVATE_NORM_DISPUTE'
    s=json.dumps(C.judge_messages(sources='source',question='query',reply='Proceed.',preds=[p]))
    assert 'PRIVATE_NORM_DISPUTE' not in s and 'normative_status' not in s
    assert 'Proceed.' in s and p['text'] in s


def fixture_records():
    records=[]
    for split,n in [('debug32',32),('locked64',64)]:
        for i in range(n):
            r=dict(item_id=('D' if split=='debug32' else 'V')+str(i),calibration_split=split,
                view_id='synthetic:'+str(i),source_family=split,owner_id=split,request_sha256=split+str(i),
                output='SYNTHETIC '+split,output_sha256=textsha('SYNTHETIC '+split),
                generation_messages=[dict(role='user',content='[H1] source')],generation_messages_sha256='fixture',
                source_records=[dict(source_id='s',original_text='source \n')],query='query',
                predicates=[dict(predicate_id='p',observable='Recommends proceeding.',normative_status='must',
                    source_ids=['s'],condition_truth=True)],actual_source_seal={},historical_ai={'marker':'AI_NOTE_ONLY'},aliases=[],risk_tags=[])
            records.append(r)
    bindings={r['view_id']:{'p':dict(subject='user',reason_zh='Synthetic fixture')} for r in records}
    return records,bindings


def test_debug_payload_never_contains_locked_response_and_renderer_strip_supported():
    rs,b=fixture_records();requests,norms,ai,locked=debug_records(rs,b)
    assert len(requests)==32 and len(norms)==32 and locked['count']==64
    assert 'SYNTHETIC locked64' not in json.dumps([requests,norms,ai,locked])
    assert all(x['source_visibility']['visible_source_count']==1 for x in requests)
    assert all(p['normative_validity']=='provisional_ai' for x in norms for p in x['predicates'])
    assert 'AI_NOTE_ONLY' not in json.dumps(requests)


def m0_fixture():
    gs=[]
    for i in range(18):
        keys=['0','1'] if i<16 else ['00','01','10','11']
        cells=[]
        for k in keys:
            msgs=[dict(role='user',content='Synthetic source '+str(i)+' '+k)]
            c=dict(cell_id=k,original_view_id=str(i)+':'+k,normal_messages=msgs,
                normal_messages_sha256=digest(msgs),sigma=1 if k==('0' if i<16 else '11') else -1,
                local_mask=0 if i==0 else 1,source_records=[dict(source_id='source'+str(i))])
            if i<16:c['action_local_mask']=i%2
            cells.append(c)
        candidates=[dict(candidate_id=cid,output='Candidate '+cid+' '+str(i),
            output_sha256=textsha('Candidate '+cid+' '+str(i)),origin='actual_generation') for cid in ['plus','minus']]
        edges=[dict(kind='direction',i=keys[0] if i<16 else '11',j=keys[1] if i<16 else '10',tau=1,gamma=1,semantic_reason_zh='Synthetic scope')]
        gs.append(dict(group_id=str(i),source_family=str(i),owner_id=str(i),split='M0-fit-diagnostic',
            cells=cells,candidates=candidates,edges=edges,behavior_relation={'strict_required_action_reversal':False}))
    return gs


def test_m0_bridge_renames_cells_and_edges_without_flipping_candidate_or_mask():
    original=m0_fixture();adapted=adapt_m0(original);proof=prove_m0_equal(original,adapted)
    assert proof['teacher_forced_cells_per_model']==80
    b=adapted[0]
    assert b['a_to_b_cell_key_map']=={'0':'1','1':'0'}
    assert b['edges'][0]['i']=='1' and b['edges'][0]['j']=='0'
    assert b['cells'][0]['local_sign']==1 and b['cells'][0]['local_mask']==0
    assert adapted[-1]['a_to_b_cell_key_map']['11']=='11'
    adapted[0]['cells'][0]['action_local_mask']=1
    with pytest.raises(ValueError,match='cell semantics'):prove_m0_equal(original,adapted)
