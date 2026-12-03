"""Retention/identity checks only; fixtures are not semantic training examples."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))
from resource_state_candidates import preserve, read_rows, proposal


@pytest.mark.parametrize('field', ['proposed_disposition', 'disposition'])
def test_both_wire_versions_keep_semantic_proposals(field):
    assert proposal({'judgement': {field: 'semantic_adaptation'}}) == 'teacher_proposal'
    assert proposal({'disposition': 'unknown', 'views': {'G1': {field: 'semantic_adaptation'}}}) == 'side_proposal'


def dump(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    return path


def fixture(tmp_path):
    pool = tmp_path / 'pool'
    task = dict(example_id='fit-case', split='fit', order=0, original_target='reply',
                original_target_sha256='canonical-id', source_family='fit-family', source_type='L1',
                original_provenance={'source': 'training-fixture'}, views={'Gclean': 'v0', 'G1': 'v1'})
    dump(pool / 'runtime/records.private.jsonl', [task])
    dump(pool / 'runtime/views.private.jsonl', [
        dict(view_id='v0', messages=[{'role': 'user', 'content': 'visible old'}]),
        dict(view_id='v1', messages=[{'role': 'user', 'content': 'visible additional'}])])
    return pool


def test_keep_side_proposal_even_if_pair_is_unknown(tmp_path):
    pool = fixture(tmp_path)
    original = dict(example_id='fit-case', disposition='unknown_disagreement',
                    views={'G1': {'proposed_disposition': 'semantic_adaptation'}},
                    target='reply', target_sha256=hashlib.sha256(b'reply').hexdigest())
    source = dump(tmp_path / 'merge.jsonl', [original])
    original_bytes = source.read_bytes()
    out = tmp_path / 'archive'
    assert preserve(pool, [source], out)['candidates'] == 1
    row = read_rows(out / 'CANDIDATES.private.jsonl')[0]
    assert row['semantic_outputs'][0]['output'] == original
    assert row['delivered_inputs']['G1']['messages'][0]['content'] == 'visible additional'
    assert row['state_assessment']['before'] is None
    assert row['state_assessment']['status'] == 'unknown'
    assert row['same_target_training_eligible'] is False
    assert source.read_bytes() == original_bytes
    with pytest.raises(FileExistsError):
        preserve(pool, [source], out)


def test_text_mentions_do_not_create_semantic_labels(tmp_path):
    pool = fixture(tmp_path)
    source = dump(tmp_path / 'j.jsonl', [dict(example_id='fit-case', status='parse_failed',
        raw='semantic_adaptation, conflicting memory, updated state',
        judgement=None)])
    report = preserve(pool, [source], tmp_path / 'archive')
    assert report['candidates'] == 0
    assert report['fixed_pool'] == 1 and report['outputs_observed_tasks'] == 1


def test_repaired_target_identity_preserved_not_mixed_with_original(tmp_path):
    pool = fixture(tmp_path)
    j = dump(tmp_path / 'recheck.jsonl', [dict(example_id='fit-case', view_id='v1',
        target_sha256=hashlib.sha256(b'changed reply').hexdigest(),
        judgement={'proposed_disposition': 'semantic_adaptation'})])
    with pytest.raises(ValueError, match='unbound target'):
        preserve(pool, [j], tmp_path / 'unbound')
    r = dump(tmp_path / 'R.jsonl', [dict(key='fit-case', result={'revised_target': 'changed reply'})])
    preserve(pool, [j, r], tmp_path / 'archive')
    row = read_rows(tmp_path / 'archive/CANDIDATES.private.jsonl')[0]
    assert set(row['target_variants_by_utf8_sha256'].values()) == {'reply', 'changed reply'}
    assert row['original_same_target'] == 'reply'


def test_unknown_task_and_bad_state_reference_refuse(tmp_path):
    pool = fixture(tmp_path)
    source = dump(tmp_path / 'j.jsonl', [dict(example_id='formal-test', disposition='semantic_adaptation')])
    with pytest.raises(ValueError, match='outside frozen fit pool'):
        preserve(pool, [source], tmp_path / 'refused')
    dump(source, [dict(example_id='fit-case', disposition='semantic_adaptation')])
    review = dump(tmp_path / 'review.jsonl', [dict(example_id='fit-case', status='proposed',
        reviewer_identity='test fixture', before={'evidence': [dict(view_id='v0', message_index=0, exact_quote='absent')]} )])
    with pytest.raises(ValueError, match='unverifiable state citation'):
        preserve(pool, [source], tmp_path / 'bad_quote', review)
