"""Synthetic fixtures only; no private conversation is present in these tests."""
from copy import deepcopy
import json
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import resolve
from metacom_pm.need_aware.adaptive_v1_data.replay import MODE, checkpoint_task, prepare_replay, reload_source
from metacom_pm.need_aware.adaptive_v1_data.requests import build_requests
from metacom_pm.need_aware.agent.companion import History
from metacom_pm.need_aware.memory.writer import MemoryStore


def fixture(tmp_path):
    from test_nac_a_contracts import runtime
    bundle = tmp_path / 'source'; bundle.mkdir()
    task = runtime(bundle)
    messages = [dict(role='user', content='My mother likes gardening.\u2028She told me yesterday.'),
                dict(role='assistant', content='An old source assistant claim.'),
                dict(role='user', content='I used to like music; not anymore.'),
                dict(role='assistant', content='A second source assistant turn.'),
                dict(role='user', content='Please just listen.')]
    task.update(cutoff=4, current_messages=messages[1:], user_query=messages[4]['content'], history_ref='native.json')
    task['allowed_scope'].update(cutoff=4, source_ids=['synthetic-family:m'+str(i) for i in range(4)])
    put(bundle/'native.json', dict(owner_id=task['owner_id'], source_family='synthetic-family', messages=messages[:4]))
    task['history_sha256'] = file_sha(bundle/'native.json')
    for rel, rows in [
        ('runtime.private.jsonl', [task]),
        ('norm.private.jsonl', [dict(task_id=task['task_id'], status='verified')]),
        ('task_index.host.private.jsonl', [dict(task_id=task['task_id'], family_id='synthetic-family', split='dev', origin_type='native_human', source_id='synthetic-source')]),
        ('family_split.jsonl', [dict(family_id='synthetic-family', split='dev')]),
        ('source_index.private.jsonl', [dict(source_id='synthetic-source', family_id='synthetic-family', owner_id=task['owner_id'], dataset='ESConv', revision='synthetic-fixture')])]:
        put(bundle/rel, rows, lines=True)
    seal(bundle)
    points = []
    for cutoff in (2, 4):
        t, _ = checkpoint_task(task, 'synthetic-family', messages, cutoff)
        n = dict(task_id=t['task_id'], family_id='synthetic-family', origin_type='native_human', status='verified',
            reviewed_input_sha256=digest(t), review_timestamp='synthetic', annotation_kind='synthetic_source_review',
            required_goals=['Respect the current request.'], necessary_facts=[], allowed_behavior_sets=[['listen']],
            hard_constraints=[], soft_preferences=[], meaningful_unknowns=[], evidence_refs=['current:'+t['task_id']],
            scope_judgement=[], provenance=[dict(source='synthetic-fixture')], reviewer_ids=['synthetic-ai'], applicability={})
        points.append(dict(cutoff=cutoff, norm=n))
    review = dict(source_task_id=task['task_id'], source_runtime_sha256=digest(task), mode=MODE,
                  status='verified', reviewer_kind='ai', reviewer_id='synthetic-ai', timestamp='synthetic', checkpoints=points)
    return bundle, task, messages, review


def run_fixture(tmp_path, review, bundle):
    rp = tmp_path/'reviews.jsonl'; put(rp, [review], lines=True)
    out = tmp_path/'replay'; out.mkdir()
    return out, prepare_replay(bundle, rp, out)


def test_real_append_reload_preserves_prefix_and_source_attribution(tmp_path, monkeypatch):
    bundle, original, messages, review = fixture(tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError('source replay must not use live-agent attribution')
    for method in ('records', 'store', 'live_units'):
        monkeypatch.setattr(History, method, forbidden)
    out, receipt = run_fixture(tmp_path, review, bundle)
    assert receipt['actual_source_turn_appends'] == 4
    assert receipt['actual_history_disk_reloads'] == 6
    assert receipt['actual_store_disk_reloads'] == 2
    assert receipt['generated_turns'] == 0 and not receipt['causal_feedback_claim']
    rows = readl(out/'runtime.private.jsonl')
    for row in rows:
        legal = resolve(row, 'synthetic-family', out)
        assert [x.original_text for x in legal] == [m['content'] for m in messages[:row['cutoff']]]
        store = MemoryStore.from_dict(json.loads((out/'stores'/f"{row['task_id']}.json").read_text()))
        assert all(u.fact_subject == 'not_determined' for u in store.units)
        assert all(u.speaker_role == 'earlier_assistant_unestablished' for u in store.units if u.speaker == 'assistant')
        assert all(u.order < row['cutoff'] for u in store.units)
    assert rows[-1]['current_messages'] == original['current_messages']
    manifest = verify(out)
    assert manifest['files']['norm.private.jsonl']['audience'] == 'A_only'
    requests = tmp_path/'requests'; requests.mkdir()
    assert build_requests(out, 'multi', requests)['logical_outputs'] == 4
    assert all(r['status']=='NOT_RUN' for r in readl(requests/'logical_requests.private.jsonl'))
    from metacom_pm.need_aware.adaptive_v1_data.cli import main
    handoff = tmp_path/'handoff'
    monkeypatch.setattr('sys.argv', ['make_handoff', '--bundle', str(out), '--out', str(handoff)])
    main('make_handoff')
    assert not (handoff/'norm.private.jsonl').exists()
    assert not (handoff/'replay_reviews.private.jsonl').exists()
    for row in rows:
        resolve(row, 'synthetic-family', handoff)


@pytest.mark.parametrize('fault', ['reverse', 'duplicate', 'future', 'assistant', 'bool', 'norm_hash', 'norm_future', 'runtime_hash', 'fabricated_mode'])
def test_replay_rejects_invalid_source_or_review(tmp_path, fault):
    bundle, task, messages, review = fixture(tmp_path)
    if fault=='reverse': review['checkpoints'].reverse()
    if fault=='duplicate': review['checkpoints'][0]['cutoff']=4
    if fault=='future': review['checkpoints'][0]['cutoff']=5
    if fault=='assistant': review['checkpoints'][0]['cutoff']=1
    if fault=='bool': review['checkpoints'][0]['cutoff']=True
    if fault=='norm_hash': review['checkpoints'][0]['norm']['reviewed_input_sha256']='wrong'
    if fault=='norm_future': review['checkpoints'][0]['norm']['evidence_refs']=['synthetic-family:m3']
    if fault=='runtime_hash': review['source_runtime_sha256']='wrong'
    if fault=='fabricated_mode': review['mode']='closed_loop_actual_user_feedback'
    with pytest.raises(ValueError): run_fixture(tmp_path, review, bundle)


@pytest.mark.parametrize('fault', ['wrong_owner', 'wrong_family', 'prefix_rewrite', 'broken_hash'])
def test_source_reload_rejects_validly_rehashed_wrong_owner_or_prefix(tmp_path, fault):
    path=tmp_path/'history.jsonl'
    log=History('owner',path=path,source_family='family')
    log.add('user','Synthetic original.',owner_id='owner',source_family='family',source_binding='binding',origin=MODE)
    expected=[dict(role='user',content='Synthetic original.')]
    if fault=='broken_hash': path.write_text(path.read_text().replace('Synthetic original.','Tampered text.'))
    if fault=='prefix_rewrite': expected=[dict(role='user',content='Different expected source.')]
    with pytest.raises(ValueError):
        reload_source(path,'other' if fault=='wrong_owner' else 'owner',
                      'other' if fault=='wrong_family' else 'family',expected,'binding')


@pytest.mark.parametrize('fault', ['owner', 'runtime', 'duplicate'])
def test_multiturn_requests_require_bound_host_checkpoints(tmp_path, fault):
    bundle, task, messages, review=fixture(tmp_path)
    out,_=run_fixture(tmp_path, review, bundle)
    from metacom_pm.need_aware.adaptive_v1_data.replay import validate_replay_binding
    host=readl(out/'replay.host.private.jsonl'); row=readl(out/'runtime.private.jsonl')[0]
    if fault=='owner':host[0]['owner_id']='other'
    if fault=='runtime':host[0]['checkpoints'][0]['runtime_sha256']='wrong'
    if fault=='duplicate':host[0]['checkpoints'].append(deepcopy(host[0]['checkpoints'][0]))
    with pytest.raises(ValueError): validate_replay_binding(out,verify(out),row,host)


@pytest.mark.parametrize('fault', ['fit', 'source_owner', 'source_dataset', 'source_family', 'controlled'])
def test_replay_cannot_reassign_source_lineage_or_split(tmp_path, fault):
    bundle,task,messages,review=fixture(tmp_path)
    index=readl(bundle/'task_index.host.private.jsonl')
    sources=readl(bundle/'source_index.private.jsonl')
    splits=readl(bundle/'family_split.jsonl')
    if fault=='fit':splits[0]['split']='fit'
    if fault=='source_owner':sources[0]['owner_id']='other'
    if fault=='source_dataset':sources[0]['dataset']='unverified'
    if fault=='source_family':sources[0]['family_id']='other'
    if fault=='controlled':index[0]['origin_type']='controlled_variant'
    # A new synthetic bundle rather than mutating/resealing an existing one.
    changed=tmp_path/'changed';changed.mkdir()
    replacements={'task_index.host.private.jsonl':index,'source_index.private.jsonl':sources,'family_split.jsonl':splits}
    for rel in verify(bundle)['files']:
        if rel in replacements:put(changed/rel,replacements[rel],lines=True)
        else:(changed/rel).write_bytes((bundle/rel).read_bytes())
    seal(changed)
    with pytest.raises(ValueError,match='dev families'):run_fixture(tmp_path,review,changed)
