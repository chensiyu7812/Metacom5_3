"""Regression cases for the pinned releases' real field shapes; no private text."""
import pytest
from metacom_pm.need_aware.adaptive_v1_data.nac_sources import (
    thoughttrace_views, prism_views, inventory, allocate_new)


def prism(selected=(True, False)):
    return dict(user_id='user12', conversation_id='c1', opening_prompt='A request',
        conversation_type='unguided', open_feedback='PRIVATE', conversation_history=[
        dict(turn=0, role='user', content='A request'),
        dict(turn=0, role='model', content='selected', within_turn_id=0, if_chosen=selected[0], score=80),
        dict(turn=0, role='model', content='other', within_turn_id=1, if_chosen=selected[1], score=90),
        dict(turn=1, role='user', content='Continue'),
        dict(turn=1, role='model', content='Next', within_turn_id=0, if_chosen=True, score=70)])


def test_selected_not_highest_or_every_candidate():
    views, issues = prism_views(prism())
    assert not issues
    assert views[1]['messages'] == [dict(role='user', content='A request'),
        dict(role='assistant', content='selected'), dict(role='user', content='Continue')]
    assert 'PRIVATE' not in str(views)


@pytest.mark.parametrize('selected', [(True, True), (False, False)])
def test_ambiguous_branch_stops_future_only(selected):
    views, issues = prism_views(prism(selected))
    assert len(views) == 1
    assert issues[0]['reason'] == 'ambiguous_or_empty_selected_branch'


def test_duplicate_candidate_rejected():
    row = prism(); row['conversation_history'][2]['within_turn_id'] = 0
    with pytest.raises(ValueError, match='candidate identity'):
        prism_views(row)


def test_thoughts_future_and_summary_not_observations():
    row = dict(id='user12_task1_conversation1', task_summary='PRIVATE', messages=[
        dict(type='user', content='Question', id=1, reasons=[dict(content='PRIVATE')]),
        dict(type='assistant', content='Answer', id=2, reactions=[dict(content='PRIVATE')]),
        dict(type='user', content='Future', id=3)])
    views = thoughttrace_views(row)
    assert views[0]['messages'] == [dict(role='user', content='Question')]
    assert 'PRIVATE' not in str(views)
    assert views[1]['owner_id'] == 'thoughttrace:user12'


def test_duplicate_roots_fail():
    with pytest.raises(ValueError, match='duplicate root'):
        inventory('prism', [prism(), prism()], 'pinned')


def test_owner_and_duplicate_closure_precedes_split():
    a=prism(); b=prism(); b['conversation_id']='c2'
    index,_=inventory('prism',[a,b],'pinned')
    alloc=allocate_new(index, {'prism:user12'}, test_count=0, dev_count=0, judge_count=0)
    assert len(alloc)==1 and alloc[0]['split']=='exposed_quarantine'
    assert len(alloc[0]['connected_ids'])==2


def test_noncontiguous_turn_does_not_jump_over_missing_history():
    row=prism()
    for msg in row['conversation_history'][3:]:msg['turn']=2
    views,issues=prism_views(row)
    assert len(views)==1 and issues[0]['reason']=='noncontiguous_turns'


def test_integer_chosen_flag_is_not_coerced_to_boolean():
    row=prism();row['conversation_history'][1]['if_chosen']=1
    with pytest.raises(ValueError,match='chosen flag'):prism_views(row)


def test_duplicate_thoughttrace_message_id_fails_closed():
    row=dict(id='user12_task1_conversation1',messages=[
        dict(id=1,type='user',content='Hello'),dict(id=1,type='assistant',content='Hi')])
    with pytest.raises(ValueError,match='message ID'):thoughttrace_views(row)


def test_shared_long_prompt_conservatively_joins_different_owners():
    a=prism();b=prism();b.update(user_id='user13',conversation_id='c2')
    a['opening_prompt']=b['opening_prompt']='A sufficiently long shared opening request. '*4
    idx,_=inventory('prism',[a,b],'pinned')
    alloc=allocate_new(idx,{'prism:user13'},test_count=0,judge_count=0,dev_count=0)
    assert len(alloc)==1 and alloc[0]['split']=='exposed_quarantine'
