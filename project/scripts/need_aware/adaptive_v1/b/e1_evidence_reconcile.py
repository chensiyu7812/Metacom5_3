#!/usr/bin/env python
"""E1 delivered-evidence reconciliation (CPU, no model call). Same evidence LABELS are not enough: per ATTR position,
compare across the four arms the ordered delivered ids, delivered content hashes, evidence sha, level, withheld set,
and the hash of the RENDERED records block (content + speaker roles + order + cutoff as the model saw it), the
current-request text and the system prompt; also the D1 assess prompt's records block and ATTR B_legal_evidence.
Public output: counts only. usage: e1_evidence_reconcile.py --runs RUNS --attr-final DIR --d12-stage0 DIR --out OUT"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

ARMS = ('D0_direct', 'D1_assess', 'D2_verified', 'D3_selfcheck')
REC = 'Records from earlier in your conversation history'
ENDS = ('\n\nBefore answering', '\n\nCurrent request from the user', '\n\nNotes for this request',
        '\n\nCurrent request (label NOW)')  # the last one ends the records block in the a1 assess prompt


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def h(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def records_block(text):
    i = text.find(REC)
    if i < 0:
        return None
    j = min([k for k in (text.find(e, i) for e in ENDS) if k > 0] or [len(text)])
    return text[i:j].strip()


def request_part(text):
    i = text.find('Current request from the user')
    return text[i:].strip() if i >= 0 else None


def views(trace_row):
    tr = trace_row['trace']
    fm = trace_row.get('final_messages') or []
    user = '\n'.join(m['content'] for m in fm if m['role'] == 'user')
    system = '\n'.join(m['content'] for m in fm if m['role'] == 'system')
    return dict(ids=tuple(tr.get('delivered_ids') or ()), hashes=tuple(tr.get('delivered_hashes') or ()),
                evidence_sha=tr.get('evidence_sha'), level=tr.get('level'), withheld=tuple(tr.get('withheld_revoked') or ()),
                skill=tr.get('skill_sha'), expansion=h(tr.get('expansion')), records=h(records_block(user)),
                request=h(request_part(user)), system=h(system), has_records=records_block(user) is not None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', required=True); ap.add_argument('--attr-final', required=True)
    ap.add_argument('--d12-stage0', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if Path(a.out).exists():
        raise SystemExit('exists (never overwritten)')
    T = {}
    for seg in ('D0', 'D12', 'D3'):
        for t in jl(Path(a.runs) / f'e1_{seg}-E1-final/final/traces.private.jsonl'):
            T[(t['arm'], t['task_id'])] = t
    attr = {t['task_id']: t for t in jl(Path(a.attr_final) / 'traces.private.jsonl') if t['arm'] == 'B_legal_evidence'}
    assess = {}
    for r in jl(Path(a.d12_stage0) / 'requests.private.jsonl'):
        if r['arm'].startswith('D1_assess'):
            assess[r['task_id']] = records_block('\n'.join(m['content'] for m in r['messages'] if m['role'] == 'user'))
    tasks = sorted({t for _, t in T})
    keys = ('ids', 'hashes', 'evidence_sha', 'level', 'withheld', 'skill', 'expansion', 'records', 'request', 'system')
    same = Counter(); diff_examples = {}
    for t in tasks:
        v = {arm: views(T[(arm, t)]) for arm in ARMS}
        # D3 final_messages are the REVISE turn; its first (draft) request equals D0's (input_ids sha) -> compare D3 trace fields
        for k in keys:
            vals = {arm: v[arm][k] for arm in ARMS if not (arm == 'D3_selfcheck' and k in ('records', 'request', 'system'))}
            ok = len(set(vals.values())) == 1
            same[f'all_arms_{k}'] += ok
            if not ok:
                diff_examples.setdefault(k, Counter())[tuple(sorted(a for a in vals if vals[a] != vals['D0_direct']))] += 1
        same['records_block_present_all'] += all(v[arm]['has_records'] for arm in ('D0_direct', 'D1_assess', 'D2_verified'))
        same['d1_assess_prompt_records_eq_d0_final'] += h(assess.get(t)) == v['D0_direct']['records']
        b = attr.get(t)
        if b:
            bv = views(b)
            same['attr_B_ids_eq_d0'] += bv['ids'] == v['D0_direct']['ids']
            same['attr_B_hashes_eq_d0'] += bv['hashes'] == v['D0_direct']['hashes']
            same['attr_B_records_eq_d0'] += bv['records'] == v['D0_direct']['records']
    out = dict(protocol='nac-b-e1-evidence-reconcile-v1', positions=len(tasks), model_calls=0, counts=dict(same),
               differing_fields={k: {','.join(x) or '-': n for x, n in c.items()} for k, c in diff_examples.items()},
               note=('records = hash of the rendered "Records from earlier..." block in the final user message (content, '
                     'speaker roles, order, cutoff as seen by the model); D3 is compared on trace fields, its draft request '
                     'equals D0 by input_ids sha (E1_MECHANISM); ATTR B ran a plan pipeline, compared on delivery only'))
    Path(a.out).write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
