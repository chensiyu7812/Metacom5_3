"""CPU-only overlay on PR80's immutable 48 logical calls; no runtime binding."""
import argparse
import hashlib
import json
from pathlib import Path

ARMS = {'G0-S0N0', 'G0-S0N1', 'G0-S1N0', 'G0-S1N1',
        'G0-THINK', 'G0-PROBE', 'G1-PROBE', 'G1-NORMAL'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def amend(original, out):
    data = original.read_bytes()
    rows = [json.loads(line) for line in data.splitlines()]
    require(len(rows) == len({r['call_id'] for r in rows}) == 48, 'Exactly 48 unique calls required')
    require(len({r['task_id'] for r in rows}) == 6, 'Exactly six tasks required')
    for task in {r['task_id'] for r in rows}:
        task_rows = [r for r in rows if r['task_id'] == task]
        require(len(task_rows) == 8 and {r['arm'] for r in task_rows} == ARMS, 'Wrong task/arm matrix')
    require(all(r['run_status'] == 'NOT_RUN' and not r['execution_authorized'] for r in rows),
            'Only pending, unauthorized logical calls can be amended')
    amended = []
    for r in rows:
        cap = 8192 if r['arm'] == 'G0-THINK' else (2048 if r['arm'].endswith('PROBE') else 1024)
        decode = dict(r['decode'], max_new_tokens=cap)
        require(r['call_id'] == r['task_id'] + '-' + r['arm'], 'Call ID/arm mismatch')
        require(r['decode']['max_new_tokens'] == (2048 if r['arm'].endswith('PROBE') else 1024),
                'Original PR80 cap differs')
        require(decode['do_sample'] is False and decode['num_beams'] == 1, 'Greedy decoding required')
        require(decode['enable_thinking'] == (r['arm'] == 'G0-THINK'), 'Thinking mode differs')
        a = dict(call_id=r['call_id'], task_id=r['task_id'], arm=r['arm'],
                 original_logical_identity_sha256=r['logical_identity_sha256'],
                 messages_sha256=r['messages_sha256'], decode=decode,
                 changed_fields=['decode.max_new_tokens'] if cap != r['decode']['max_new_tokens'] else [],
                 comparison='extra_compute_diagnostic' if r['arm'] == 'G0-THINK' else 'original_diagnostic',
                 run_status='NOT_RUN', execution_authorized=False,
                 runtime_binding='PENDING_B_REBUDGET_CONTEXT_AND_RECEIPT')
        a['amendment_identity_sha256'] = digest(a)
        amended.append(a)
    require(sum(bool(r['changed_fields']) for r in amended) == 6, 'Only six thinking budgets may change')
    require(sum(r['decode']['max_new_tokens'] for r in amended) == 104448, 'Wrong output cap total')
    if out.exists():
        raise ValueError('Never overwrite a versioned amendment')
    out.mkdir(parents=True)
    result = dict(protocol='naa-pr80-budget-amendment-20261205',
                  original_plan_sha256=hashlib.sha256(data).hexdigest(),
                  tasks=6, calls=48, calls_added=0, changed_calls=6,
                  old_output_token_cap_sum=61440, output_token_cap_sum=104448,
                  extra_output_token_cap=43008, probe_cap=2048,
                  thinking_total_new_cap=8192, natural_cap=1024,
                  greedy=True, generation_calls=0, execution_authorized=False,
                  inputs_unchanged=True, fit_and_adapter_untouched=True,
                  context_policy='B must fit input + 8192; no input truncation; no auto GPU approval')
    (out/'CALL48_OVERLAY.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in amended))
    (out/'SUMMARY.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--original', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True); args = ap.parse_args()
    print(json.dumps(amend(args.original, args.out), ensure_ascii=False, indent=2))
