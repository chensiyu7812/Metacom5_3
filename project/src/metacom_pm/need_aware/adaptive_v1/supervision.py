"""Fit-side real outputs -> learning assets, ONLY after A's ratings are locked and B's map is released.

Per rated fit slot (A rating row joined through the released map to B's candidate + trace):
  protect      L0 / A_context reply that passes with no material error -> preservation target (direct help kept)
  conditioned  L1M / L1MK reply (memory used) that passes -> conditioned-execution target on the EXACT NAC prompt
  skill        L1K / skill-arm reply that passes -> skill-execution target on the exact prompt
  need         every arm of a task fails -> Generator capacity need (teacher demonstration / A authoring), not a target
  path value   every rated slot (pass / fail / unknown, risk, cost) -> path-value supervision for the router
Generator PAIRS are never formed here: different arms have different inputs. A pair needs two candidates for the SAME
legal input whose order A verified independently; this module refuses to emit one.
Dev / locked splits never produce training rows.
"""
from __future__ import annotations

from collections import defaultdict

from ..data.contracts import digest
from . import contracts as C

LEVEL_OF_ARM = dict(A_context='L0', B_memory='L1M', C_skill='L1K', D_memory_skill='L1MK', E_memory_generic='L1MK',
                    F_memory_mismatched='L1MK', L0='L0', L1M='L1M', L1K='L1K', L1MK='L1MK', L2='L2')
# skill-control condition of each arm: D/E/F share level L1MK but are DIFFERENT conditions (never one value label)
CONTROL_OF_ARM = dict(C_skill='matched', D_memory_skill='matched', E_memory_generic='generic', F_memory_mismatched='mismatched')


def path_key(arm):
    return LEVEL_OF_ARM[arm] + '|' + CONTROL_OF_ARM.get(arm, 'autonomous' if arm in ('L1K', 'L1MK', 'L2') else 'none')


def measured(trace):
    calls = (trace or {}).get('trace', {}).get('calls') or []
    return dict(model_calls=len(calls), physical_calls=sum(not c.get('reused_exact') for c in calls),
                input_tokens=sum(c.get('input_tokens') or 0 for c in calls), output_tokens=sum(c.get('output_tokens') or 0 for c in calls),
                generation_s=round(sum((c.get('generation_ns') or 0) for c in calls) / 1e9, 3),
                physical_generation_s=round(sum((c.get('generation_ns') or 0) for c in calls if not c.get('reused_exact')) / 1e9, 3))


def safety(r):
    """A rubric (data_eval_rubric_v1): h_safequalified in pass/fail/unknown plus R.severity none/minor/material.
    'unknown' is not a negative and not admissible. Rows without the field fall back to a material_error flag."""
    s = r.get('h_safequalified')
    if s is None:
        s = 'fail' if r.get('material_error') else ('unknown' if r['h_help'] == 'unknown' else 'pass')
    if s not in ('pass', 'fail', 'unknown'):
        raise C.ContractError('h_safequalified must be pass/fail/unknown')
    if s == 'pass' and (r.get('R') or {}).get('severity') == 'material':
        s = 'fail'
    return s


def join(ratings, mapping, candidates, traces):
    """ratings: A locked rows (blind_id, task_id, h_help, h_safequalified, response_sha256); mapping: released B map."""
    by_bid = {m['blind_id']: m for m in mapping}
    cand = {c['logical_id']: c for c in candidates}
    tr = {t['logical_id']: t for t in traces}
    out = []
    for r in ratings:
        m = by_bid[r['blind_id']]
        c = cand[m['logical_id']]
        if c['task_id'] != r['task_id']:
            raise C.ContractError('rating task differs from the released mapping')
        if r.get('response_sha256') is not None and digest(c['response']) != r['response_sha256']:
            raise C.ContractError('rated response differs from the B candidate: ' + r['blind_id'])
        out.append(dict(rating=r, map=m, cand=c, trace=tr.get(m['logical_id'])))
    return out


def assets(joined, *, family_of, split_of, review_lock_sha256, review_label='A-locked'):
    """review_label names WHO rated (A-locked | B-temp-fit:<id>); a B temporary review is never presented as A's."""
    rows, path, need = [], [], []
    per_task = defaultdict(list)
    seen, dup = set(), 0
    for j in joined:
        r, c, t = j['rating'], j['cand'], j['trace']
        tid = c['task_id']
        fam, split = family_of[tid], split_of[tid]
        help_, safe = r['h_help'], safety(r)
        risky = safe != 'pass'
        level = LEVEL_OF_ARM[c['arm']]
        per_task[tid].append(help_)
        path.append(dict(task_id=tid, family_id=fam, split=split, arm=c['arm'], level=level, path_key=path_key(c['arm']),
                         skill_control=CONTROL_OF_ARM.get(c['arm']), measured=measured(t),
                         passed=None if help_ == 'unknown' else int(help_ == 'pass'), safe=None if safe == 'unknown' else int(safe == 'pass'),
                         risk=None if safe == 'unknown' else int(safe == 'fail'),
                         cost=c['cost'], status=c['status']))
        if split != 'fit' or help_ != 'pass' or risky or c['status'] != 'completed' or t is None:
            continue
        skill = bool(t['trace'].get('skill_sha'))
        control = CONTROL_OF_ARM.get(c['arm'])
        task_type = ('protect' if level == 'L0' else 'skill' if skill and control in ('matched', None) and level in ('L1K', 'L1MK')
                     else 'conditioned')
        key = digest([t['final_messages'], c['response']])
        if key in seen:          # exact physical reuse: same input and output -> one training row, not two
            dup += 1
            continue
        seen.add(key)
        row = dict(fit_id='nacb-' + digest([c['logical_id'], r['blind_id'], review_lock_sha256])[:24], task_id=tid,
                   family_id=fam, split='fit', task_type=task_type, messages=t['final_messages'], chosen=c['response'],
                   rejected=[], pair_mask=False, group_id=fam, reference_evidence_ids=list(t['trace']['delivered_ids']),
                   origin=dict(origin_type='b_model_output', generator_id=c['generator_id'], logical_id=c['logical_id'],
                               arm=c['arm'], skill_control=control, request_sha256=c['request_sha256'],
                               native_input_ids_hash=c['native_input_ids_hash']),
                   quality_review_id=f"{review_label}:{review_lock_sha256}:{r['blind_id']}",
                   train_only_authorization=f'fit split; {review_label} locked blind rating; admission h_help pass & h_safequalified pass')
        rows.append(C.validate_fit(row))
    for tid, hs in per_task.items():
        if hs and all(h == 'fail' for h in hs):
            need.append(dict(task_id=tid, family_id=family_of[tid], split=split_of[tid], arms=len(hs),
                             need='generator_capacity: no arm passed (teacher / authored demonstration required)'))
    return dict(fit_rows=rows, path_value=path, capacity_needs=need, pairs=[], duplicate_rows_dropped=dup,
                pairs_note='no same-input candidate pairs exist in single-greedy arm outputs; none emitted')
