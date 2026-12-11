"""NAC v1.2 B2/B3: revision r1 host guards (each 'avoid' case of the instruction) and Assessment a2 fixes.
Engineering tests on hand-made claims; they say nothing about semantic accuracy of a relation model."""
from metacom_pm.need_aware.adaptive_v1 import assessment as AS
from metacom_pm.need_aware.adaptive_v1 import revision as RV


def claim(cid, value, *, subject='user', attribute='preference: place', scope='persistent', validity='active',
          kind=None, assertion='explicit', src=('H1',), order=1, now=False):
    rel = [dict(kind='current_request')] if now else []
    return dict(claim_id=cid, subject=subject, attribute=attribute, value=value, scope=scope, validity=validity,
                assertion_kind=assertion, source_ids=list(src), relations=rel, report_order=order, quote=value,
                **({'kind': kind} if kind else {}))


def one(old, new, rel):
    merged, log = RV.revise([old], [new], [dict(new=0, old=old['claim_id'], relation=rel)])
    return {c['claim_id']: c for c in merged}, log[0]


def test_local_exception_keeps_the_base_and_stays_local():
    # audit example: quiet place preference; "this weekend I can't go out" is a window exception, not a new preference
    base = claim('s1', 'quiet place to prepare')
    wk = claim('n', 'cannot go out this weekend', attribute='constraint: going out', scope='window', src=(), now=True)
    m, lg = one(base, wk, 'local_exception')
    assert lg['op'] == 'local_exception' and m['s1']['validity'] == 'active' and m['n']['validity'] == 'local_exception'
    # the same judgment on a persistent-scoped claim is refused (temporary restriction must not become long-term)
    m, lg = one(base, dict(wk, scope='persistent'), 'local_exception')
    assert lg['op'] == 'unresolved' and lg['downgraded'].startswith('G4') and m['s1']['validity'] == 'active'


def test_temporal_change_keeps_history_and_needs_later_report():
    old = claim('s1', 'works night shifts', attribute='situation: job', order=1)
    new = claim('n', 'now works day shifts', attribute='situation: job', order=5)
    m, lg = one(old, new, 'temporal_change')
    assert lg['op'] == 'temporal_change' and m['s1']['validity'] == 'historical'      # kept, not deleted
    m, lg = one(old, dict(new, report_order=0), 'temporal_change')
    assert lg['op'] == 'unresolved' and lg['downgraded'].startswith('G7') and m['s1']['validity'] == 'active'


def test_inference_and_unknown_never_overwrite_facts():
    old = claim('s1', 'has two children', attribute='situation: family')
    m, lg = one(old, claim('n', 'has no children', attribute='situation: family', assertion='inferred', order=3), 'correction')
    assert lg['op'] == 'unresolved' and lg['downgraded'].startswith('G3') and m['s1']['validity'] == 'active'
    m, lg = one(old, claim('n', 'unknown', attribute='situation: family', order=3), 'correction')
    assert lg['op'] == 'unresolved' and lg['downgraded'].startswith('G6') and m['s1']['validity'] == 'active'


def test_different_subjects_or_events_are_not_merged():
    old = claim('s1', 'lost job last month', attribute='event: job')
    other = claim('n', 'lost job last month', subject='my brother', attribute='event: job', order=3)
    m, lg = one(old, other, 'correction')
    assert lg['op'] == 'unrelated' and m['s1']['validity'] == 'active' and not m['n']['relations']


def test_one_refusal_is_not_a_permanent_preference():
    req = claim('s1', 'help me draft a message to my friend', attribute='goal: current request', scope='turn')
    no = claim('n', 'never mind, not now', attribute='goal: current request', scope='turn', src=(), now=True)
    m, lg = one(req, no, 'retract')
    assert lg['op'] == 'retract' and m['s1']['validity'] == 'withdrawn'
    assert all(c['scope'] != 'persistent' for c in m.values())              # no persistent "dislikes messages" claim
    m, lg = one(req, dict(no, assertion_kind='inferred'), 'retract')
    assert lg['op'] == 'unresolved'                                         # G3 before G5: inference cannot retract


def test_unbound_claims_and_unknown_old_ids_are_refused():
    old = claim('s1', 'likes walking', attribute='preference: activity')
    m, lg = one(old, claim('n', 'likes running', attribute='preference: activity', src=(), order=4), 'correction')
    assert lg['op'] == 'unresolved' and lg['downgraded'].startswith('G1')
    _, log = RV.revise([old], [claim('n', 'x', order=4)], [dict(new=0, old='s99', relation='correction')])
    assert log[0]['op'] == 'refused'


def test_rule_relation_baseline_only_sees_subject_topic_and_cues():
    old = claim('s1', 'quiet place to prepare')
    assert RV.rule_relation(old, claim('n', 'quiet place to prepare', order=2)) == 'same_or_refine'
    # a paraphrased correction without cue words is invisible to the rule baseline -> unresolved
    assert RV.rule_relation(old, claim('n', 'a lively cafe works better for me', order=2)) == 'unresolved'
    assert RV.rule_relation(old, claim('n', 'actually a lively cafe', order=2)) == 'correction'


def _st(need, gaps, status='ok', constraints=()):
    return dict(parser_status=status, claims=[], fast=dict(goal='draft an email', need=list(need), gaps=list(gaps),
                                                          constraints=list(constraints), affect='unknown', readiness='unknown'))


def test_a2_empty_gaps_is_not_nothing_missing_and_partial_is_not_assessed():
    g1, _ = AS.guidance(_st(['practical_help'], []))
    assert any('Nothing essential is missing' in x for x in g1)             # a1 behaviour kept for replay
    g2, _ = AS.guidance_a2(_st(['practical_help'], []), {})
    assert not any('Nothing essential' in x or 'answer directly' in x for x in g2)
    assert AS.gap_status(_st([], [])) == 'none_reported' and AS.gap_status(_st([], [], status='partial')) == 'not_assessed'
    assert AS.gap_status(_st([], ['which day'])) == 'reported'


def test_a2_unknown_or_inferred_need_does_not_exclude_emotional_support():
    assert any('emotional support' in x for x in AS.guidance(_st(['unknown'], []))[0])          # a1 skip
    assert not any('emotional support' in x for x in AS.guidance_a2(_st(['unknown'], []), {})[0])
    inferred = dict(need_reasons=[['practical_help', 'inferred', 'r']])
    assert not any('emotional support' in x for x in AS.guidance_a2(_st(['practical_help'], []), inferred)[0])
    explicit = dict(need_reasons=[['practical_help', 'explicit', 'r']])
    assert any('emotional support' in x for x in AS.guidance_a2(_st(['practical_help'], []), explicit)[0])


def test_a2_need_view_drops_policy_actions_and_separates_mode_from_hypothesis():
    rec = dict(need_reasons=[['clarify', 'explicit', 'r'], ['emotional_listening', 'inferred', 'r'],
                             ['practical_help', 'explicit', 'r']])
    nv = AS.need_view(_st(['clarify', 'emotional_listening', 'practical_help'], []), rec)
    assert nv['policy_hints_dropped'] == ['clarify'] and nv['requested_mode'] == ['practical_help']
    assert nv['hypotheses'] == ['emotional_listening'] and 'practical_task' in nv['task_domain']


def test_consumption_check_reports_constraints_that_did_not_reach_the_consumer():
    st = _st(['practical_help'], [], constraints=['no travel this week'])
    st['claims'] = [dict(validity='local_exception', value='cannot go out this weekend')]
    assert AS.consumption_check(st, 'Notes: no travel this week; cannot go out this weekend')['missing'] == []
    miss = AS.consumption_check(st, 'Notes: draft an email')['missing']
    assert {m['kind'] for m in miss} == {'constraint', 'local_exception'}


# ------------------------------------------------------------------ dependency d1 (B4) engineering checks
import torch  # noqa: E402

from metacom_pm.need_aware.adaptive_v1 import dependency as DP  # noqa: E402


def test_unknown_admissibility_and_unlabelled_edges_give_no_gradient():
    torch.manual_seed(0)
    m = DP.DependencyScorer(4)
    xa, xc, xp = torch.randn(3, 4), torch.randn(1, 4), torch.randn(2, 4)
    ps = torch.tensor([0, 2])
    y = torch.tensor([DP.MASK, DP.MASK, DP.MASK]); dep = torch.full((2, 3), DP.MASK)
    loss = DP.case_loss(m, xa, xc, xp, ps, y, dep)
    loss.backward()
    assert loss.item() == 0.0 and all(p.grad is None or float(p.grad.abs().sum()) == 0.0 for p in m.parameters())
    m.zero_grad()
    y = torch.tensor([1, DP.MASK, 0])
    DP.case_loss(m, xa, xc, xp, ps, y, dep).backward()
    assert float(m.u.weight.grad.abs().sum()) > 0


def test_dependency_scorer_shapes_and_coverage_receipt():
    m = DP.DependencyScorer(5)
    s, r = m(torch.randn(4, 5), torch.randn(1, 5), torch.randn(3, 5), torch.tensor([0, 1, 2]), return_rel=True)
    assert s.shape == (4,) and r.shape == (3, 4, len(DP.RELATIONS))
    case = DP.Case('c', 'f', 'ctx', [DP.Proposition('p1', 'a'), DP.Proposition('p2', 'b', status='unknown')],
                   [DP.Action('a1', 'x')], dep={('p2', 'a1'): DP.RELATIONS.index('prerequisite')})
    cov = DP.coverage(case)['a1']
    assert cov == dict(labelled=1, unlabelled=1, unknown_prerequisites=1)   # unlabelled is reported, not 'irrelevant'
