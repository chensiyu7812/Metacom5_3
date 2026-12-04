"""Finite material integrity checks; no private data, model or subjective gold."""
import copy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts/need_aware'))
from mixed_supervision_prepare import digest, textsha
from need_diagnostic_materials import AXES, make_cells, resolve_claim, validate_cells


def fixture():
    source = dict(source_id='s', original_text='The user asks about today.',
                  original_text_sha256=textsha('The user asks about today.'), speaker='user')
    claim = resolve_claim(dict(statement_en='The request concerns today.',
                               source_ids=['s'], certainty='source_determined'), {'s': source})
    normal = [{'role': 'system', 'content': 'Use supplied records.'},
              {'role': 'user', 'content': source['original_text']}]
    case = dict(task_id='t', source_family='f', owner_id='o', source_records=[source],
                source_records_sha256=digest([source]), normal_messages=normal,
                normal_messages_sha256=digest(normal), state_assistance=[claim],
                need_assistance=[copy.deepcopy(claim)],
                distinctions={key: copy.deepcopy(claim) for key in AXES},
                historical_actual={'output':'SECRET_HISTORICAL_REPLY'},
                historical_ai_note={'decision':'SECRET_OLD_AI_LABEL'})
    model = {'model_id':'fixed-fixture', 'decode':{'max_new_tokens':1024}}
    return case, make_cells(case, model)


def test_factorial_keeps_normal_input_and_omits_reference_outcomes():
    case, cells = fixture()
    assert validate_cells([case], cells)
    assert cells[0]['messages'] == case['normal_messages']
    for cell in cells:
        assert 'SECRET_' not in str(cell)
        assert 'final_behavior' not in cell
        assert cell['g1_fit_eligible'] is False
        assert cell['run_status'] == 'NOT_RUN'
    assert cells[1]['auxiliary_content'] in cells[3]['auxiliary_content'].replace(
        'State notes\n[source_determined] The request concerns today. (sources: s)\n\n', '')


@pytest.mark.parametrize('fault', ['normal', 'resource', 'model', 'outcome_leak', 'fit', 'missing_cell'])
def test_modified_or_contaminated_quartet_rejected(fault):
    case, cells = fixture()
    if fault == 'normal':
        cells[2]['normal_messages'][0]['content'] += ' Changed'
    elif fault == 'resource':
        case['source_records'][0]['original_text'] += ' Changed'
    elif fault == 'model':
        cells[1]['model']['model_id'] = 'different'
    elif fault == 'outcome_leak':
        cells[3]['messages'].append({'role':'user', 'content':'Correct final action: X'})
    elif fault == 'fit':
        cells[0]['g1_fit_eligible'] = True
    elif fault == 'missing_cell':
        cells.pop()
    with pytest.raises(ValueError):
        validate_cells([case], cells)


def test_duplicate_family_does_not_create_independent_task():
    case, cells = fixture()
    other = copy.deepcopy(case); other['task_id'] = 'other'
    with pytest.raises(ValueError, match='distinct source families'):
        validate_cells([case, other], cells + make_cells(other, cells[0]['model']))


def test_unknown_stays_unknown_and_unavailable_source_is_rejected():
    source = {'s':dict(original_text='Maybe.', original_text_sha256=textsha('Maybe.'), speaker='user')}
    claim = dict(statement_en='Willingness is unknown.', source_ids=['s'], certainty='unknown')
    assert resolve_claim(claim, source)['certainty'] == 'unknown'
    claim['source_ids'] = ['invented']
    with pytest.raises(ValueError, match='unavailable source'):
        resolve_claim(claim, source)
