"""Targeted CPU verification of ranked training rows against the ACTUAL generator inputs and delivered evidence
(researcher 12-07 approval condition). Path names are not trusted: for every ranked row we rebuild, from the sealed
traces, the information each candidate could have used (delivered evidence texts, visible transcript, current
message, method text) and require info(chosen) <= info(P) for the training input P. Rejected replies may contain
undelivered or wrong content (that is why they are rejected). Rows failing the check are dropped as pairs (their
chosen may stay as SFT only when it is the row's own generation); edges whose anchor rows fail are dropped.

usage: verify_pairs.py --package <train dir> --finals <final dir>... --out <dir> [--groups-in <groups>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.adaptive_v1 import pairs as PR

TRANSCRIPT = 'Imported earlier part of this conversation'


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def words(s):
    return set(w for w in re.findall(r"[a-z][a-z'\-]{3,}", s.lower()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--package', required=True)
    ap.add_argument('--finals', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    P = Path(a.package)
    rows = jl(P / 'fit.private.jsonl')
    groups = jl(P / 'groups.private.jsonl')
    traces, cands = {}, {}
    for f in a.finals:
        for t in jl(Path(f) / 'traces.private.jsonl'):
            traces[t['logical_id']] = t
        for c in jl(Path(f) / 'candidate_run.private.jsonl'):
            cands[c['logical_id']] = c
    by_task_arm = {(c['task_id'], c['arm']): lid for lid, c in cands.items()}
    current = {c['task_id']: digest(traces[lid]['final_messages'][-1]['content']) for lid, c in cands.items()
               if c['arm'] in ('L0', 'A_context')}
    info = lambda lid: dict(PR.info(traces[lid], current.get(cands[lid]['task_id'])), messages=digest(traces[lid]['final_messages']))
    # evidence texts per hash, for the lexical sampling check on flagged rows
    res, drop, notes = Counter(), {}, []
    ranked = [r for r in rows if r['rejected']]
    for r in ranked:
        o = r['origin']
        t = r['task_id']
        p_arm = o.get('pair_input_arm') or o['arm']
        p_lid = by_task_arm.get((t, p_arm))
        if p_lid is None:
            res['input_trace_missing'] += 1; drop[r['fit_id']] = 'input_trace_missing'; continue
        ip = info(p_lid)
        if digest(r['messages']) != ip['messages']:
            res['messages_differ_from_actual_input'] += 1; drop[r['fit_id']] = 'messages_differ'; continue
        ch = o.get('chosen_from') or dict(logical_id=o['logical_id'], arm=o['arm'], kind='own')
        rj = o['rejected_from']
        c_lid = ch['logical_id']
        if cands[c_lid]['response'] != r['chosen'] or cands[rj['logical_id']]['response'] != r['rejected'][0]:
            res['text_differs_from_candidate'] += 1; drop[r['fit_id']] = 'text_differs'; continue
        ic = info(c_lid)
        kind = 'cross' if ch['kind'] == 'cross' else 'own'
        ok_ev = ic['evidence'] <= ip['evidence']
        ok_tr = ic['transcript'] == ip['transcript']
        ok_cur = ic['current'] == ip['current']
        ok_sk = ic['skill'] in (None, ip['skill'])
        if ok_ev and ok_tr and ok_cur and ok_sk:
            res[f'{kind}_chosen_contained'] += 1
            continue
        why = ','.join(k for k, v in (('evidence', ok_ev), ('transcript', ok_tr), ('current', ok_cur), ('skill', ok_sk)) if not v)
        # lexical sampling: does the chosen reply actually use words only present in the undelivered evidence?
        extra = ic['evidence'] - ip['evidence']
        notes.append(dict(fit_id=r['fit_id'], task_id=t, kind=kind, why=why, undelivered_units=len(extra),
                          chosen_arm=ch['arm'], input_arm=p_arm))
        res[f'{kind}_chosen_NOT_contained:{why}'] += 1
        drop[r['fit_id']] = f'{kind}_chosen_not_contained:{why}'
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    kept_edges, dropped_edges = Counter(), Counter()
    new_groups = []
    for g in groups:
        es = []
        for e in g['contrast_edges']:
            ids = list((e.get('pair_fit_ids') or {}).values())
            if ids and any(i in drop for i in ids):
                e = {k: v for k, v in e.items() if k != 'pair_fit_ids'}
                dropped_edges[e['kind']] += 1
            elif ids:
                kept_edges[e['kind']] += 1
            es.append(e)
        new_groups.append(dict(g, contrast_edges=es))
    rep = dict(protocol='nac-b-pair-verification-v1', package=str(P), ranked_rows=len(ranked), results=dict(res),
               dropped_rows=len(drop), drop_reasons=dict(Counter(drop.values())), edges_kept=dict(kept_edges),
               edges_dropped=dict(dropped_edges), notes=notes)
    (out / 'VERIFY.json').write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    (out / 'drop.private.json').write_text(json.dumps(drop, indent=1))
    (out / 'groups_verified.private.jsonl').write_text(''.join(json.dumps(g, ensure_ascii=False, sort_keys=True) + '\n'
                                                              for g in new_groups))
    print(json.dumps({k: v for k, v in rep.items() if k != 'notes'}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
