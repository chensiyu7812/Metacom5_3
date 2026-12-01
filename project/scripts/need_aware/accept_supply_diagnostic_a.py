#!/usr/bin/env python3
"""A's bounded CPU acceptance: read B's sole package and existing plumbing seals.

Never runs a backend, creates a manifest, edits a source, or scores synthetic text.
Outputs are acceptance evidence only; the receipt itself is issued separately.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

import supply_diagnostic_b as B
from prepare_supply_diagnostic_a import read, jl, require, ref, dump
from verify_supply_diagnostic_a import verify as verify_a_material
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.runtime.authorization import runtime_identity
from metacom_pm.need_aware.runtime.runner import _wire

HEAD = '561ce4009d2279d7b79d1f31981ab387a1e313c4'
MANIFEST_SHA = 'f4c5d6e20bae5a97b0dca3f8a91c7062154ec3fb64322f0c99340f124fec7928'
EXPECTED_CAPS = dict(max_physical_calls=14, max_retries_total=1, max_model_loads_per_model=2,
                     max_attempts_per_request=2, request_seconds=90, max_gpu_seconds=700,
                     load_seconds=300, teardown_seconds=10, consecutive_failure_stop=2,
                     smoke_calls=0, input_cap=12000, backend_cap=16384)


def bound(r):
    require(Path(r['path']).is_file() and B.sha(r['path']) == r['sha256'], 'file reference changed: ' + str(r))
    return Path(r['path'])


def envelope(event, expected, *, kind):
    require(event['protocol'] == B.SEAL_PROTOCOL, 'wrong event protocol')
    require(all(k in event for k in B.SEAL_REQUIRED), 'missing event fields')
    require(event['result_kind'] == kind, 'synthetic/model result separation')
    require(event['execution_head'] == expected['execution_head'], 'wrong execution')
    require(event['manifest']['sha256'] == expected['manifest_file_sha256'] and
            event['manifest']['canonical_sha256'] == expected['manifest_canonical_sha256'], 'wrong manifest')
    require(event['bundle']['sha256'] == expected['bundle_sha256'], 'wrong request bundle')
    require(event['a_material_freeze_sha256'] == expected['a_material_freeze_sha256'], 'wrong A material')
    bound(event['manifest']); bound(event['bundle'])
    if not event['final']:
        return 'incomplete_technical_event_no_scoring'
    require(event['export_summary'] is not None, 'final event requires export')
    bound(event['export_summary']); bound(event['ledger']); bound(event['resource_receipt'])
    require(event.get('b_technical_verify', {}).get('passed') is True and
            event['exit_codes']['export'] == event['exit_codes']['verify'] == 0, 'failed export/verification')
    bound(event['b_technical_verify'])
    return 'plumbing_reception_only' if kind == 'plumbing' else 'sealed_for_semantic_review'


def check_case(name, case, manifest, rows, expected, contracts):
    seal_path = bound(case['seal']); bound(case['verify'])
    ev = read(seal_path)
    require(envelope(ev, expected, kind='plumbing') == 'plumbing_reception_only', 'CPU case kind')
    try:
        envelope(ev, expected, kind='model')
    except ValueError as e:
        require(str(e) == 'synthetic/model result separation', 'unexpected model-path rejection')
    else:
        raise ValueError('plumbing must not enter model evaluation')
    summary = read(ev['export_summary']['path'])
    require(summary['run_id'] == ev['run_id'] and summary['result_kind'] == 'plumbing', 'seal/export identity')
    require(summary['a_material_freeze_sha256'] == expected['a_material_freeze_sha256'], 'export/A freeze')
    for item in summary['files'].values():
        bound(item)
    events = jl(ev['ledger']['path'])
    prev = None
    for i, e in enumerate(events):
        require(e['seq'] == i and e['previous_event_sha256'] == prev and
                e['manifest_sha256'] == expected['manifest_canonical_sha256'], 'ledger scope or chain')
        require(digest({k:v for k,v in e.items() if k != 'event_sha256'}) == e['event_sha256'], 'ledger hash')
        prev = e['event_sha256']
    require(B.sha(Path(ev['run_root']) / 'plumbing/LEDGER.001.jsonl') == ev['ledger']['sha256'], 'ledger copy')
    output = jl(summary['files']['outputs']['path'])
    require(output == B.collect(rows, events, result_kind='plumbing', run_id=summary['run_id']), 'full export replay')
    require(len(output) == len({r['material_position_id'] for r in output}) == 13, 'missing/duplicate position')
    src = {r['material_position_id']: r for r in rows}
    starts = [e for e in events if e['event'] == 'ATTEMPT_START']
    attempt_counts = Counter(e['request_sha256'] for e in starts)
    require(set(attempt_counts) <= {r['model_input_sha256'] for r in rows}, 'out-of-scope call')
    successes = [e for e in events if e['event'] == 'ATTEMPT_RESULT']
    failures = [e for e in events if e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID')]
    sessions = [e for e in events if e['event'] == 'MODEL_SESSION_END']
    require(len(sessions) == len({e['session_id'] for e in sessions}), 'duplicate closed session')
    loads = [e for e in events if e['event'] == 'LOAD_START']
    require({e['session_id'] for e in loads} == {e['session_id'] for e in sessions}, 'all sessions closed')
    wall = sum(e['session_elapsed_s'] for e in sessions)
    counts = dict(physical_attempts=len(starts), technical_retries=sum(n-1 for n in attempt_counts.values()),
                  model_loads=len(loads), gpu_wall_s=round(wall, 3))
    cost = read(ev['resource_receipt']['path'])
    require(cost['actual'] == counts, 'independent physical-count/cost recomputation')
    require(cost['tokens']['input_total'] == sum(e['input_tokens'] for e in successes) and
            cost['tokens']['output_total'] == sum(e['output_tokens'] for e in successes), 'successful-call token accounting')
    load_s = sum(e['session_elapsed_s'] for e in events if e['event'] in ('LOAD_OK', 'LOAD_FAILED'))
    gen_s = sum((e.get('generation_ns') or 0) / 1e9 for e in successes)
    tear_s = sum(e['teardown_s'] for e in sessions)
    split = dict(load_s=round(load_s, 3), generation_s=round(gen_s, 3), teardown_s=round(tear_s, 3),
                 other_in_session_s=round(wall-load_s-gen_s-tear_s, 3))
    require(cost['gpu_wall_split'] == split and cost['all_within_caps'], 'cost split or caps')
    require(sum(x['end_event'] in ('ATTEMPT_FAILED','ATTEMPT_INVALID') for r in output for x in r['attempts']) ==
            len(failures), 'failed attempts lost')
    transported = []
    for r in output:
        source = src[r['material_position_id']]
        require(r['position_id'] in contracts, 'no original contract for reply')
        require(r['request_sha256'] == source['logical_request_sha256'] and
                r['model_input_sha256'] == source['model_input_sha256'], 'output/request binding')
        require(r['main_comparison'] == (r['arm'] != B.REFERENCE_ARM) and
                r['diagnostic_only'] == (r['arm'] == B.REFERENCE_ARM), 'reference isolation')
        require(r['status'] in B.STATUSES, 'technical status')
        require(r['status'] != 'completed' or text_hash(r['output']) == r['output_sha256'], 'output hash')
        require(r['status'] == 'completed' or (r['output_sha256'] is None and r['output_tokens'] is None),
                'failure is not an empty completed answer')
        require(r['status'] != 'not_executed' or (r['attempts'] == [] and r['terminal_ns'] is None), 'unexecuted cost')
        transported.append(dict(material_position_id=r['material_position_id'], status=r['status'],
            main_comparison=r['main_comparison'], original_contract_sha256=contracts[r['position_id']],
            model_input_sha256=r['model_input_sha256'], attempts=len(r['attempts']),
            terminal_attempt_ns=r['terminal_ns'],
            all_attempt_wall_ns=(sum(x['terminal_ns'] for x in r['attempts'])
                                 if all(x['terminal_ns'] is not None for x in r['attempts']) else None),
            new_semantic_rating=None, eligible_for_model_quality=False))
    main = [r for r in output if r['main_comparison']]
    pairs = sum(all(next(r for r in main if r['position_id']==pid and r['arm']==arm)['status']=='completed'
                    for arm in B.MAIN_ARMS) for pid in contracts)
    return dict(case=name, result_kind='plumbing', source_seal=ref(seal_path), accepted_for_reception=True,
                rejected_for_model_quality=True, planned_main=18, reused_real_reply_positions=6,
                main_new_statuses=dict(Counter(r['status'] for r in main)),
                separate_reference_statuses=dict(Counter(r['status'] for r in output if not r['main_comparison'])),
                completed_new_pairs=pairs, physical_counts=counts, failed_attempts=len(failures),
                successful_call_input_tokens=cost['tokens']['input_total'],
                successful_call_output_tokens=cost['tokens']['output_total'],
                note='gpu_wall_s is the original plumbing field name: CPU stand-in session wall, NOT actual GPU use. '
                     'Failed-call emitted tokens unknown; their time is retained in session wall. No synthetic rating.',
                positions=transported)


def main(interface_path, out):
    require(not out.exists(), 'use a new evidence directory, never overwrite')
    interface = read(interface_path)
    require(interface['protocol'] == 'naa-b-supply-diagnostic-interface-v1', 'interface version')
    require(interface['execution']['head'] == HEAD and interface['manifest']['file']['sha256'] == MANIFEST_SHA,
            'only the researcher-named package')
    execution = Path(interface['execution']['worktree'])
    require(subprocess.check_output(['git','-C',str(execution),'rev-parse','HEAD'], text=True).strip()==HEAD, 'execution HEAD')
    require(not subprocess.check_output(['git','-C',str(execution),'status','--porcelain'],text=True).strip(), 'execution clean')
    md = Path(interface['manifest']['dir'])
    bound(interface['manifest']['file']); bound(interface['bundle']); bound(interface['b_prerun_receipt'])
    manifest, rows = B.load_full(md)
    expected = B.expected_receipt(md)
    require(all(interface['a_receipt_expected'][k] == v for k,v in expected.items()), 'expected A receipt')
    require(digest(manifest['runtime']) == interface['execution']['runtime_sha256'] == digest(runtime_identity()), 'runtime')
    require(all(manifest['caps'][k] == v for k,v in EXPECTED_CAPS.items()), 'keep B budget intact')
    require(manifest['authorized'] is False and interface['gpu_authorized'] is False, 'no new GPU authorization')
    script_rel = Path('project/scripts/need_aware/supply_diagnostic_b.py')
    require(B.sha(B.ROOT / script_rel) == B.sha(execution / script_rel), 'B script matches execution')
    for name in ('runner.py','backend.py','hf_worker.py'):
        rel = Path('project/src/metacom_pm/need_aware/runtime') / name
        require(B.sha(B.ROOT / rel) == B.sha(execution / rel), 'runner code identity')
    mat = Path(interface['a_material']['root'])
    validation = verify_a_material(mat)  # existing A read-only native identity and old-score validation
    a_rows = {r['material_position_id']:r for r in jl(mat/'runtime/requests13.private.jsonl')}
    require(len(rows) == len(a_rows) == 13, '13 requests')
    for r in rows:
        a = a_rows[r['material_position_id']]
        require(B.a_row(r) == a and r['a_row_sha256'] == digest(a), 'every full A row unchanged')
        require(_wire(r) == dict(request_sha256=a['model_input_sha256'], **{k:a[k] for k in
                                ('g_id','messages','input_ids','decode')}), 'actual worker wire unchanged')
        require(r['logical_request_sha256'] == B.logical_request_sha256(expected['a_material_freeze_sha256'],a), 'logical id')
        require(not B.check_request(a, g_id=manifest['bindings']['Qwen35']['g_id'], decode=manifest['decode']), 'request boundary')
    require([r['material_position_id'] for r in rows] == interface['scope']['execution_order'], 'frozen order')
    old_binding = read(mat/'runtime/MODEL_BINDING.json')
    binding = manifest['bindings']['Qwen35']
    require({k:v for k,v in old_binding.items() if k!='decode'} == {k:v for k,v in binding.items() if k!='decode'}, 'same model')
    require(binding['decode'] == manifest['decode'] == rows[0]['decode'] and binding['decode']['max_new_tokens']==384,
            'reply decode, not old binding-level writer decode')
    reused = jl(mat/'evaluation/reused6.private.jsonl')
    contracts = {r['position_id']:r['contract']['original_contract_sha256'] for r in reused}
    case_results = [check_case(k,v,manifest,rows,expected,contracts) for k,v in interface['cpu_acceptance']['plumbing'].items()]
    # Test only the no-export envelope, in memory. Never create a run/event or claim a model result.
    absent = B.seal_event(manifest_dir=md, export=out/'not_created', run_root=out/'not_created',
                          kind='plumbing', exit_codes=dict(runner=1,export=1,verify=1))
    require(envelope(absent,expected,kind='plumbing')=='incomplete_technical_event_no_scoring', 'failed seal route')
    require(absent['export_summary'] is None and absent['run_status']=='failed_no_export', 'no missing-output invention')
    summary = dict(protocol='naa-a-supply-acceptance-v1', accepted=True, interface=ref(interface_path),
        identity=expected, caps={k:manifest['caps'][k] for k in EXPECTED_CAPS}, a_material_validation=validation,
        checks=dict(full_request_rows_and_worker_wire_equal=13, six_original_replies_and_ratings_unchanged=True,
                    direct_reference_last_and_separate=True, recent_query_rs_template_decode_unchanged=True,
                    failed_unexecuted_and_retry_receiving_passed=True, no_export_event_not_scored=True,
                    original_execution_checkout_clean=True, no_state_controller_generator_executed=True),
        original_score_counts=dict(Counter(r['rating']['semantic_success'] for r in reused)),
        reused_replies_source=ref(mat/'evaluation/reused6.private.jsonl'),
        plumbing_cases=case_results, real_model_quality_evaluated=False, gpu_authorized=False,
        evaluation_policy_unchanged=ref(mat/'evaluation/POLICY.json'),
        interpretation=['Adjacent pairs do not guarantee complete pairs at arbitrary technical stop; retain all 18 main positions.',
                        '700 seconds is the hard cap; 626.5 seconds is a measured-rate budget estimate, not proof of completion.',
                        'terminal_ns is the last attempt only; use every attempt and session for retry/reload cost.',
                        'first_token_latency_ns is a worker-internal proxy, not client-visible TTFT.',
                        'Once within 24 hours of specific researcher approval; scheduling bound, not a new manifest or current approval.'],
        scopes_excluded=['GPU/model invocation','new plumbing run','new manifest','executor edit','policy edit','watcher'])
    out.mkdir(parents=True)
    dump(out/'ACCEPTANCE.A.json',summary)
    for r in case_results:
        dump(out/('RECEPTION.'+r['case']+'.json'),r)
    print(json.dumps(dict(accepted=True, identity=expected, cases=[dict(case=r['case'], counts=r['physical_counts'],
          main_statuses=r['main_new_statuses'], completed_new_pairs=r['completed_new_pairs']) for r in case_results]),indent=2))


if __name__ == '__main__':
    ap=argparse.ArgumentParser(__doc__)
    ap.add_argument('--interface',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    a=ap.parse_args();main(a.interface,a.out)
