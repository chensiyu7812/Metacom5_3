import pytest
from metacom_pm.need_aware.adaptive_v1_data.fit_candidates import native_fit_candidates


def fixture():
    messages=[dict(role=r,content=t) for r,t in [('user','Hello'),('assistant','Hello'),
        ('user','I need support'),('assistant','What kind?'),('user','Advice please'),
        ('assistant','Synthetic source advice.'),('user','Later feedback'),('assistant','Later source reply.')]]
    native=dict(messages=messages,dialog=[dict(annotation={'strategy':'Providing Suggestions'}) for _ in messages])
    source=dict(dataset='ESConv',family_id='fixture-family',source_id='fixture',exposure='verified_unexposed',
                content_sha256='fixture-source',revision='fixture')
    return source,native


def test_short_real_requests_are_kept_but_future_feedback_is_not_input():
    source,native=fixture()
    rows=native_fit_candidates([source],{'fixture':native},[dict(family_id='fixture-family',split='fit')])
    assert len(rows)==2 and rows[0]['response']=='Synthetic source advice.'
    assert rows[0]['messages'][-1]['content']=='Advice please'
    assert 'Later feedback' not in [m['content'] for m in rows[0]['messages']]
    assert rows[0]['source_turn']==5 and rows[0]['semantic_admission']=='pending'


@pytest.mark.parametrize('split',['dev','locked'])
def test_no_holdout_target_is_expanded(split):
    source,native=fixture()
    assert native_fit_candidates([source],{'fixture':native},[dict(family_id='fixture-family',split=split)])==[]


def test_unknown_exposure_is_not_silently_promoted():
    source,native=fixture();source['exposure']='unresolved'
    with pytest.raises(ValueError,match='unresolved'):
        native_fit_candidates([source],{'fixture':native},[dict(family_id='fixture-family',split='fit')])
