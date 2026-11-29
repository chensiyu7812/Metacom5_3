"""Transport robustness only: synthetic inputs, no model ability claims."""
import json
from copy import deepcopy
import pytest
from metacom_pm.need_aware.data.contracts import text_hash
from metacom_pm.need_aware.data.valid_state import empty_state,apply_delta
from metacom_pm.need_aware.data.semantic_state_ops import bind_semantic_delta,semantic_writer_messages
from metacom_pm.need_aware.data.state_failure import failure_snapshot,classify_failure,UNCERTAIN_PREFIX,render_with_gaps


def source():
    return dict(source_id='synthetic:0',owner_id='synthetic',speaker='user',order=0,
                original_text='Keep this unknown.',original_text_sha256=text_hash('Keep this unknown.'))


def entry():
    return dict(entry_id='s',subject=dict(type='unknown',entity='unknown'),kind='constraint',slot='topic',
                value='',assertion_scope='unknown',status='unknown',valid_until=None,
                evidence=[dict(source_order=0)],supersedes=[],unknown_reason='Original uncertainty.')


@pytest.mark.parametrize('op',['NONE',None,[],3,True,{'op':[]},
    *[dict(op='upsert',entry=x) for x in (None,[],3,'NONE')],
    *[dict(op='upsert',entry=dict(entry(),subject=x)) for x in (None,[],3,'self',{'type':[],'entity':'self'},{'type':'self','entity':[]})],
    dict(op='upsert',entry=dict(entry(),unknown_reason=[])),
    dict(op='archive',entry_id=[],reason='capacity'),
    dict(op='retract',entry_id='new',slot='topic',subject='self',evidence=[dict(source_order=0)])])
def test_malformed_operation_is_atomic_failure_not_attribute_error(op):
    s=empty_state('synthetic','f');r=source()
    with pytest.raises((ValueError,KeyError,TypeError,IndexError)) as caught:
        delta=bind_semantic_delta(json.dumps(dict(operations=[op])),s,1,'request',[r])
        apply_delta(s,delta,{r['source_id']:r})
    assert classify_failure(caught.value)=='model_operation_invalid'
    failed=failure_snapshot(s,[r],1,'request','model_operation_invalid')
    later=bind_semantic_delta('{"operations":[]}',failed,1,'next',[])
    assert apply_delta(failed,later,{})['coverage_gaps']==failed['coverage_gaps']


def test_gaps_compact_in_both_views_and_unknown_prefix_does_not_grow():
    r=source();s=empty_state('synthetic','f')
    d=bind_semantic_delta(json.dumps(dict(operations=[dict(op='upsert',entry=entry())])),s,1,'first',[r])
    s=apply_delta(s,d,{r['source_id']:r});original=deepcopy(s)
    for i in range(20):s=failure_snapshot(s,[r],1,'fail-'+str(i),'model_operation_invalid')
    assert original['entries'][0]['unknown_reason']=='Original uncertainty.'
    assert s['entries'][0]['unknown_reason']==UNCERTAIN_PREFIX+'Original uncertainty.'
    writer=json.loads(semantic_writer_messages(s,[])[1]['content'])
    shown=json.loads(render_with_gaps(s,count_tokens=lambda _:0))
    assert writer['unknown_coverage']==shown['unknown_coverage']
    assert all(set(g)=={'reason','first_order','last_order','semantic_coverage','messages'} for g in writer['unknown_coverage'])
    assert len(s['coverage_gaps'])==20 and all(g['source_ids']==[r['source_id']] and g['source_hashes']==[r['original_text_sha256']] for g in s['coverage_gaps'])


@pytest.mark.parametrize('fault',['hash','duplicate','snapshot'])
def test_trusted_corruption_escapes_model_failure_classifier(fault):
    s=empty_state('synthetic','f');r=source();rr=[r]
    if fault=='hash':r['original_text']='corrupt'
    elif fault=='duplicate':rr.append(r)
    else:s['owner']='corrupt'
    with pytest.raises(RuntimeError,match='integrity'):
        bind_semantic_delta('invalid model JSON',s,1,'request',rr)
