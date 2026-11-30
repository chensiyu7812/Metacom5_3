"""Selection/lineage checks only, not B implementation or model acceptance."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'docs/need_aware_agent_20261127/writer_pilot_a_20261130'


def read(name):
    return json.loads((ROOT / name).read_text())


def rows(name):
    return [json.loads(s) for s in (ROOT / name).read_text().splitlines()]


def test_selection_is_exact_and_not_old_full_experiment():
    writers = rows('WRITERS8.jsonl')
    assert [w['writer_index'] for w in writers] == [4, 5, 6, 7, 22, 23, 38, 39]
    assert len({w['original_blueprint_id'] for w in writers}) == 8
    assert len(rows('REPLIES6.jsonl')) == 6
    assert read('POLICY.json')['planned_denominators']['logical_calls'] == 20


def test_each_chain_orders_real_state_updates_after_its_reply():
    for c in read('CHAINS.json'):
        seq = c['sequence']
        for r in rows('WRITERS8.jsonl'):
            if r['chain_id'] != c['chain_id']:
                continue
            assert r['position_id'] in seq
            if r['predecessor'] != 'seed':
                assert seq.index(r['predecessor']) < seq.index(r['position_id'])
        if c['task_index'] is not None:
            for turn in range(3):
                assert seq.index('C'+str(turn)) < seq.index('G'+str(turn))
    c = next(c for c in read('CHAINS.json') if c['chain_id'] == 'subject_constraint')
    for turn, writer in enumerate(['W05', 'W06', 'W07']):
        assert c['sequence'].index('G'+str(turn)) < c['sequence'].index(writer)
    c = next(c for c in read('CHAINS.json') if c['chain_id'] == 'preference_change')
    assert 'actual_old_pre_W22' in c['seed']
    assert 'already stored active' in c['scope']


def test_source_cutoff_and_public_private_separation():
    for w in rows('WRITERS8.jsonl'):
        assert all(s['speaker'] == 'user' and s['order'] < w['cutoff'] for s in w['sources'])
        assert 'legal_user_records' not in w and 'original_output' not in w
    assert all('source_record' not in x for x in rows('TARGETS.jsonl'))
    assert all('contract' not in x for x in rows('REPLIES6.jsonl'))


def test_no_implicit_model_success_or_authorization():
    f = read('FREEZE.json')
    assert f['new_model_results'] == 0 and f['new_questions'] == 0
    assert 'CPU acceptance pending' in f['status']
    assert 'not independent human' in read('POLICY.json')['review']
    assert 'No automatic semantic pass' in read('POLICY.json')['semantics']


def test_frozen_public_file_hashes():
    for path, sha in read('FREEZE.json')['public_files'].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == sha
