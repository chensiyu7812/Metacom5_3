"""P5: what the semantic / skill-gate interface adds to an L1 turn, measured on CPU (ccf673b0).

  python latency_semantic.py --rows <semantic rows dir> --fit-rows <fit_rows.jsonl>... [--gate SKILL_GATE.json] --out <json>

  * host CPU per turn: cached-claim visibility filter + notes rendering + avoid items (+ gate decision);
  * prompt growth: native Qwen3.5 tokens of the notes block (notes_conditioned rows vs their base rows);
  * model calls added at request time: 0 (write-time annotation runs off the request path; its own cost is reported
    per stored record when a GPU stage is approved). TTFT impact of the extra prefill tokens needs a real GPU run.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import _common as X
from metacom_pm.need_aware.adaptive_v1 import applicability as AP
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM
from metacom_pm.need_aware.adaptive_v1 import state as S


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * (len(v) - 1)))] if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rows', required=True)
    ap.add_argument('--fit-rows', nargs='+', required=True)
    ap.add_argument('--gate')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    count, _ = X.counter('native')
    base = {r['fit_id']: r for p in a.fit_rows for r in jl(p)}
    notes = jl(Path(a.rows) / 'notes_conditioned.private.jsonl')
    gate = AP.SkillGate.from_dict(json.loads(Path(a.gate).read_text())) if a.gate else None
    dtok, cpu_us, gate_us, lines = [], [], [], []
    for r in notes:
        b = base[r['origin']['base_fit_id']]
        text = r['messages'][-1]['content'][:len(r['messages'][-1]['content']) - len(b['messages'][-1]['content'])]
        dtok.append(count(r['messages'][-1]['content']) - count(b['messages'][-1]['content']))
        lines.append(text.count('\n- '))
        # replay the host work on synthetic claims of the same size (ids are irrelevant to the cost)
        claims = [dict(claim_id=f'w{i}', subject='user', attribute='situation: x', value='y' * 40, assertion_kind='report',
                       source_ids=[f'u{i}'], report_order=i, scope='topic', validity='active', relations=[])
                  for i in range(max(1, lines[-1]))]
        refs = {f'u{i}': f'H{i + 1}' for i in range(len(claims))}
        t0 = time.perf_counter_ns()
        for _ in range(20):
            vis = SEM.visible_claims(claims, list(refs))
            st = dict(fast=dict(goal='unknown', need=[], constraints=[], gaps=[]), claims=vis)
            S.render_state(st, refs); AP.avoid_items(st)
        cpu_us.append((time.perf_counter_ns() - t0) / 20 / 1e3)
        if gate is not None:
            q = b['messages'][-1]['content'][-400:]
            t0 = time.perf_counter_ns()
            for sid in list(gate.w)[:1]:
                gate.decide(q, sid)
            gate_us.append((time.perf_counter_ns() - t0) / 1e3)
    rep = dict(protocol='nac-b-latency-semantic-v1', notes_rows=len(notes), request_time_model_calls_added=0,
               notes_tokens=dict(p50=pct(dtok, .5), p95=pct(dtok, .95), max=max(dtok) if dtok else None,
                                 mean=round(statistics.mean(dtok), 1) if dtok else None),
               notes_lines=dict(p50=pct(lines, .5), max=max(lines) if lines else None),
               host_cpu_us_per_turn=dict(p50=round(pct(cpu_us, .5), 1) if cpu_us else None,
                                         p95=round(pct(cpu_us, .95), 1) if cpu_us else None),
               gate_cpu_us=dict(p50=round(pct(gate_us, .5), 1) if gate_us else None),
               not_measured='TTFT/total change from the added prefill tokens and the write-time annotation GPU cost '
                            '(needs an approved GPU stage)')
    Path(a.out).write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
