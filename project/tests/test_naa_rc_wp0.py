"""Synthetic structural fixtures only. No professional skill or model result."""
from copy import deepcopy
import json

import pytest

from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.requirement_centric.contracts import Evidence, LegalScope, RuntimeTask
from metacom_pm.need_aware.requirement_centric.diagnostics import KnowItem, Supply, compile_diagnostic, wp1_slots
from metacom_pm.need_aware.requirement_centric.providers import SkillProvider, method_digest, RIGHTS
from metacom_pm.rl1v3.semcap.identity import classify_source


DOC = 'Fixture document. Ask which box. Stop when declined. End.'


def admit(r):
    # B (RC-A1/A4): admission needs the host-pinned release digest and the located source documents.
    return SkillProvider(r, expected_sha256=digest(r), documents={text_hash(DOC): dict(raw=DOC.encode(), text=DOC)})


def release():
    source = dict(span_id='span1', source_id='fixture-source', document_sha256=text_hash(DOC),
                  extracted_text_sha256=text_hash(DOC), locator='fixture section',
                  text='Ask which box. Stop when declined.', span_sha256=text_hash('Ask which box. Stop when declined.'),
                  rights={k: dict(status='allowed', evidence='SYNTHETIC TEST ONLY') for k in RIGHTS})
    skill = dict(skill_id='fixture1', version='v1', family_id='fixture-family', status='reviewed_research_skill',
                 content_type='procedure', purpose='Organise a requested box task.',
                 entry_conditions=['User requests this fixture task.'], required_inputs=['box'],
                 exclusions=['Only listening requested.'], stop_conditions=['User declines.'],
                 steps=[dict(step_id='s1', text='Ask which box.', source_span='span1', kind='quotation'),
                        dict(step_id='s2', text='Stop when declined.', source_span='span1', kind='quotation')],
                 execution_checks=['Check the chosen box is the one requested.'],
                 allowed_adaptations=['Wording only.'], risk_class='low_risk_text_support', source_spans=['span1'],
                 # B v2: SYNTHETIC review records (test fixture only, never a real review)
                 reviews=[dict(reviewer_id=i, role=role, kind=kind, decision='accept', evidence_ref='TEST FIXTURE',
                               scope=sc)
                          for i, role, kind, sc in [('fake-reviewer-1', 'source_reviewer', 'human', ''),
                                                    ('fake-reviewer-2', 'independent_reviewer', 'human', ''),
                                                    ('fake-ai', 'source_fidelity', 'ai', ''),
                                                    ('fake-researcher', 'researcher_use_confirmation', 'human', 'TEST-EXP')]])
    skill['method_sha256'] = method_digest(skill)
    second = deepcopy(skill)
    second.update(skill_id='fixture2', purpose='Another box option.')
    second['method_sha256'] = method_digest(second)
    return dict(protocol='naa-rc-skill-release-v2', release_id='SYNTHETIC_TEST_ONLY', status='released',
                skills=[skill, second], sources=[source])


def scope(**kw):
    return LegalScope(**dict(dict(owner='u', cutoff=5, permitted_sources=frozenset({'e1', 'n', 'h', 'long'}),
                                  permitted_skill_sources=frozenset({'fixture-source'}),
                                  admit_statuses=frozenset({'exploratory_candidate', 'reviewed_research_skill'}),
                                  experiment='TEST-EXP'), **kw))


def task():
    return RuntimeTask.parse(dict(task_id='t', owner='u', cutoff=5, query='Help with a box.', recent=[]))


def evidence(key='e1', text='I prefer the blue box.', **kw):
    return Evidence(**dict(dict(evidence_id=key, owner='u', order=1, speaker='user', text=text,
                               text_sha256=text_hash(text)), **kw))


def render(provider, **kw):
    return provider.render('fixture1', 'v1', scope(), count_tokens=len, budget=5000, **kw)


def test_multi_candidate_none_and_no_gold_routing():
    p = admit(release())
    result = p.shortlist(task(), scope())
    assert len(result['candidates']) == 2 and result['none_allowed'] and result['applicability'] == 'unknown'
    assert p.render(None, None, scope(), count_tokens=len, budget=1)[0] is None
    assert render(p, user_declined=True)[0] is None


@pytest.mark.parametrize('change', ['source', 'method', 'step', 'reviewer', 'ai_review'])
def test_tampered_or_unreviewed_release_rejected(change):
    r = release()
    s = r['skills'][0]
    if change == 'source':
        r['sources'][0]['text'] += ' changed'
    elif change == 'method':
        s['purpose'] = 'changed'
    elif change == 'step':
        s['steps'][0]['source_span'] = 'missing'
        s['method_sha256'] = method_digest(s)
    else:
        if change == 'reviewer':
            s['reviews'][1]['reviewer_id'] = s['reviews'][0]['reviewer_id']
        else:
            s['reviews'][1]['kind'] = 'AI'
        s['method_sha256'] = method_digest(s)
    with pytest.raises(ValueError):
        SkillProvider(r)


@pytest.mark.parametrize('change', ['unknown_license', 'revoked_source', 'revoked_skill', 'permission', 'draft'])
def test_permissions_rechecked_on_load_and_render(change):
    r, sc = release(), scope()
    if change == 'unknown_license':
        r['sources'][0]['rights']['inference']['status'] = 'unknown'
    elif change == 'revoked_source':
        sc = scope(revoked_ids=frozenset({'fixture-source'}))
    elif change == 'revoked_skill':
        sc = scope(revoked_ids=frozenset({'fixture1', 'fixture2'}))
    elif change == 'permission':
        sc = scope(permitted_skill_sources=frozenset())
    else:
        r['status'] = 'draft'
    p = admit(r)
    assert p.catalog(sc) == []
    with pytest.raises(ValueError):
        p.render('fixture1', 'v1', sc, count_tokens=len, budget=5000)


def test_same_source_views_and_no_step_pruning_or_silent_truncation():
    p = admit(release())
    raw, raw_trace = render(p, mode='S1')
    structured, s2 = render(p, mode='S2')
    bound, s3 = render(p, mode='S3', bound_inputs={'box': evidence()},
                       delivered={'e1': dict(label='H1', identity=evidence().identity)})
    assert raw_trace['source_spans'] == s2['source_spans'] == s3['source_spans']
    assert s2['base_content_sha256'] == s3['base_content_sha256']
    assert structured['reading_text'] in bound['reading_text']
    assert 'Stop when declined.' in raw['reading_text']
    assert s3['unresolved'] == []
    assert render(p, mode='S3')[1]['unresolved'] == ['box']
    assert p.render('fixture1', 'v1', scope(), count_tokens=len, budget=5)[0] is None
    with pytest.raises(ValueError):
        render(p, selected_step_ids=['s1'])
    with pytest.raises(ValueError):
        render(p, mode='S3', bound_inputs={'box': 'invented personal fact'})
    with pytest.raises(ValueError):
        p.load('wrong', 'v1', scope())
    with pytest.raises(ValueError):
        p.load('fixture1', 'wrong-version', scope())


@pytest.mark.parametrize('key', ['gold', 'reference_answer', 'direct_ids', 'skill_gold', 'holdout', 'persona'])
def test_runtime_rejects_evaluation_side_fields(key):
    row = dict(task_id='t', owner='u', cutoff=5, query='q', recent=[], **{key: 'CANARY'})
    with pytest.raises(ValueError):
        RuntimeTask.parse(row)


@pytest.mark.parametrize('kwargs', [dict(owner='foreign'), dict(order=5), dict(order=-1), dict(speaker='system'),
                                   dict(text_sha256='wrong')])
def test_evidence_owner_cutoff_role_hash(kwargs):
    with pytest.raises(ValueError):
        evidence(**kwargs).validate(scope())


def test_revoked_memory_and_assistant_provenance():
    with pytest.raises(ValueError):
        evidence().validate(scope(revoked_ids=frozenset({'e1'})))
    with pytest.raises(ValueError):
        evidence().validate(scope(memory_allowed=False))
    p = admit(release())
    e = evidence(speaker='assistant')
    out, tr = render(p, mode='S3', bound_inputs={'box': e}, delivered={'e1': dict(label='H1', identity=e.identity)})
    # B: the binding points to the delivered record (whose reader line carries the speaker label); no copied text.
    assert '- box: see record H1' in out['reading_text'] and 'I prefer the blue box.' not in out['reading_text']
    assert tr['binding'] == {'box': evidence(speaker='assistant').identity}


def supplies():
    key = evidence()
    return Supply((key,), (key, evidence('n', 'Neutral short note.', order=2)),
                  (key, evidence('h', 'Old plan for a box.', order=2)), 'Respect the current request; retain uncertainty.')


def compile_(condition, phase='Act', **kw):
    # Synthetic character counter: this test makes NO native-token budget claim.
    return compile_diagnostic(task(), supplies(), scope(), condition=condition, phase=phase,
                              situation=classify_source('naa-live', agent_log_match=True).situation,
                              count_tokens=len, chat_count_tokens=lambda ms: len(json.dumps(ms)),
                              input_cap=10000, **kw)


def test_diagnostic_invariants_and_same_d3_raw_evidence():
    supplies().validate(scope(), len)
    _, h = compile_('D2h')
    _, d = compile_('D3')
    assert h['evidence_sha256'] == d['evidence_sha256']
    assert h['explanation_sha256'] is None and d['explanation_sha256']
    with pytest.raises(ValueError):
        Supply(supplies().d1, tuple(reversed(supplies().d2n)), supplies().d2h).validate(scope(), len)
    with pytest.raises(ValueError):
        Supply(supplies().d1, supplies().d2n, (evidence(text='Changed source'),)).validate(scope(), len)
    with pytest.raises(ValueError):
        Supply(supplies().d1, supplies().d2n, (*supplies().d2h, evidence('long', 'x'*300, order=3))).validate(scope(), len)


def kq(text):
    return (KnowItem('k1', text, ('yes', 'no', 'unknown')),)


def test_know_act_isolation_and_diagnostics_not_deployable():
    with pytest.raises(ValueError):
        compile_('D3', 'Know', know_items=kq('Question?'))
    with pytest.raises(ValueError):
        compile_('D1', 'Act', know_items=kq('KNOW CANARY'))
    with pytest.raises(ValueError):
        compile_('D1', deployment=True)
    with pytest.raises(ValueError):
        compile_('K')
    p = admit(release())
    _, k = compile_('K', skill_provider=p, skill_key=('fixture1', 'v1'))
    _, d0 = compile_('D0', skill_provider=p, skill_key=('fixture1', 'v1'))
    assert k['actual_skill'] and not d0['actual_skill']
    know, _ = compile_('D1', 'Know', know_items=kq('KNOW CANARY'))
    act, _ = compile_('D1')
    assert 'KNOW CANARY' in str(know) and 'KNOW CANARY' not in str(act)


def test_wp1_schedule_has_no_double_billing_and_bounded_outputs():
    ids = [f't{i}' for i in range(48)]
    slots = wp1_slots(ids, ids[24:])
    assert len(slots) == 864
    assert sum(x['phase'] == 'Know' for x in slots) == 288
    assert sum(x['max_new_tokens'] for x in slots) == 258048
    assert len(wp1_slots(ids, ids[24:], d3_ineligible=ids[:2])) == 860
    assert wp1_slots([], []) == []
    with pytest.raises(ValueError):
        wp1_slots(['t'], ['not-a-task'])
