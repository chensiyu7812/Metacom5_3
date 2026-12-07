from copy import deepcopy
import pytest
from metacom_pm.need_aware.adaptive_v1_data.recovered_sources import recover_wildfeedback


def test_original_key_and_longest_history_take_precedence_over_rows(monkeypatch):
    monkeypatch.setattr('metacom_pm.need_aware.adaptive_v1_data.recovered_sources.WINDOWS',[(0,2)])
    turn={'turn id':'1','User':'Synthetic request','Agent':'Synthetic response'}
    rows=[dict(original_idx=42,history=[turn]),dict(original_idx=43,history=[turn]),
          dict(original_idx=42,history=[turn,dict(turn,**{'turn id':'2'})]),dict(original_idx=44,history=[turn])]
    registry=[dict(source='WildFeedback',original_key='42',source_row_index='0')]
    index,natives,_,receipt=recover_wildfeedback(rows,registry)
    assert receipt['screening_window_rows']==2 and receipt['screening_unique_original_keys']==2
    assert {r['original_idx']:r['exposure'] for r in index}=={
        '42':'previously_exposed_development','43':'prior_screening_contact','44':'not_in_recovered_screening_keys'}
    assert next(r for r in natives if r['original_idx']=='42')['source_row_index']==2


def test_changed_row_order_refuses_window_guess(monkeypatch):
    monkeypatch.setattr('metacom_pm.need_aware.adaptive_v1_data.recovered_sources.WINDOWS',[(0,1)])
    rows=[dict(original_idx=7,history=[]),dict(original_idx=8,history=[])]
    with pytest.raises(ValueError,match='row order'):
        recover_wildfeedback(rows,[dict(source='WildFeedback',original_key='8',source_row_index='0')])


def test_missing_history_is_not_silently_rewritten_or_cleared(monkeypatch):
    monkeypatch.setattr('metacom_pm.need_aware.adaptive_v1_data.recovered_sources.WINDOWS',[(0,1)])
    rows=[dict(original_idx=7,history=[{'turn id':'1','User':'Fixture','Agent':None}])]
    index,natives,prefixes,receipt=recover_wildfeedback(rows,[dict(source='WildFeedback',original_key='7',source_row_index='0')])
    assert not natives and not prefixes and index[0]['exposure']=='previously_exposed_development'
    assert index[0]['content_sha256'] is None and receipt['keys_without_complete_history']==1
