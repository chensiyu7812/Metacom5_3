"""Opportunity analysis on real candidates (researcher 12-07 s5): where is the headroom -- Generator quality, semantic
understanding, skill matching or the policy?

Input: A's LOCKED blind ratings joined with B's released map (rows: task_id, family_id, arm, help in
{pass, fail, unknown}, material_error in {True, False, None}). Unknown is kept in the denominator as not-confirmed
pass and reported separately; nothing is imputed. Families are the cluster unit (each family weighs 1).

  repair      enhanced passes where the baseline failed            regress   baseline passes where enhanced failed
  oracle      best of the candidate set passes (post-hoc upper bound, not a deployable policy)
  capture     of the tasks where some enhanced arm repairs a baseline failure, the share the policy's choice passes
  harmful     the policy chose an enhanced arm that fails although the baseline passed
Path comparisons (different inputs) give path-value supervision; Generator pair learning needs a same-input pair and is
never derived from this table.
"""
from __future__ import annotations

from collections import defaultdict

PASS, FAIL, UNKNOWN = 'pass', 'fail', 'unknown'


def by_task(rows):
    out = defaultdict(dict)
    fam = {}
    for r in rows:
        if r['help'] not in (PASS, FAIL, UNKNOWN):
            raise ValueError('help must be pass/fail/unknown')
        if r['arm'] in out[r['task_id']]:
            raise ValueError('duplicate task/arm rating')
        out[r['task_id']][r['arm']] = r
        fam[r['task_id']] = r['family_id']
    return out, fam


def _fam_mean(values_by_task, fam):
    per = defaultdict(list)
    for t, v in values_by_task.items():
        per[fam[t]].append(v)
    return sum(sum(v) / len(v) for v in per.values()) / len(per) if per else None


def paired(rows, base, enh):
    tasks, fam = by_task(rows)
    c = defaultdict(int)
    rep, reg = {}, {}
    for t, a in tasks.items():
        if base not in a or enh not in a:
            continue
        b, e = a[base]['help'], a[enh]['help']
        c[f'{b}->{e}'] += 1
        rep[t] = float(b == FAIL and e == PASS)
        reg[t] = float(b == PASS and e == FAIL)
    n = len(rep)
    return dict(base=base, enhanced=enh, tasks=n, families=len({fam[t] for t in rep}), transitions=dict(c),
                repair_rate=sum(rep.values()) / n if n else None, regress_rate=sum(reg.values()) / n if n else None,
                repair_family_mean=_fam_mean(rep, fam), regress_family_mean=_fam_mean(reg, fam),
                net_family_mean=(_fam_mean(rep, fam) - _fam_mean(reg, fam)) if n else None)


def oracle(rows, arms):
    tasks, fam = by_task(rows)
    fixed = {a: {} for a in arms}
    best = {}
    for t, a in tasks.items():
        if not all(x in a for x in arms):
            continue
        for x in arms:
            fixed[x][t] = float(a[x]['help'] == PASS)
        best[t] = float(any(a[x]['help'] == PASS for x in arms))
    fm = {x: _fam_mean(v, fam) for x, v in fixed.items()}
    top = max(fm.items(), key=lambda kv: kv[1] if kv[1] is not None else -1)
    ob = _fam_mean(best, fam)
    return dict(arms=list(arms), tasks=len(best), fixed_family_mean=fm, best_fixed=top[0], oracle_family_mean=ob,
                headroom_over_best_fixed=(ob - top[1]) if best else None,
                all_fail_share=_fam_mean({t: float(not v) for t, v in best.items()}, fam))


def capture(rows, choice, base):
    """choice: task_id -> arm chosen by a policy (pre-route). Opportunity tasks = some arm passes where base fails."""
    tasks, fam = by_task(rows)
    cap, harm = {}, {}
    for t, a in tasks.items():
        if t not in choice or base not in a or choice[t] not in a:
            continue
        ch = a[choice[t]]
        if a[base]['help'] != PASS and any(v['help'] == PASS for k, v in a.items() if k != base):
            cap[t] = float(ch['help'] == PASS)
        if choice[t] != base:
            harm[t] = float(a[base]['help'] == PASS and ch['help'] == FAIL)
    return dict(opportunity_tasks=len(cap), capture_family_mean=_fam_mean(cap, fam),
                enhanced_choices=len(harm), harmful_adoption_family_mean=_fam_mean(harm, fam))


def diagnose(skill, memory=None):
    """Plain reading of where the headroom is (descriptive; thresholds are not significance tests)."""
    out = []
    if skill:
        o = skill['oracle']
        if o['all_fail_share'] is not None and o['all_fail_share'] >= .3:
            out.append('generator_capacity: >=30% of families have no passing candidate in any arm')
        de = skill['pairs'].get('D_memory_skill_vs_E_memory_generic')
        if de and de['net_family_mean'] is not None and abs(de['net_family_mean']) < .05:
            out.append('skill_matching: matched vs generic method differ by <5pp (net family mean)')
        if o['headroom_over_best_fixed'] is not None and o['headroom_over_best_fixed'] >= .1:
            out.append('policy: post-hoc best-of-arms exceeds the best fixed arm by >=10pp')
    if memory:
        p = memory['pairs'].get('L1M_vs_L0')
        if p and p['regress_family_mean'] is not None and p['regress_family_mean'] >= p['repair_family_mean']:
            out.append('memory_applicability: L1M regresses at least as often as it repairs')
    return out
