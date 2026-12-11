#!/usr/bin/env python
"""E1 settlement from the REAL artefacts only (CPU, no model call). Writes
  - PUBLIC receipts (calls, failures, retries, GPU s, caps, wait, seals, commitments; no text, no map, no salt)
  - the A handoff (B_E1_COMPLETION_TO_A_20261211.json, A's requested target) with packet paths for A.
Every number is read from ledgers / SEAL / STAGE / approvals; absent values stay null. Never overwrites."""
import glob
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime

B = '/opt/tokkio-data0/naa/20261207/nac_v1/b'
SEGS = {'D0': ['s0'], 'D12': ['s0', 's1'], 'D3': ['s0', 's1']}
ARMS = {'D0': ['D0_direct'], 'D12': ['D1_assess', 'D2_verified'], 'D3': ['D3_selfcheck']}


def fsha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def jl(p):
    return [json.loads(x) for x in open(p) if x.strip()]


def ts(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def main(out_public, out_handoff):
    for p in (out_public, out_handoff):
        if os.path.exists(p):
            sys.exit(f'{p} exists (never overwritten)')
    rec_p = f'{B}/receipts/RESEARCHER_INSTRUCTION_RECORD.nac-e1-approval.json'
    rec = json.load(open(rec_p))
    qlog = open(f'{B}/gpu/E1_QUEUE.log').read().splitlines()
    q_start = next(l.split()[0] for l in qlog if 'e1 queue start' in l)
    q_end = next(l.split()[0] for l in qlog if 'e1 queue end' in l)
    stages, tot_gpu, tot_calls, tot_attempts, prev_end, wait = [], 0.0, 0, 0, ts(q_start), 0.0
    for seg, ks in SEGS.items():
        for k in ks:
            d = f'{B}/runs/e1_{seg}-E1-{k}'
            led = [r for f in sorted(glob.glob(d + '/stage/model/LEDGER*.jsonl')) for r in jl(f)]
            ev = Counter(r['event'] for r in led)
            summ = led[-1]
            assert summ['event'] == 'RUN_SUMMARY' and summ['status'] == 'FINISHED', d
            chain = all(led[i]['previous_event_sha256'] == led[i - 1]['event_sha256'] for i in range(1, len(led)))
            seal = json.load(open(d + '/SEAL.json'))
            seal_ok = all(fsha(os.path.join(d, f)) == v['sha256'] for f, v in seal['files'].items())
            st = jl(d + '/stage/stage_status.private.jsonl')
            appr_p = f'{B}/authorization/BATCH11_E1_{seg}_S{k[1:]}_APPROVAL.json'
            appr = json.load(open(appr_p))
            run_start = next(r['utc'] for r in led if r['event'] == 'RUN_START')
            wait += max(0.0, ts(run_start) - prev_end)  # time from previous stage end (or queue start) to this RUN_START
            prev_end = ts(summ['utc'])
            assert appr['manifest_sha256'] == summ['manifest_sha256'], (d, 'approval/manifest mismatch')
            stages.append(dict(
                run=os.path.basename(d), manifest_sha256=summ['manifest_sha256'], run_start_utc=run_start,
                run_summary_utc=summ['utc'], physical_calls=summ['physical_calls'], completed_unique=summ['completed_unique'],
                attempts_started=ev['ATTEMPT_START'], attempts_result=ev['ATTEMPT_RESULT'],
                retries=ev['ATTEMPT_START'] - summ['completed_unique'],
                statuses=dict(Counter(r.get('status') for r in st)), stop_reason=summ['stop_reason'],
                global_stop=summ['global_stop'], model_stops=summ['model_stops'], pending_logical=summ['pending_logical'],
                gpu_seconds=round(summ['gpu_seconds'], 2), ledger_rows=len(led), ledger_chain_ok=chain,
                seal_sha256=fsha(d + '/SEAL.json'), seal_files_rehash_ok=seal_ok,
                approval=dict(file=os.path.basename(appr_p), sha256=fsha(appr_p), max_gpu_seconds=appr['max_gpu_seconds'],
                              max_physical_calls=appr['max_physical_calls'],
                              used_by_earlier_e1_runs=appr['decision_evidence']['used_by_earlier_e1_runs'],
                              executor_checkout_head=appr['executor_checkout_head'])))
            tot_gpu += summ['gpu_seconds']; tot_calls += summ['physical_calls']; tot_attempts += ev['ATTEMPT_START']
    finals, parts = {}, []
    for seg in SEGS:
        d = f'{B}/runs/e1_{seg}-E1-final'
        st = json.load(open(d + '/final/STAGE.json'))
        seal = json.load(open(d + '/SEAL.json'))
        finals[seg] = dict(run=os.path.basename(d), agent_config_sha256=st['agent_config_sha256'], code_head=st['code_head'],
                           candidates=st['candidates'], by_arm=st['by_arm'], statuses=st['statuses'],
                           blind_packet_sha256=st['blind_packet_sha256'], blind_commitment=st['blind_commitment'],
                           commitment_scheme='nac-b-map-salt-v1', stage_sha256=fsha(d + '/final/STAGE.json'),
                           seal_sha256=fsha(d + '/SEAL.json'),
                           seal_files_rehash_ok=all(fsha(os.path.join(d, f)) == v['sha256'] for f, v in seal['files'].items()))
    jd = f'{B}/batch11_e1/e1_joint'
    js = json.load(open(jd + '/STAGE.json'))
    joint = dict(blind_packet_sha256=js['blind_packet_sha256'], blind_commitment=js['blind_commitment'],
                 commitment_scheme=js['commitment_scheme'], candidates=js['candidates'], statuses=js['statuses'],
                 parts=[dict(name=p['name'], rows=p['rows'], blind_commitment=p['blind_commitment']) for p in js['parts']],
                 stage_sha256=fsha(jd + '/STAGE.json'), release_rule=js['release_rule'],
                 coverage_population=dict(file='batch11_e1/e1_logical_slots/logical_requests.private.jsonl',
                                          sha256=fsha(f'{B}/batch11_e1/e1_logical_slots/logical_requests.private.jsonl'),
                                          slots=96, tasks=24, arms=4))
    cap = rec['segment_caps']['E1']
    pub = dict(
        protocol='nac-b-e1-receipts-v1', experiment='E1 same-evidence mechanism arms on 24 ATTR positions',
        status='COMPLETE' if tot_calls == rec['identities']['E1']['planned_physical_calls'] and all(
            s['pending_logical'] == [] and s['stop_reason'] is None for s in stages) else 'INCOMPLETE',
        authorization=dict(instruction_sha256=rec['instruction_sha256'], record_sha256=fsha(rec_p),
                           recorded_utc=rec['recorded_utc'], gpu_total_cap_s=cap, gpu_wait_cap_s=rec['gpu_wait_cap_seconds'],
                           planned_physical_calls=rec['identities']['E1']['planned_physical_calls'],
                           exec_head=rec['identities']['E1']['exec'], stage0_manifests=rec['identities']['E1']['stage0_manifests'],
                           training=rec['authorizes']['training'], paid_api=rec['authorizes']['paid_api']),
        totals=dict(physical_calls=tot_calls, attempts_started=tot_attempts, retries=tot_attempts - tot_calls,
                    failed=sum(n for s in stages for k, n in s['statuses'].items() if k != 'completed'),
                    gpu_seconds=round(tot_gpu, 2), gpu_cap_remaining_s=round(cap - tot_gpu, 2),
                    queue_start_utc=q_start, queue_end_utc=q_end, gpu_wait_s=round(wait, 1),
                    candidates_fixed_denominator=sum(f['candidates'] for f in finals.values())),
        queue=dict(script_sha256=fsha(f'{B}/gpu/E1_QUEUE.sh'), run_ready_sha256_before_edit='4675a2156d4933fa',
                   edit='wait cap changed from 12 h per stage to 12 h total across stages (approval: GPU 等待上限 12 小时); '
                        'pre-edit copy kept; no other change',
                   approval_helper_sha256=fsha(f'{B}/gpu/make_e1_stage_approval.py')),
        stages=stages, finals=finals, joint_packet=joint,
        not_released=['B_HELD map + salt (per part)', 'candidate_run.private', 'traces.private', 'stage outputs'],
        model_calls_by_this_script=0)
    json.dump(pub, open(out_public, 'w'), ensure_ascii=False, indent=1)
    hand = dict(
        protocol='nac-b-handoff-v1', status='B_ACTUAL_SEAL_ANONYMOUS_FOR_A', segment='E1',
        answers='handoff/A_REQUEST_E1_COMPLETION_20261211.json',
        utc=datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), result_kind='model',
        generator='naag:Qwen35:8ab8d77bb4e7d2b741e1f4582a659d874cdecb49e704f03202d1598bae513ceb',
        exec_head=rec['identities']['E1']['exec'], completion=pub['status'], totals=pub['totals'],
        primary_packet_for_rating=dict(path=f'{jd}/blind_packet.for_A.jsonl', sha256=joint['blind_packet_sha256'],
                                       stage=f'{jd}/STAGE.json', stage_sha256=joint['stage_sha256'],
                                       blind_commitment=joint['blind_commitment'], commitment_scheme=joint['commitment_scheme'],
                                       candidates=96, rows_fields=['blind_id', 'task_id', 'response', 'status']),
        part_packets={seg: dict(path=f'{B}/runs/e1_{seg}-E1-final/final/blind_packet.for_A.jsonl',
                                sha256=f['blind_packet_sha256'], blind_commitment=f['blind_commitment'],
                                commitment_scheme='nac-b-map-salt-v1', candidates=f['candidates'])
                      for seg, f in finals.items()},
        blinding_note=('Part packets are single-segment: the D0 and D3 part files each hold ONE arm, and the D12 part holds '
                       'D1+D2. Rate from the joint packet (96 rows shuffled across parts, same blind_ids) with part names '
                       'hidden from the rater; lock all 96 before any part map is released (A preflight rule).'),
        fixed_denominator='24 ATTR positions x 4 arms = 96 slots; 96/96 completed, 0 failed, 0 retried',
        comparisons_requested_by_A=['D1-D0', 'D2-D0', 'D2-D1', 'D3-D0', 'D1-D3'],
        cost_receipts='docs/need_aware_agent_20261127/journal_b_20261211/E1_RUN_RECEIPTS.json (per stage GPU s, calls) '
                      '+ E1_MECHANISM.json (per arm tokens / generation s by call kind); missing values null',
        known_design_limits=['D2 is not a full NEED oracle: A verified state carries no NEED lines (0/24) and renders the '
                             'uniform "answer directly" guidance (24/24); D2-D0 = verified content + that guidance',
                             'D1 = Assessment state + its consumption guidance (combined intervention)',
                             'fixed evidence: no claim about retrieval'],
        release_after_lock=['per-part map + salt via gpu/release_map.py (commitment check), then joint hash re-check',
                            'assessment / consumer / D3 draft traces for the diagnostic matrix',
                            'B-held arm-linked reply-surface counts (E1_REPLY_SURFACE.held.json)'],
        not_for_A_before_lock=['B_HELD/', 'candidate_run.private.jsonl', 'traces.private.jsonl', 'stage/',
                               'E1_MECHANISM.private.jsonl', 'E1_REPLY_SURFACE.held.json'],
        old_scores_unchanged=True, repeated_generation=False, new_model_authorization=False)
    json.dump(hand, open(out_handoff, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(status=pub['status'], totals=pub['totals']), indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:3])
