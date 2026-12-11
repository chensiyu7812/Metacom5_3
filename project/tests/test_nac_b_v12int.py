"""NAC v1.2 integration B1/B2: each confirmed root cause is REPRODUCED on the legacy path (kept for replay) and shown
fixed on the new versioned path (a3 / r2 / nac-state-v13 / pipeline v13). CPU only; every model output is a labelled
MOCK -- these tests prove the host does not corrupt correct semantics, never semantic ability."""
from dataclasses import dataclass
import hashlib

import pytest

from metacom_pm.need_aware.adaptive_v1 import agent as AG
from metacom_pm.need_aware.adaptive_v1 import assess3 as A3
from metacom_pm.need_aware.adaptive_v1 import assessment as AS
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import pipeline as P
from metacom_pm.need_aware.adaptive_v1 import policy as PO
from metacom_pm.need_aware.adaptive_v1 import revision as REV
from metacom_pm.need_aware.adaptive_v1 import slowstate as SL
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.agent import companion as CMP
from metacom_pm.rl1v3.semcap import identity as I

import nac_b_fixtures as F
from test_nac_b_agent import ctx_for


@dataclass(frozen=True)
class U:
    unit_id: str
    order: int
    original_text: str
    is_current_user: bool = True
    speaker_label: str = 'current user'

    @property
    def original_text_sha256(self):
        return hashlib.sha256(self.original_text.encode()).hexdigest()


def claim(cid, value, *, src, order, ak='report', kind='situation', subject='user', role='current_user', **kw):
    return dict(claim_id=cid, subject=subject, attribute=f'{kind}: job', value=value, assertion_kind=ak, source_ids=src,
                report_order=order, scope='persistent', validity='active', relations=[], kind=kind, source_role=role,
                order_basis='native' if order is not None else 'unknown', **kw)


# ------------------------------------------------------------------ F01 time coordinates
def test_f01_legacy_negative_recent_order_blocks_a_correction_and_a3_uses_native_order(tmp_path):
    ctx, task, store = ctx_for(tmp_path, recent=[dict(role='user', content='Actually I work at the library now.'),
                                                 dict(role='assistant', content='Thanks for the update.')])
    # legacy a1: the visible turn gets order -(len-i) while the history record has a positive order
    rec, _ = AS.recent_units(ctx.task_id, ctx.recent)
    assert rec[0].order < 0
    old = dict(claim('c1', 'bakery', src=['syn-fam1:m3'], order=3), relations=[])
    old.pop('order_basis'); old.pop('source_role')
    new = dict(old, claim_id='c2', value='library', source_ids=[rec[0].unit_id], report_order=rec[0].order,
               quote='Actually I work at the library now', relations=[])
    merged, log = S.update([old], [new], version='v2')
    assert log[0]['op'] == 'unresolved'                        # an explicit correction judged unresolved (F01)
    assert REV.guard(old, new, 'correction')[0] == 'unresolved'
    # a3: the host gives the visible turn its native order (the same axis as the record)
    ctx.recent_ids = [dict(source_id='syn-fam1:m8', order=8), dict(source_id='syn-fam1:m9', order=9)]
    units, _ = A3.recent_units(ctx)
    assert [u.order for u in units] == [8, 9] and units[0].unit_id == 'syn-fam1:m8'
    new3 = claim('c2', 'library', src=[units[0].unit_id], order=units[0].order, ak='report')
    old3 = claim('c1', 'bakery', src=['syn-fam1:m3'], order=3)
    m, lg = REV.revise_r2([old3], [new3], [dict(new=0, old='c1', relation='correction')])
    assert lg[0]['op'] == 'correction' and m[0]['validity'] == 'superseded'


def test_f01_unknown_order_stays_unknown_never_a_display_number(tmp_path):
    ctx, *_ = ctx_for(tmp_path, recent=[dict(role='user', content='Actually I work at the library now.'),
                                        dict(role='assistant', content='Noted.')])
    units, rec = A3.recent_units(ctx)                      # no host identity given
    assert all(u.order is None and not u.native for u in units) and rec['alias'] == 2
    new = claim('c2', 'library', src=[units[0].unit_id], order=None)
    old = claim('c1', 'bakery', src=['syn-fam1:m3'], order=3)
    rel, why = REV.guard_r2(old, new, 'correction')
    assert rel == 'unresolved' and why.startswith('G7u')
    legacy = dict(old, report_order=-2, order_basis='native')      # a legacy negative order is not comparable either
    assert REV.order_of(legacy) == ('unknown', None)
    with pytest.raises(C.ContractError):                            # an unknown order never carries a number
        C.validate_claim(dict(new, report_order=5), schema=C.STATE_SCHEMA_V13)


# ------------------------------------------------------------------ F02 identity / persistence
def test_f02_legacy_text_dedupe_merges_two_events_and_a3_keeps_both(tmp_path):
    ctx, task, store = ctx_for(tmp_path, recent=[dict(role='user', content='Work has been really hard to handle lately.'),
                                                 dict(role='assistant', content='I hear you.')])
    delivered = [u for u in store.units if u.original_text == 'Work has been really hard to handle lately.']
    assert delivered and delivered[0].unit_id == 'syn-fam1:m0'
    rec, info = AS.recent_units(ctx.task_id, ctx.recent, delivered)
    assert info['deduplicated_with_evidence'] == [0]          # legacy: the later utterance was deleted (same text)
    ctx.recent_ids = [dict(source_id='syn-fam1:m8', order=8), dict(source_id='syn-fam1:m9', order=9)]
    units, rec3 = A3.recent_units(ctx, delivered)
    assert units[0].unit_id == 'syn-fam1:m8' and rec3['same_text_distinct_events'] == [['syn-fam1:m0', 'syn-fam1:m8']]
    ctx.recent_ids = [dict(source_id='syn-fam1:m0', order=0), dict(source_id='syn-fam1:m9', order=9)]
    units, rec3 = A3.recent_units(ctx, delivered)             # the SAME event delivered twice keeps one identity
    assert rec3['same_event_delivered'] == ['syn-fam1:m0'] and [u.unit_id for u in units] == ['syn-fam1:m9']


def test_f02_legacy_recent_alias_is_not_relocatable_and_a3_writes_real_ids(tmp_path):
    ctx, *_ = ctx_for(tmp_path, recent=[dict(role='user', content='I moved to Osaka last month.'),
                                        dict(role='assistant', content='How is it going?')])
    rec, _ = AS.recent_units(ctx.task_id, ctx.recent)
    assert rec[0].unit_id == 't1:recent:0'                     # legacy id: task-local alias, unknown to every store
    ctx2, *_ = ctx_for(tmp_path / 'b', recent=[dict(role='user', content='I moved to Osaka last month.'),
                                               dict(role='assistant', content='How is it going?')])
    ctx2.recent_ids = [dict(source_id='syn-u1:live:0', order=8), dict(source_id='syn-u1:live:1', order=9)]
    obs = A3.observe(ctx2, [], {})
    env = A3.parse('CLAIM: user | event: move | moved to Osaka | report | persistent | active | R1 "moved to Osaka"', obs)
    c = env.state['claims'][0]
    assert c['source_ids'] == ['syn-u1:live:0'] and c['report_order'] == 8 and c['order_basis'] == 'native'


# ------------------------------------------------------------------ F03 source role
def test_f03_legacy_labels_every_assistant_turn_as_you_and_a3_uses_the_host_situation(tmp_path):
    ctx, *_ = ctx_for(tmp_path, recent=[dict(role='user', content='My boss yells a lot.'),
                                        dict(role='assistant', content='I would quit that job, honestly.')])
    ctx.dialogue_situation = I.IMPORTED_HUMAN
    rec, _ = AS.recent_units(ctx.task_id, ctx.recent)
    assert rec[1].speaker_label == 'assistant (you, earlier)'          # legacy: an imported human supporter as 'you'
    ctx.recent_ids = [dict(source_id='e:m8', order=8), dict(source_id='e:m9', order=9)]
    units, _ = A3.recent_units(ctx)
    assert units[1].speaker_label == 'previous human supporter (not you)' and units[1].source_role == 'imported_human_supporter'
    obs = A3.observe(ctx, [], {})
    assert '(message 9; previous human supporter (not you))' in A3.messages(obs, None)[1]['content']
    env = A3.parse('CLAIM: assistant | plan: advice | suggested quitting | report | turn | historical | R2 "quit that job"', obs)
    c = env.state['claims'][0]
    assert c['subject'] == 'previous human supporter (not you)' and c['source_role'] == 'imported_human_supporter'
    assert any(r.get('kind') == 'subject_rebound' for r in c['relations'])
    # a supporter's words never revise what the user said (G9)
    sup = claim('c9', 'library', src=['e:m9'], order=9, ak='report', role='imported_human_supporter')
    usr = claim('c1', 'bakery', src=['e:m3'], order=3)
    assert REV.guard_r2(usr, sup, 'correction')[0] == 'unresolved'


# ------------------------------------------------------------------ F04 feedback write-back and target
def test_f04_assessment_feedback_reaches_the_live_log_and_names_its_target(tmp_path):
    ctx, task, store = ctx_for(tmp_path)

    class Gen(AG.MockGenerator):
        def __call__(self, messages, *, kind, max_new_tokens):
            r = super().__call__(messages, kind=kind, max_new_tokens=max_new_tokens)
            if kind == 'assess' and 'I tried that' in messages[-1]['content']:
                r = dict(r, text='GOAL: plan\nFEEDBACK: reject | NOW "I tried that"')
            return r
    hist = CMP.History(F.OWNER, path=tmp_path / 'live.jsonl', base=store, source_family=F.FAMILY)
    log = S.StateLog(tmp_path / 'state.jsonl')
    ag = AG.NACAgent(hist, Gen(), pool=ctx.pool, library=ctx.library, scope=ctx.scope,
                     available_skill_ids=ctx.available_skill_ids, count_tokens=F.count_tokens, statelog=log,
                     recent_turns=2, meta=ctx.meta, cfg=AG.NACConfig(assessment='post'))
    ag.step('Any suggestions for work stress?', level='L1M')
    r = ag.step('I tried that and it did not help.', level='L1M')
    t = r['trace']
    assert t['assessment']['phase'] == 'post_retrieval'
    assert len(S.StateLog(tmp_path / 'state.jsonl').feedback()) == 1     # was 0: read from extract_receipt only
    # a3 + reaction_v13: a thank-you / refusal is aimed at the action reacted to, else left unidentified
    uu = U('syn-u1:live:4', 12, 'Thanks, the walk idea was nice but I will skip journaling.')
    acts = [dict(action_id='act:x:P1', content='take a short walk after work', reply_unit_id='syn-u1:live:3'),
            dict(action_id='act:x:P2', content='write in a journal tonight', reply_unit_id='syn-u1:live:3')]
    fb = dict(kind='reject', bind='bound', source_ids=['NOW'],
              target=dict(status='bound', unit_id='syn-u1:live:3', quote='write in a journal'))
    r = SL.reaction_v13(fb, uu, acts)
    rel = r['relations'][0]
    assert rel['target_status'] == 'action' and rel['targets'] == ['act:x:P2']
    r = SL.reaction_v13(dict(fb, target=dict(status='bound_record', unit_id='syn-u1:live:3')), uu, acts)
    assert r['relations'][0]['target_status'] == 'reply'          # two actions, no quote: not 'all suggestions'
    r = SL.reaction_v13(dict(fb, target=dict(status='unknown')), uu, acts)
    assert r['relations'][0]['target_status'] == 'unidentified' and r['relations'][0]['targets'] == []
    assert SL.reaction_v13(dict(fb, kind='correct'), uu, acts) is None   # a correction revises a fact, not a reaction


# ------------------------------------------------------------------ F06 versions + counterexamples
def test_f06_r1_output_breaks_the_v1_state_protocol_and_r2_validates_as_v13():
    old = dict(claim('c1', 'send me daily reminders', src=['m:1'], order=1, kind='plan'))
    old.pop('order_basis'); old.pop('source_role')
    new = dict(old, claim_id='c2', value='stop the reminders', source_ids=['m:5'], report_order=5,
               assertion_kind='explicit', attribute='plan: request reminders')
    merged, _ = REV.revise([old], [new], [dict(new=0, old='c1', relation='retract')])
    assert merged[0]['validity'] == 'withdrawn'
    row = dict(schema_version=C.STATE_SCHEMA, task_id='t', observation_sha='', fast=dict(
        goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[], gaps=[],
        unknowns=[]), slow_refs=[], claims=merged, source_status={}, parser_status='ok', model_id='m', version='x')
    with pytest.raises(C.ContractError):
        C.validate_state(row)                                   # legacy protocol has no 'withdrawn'
    m2, lg = REV.revise_r2([old], [dict(new, source_role='current_user')], [dict(new=0, old='c1', relation='retract')])
    C.validate_state(dict(row, schema_version=C.STATE_SCHEMA_V13, claims=m2))
    assert m2[0]['validity'] == 'withdrawn' and 'withdrew' in S.render_state(dict(row, claims=m2), {})
    back = REV.undo(m2, lg[0]['revision_id'])                   # recoverable
    assert back[0]['validity'] == 'active'


@pytest.mark.parametrize('case', ['different_event', 'different_subject', 'source_role', 'retract_fact',
                                  'earlier_order', 'low_confidence', 'inferred', 'unknown_value', 'wide_exception'])
def test_f06_revision_counterexamples(case):
    old = claim('c1', 'went hiking with Ana', src=['m:3'], order=3, kind='event')
    new = claim('c2', 'went hiking alone', src=['m:9'], order=9, kind='event', ak='report')
    rel = 'correction'
    j = {}
    if case == 'different_event':
        old['event_ref'], new['event_ref'] = 'ev:sat', 'ev:sun'
    elif case == 'different_subject':
        new['subject'] = "user's sister"
    elif case == 'source_role':
        new['source_role'] = 'imported_human_supporter'
    elif case == 'retract_fact':
        rel = 'retract'; new['assertion_kind'] = 'explicit'
    elif case == 'earlier_order':
        new['report_order'] = 1
    elif case == 'low_confidence':
        j = dict(p=0.2)
    elif case == 'inferred':
        new['assertion_kind'] = 'inferred'
    elif case == 'unknown_value':
        new['value'] = 'unknown'
    elif case == 'wide_exception':
        rel = 'local_exception'
    ver = 'nac-revision-r2.1' if case == 'retract_fact' else REV.REVISION_VERSION_R2   # r2.2 case: see the test below
    m, lg = REV.revise_r2([old], [new], [dict(new=0, old='c1', relation=rel, **j)], version=ver)
    assert lg[0]['op'] in ('coexist', 'unrelated', 'unresolved') and lg[0].get('downgraded')
    assert m[0]['validity'] == 'active'                         # the old claim is never destroyed by a refused judgment


def test_f06_statelog_replays_revisions_and_undo(tmp_path):
    log = S.StateLog(tmp_path / 's.jsonl')
    with pytest.raises(ValueError):
        log.add('revision', claims=[], judgments=[])            # must name its versions
    a = claim('c1', 'bakery', src=['m:3'], order=3)
    log.add('revision', claims=[a], judgments=[], revision_version=REV.REVISION_VERSION_R2,
            state_schema=C.STATE_SCHEMA_V13)
    b = claim('c1', 'library', src=['m:9'], order=9, quote='actually the library')
    log.add('revision', claims=[b], judgments=[dict(new=0, old='c1', relation='correction')],
            revision_version=REV.REVISION_VERSION_R2, state_schema=C.STATE_SCHEMA_V13)
    claims, lg = S.StateLog(tmp_path / 's.jsonl').current()
    assert [c['validity'] for c in claims] == ['superseded', 'active'] and claims[1]['claim_id'] != 'c1'
    log.add('revision_undo', revision_id=lg[-1]['revision_id'])
    claims, _ = S.StateLog(tmp_path / 's.jsonl').current()
    assert claims[0]['validity'] == 'active'


# ------------------------------------------------------------------ policy gate (B6 consequences the host can verify)
def test_policy_gate_violation_unknown_and_no_automatic_question():
    hard = {'S1'}
    plans, choice, rec = PO.parse('PLAN P1: user | go for a run\nDEP P1: S1 | limits | violated | can run\nFITS P1: yes | fun\n'
                                  'PLAN P2: user | walk\nDEP P2: S2 | needs | unknown | has time\nFITS P2: yes | gentle\n'
                                  'CHOOSE: P1 | direct', {'S1': 'c1', 'S2': 'c2'})
    d = PO.gate(plans, choice, hard)
    assert 'P1' in d['refused'] and d['plan_id'] == 'P2' and d['mode'] == 'conditional' and d['fallback']
    plans, choice, _ = PO.parse('PLAN P1: assistant | explain options\nDEP P1: S2 | needs | unknown | budget\n'
                                'FITS P1: conditional | depends\nCHOOSE: P1 | conditional', {'S2': 'c2'})
    d = PO.gate(plans, choice, hard)
    assert d['mode'] == 'conditional' and d['question'] is None    # unknown did not turn into a question
    assert 'Do not suggest' in PO.render_decision(PO.gate(*PO.parse(
        'PLAN P1: user | run\nDEP P1: S1 | limits | violated | x\nFITS P1: yes | y\nCHOOSE: none | listen', {'S1': 'c1'})[:2],
        hard), {'P1': dict(content='run', needs=[])})


# ------------------------------------------------------------------ pipeline: budget, roles, replay determinism
def _gen():
    return P.ScriptedGenerator(dict(
        assess=['GOAL: ideas\nCLAIM: user | constraint: running | cannot run, knee injured | explicit | persistent | '
                'active | NOW "my knee is injured"'],
        relate=['REL: C1 | S1 | temporal_change | 0.9'],
        policy=['PLAN P1: user | morning run\nDEP P1: S1 | limits | violated | can run\nFITS P1: yes | x\nCHOOSE: P1 | direct'],
        final=['ok']))


def test_pipeline_budget_counts_every_precall_and_skips_relate_before_policy(tmp_path):
    ctx, *_ = ctx_for(tmp_path, query='Sadly my knee is injured, ideas?')
    ctx.max_pre_calls = 2
    prior = [claim('c0', 'runs every morning', src=['syn-fam1:m2'], order=2, kind='constraint')]
    prior[0]['attribute'] = 'constraint: running'
    t = P.run_turn(P.ComposedTurn(ctx, prior_claims=prior), _gen())
    assert t.budget['pre_calls'] == 2 and t.budget['skipped'] == ['relate'] and [c['kind'] for c in t.calls] == [
        'assess', 'policy', 'final']
    assert [c['role'] for c in t.calls] == ['assessment', 'policy', 'generator']
    ctx.max_pre_calls = 0
    t = P.run_turn(P.ComposedTurn(ctx), _gen())
    assert [c['kind'] for c in t.calls] == ['final'] and t.budget['skipped'] == ['assess', 'policy']


def test_5_1_bounded_skips_relate_and_is_not_mechanism_evidence_full_mechanism_runs_it_and_counts_extension(tmp_path):
    ctx, *_ = ctx_for(tmp_path, query='Sadly my knee is injured, ideas?')
    ctx.max_pre_calls = 2
    prior = [claim('c0', 'runs every morning', src=['syn-fam1:m2'], order=2, kind='constraint')]
    prior[0]['attribute'] = 'constraint: running'
    t = P.run_turn(P.ComposedTurn(ctx, prior_claims=prior), _gen())
    m = t.mechanism()
    assert m['condition'] == 'bounded' and m['relate_needed'] and not m['stages_ran']['relate']
    assert m['complete'] is False and m['budget_extension'] == 0 and m['skipped'] == ['relate']
    assert t.trace()['mechanism'] == m
    t = P.run_turn(P.ComposedTurn(ctx, P.PipelineConfig(condition='full_mechanism'), prior_claims=prior), _gen())
    m = t.mechanism()
    assert [c['kind'] for c in t.calls] == ['assess', 'relate', 'policy', 'final']
    assert m['complete'] is True and m['budget_extension'] == 1 and m['task_max_pre_calls'] == 2
    assert m['effective_max_pre_calls'] == 3 and m['revision_applied']
    # no pairs -> relate is not needed; bounded is then complete without an extension
    t = P.run_turn(P.ComposedTurn(ctx), _gen())
    assert t.mechanism()['relate_needed'] is False and t.mechanism()['complete'] is True
    assert t.mechanism()['budget_extension'] == 0
    with pytest.raises(ValueError):
        P.ComposedTurn(ctx, P.PipelineConfig(condition='bigger'))
    assert P.PipelineConfig().identity() != P.PipelineConfig(condition='full_mechanism').identity()


def test_pipeline_live_agent_reload_rebuilds_the_same_state(tmp_path):
    ctx, task, store = ctx_for(tmp_path)
    hist = CMP.History(F.OWNER, path=tmp_path / 'live.jsonl', base=store, source_family=F.FAMILY)
    log = S.StateLog(tmp_path / 'state.jsonl')
    ag = P.ComposedAgent(hist, _gen(), statelog=log, pool=ctx.pool, library=ctx.library, scope=ctx.scope,
                         available_skill_ids=ctx.available_skill_ids, count_tokens=F.count_tokens, meta=ctx.meta)
    r = ag.step('I want to exercise but my knee is injured.')
    t = r['trace']
    assert t['reloaded_state_equal'] and t['decision']['refused'] and t['reload']['ok'] if 'ok' in (t['reload'] or {}) \
        else t['reloaded_state_equal']
    claims, _ = S.StateLog(tmp_path / 'state.jsonl').current()
    assert claims[0]['source_ids'] == ['syn-u1:live:0'] and claims[0]['report_order'] == 8


# ------------------------------------------------------------------ F08 role binding + staged replay of the composed path
def test_f08_role_bindings_reach_the_manifest_and_the_composed_path_replays(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
    import _common as X
    import json
    import prepare_run as PR
    from metacom_pm.need_aware.adaptive_v1 import run as RUN
    F.build_bundle(tmp_path / 'b')
    man, files, _ = X.bundle(tmp_path / 'b')
    tasks = {t.task_id: t for e in X.by_role(files, 'runtime').values() for t in C.load_runtime(e['path'])}
    root = next(e['path'] for e in files.values() if e['role'] == 'history_root')
    lib = X.library(files)
    arms = [RUN.parse_arm(dict(task_id='syn-x', arm='V13', level='L1MK', generator='G', pipeline='v13'))]
    st = PR.materialize(arms, tasks, root, lambda t: lib, tmp_path / 's0', generator='MOCK', retrieval='bm25',
                        role_bindings={'assessment': ('Qwen35', None)})
    rows = C.read_jsonl(tmp_path / 's0' / 'requests.private.jsonl')
    mf = json.loads((tmp_path / 's0' / 'MANIFEST.json').read_text())
    assert [r['kind'] for r in rows] == ['assess'] and rows[0]['model_label'] == 'MOCK-assessment'
    assert mf['model_order'] == ['MOCK-assessment'] and st['role_bindings']['generator']['label'] == 'MOCK'
    assert st['pipeline']['version'] == P.PIPELINE_VERSION
    # staged replay: the same turn reproduced from earlier outputs asks for the next role's call, byte-identical
    ctx = X.contexts([tasks['syn-x']], root, lib, F.count_tokens, AG.NACConfig(), retrieval='bm25')['syn-x']
    t, req, cid = RUN.replay(ctx, arms[0], {})
    assert req['kind'] == 'assess' and RUN.role_of(req) == 'assessment'
    out = {cid: dict(text='GOAL: help with work stress', finish_reason='eos', messages_sha256=AG.digest(req['messages']))}
    t, req2, cid2 = RUN.replay(ctx, arms[0], out)
    assert req2['kind'] == 'policy' and RUN.role_of(req2) == 'policy'
    t3, req3, _ = RUN.replay(ctx, arms[0], out)
    assert AG.digest(req3['messages']) == AG.digest(req2['messages'])


# ------------------------------------------------------------------ F13 data audience guard before any read
def test_f13_a_only_fit_is_refused_before_it_is_opened(tmp_path, monkeypatch):
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
    import accept_nac_data as AD
    from test_nac_b_accept_data import make
    from test_nac_b_learning import fit_rows
    rows, _ = fit_rows()
    inc, r2 = make(tmp_path, rows, [])
    man = json.loads((inc / 'manifest.json').read_text())
    man['files']['fit.private.jsonl']['audience'] = 'A_only'          # e.g. a dev gold file mislabelled as fit
    (inc / 'manifest.json').write_text(json.dumps(man))
    opened = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, 'read_bytes', lambda self: (opened.append(self.name), real(self))[1])
    rec = AD.accept(inc, r2)
    assert rec['status'] == 'B_REFUSED' and rec['failures'][0].startswith('guard:')
    assert 'fit.private.jsonl' not in opened and 'val.private.jsonl' not in opened
    assert all(r['audience'] in ('index', 'B_training') for r in rec['read_files'])
    g = AD.Guarded(inc)
    with pytest.raises(AD.Refused):
        g.open('reader_fit.private.jsonl', 'fit')                    # declared purpose mismatch is refused too


def test_r2_2_user_takes_back_own_statement_without_asserting_the_opposite():
    """A withheld object (withdrawal of the user's own claim): endorsement withdrawn, provenance kept, no negation."""
    old = claim('c1', 'killed the dog on purpose', src=['m:2'], order=2, kind='event')
    new = claim('c2', 'that was a joke, drop it', src=['m:10'], order=10, kind='event', ak='explicit')
    m, lg = REV.revise_r2([old], [new], [dict(new=0, old='c1', relation='retract')])
    o = next(c for c in m if c['claim_id'] == 'c1')
    assert lg[0]['op'] == 'retract' and o['validity'] == 'withdrawn' and o['source_ids'] == ['m:2']
    assert o['value'] == 'killed the dog on purpose' and len(m) == 2          # nothing negated, nothing deleted
    row = dict(fast=dict(goal='unknown', need=[], gaps=[], constraints=[]), claims=m)
    txt = S.render_state(row, {})
    assert 'took this back' in txt and 'opposite is not implied' in txt and 'no longer asked for' not in txt
    # a fact the user did not state (supporter / unknown source) is still corrected, never retracted
    old2 = dict(old, source_role='unknown_supporter')
    m2, lg2 = REV.revise_r2([old2], [new], [dict(new=0, old='c1', relation='retract')])
    assert lg2[0]['op'] == 'unresolved' and 'G11' in (lg2[0].get('downgraded') or lg2[0].get('reason') or '')


# ------------------------------------------------------------------ 5.3 behaviour gate (characterisation)
def _c(kind, *, validity='active', ak='explicit', role='current_user', now=True):
    return dict(claim_id='c1', subject='user', attribute=f'{kind}: x', kind=kind, value='v', assertion_kind=ak,
                source_ids=[] if now else ['u1'], relations=[dict(kind='current_request')] if now else [],
                validity=validity, source_role=role, scope='session')


def test_5_3_only_a_user_said_constraint_in_force_is_hard_soft_kinds_and_inferences_never_are():
    assert PO.hard_constraint(_c('constraint'))
    for k in ('preference', 'feeling', 'need', 'appraisal', 'situation', 'fact'):
        assert not PO.hard_constraint(_c(k)), k                       # soft preference / emotion / need stay soft
    assert not PO.hard_constraint(_c('constraint', ak='inferred'))      # an unconfirmed inference is never hard
    assert not PO.hard_constraint(_c('constraint', ak='unknown'))
    assert not PO.hard_constraint(_c('constraint', role='imported_human_supporter', now=False))   # not the user's words
    assert not PO.hard_constraint(_c('constraint', validity='withdrawn'))
    notes, labels, hard = PO.state_notes([_c('preference'), _c('constraint')], dict(constraints=[]), {})
    assert len(hard) == 1 and labels[next(iter(hard))] == 'c1' and 'must respect' not in notes.split('\n')[1]


def test_5_3_no_dependency_found_is_not_feasibility_unjudged_plan_is_at_most_conditional_known_gap():
    """policy v1 (the D1 identity): a given plan without FITS is admitted as 'conditional' (never 'yes'), so the H3
    fallback can still pick it. Recorded as a known gap (D1 counts it: final_unjudged_plan); a fix is a new policy
    version with its own evaluation, not a silent edit."""
    plans, choice, rec = PO.parse('FITS P1: no | clashes\nCHOOSE: P1 | direct', {},
                                  [('assistant', 'plan one'), ('assistant', 'plan two')])
    assert plans['P2']['fits'] is None and 'fits_missing:P2' in rec['issues']
    d = PO.gate(plans, choice, set())
    assert d['plan_id'] == 'P2' and d['mode'] == 'conditional' and d['fallback']     # never 'direct' / 'yes'
