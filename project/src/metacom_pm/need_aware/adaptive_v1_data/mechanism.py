"""Validate source-bound mechanism annotations; never infer semantic labels.

Plan admissibility is not response preference, observed utility, or execution
authorization. Unknown feasibility stays masked in binary training views.
"""
from collections import Counter

from .artifacts import digest, sha, unique


def validate_pilot(cases, annotations, edges, parents, allocations, protected):
    ci = unique(cases, 'case_id')
    ai = unique(annotations, 'case_id')
    pi = unique(parents, 'fit_id')
    split = {r['family_id']: r for r in allocations}
    protected = set(protected)
    blocked_components = {r.get('source_group', r['family_id']) for r in allocations
                          if r['split'] != 'fit' or r['family_id'] in protected}
    if not ci or set(ci) != set(ai):
        raise ValueError('case/annotation coverage mismatch')
    families = set()
    for key, c in ci.items():
        p = pi[c['parent_fit_id']]
        f = c['family_id']; families.add(f)
        allocation = split[f]
        if (c['split'] != 'fit' or allocation['split'] != 'fit'
                or f in protected or p['origin']['owner_id'] in protected
                or allocation.get('source_group', f) in blocked_components):
            raise ValueError('protected family/component')
        if (p['family_id'] != f or c['parent_row_sha256'] != digest(p)
                or c['parent_input_sha256'] != digest(p['messages'])
                or c['parent_plan_sha256'] != sha(p['chosen'].encode('utf-8'))):
            raise ValueError('parent binding mismatch')
        # The source prefix must be identical, not reconstructed from an answer.
        source = [dict(role=e['role'], content=e['text']) for e in c['evidence']]
        if source != [m for m in p['messages'] if m['role'] != 'system']:
            raise ValueError('visible source prefix differs from admitted parent')
        ev = unique(c['evidence'], 'evidence_id')
        a = ai[key]
        if a['candidate_pool_exhaustive'] is not False:
            raise ValueError('finite candidate pool cannot be declared exhaustive')
        state = unique(a['state'], 'state_id')
        acts = unique(a['candidate_actions'], 'action_id')
        if not acts or not a['required_goals']:
            raise ValueError('missing concrete plan supervision')
        for s in state.values():
            if not set(s['evidence_refs']) <= set(ev):
                raise ValueError('unbound state evidence')
            if s['status'] != 'unknown' and not s['evidence_refs']:
                raise ValueError('asserted state without evidence')
        for act in acts.values():
            if (act['admissibility'] not in {'acceptable', 'unacceptable', 'unresolved'}
                    or not act['plan'].strip() or not act['reason'].strip()
                    or not set(act['depends_on']) <= set(state)
                    or not set(act['evidence_refs']) <= set(ev)):
                raise ValueError('invalid action supervision')
        positive = {k for k, v in acts.items() if v['admissibility'] == 'acceptable'}
        if (not a['acceptable_action_sets'] or any(not s or not set(s) <= positive
                for s in a['acceptable_action_sets'])):
            raise ValueError('unacceptable/unknown action in acceptable set')
        for field, label in [('unacceptable_actions', 'unacceptable'), ('unresolved_actions', 'unresolved')]:
            if set(a[field]) != {k for k, v in acts.items() if v['admissibility'] == label}:
                raise ValueError('action set disagrees with labels')
        for h in a['natural_history_applicability']:
            if (h['evidence_id'] not in ev or h['classification'] not in
                    {'necessary', 'optional', 'irrelevant', 'invalid_for_current_task', 'unknown'}):
                raise ValueError('unbound applicability label')
        for r in a['revision']:
            if not r['evidence_refs'] or not set(r['evidence_refs']) <= set(ev):
                raise ValueError('revision lacks source evidence')
    unique(edges, 'edge_id')
    for e in edges:
        if (e['case_id'] not in ci or e['kind'] != 'controlled_fit_plan_admissibility'
                or e['change_keep'] not in {'change', 'keep'} or e['response_pair'] is not False
                or e['requires_equal_text'] or e['requires_equal_value']
                or e['old_action_acceptable_before'] is not True
                or e['old_action_acceptable_after'] is not (e['change_keep'] == 'keep')):
            raise ValueError('invalid plan edge or forced surface invariance')
        ids = {r['evidence_id'] for r in ci[e['case_id']]['evidence']}
        edit = e['edit']
        if (edit['operation'] not in {'replace', 'append'} or not edit['text']
                or (edit['operation'] == 'replace' and edit['evidence_id'] not in ids)
                or (edit['operation'] == 'append' and edit['evidence_id'] is not None)):
            raise ValueError('unbound controlled edit')
    return dict(cases=len(ci), families=len(families),
                candidates=dict(Counter(v['admissibility'] for a in annotations for v in a['candidate_actions'])),
                history_labels=dict(Counter(h['classification'] for a in annotations for h in a['natural_history_applicability'])),
                revisions=dict(Counter(r['operation'] for a in annotations for r in a['revision'])),
                plan_edges=dict(Counter(e['change_keep'] for e in edges)),
                response_preference_pairs=0, response_change_keep_edges=0,
                independent_humans=0, model_calls=0)


def masked_admissibility(annotations):
    """Unknown is omitted, not made a negative through a softmax denominator."""
    return [dict(case_id=a['case_id'], action_id=r['action_id'],
                 target=int(r['admissibility'] == 'acceptable'))
            for a in annotations for r in a['candidate_actions']
            if r['admissibility'] != 'unresolved']
