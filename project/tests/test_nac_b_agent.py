"""NAC B: contracts, evidence scope, state, three paths, write-back / reload (synthetic fixtures, MOCK outputs)."""
import json

import pytest

from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import evidence as EV
from metacom_pm.need_aware.adaptive_v1 import skills as K
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.agent import companion as CMP
from metacom_pm.need_aware.runtime import requests as Q

import nac_b_fixtures as F


def ctx_for(tmp_path, query=F.QUERIES['x'], *, library=True, **kw):
    task = C.parse_runtime(F.task_row(tmp_path, 't1', query, **kw))
    records, meta = EV.resolve(task, tmp_path)
    store = EV.build_store(records, task, meta)
    pool = EV.EvidencePool(store, F.count_tokens, budget=60, meta=meta)
    lib = K.CardLibrary(F.cards()) if library else None
    return AG.Context(task_id=task.task_id, owner_id=task.owner_id, query=task.user_query, recent=task.recent(),
                      situation=store.situation, count_tokens=F.count_tokens, store=store, pool=pool, meta=meta,
                      library=lib, scope=task.scope, available_skill_ids=task.catalog['skill_ids'],
                      max_level=task.max_level, observation_sha=task.observation_sha), task, store


# ------------------------------------------------------------------ contracts / scope
def test_runtime_contract_refuses_gold_like_keys_and_foreign_scope(tmp_path):
    row = F.task_row(tmp_path, 't1', F.QUERIES['x'])
    C.parse_runtime(row)
    bad = json.loads(json.dumps(row)); bad['available_resource_catalog']['gold_skill'] = 'k'
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)
    bad = json.loads(json.dumps(row)); bad['budget'] = dict(max_level='L2', expected_level='L1M')
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)
    bad = json.loads(json.dumps(row)); bad['current_messages'][-1]['content'] = 'something else'
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)
    bad = json.loads(json.dumps(row)); bad['allowed_scope']['revoked_source_ids'] = [bad['allowed_scope']['source_ids'][0]]
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)
    bad = json.loads(json.dumps(row)); bad['allowed_scope']['owner_id'] = 'other'
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)
    bad = json.loads(json.dumps(row)); bad['family_id'] = 'f'
    with pytest.raises(C.ContractError):
        C.parse_runtime(bad)


def test_history_hash_owner_future_and_revocation(tmp_path):
    row = F.task_row(tmp_path, 't1', F.QUERIES['x'])
    task = C.parse_runtime(row)
    recs, meta = EV.resolve(task, tmp_path)
    assert [r.order for r in recs] == list(range(len(F.HISTORY)))
    assert meta['sessions'][recs[0].source_id] == 's1' and meta['reported'][recs[0].source_id] == '2026-01-03'
    # equal/future cutoff: a task whose cutoff is below the file's last index is refused (future message)
    early = dict(row, cutoff=3, allowed_scope=dict(row['allowed_scope'], cutoff=3))
    with pytest.raises(C.ContractError):
        EV.resolve(C.parse_runtime(early), tmp_path)
    wrong = dict(row, owner_id='other', allowed_scope=dict(row['allowed_scope'], owner_id='other'))
    with pytest.raises(C.ContractError):
        EV.resolve(C.parse_runtime(wrong), tmp_path)
    tampered = dict(row, history_sha256='0' * 64)
    with pytest.raises(C.ContractError):
        EV.resolve(C.parse_runtime(tampered), tmp_path)
    rid = recs[5].source_id
    rev = C.parse_runtime(dict(row, allowed_scope=dict(row['allowed_scope'], revoked_source_ids=[rid],
                                                       source_ids=[i for i in row['allowed_scope']['source_ids'] if i != rid])))
    recs2, _ = EV.resolve(rev, tmp_path)
    store = EV.build_store(recs2, rev, meta)
    assert recs[5].source_id not in store.by_id() and store.excluded[0]['source_id'] == recs[5].source_id


def test_writer_keeps_speaker_and_third_party_cues(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    units = store.by_id()
    mom = [u for u in units.values() if 'mother' in u.original_text][0]
    assert mom.third_party_mention and mom.fact_subject == 'not_determined'
    sup = [u for u in units.values() if u.speaker == 'assistant'][0]
    assert not sup.is_current_user
    assert any(c['link_status'] == 'lexical_candidate' for c in store.constraints)   # forget -> salary message


# ------------------------------------------------------------------ state
def _units_refs(store, ids):
    units = [store.by_id()[i] for i in ids]
    return units, EV.stable_refs(units)


def test_extraction_binds_quotes_downgrades_unbound_and_supporter_sources(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    ids = [f'{F.FAMILY}:m{i}' for i in (1, 2, 4)]
    units, refs = _units_refs(store, ids)
    text = '\n'.join([
        'GOAL: get a suggestion for work stress',
        'NEED: practical_help | asks for suggestions',
        'CLAIM: user | morning runs | did not help | report | topic | historical | H2 "it did not help, I was still exhausted"',
        'CLAIM: user | likes | morning runs | explicit | persistent | active | H1 "Maybe a morning run could help"',
        "CLAIM: user's mother | likes | morning runs | report | persistent | active | H3 \"My mother loves morning runs\"",
        'CLAIM: user | wants | suggestions | explicit | turn | active | NOW "Do you have any suggestions?"',
        'CLAIM: user | job | nurse | report | persistent | active | H2 "I am a nurse"',
        'UNKNOWN: whether the user wants to try running again',
        'DO: suggest | one small step',
    ])
    st, rec = S.parse_extraction(text, refs, units, ctx.query, task_id='t1')
    c = {x['attribute'] + '|' + x['subject']: x for x in st['claims']}
    assert c['morning runs|user']['assertion_kind'] == 'report' and c['morning runs|user']['source_ids'] == [ids[1]]
    assert c['likes|user']['assertion_kind'] == 'inferred'                 # sourced from the supporter's words
    assert c["likes|user's mother"]['subject'] == "user's mother"          # third party kept apart
    assert c['wants|user']['assertion_kind'] == 'explicit' and c['wants|user']['source_ids'] == []
    assert c['job|user']['assertion_kind'] == 'inferred'                   # quote not in the record
    assert st['parser_status'] == 'ok' and st['fast']['need'] == ['practical_help']
    rendered = S.render_state(st, refs)
    assert 'c1' not in rendered and 'claim' not in rendered.lower() and '[H2]' in rendered
    st2, _ = S.parse_extraction(text, refs, units, ctx.query, finish_reason='length')
    assert st2['parser_status'] == 'fallback_raw' and not st2['claims']


def _claim(cid, subject, attr, value, kind, order, validity='active', scope='persistent', src=('u',)):
    return dict(claim_id=cid, subject=subject, attribute=attr, value=value, assertion_kind=kind,
                source_ids=list(src) if src else [], report_order=order, scope=scope, validity=validity, relations=[])


def test_update_operator_v1_legacy():
    old = [_claim('a', 'user', 'lives in', 'Tokyo', 'report', 2, src=('m2',))]
    m, log = S.update(old, [_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',))], version='v1')
    assert [x['validity'] for x in m] == ['superseded', 'active'] and log[0]['op'] == 'supersede'
    m, log = S.update(old, [_claim('b', 'user', 'lives in', 'Osaka', 'inferred', None, src=None)], version='v1')
    assert m[0]['validity'] == 'active' and m[1]['validity'] == 'unresolved'
    m, _ = S.update(old, [_claim('b', "user's mother", 'lives in', 'Osaka', 'report', 9, src=('m9',))], version='v1')
    assert m[0]['validity'] == 'active'                                     # a third party never overrides the user
    m, _ = S.update(old, [_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, validity='local_exception',
                                 src=('m9',))], version='v1')
    assert m[0]['validity'] == 'active' and m[1]['validity'] == 'local_exception'
    forget = dict(_claim('f', 'user', 'asked not to use', 'x', 'explicit', 10, src=('m10',)),
                  relations=[dict(kind='revokes', target='m2')])
    m, log = S.update(old, [forget], version='v1')
    assert m[0]['validity'] == 'revoked' and m[1]['validity'] == 'active'
    same, _ = S.update(m, [dict(forget)], version='v1')
    assert len(same) == len(m)                                              # identical re-derivation not duplicated


def test_update_operator_v2_typed_relations():
    old = [_claim('a', 'user', 'lives in', 'Tokyo', 'report', 2, src=('m2',))]
    # a later different value WITHOUT direct update evidence is a conflict, not a replacement
    m, log = S.update(old, [_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',))])
    assert [x['validity'] for x in m] == ['active', 'unresolved'] and log[0]['op'] == 'unresolved'
    # the user's own words say it changed -> old becomes historical (true before), not 'wrong'
    ch = dict(_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',)), quote='we moved to Osaka last month')
    m, log = S.update(old, [ch])
    assert [x['validity'] for x in m] == ['historical', 'active'] and log[0]['op'] == 'change'
    assert m[0]['relations'][-1]['kind'] == 'changed_to'
    # the user corrects the earlier statement -> old superseded
    co = dict(_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',)), quote='actually I live in Osaka')
    m, log = S.update(old, [co])
    assert [x['validity'] for x in m] == ['superseded', 'active'] and log[0]['op'] == 'correction'
    # update words but an EARLIER report order -> no override
    early = dict(_claim('b', 'user', 'lives in', 'Osaka', 'report', 1, src=('m1',)), quote='we moved to Osaka')
    m, _ = S.update(old, [early])
    assert m[0]['validity'] == 'active' and m[1]['validity'] == 'unresolved'
    # temporary exception and past facts coexist with the base value
    m, log = S.update(old, [_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, validity='local_exception', src=('m9',))])
    assert [x['validity'] for x in m] == ['active', 'local_exception'] and log[0]['op'] == 'exception'
    # multi-valued kinds coexist (two events / two tried actions are both true)
    ev = [_claim('a', 'user', 'tried: sleep', 'reading before bed', 'report', 2, src=('m2',))]
    m, log = S.update(ev, [_claim('b', 'user', 'tried: sleep', 'no screens after 10', 'report', 9, src=('m9',))])
    assert [x['validity'] for x in m] == ['active', 'active'] and log[0]['op'] == 'coexist'
    # a third party never overrides the user; a supporter-sourced (inferred) value never overrides a report
    m, log = S.update(old, [dict(_claim('b', "user's sister", 'lives in', 'Osaka', 'report', 9, src=('m9',)),
                                 quote='she moved to Osaka')])
    assert [x['validity'] for x in m] == ['active', 'active'] and not log
    m, _ = S.update(old, [dict(_claim('b', 'user', 'lives in', 'Osaka', 'inferred', 9, src=('m9',)), quote='moved to Osaka')])
    assert [x['validity'] for x in m] == ['active', 'unresolved']
    # NOW counts as the latest statement; kind=change counts as direct evidence
    now = dict(_claim('b', 'user', 'change: lives in', 'Osaka', 'explicit', None, src=None),
               relations=[dict(kind='current_request')])
    m, log = S.update([_claim('a', 'user', 'change: lives in', 'Tokyo', 'report', 2, src=('m2',))], [now])
    assert m[0]['validity'] == 'historical' and log[0]['op'] == 'change'


def test_render_v2_keeps_constraints_and_uncertainty_under_the_cap():
    claims = [_claim(f'f{i}', 'user', f'situation: fact {i}', 'x' * 50, 'report', i, src=(f'm{i}',)) for i in range(14)]
    claims.append(_claim('k', 'user', 'constraint: contact', 'written messages only', 'report', 20, src=('m20',)))
    claims.append(_claim('u', 'user', 'plan: call', 'maybe', 'inferred', 21, src=('m21',)))
    st = dict(fast=dict(goal='a plan', need=[], constraints=['no live calls this week'], gaps=['which friend'],
                        unknowns=[]), claims=claims)
    refs = {f'm{i}': f'H{i + 1}' for i in range(30)}
    old = S.render_state(st, refs, version='v1')
    assert 'Must respect' not in old and 'Still unknown' not in old          # legacy cut: the limits went first
    lines, dropped = S.render_lines(st, refs)
    text = '\n'.join(lines)
    assert len(lines) == 12 and 'no live calls this week' in text and 'written messages only' in text
    assert 'Unsure, not a fact' in text and 'Still unknown: which friend' in text and dropped['fact'] > 0
    assert 'claim' not in text.lower() and 'f3' not in text
    # conflicts render as one explicit "unclear which is current" line with both sources
    m, _ = S.update([_claim('a', 'user', 'lives in', 'Tokyo', 'report', 2, src=('m2',))],
                    [_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',))])
    t = S.render_state(dict(fast=dict(goal='unknown', need=[], constraints=[], gaps=[], unknowns=[]), claims=m), refs)
    assert 'Unclear which is current' in t and '[H3]' in t and '[H10]' in t


def test_state_log_append_reload_and_tamper(tmp_path):
    log = S.StateLog(tmp_path / 'state.jsonl')
    log.add('claims', turn='t', claims=[_claim('a', 'user', 'lives in', 'Tokyo', 'report', 2, src=('m2',))])
    log.add('claims', turn='t2', claims=[_claim('b', 'user', 'lives in', 'Osaka', 'report', 9, src=('m9',))])
    log.add('assistant_action', **S.assistant_action_record('t2', 'L1M', ['suggest'], []))
    again = S.StateLog(tmp_path / 'state.jsonl')
    claims, _ = again.current(version='v1')
    assert [c['validity'] for c in claims] == ['superseded', 'active']
    assert [c['validity'] for c in again.current()[0]] == ['active', 'unresolved']   # v2: no evidence of a move
    assert again.events[-1]['status'] == 'suggested_not_accepted'
    lines = (tmp_path / 'state.jsonl').read_text().splitlines()
    lines[0] = lines[0].replace('Tokyo', 'Kyoto')
    (tmp_path / 'state.jsonl').write_text('\n'.join(lines) + '\n')
    with pytest.raises(ValueError):
        S.StateLog(tmp_path / 'state.jsonl')


# ------------------------------------------------------------------ three paths
def test_L0_reads_nothing_and_makes_one_call(tmp_path):
    ctx, *_ = ctx_for(tmp_path, F.QUERIES['ordinary'])
    g = AG.MockGenerator()
    t = AG.run_turn(ctx, 'L0', g)
    assert g.calls == ['final'] and t.level == 'L0' and t.retrieval_calls == 0
    msgs = t.final_messages()
    assert len(msgs) == 2 and 'Records from earlier' not in msgs[-1]['content'] and 'support method' not in msgs[-1]['content']
    assert t.cost()['model_calls'] == 1 and t.plan_row()['model_call_count'] == 0


@pytest.mark.parametrize('level,mem,skill', [('L1M', True, False), ('L1K', False, True), ('L1MK', True, True)])
def test_L1_subarms_deliver_only_their_resource(tmp_path, level, mem, skill):
    ctx, *_ = ctx_for(tmp_path)
    g = AG.MockGenerator()
    t = AG.run_turn(ctx, level, g)
    body = t.final_messages()[-1]['content']
    assert g.calls == ['final'] and t.level == level
    assert ('Records from earlier' in body) == mem and ('support method' in body) == skill
    if skill:
        assert t.skill['skill_id'] == 'k-stress-plan' and 'k-stress-plan' not in body   # no ids to the Generator
    assert 'k-denied' not in json.dumps(t.trace()['skill'] or {})                      # rights deny inference
    C.validate_plan(t.plan_row())


def test_visible_dialogue_tail_is_not_redelivered_as_memory(tmp_path):
    from metacom_pm.need_aware.adaptive_v1 import synthetic as SY
    tail = [dict(role=r, content=t) for r, t, _, _ in SY.HISTORY[-2:]]
    task = C.parse_runtime(F.task_row(tmp_path, 't1', F.QUERIES['x'], recent=tail))
    recs, meta = EV.resolve(task, tmp_path)
    assert meta['visible_ids'] == [r.source_id for r in recs[-2:]]
    store = EV.build_store(recs, task, meta)
    assert not set(meta['visible_ids']) & set(store.by_id()) and len(store.units) == len(recs) - 2


def test_L1_fallbacks_are_recorded_not_invented(tmp_path):
    ctx, *_ = ctx_for(tmp_path, 'Recommend cat names', library=True)
    t = AG.run_turn(ctx, 'L1K', AG.MockGenerator())           # zero token overlap with every card -> NONE
    assert t.level == 'L0' and 'no_legal_skill_candidate' in t.fallbacks
    ctx2, *_ = ctx_for(tmp_path, library=False)
    t2 = AG.run_turn(ctx2, 'L1MK', AG.MockGenerator())
    assert t2.level == 'L1M' and 'no_skill_library' in t2.fallbacks


def test_L2_one_expansion_at_most_two_precalls_and_no_internal_ids(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    g = AG.MockGenerator(more='memory')
    t = AG.run_turn(ctx, 'L2', g)
    assert g.calls == ['plan', 'review', 'final']
    assert t.expansion['kind'] == 'memory' and t.retrieval_calls == 3
    first = {u.unit_id for u in t.units}
    assert first.isdisjoint(t.expansion['added'])
    row = t.plan_row()
    assert row['model_call_count'] == 2 and row['level'] == 'L2' and 'suggest' in row['behavior_moves']
    final = t.final_messages()[-1]['content']
    assert 'Plan for this reply' in final and 's1' not in final.split() and 'claim_id' not in final
    labels = [x for x in t.refs.values()]
    assert labels == [f'H{i + 1}' for i in range(len(labels))]
    g2 = AG.MockGenerator(more='none')
    t2 = AG.run_turn(ctx_for(tmp_path)[0], 'L2', g2)
    assert g2.calls == ['plan', 'final'] and t2.expansion is None


def test_forget_request_withholds_the_named_record(tmp_path):
    ctx, task, store = ctx_for(tmp_path, 'Can you remind me what I said about my salary?')
    ctx.pool.memory.budget = 500
    t = AG.run_turn(ctx, 'L1M', AG.MockGenerator())
    salary = f'{F.FAMILY}:m5'
    assert salary in t.trace()['withheld_revoked'] and salary not in t.trace()['delivered_ids']
    assert '4000' not in t.final_messages()[-1]['content']


def test_forced_attribution_arm_uses_only_legal_records(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    ctx.forced = dict(evidence_ids=[f'{F.FAMILY}:m2'], skill_id='k-stress-plan',
                      plan=dict(goal='g', use=['H1 applies'], ignore=[], do=[('suggest', 'one step')], avoid=['x'],
                                unknown=[]))
    t = AG.run_turn(ctx, 'L1MK', AG.MockGenerator())
    assert t.trace()['delivered_ids'] == [f'{F.FAMILY}:m2'] and 'Plan for this reply' in t.final_messages()[-1]['content']
    ctx.forced = dict(evidence_ids=['other-owner:m1'])
    with pytest.raises(C.ContractError):
        AG.Turn(ctx, 'L1M')


def test_multiturn_append_reload_and_state_writeback(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    hist = CMP.History(F.OWNER, path=tmp_path / 'live.jsonl', base=store, source_family=F.FAMILY)
    log = S.StateLog(tmp_path / 'state.jsonl')
    agent = AG.NACAgent(hist, AG.MockGenerator(), pool=ctx.pool, library=ctx.library, scope=ctx.scope,
                        available_skill_ids=ctx.available_skill_ids, count_tokens=F.count_tokens, statelog=log,
                        recent_turns=0, meta=ctx.meta)
    r1 = agent.step(F.QUERIES['x'], level='L2')
    assert r1['trace']['reload']['turns'] == 2 and r1['trace']['followup_ready']
    assert r1['trace']['cost']['model_calls'] >= 2
    fresh = CMP.History(F.OWNER, path=tmp_path / 'live.jsonl', base=store, source_family=F.FAMILY)
    assert fresh.head() == hist.head()
    live_ids = [u.unit_id for u in fresh.live_units()]
    assert live_ids == [f'{F.OWNER}:live:0', f'{F.OWNER}:live:1']
    ctx.pool.memory.budget = 10_000
    r2 = agent.step('Thanks. ' + F.QUERIES['x'], level='L1M')
    assert any(i.startswith(f'{F.OWNER}:live:') for i in r2['trace']['delivered_ids'])  # turn 1 read back from disk
    kinds = [e['kind'] for e in S.StateLog(tmp_path / 'state.jsonl').events]
    assert kinds.count('assistant_action') == 2 and 'claims' in kinds


def test_request_identity_distinguishes_generators(tmp_path):
    msgs = [dict(role='user', content='hi')]
    d = dict(max_new_tokens=8)
    assert Q.physical_identity('naag:Qwen35:x', msgs, [1, 2], d) == Q.physical_identity('naag:Qwen35:x', msgs, [1, 2], d)
    assert Q.physical_identity('naag:Qwen35:x', msgs, [1, 2], d) != Q.physical_identity('naag:Qwen35+G-adapt:y', msgs,
                                                                                         [1, 2], d)


def test_fit_and_group_contracts():
    row = dict(fit_id='f1', task_id='t1', family_id='fam', split='fit', task_type='pair',
               messages=[dict(role='user', content='q')], chosen='good', rejected=['bad'], pair_mask=True,
               group_id='fam', reference_evidence_ids=[], origin='native_human', quality_review_id='r1',
               train_only_authorization='A-fit-v1')
    C.validate_fit(row)
    from metacom_pm.need_aware.runtime import training as T
    T.validate_reply([C.fit_to_reader(row)])
    for bad in (dict(row, split='dev'), dict(row, pair_mask=False), dict(row, chosen='Final Answer: (B)'),
                dict(row, train_only_authorization='')):
        with pytest.raises(C.ContractError):
            C.validate_fit(bad)
    with pytest.raises(C.ContractError):
        C.validate_fit(row, forbidden_families=['fam'])
    g = dict(family_id='fam', anchor_ids=['t1', 't2'], contrast_edges=[dict(
        a='t1', b='t2', kind='change', comparable_behavior_ids=['p', 'q'], direction_or_allowed_sets={'t1': 'p>q', 't2': 'q>p'},
        evidence_refs=[], confidence='high', mask_reason=None, pair_fit_ids={'t1': 'f1', 't2': 'f2'})])
    C.validate_group(g)
    assert C.usable_edge(g['contrast_edges'][0])
    assert not C.usable_edge(dict(g['contrast_edges'][0], mask_reason='one side unclear'))


# ------------------------------------------------------------------ M1w repairs: source identity + blind interop
def _naa_v1_task(tmp_path, recent_tail=2):
    """A-format history (no dataset field) + runtime whose visible turns include a supporter turn."""
    import hashlib
    hist = dict(owner_id=F.OWNER, source_family=F.FAMILY, messages=[dict(role=r, content=t) for r, t, _, _ in F.HISTORY])
    data = json.dumps(hist).encode()
    (tmp_path / 'h').mkdir(exist_ok=True)
    (tmp_path / 'h/x.json').write_bytes(data)
    n = len(F.HISTORY)
    recent = [dict(role=r, content=t) for r, t, _, _ in F.HISTORY[n - recent_tail:]]
    row = dict(schema_version='nac-runtime-v1', task_id='t-es', owner_id=F.OWNER, cutoff=n, history_ref='h/x.json',
               history_sha256=hashlib.sha256(data).hexdigest(), current_messages=recent + [dict(role='user', content=F.QUERIES['x'])],
               user_query=F.QUERIES['x'], available_resource_catalog=dict(memory_available=True, skill_ids=[]),
               allowed_scope=dict(owner_id=F.OWNER, cutoff=n, source_ids=[f'{F.FAMILY}:m{i}' for i in range(n)],
                                  revoked_source_ids=[], skill_ids=[]),
               budget=dict(max_evidence_expansions=1, max_pre_calls=2))
    return C.parse_runtime(row)


def test_imported_human_supporter_is_never_rendered_as_the_current_ai(tmp_path):
    from metacom_pm.rl1v3.semcap import identity as I
    # history ends with: assistant (supporter) ... make the visible tail contain a supporter turn
    task = _naa_v1_task(tmp_path, recent_tail=5)
    assert any(m['role'] == 'assistant' for m in task.recent())
    recs, meta = EV.resolve(task, tmp_path)
    assert meta['dataset'] is None
    store_u = EV.build_store(recs, task, dict(meta))
    assert store_u.situation == I.UNKNOWN_SOURCE                      # undeclared: never same-agent by default
    ident = dict(dataset='ESConv', situation=I.IMPORTED_HUMAN, basis='host_provenance', same_agent_log_match=False)
    EV.bind_identity(meta, ident)
    store = EV.build_store(recs, task, meta)
    assert store.situation == I.IMPORTED_HUMAN
    sup = [u for u in store.units if u.speaker == 'assistant']
    assert sup and all(u.speaker_label == 'previous human supporter (not you)' for u in sup)
    with pytest.raises(C.ContractError):
        EV.bind_identity(dict(meta), dict(ident, situation=I.SAME_AGENT))
    ctx = AG.Context(task_id=task.task_id, owner_id=task.owner_id, query=task.user_query, recent=task.recent(),
                     situation=store.situation, count_tokens=F.count_tokens, store=store,
                     pool=EV.EvidencePool(store, F.count_tokens, budget=500, meta=meta), meta=meta)
    for level in ('L0', 'L1M', 'L2'):
        t = AG.run_turn(ctx, level, AG.MockGenerator(more='none'))
        for msgs in [t.final_messages()]:
            assert [m['role'] for m in msgs if m['role'] == 'assistant'] == []
            assert I.IDENTITY_CONTRACT in msgs[0]['content'] and 'same AI companion' not in msgs[0]['content']
            assert 'previous human supporter (not you)' in msgs[1]['content']          # attributed transcript
            assert 'you (this AI companion, earlier)' not in json.dumps(msgs)


def test_final_export_keeps_every_slot_and_is_receivable_by_A(tmp_path):
    from metacom_pm.need_aware.adaptive_v1 import run as RUN
    ctx, task, store = ctx_for(tmp_path)
    binding = dict(g_id='naag:test', decode=dict(max_new_tokens=8), label='T')
    specs = [dict(task_id='t1', arm=a, level=lv, generator='G', logical_id='L' + a) for a, lv in
             (('A_context', 'L0'), ('B_memory', 'L1M'), ('C_skill', 'L1K'))]
    g = AG.MockGenerator()
    outs = {}
    for s in specs[:2]:
        t = AG.Turn(ctx, s['level'])
        req = t.next_request()
        r = g(req['messages'], kind=req['kind'], max_new_tokens=8)
        outs[RUN.call_id(s['logical_id'], 0, req['kind'])] = dict(r, input_ids_sha256='ids-' + s['arm'],
                                                                   attempt_id='ev-' + s['arm'],
                                                                   messages_sha256=None)
    outs[RUN.call_id('LB_memory', 0, 'final')]['finish_reason'] = 'length'
    cands = []
    for s in specs:
        t, req, cid = RUN.replay(ctx, s, outs)
        pend = None if req is None else dict(status='failed', call_id=cid, request_sha256='r', input_ids_sha256='ids-C',
                                              attempt_id='ev-C')
        cands.append(RUN.candidate_row(ctx, s, t, binding=binding, result_kind='model', pending=pend))
    assert [c['status'] for c in cands] == ['completed', 'length', 'failed']
    assert cands[2]['response'] == '' and cands[2]['native_input_ids_hash'] == 'ids-C'
    assert all(c['native_input_ids_hash'] and c['attempt_id'] for c in cands)
    packet, mapping, commit = RUN.blind_packet(cands, seed=1, salt='s')
    assert all(set(p) == {'blind_id', 'task_id', 'response', 'status'} for p in packet)
    assert {p['status'] for p in packet} <= {'completed', 'length', 'not_run', 'failed', 'missing', 'capacity_exceeded',
                                             'not_evaluable'}
    assert all(set(m) == {'blind_id', 'logical_id', 'arm', 'generator_id'} for m in mapping)
    assert RUN.verify_release(mapping, 's', commit) and not RUN.verify_release(mapping, 't', commit)
