"""NAC B Assessment (journal PR120): observation binding, strict parsing, stale refusal, consumption, EXPAND
re-assessment, self-check control. Synthetic fixtures + SCRIPTED model text: these tests assert the CONTRACT (fields
reach consumers, identities change, failures are refused), never that a real model judges correctly."""
import pytest

from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import assessment as AS
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import evidence as EV
from metacom_pm.need_aware.adaptive_v1 import skills as K
from metacom_pm.need_aware.adaptive_v1 import state as S

import nac_b_fixtures as F

RECENT = [dict(role='user', content='I have only ten minutes before my shift starts.'),
          dict(role='assistant', content='Maybe try a short breathing exercise first.')]


def ctx_for(tmp_path, query=F.QUERIES['x'], *, recent=RECENT, library=True, budget=60, tid='t1'):
    task = C.parse_runtime(F.task_row(tmp_path / tid, tid, query, recent=recent))
    records, meta = EV.resolve(task, tmp_path / tid)
    store = EV.build_store(records, task, meta)
    pool = EV.EvidencePool(store, F.count_tokens, budget=budget, meta=meta)
    return AG.Context(task_id=task.task_id, owner_id=task.owner_id, query=task.user_query, recent=task.recent(),
                      situation=store.situation, count_tokens=F.count_tokens, store=store, pool=pool, meta=meta,
                      library=K.CardLibrary(F.cards()) if library else None, scope=task.scope,
                      available_skill_ids=task.catalog['skill_ids'], max_level=task.max_level,
                      observation_sha=task.observation_sha)


class Scripted:
    """Returns fixed text per call kind (a callable may build it from the request); records every request."""

    def __init__(self, **texts):
        self.texts, self.calls, self.requests = texts, [], []

    def __call__(self, messages, *, kind, max_new_tokens):
        self.calls.append(kind); self.requests.append(messages)
        t = self.texts.get(kind, 'A plain reply.')
        t = t(messages) if callable(t) else t
        fr = 'length' if t.startswith('<TRUNC>') else 'eos'
        return dict(text=t.replace('<TRUNC>', ''), finish_reason=fr, input_tokens=10, output_tokens=5,
                    generation_ns=1000, first_token_latency_ns=100, g_id='scripted')


POST = AG.NACConfig(assessment='post')


# ------------------------------------------------------------------ observation identity / stale refusal
def test_observation_identity_changes_with_every_input_and_stale_envelope_is_refused(tmp_path):
    ctx = ctx_for(tmp_path)
    t = AG.Turn(ctx, 'L1M', POST)
    base = AS.observe(ctx, t.units, t.refs, 'post_retrieval')
    assert [u.is_current_user for u in base.recent] == [True, False]
    variants = [AS.observe(ctx, t.units[:-1], t.refs, 'post_retrieval'),
                AS.observe(ctx, t.units, t.refs, 'post_expansion')]
    ctx2 = ctx_for(tmp_path, 'Work is still hard. Any suggestions?', tid='t2')
    variants.append(AS.observe(ctx2, t.units, t.refs, 'post_retrieval'))
    ctx3 = ctx_for(tmp_path, recent=RECENT[:1], tid='t3')
    variants.append(AS.observe(ctx3, t.units, t.refs, 'post_retrieval'))
    shas = {base.sha()} | {v.sha() for v in variants}
    assert len(shas) == 5                                            # query / recent / units / phase all bind
    env = AS.parse('GOAL: plan the week', base)
    assert env.require(base) is env.state
    with pytest.raises(AS.StaleAssessment):
        env.require(variants[0])


def test_recent_turn_that_is_also_delivered_keeps_one_identity(tmp_path):
    ctx = ctx_for(tmp_path)
    t = AG.Turn(ctx, 'L1M', POST)
    u = t.units[0]
    rec, info = AS.recent_units(ctx.task_id, [dict(role='user' if u.is_current_user else 'assistant',
                                                   content=u.original_text)] + RECENT, t.units)
    assert info['deduplicated_with_evidence'] == [0] and len(rec) == 2


# ------------------------------------------------------------------ strict parsing
def test_strict_drops_fabricated_quotes_and_unbound_constraints_legacy_unchanged(tmp_path):
    ctx = ctx_for(tmp_path)
    t = AG.Turn(ctx, 'L1M', POST)
    obs = AS.observe(ctx, t.units, t.refs, 'post_retrieval')
    text = '\n'.join([
        'GOAL: get one suggestion for work stress',
        'NEED: practical_help | explicit | asks for suggestions',
        'CLAIM: user | time limit | ten minutes | report | turn | active | R1 "only ten minutes before my shift"',
        'CLAIM: user | likes | morning runs | report | topic | active | H1 "I love morning runs"',      # fabricated
        'CONSTRAINT: only ten minutes | R1 "only ten minutes before my shift"',
        'CONSTRAINT: no gym access | H1 "no gym"',                                                     # unbound
        'UNKNOWN: what kind of work'])
    env = AS.parse(text, obs)
    st = env.state
    assert [c['attribute'] for c in st['claims']] == ['time limit']
    assert st['claims'][0]['source_ids'] == [f'{ctx.task_id}:recent:0']          # a recent turn is citable evidence
    assert st['fast']['constraints'] == ['only ten minutes']
    assert sorted(x[0] for x in env.receipt['dropped']) == ['claim', 'constraint']
    assert env.receipt['need_reasons'] == [['practical_help', 'explicit', 'asks for suggestions']]
    legacy, rec = S.parse_extraction(text, t.refs, t.units, ctx.query)             # old default: no drop, no R labels
    assert 'only ten minutes' in legacy['fast']['constraints'] and 'no gym access' in legacy['fast']['constraints']
    assert 'strict' not in rec


def test_truncated_assessment_falls_back_and_is_recorded(tmp_path):
    ctx = ctx_for(tmp_path)
    g = Scripted(assess='<TRUNC>GOAL: something\nCONSTRAINT: x | NOW "Work"')
    t = AG.run_turn(ctx, 'L1M', g, POST)
    tr = t.trace()['assessment']
    assert tr['parser_status'] == 'fallback_raw' and 'assessment_unusable_fallback_to_records' in t.fallbacks
    assert 'Must respect' not in t.final_messages()[-1]['content']


# ------------------------------------------------------------------ consumption: the assessed fields change behaviour
def test_post_assessment_fields_reach_the_final_prompt_and_change_it(tmp_path):
    support = Scripted(assess='GOAL: be heard about work\nNEED: emotional_listening | inferred | sounds worn out\n'
                              'AFFECT: exhausted')
    task = Scripted(assess='GOAL: one quick suggestion\nNEED: practical_help | explicit | asks for suggestions\n'
                           'UNKNOWN: what kind of work the user does')
    t1 = AG.run_turn(ctx_for(tmp_path, tid='a'), 'L1M', support, POST)
    t2 = AG.run_turn(ctx_for(tmp_path, tid='b'), 'L1M', task, POST)
    assert support.calls == ['assess', 'final'] and task.calls == ['assess', 'final']
    f1, f2 = t1.final_messages()[-1]['content'], t2.final_messages()[-1]['content']
    assert 'Possibly wants (a guess, check it lightly): to be listened to' in f1
    assert 'Possible feeling (an interpretation, not a fact): exhausted' in f1
    assert 'The user asked for: practical help' in f2 and 'Still unknown: what kind of work' in f2
    assert 'ask one short question' in f2 and 'answer directly, without extra questions' in f1
    used = {c['consumer']: c['fields'] for c in t2.trace()['assessment']['consumed']}
    assert {'goal', 'need', 'gaps'} <= set(used['final_prompt_notes']) and 'gaps' in used['final_guidance']
    assert t2.plan_row()['model_call_count'] == 1                     # one declared understanding call at L1


def test_ordinary_request_gets_no_psychological_profile_and_direct_answer(tmp_path):
    g = Scripted(assess='GOAL: a name for a grey cat\nNEED: ordinary | explicit | asks for a name')
    t = AG.run_turn(ctx_for(tmp_path, F.QUERIES['ordinary']), 'L1M', g, POST)
    final = t.final_messages()[-1]['content']
    assert 'feeling' not in final.lower() and 'Readiness' not in final
    assert 'Do not turn this into emotional support' in final and 'answer directly' in final


def test_assessed_goal_requeries_skills_and_trace_records_it(tmp_path):
    ctx = ctx_for(tmp_path)
    g = Scripted(assess='GOAL: plan one small step for work stress\nNEED: practical_help | explicit | asks')
    t = AG.run_turn(ctx, 'L1MK', g, POST)
    sk = next(c for c in t.trace()['assessment']['consumed'] if c['consumer'] == 'skill_query')
    assert sk['fields'] == ['goal', 'need'] and sk['skill_after'] == 'k-stress-plan'
    assert t.skill_trace.get('assessment_query') is True


def test_evidence_roles_follow_the_state_and_unknown_when_uncited(tmp_path):
    ctx = ctx_for(tmp_path)
    t0 = AG.Turn(ctx, 'L1M', POST)
    lab = {v: k for k, v in t0.refs.items()}
    h1 = next(iter(sorted(lab)))
    quote = ' '.join(next(u for u in t0.units if u.unit_id == lab[h1]).original_text.split()[:4])
    g = Scripted(assess=f'GOAL: suggestions\nCLAIM: user | said | x | report | topic | historical | {h1} "{quote}"')
    t = AG.run_turn(ctx, 'L1M', g, POST)
    roles = t.trace()['assessment']['evidence_roles']
    assert roles[lab[h1]] == 'background'
    assert all(r in AS.ROLES for r in roles.values())
    assert list(roles.values()).count('unknown') == len(roles) - 1


# ------------------------------------------------------------------ L2 EXPAND: state re-assessed on the new observation
def test_post_expand_reassesses_state_on_new_records_legacy_only_replans(tmp_path):
    def review(msgs):
        body = msgs[-1]['content']
        last = [ln for ln in body.splitlines() if ln.startswith('[H')][-1]
        lab, text = last[1:last.index(']')], last.split(') ', 1)[1]
        q = ' '.join(text.split()[:4])
        return f'GOAL: suggestions\nCLAIM: user | expanded fact | {q} | report | topic | active | {lab} "{q}"\nDO: suggest | x'
    plan = 'GOAL: suggestions\nNEED: practical_help | asks\nDO: suggest | one step\nMORE: memory: morning runs'
    for mode in ('post_expand', 'none'):
        g = Scripted(plan=plan, review=review)
        t = AG.run_turn(ctx_for(tmp_path, budget=25, tid=mode), 'L2', g, AG.NACConfig(assessment=mode))
        assert g.calls == ['plan', 'review', 'final'] and t.expansion['added']
        attrs = [c['attribute'] for c in t.state['claims']]
        if mode == 'post_expand':
            tr = t.trace()['assessment']
            assert tr['phase'] == 'post_expansion' and 'expanded fact' in attrs
            assert set(t.expansion['added']) <= set(tr['evidence_roles'])
            assert 'Write the complete state lines again' in g.requests[1][-1]['content']
        else:
            assert 'expanded fact' not in attrs and 'assessment' not in t.trace()
            assert 'Rewrite only the plan lines' in g.requests[1][-1]['content']


# ------------------------------------------------------------------ D3 compute control
def test_self_check_is_draft_then_revise_without_state(tmp_path):
    g = Scripted(draft='Draft answer.', final='Revised answer.')
    t = AG.run_turn(ctx_for(tmp_path), 'L1M', g, AG.NACConfig(self_check=True))
    assert g.calls == ['draft', 'final'] and t.reply == 'Revised answer.'
    last = g.requests[1]
    assert last[-2] == dict(role='assistant', content='Draft answer.') and 'Check your draft reply' in last[-1]['content']
    assert 'assessment' not in t.trace() and t.trace()['self_check']['draft_chars'] == len('Draft answer.')


def test_defaults_keep_legacy_identity_and_request_sequence(tmp_path):
    assert AG.NACConfig().identity() == AG.NACConfig(assessment='none', self_check=False).identity()
    assert AG.NACConfig(assessment='post').identity() != AG.NACConfig().identity()
    g = AG.MockGenerator()
    AG.run_turn(ctx_for(tmp_path), 'L1M', g)
    assert g.calls == ['final']


def test_verified_state_d2_uses_the_same_a1_renderer_without_an_assess_call(tmp_path):
    ctx = ctx_for(tmp_path)
    t0 = AG.Turn(ctx, 'L1M', POST)
    ids = [u.unit_id for u in t0.units]
    st = dict(schema_version=C.STATE_SCHEMA, task_id=ctx.task_id, observation_sha='', claims=[], slow_refs=[],
              fast=dict(goal='one small step', situation='unknown', affect='unknown', need=['practical_help'],
                        readiness='unknown', constraints=['only ten minutes'], gaps=[], unknowns=[]),
              source_status={}, parser_status='ok', model_id='A-verified', version='a')
    ctx.forced = dict(evidence_ids=ids, state=st)
    g = Scripted()
    t = AG.run_turn(ctx, 'L1M', g, POST)
    final = t.final_messages()[-1]['content']
    assert g.calls == ['final'] and 'Possibly wants (a guess, check it lightly): practical help' in final
    assert 'Must respect: only ten minutes' in final
    ctx.forced = dict(evidence_ids=ids, state=st)
    legacy = AG.run_turn(ctx, 'L1M', Scripted(), AG.NACConfig()).final_messages()[-1]['content']
    assert 'Possibly wants' not in legacy                                # v2 legacy renderer never shows NEED


def test_prepare_run_config_flags_fresh_and_conflict_with_prev(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
    import prepare_run as PR
    cfg, _ = PR.inherited_config([], None, dict(assessment='post', self_check=None))
    assert cfg.assessment == 'post' and cfg.self_check is False
