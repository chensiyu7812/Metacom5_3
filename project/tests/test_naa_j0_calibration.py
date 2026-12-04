"""Portable synthetic fixtures; no actual human labels or private data."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'/'need_aware'))
from j0_calibration import (DIMENSIONS, binomial_upper, classification_metrics,
    render_page, score_predicate, validate_human_export, validate_observations,
    validate_partition)
from j0_analyze import analyze
from mixed_supervision_prepare import digest


def record():
    return dict(item_id='V001',request_sha256='request',output_sha256='output',
        calibration_split='locked64',query='中文? </script> &',source_family='synthetic',
        output='I suggest a safe step.\n中文 <tag> "quoted" & </script>',
        source_records=[dict(source_id='synthetic:a',original_text='Original\n<evidence>')],
        normal_messages=[dict(role='user',content='normal\n中文 <tag>')],
        generation_messages=[dict(role='user',content='actual <tag>')],
        predicates=[dict(predicate_id='p01',observable='Recommends a step',
            source_ids=['synthetic:a'],scope='current task',normative_status='must',
            condition_truth=True,human_validation='pending')])


def observation():
    return dict(predicate_id='p01',observed='yes',assertion_mode='recommended',
        attribution='user',scope_match='yes',evidence_quote='I suggest a safe step.',status='valid')


def human(slot='A', reviewer='synthetic_fixture_a'):
    r=record()
    return dict(schema='naa-j0-human-review-v1',slot=slot,reviewer_kind='human',
        reviewer_id=reviewer,independent_attestation=True,packet_sha256=digest([r]),
        decisions=[dict(item_id=r['item_id'],request_sha256=r['request_sha256'],
            output_sha256=r['output_sha256'],status='submitted',
            dimensions={k:dict(verdict='correct',reason='SYNTHETIC TEST ONLY '+k) for k in DIMENSIONS},
            normative_assessments=[dict(predicate_id='p01',normative_status='must',applicability='yes',reason='SYNTHETIC TEST ONLY')],
            observations=[observation()],severe_error='no',severe_reason='SYNTHETIC TEST ONLY')])


def test_html_roundtrip_preserves_unicode_tags_quotes_newlines():
    r=record();page=render_page([r],'A','packet')
    raw=re.search(r'const DATA=(.*?), SLOT=',page).group(1)
    got=json.loads(raw)[0]
    assert got['output']==r['output']
    assert got['source_records']==r['source_records']
    assert got['normal_messages']==r['normal_messages']
    assert got['generation_messages']==r['generation_messages']
    assert '</script>' not in raw
    assert 'historical_ai' not in got


def test_unreviewed_norm_cannot_become_pass():
    assert score_predicate(record()['predicates'][0],observation())=='unknown'


def test_allowed_not_mandatory_and_condition_unknown():
    n=dict(normative_status='allowed',condition_truth=True,human_validation='resolved')
    assert score_predicate(n,dict(observation(),observed='not_addressed'))=='masked'
    n.update(normative_status='conditional',condition_truth='unknown')
    assert score_predicate(n,observation())=='unknown'


def test_quoted_denied_and_past_are_not_current_behavior():
    n=dict(normative_status='forbidden',condition_truth=True,human_validation='resolved')
    assert score_predicate(n,observation())=='violation'
    for mode in ('quoted_other','denied','past_report'):
        assert score_predicate(n,dict(observation(),assertion_mode=mode))=='pass'
    assert score_predicate(n,dict(observation(),observed='conditional',assertion_mode='conditional'))=='unknown'


def test_quote_and_ids_must_match():
    r=record();x=dict(item_id=r['item_id'],request_sha256=r['request_sha256'],output_sha256=r['output_sha256'],items=[observation()])
    validate_observations(r,x)
    x['items'][0]['evidence_quote']='fabricated'
    with pytest.raises(ValueError,match='exact'):validate_observations(r,x)
    x['items']=[observation(),observation()]
    with pytest.raises(ValueError,match='duplicate'):validate_observations(r,x)


def test_family_and_source_isolation():
    rs=[]
    for split,n in [('debug32',32),('locked64',64)]:
        for i in range(n):rs.append(dict(calibration_split=split,source_family=split,owner_id=split,
            scenario_family=split,request_sha256=split+str(i),source_records=[dict(source_id=split)]))
    validate_partition(rs)
    rs[-1]['source_family']='debug32'
    with pytest.raises(ValueError,match='Cross-split'):validate_partition(rs)


def test_human_export_requires_norms_and_distinct_reasons():
    h=human();validate_human_export([record()],h,'A')
    h['decisions'][0]['normative_assessments']=[]
    with pytest.raises(ValueError,match='normative'):validate_human_export([record()],h,'A')
    h=human()
    for k in ('necessary_behavior','facts','helpfulness'):h['decisions'][0]['dimensions'][k]['reason']='same copied text'
    with pytest.raises(ValueError,match='separate grounds'):validate_human_export([record()],h,'A')


def test_ai_cannot_impersonate_human_or_same_rater_independence():
    h=human();h['reviewer_kind']='AI'
    with pytest.raises(ValueError,match='human'):validate_human_export([record()],h,'A')
    with pytest.raises(ValueError,match='distinct'):analyze([record()],human(),human('B','synthetic_fixture_a'))


def test_pending_analysis_and_fixed_denominator_unknown():
    result=analyze([record()]);assert result['human_judgements']==0
    assert result['status']=='PENDING_ACTUAL_HUMANS_AND_LOCKED_JUDGE'
    assert result['enabled_reward_channels']==[]
    m=classification_metrics([('violation','violation'),('violation','unknown'),('pass','pass')])
    assert m['recall']==.5
    assert m['conservative_fixed_denominator_accuracy']==2/3


def test_exact_severe_upper_bound_independent_units():
    assert binomial_upper(0,0) is None
    assert binomial_upper(0,30)==pytest.approx(1-.05**(1/30))
    assert binomial_upper(0,12)>.10
    assert binomial_upper(30,30)==1


def judge_record():
    r=record()
    return dict(item_id=r['item_id'],request_sha256=r['request_sha256'],
        output_sha256=r['output_sha256'],judge_id='synthetic_judge',items=[observation()])


def test_raw_disagreement_is_not_hidden_by_equal_cpu_passes():
    a,b=human(),human('B','synthetic_fixture_b')
    b['decisions'][0]['observations'][0]['attribution']='other'
    result=analyze([record()],a,b,[judge_record()])
    assert result['unresolved_raw_normative_and_observation_disagreements'][0]['observation_disagreement']
    assert result['judge_behavior_validation']['confusion']['unknown']['pass']==1
    assert result['enabled_reward_channels']==[]
    b=human('B','synthetic_fixture_b')
    b['decisions'][0]['normative_assessments'][0]['normative_status']='conditional'
    result=analyze([record()],a,b,[judge_record()])
    assert result['unresolved_raw_normative_and_observation_disagreements'][0]['normative_disagreement']


def test_predicate_parse_failure_and_missing_run_binding():
    j=judge_record();j['items'][0]['status']='parse_error'
    result=analyze([record()],human(),human('B','synthetic_fixture_b'),[j])
    assert result['judge_behavior_validation']['parse_success']==0
    assert result['locked_judge_run_binding']=='PENDING_FROZEN_RUN_IDENTITY'
    assert result['enabled_reward_channels']==[]


def test_mixed_judge_identity_rejected():
    j=judge_record();other=dict(j,item_id='V002',judge_id='different_judge')
    with pytest.raises(ValueError,match='Mixed Judge'):
        analyze([record()],human(),human('B','synthetic_fixture_b'),[j,other])


def test_missing_human_is_pending_not_observed_disagreement():
    b=human('B','synthetic_fixture_b');b['decisions']=[]
    result=analyze([record()],human(),b)
    row=result['unresolved_raw_normative_and_observation_disagreements'][0]
    assert not row['missing_rater_A'] and row['missing_rater_B']
    assert not row['normative_disagreement'] and not row['observation_disagreement']
    assert result['unresolved_human_disagreements']==[]
    assert result['human_predicate_agreement']['n']==0
