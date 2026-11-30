"""Accounting tests, not model capability evidence. No private files or GPU."""
import importlib.util
from pathlib import Path
import pytest
from metacom_pm.need_aware.data.contracts import digest

p=Path(__file__).parents[1]/'scripts/need_aware/analyze_state_final.py'
spec=importlib.util.spec_from_file_location('state_scientific',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_control_and_reply_are_not_retries():
    rows=[dict(logical_id='cell',kind='control'),dict(logical_id='cell',kind='terminal'),dict(logical_id='writer',kind='state_writer')]
    assert m.retry_count(rows)==0
    assert m.retry_count(rows+[rows[1]])==1

def test_ledger_change_is_rejected():
    a=dict(seq=0,previous_event_sha256=None,event='START');a['event_sha256']=digest(a)
    b=dict(seq=1,previous_event_sha256=a['event_sha256'],event='END');b['event_sha256']=digest(b)
    assert m.verify_ledger([a,b])==b['event_sha256']
    with pytest.raises(ValueError):m.verify_ledger([a,dict(b,event='CHANGED')])
    with pytest.raises(ValueError):m.verify_ledger([b,a])

def test_missing_measurement_is_not_zero_total():
    p=m.profile([dict(seconds=1),dict(seconds=None)],('seconds',))
    assert p['seconds']['n']==1 and p['seconds']['total'] is None
