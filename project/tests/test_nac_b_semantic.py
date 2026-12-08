"""P1/P2 semantic-state supervision + runtime interface (ccf673b0): verification, view restriction, write-time cache,
visibility filter in the agent, and the CPU skill-applicability gate."""
import pytest

from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import applicability as AP
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.data.contracts import text_hash

from test_nac_b_agent import ctx_for

RECS = [SEM.Rec('H1', 'f:m0', 'supporter', 'You could try writing her a short letter first.', 0),
        SEM.Rec('H2', 'f:m1', 'user', 'I already wrote to my sister last week but she never answered.', 1),
        SEM.Rec('H3', 'f:m3', 'user', 'I can only use written messages, no calls at all.', 3)]
NOW = 'What else could I try with my sister?'


def test_verify_binds_exact_quotes_and_enforces_speaker_legality():
    lines = ['GOAL: other ways to reach the sister', 'NEED: practical_help | asks for options',
             'CLAIM: user | tried: contact sister | wrote to her | report | topic | historical | H2 "I already wrote to my sister last week"',
             'CLAIM: user | result: contact sister | no answer | report | topic | active | H2 "she never answered"',
             'CLAIM: user | tried: letter | wrote a letter | inferred | topic | active | H1 "writing her a short letter"',
             'CLAIM: user | plan: letter | wants to write | report | topic | active | H1 "You could try writing"',
             'CLAIM: user | preference: channel | only written | report | persistent | active | H3 "only written messages please"',
             'CLAIM: user | goal: sister | reconnect | explicit | topic | active | H2 "I already wrote to my sister"',
             'CONSTRAINT: no calls | H3 "no calls at all"',
             'CONSTRAINT: be brief | H1 "a short letter first"',
             'FEEDBACK: accept | NOW "What else could I try"', 'SKILL: B | fits | asks for options', 'METHOD: needed | wants options',
             'SKILL: Z | fits | x']
    v = SEM.verify(lines, RECS, NOW)
    why = dict((l.split('|')[1].strip() if l.startswith('CLAIM') else l[:12], r) for l, r in v['rejected'])
    assert len(v['claims']) == 3                                       # tried, result, goal (explicit -> report)
    assert why['tried: letter'] == 'action_status_from_supporter_record'
    assert why['plan: letter'] == 'user_fact_from_supporter_record'
    assert why['preference: channel'] == 'quote_not_in_record'         # paraphrase is not a quote
    assert [c['assertion_kind'] for c in v['claims']][-1] == 'report'  # an earlier record is never 'explicit'
    assert [c['unit_id'] for c in v['constraints']] == ['f:m3']        # a supporter's words are not a user constraint
    assert v['skills'] == {'B': dict(fit='fits', reason='asks for options')} and v['method']['value'] == 'needed'
    assert v['feedback'][0]['kind'] == 'accept'


def test_request_view_drops_undelivered_facts_and_round_trips_through_the_runtime_parser():
    lines = ['GOAL: options', 'NEED: practical_help | options',
             'CLAIM: user | tried: contact sister | wrote to her | report | topic | historical | H2 "I already wrote to my sister last week"',
             'CLAIM: user | constraint: channel | written only | report | persistent | active | H3 "I can only use written messages"',
             'CLAIM: user | goal: sister | hear back | explicit | topic | active | NOW "What else could I try with my sister?"']
    v = SEM.verify(lines, RECS, NOW)
    target, kept = SEM.state_lines(v, {'f:m1': 'H1'})                 # only m1 delivered, relabelled H1
    assert kept == 2 and not any('written only' in x for x in target)  # m3 not delivered -> not observable
    assert any('| H1 "I already wrote' in x for x in target)
    class U:
        def __init__(s, uid, order, text, user):
            s.unit_id, s.order, s.original_text, s.is_current_user = uid, order, text, user
            s.original_text_sha256 = text_hash(text)
    units = [U('f:m1', 1, RECS[1].text, True)]
    row, rcpt = S.parse_extraction('\n'.join(target), {'f:m1': 'H1'}, units, NOW)
    assert row['parser_status'] == 'ok' and not rcpt['issues'] and row['fast']['need'] == ['practical_help']
    w = SEM.annotate_lines(v, {'f:m1': 'H1', 'f:m3': 'H2'})
    assert len(w) == 2 and not any('NOW' in x for x in w)               # write time never sees the request


def test_slow_state_cache_drops_claims_of_edited_records_and_checks_its_hash():
    class U:
        def __init__(s, uid, order, text):
            s.unit_id, s.order, s.original_text = uid, order, text
            s.original_text_sha256 = text_hash(text)
    u1, u2 = U('f:m1', 1, 'a b c'), U('f:m3', 3, 'd e f')
    cache = SEM.SlowStateCache('o', 'mock-annotator')
    claim = lambda uid: dict(claim_id='x', subject='user', attribute='tried: x', value='y', assertion_kind='report',
                             source_ids=[uid], report_order=1, scope='topic', validity='active', relations=[])
    cache.add_batch([u1, u2], [claim('f:m1'), claim('f:m3'), claim('f:m9')])
    assert len(cache.claims([u1, u2])) == 2
    assert len(cache.claims([u1, U('f:m3', 3, 'edited')])) == 1 and cache.missing([U('f:m3', 3, 'edited')]) == ['f:m3']
    d = cache.to_dict()
    assert SEM.SlowStateCache.from_dict(d).claims([u1]) == cache.claims([u1])
    d['by_unit']['f:m1']['claims'] = []
    with pytest.raises(C.ContractError):
        SEM.SlowStateCache.from_dict(d)


def test_L1_notes_show_only_cached_claims_of_delivered_records(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    probe = AG.run_turn(ctx, 'L1M', AG.MockGenerator())
    delivered = {u.unit_id for u in probe.units}
    others = [u for u in store.units if u.unit_id not in delivered]
    assert delivered and others
    mk = lambda u, v: dict(claim_id='w', subject='user', attribute='preference: topic', value=v,
                           assertion_kind='report', source_ids=[u.unit_id], report_order=u.order, scope='topic',
                           validity='active', relations=[])
    d0 = next(u for u in store.units if u.unit_id in delivered)
    ctx.cached_claims = [mk(d0, 'SHOWN-VALUE'), mk(others[0], 'HIDDEN-VALUE')]
    g = AG.MockGenerator()
    t = AG.run_turn(ctx, 'L1M', g)
    body = t.final_messages()[-1]['content']
    assert g.calls == ['final']                                         # no extra request-time call
    assert 'SHOWN-VALUE' in body and 'HIDDEN-VALUE' not in body
    assert t.trace()['slow_state_shown'] == 1 and t.trace()['slow_state_cached'] == 2
    t0 = AG.run_turn(ctx, 'L0', AG.MockGenerator())
    assert 'SHOWN-VALUE' not in t0.final_messages()[-1]['content']      # L0 stays resource-free
    ctx.cached_claims = []
    assert 'slow_state_shown' not in AG.run_turn(ctx, 'L1M', AG.MockGenerator()).trace()


def test_skill_gate_vetoes_only_when_trained_and_keeps_none_legal():
    rows = ([dict(query='i just need to vent about my day', card='A', fit='not_now')] * 6 +
            [dict(query='can you give me steps to plan my budget', card='A', fit='fits')] * 6)
    gate = AP.SkillGate.fit(rows, seed=1)
    assert gate.decide('please give me steps for my budget plan', 'A')['apply']
    assert not gate.decide('i only want to vent, no advice', 'A')['apply']
    assert gate.decide('anything', 'Q')['reason'] == 'card_not_in_gate'       # unknown card: gate abstains
    assert AP.SkillGate.from_dict(gate.to_dict()).decide('i only want to vent', 'A') == gate.decide('i only want to vent', 'A')


def test_skill_gate_abstains_on_one_sided_cards():
    rows = [dict(query=f'need help with thing {i}', card='C', fit='not_now') for i in range(30)]
    gate = AP.SkillGate.fit(rows)
    assert gate.decide('need help with thing 3', 'C') == dict(apply=True, p=None, reason='card_not_in_gate')
