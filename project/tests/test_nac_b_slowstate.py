"""NAC B2: live slow-state chain (dialogue + feedback -> semantic state -> persistence -> restart/reload -> retrieval /
rendering -> the Generator's input) and live host timing. CPU only; every model output is a labelled MOCK."""
import json
import re

import pytest

from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import slowstate as SL
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.agent import companion as CMP

import nac_b_fixtures as F
from test_nac_b_agent import ctx_for

KNEE = "I can't run anymore because my knee is injured, so please keep that in mind."
LIMIT = 'cannot run, knee injured'


class Gen(AG.MockGenerator):
    """MOCK: the L2 plan of the knee turn states a NOW constraint and declines the previous reply."""

    def __call__(self, messages, *, kind, max_new_tokens):
        r = super().__call__(messages, kind=kind, max_new_tokens=max_new_tokens)
        if kind == 'plan' and 'knee is injured' in messages[-1]['content']:
            r = dict(r, text='GOAL: exercise without running\nNEED: practical_help | asks for help\n'
                             f'CLAIM: user | constraint: running | {LIMIT} | explicit | persistent | active | '
                             'NOW "can\'t run anymore because my knee is injured"\n'
                             'CLAIM: user | mood today | tired | explicit | turn | active | NOW "keep that in mind"\n'
                             'FEEDBACK: reject | NOW "I can\'t run anymore"\nMORE: none')
        return r


class Annotator:
    """MOCK write-time annotator: one preference claim per user record, quoted from that record."""
    g_id = 'mock-annotator'

    def __init__(self):
        self.calls = 0

    def __call__(self, messages, *, kind, max_new_tokens):
        assert kind == 'annotate' and 'Current request' not in messages[-1]['content']     # never sees NOW
        self.calls += 1
        out = []
        for lab, who, body in re.findall(r'^\[(H\d+)\] \(message \d+; said by: (.*?)\) (.*)$', messages[-1]['content'], re.M):
            words = body.split()
            if 'user' in who.lower() and len(words) >= 3:
                q = ' '.join(words[:3])
                out.append(f'CLAIM: user | preference: topic | {q} | report | topic | active | {lab} "{q}"')
        text = '\n'.join(out[:8])
        return dict(text=text, finish_reason='eos', input_tokens=100, output_tokens=len(text.split()),
                    generation_ns=2_000_000, g_id=self.g_id, request_sha256='mock', mock=True)


def agent_for(tmp_path, ctx, store, *, slow=None, gen=None, router=None):
    hist = CMP.History(F.OWNER, path=tmp_path / 'live.jsonl', base=store, source_family=F.FAMILY)
    log = S.StateLog(tmp_path / 'state.jsonl')
    return AG.NACAgent(hist, gen or Gen(), pool=ctx.pool, library=ctx.library, scope=ctx.scope,
                       available_skill_ids=ctx.available_skill_ids, count_tokens=F.count_tokens, statelog=log,
                       recent_turns=0, meta=ctx.meta, slow=slow, router=router)


def test_now_claims_rebound_reaction_written_and_used_after_restart(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    ag = agent_for(tmp_path, ctx, store)
    ag.step('What exercise could help me relax after work?', level='L1M')
    r = ag.step(KNEE, level='L2')
    w = r['trace']['slow_state']['written']
    assert w['rebound_now'] == 2 and w['turn_scope_expired'] == 1 and w['reactions'] == 1
    ev = [e for e in S.StateLog(tmp_path / 'state.jsonl').events if e['kind'] == 'claims'][-1]
    user_id = f'{F.OWNER}:live:2'
    lim = next(c for c in ev['claims'] if c['value'] == LIMIT)
    assert lim['source_ids'] == [user_id] and lim['assertion_kind'] == 'report' and lim['report_order'] is not None
    assert not any(x.get('kind') == 'current_request' for x in lim['relations'])
    mood = next(c for c in ev['claims'] if c['value'] == 'tired')
    assert mood['validity'] == 'historical'                       # a turn-scoped statement does not stay current
    rea = next(c for c in ev['claims'] if c.get('kind') == 'reaction')
    assert rea['relations'][0] == dict(kind='reacts_to', targets=[f'{F.OWNER}:live:1'], feedback='reject')
    fbe = [e for e in S.StateLog(tmp_path / 'state.jsonl').events if e['kind'] == 'feedback']
    assert fbe and all(e['source_ids'] == ['NOW'] and e['feedback_kind'] == 'reject' for e in fbe)   # runtime FEEDBACK itself stays NOW-only
    # ---- restart from disk (and a raw-baseline copy of the same files)
    (tmp_path / 'none').mkdir()
    for f in ('live.jsonl', 'state.jsonl'):
        (tmp_path / 'none' / f).write_text((tmp_path / f).read_text())
    ctx.pool.memory.budget = 10_000
    seen = []

    def capture(messages, *, kind, max_new_tokens):
        seen.append((kind, messages[-1]['content']))
        return Gen()(messages, kind=kind, max_new_tokens=max_new_tokens)
    ask = 'Any other exercise ideas for my knee instead of running?'
    ag2 = agent_for(tmp_path, ctx, store, gen=capture)
    assert ag2.h.head() == ag.h.head()
    r2 = ag2.step(ask, level='L1M')
    assert user_id in r2['trace']['delivered_ids']
    final = [t for k, t in seen if k == 'final'][-1]
    assert f'Must respect (said earlier): {LIMIT}' in final and 'Earlier the user declined the help' in final
    seen.clear()
    ag3 = agent_for(tmp_path / 'none', ctx, store, gen=capture, slow=SL.SlowState(F.OWNER, 'none'))
    r3 = ag3.step(ask, level='L1M')
    final0 = [t for k, t in seen if k == 'final'][-1]
    assert user_id in r3['trace']['delivered_ids'] and r3['trace']['slow_state']['mode'] == 'none'
    assert LIMIT not in final0 and 'knee is injured' in final0     # raw baseline: the record, no slow claims


def test_model_notes_offline_persist_reload_and_shadow_runtime(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    ann = Annotator()
    path = tmp_path / 'slow.json'
    ag = agent_for(tmp_path, ctx, store, slow=SL.SlowState(F.OWNER, 'model', annotator=ann, path=path))
    ag.step('What exercise could help me relax after work?', level='L1M')
    assert ann.calls == 0                                          # a turn never waits for annotation
    ag.step(KNEE, level='L2')
    n_units = len(ag.h.store().units)
    out = ag.consolidate()
    assert out['calls'] == -(-n_units // SL.WINDOW) == ann.calls and out['units'] == n_units and out['claims'] > 0
    assert ag.consolidate()['calls'] == 0                          # nothing missing -> no call
    sha = ag.slow.sha()
    # restart from disk: same cache, same claims
    slow2 = SL.SlowState(F.OWNER, 'model', annotator=Annotator(), path=path)
    assert slow2.sha() == sha and slow2.offline_cost()['calls'] == out['calls']
    ag2 = agent_for(tmp_path, ctx, store, slow=slow2)
    ctx.pool.memory.budget = 10_000
    r = ag2.step('Any other exercise ideas for my knee instead of running?', level='L1M')
    prov = r['trace']['slow_state']
    assert prov['mode'] == 'model' and prov['write_time'] > 0 and prov['runtime_shadowed'] >= 1
    assert prov['runtime_kept_guarded'] == 2          # the knee limit and the reaction survive a preference-only note
    assert prov['cache_sha'] == sha
    # a record whose text changed loses its notes; a tampered cache file is refused
    d = json.loads(path.read_text())
    k = next(iter(d['cache']['by_unit']))
    d['cache']['by_unit'][k]['claims'] = []
    path.write_text(json.dumps(d))
    with pytest.raises(C.ContractError):
        SL.SlowState(F.OWNER, 'model', annotator=Annotator(), path=path)
    with pytest.raises(C.ContractError):
        SL.SlowState(F.OWNER, 'teacher', path=tmp_path / 'slow.json')


def test_teacher_mode_never_calls_a_model_and_fills_only_named_records(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    slow = SL.SlowState(F.OWNER, 'teacher', annotator_id='teacher:test')
    u = store.units[0]
    q = ' '.join(u.original_text.split()[:3])
    c = dict(claim_id='t1', subject='user', attribute='preference: topic', value=q, assertion_kind='report',
             source_ids=[u.unit_id], report_order=u.order, scope='topic', validity='active', relations=[], quote=q,
             kind='preference')
    slow.put_teacher(store.units, {u.unit_id: [c]})
    assert slow.consolidate(store.units) == []
    assert slow.annotated_ids(store.units) == {u.unit_id}
    claims, prov = SL.slow_claims(slow, [], store.units)
    assert prov['write_time'] == 1 and claims[0]['value'] == q


def test_live_timing_counts_a_routing_call_once(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    fake = 7_000_000_000                                           # a routing call that "took" 7 s per its receipt

    def router(c):
        return dict(policy='mock', level='L1M', call=dict(generation_ns=fake))
    ag = agent_for(tmp_path, ctx, store, router=router)
    r = ag.step('What exercise could help me relax after work?')
    h, cost = r['trace']['host_timing'], r['trace']['cost']
    assert h['route_call_generation_ms'] == 7000.0 and h['route_wall_ms'] < 1000
    assert cost['total_ms'] < 7000                                 # not wall + receipt
    assert h['first_effective_ms'] <= h['reply_done_ms'] <= h['total_wall_ms']
    assert h['turn']['final_ttft_ms'] == 0.1 and h['turn']['calls'][-1]['kind'] == 'final'


def test_staged_arm_slow_field_and_read_only_open(tmp_path):
    from metacom_pm.need_aware.adaptive_v1 import run as RUN
    ok = dict(task_id='t1', arm='L1M_notes', level='L1M', generator='G', slow='model')
    assert RUN.parse_arm(dict(ok))['slow'] == 'model'
    with pytest.raises(C.ContractError):
        RUN.parse_arm(dict(ok, slow='gold'))
    ctx, task, store = ctx_for(tmp_path)
    p = SL.cache_path(tmp_path, 'owner:1/x', 'model')
    assert p.name == 'owner_1_x.model.slow.json'
    sl = SL.SlowState(F.OWNER, 'model', annotator=Annotator(), path=p)
    sl.consolidate(list(store.units))
    ro = SL.SlowState.open(p, F.OWNER, 'model')
    assert ro.sha() == sl.sha() and ro.cache.annotator_id == 'mock-annotator'
    with pytest.raises(ValueError):
        ro.consolidate(list(store.units) + [])      # nothing missing -> but a read-only view still refuses to annotate


def test_l2_added_skill_passes_the_same_gate_as_initial_recall(tmp_path):
    class MethodGen(AG.MockGenerator):
        def __call__(self, messages, *, kind, max_new_tokens):
            r = super().__call__(messages, kind=kind, max_new_tokens=max_new_tokens)
            return dict(r, text=r['text'].replace('MORE: none', 'MORE: method: stress plan')) if kind == 'plan' else r

    class Veto:
        def __init__(self):
            self.seen = []

        def decide(self, text, card):
            self.seen.append(card)
            return dict(apply=False, p=0.1, reason='gate')
    ctx, *_ = ctx_for(tmp_path, 'Recommend cat names')
    ctx.skill_gate = Veto()
    t = AG.run_turn(ctx, 'L2', MethodGen(more='none'))
    assert ctx.skill_gate.seen == ['k-stress-plan'] and t.skill is None          # found at L2, vetoed like recall
    assert 'skill_gate_none_l2' in t.fallbacks and t.expansion == dict(kind='method', delivered=False, gate_veto=True)
    assert t.trace()['skill_gate']['stage'] == 'l2_method'
    ctx2, *_ = ctx_for(tmp_path, 'Recommend cat names')
    t2 = AG.run_turn(ctx2, 'L2', MethodGen(more='none'))                       # no gate: unchanged behaviour
    assert t2.skill is not None and t2.skill['skill_id'] == 'k-stress-plan'
