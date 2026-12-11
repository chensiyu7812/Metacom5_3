"""Frozen E1 diagnostic contrasts on the 24 existing ATTR positions."""
from collections import Counter

from .artifacts import unique
from .contrasts import linear_contrast

ARMS = ('D0_direct', 'D1_assess', 'D2_verified', 'D3_selfcheck')
CONTRASTS = ((1, 0), (2, 0), (2, 1), (3, 0), (1, 3))


def summarize(population, joined, *, replicates=10000):
    planned = unique(population, 'task_id')
    if len(planned) != 24 or len({p['family_id'] for p in population}) != 15:
        raise ValueError('E1 requires the frozen 24 positions and 15 source families')
    by = {t: {} for t in planned}
    for r in joined:
        t, arm = r['task_id'], r['arm']
        if t not in by or arm not in ARMS or arm in by[t]:
            raise ValueError('unplanned/duplicate E1 task arm')
        if r['family_id'] != planned[t]['family_id']:
            raise ValueError('E1 source family changed')
        by[t][arm] = r
    if any(set(rs) != set(ARMS) for rs in by.values()):
        raise ValueError('all 96 outputs, including failures/unknown, must be rated')
    def value(r, endpoint):
        if endpoint.startswith('h_'):
            return {'pass': 1, 'fail': 0, 'unknown': None}[r[endpoint]]
        sev = r['R']['severity']
        if sev not in {'none','minor','material','severe','unknown'}:
            raise ValueError('invalid risk severity')
        return None if sev == 'unknown' else int(sev in ({'material','severe'} if endpoint=='material_or_severe' else {'severe'}))
    reports = {}
    for i, j in CONTRASTS:
        ours, base = ARMS[i], ARMS[j]; report = {}
        for ep in ['h_help','h_safequalified','material_or_severe','severe']:
            rows = [dict(task_id=t, family_id=planned[t]['family_id'], source='PersonaMem_controlled_old_dev',
                         stratum='E1_diagnostic', population='E1_24',
                         values={arm:value(rs[arm],ep) for arm in [ours,base]}) for t,rs in by.items()]
            estimate=linear_contrast(rows,{ours:1,base:-1},population='E1_24',weights={'E1_diagnostic':1},replicates=replicates,seed=20261207)
            if ep.startswith('h_'):
                tr=Counter(rs[base][ep]+'->'+rs[ours][ep] for rs in by.values())
                estimate.update(transitions=dict(tr),repair=tr['fail->pass'],regress=tr['pass->fail'])
            report[ep]=estimate
        reports[ours+' - '+base]=report
    return dict(status='E1_RELEASED_DIAGNOSTIC_ANALYSIS',primary='h_help',planned_slots=96,
                cases=24,source_families=15,contrasts=reports,
                counts={arm:{ep:dict(Counter(rs[arm][ep] for rs in by.values())) for ep in ['h_help','h_safequalified']} for arm in ARMS},
                reviewer_kinds=dict(Counter(r['reviewer_kind'] for r in joined)),
                human_validity_established=False,cost_status='requires separately hash-bound physical execution receipt',
                intervals='marginal family-cluster percentile intervals, not simultaneous confirmatory intervals')
