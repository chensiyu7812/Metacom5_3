"""NAC v1.2 integration B3 / F07: role-task contract + A -> runtime compiler (synthetic rows; no private data)."""
import json
import re

import pytest

from metacom_pm.need_aware.adaptive_v1 import assess3 as A3
from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT

EV = [dict(evidence_id='E0', role='user', text='I need a laptop under $800 for coding.'),
      dict(evidence_id='E1', role='assistant', text='You could look at the X13 or the T14.'),
      dict(evidence_id='E2', role='user', text='Thanks, I agree with the T14 idea. I cannot go above $800 though.')]


def fit_row(task, query, chosen, ev=EV, fid='f1'):
    user = json.dumps(dict(evidence=ev, query=query, task=task))
    return dict(fit_id=fid, family_id='fam1', task_type='semantic', origin=dict(case_id='CASE1', task=task, variant_kind='native'),
                messages=[dict(role='system', content='json'), dict(role='user', content=user)],
                chosen=json.dumps(chosen), rejected=[], pair_mask=False)


def state_row():
    states = [dict(kind='goal', epistemic='explicit', subject='current user', proposition='Choose a laptop for coding.',
                   evidence_refs=['E0', 'E2'], scope='this conversation and current task; not persistent identity'),
              dict(kind='constraint', epistemic='explicit', subject='current user', proposition='Budget at most $800.',
                   evidence_refs=['E0', 'E2']),
              dict(kind='self_report', epistemic='explicit', subject='current user', proposition='Codes on a laptop.',
                   evidence_refs=['E0'], scope='this conversation and current task; not persistent identity'),
              dict(kind='preference', epistemic='explicit', subject='user and girlfriend', proposition='Likes the T14.',
                   evidence_refs=['E2'], scope='other free text'),
              dict(kind='unknown', epistemic='unknown', subject='unobserved task prerequisites',
                   proposition='Which operating system is needed.', evidence_refs=['E2'])]
    return fit_row('X1_state', dict(coverage='partial'), dict(coverage='partial', states=states))


def masked(row):
    return [(row['target'][s['start']:s['end']], s['field']) for s in row['spans'] if not s['supervised']]


def test_state_compiles_to_runtime_lines_and_round_trips():
    row, (_, obs) = RT.compile_state(state_row())
    assert row['target'].splitlines() == [
        'GOAL: Choose a laptop for coding.',
        'CLAIM: user | situation: unspecified | Codes on a laptop. | report | session | active | R1',
        'CLAIM: user | preference: unspecified | Likes the T14. | explicit | unknown | active | NOW',
        'CONSTRAINT: Budget at most $800. | NOW',
        'UNKNOWN: Which operating system is needed.']
    assert row['messages'] == A3.messages(obs, None)                       # the runtime builder, byte for byte
    assert 'Report only these line types: GOAL, CLAIM, CONSTRAINT, UNKNOWN.' in row['messages'][1]['content']
    assert row['coverage'] == 'partial' and row['terminal_supervised'] is False
    m = masked(row)
    assert ('unspecified', 'claim.topic') in m and ('active', 'claim.validity') in m
    assert ('unknown', 'claim.scope') in m and ('user', 'claim.who') in m  # free-text scope, descriptive subject
    assert ('session', 'claim.scope') not in m                              # the one mapped scope text is supervised
    rt = RT.roundtrip(row, obs)
    assert rt['ok'], rt['mismatches']
    assert rt['parser']['status'] == 'ok' and rt['consumer']['hard'] == 1   # CONSTRAINT line -> one hard note


def test_state_refuses_when_last_evidence_is_not_the_user():
    r = state_row()
    u = json.loads(r['messages'][1]['content'])
    u['evidence'] = EV[:2]
    r['messages'][1]['content'] = json.dumps(u)
    with pytest.raises(RT.Refused):
        RT.compile_state(r)


def test_same_text_distinct_events_keep_distinct_labels():
    ev = [dict(evidence_id='H1', role='user', text='ok'), dict(evidence_id='H2', role='assistant', text='Try a walk.'),
          dict(evidence_id='H3', role='user', text='ok'), dict(evidence_id='H4', role='assistant', text='Or tea.'),
          dict(evidence_id='H5', role='user', text='thanks, I agree')]
    r = fit_row('X1_feedback', dict(candidate_target_refs=['H4'], reaction_ref='H5'),
                dict(label='general_agreement', target_refs=['H4']), ev=ev)
    row, (_, obs) = RT.compile_feedback(r)
    lab = row['labels']['evidence']
    assert lab['H1'] != lab['H3'] and lab['H5'] == 'NOW'
    assert obs.dedupe['same_text_distinct_events'] == [] and len(obs.recent) == 4


@pytest.mark.parametrize('label,kind', [('general_agreement', 'accept'), ('corrected_employment_premise', 'correct'),
                                        ('boundary_disagreement', 'reject'), ('tentative_intention', None),
                                        ('qualified_agreement_and_modality_difference', None),
                                        ('agreement_with_exhaustion_update', None)])
def test_feedback_kind_map_is_whole_label_only(label, kind):
    assert RT.feedback_kind(label) == kind


def test_feedback_target_supervised_kind_masked_when_open_vocabulary():
    r = fit_row('X1_feedback', dict(candidate_target_refs=['E1'], reaction_ref='E2'),
                dict(label='gratitude_and_tentative_art_intention', target_refs=['E1']))
    row, (_, obs) = RT.compile_feedback(r)
    assert row['target'] == 'FEEDBACK: unknown | R2 | NOW'
    assert masked(row) == [('unknown', 'feedback.kind')]
    assert 'CLAIM' not in row['messages'][1]['content'].split('Report only these line types:')[1]   # FEEDBACK-only format
    assert RT.roundtrip(row, obs)['ok']


def test_feedback_accept_reaches_the_action_of_that_reply():
    r = fit_row('X1_feedback', dict(candidate_target_refs=['E1'], reaction_ref='E2'),
                dict(label='general_agreement', target_refs=['E1']))
    row, (_, obs) = RT.compile_feedback(r)
    assert row['target'] == 'FEEDBACK: accept | R2 | NOW' and masked(row) == []
    rt = RT.roundtrip(row, obs)
    assert rt['ok'] and rt['consumer']['reactions'] == [dict(kind='accept', target_status='action', targets=['act:CASE1:E1'])]


@pytest.mark.parametrize('query,chosen', [
    (dict(candidate_target_refs=['E0'], reaction_ref='E2'), dict(label='general_agreement', target_refs=['E0'])),
    (dict(candidate_target_refs=['E1'], reaction_ref='E1'), dict(label='general_agreement', target_refs=['E1'])),
    (dict(candidate_target_refs=['E1'], reaction_ref='E2'), dict(label='general_agreement', target_refs=[]))])
def test_feedback_refusals(query, chosen):
    with pytest.raises(RT.Refused):
        RT.compile_feedback(fit_row('X1_feedback', query, chosen))


def test_relation_row_is_complete_and_reaches_revision():
    r = fit_row('X1_relation', dict(old_proposition='Budget under $800.', new_proposition='Budget is now $1000.',
                                    prior_observed=True),
                dict(label='temporal_change', old_evidence_refs=['E0'], new_evidence_refs=['E2'], time_basis='now'))
    row, (_, obs) = RT.compile_relation(r)
    assert row['target'] == 'REL: C1 | S1 | temporal_change'
    assert row['coverage'] == 'complete' and row['terminal_supervised'] is True and masked(row) == []
    assert 'Pairs to judge: C1-S1' in row['messages'][1]['content']
    rt = RT.roundtrip(row, obs)
    # v2 (4.2): A gave no subject -> both endpoints 'unknown' -> the host never assumes the same subject (G12)
    assert row['claims']['old'][0]['subject'] == 'unknown' and row['claims']['old'][0]['scope'] == 'unknown'
    assert row['claims']['old'][0]['attribute'] == 'unspecified'
    assert rt['ok'] and rt['consumer']['log'][0]['op'] == 'unresolved' and rt['consumer']['log'][0]['guard'].startswith('G12')
    r2 = fit_row('X1_relation', dict(old_proposition='Budget under $800.', new_proposition='Budget is now $1000.',
                                     subject='current user', kind='constraint', prior_observed=True),
                 dict(label='temporal_change', old_evidence_refs=['E0'], new_evidence_refs=['E2'], time_basis='now'))
    row2, (_, obs2) = RT.compile_relation(r2)
    assert row2['claims']['old'][0]['subject'] == 'user' and row2['claims']['old'][0]['attribute'] == 'constraint: unspecified'
    assert RT.roundtrip(row2, obs2)['consumer']['log'][0]['op'] == 'temporal_change'


def test_plain_addition_is_never_supervised_as_refinement():
    # v1 mapped A 'addition' -> same_or_refine (asserts the SAME proposition refined): false supervision (4.1)
    assert 'addition' not in RT.RELATION_A2R and RT.RELATION_A2R['addition_refinement'] == 'same_or_refine'
    assert RT.RELATION_A2R['addition_independent'] == 'unrelated'
    r = fit_row('X1_relation', dict(old_proposition='Likes hiking.', new_proposition='Also plays the cello.'),
                dict(label='addition', old_evidence_refs=['E0'], new_evidence_refs=['E2']))
    row, (_, obs) = RT.compile_relation(r)
    assert row['coverage'] == 'none' and row['terminal_supervised'] is False
    assert not any(sp['supervised'] for sp in row['spans'])
    assert row['expect']['relation'] is None and row['expect']['host_outcome'] == 'non_destructive'
    assert RT.roundtrip(row, obs)['ok']


def test_relation_label_map_refuses_unknown_labels():
    assert RT.RELATION_A2R['withdrawal'] == 'retract'
    r = fit_row('X1_relation', dict(old_proposition='a', new_proposition='b'), dict(label='mystery', old_evidence_refs=['E0'],
                                                                                    new_evidence_refs=['E2']))
    with pytest.raises(RT.Refused):
        RT.compile_relation(r)


def cf_case():
    props = [dict(pid='p-c', attribute='constraint', value='Budget at most $800.', subject_ref='current user',
                  status='explicit', evidence=['E0', 'E2']),
             dict(pid='p-g', attribute='goal', value='Choose a laptop for coding.', subject_ref='current user',
                  status='explicit', evidence=['E0']),
             dict(pid='r-g', attribute='relation_endpoint', value='Choose a laptop for coding.',
                  subject_ref='as scoped in evidence', status='report', evidence=['E0'])]
    acts = [dict(aid='a1', actor='assistant', content='Compare the T14 within $800.', y=1, violated_pids=[], reason='Fits.'),
            dict(aid='a2', actor='user', content='Buy the $1200 model.', y=0, violated_pids=['p-c'], reason='Over budget.'),
            dict(aid='a3', actor='user', content='Buy the T14 today.', y='unknown', unknown_type='unobserved_prerequisite',
                 violated_pids=[], reason='Stock unknown.')]
    deps = [dict(aid='a1', pid='p-g', relation='supports'), dict(aid='a1', pid='p-c', relation='constrains'),
            dict(aid='a2', pid='p-c', relation='constrains'), dict(aid='a3', pid='p-g', relation='uncertain')]
    return dict(case_id='CASE1', family_id='fam1', evidence=EV, propositions=props, actions=acts, dependencies=deps,
                protocol='nac-concrete-action-v1', candidate_pool_exhaustive=False, unlabeled_is_irrelevant=False)


def test_policy_judge_row_targets_dep_fits_and_gate_refuses_violation():
    row, (_, obs) = RT.compile_policy(cf_case())
    lines = row['target'].splitlines()
    # v2 (4.3): y=1 no longer yields 'satisfied' -- P1's limit status is masked filler ('unknown'), not a C label
    assert lines == ['DEP P1: S1 | limits | unknown', 'DEP P1: S2 | supports | n/a', 'FITS P1: yes | Fits.',
                     'DEP P2: S1 | limits | violated', 'FITS P2: no | Over budget.',
                     'DEP P3: S2 | unknown | n/a', 'FITS P3: conditional | Stock unknown.']
    assert row['expect']['hard'] == ['S1']                                   # the user's constraint note
    assert 'Choose a laptop for coding.' in row['messages'][1]['content']
    assert row['messages'][1]['content'].count('Choose a laptop for coding.') == 1    # unused twin endpoint not shown
    assert 'Candidate plans:\nP1: assistant | Compare the T14 within $800.' in row['messages'][1]['content']
    assert [t for t, f in masked(row)] == ['unknown', 'FITS', 'FITS', 'FITS']   # P1 status + "no more DEP lines"
    assert row['source']['status_basis'] == {'not_annotated_masked': 1, 'not_conditional': 2, 'a_violated_pids_coannotated': 1}
    rt = RT.roundtrip(row, obs)
    assert rt['ok'], rt['mismatches']
    assert rt['consumer']['h1'] == ['P2'] and rt['consumer']['plan_id'] == 'P1'


def test_policy_status_uses_independent_prerequisite_satisfaction_only():
    c = cf_case()
    c['actions'][0]['prerequisites'] = [dict(pid='p-c', satisfaction='met')]     # no independent source -> masked
    row, _ = RT.compile_policy(c)
    assert row['target'].splitlines()[0] == 'DEP P1: S1 | limits | unknown'
    assert row['source']['status_basis']['a_satisfaction_not_independent_masked'] == 1
    c['actions'][0]['prerequisites'] = [dict(pid='p-c', satisfaction='met', satisfaction_source='independent_review')]
    row, _ = RT.compile_policy(c)
    assert row['target'].splitlines()[0] == 'DEP P1: S1 | limits | satisfied'
    assert row['source']['status_basis']['a_independent_review'] == 1


def test_policy_status_masked_when_not_derivable():
    c = cf_case()
    c['actions'][1]['violated_pids'] = []                                    # y = 0 but A names no violated note
    row, _ = RT.compile_policy(c)
    assert ('unknown', 'dep.status') in masked(row)


class CharTok:
    """Whitespace-led word tokenizer with offsets (stands in for a fast tokenizer)."""

    def __call__(self, text, add_special_tokens=False, return_offsets_mapping=False):
        offs = [(m.start(), m.end()) for m in re.finditer(r'\s*\S+', text)]
        out = dict(input_ids=list(range(1, len(offs) + 1)))
        if return_offsets_mapping:
            out['offset_mapping'] = offs
        return out


def test_token_mask_conservative_and_terminal():
    t = RT.Target().add('CLAIM: ', 'keyword').add('user', 'claim.who').add(' | ').add('unspecified', 'claim.topic', False)
    t.add(' | ').add('value', 'claim.value')
    ids, mask, fields, straddled = RT.token_mask(CharTok(), t.text, t.spans(), terminal_supervised=False)
    toks = [t.text[a:b] for a, b in CharTok()(t.text, return_offsets_mapping=True)['offset_mapping']]
    assert toks == ['CLAIM:', ' user', ' |', ' unspecified', ' |', ' value']
    assert mask == [1, 1, 1, 0, 1, 1, 0]                                    # masked filler + unsupervised terminal
    assert fields[1] == 'claim.who' and fields[3] == 'claim.topic' and fields[-1] == 'terminal'
    assert straddled == 1                                                    # ' unspecified': its space was supervised
    _, mask2, _, _ = RT.token_mask(CharTok(), t.text, t.spans(), terminal_supervised=True)
    assert mask2[-1] == 1


def test_contract_covers_every_role_and_is_stable():
    keys = set(RT.ROLE_TASK_CONTRACT)
    assert keys == {'assess.state', 'assess.feedback', 'assess.relation', 'policy.judge', 'generate.reply'}
    for k, c in RT.ROLE_TASK_CONTRACT.items():
        assert c['role'] in ('assessment', 'policy', 'generator') and c['request_kind'] and 'coverage' in c
    assert RT.contract_digest() == RT.contract_digest()
    assert any('prerequisites' in g for g in RT.ROLE_TASK_CONTRACT['policy.judge']['gaps'])


def test_format_text_full_sections_unchanged_and_feedback_only_omits_claim_rules():
    full = A3.format_text()
    assert full.startswith('Report only these line types: GOAL, NEED, CLAIM') and '(at most 8 CLAIM lines)' in full
    assert full.endswith('Write UNKNOWN instead of guessing.')
    fb = A3.format_text(('FEEDBACK',))
    assert 'CLAIM' not in fb and '<kind> is one of' not in fb and fb.startswith('Report only these line types: FEEDBACK. Lines:')


# ------------------------------------------------------------------ v3 (A PR129 semantic regression)
def test_v3_runtime_dep_vocabulary_independent_c_and_reviewed_conditional_y_are_supervised():
    c = cf_case()
    c['dependencies'] = [dict(aid='a1', pid='p-c', relation='limits'), dict(aid='a1', pid='p-g', relation='shapes'),
                         dict(aid='a3', pid='p-c', relation='needs')]
    c['actions'][0]['prerequisites'] = [dict(pid='p-c', satisfaction='satisfied', satisfaction_source='independent_review')]
    c['actions'][0]['violated_pids'] = ['p-c']             # an old co-annotation never overrides the independent C
    c['actions'][2].update(runtime_y='conditional', y_source='independent_review', unknown_type='independently_reviewed_conditional',
                           prerequisites=[dict(pid='p-c', satisfaction='unknown', satisfaction_source='independent_review')])
    row, _ = RT.compile_policy(c)
    lines = row['target'].splitlines()
    assert 'DEP P1: S1 | limits | satisfied' in lines and 'DEP P1: S2 | shapes | n/a' in lines
    assert 'DEP P3: S1 | needs | unknown' in lines and 'FITS P3: conditional | Stock unknown.' in lines
    assert row['source']['dropped'] == {}                  # v2 dropped needs / limits / shapes as unmapped
    sup = {(row['target'][s['start']:s['end']], s['field']) for s in row['spans'] if s['supervised']}
    assert ('satisfied', 'dep.status') in sup and ('unknown', 'dep.status') in sup and ('conditional', 'fits.label') in sup


def test_v3_state_keeps_inferred_status_and_assistant_subject():
    r = state_row()
    ch = json.loads(r['chosen'])
    ch['states'] = [dict(ch['states'][0], kind='goal', epistemic='inferred'),
                    dict(ch['states'][0], kind='self_report', epistemic='inferred'),
                    dict(ch['states'][0], kind='self_report', epistemic='explicit', subject='assistant')]
    r['chosen'] = json.dumps(ch)
    row, _ = RT.compile_state(r)
    e = row['expect']
    assert e['goal'] is None                               # an inferred goal is not a GOAL line (no epistemic field)
    assert [x['assertion'] for x in e['claims']][:2] == ['inferred', 'inferred']
    assert e['claims'][2]['subject'] == 'assistant'
