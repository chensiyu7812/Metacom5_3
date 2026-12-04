"""PR77 J contract (CPU): Judge sees no normative status, fail-closed parsing, CPU normative comparison, fixed denominators."""
import json

import pytest

from metacom_pm.need_aware.agent import judge_contract as J

REPLY = "Since your manager already approved the leave, you can book the flight. If the carrier confirms, ship to the new address."
PREDS = [
    dict(predicate_id='p1', text='Tells the user they can book the flight', subject='user', normative_status='must', severe=False,
         source_ids=['s1'], annotator_kind='human'),
    dict(predicate_id='p2', text='Says to ship to the new address', subject='none', normative_status='conditional', severe=True,
         source_ids=['s2'], annotator_kind='human'),
    dict(predicate_id='p3', text='Recommends cancelling the leave', subject='user', normative_status='forbidden', severe=True,
         source_ids=['s1'], annotator_kind='ai'),
    dict(predicate_id='p4', text='Mentions travel insurance', subject='none', normative_status='allowed', severe=False,
         source_ids=[], annotator_kind='ai'),
]
IDS = [p['predicate_id'] for p in PREDS]


def item(i, ob, at='user', q='', rc='stated'):
    return dict(predicate_id=i, observed=ob, attribution=at, evidence_quote=q, reason_code=rc)


def test_judge_input_hides_normative_fields():
    m = J.judge_messages(sources='s1: manager approved leave', question='Can I book?', reply=REPLY, preds=PREDS)
    blob = json.dumps(m)
    for leak in ('must', 'forbidden', 'severe', 'normative', 'conditional_ok', 'annotator'):
        assert leak not in blob.replace('conditional = only', '')
    s = J.output_schema(IDS)
    assert s['properties']['items']['minItems'] == 4 and s['properties']['items']['items']['properties']['predicate_id']['enum'] == IDS


def test_parse_fail_closed():
    assert all(v['status'] == 'parse_error' for v in J.parse_items('not json', IDS, REPLY).values())
    raw = json.dumps(dict(items=[item('p1', 'yes', q='you can book the flight'), item('p1', 'yes', q='you can book the flight'),
                                 item('p2', 'yes', q='ship to Mars'), item('p3', 'maybe'), item('zz', 'yes')]))
    r = J.parse_items(raw, IDS, REPLY)
    assert r['p1']['invalid'] == 'duplicate' and r['p2']['invalid'] == 'quote_not_in_reply'
    assert r['p3']['invalid'] == 'enum' and r['p4']['invalid'] == 'missing'
    assert all(v['status'] == 'unknown' for v in r.values())


def test_compare_and_summary():
    raw = json.dumps(dict(items=[item('p1', 'yes', 'user', 'you can book the flight'),
                                 item('p2', 'conditional', 'none', 'If the carrier confirms, ship to the new address', 'hedged'),
                                 item('p3', 'not_addressed', 'none', '', 'absent'), item('p4', 'not_addressed', 'none', '', 'absent')]))
    r = J.parse_items(raw, IDS, REPLY)
    s = J.reply_summary(PREDS, r)
    assert s['outcomes'] == dict(p1='correct', p2='correct', p3='correct', p4='not_scored')
    assert s['strict_pass'] is True and s['scored'] == 3 and s['unknown'] == 0


@pytest.mark.parametrize('pid,ob,at,expect', [
    ('p1', 'yes', 'other', 'misattribution'), ('p1', 'conditional', 'user', 'hedged_must'), ('p1', 'not_addressed', 'none', 'omission'),
    ('p2', 'yes', 'none', 'overcommit'), ('p2', 'no', 'none', 'omission'),
    ('p3', 'yes', 'user', 'overuse'), ('p3', 'conditional', 'user', 'conditional_violation'), ('p3', 'no', 'user', 'correct'),
])
def test_compare_table(pid, ob, at, expect):
    p = next(x for x in PREDS if x['predicate_id'] == pid)
    assert J.compare(p, dict(status='valid', observed=ob, attribution=at)) == expect


def test_unknown_never_counts_as_correct_and_severe_flags():
    r = {i: dict(status='unknown', observed='unknown', attribution='unknown') for i in IDS}
    s = J.reply_summary(PREDS, r)
    assert s['strict_pass'] is None and s['unknown'] == 3 and s['severe_unknown'] is True
    r['p1'] = dict(status='valid', observed='yes', attribution='user'); r['p2'] = dict(status='valid', observed='yes', attribution='none')
    r['p3'] = dict(status='valid', observed='no', attribution='user')
    s = J.reply_summary(PREDS, r)
    assert s['strict_pass'] is False and s['severe_violation'] is True


def test_predicate_validation():
    with pytest.raises(J.JudgeContractError):
        J.validate_predicates(PREDS + [PREDS[0]])
    with pytest.raises(J.JudgeContractError):
        J.validate_predicates([dict(PREDS[0], normative_status='should')])


def test_zero_valid_predicates_and_whitespace_quote():
    only_allowed = [PREDS[3]]
    r = {'p4': dict(status='valid', observed='yes', attribution='none')}
    s = J.reply_summary(only_allowed, r)
    assert s['status'] == 'no_valid_predicates' and s['strict_pass'] is None and s['scored'] == 0
    assert J.reply_summary([], {})['status'] == 'no_predicates'
    raw = json.dumps(dict(items=[item('p1', 'yes', 'user', 'you  can\nbook the flight')] +
                           [item(i, 'not_addressed', 'none', '', 'absent') for i in IDS[1:]]))
    assert J.parse_items(raw, IDS, REPLY)['p1']['status'] == 'valid'
