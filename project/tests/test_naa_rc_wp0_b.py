"""B's RC-WP0 CPU tests (synthetic fixtures only; no professional skill, no model, no result)."""
from copy import deepcopy
import json

import pytest

from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.requirement_centric import diagnostics as D
from metacom_pm.need_aware.requirement_centric.contracts import Evidence, LegalScope, RuntimeTask, parse_plan
from metacom_pm.need_aware.requirement_centric.providers import RIGHTS, SkillProvider, method_digest, normalise
from metacom_pm.rl1v3.semcap import identity as I

SRC = 'Ask which box the person means. Offer one small option. Stop when the person declines.'
DOC = '<p>Intro.</p><p>Ask which box the person means.  Offer one small option. Stop when the person declines.</p>'


def rv(i, role, kind='human', decision='accept', scope=''):
    return dict(reviewer_id=i, role=role, kind=kind, decision=decision, evidence_ref='SYNTHETIC', scope=scope)


# SYNTHETIC review records for tests only -- never a real review
EXPLORATORY_REVIEWS = [rv('ai1', 'source_fidelity', 'ai'), rv('res', 'researcher_use_confirmation', scope='EXP1')]
REVIEWS = dict(exploratory=EXPLORATORY_REVIEWS,
               reviewed=EXPLORATORY_REVIEWS + [rv('rv1', 'source_reviewer'), rv('rv2', 'independent_reviewer')])


def skill(sid='fx1', **kw):
    level = kw.get('level', 'reviewed')
    s = dict(skill_id=sid, version='v1', family_id='FX', status=dict(exploratory='exploratory_candidate',
                                                                    reviewed='reviewed_research_skill')[level],
             content_type='procedure',
             purpose='Help organise a requested box task.', entry_conditions=['The user asks for help with a box task.'],
             required_inputs=['which box'], exclusions=['The user only wants to talk.'],
             stop_conditions=['The user declines.'],
             steps=[dict(step_id='s1', text='Ask which box the person means.', source_span='sp1', kind='quotation'),
                    dict(step_id='s2', text='Offer one small optional step.', source_span='sp1', kind='adaptation'),
                    dict(step_id='s3', text='Do not claim the step already worked.', source_span=None,
                         kind='safety_guardrail')],
             execution_checks=['The reply names one concrete option.'], allowed_adaptations=['Wording only.'],
             risk_class='low_risk_text_support', source_spans=['sp1'],
             reviews=REVIEWS[kw.pop('level', 'reviewed')])
    s.update(kw)
    s['method_sha256'] = method_digest(s)
    return s


def release(*skills, doc=DOC):
    src = dict(span_id='sp1', source_id='fx-src', document_sha256=text_hash(doc), extracted_text_sha256=text_hash(doc),
               locator='fixture p2', text=SRC, span_sha256=text_hash(SRC),
               rights={k: dict(status='allowed', evidence='SYNTHETIC') for k in RIGHTS})
    return dict(protocol='naa-rc-skill-release-v2', release_id='SYNTHETIC', status='released',
                skills=list(skills or [skill()]), sources=[src])


def docs(doc=DOC):
    return {text_hash(doc): dict(raw=doc.encode(), text=doc)}


def admit(r, doc=DOC):
    return SkillProvider(r, expected_sha256=digest(r), documents=docs(doc))


def scope(**kw):
    return LegalScope(**{**dict(owner='u', cutoff=10, permitted_sources=frozenset({'e1', 'e2', 'e1h', 'a', 'b'}),
                                permitted_skill_sources=frozenset({'fx-src'}),
                                admit_statuses=frozenset({'exploratory_candidate', 'reviewed_research_skill'}),
                                experiment='EXP1'), **kw})


def ev(key, order, text, speaker='user'):
    return Evidence(evidence_id=key, owner='u', order=order, speaker=speaker, text=text, text_sha256=text_hash(text))


def task(query='Can you help me with the box task?', recent=()):
    return RuntimeTask.parse(dict(task_id='g1:a', owner='u', cutoff=10, query=query,
                                  recent=[dict(role=r, content=c) for r, c in recent]))


# ------------------------------------------------------------------ provenance / views / admission
def test_step_provenance_kinds():
    SkillProvider(release())
    bad = skill()
    bad['steps'][2]['source_span'] = 'sp1'          # a guardrail may not claim a source
    bad['method_sha256'] = method_digest(bad)
    with pytest.raises(ValueError):
        SkillProvider(release(bad))
    only = skill(steps=[dict(step_id='g', text='Be kind.', source_span=None, kind='research_assumption')])
    with pytest.raises(ValueError):
        SkillProvider(release(only))
    unknown = skill(steps=[dict(step_id='x', text='Ask.', source_span='sp1', kind='paraphrase')])
    with pytest.raises(ValueError):
        SkillProvider(release(unknown))


def test_views_hide_internal_ids_and_share_conditions():
    p = admit(release())
    out = {m: p.render('fx1', 'v1', scope(), mode=m, count_tokens=len, budget=5000) for m in ('S1', 'S2', 'S3')}
    for text, tr in out.values():
        t = text['reading_text']
        assert not any(x in t for x in ('fx1', 'sp1', 's1.', '[s', 'FX', 'skill_id', '{'))
        assert 'Use only when:' in t and 'Do not use when:' in t and 'Stop or change approach when:' in t
    (s1, t1), (s2, t2), (s3, t3) = out['S1'], out['S2'], out['S3']
    assert SRC in s1['reading_text'] and 'Steps:' not in s1['reading_text']
    assert t2['body_sha256'] == t3['body_sha256'] and t2['base_content_sha256'] == t3['base_content_sha256']
    assert t1['body_sha256'] != t2['body_sha256']
    assert t2['step_provenance'] == {'quotation': 1, 'adaptation': 1, 'safety_guardrail': 1, 'research_assumption': 0}
    assert '- which box: not known yet' in s3['reading_text'] and t3['unresolved'] == ['which box']


def test_document_verification_and_admission():
    p = admit(release())
    assert p.admitted and p.document_check['spans'] == {'sp1': 'normalised'} and p.catalog(scope())
    plain = 'x ' + SRC + ' y'
    assert admit(release(doc=plain), plain).document_check['spans'] == {'sp1': 'verbatim'}
    other = 'A different document.'
    r = SkillProvider(release(doc=other), expected_sha256=digest(release(doc=other)), documents=docs(other))
    assert r.document_check['spans'] == {'sp1': 'absent'} and not r.admitted and r.catalog(scope()) == []
    assert p.verify_documents({})['spans'] == {'sp1': 'document_missing'}
    bad_raw = {text_hash(DOC): dict(raw=DOC.encode() + b' ', text=DOC)}
    bad_text = {text_hash(DOC): dict(raw=DOC.encode(), text=DOC + ' ')}
    assert p.verify_documents(bad_raw)['spans'] == {'sp1': 'document_hash_mismatch'}
    assert p.verify_documents(bad_text)['spans'] == {'sp1': 'extracted_text_mismatch'}
    # no pinned digest or no documents -> structure checked, nothing legal
    assert SkillProvider(release()).catalog(scope()) == []
    assert SkillProvider(release(), documents=docs()).catalog(scope()) == []
    with pytest.raises(ValueError):
        SkillProvider(release(), expected_sha256='0' * 64, documents=docs())
    assert normalise('“fiﬁ” &amp;  x') == '"fifi" & x'


# ------------------------------------------------------------------ discovery
def test_shortlist_query_policy_none_and_ranking():
    a = skill('fx1')
    b = skill('fx2', purpose='Plan a weekend trip.', entry_conditions=['The user wants travel ideas.'],
              required_inputs=['dates'], exclusions=['No travel wanted.'])
    p = admit(release(a, b))
    r = p.shortlist(task('Any thoughts?', recent=[('user', 'I need travel ideas for a weekend trip.')]), scope())
    assert [c['skill_id'] for c in r['candidates']][0] == 'fx2' and r['none_allowed']
    none = p.shortlist(task('Hello there.'), scope())
    assert none['candidates'] == [] and none['catalog_size'] == 2
    assert len(p.shortlist(task('Hello there.'), scope(), keep_zero=True)['candidates']) == 2
    text, labels = SkillProvider.catalog_text(p.catalog(scope()))
    assert labels == {'K1': ('fx1', 'v1'), 'K2': ('fx2', 'v1')} and 'fx1' not in text


def test_provider_binding_requires_delivered_identity():
    p = admit(release())
    e = ev('e2', 2, 'I prefer the blue box.')
    ok, _ = p.render('fx1', 'v1', scope(), mode='S3', bound_inputs={'which box': e},
                     delivered={'e2': dict(label='H1', identity=e.identity)}, count_tokens=len, budget=5000)
    assert '- which box: see record H1' in ok['reading_text'] and 'blue box' not in ok['reading_text']
    assert 'who said each record is shown there' in ok['reading_text']
    for delivered in ({}, {'e2': dict(label='H1', identity='changed')},
                      {'e2': dict(label='H1', identity=e.identity), 'x': dict(label='H1', identity='y')}):
        with pytest.raises(ValueError):
            p.render('fx1', 'v1', scope(), mode='S3', bound_inputs={'which box': e}, delivered=delivered,
                     count_tokens=len, budget=5000)


# ------------------------------------------------------------------ diagnostics
def supply(note='Answer the current request; the box preference is from earlier.'):
    k = ev('e2', 2, 'I prefer the blue box.')
    return D.Supply((k,), (ev('e1', 1, 'The weather was mild.'), k), (ev('e1h', 1, 'I liked the red box.'), k), note)


def comp(cond, phase='Act', **kw):
    return D.compile_diagnostic(task(), supply(), scope(), condition=cond, phase=phase, situation=I.SAME_AGENT,
                                count_tokens=len, chat_count_tokens=lambda ms: len(json.dumps(ms)), input_cap=20000,
                                skill_provider=admit(release()), skill_key=('fx1', 'v1'), **kw)


def test_condition_contents_and_reader_format():
    d0, t0 = comp('D0')
    d1, t1 = comp('D1')
    m, tm = comp('M')
    k, tk = comp('K')
    d3, t3 = comp('D3')
    last = lambda ms: ms[-1]['content']
    assert R.RAW_HEADER not in last(d0) and not t0['actual_skill'] and t0['evidence_ids'] == []
    assert R.RAW_HEADER in last(d1) and '[H1] (message 2; said by: current user) I prefer the blue box.' in last(d1)
    assert t1['actual_skill'] and tm['evidence_ids'] == ['e2'] and not tm['actual_skill']
    assert tk['actual_skill'] and tk['evidence_ids'] == []
    c = last(d3)
    assert c.index(D.D3_HEADER) < c.index(D.CURRENT) and c.endswith(task().query)
    assert d0[0] == d1[0] == d3[0]                    # one common system prompt (NAA v2)


def test_know_format_parse_and_isolation():
    items = (D.KnowItem('k1', 'Whose preference is the blue box?', ('user', 'someone else', 'unknown')),
             D.KnowItem('k2', 'Is the red box current?', ('yes', 'no', 'unknown')))
    know, tr = comp('D2h', 'Know', know_items=items)
    act, _ = comp('D2h')
    assert 'K1. Whose preference' in know[-1]['content'] and 'Whose preference' not in str(act)
    labels = tr['ref_labels'].values()
    ok = D.parse_know('K1: user | H2\nK2: no | H1, H2', items, labels)
    assert ok['format_ok'] and ok['answers'] == {'k1': dict(choice='user', refs=['H2']),
                                                 'k2': dict(choice='no', refs=['H1', 'H2'])}
    assert not D.parse_know('K1: user | H9\nK2: no | none', items, labels)['format_ok']
    assert not D.parse_know('K1: blue | H2\nK2: no | none', items, labels)['format_ok']
    assert not D.parse_know('K1: user | H2\nK2: no | none\nextra', items, labels)['format_ok']
    assert D.parse_know('K1: user | H2', items, labels)['answers']['k2'] is None
    with pytest.raises(ValueError):
        D.KnowItem.parse(dict(know_id='k', question='q', choices=['a|b', 'c']))


def test_s3_binds_only_delivered_records_and_chronology():
    msgs, tr = comp('D1', skill_mode='S3', bound_inputs={'which box': supply().d1[0]})
    assert '- which box: see record H1' in msgs[-1]['content']
    with pytest.raises(ValueError):
        comp('K', skill_mode='S3', bound_inputs={'which box': supply().d1[0]})
    bad = D.Supply((ev('a', 3, 'x'), ev('b', 2, 'y')), (), ())
    with pytest.raises(ValueError):
        D.compile_diagnostic(task(), bad, scope(), condition='D1', phase='Act', situation=I.SAME_AGENT,
                             count_tokens=len, chat_count_tokens=len, input_cap=10**6)


def material(**kw):
    e = lambda k, o, t: dict(evidence_id=k, owner='u', order=o, speaker='user', text=t, text_sha256=text_hash(t))
    row = dict(position_id='g1:a', case_group='g1', block='joint', category='constraint_x_procedure',
               situation=I.SAME_AGENT, task=dict(task_id='g1:a', owner='u', cutoff=10, query='Help me plan a box task.',
                                                  recent=[]),
               scope=dict(owner='u', cutoff=10, permitted_sources=['e1', 'e2', 'e1h'], revoked_ids=[], memory_allowed=True),
               d1=[e('e2', 2, 'I can only do it on Sunday.')],
               d2n=[e('e1', 1, 'The weather was mild.'), e('e2', 2, 'I can only do it on Sunday.')],
               d2h=[e('e1h', 1, 'I used to do it on Saturday.'), e('e2', 2, 'I can only do it on Sunday.')],
               skills=[['fx1', 'v1']], d3_note='Only Sunday is currently possible.',
               know_items=[dict(know_id='k1', question='Which day is currently possible?',
                                choices=['Saturday', 'Sunday', 'unknown'])])
    row.update(kw)
    return row


@pytest.mark.parametrize('change', [dict(gold='CANARY'), dict(skills=[['fx1', 'v1'], ['fx2', 'v1']]),
                                    dict(skills=[]), dict(d1=[]), dict(know_items=[]), dict(category='other'),
                                    dict(position_id='g2:a')])
def test_position_material_fails_closed(change):
    row = material()
    if 'gold' in change:
        row['gold'] = 'CANARY'
    else:
        row.update(change)
    with pytest.raises((ValueError, TypeError)):
        D.PositionMaterial.parse(row)


def test_compile_position_matches_slot_schedule():
    p = admit(release())
    kw = dict(skill_provider=p, count_tokens=len, chat_count_tokens=lambda ms: len(json.dumps(ms)), input_cap=10**6)
    kw.update(experiment='EXP1', admit_statuses={'exploratory_candidate', 'reviewed_research_skill'},
              permitted_skill_sources={'fx-src'})
    joint = D.compile_position(D.PositionMaterial.parse(material()), **kw)
    personal = D.compile_position(D.PositionMaterial.parse(material(block='personal', skills=[], d3_note=None,
                                                                    category='time_update_negation')), **kw)
    assert {r['trace']['skill_trace']['skill_status'] for r in joint if r['trace']['skill_trace']} == {'reviewed_research_skill'}
    with pytest.raises(ValueError):           # formal-stage admission: a different experiment id is not confirmed
        D.compile_position(D.PositionMaterial.parse(material()), **dict(kw, experiment='OTHER'))
    assert len(joint) == 10 and len(personal) == 7
    slots = D.wp1_slots(['g1:a', 'g1:b'], ['g1:a'], model_labels=('Qwen35',), d3_ineligible=['g1:b'])
    assert len(slots) == len(joint) + len(personal)
    assert {r['logical_id'] for r in joint} >= {'g1:a|Act|M', 'g1:a|Act|K', 'g1:a|Know|D2h'}
    know = [r for r in joint if r['phase'] == 'Know']
    assert all(r['max_new_tokens'] == 128 for r in know)
    assert all('Which day' not in str(r['messages']) for r in joint if r['phase'] == 'Act')


# ------------------------------------------------------------------ R2A plan contract (WP2 interface)
def test_plan_contract():
    good = dict(requirements=[dict(rid='r1', goal='plan', beneficiary='self', strength='hard')],
                relations=[dict(rid='r1', cid='m1', role='CONSTRAIN', qualification='explicit refusal')],
                unresolved=[], reply_mode='direct_help')
    assert parse_plan(good, {'m1'})[0] is good
    assert parse_plan(good, {'m2'}) == (None, 'unknown_candidate')
    many = deepcopy(good)
    many['requirements'] = [dict(rid=f'r{i}', goal='g', beneficiary='self', strength='soft') for i in range(5)]
    assert parse_plan(many, {'m1'}) == (None, 'requirements_count')
    bad = deepcopy(good)
    bad['relations'][0]['role'] = 'MAYBE'
    assert parse_plan(bad, {'m1'})[1] == 'relation_fields'
    assert parse_plan(dict(good, extra=1), {'m1'}) == (None, 'unexpected_or_missing_fields')


# ------------------------------------------------------------------ v2 statuses (researcher 2026-12-01 evening)
def test_exploratory_and_reviewed_statuses():
    explo = skill(level='exploratory')
    p = admit(release(explo))
    assert [c['status'] for c in p.catalog(scope())] == ['exploratory_candidate']
    assert p.catalog(scope(admit_statuses=frozenset({'reviewed_research_skill'}))) == []   # formal stage refuses it
    assert p.catalog(scope(experiment='EXP2')) == []                                        # confirmation is per experiment
    _, tr = p.render('fx1', 'v1', scope(), count_tokens=len, budget=5000)
    assert tr['skill_status'] == 'exploratory_candidate' and tr['experiment'] == 'EXP1'


@pytest.mark.parametrize('reviews', [
    [rv('ai1', 'source_fidelity', 'ai')],                                                    # no researcher confirmation
    [rv('res', 'researcher_use_confirmation', scope='EXP1')],                                # no fidelity cross-check
    [rv('ai1', 'source_fidelity', 'ai'), rv('res', 'researcher_use_confirmation', 'ai', scope='EXP1')],  # AI as human
    [rv('ai1', 'source_fidelity', 'ai', 'reject'), rv('res', 'researcher_use_confirmation', scope='EXP1')],
    [rv('ai1', 'source_fidelity', 'ai'), rv('res', 'researcher_use_confirmation', scope='')],
])
def test_exploratory_requirements_fail_closed(reviews):
    s = skill(level='exploratory')
    s['reviews'] = reviews
    s['method_sha256'] = method_digest(s)
    with pytest.raises(ValueError):
        SkillProvider(release(s))


def test_reviewed_needs_two_distinct_humans_and_v1_never_runtime():
    s = skill()
    s['reviews'] = EXPLORATORY_REVIEWS + [rv('rv1', 'source_reviewer'), rv('rv1', 'independent_reviewer')]
    s['method_sha256'] = method_digest(s)
    with pytest.raises(ValueError):
        SkillProvider(release(s))
    s['reviews'] = EXPLORATORY_REVIEWS + [rv('rv1', 'source_reviewer'), rv('ai2', 'independent_reviewer', 'ai')]
    s['method_sha256'] = method_digest(s)
    with pytest.raises(ValueError):
        SkillProvider(release(s))
    old = skill(status='draft', reviews=[])
    r1 = dict(release(old), protocol='naa-rc-skill-release-v1')
    assert admit(r1).catalog(scope()) == [] and admit(r1).protocol == 'naa-rc-skill-release-v1'


def test_preview_any_status_never_legal():
    d = skill(status='draft', reviews=[])
    p = SkillProvider(release(d))
    pv = p.preview('fx1', 'v1', count_tokens=len)
    assert pv['preview_only'] and not pv['runtime_legal'] and pv['status'] == 'draft' and 'Steps:' in pv['text']
    assert p.catalog(scope()) == []
    with pytest.raises(ValueError):
        p.render('fx1', 'v1', scope(), count_tokens=len, budget=5000)


def test_normalisation_v2_closing_punctuation():
    assert normalise('in Chapter 3 ). Next ( see x )') == 'in Chapter 3). Next (see x)'
    assert normalise('not   a <b>word</b> , changed') == 'not a word, changed'


def test_plan_contract_malformed_types():
    good = dict(requirements=[dict(rid='r1', goal='plan', beneficiary='self', strength='hard')],
                relations=[dict(rid='r1', cid=['m1'], role='SUPPORT', qualification='')],
                unresolved=[], reply_mode='direct_help')
    assert parse_plan(good, {'m1'}) == (None, 'relation_field_types')
    assert parse_plan(dict(good, reply_mode=['x'], relations=[]), {'m1'})[0] is None
    assert parse_plan(dict(good, relations=[]), ['m1', ['bad']])[0] is not None


def test_cli_release_audit_and_compile_need_pinned_digest_and_documents(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('rc_prepare', Path(__file__).parents[1] / 'scripts/need_aware/rc_prepare.py')
    rc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rc)
    raw = tmp_path / 'doc.html'
    raw.write_text(DOC)
    txt = tmp_path / 'doc.txt'
    txt.write_text(DOC)
    man = tmp_path / 'docs.json'
    man.write_text(json.dumps(dict(protocol='naa-rc-source-documents-manifest-v1', documents=[dict(
        document_sha256=text_hash(DOC), raw_path=str(raw), extracted_text_path=str(txt),
        extracted_text_sha256=text_hash(DOC), extraction='identity (synthetic)')])))
    rel = release(skill(level='exploratory'))
    relp = tmp_path / 'release.json'
    relp.write_text(json.dumps(rel))
    matp = tmp_path / 'material.jsonl'
    matp.write_text(json.dumps(material()) + '\n')
    out = tmp_path / 'rows.jsonl'
    rc.main(['release-audit', '--release', str(relp), '--documents-manifest', str(man), '--expected-release-sha256',
             digest(rel), '--permitted-source', 'fx-src', '--experiment', 'EXP1', '--admit', 'exploratory_candidate'])
    base = ['compile-wp1', '--material', str(matp), '--release', str(relp), '--documents-manifest', str(man),
            '--experiment', 'EXP1', '--admit', 'exploratory_candidate', '--permit-skill-source', 'fx-src', '--out', str(out)]
    rc.main(base + ['--expected-release-sha256', digest(rel)])
    assert len(out.read_text().splitlines()) == 10
    with pytest.raises(SystemExit):
        rc.main(base + ['--expected-release-sha256', '0' * 64])
    txt.write_text(DOC + ' tampered')
    with pytest.raises(SystemExit):
        rc.main(base + ['--expected-release-sha256', digest(rel)])


def test_position_without_matched_background_omits_d2_and_d3():
    p = admit(release())
    kw = dict(skill_provider=p, count_tokens=len, chat_count_tokens=lambda ms: len(json.dumps(ms)), input_cap=10**6,
              experiment='EXP1', admit_statuses={'exploratory_candidate', 'reviewed_research_skill'},
              permitted_skill_sources={'fx-src'})
    rows = D.compile_position(D.PositionMaterial.parse(material(d2n=[], d2h=[], d3_note=None)), **kw)
    assert sorted(r['condition'] for r in rows) == ['D0', 'D1', 'D1', 'K', 'M']          # Know D1 + Act D0/D1/M/K
    assert len(D.wp1_slots(['g1:a'], ['g1:a'], ('m',), d3_ineligible=['g1:a'], d2_ineligible=['g1:a'])) == len(rows)
    for bad in (dict(d2n=[]), dict(d2n=[], d2h=[])):                                       # one-sided / D3 without D2h
        with pytest.raises(ValueError):
            D.PositionMaterial.parse(material(**bad))


def test_confirm_use_only_from_a_recorded_instruction(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('rc_prepare', Path(__file__).parents[1] / 'scripts/need_aware/rc_prepare.py')
    rc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rc)
    d = skill(status='draft', reviews=[rv('ai1', 'source_fidelity', 'ai')])
    rel = tmp_path / 'r.json'
    rel.write_text(json.dumps(dict(release(d), status='draft')))
    rec = tmp_path / 'rec.json'
    base = dict(kind=rc.RECORD_KIND, researcher='SYNTHETIC-RESEARCHER', instruction_text='SYNTHETIC TEST TEXT')
    rec.write_text(json.dumps(dict(base, confirmed=[dict(skill_id='fx1', version='v1', experiment='EXP1')])))
    rc.main(['confirm-use', '--release', str(rel), '--record', str(rec), '--release-id', 'R2', '--out', str(tmp_path / 'o.json')])
    out = json.loads((tmp_path / 'o.json').read_text())
    s = out['skills'][0]
    assert s['status'] == 'exploratory_candidate' and s['reviews'][-1]['kind'] == 'human'
    assert admit(out).catalog(scope())[0]['status'] == 'exploratory_candidate'
    for bad in (dict(base, kind='summary'), dict(base, confirmed=[dict(skill_id='other', version='v1', experiment='E')])):
        rec.write_text(json.dumps(bad))
        with pytest.raises(SystemExit):
            rc.main(['confirm-use', '--release', str(rel), '--record', str(rec), '--release-id', 'R3',
                     '--out', str(tmp_path / 'o3.json')])
    nofid = skill(status='draft', reviews=[])                     # no fidelity cross-check -> still refused
    rel.write_text(json.dumps(dict(release(nofid), status='draft')))
    rec.write_text(json.dumps(dict(base, confirmed=[dict(skill_id='fx1', version='v1', experiment='EXP1')])))
    with pytest.raises(SystemExit):
        rc.main(['confirm-use', '--release', str(rel), '--record', str(rec), '--release-id', 'R4', '--out', str(tmp_path / 'o4.json')])


def test_proposal_render_same_text_without_any_confirmation():
    from metacom_pm.need_aware.requirement_centric.providers import content_digest
    d = skill(status='draft', reviews=[rv('ai1', 'source_fidelity', 'ai')])
    p = admit(dict(release(d), status='draft'))
    assert p.catalog(scope()) == []
    out, tr = p.proposal_render('fx1', 'v1', scope(), count_tokens=len, budget=5000)
    assert tr['proposal_only'] and tr['missing_before_runtime'] == [
        'researcher_use_confirmation:EXP1', 'status_admitted_by_experiment', 'release_status_released']
    assert all(r['kind'] == 'ai' for r in d['reviews'])                    # nothing was added
    confirmed = skill(status='exploratory_candidate', reviews=EXPLORATORY_REVIEWS)
    out2, tr2 = admit(release(confirmed)).render('fx1', 'v1', scope(), count_tokens=len, budget=5000)
    assert out2['reading_text'] == out['reading_text'] and tr2['content_sha256'] == tr['content_sha256'] == content_digest(d)
    for bad in (skill(status='draft', reviews=[]), skill(status='rejected', reviews=[])):   # no fidelity / rejected
        with pytest.raises(ValueError):
            admit(dict(release(bad), status='draft')).proposal_render('fx1', 'v1', scope(), count_tokens=len, budget=5000)
    with pytest.raises(ValueError):                                         # rights / sources still enforced
        p.proposal_render('fx1', 'v1', scope(permitted_skill_sources=frozenset()), count_tokens=len, budget=5000)


def test_budget_per_model_shares():
    from metacom_pm.need_aware.runtime.budget import NAABatchBudget
    class L:
        events = []
        def gpu_seconds(self, label=None, exclude_session=None):
            return {None: 150., 'A': 100., 'B': 50.}[label]
    m = dict(caps=dict(max_physical_calls=9, max_gpu_seconds=1000., max_attempts_per_request=2, max_retries_total=1,
                       max_model_loads_per_model=2, per_model_gpu_seconds={'A': 300., 'B': 700.}),
             requests=[dict(request_sha256='r', model_label='A', status='ready')], counts=dict(physical_unique=1))
    b = NAABatchBudget(m, dict(max_physical_calls=9, max_gpu_seconds=1000., models=['A', 'B']), L())
    assert b.seconds_left('A') == (850., 200.) and b.seconds_left('B') == (850., 650.)
    scalar = NAABatchBudget(dict(m, caps=dict(m['caps'], per_model_gpu_seconds=400.)),
                            dict(max_physical_calls=9, max_gpu_seconds=1000., models=['A', 'B']), L())
    assert scalar.seconds_left('B') == (850., 350.)                        # historical scalar form unchanged


def test_evidence_must_be_a_permitted_memory_record():
    with pytest.raises(ValueError):
        ev('zz', 1, 'not in the permitted list').validate(scope())
    ev('e1', 1, 'listed').validate(scope())
