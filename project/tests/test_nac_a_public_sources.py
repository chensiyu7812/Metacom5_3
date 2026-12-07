from copy import deepcopy
import pytest
from metacom_pm.need_aware.adaptive_v1_data.public_sources import wildfeedback_index


def test_shared_prefix_closure_and_no_automatic_pair_admission():
    prefix=[{'from':'human','value':'Synthetic long request. '*15},
            {'from':'gpt','value':'Synthetic reply.'},{'from':'human','value':'Please change it.'}]
    a=dict(conversations=prefix,chosen={'from':'gpt','value':'A'},rejected={'from':'gpt','value':'B'})
    b=deepcopy(a);b['conversations'] += [{'from':'gpt','value':'Different answer'},{'from':'human','value':'One more change.'}]
    c=deepcopy(a);c['conversations']=[{'from':'human','value':'Unrelated request'}]
    rows=wildfeedback_index([a,b,c],revision='fixture')
    assert rows[0]['family_id']==rows[1]['family_id']!=rows[2]['family_id']
    assert not any(r['train_eligible'] for r in rows)
    assert all(r['owner_id'] is None for r in rows)


def test_schema_drift_rejected():
    with pytest.raises(ValueError):wildfeedback_index([{'unexpected':'fixture'}],revision='fixture')
