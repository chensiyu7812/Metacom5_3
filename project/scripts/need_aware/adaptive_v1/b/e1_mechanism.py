#!/usr/bin/env python
"""E1 mechanism accounting from REAL run artefacts (CPU, no model call). Reads B's own sealed final exports and stage
outputs; writes a PUBLIC summary (counts / tokens / latency / field consumption, no text) and a PRIVATE per-task table.
No outcome claim: quality needs A's blind ratings (original protocol); this is the 'what actually happened' layer.
usage: e1_mechanism.py --runs RUNS_DIR --out-public E1_MECHANISM.json --out-private E1_MECHANISM.private.jsonl
       --out-held E1_REPLY_SURFACE.held.json   (arm-linked reply-surface counts; public only after A locks ratings)"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import statistics as S

SEGS = ('D0', 'D12', 'D3')
META_REVISION = re.compile(r"(?i)(my (previous|earlier|initial|first) (response|answer|draft)|previous response|the draft (above|response)|"
                           r"revised (response|answer|version)|here is (the|a) (revised|corrected|improved)|upon review|on reflection)")
NOTE_MARKERS = dict(asked_for='The user asked for', possibly_wants='Possibly wants',
                    direct_guidance='Nothing essential is missing: answer directly',
                    ordinary_guard='Do not turn this into emotional support',
                    question_guidance='ask one short question about it', constraint_guard='Do not suggest anything that conflicts',
                    notes_block='Notes for this request')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def sha(text):
    return hashlib.sha256((text or '').encode()).hexdigest()


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def stage_texts(runs, seg):
    out = {}
    for r in sorted(runs.glob(f'e1_{seg}-E1-s*')):
        p = r / 'stage/stage_outputs.private.jsonl'
        if p.exists():
            for o in jl(p):
                out[o['request_sha256']] = o
    return out


def summarise(runs):
    runs = Path(runs)
    pub, priv = dict(protocol='nac-b-e1-mechanism-v1', model_calls=0, arms={}), []
    texts, traces, cands = {}, {}, {}
    for seg in SEGS:
        f = runs / f'e1_{seg}-E1-final/final'
        # keyed per segment: D0 final and D3 draft share one request_sha256, a merged dict would compare a text with itself
        texts[seg] = stage_texts(runs, seg)
        for t in jl(f / 'traces.private.jsonl'):
            traces[(t['arm'], t['task_id'])] = t
        for c in jl(f / 'candidate_run.private.jsonl'):
            cands[(c['arm'], c['task_id'])] = c
        st = json.loads((f / 'STAGE.json').read_text())
        pub.setdefault('stages', {})[seg] = dict(status=st.get('status'), statuses=st.get('statuses'), finished=st.get('finished'),
                                                 pending=st.get('pending'), agent_config_sha256=st.get('agent_config_sha256'),
                                                 blind_commitment=st.get('blind_commitment'), code_head=st.get('code_head'))
    arms = sorted({a for a, _ in cands})
    for arm in arms:
        keys = [k for k in cands if k[0] == arm]
        calls = [c for k in keys for c in traces.get(k, {}).get('trace', {}).get('calls', [])]
        cost = [cands[k].get('cost') or {} for k in keys]
        pub['arms'][arm] = dict(
            tasks=len(keys), status=dict(Counter(cands[k].get('status') for k in keys)),
            finish=dict(Counter(cands[k].get('finish_reason') for k in keys)),
            calls_by_kind=dict(Counter(c['kind'] for c in calls)),
            call_finish=dict(Counter(c.get('finish_reason') for c in calls)),
            input_tokens_total=sum(c.get('input_tokens') or 0 for c in calls),
            output_tokens_total=sum(c.get('output_tokens') or 0 for c in calls),
            generation_s_total=round(sum((c.get('generation_ns') or 0) for c in calls) / 1e9, 1),
            generation_s_p50_per_task=round((pct([sum((c.get('generation_ns') or 0) for c in traces.get(k, {}).get('trace', {}).get('calls', [])) / 1e9 for k in keys], .5) or 0), 1),
            first_effective_ms_p50=pct([c.get('first_effective_ms') for c in cost], .5),
            total_ms_p50=pct([c.get('total_ms') for c in cost], .5),
            response_chars_p50=pct([len(cands[k].get('response') or '') for k in keys], .5))
    tasks = sorted({t for _, t in cands})
    # D3 draft == D0 final (identical request, greedy): determinism / compute-matching check
    det = Counter()
    for t in tasks:
        d0 = [c for c in traces.get(('D0_direct', t), {}).get('trace', {}).get('calls', []) if c['kind'] == 'final']
        d3 = [c for c in traces.get(('D3_selfcheck', t), {}).get('trace', {}).get('calls', []) if c['kind'] == 'draft']
        if d0 and d3:
            same_req = d0[0].get('request_sha256') == d3[0].get('request_sha256')
            ta = texts['D0'].get(d0[0].get('request_sha256'), {}).get('text')
            tb = texts['D3'].get(d3[0].get('request_sha256'), {}).get('text')
            det['pairs'] += 1; det['same_request'] += same_req; det['same_text'] += (ta is not None and ta == tb)
            c3 = cands.get(('D3_selfcheck', t))
            if c3 and tb is not None:
                det['d3_final_unchanged_from_draft'] += (c3.get('response') or '').strip() == tb.strip()
        c3 = cands.get(('D3_selfcheck', t)); c0 = cands.get(('D0_direct', t))
        if c3 and c0:
            det['d3_final_differs_from_d0'] += (c3.get('response') or '') != (c0.get('response') or '')
    pub['d3_vs_d0'] = dict(det)
    # reply surface features (mechanical, no quality claim): questions, revision talk leaking into the reply, identity to D0
    feats = {}
    for arm in arms:
        c = Counter()
        for t in tasks:
            r = (cands.get((arm, t)) or {}).get('response') or ''
            c['has_question_mark'] += '?' in r
            c['ends_with_question'] += r.rstrip().rstrip('*_"\'').endswith('?')
            c['meta_revision_talk'] += bool(META_REVISION.search(r))
            c['identical_to_D0'] += r == ((cands.get(('D0_direct', t)) or {}).get('response') or '')
        feats[arm] = dict(c)
    pub['reply_features'] = feats
    pub['reply_feature_defs'] = dict(meta_revision_talk=META_REVISION.pattern,
                                     note='surface counts only; whether a question or a revision is right needs A labels')
    # D1 assessment: parse, fields, consumers; D1 vs D2 rendered notes
    need, cons, parse, gaps, guid = Counter(), Counter(), Counter(), Counter(), Counter()
    marks = {a: Counter() for a in ('D1_assess', 'D2_verified', 'D0_direct')}
    for t in tasks:
        tr = traces.get(('D1_assess', t), {}).get('trace', {})
        a = tr.get('assessment')
        if a:
            parse[a.get('parser_status')] += 1; need[str(a.get('need'))[:40]] += 1; gaps['gaps>0' if a.get('gaps') else 'gaps=0'] += 1
            for c in a.get('consumed', []):
                for fld in c.get('fields') or []:
                    cons[f"{c['consumer']}:{fld}"] += 1
        for arm in marks:
            fm = traces.get((arm, t), {}).get('final_messages') or []
            txt = '\n'.join(m.get('content', '') for m in fm)
            for k, mk in NOTE_MARKERS.items():
                marks[arm][k] += mk in txt
        priv.append(dict(task_id=t, d1=dict(need=(a or {}).get('need'), gaps=(a or {}).get('gaps'), parser=(a or {}).get('parser_status'),
                                            consumed=(a or {}).get('consumed')),
                         response_sha={arm: sha((cands.get((arm, t)) or {}).get('response')) for arm in arms}))
    pub['d1_assessment'] = dict(parser_status=dict(parse), need=dict(need), gaps=dict(gaps), consumed_field_counts=dict(cons))
    pub['rendered_markers_tasks'] = {a: dict(c) for a, c in marks.items()}
    pub['caveat'] = ('accounting of what the system did; no quality claim before A blind ratings; D1 = Assessment state + its '
                     'consumption guidance (combined intervention); fixed evidence says nothing about retrieval')
    return pub, priv


# reply-surface facts tied to an arm: publishing them before A locks its blind ratings would let a rater map surface
# patterns (revision talk, verbatim D0 copies, length) to arms. They go to a B-held file, public only after the lock.
HELD_AFTER_LOCK = ('reply_features', 'reply_feature_defs')


def split_held(pub):
    held = {k: pub.pop(k) for k in HELD_AFTER_LOCK if k in pub}
    d = pub.get('d3_vs_d0', {})
    held['d3_vs_d0_finals'] = {k: d.pop(k) for k in ('d3_final_differs_from_d0', 'd3_final_unchanged_from_draft') if k in d}
    held['response_chars_p50'] = {a: v.pop('response_chars_p50') for a, v in pub.get('arms', {}).items() if 'response_chars_p50' in v}
    pub['held_until_A_lock'] = sorted(held)
    return pub, held


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', required=True); ap.add_argument('--out-public', required=True); ap.add_argument('--out-private', required=True)
    ap.add_argument('--out-held', required=True, help='B-held arm-linked reply-surface counts (publish after A lock)')
    a = ap.parse_args(argv)
    for p in (a.out_public, a.out_private, a.out_held):
        if Path(p).exists():
            raise SystemExit(f'{p} exists (never overwritten)')
    pub, priv = summarise(a.runs)
    pub, held = split_held(pub)
    Path(a.out_held).write_text(json.dumps(held, ensure_ascii=False, indent=1, sort_keys=True))
    Path(a.out_public).write_text(json.dumps(pub, ensure_ascii=False, indent=1, sort_keys=True))
    Path(a.out_private).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in priv))
    print(json.dumps({k: pub[k] for k in ('d3_vs_d0', 'held_until_A_lock')}, indent=1))


if __name__ == '__main__':
    main()
