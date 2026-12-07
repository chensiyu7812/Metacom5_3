"""PR77 J1 runner CPU contract: A4500 idle rule (same as the digitalhuman-perception jobs), debug-set builder refusals."""
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))
judge_run = pytest.importorskip('judge_run')
from metacom_pm.need_aware.agent import judge_contract as J  # noqa: E402

U = judge_run.A4500_UUID


def test_idle_board_rule():
    ok = f'NVIDIA RTX A4500, {U}, 20470, 1, 0'
    assert judge_run.idle_board(ok, '')[0]
    assert not judge_run.idle_board(f'NVIDIA RTX A4500, {U}, 20470, 900, 0', '')[0]
    assert not judge_run.idle_board(ok, f'{U}, 1234')[0]
    assert judge_run.idle_board(ok, 'GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4, 99')[0]      # A6000 process is not on the A4500
    assert not judge_run.idle_board(f'NVIDIA RTX A6000, {U}, 49140, 1, 0', '')[0]


def _row(i, split='debug', preds=True):
    reply = f'reply {i}: you can water on Thursday.'
    p = [dict(predicate_id='p1', text='Says the user can water on Thursday', subject='user', normative_status='must',
              severe=False, source_ids=['s'], annotator_kind='human')] if preds else []
    return dict(reply_id=f'r{i}', split=split, request_sha256='x', output_sha256=hashlib.sha256(reply.encode()).hexdigest(),
                sources='s: garden', question='Can I water?', reply=reply, predicates=p)


def test_build_debug():
    rows, skipped = judge_run.build_debug([_row(i) for i in range(31)] + [_row(31, preds=False)])
    assert len(rows) == 31 and skipped == [dict(reply_id='r31', status='no_predicates')]
    assert 'must' not in str(rows[0]['messages']) and rows[0]['schema']['properties']['items']['minItems'] == 1
    with pytest.raises(J.JudgeContractError, match='only the fixed debug split'):
        judge_run.build_debug([_row(0, split='validation')])
    with pytest.raises(J.JudgeContractError, match='exactly 32'):
        judge_run.build_debug([_row(i) for i in range(10)])
    bad = _row(0); bad['reply'] += ' edited'
    with pytest.raises(J.JudgeContractError, match='reply bytes'):
        judge_run.build_debug([bad])


def _v2_row(i, tmp_path):
    import json as _j
    seal = tmp_path / 'seal.json'; seal.write_text('{}')
    out = f'reply {i}: use the full name.'
    msgs = [dict(role='system', content='Observe.'), dict(role='user', content='Sources...\n<<<REPLY\n' + out + '\nREPLY>>>\nBehaviors')]
    schema = judge_run.J2.output_schema(['p01', 'p02'])
    return dict(protocol=judge_run.J2.PROTOCOL, item_id=f'D{i:03d}', calibration_split='debug32', output=out,
                output_sha256=hashlib.sha256(out.encode()).hexdigest(), judge_messages=msgs,
                judge_messages_sha256=hashlib.sha256(_j.dumps(msgs, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
                output_schema=schema, request_sha256='naareq:x', actual_generation_source_seal=dict(path=str(seal), sha256=hashlib.sha256(b'{}').hexdigest()))


def test_build_debug_v2_and_parser(tmp_path):
    rows = judge_run.build_debug_v2([_v2_row(i, tmp_path) for i in range(32)])
    assert len(rows) == 32 and rows[0]['predicate_ids'] == ['p01', 'p02'] and rows[0]['protocol'] == judge_run.J2.PROTOCOL
    bad = _v2_row(0, tmp_path); bad['output'] += ' x'
    with pytest.raises(J.JudgeContractError, match='output bytes'):
        judge_run.build_debug_v2([bad])
    bad = _v2_row(0, tmp_path); bad['calibration_split'] = 'locked64'
    with pytest.raises(J.JudgeContractError, match='only v2 debug32'):
        judge_run.build_debug_v2([bad])
    raw = '{"items":[{"predicate_id":"p01","observed":"yes","attribution":"user","assertion_mode":"recommended","scope_match":"yes",' \
          '"evidence_quote":"use the full name","reason_code":"stated"},{"predicate_id":"p02","observed":"not_addressed","attribution":"none",' \
          '"assertion_mode":"absent","scope_match":"unknown","evidence_quote":"","reason_code":"absent"}]}'
    p = judge_run.parse_for(rows[0], raw)
    assert p['p01']['status'] == 'valid' and p['p02']['status'] == 'valid'
