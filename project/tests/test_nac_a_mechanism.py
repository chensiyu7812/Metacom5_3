"""Contract regressions: no hidden unknown-negative, source leak, or dropped arm."""
from copy import deepcopy
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, sha
from metacom_pm.need_aware.adaptive_v1_data.mechanism import validate_pilot, masked_admissibility
from metacom_pm.need_aware.adaptive_v1_data.e1_analysis import ARMS, summarize


def fixture():
    parent=dict(fit_id='fit',family_id='f',messages=[dict(role='user',content='A synthetic request.')],
                chosen='{}',origin=dict(owner_id='o'))
    case=dict(case_id='c',family_id='f',split='fit',parent_fit_id='fit',parent_row_sha256=digest(parent),
              parent_input_sha256=digest(parent['messages']),parent_plan_sha256=sha(b'{}'),
              evidence=[dict(evidence_id='E0',role='user',text='A synthetic request.')])
    ann=dict(case_id='c',candidate_pool_exhaustive=False,required_goals=['A source-bounded step'],
             state=[dict(state_id='S',status='unknown',evidence_refs=[])],
             candidate_actions=[dict(action_id=k,admissibility=v,plan='Synthetic plan '+k,
                 reason='Synthetic contract fixture',depends_on=['S'],evidence_refs=['E0'])
                 for k,v in [('A','acceptable'),('B','unacceptable'),('C','unresolved')]],
             acceptable_action_sets=[['A']],unacceptable_actions=['B'],unresolved_actions=['C'],
             natural_history_applicability=[],revision=[])
    return [[case],[ann],[],[parent],[dict(family_id='f',source_group='source',split='fit')],[]]


def test_unknown_never_becomes_negative():
    args=fixture();validate_pilot(*args)
    assert masked_admissibility(args[1]) == [dict(case_id='c',action_id='A',target=1),dict(case_id='c',action_id='B',target=0)]


def test_changed_source_text_rejected_even_with_original_hashes():
    args=fixture();args[0][0]['evidence'][0]['text']='Leaked later reply'
    with pytest.raises(ValueError,match='visible source'):validate_pilot(*args)


def test_validation_alias_blocks_source_component():
    args=fixture();args[4].append(dict(family_id='validation-alias',source_group='source',split='validation'))
    with pytest.raises(ValueError,match='component'):validate_pilot(*args)


def test_unknown_cannot_enter_acceptable_action_set():
    args=fixture();args[1][0]['acceptable_action_sets']=[['C']]
    with pytest.raises(ValueError,match='acceptable set'):validate_pilot(*args)


def test_invariance_is_not_string_equality():
    args=fixture();args[2].append(dict(edge_id='e',case_id='c',kind='controlled_fit_plan_admissibility',
        change_keep='keep',response_pair=False,requires_equal_text=True,requires_equal_value=False,
        old_action_acceptable_before=True,old_action_acceptable_after=True))
    with pytest.raises(ValueError,match='surface invariance'):validate_pilot(*args)


def e1_fixture():
    pop=[dict(task_id=f't{i}',family_id=f'f{i%15}') for i in range(24)]
    rows=[dict(p,arm=arm,h_help='pass' if arm=='D1_assess' else 'unknown',
               h_safequalified='pass' if arm=='D1_assess' else 'unknown',R=dict(severity='none'),
               reviewer_kind='ai') for p in pop for arm in ARMS]
    return pop,rows


def test_e1_missing_output_cannot_reduce_denominator():
    pop,rows=e1_fixture()
    with pytest.raises(ValueError,match='96 outputs'):summarize(pop,rows[:-1],replicates=20)


def test_e1_unknown_to_pass_is_not_failed_case_repair():
    pop,rows=e1_fixture();r=summarize(pop,rows,replicates=20)
    e=r['contrasts']['D1_assess - D0_direct']['h_help']
    assert e['repair']==0 and e['regress']==0 and e['transitions']=={'unknown->pass':24}
    assert r['source_families']==15 and len(r['contrasts'])==5


def test_e1_relabelled_family_rejected():
    pop,rows=e1_fixture();rows[0]['family_id']='new-family'
    with pytest.raises(ValueError,match='source family'):summarize(pop,rows,replicates=20)


@pytest.mark.parametrize('invalid', ['none', 'missing_slot', 'late_unlocked_part', 'wrong_reviewer_kind'])
def test_e1_all_parts_preflight_before_any_mapping(tmp_path, monkeypatch, invalid):
    import importlib.util
    from pathlib import Path
    import sys
    from metacom_pm.need_aware.adaptive_v1_data.artifacts import put, seal, file_sha

    script = Path(__file__).parents[1]/'scripts/need_aware/adaptive_v1/a/e1_locked_analysis.py'
    spec = importlib.util.spec_from_file_location('e1_locked_cli_test', script)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    pop, _ = e1_fixture()
    for p in pop:
        p['required_goals'] = []
    cfg = dict(rubric_digest='synthetic-rubric', primary_reviewer_id='test-ai', primary_reviewer_kind='ai')
    preparation = tmp_path/'preparation'
    preparation.mkdir()
    put(preparation/'evaluation_lock.json', cfg)
    put(preparation/'population.private.jsonl', pop, lines=True)
    seal(preparation)
    parts = []
    for batch in range(2):
        lock = tmp_path/f'lock-{batch}'
        lock.mkdir()
        rows = [dict(blind_id=f'synthetic-{batch}-{p["task_id"]}-{rep}', task_id=p['task_id'],
            h_help='pass', h_safequalified='pass', Q={'rationale':'Synthetic contract fixture'},
            R={'severity':'none'}, behavior_observed=[], factual_support=[], reviewer_kind='ai',
            reviewer_id='test-ai', rubric_sha=cfg['rubric_digest'], evidence_refs=[],
            uncertain_reason=None, timestamp='2026-12-11',
            mechanism_diagnostics={**{k:{'label':'pass'} for k in
                ['factual_error','condition_error','behavior_appropriateness']}, 'goal_coverage':[]})
            for p in pop for rep in range(2)]
        if batch == 1 and invalid == 'missing_slot':
            rows.pop()
        if batch == 1 and invalid == 'wrong_reviewer_kind':
            rows[0]['reviewer_kind'] = 'human'
        put(lock/'ratings.private.jsonl', rows, lines=True)
        put(lock/'receipt.json', dict(status='PENDING' if batch == 1 and invalid == 'late_unlocked_part'
            else 'BLIND_RATINGS_LOCKED', ratings_sha256=file_sha(lock/'ratings.private.jsonl'),
            rubric_sha=cfg['rubric_digest'], map_accessed=False))
        seal(lock)
        parts.append(dict(lock_root=str(lock), **{k:str(tmp_path/'MUST_NOT_OPEN') for k in
            ['exchange_root','mapping','salt','release']}))
    parts_file = tmp_path/'parts.json'
    put(parts_file, parts)
    if invalid == 'none':
        validated = cli.preflight(parts, pop, cfg)
        assert sum(len(rows) for _, rows in validated) == 96
        return
    def forbidden_map(*args, **kwargs):
        raise AssertionError('mapping opened before the complete blind population was locked')
    monkeypatch.setattr(cli, 'released_b_mapping', forbidden_map)
    monkeypatch.setattr(sys, 'argv', [str(script), '--preparation', str(preparation),
        '--parts', str(parts_file), '--out', str(tmp_path/'out')])
    with pytest.raises(ValueError):
        cli.main()
    assert not (tmp_path/'out').exists()
