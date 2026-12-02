"""B RC-WP2 CPU tests: same-evidence S / P / SA and the host R2A binding (synthetic fixtures; no model, no gold)."""
from dataclasses import replace
import json

import pytest

from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.requirement_centric import diagnostics as D
from metacom_pm.need_aware.requirement_centric import r2a as A
from metacom_pm.rl1v3.semcap import identity as I
from test_naa_rc_wp0_b import admit, release

COUNT = len
CHAT = lambda ms: len(json.dumps(ms))


def e(k, o, t, speaker='user'):
    return dict(evidence_id=k, owner='u', order=o, speaker=speaker, text=t, text_sha256=text_hash(t))


def row(**kw):
    r = dict(position_id='g1:a', case_group='g1', block='joint', category='plan_vs_done', situation=I.SAME_AGENT,
             task=dict(task_id='g1:a', owner='u', cutoff=10, query='Can you help me with the box task?', recent=[]),
             scope=dict(owner='u', cutoff=10, permitted_sources=['e1', 'e2'], revoked_ids=[], memory_allowed=True),
             evidence=[e('e1', 2, 'I am thinking about buying a blue box.'),
                       e('e2', 5, 'Maybe try the red box first?', 'assistant')],
             skills=[['fx1', 'v1']])
    r.update(kw)
    return r


def static(r=None, **kw):
    return A.compile_static(A.WP2Position.parse(r or row()), skill_provider=admit(release()), count_tokens=COUNT,
                            chat_count_tokens=CHAT, input_cap=10**6, experiment='EXP1',
                            admit_statuses={'reviewed_research_skill'}, permitted_skill_sources={'fx-src'}, **kw)


TASK = lambda **kw: dict(dict(task_id='g1:a', owner='u', cutoff=10, query='Can you help me with the box task?',
                              recent=[]), **kw)


@pytest.mark.parametrize('change', [
    dict(gold='CANARY'), dict(task=TASK(recent=[dict(role='user', content='hi')])),
    dict(block='personal'), dict(skills=[]), dict(evidence=[]), dict(category=' '),
    dict(evidence=[e('e2', 5, 'b'), e('e1', 2, 'a')]), dict(evidence=[e('zz', 2, 'not permitted')]),
    dict(evidence=[e('e1', 12, 'after cutoff')]), dict(d1=[]),
    # WP2-A01: task and legal scope are one identity -- each mismatch is refused on its own
    dict(task=TASK(owner='task-owner')), dict(task=TASK(cutoff=2))])
def test_wp2_position_fails_closed(change):
    r = row()
    r.update(change)
    with pytest.raises((ValueError, TypeError)):
        A.WP2Position.parse(r)


def test_a01_owner_and_cutoff_mismatch_reasons():
    for kw, msg in ((dict(owner='task-owner'), 'owner'), (dict(cutoff=2), 'cutoff')):
        with pytest.raises(ValueError, match=msg):
            A.WP2Position.parse(row(task=TASK(**kw)))
    A.WP2Position.parse(row())                                  # the matching identity is still accepted


def test_personal_positions_may_have_no_records_and_no_skill():
    rows, ctx = A.compile_static(A.WP2Position.parse(row(block='personal', skills=[], evidence=[])),
                                 skill_provider=None, count_tokens=COUNT, chat_count_tokens=CHAT, input_cap=10**6,
                                 experiment='EXP1', admit_statuses={'reviewed_research_skill'},
                                 permitted_skill_sources=set())
    assert ctx['sources'] == {'Q': dict(speaker='user', order=None, evidence_id=None)}
    assert R.RAW_HEADER not in rows[0]['messages'][-1]['content']


def test_same_evidence_and_skill_bytes_across_s_p_sa():
    rows, ctx = static()
    s, p, sa = rows
    assert [x['logical_id'] for x in rows] == ['g1:a|S|final', 'g1:a|P|plan', 'g1:a|SA|plan']
    # S is byte-identical to the RC-WP1 D1/MK Act format of the same records + skill
    pos = A.WP2Position.parse(row())
    sc = replace(pos.scope, experiment='EXP1', admit_statuses=frozenset({'reviewed_research_skill'}),
                 permitted_skill_sources=frozenset({'fx-src'}))
    wp1, _ = D.compile_diagnostic(pos.task, D.Supply(pos.evidence, (), ()), sc,
                                  condition='D1', phase='Act', situation=I.SAME_AGENT, count_tokens=COUNT,
                                  chat_count_tokens=CHAT, input_cap=10**6, skill_provider=admit(release()),
                                  skill_key=('fx1', 'v1'))
    assert s['messages'] == wp1 == ctx['base']
    base = ctx['base'][-1]['content']
    assert p['messages'][-1]['content'] == base + '\n\n' + A.P_INSTRUCTION
    assert sa['messages'][-1]['content'] == base + '\n\n' + A.SA_INSTRUCTION
    assert s['messages'][:-1] == p['messages'][:-1] == sa['messages'][:-1]     # same system prompt for every arm
    assert {x['trace']['evidence_sha256'] for x in rows} == {rows[0]['trace']['evidence_sha256']}
    assert [x['max_new_tokens'] for x in rows] == [A.FINAL_CAP, A.PLAN_CAP, A.PLAN_CAP]
    # the material label is never read by compilation
    assert static(row(category='something_else'))[0][0]['messages'] == s['messages']
    assert ctx['sources']['H1'] == dict(speaker='user', order=2, evidence_id='e1')
    assert ctx['sources']['H2']['speaker'] == 'assistant'


GOOD = dict(requests=[dict(id='R1', need='help choosing a box', **{'for': 'the user'})],
            facts=[dict(id='F1', src='H1', about='the user', status='planned', fact='considering a blue box'),
                   dict(id='F2', src='H2', about='the user', status='stated', fact='red box first'),
                   dict(id='F3', src='Q', about='the user', status='stated', fact='wants help with the box task')],
            actions=[dict(id='A1', req='R1', do='compare the two boxes', needs=['F3']),
                     dict(id='A2', req='R1', do='use the blue box they own', needs=['F1'], unknown=['size']),
                     dict(id='A3', req='R1', do='start with the red box', needs=['F2'])],
            mode='direct_help')


def ctx_():
    return static()[1]


def bound_of(g):
    ctx = ctx_()
    b, why, notes = A.parse_binding(json.dumps(g), ctx['sources'])
    assert why is None, why
    return A.bind(b, ctx['sources'])


def test_binding_parse_and_host_rules():
    ctx = ctx_()
    b, why, notes = A.parse_binding('```json\n' + json.dumps(GOOD) + '\n```', ctx['sources'])
    assert why is None and not notes['text_outside_json']
    bound = A.bind(b, ctx['sources'])
    f = {x['id']: x for x in bound['facts']}
    # identity from record metadata; the model's status is kept as given (no rewriting)
    assert f['F2']['status'] == 'stated' and f['F2']['said_by'] == 'supporter' and f['F2']['message'] == 5
    assert f['F3']['said_by'] == 'user' and f['F3']['message'] is None
    lic = {a['id']: a['licence'] for a in bound['actions']}
    assert lic == dict(A1='direct', A2='conditional', A3='conditional')      # A3: supporter report as a premise
    assert bound['mode'] == 'conditional_help' and bound['model_mode'] == 'direct_help'
    assert [x['rule'] for x in bound['host_adjustments']] == ['direct_help_with_conditional_action']
    text = A.render_binding(bound)
    assert "said by the earlier supporter, not the user's own report" in text
    assert 'A1 for R1: compare the two boxes -- can be offered directly' in text
    assert 'it needs F2 (stated as true; said by the supporter) to be true' in text
    assert 'not known from any source: size' in text and text.endswith(A.MODE_TEXT['conditional_help'])


def test_a02_content_uses_are_legal_and_never_become_premises():
    g = dict(requests=[dict(id='R1', need='help with the note and the course', **{'for': 'the user'})],
             facts=[dict(id='F1', src='H1', about='the user', status='not_literal', fact='draft proposes a meeting'),
                    dict(id='F2', src='H2', about='the user', status='stated', fact='supporter suggested the red box'),
                    dict(id='F3', src='H1', about='the user', status='planned', fact='plans to take a course'),
                    dict(id='F4', src='H1', about='the user', status='planned', fact='plans to buy a blue box')],
             actions=[dict(id='A1', req='R1', do='summarise what the draft proposes', uses=['F1']),
                      dict(id='A2', req='R1', do='recall the earlier red box suggestion', uses=['F2']),
                      dict(id='A3', req='R1', do='write an inquiry about the planned course', uses=['F3']),
                      dict(id='A4', req='R1', do='use the blue box they bought', needs=['F4'])],
             mode='conditional_help')
    bound = bound_of(g)
    g5 = json.loads(json.dumps(g))
    g5['actions'] = [dict(id='A5', req='R1', do='hold the meeting the draft proposes', needs=['F1'])]
    bound5 = bound_of(g5)
    lic = {a['id']: a['licence'] for a in bound['actions'] + bound5['actions']}
    # content: summarise a draft, attribute an existing supporter suggestion, turn a plan into an inquiry -> direct
    assert lic['A1'] == lic['A2'] == lic['A3'] == 'direct'
    # premise: a plan is not a completed purchase; a draft is not a real meeting
    assert lic['A4'] == 'conditional' and lic['A5'] == 'avoid'
    text = A.render_binding(bound) + '\n' + A.render_binding(bound5)
    assert 'A1 for R1: summarise what the draft proposes -- can be offered directly; works with what F1 (not literal' in text
    assert 'A2 for R1: recall the earlier red box suggestion -- can be offered directly; works with what F2 (stated as ' \
           'true; said by the supporter) says, keeping who said it and its status' in text
    assert 'A4 for R1: use the blue box they bought -- offer only conditionally or check first: it needs F4 (planned' in text
    assert 'A5 for R1: hold the meeting the draft proposes -- do not offer it as possible: it needs F1 (not literal' in text
    # the same supporter fact as a PREMISE (the user adopted it) is open, not satisfied
    g2 = json.loads(json.dumps(g)); g2['actions'] = [dict(id='A1', req='R1', do='continue with the red box', needs=['F2'])]
    assert bound_of(g2)['actions'][0]['premises'] == dict(F2='open')
    # a user's own stated / done report used as a premise holds
    g3 = json.loads(json.dumps(g)); g3['facts'][2]['status'] = 'done'
    g3['actions'] = [dict(id='A1', req='R1', do='build on the finished course', needs=['F3'])]
    assert bound_of(g3)['actions'][0]['licence'] == 'direct'
    # listed as content and premise: the stricter role wins, recorded, not a parse failure
    g4 = json.loads(json.dumps(g)); g4['actions'] = [dict(id='A1', req='R1', do='x', uses=['F4'], needs=['F4'])]
    b, why, notes = A.parse_binding(json.dumps(g4), ctx_()['sources'])
    assert why is None and b['actions'][0]['uses'] == [] and notes['content_also_premise'][0]['facts'] == ['F4']


def test_blocked_facts_and_no_action():
    g = json.loads(json.dumps(GOOD))
    g['facts'][0]['status'] = 'Not True'                  # mechanical enum normalisation only
    g['mode'] = 'no-action'
    b, why, _ = A.parse_binding(json.dumps(g), ctx_()['sources'])
    assert why is None and b['facts'][0]['status'] == 'not_true' and b['mode'] == 'no_action'
    assert A.bind(b, ctx_()['sources'])['actions'] == []
    g['mode'] = 'conditional_help'
    bound = bound_of(g)
    assert {a['id']: a['licence'] for a in bound['actions']}['A2'] == 'avoid'
    assert 'do not offer it as possible: it needs F1 (not true' in A.render_binding(bound)


def test_a03_p_and_sa_share_the_same_planning_guidance_and_hard_cap():
    assert A.P_INSTRUCTION.startswith(A.PLANNING_GUIDANCE) and A.SA_INSTRUCTION.startswith(A.PLANNING_GUIDANCE)
    assert A.P_INSTRUCTION == A.PLANNING_GUIDANCE + '\nWrite the plan as free text. Do not write the reply itself.'
    for word in ('150', 'short plan', 'at most about'):
        assert word not in A.P_INSTRUCTION                  # no P-only soft length limit
    for concept in ('whom the help is for', 'who said it', 'status', 'limits', 'must really be true', 'unknown',
                    'ask one short question', 'no advice or plan'):
        assert concept in A.PLANNING_GUIDANCE
    assert 'JSON' not in A.P_INSTRUCTION and 'H1' not in A.P_INSTRUCTION    # P stays free text, no IDs
    assert A.PLAN_CAP == A.FINAL_CAP == 384 and 'unverified' in A.PLAN_HEADER


@pytest.mark.parametrize('mutate, reason', [
    (lambda g: g['facts'][0].update(src='H9'), 'unknown_source'),
    (lambda g: g['actions'][0].update(needs=['F9']), 'unknown_fact'),
    (lambda g: g['actions'][0].update(uses=['F9']), 'unknown_fact'),
    (lambda g: g['actions'][0].update(req='R9'), 'unknown_request'),
    (lambda g: g['facts'][0].update(status='probably'), 'fact_status'),
    (lambda g: g.update(mode='lecture'), 'mode'),
    (lambda g: g['requests'][0].update(need=''), 'request_values'),
    (lambda g: g.update(requests=[]), 'requests_count'),
    (lambda g: g['facts'].extend([dict(g['facts'][0], id=f'X{i}') for i in range(6)]), 'facts_count'),
    (lambda g: g['facts'][1].update(id='F1'), 'facts_id'),
    (lambda g: g['actions'][0].pop('do'), 'actions_fields'),
    (lambda g: g['facts'][0].update(fact='x' * 200), 'fact_values'),
    (lambda g: g.pop('mode'), 'top_level_fields'),
    (lambda g: g['actions'][0].update(needs='F3'), 'unknown_fact'),
    (lambda g: g['actions'][0].update(needs=['F3', 'F3']), 'unknown_fact'),
    (lambda g: g['actions'][0].update(unknown='size'), 'action_values'),
])
def test_binding_fails_closed(mutate, reason):
    g = json.loads(json.dumps(GOOD))
    mutate(g)
    b, why, _ = A.parse_binding(json.dumps(g), ctx_()['sources'])
    assert b is None and why == reason


def test_binding_json_edge_cases_and_optional_lists():
    src = ctx_()['sources']
    assert A.parse_binding('no json here', src)[1] == 'no_json_object'
    assert A.parse_binding('{"requests": [1,}', src)[1] == 'json_syntax'
    assert A.parse_binding('{"mode": "a", "mode": "b"}', src)[1] == 'duplicate_key'
    assert A.parse_binding(None, src)[1] == 'no_json_object'
    b, why, notes = A.parse_binding('Here is the plan: ' + json.dumps(dict(GOOD, extra=1)), src)
    assert why is None and notes['text_outside_json'] and notes['ignored_keys'] == ['extra']
    g = json.loads(json.dumps(GOOD)); g['facts'][0]['src'] = '[h1]'
    assert A.parse_binding(json.dumps(g), src)[0]['facts'][0]['src'] == 'H1'
    g = json.loads(json.dumps(GOOD)); g['actions'][0].pop('needs')       # uses / needs / unknown may be left out
    a = A.parse_binding(json.dumps(g), src)[0]['actions'][0]
    assert a['uses'] == a['needs'] == a['unknown'] == []
    assert len(json.dumps(GOOD, separators=(',', ':'))) < 800             # the compact form stays small


def test_derive_final_inserts_one_block_or_falls_back_to_s():
    rows, ctx = static()
    base = ctx['base']
    tok = lambda text: len(text) // 4          # toy ~4 chars per token; real packages use the native tokenizer
    kw = dict(count_tokens=tok, chat_count_tokens=CHAT, input_cap=10**6)
    p, tp = A.derive_final(ctx, 'P', '  Compare the boxes and ask about size.  ', **kw)
    sa, ts = A.derive_final(ctx, 'SA', json.dumps(GOOD), **kw)
    blocks = ('Compare the boxes and ask about size.', A.render_binding(ts['binding']))
    for msgs, block in zip((p, sa), blocks):
        c = msgs[-1]['content']
        inserted = A.PLAN_HEADER + '\n' + block + '\n\n'
        assert msgs[:-1] == base[:-1] and c.count(inserted) == 1
        assert c.replace(inserted, '') == base[-1]['content']          # everything else byte-identical to S
        assert c.index(inserted) + len(inserted) == c.rindex(D.CURRENT)  # directly before the current request
    assert 'Compare the boxes and ask about size.' in p[-1]['content'] and tp['fallback'] is None
    assert ts['fallback'] is None and ts['binding']['mode'] == 'conditional_help'
    for arm, text, why in (('P', '   ', 'empty_plan'), ('SA', 'not json', 'invalid_binding:no_json_object'),
                           ('SA', json.dumps(dict(GOOD, mode='x')), 'invalid_binding:mode')):
        m, t = A.derive_final(ctx, arm, text, **kw)
        assert m == base and t['fallback'] == why and t['messages_sha256'] == digest(base) == rows[0]['messages_sha256']
    m, t = A.derive_final(ctx, 'P', 'x' * (4 * A.BLOCK_CAP + 4), **kw)
    assert m == base and t['fallback'] == 'block_over_cap'
    m, t = A.derive_final(ctx, 'P', 'short plan', count_tokens=tok, chat_count_tokens=CHAT,
                          input_cap=CHAT(base) + 5)
    assert m == base and t['fallback'] == 'input_over_cap'
    with pytest.raises(ValueError):
        A.derive_final(ctx, 'S', 'x', **kw)


def test_schedule_240_logical_calls_once():
    ids = [f'g{i // 2}:{"ab"[i % 2]}' for i in range(48)]
    s = A.schedule(ids)
    assert len(s) == 240 and sum(x.get('derived', False) for x in s) == 96
    assert sum(x['stage'] == 'plan' for x in s) == 96 and sum(x['stage'] == 'final' for x in s) == 144
    assert {(x['arm'], x['stage']) for x in s} == {('S', 'final'), ('P', 'plan'), ('SA', 'plan'), ('P', 'final'),
                                                   ('SA', 'final')}
    with pytest.raises(ValueError):
        A.schedule(['a', 'a'])


# ------------------------------------------------------------------ run package: two stages, one ledger (CPU stand-in)
def _script():
    import importlib.util
    from pathlib import Path
    import sys
    here = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(here / 'scripts/need_aware'))
    spec = importlib.util.spec_from_file_location('rc_wp2_b', here / 'scripts/need_aware/rc_wp2_b.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ToyNative:
    """Deterministic toy tokenizer (~4 chars per id); real packages use the model's native tokenizer."""
    def chat_ids(self, ms):
        return [b % 250 + 2 for b in json.dumps(ms).encode()[::4]]

    def count(self, text):
        return len(text) // 4


def package(tmp_path):
    W = _script()
    native = ToyNative()
    rows_l, contexts = [], {}
    for r in (row(), row(position_id='g2:a', case_group='g2', block='personal', skills=[],
                         task=dict(task_id='g2:a', owner='u', cutoff=10, query='What should I cook tonight?', recent=[]))):
        pos = A.WP2Position.parse(r)
        rs, ctx = A.compile_static(pos, skill_provider=admit(release()), count_tokens=native.count,
                                   chat_count_tokens=lambda ms: len(native.chat_ids(ms)), input_cap=12000,
                                   experiment='EXP1', admit_statuses={'reviewed_research_skill'},
                                   permitted_skill_sources={'fx-src'})
        rows_l += rs
        contexts[pos.position_id] = ctx
    dec = dict(do_sample=False, num_beams=1, seed=0, enable_thinking=False, max_new_tokens=384, eos_token_id=[1],
               pad_token_id=0, repetition_penalty=1.0, suppress_tokens=[])
    rows = [W.physical_row(r, g_id='g-toy', model_id='toy', dec=dec, ids=native.chat_ids(r['messages']),
                           freeze_sha256='f', order=i) for i, r in enumerate(rows_l)]
    planned = W.derivation_plan(rows, contexts, native.count)
    caps = dict(W.CAPS_FIXED, max_physical_calls=len(rows) + len(planned) + 4, max_retries_total=4,
                max_gpu_seconds=1000., per_model_gpu_seconds={W.MODEL: 1000.}, smoke_calls=4)
    manifest = dict(caps=caps, counts=dict(physical_unique=len(rows)), model_order=[W.MODEL],
                    bindings={W.MODEL: dict(g_id='g-toy', model_id='toy', decode=dec)},
                    decode_variants={W.MODEL: dict(act=dec)}, derivation=dict(planned=planned),
                    a_material=dict(freeze=dict(sha256='f')))
    approval = dict(models=[W.MODEL], max_physical_calls=caps['max_physical_calls'], max_gpu_seconds=1000.,
                    _sha256='plumbing')
    return W, native, manifest, rows, contexts, approval


def test_two_stage_plumbing_run_derives_bounded_finals_and_reuses_s_on_fallback(tmp_path):
    from metacom_pm.need_aware.runtime.ledger import Ledger
    W, native, manifest, rows, contexts, approval = package(tmp_path)
    assert [d['logical_id'] for d in manifest['derivation']['planned']] == [
        'g1:a|P|final|Qwen35', 'g1:a|SA|final|Qwen35', 'g2:a|P|final|Qwen35', 'g2:a|SA|final|Qwen35']
    ledger = Ledger(tmp_path / 'plumbing', manifest_sha256='m')
    cls = W.plumbing_factory(manifest, rows)              # SA plan of g1 valid, g2 plain text -> fallback
    out = W.run_two_stages(manifest, rows, contexts, approval, ledger, lambda label, **kw: cls(), native,
                           tmp_path / 'run', result_kind='plumbing')
    assert out['stage1']['status'] == out['stage2']['status'] == 'FINISHED'
    derived = [json.loads(x) for x in (tmp_path / 'run/derived/DERIVED.private.jsonl').read_text().splitlines()]
    by = {d['logical_id']: d for d in derived}
    s = {r['position_id']: r for r in rows if r['method'] == 'S'}
    assert by['g1:a|SA|final|Qwen35']['fallback'] is None and by['g1:a|SA|final|Qwen35']['derive_trace']['binding']
    assert by['g2:a|SA|final|Qwen35']['fallback'] == 'invalid_binding:no_json_object'
    assert by['g2:a|SA|final|Qwen35']['request_sha256'] == s['g2:a']['request_sha256']
    assert all(by[k]['fallback'] is None for k in ('g1:a|P|final|Qwen35', 'g2:a|P|final|Qwen35'))
    ev = ledger.events
    view, dd = W.manifest_view(manifest, rows, derived, set(W.first_results(ev[:W.derivation_cut(ev)])))
    assert dd == dict(physical_unique=len(rows) + 3, logical_ready=len(rows) + 4, exact_duplicates=1)
    assert all(W.stop_semantics(ev, rows, {r['request_sha256'] for r in derived}).values())
    reuse = [e for e in ev if e['event'] == 'REUSE']
    assert [e['logical_id'] for e in reuse] == ['g2:a|SA|final|Qwen35'] and not reuse[0]['independent_observation']
    assert ledger.physical_calls() == len(rows) + 3
    cut = next(i for i, e in enumerate(ev) if e['event'] == 'DERIVED')
    again, _ = W.derive_rows(manifest, rows, contexts, ev[:cut], native)
    assert [x['request_sha256'] for x in again] == [x['request_sha256'] for x in derived]
    for d, x in zip(manifest['derivation']['planned'], derived):
        assert x['input_tokens'] <= d['input_tokens_bound']


def test_failed_plan_leaves_final_not_executable(tmp_path):
    from metacom_pm.need_aware.runtime.ledger import Ledger
    W, native, manifest, rows, contexts, approval = package(tmp_path)
    plan = next(r for r in rows if r['logical_id'] == 'g1:a|P|plan|Qwen35')
    manifest['caps'].update(max_attempts_per_request=1, smoke_calls=100)   # smoke window never closes here
    ledger = Ledger(tmp_path / 'plumbing', manifest_sha256='m')
    cls = W.plumbing_factory(manifest, rows, fail={plan['request_sha256']})
    W.run_two_stages(manifest, rows, contexts, approval, ledger, lambda label, **kw: cls(), native, tmp_path / 'run',
                     result_kind='plumbing')
    derived = [json.loads(x) for x in (tmp_path / 'run/derived/DERIVED.private.jsonl').read_text().splitlines()]
    d = next(x for x in derived if x['logical_id'] == 'g1:a|P|final|Qwen35')
    assert d['status'] == 'not_executable' and d['reason'] == 'planning call has no result'
    assert any(e['event'] == 'NOT_EVALUABLE' and e['logical_id'] == d['logical_id'] for e in ledger.events)


def test_a05_stage1_model_stop_skips_stage2_and_nothing_runs_after_it(tmp_path):
    from metacom_pm.need_aware.runtime.ledger import Ledger
    W, native, manifest, rows, contexts, approval = package(tmp_path)
    plan = next(r for r in rows if r['logical_id'] == 'g1:a|P|plan|Qwen35')
    ledger = Ledger(tmp_path / 'plumbing', manifest_sha256='m')
    cls = W.plumbing_factory(manifest, rows, fail={plan['request_sha256']})   # failure inside the 4-call smoke window
    out = W.run_two_stages(manifest, rows, contexts, approval, ledger, lambda label, **kw: cls(), native,
                           tmp_path / 'run', result_kind='plumbing')
    ev = ledger.events
    assert out['stage2'] is None and out['stage1']['model_stops'] == {W.MODEL: 'technical smoke failed'}
    stop = next(i for i, e in enumerate(ev) if e['event'] == 'MODEL_STOP')
    assert not any(e['event'] in ('LOAD_START', 'ATTEMPT_START') for e in ev[stop:])
    assert not any(e['event'] == 'DERIVED' for e in ev) and not (tmp_path / 'run/derived').exists()
    assert next(e for e in ev if e['event'] == 'STAGE_SKIPPED')['reason'].startswith('stage 1 ended with a ModelStop')
    sem = W.stop_semantics(ev, rows, set())
    assert all(sem.values()), sem
    rows_out, _ = W.collect_all(manifest, rows, [], ev, kind='plumbing', run_id='t')
    finals = [r for r in rows_out if r['stage'] == 'final' and r['method'] != 'S']
    assert len(finals) == 4 and all(r['status'] == 'not_executed' and r['technical_reason'].startswith('stage 1 ended')
                                    for r in finals)
    failed = next(r for r in rows_out if r['logical_id'] == plan['logical_id'])
    assert any(x['end_event'] == 'ATTEMPT_FAILED' for x in failed['attempts'])      # the failure record is kept


def test_a05_stage2_never_runs_a_stage1_request_and_carries_failures(tmp_path):
    W, native, manifest, rows, contexts, approval = package(tmp_path)
    s = next(r for r in rows if r['logical_id'] == 'g2:a|S|final|Qwen35')
    sa_plan = next(r for r in rows if r['logical_id'] == 'g2:a|SA|plan|Qwen35')
    done = {r['request_sha256'] for r in rows} - {s['request_sha256']}       # pretend S of g2 has no result
    ev = [dict(event='ATTEMPT_RESULT', request_sha256=r['request_sha256'], attempt=1, finish_reason='eos',
               text=W.SA_PLUMBING if r is not sa_plan else 'not json', model_label=W.MODEL) for r in rows
          if r['request_sha256'] in done]
    derived, _ = W.derive_rows(manifest, rows, contexts, ev, native)
    view, dd = W.manifest_view(manifest, rows, derived, done)
    by = {r['logical_id']: r for r in view['requests']}
    assert by['g2:a|S|final|Qwen35']['status'] == 'not_executable' and by['g2:a|S|final|Qwen35']['reason'] == W.STAGE2_STATIC
    assert by['g2:a|SA|final|Qwen35']['fallback'] == 'invalid_binding:no_json_object'
    assert by['g2:a|SA|final|Qwen35']['status'] == 'not_executable' and by['g2:a|SA|final|Qwen35']['reason'] == W.STAGE2_NO_TARGET
    runnable = {r['request_sha256'] for r in view['requests'] if r['status'] == 'ready' and 'duplicate_of' not in r}
    assert runnable - done == {r['request_sha256'] for r in derived if r['status'] == 'ready'} - {s['request_sha256']}
    fails = [dict(event='ATTEMPT_RESULT', model_label=W.MODEL), dict(event='ATTEMPT_FAILED', model_label=W.MODEL),
             dict(event='LOAD_FAILED', model_label=W.MODEL)]
    assert W.trailing_failures(fails) == 2 and W.trailing_failures(fails + [dict(event='ATTEMPT_RESULT', model_label=W.MODEL)]) == 0


def test_runner_consecutive_start_is_opt_in():
    import inspect
    from metacom_pm.need_aware.runtime import runner
    assert inspect.signature(runner.run).parameters['consecutive_start'].default is None
    assert inspect.signature(runner._model).parameters['consecutive'].default == 0


def test_a04_budget_separates_estimate_worst_and_hard_cap():
    W = _script()
    rates = dict(per_call_overhead_s=.2, prefill_tok_s=5000., decode_tok_s=20., load_s=40., teardown_s=1.5,
                 first_call_warmup_s=30., new_length_warmup_s=0.)
    static = [dict(input_tokens=1000, max_new_tokens=384, stage=st) for st in ('final', 'plan', 'plan')] * 48
    planned = [dict(input_tokens_bound=1700, max_new_tokens=384)] * 96
    caps = dict(W.CAPS_FIXED, max_retries_total=5, max_physical_calls=245)
    b = W.budget(static, planned, rates, dict(final=169, plan=250), caps)
    assert b['logical_calls'] == 240
    assert b['failure_allowance_gpu_s'] == 5 * caps['request_seconds'] + (3 - 2) * (caps['load_seconds'] + caps['teardown_seconds'])
    assert b['planned_gpu_s'] < b['worst_rate_no_failure_gpu_s'] < b['worst_rate_all_admitted_failures_gpu_s'] <= b['hard_cap_gpu_s']
    assert b['hard_cap_gpu_s'] % 100 == 0 and b['hard_cap_gpu_s'] - b['worst_rate_all_admitted_failures_gpu_s'] < 100
