"""Supply diagnostic (B, 2026-12-01, A's PR #45 material_v2): request identity checks, execution order, the existing
runner end to end on CPU (plumbing stand-in that dies like the real worker), export statuses, technical verify, the
always-written seal and A's receipt check. Synthetic rows only; never model results."""
import argparse
import json
import sys
from pathlib import Path

import pytest

from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime import requests as Q

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware'
sys.path.insert(0, str(SCRIPTS))
import supply_diagnostic_b as SD  # noqa: E402

DEC = dict(do_sample=False, enable_thinking=False, eos_token_id=[248044, 248046], max_new_tokens=384, num_beams=1,
           pad_token_id=248044, repetition_penalty=1.0, seed=0, suppress_tokens=[])
G = 'naag:Qwen35:test'
POS = [f'{c}:reply:{t}' for c in ('subject_constraint', 'preference_change') for t in range(3)]


def arow(pos, arm, text=None, n=5):
    msgs = [dict(role='system', content='System.\n' + C.GENERATOR_GUIDANCE_V2), dict(role='user', content=text or f'{pos} {arm}')]
    ids = list(range(n))
    return dict(material_position_id=f'{pos}|{arm}', position_id=pos, arm=arm, diagnostic_only=arm == SD.REFERENCE_ARM,
                original_cell_id='c-' + pos, messages=msgs, messages_sha256=digest(msgs), input_ids=ids, input_tokens=n,
                decode=DEC, g_id=G, model_input_sha256=Q.physical_identity(G, msgs, ids, DEC), source_records=[],
                state_block=False, skill_id=None, recent_sha256='r')


def a_rows():
    rows = [arow(p, arm) for p in POS for arm in SD.MAIN_ARMS]
    return rows + [arow('subject_constraint:reply:2', SD.REFERENCE_ARM)]


def rehash(r):
    r['messages_sha256'] = digest(r['messages'])
    r['model_input_sha256'] = Q.physical_identity(r['g_id'], r['messages'], r['input_ids'], r['decode'])
    return r


def test_frozen_rows_pass_and_every_tamper_is_named():
    assert all(SD.check_request(r, g_id=G, decode=DEC) == [] for r in a_rows())
    r = a_rows()[0]; r['messages'][1]['content'] += ' extra'
    assert any('naareq identity' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = rehash(dict(a_rows()[0], decode=dict(DEC, max_new_tokens=1536)))
    assert any('decode differs' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = a_rows()[0]; r['messages'][1]['content'] = C.STATE_HEADER_V2 + '\n- x'; rehash(r)
    assert any('state block' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = a_rows()[0]; r['source_records'] = [dict(original_text='x', rating='pass')]
    assert any('evaluation field' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = a_rows()[0]; r['messages'][0]['content'] = 'System.'; rehash(r)
    assert any('guidance missing' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = dict(a_rows()[-1], diagnostic_only=False)
    assert any('diagnostic flag' in x for x in SD.check_request(r, g_id=G, decode=DEC))
    r = dict(a_rows()[0], input_ids=list(range(12001))); r['input_tokens'] = 12001; rehash(r)
    assert any('capacity' in x for x in SD.check_request(r, g_id=G, decode=DEC))


def test_execution_order_keeps_pairs_alternates_chains_and_runs_the_reference_last():
    order = [r['material_position_id'] for r in SD.exec_order(a_rows())]
    assert order[:4] == ['subject_constraint:reply:0|context_only', 'subject_constraint:reply:0|fixed_B1',
                         'preference_change:reply:0|context_only', 'preference_change:reply:0|fixed_B1']
    assert order[-1] == 'subject_constraint:reply:2|direct_source_reference'
    for k in range(0, 12, 2):                                      # every prefix of even length = complete pairs
        assert order[k].split('|')[0] == order[k + 1].split('|')[0]


def package(tmp_path):
    rows = SD.runner_rows(a_rows(), freeze_sha256='f' * 64, model_id='Qwen/Qwen3.5-9B', decode=DEC)
    md = tmp_path / 'manifest'; md.mkdir()
    SD.jsonl(md / 'requests.private.jsonl', rows)
    m = dict(protocol=SD.MANIFEST_PROTOCOL, authorized=False, utc='2026-12-01T00:00:00+00:00', model_order=['Qwen35'],
             bindings={'Qwen35': dict(decode=DEC, g_id=G, label='Qwen35')}, caps=dict(SD.CAPS), decode=DEC,
             counts=dict(Q.deduplicate([dict(r) for r in rows])), requests_file='requests.private.jsonl',
             requests_sha256=SD.sha(md / 'requests.private.jsonl'), requests=SD.index_rows(rows),
             a_material=dict(freeze=dict(sha256='f' * 64), requests=dict(path=str(tmp_path / 'absent'), sha256='0'),
                             evaluation_policy_sha256='p' * 64),
             executor_checkout_head='h' * 40, budget=dict(planned_gpu_s=1., worst_gpu_s=2.), runtime={}, scope_sha256='s')
    (md / 'MANIFEST.json').write_text(json.dumps(m))
    return md, rows


def run_all(tmp_path, **inject):
    md, rows = package(tmp_path)
    rr = tmp_path / 'run'
    pick = lambda k: [rows[i]['material_position_id'] for i in inject.get(k, ())]
    ns = argparse.Namespace(manifest_dir=str(md), run_root=str(rr), plumbing=True, approval=None,
                            inject_transient=pick('transient'), inject_persistent=pick('persistent'), inject_timeout=pick('timeout'))
    SD.cmd_run(ns)
    SD.cmd_export(argparse.Namespace(manifest_dir=str(md), run_root=str(rr), out=str(rr / 'export'), plumbing=True))
    rc = SD.cmd_verify(argparse.Namespace(manifest_dir=str(md), run_root=str(rr), export=str(rr / 'export'),
                                          out=str(rr / 'B_VERIFY.json'), plumbing=True, check_a_material=False))
    out = {r['material_position_id']: r for r in SD.jl(rr / 'export/outputs.private.jsonl')}
    return md, rr, rows, out, rc, json.loads((rr / 'export/EXPORT_SUMMARY.json').read_text()), \
        json.loads((rr / 'export/RESOURCE_RECEIPT.json').read_text())


def test_plumbing_run_completes_all_13_through_the_existing_runner(tmp_path):
    md, rr, rows, out, rc, summ, rec = run_all(tmp_path)
    assert rc == 0 and summ['run_status'] == 'finished' and summ['status_counts']['all'] == {'completed': 13}
    assert rec['actual'] == dict(physical_attempts=13, technical_retries=0, model_loads=1, gpu_wall_s=rec['actual']['gpu_wall_s'])
    r = out[rows[0]['material_position_id']]
    assert all(k in r for k in SD.OUTPUT_ROW_REQUIRED) and r['output'].startswith('PLUMBING') and r['status'] == 'completed'
    assert r['model_input_sha256'].startswith('naareq:') and r['request_sha256'].startswith('naasup:')
    assert summ['planned'] == dict(total=13, main_new=12, direct_source_reference=1)


def test_a_transient_worker_failure_is_retried_once_after_the_one_reload_and_kept(tmp_path):
    md, rr, rows, out, rc, summ, rec = run_all(tmp_path, transient=[4])
    assert rc == 0 and summ['run_status'] == 'finished'
    assert rec['actual']['physical_attempts'] == 14 and rec['actual']['technical_retries'] == 1 and rec['actual']['model_loads'] == 2
    att = out[rows[4]['material_position_id']]['attempts']
    assert [x['end_event'] for x in att] == ['ATTEMPT_FAILED', 'ATTEMPT_RESULT']


def test_a_persistent_timeout_stops_the_run_and_later_positions_stay_not_executed(tmp_path):
    md, rr, rows, out, rc, summ, rec = run_all(tmp_path, timeout=[4])
    st = [out[r['material_position_id']]['status'] for r in rows]
    assert rc == 0 and summ['run_status'] == 'stopped'
    assert st[:4] == ['completed'] * 4 and st[4] == 'timeout' and set(st[5:]) == {'not_executed'}
    assert rec['actual']['model_loads'] == 2 and rec['actual']['physical_attempts'] == 6
    assert [(s['event'], s['reason']) for s in summ['stops']] == [('MODEL_STOP', '2 consecutive failures')]


def test_seal_is_always_written_and_never_to_A_for_plumbing(tmp_path):
    md, rows = package(tmp_path)
    ev = SD.seal_event(manifest_dir=str(md), export=str(tmp_path / 'none'), run_root=str(tmp_path / 'r'), kind='model',
                       exit_codes=dict(runner=1, export=None, verify=None))
    assert all(k in ev for k in SD.SEAL_REQUIRED) and ev['final'] is False and ev['run_status'] == 'failed_no_export'
    assert ev['a_material_freeze_sha256'] == 'f' * 64 and ev['bundle']['sha256'] == SD.sha(md / 'requests.private.jsonl')
    with pytest.raises(SystemExit):
        SD.cmd_seal(argparse.Namespace(out=str(SD.SEAL_PATH), plumbing=True, manifest_dir=str(md), export='x', run_root='x',
                                       verify=None, approval=None, runner_rc=None, export_rc=None, verify_rc=None))


def test_seal_after_a_plumbing_run_names_export_ledger_and_receipt(tmp_path):
    md, rr, rows, out, rc, summ, rec = run_all(tmp_path)
    ev = SD.seal_event(manifest_dir=str(md), export=str(rr / 'export'), run_root=str(rr), kind='plumbing',
                       exit_codes=dict(runner=0, export=0, verify=0), verify=str(rr / 'B_VERIFY.json'))
    assert ev['final'] is True and ev['run_status'] == 'finished' and ev['run_id'] == summ['run_id']
    for k in ('export_summary', 'ledger', 'resource_receipt'):
        assert set(ev[k]) == {'path', 'sha256'} and SD.sha(ev[k]['path']) == ev[k]['sha256']
    assert ev['seal_subdirectory'] == 'seal-' + ev['export_summary']['sha256'] and ev['b_technical_verify']['passed'] is True


def test_A_receipt_must_name_exactly_this_package_and_never_claim_gpu_authority(tmp_path):
    md, _ = package(tmp_path)
    exp = SD.expected_receipt(str(md))
    good = dict(protocol=SD.A_RECEIPT_PROTOCOL, side='A', accepted=True, gpu_authorized=False, **exp)
    assert SD.check_a_receipt(good, exp) == []
    for k, v in (('gpu_authorized', True), ('accepted', False), ('manifest_canonical_sha256', 'x'),
                 ('a_material_freeze_sha256', 'ae2dfc3d'), ('protocol', 'naa-a-writer-pilot-receipt-v1')):
        assert SD.check_a_receipt(dict(good, **{k: v}), exp), k


def test_budget_worst_case_fits_the_cap_with_the_measured_rates():
    rates = [dict(prefill_tok_s=5070., decode_tok_s=20.9, per_call_overhead_s=0.25, load_s=38.7, teardown_s=1.45,
                  first_call_warmup_s=32.7, new_length_warmup_s=9.)]
    rows = [dict(input_tokens=n) for n in (409, 1664, 413, 8621, 627, 1882, 1079, 9297, 531, 2044, 592, 8792, 611)]
    b = SD.estimate(rows, SD.CAPS, rates, 169)
    assert b['input_tokens_total'] == 36562 and b['planned_gpu_s'] < b['worst_without_failure_gpu_s'] < b['worst_gpu_s'] <= 700
