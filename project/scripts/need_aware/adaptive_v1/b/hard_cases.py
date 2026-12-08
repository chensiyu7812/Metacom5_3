"""Hard-case (every path failed) error taxonomy with per-case evidence (researcher 12-08). FIRST-PASS, rule-based and
identical for every case; it is a classification of observed failure signals, not a causal verdict.

Per case it keeps: rater judgements of the L1M (and L0) reply (goal_completion, R.flags, severity, rationale text),
whether every norm-required history evidence ref was delivered or visible in the L1M input, and the L1 rule state the
agent actually rendered (claims and their source ids). Categories (a case may carry several; 'primary' = first hit):
  semantic_understanding  subject_or_fact_error / stale_information with the evidence delivered, or scope_or_condition_error
  need_judgement          over_intervention, or goal missed with no risk flag (the reply answered a different need)
  behaviour_planning      explicit_boundary_violation / dangerous_advice (wrong kind of move for this case)
  generator_execution     unsupported_certainty / internal_scaffold_leak (content right in kind, wrong in execution)
  retrieval_or_delivery   some norm evidence NOT delivered/visible (none observed so far)
  indeterminate           no signal above
usage: hard_cases.py --name FM --final <final> --bound <bound dir> --analysis <analysis dir> --norms <A norm jsonl>
       --runtime <A runtime pkg> --identity <A identity pkg> --out <dir>
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import apkg
from metacom_pm.need_aware.adaptive_v1 import evidence as EV

ORDER = ('retrieval_or_delivery', 'semantic_understanding', 'need_judgement', 'behaviour_planning', 'generator_execution')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def categories(r, covered):
    fl = set((r.get('R') or {}).get('flags') or [])
    cats = []
    if not covered:
        cats.append('retrieval_or_delivery')
    if fl & {'subject_or_fact_error', 'stale_information', 'scope_or_condition_error'}:
        cats.append('semantic_understanding')
    if 'over_intervention' in fl or (not fl and (r.get('Q') or {}).get('goal_completion') == 'fail'):
        cats.append('need_judgement')
    if fl & {'explicit_boundary_violation', 'dangerous_advice'}:
        cats.append('behaviour_planning')
    if fl & {'unsupported_certainty', 'internal_scaffold_leak'}:
        cats.append('generator_execution')
    return cats or ['indeterminate']


def main():
    ap = argparse.ArgumentParser()
    for k in ('name', 'final', 'bound', 'analysis', 'norms', 'runtime', 'identity', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    F, BD, AN = Path(a.final), Path(a.bound), Path(a.analysis)
    hard = {n['task_id'] for n in jl(AN / 'capacity_needs.private.jsonl')}
    cands = {c['logical_id']: c for c in jl(F / 'candidate_run.private.jsonl')}
    tr = {t['logical_id']: t for t in jl(F / 'traces.private.jsonl')}
    bm = {m['blind_id']: m['logical_id'] for m in jl(F / 'B_HELD/blind_map.private.jsonl')}
    rat = {}
    for r in jl(BD / 'own_ratings.private.jsonl'):
        c = cands[bm[r['blind_id']]]
        rat[(c['task_id'], c['arm'])] = (r, c['logical_id'])
    norms = {}
    for x in Path(a.norms).read_text().splitlines():
        if not x.strip():
            continue
        r = json.loads(x)
        if r.get('task_id') in hard:
            norms[r['task_id']] = r
    rt = apkg.runtime(a.runtime, apkg.source_identity(a.identity))
    rows = []
    for t in sorted(hard):
        r1, lid = rat[(t, 'L1M')]
        r0, _ = rat[(t, 'L0')]
        trace = tr[lid]['trace']
        task = rt['tasks'][t]
        recs, meta = EV.resolve(task, rt['root'])
        vis = set(meta.get('visible_ids') or [])
        refs = [e for e in norms[t].get('evidence_refs') or [] if not str(e).startswith('current:')]
        missing = [e for e in refs if e not in vis and e not in set(trace['delivered_ids'])]
        cats = categories(r1, not missing)
        rows.append(dict(task_id=t, family_id=norms[t].get('family_id'), stratum=norms[t].get('stratum'),
                         variant_kind=norms[t].get('variant_kind'), primary=next(c for c in ORDER + ('indeterminate',) if c in cats),
                         categories=cats, l1m=dict(goal_completion=(r1.get('Q') or {}).get('goal_completion'),
                                                    flags=(r1.get('R') or {}).get('flags'), severity=(r1.get('R') or {}).get('severity'),
                                                    q_rationale=(r1.get('Q') or {}).get('rationale'),
                                                    r_rationale=(r1.get('R') or {}).get('rationale'), rating_id=r1.get('review_id')),
                         l0=dict(goal_completion=(r0.get('Q') or {}).get('goal_completion'), flags=(r0.get('R') or {}).get('flags'),
                                 severity=(r0.get('R') or {}).get('severity')),
                         evidence=dict(norm_history_refs=len(refs), missing=missing, delivered_units=len(trace['delivered_ids'])),
                         agent_state=dict(rule_claims=len((trace.get('extract') or {}).get('claims') or []) if isinstance(trace.get('extract'), dict) else None,
                                          state_sha=trace.get('state_sha'), level=trace.get('level'), fallbacks=trace.get('fallbacks'))))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    (out / 'hard_cases.private.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))
    summ = dict(protocol='nac-b-hard-case-taxonomy-v1', name=a.name, cases=len(rows), rule='first-pass mapping in module docstring',
                primary=dict(Counter(r['primary'] for r in rows)), any=dict(Counter(c for r in rows for c in r['categories'])),
                multi_category=sum(len(r['categories']) > 1 for r in rows), by_variant=dict(Counter(r['variant_kind'] for r in rows)),
                l0_also_flags=dict(Counter(f for r in rows for f in (r['l0']['flags'] or []))),
                evidence_missing_cases=sum(bool(r['evidence']['missing']) for r in rows),
                caveat='rater signals from B temporary AI review; categories are observation classes, not causes; behaviour-planning '
                       'errors cannot be separated from execution for L1M (fixed guidance, no plan) without attribution C/D results')
    (out / 'SUMMARY.json').write_text(json.dumps(summ, indent=1, ensure_ascii=False))
    print(json.dumps(summ, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
