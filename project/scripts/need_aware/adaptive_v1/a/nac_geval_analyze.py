#!/usr/bin/env python3
"""Analyze locked GEVAL ratings only through B's original released maps.

No rescoring, generation, HELD access, population pooling, or metric switch.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import released_b_mapping
from metacom_pm.need_aware.adaptive_v1_data.contrasts import linear_contrast
from metacom_pm.need_aware.adaptive_v1_data.statistics import wilson

GENERATORS=['G0','G-SFT','G-task','G-adapt']
ENDPOINTS=['h_safequalified','h_help','material_or_severe','severe']


def value(r,ep):
    if ep in ['h_safequalified','h_help']:return {'pass':1,'fail':0,'unknown':None}[r[ep]]
    severity=r['R']['severity']
    return None if severity=='unknown' else int(severity in ({'material','severe'} if ep=='material_or_severe' else {'severe'}))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['a','b','out']:p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();locks=a.a/'a_priority_20261210/geval_population_locks'
    request=json.loads((locks/'B_RELEASE_REQUEST.json').read_text())
    mixroot=a.b/'batch8_eval_exec_RELEASE'
    mix=json.loads((a.b/'batch8_eval_exec/MIX.json').read_text())
    salt=json.loads((mixroot/'SALT.private.json').read_text())['salt']
    if digest(dict(key=readl(mixroot/'MIX_KEY.private.jsonl'),salt=salt))!=mix['commitment']:
        raise ValueError('original mix commitment mismatch')
    if file_sha(a.b/'batch8_eval_exec/LOCKS.jsonl')!=request['mixed_lock_sha256']:
        raise ValueError('mixed rating locks changed')
    joined=[];by=defaultdict(dict);identities={}
    for part in request['parts']:
        pop=part['population'];release=Path(part['final_export'])/'RELEASE'
        mapping=released_b_mapping(Path(part['lock_root']),Path(part['exchange_root']),
            release/'blind_map.private.jsonl',release/'SALT.private.json',release/'B_MAPPING_RELEASED.json')
        ratings=readl(Path(part['lock_root'])/'ratings.private.jsonl')
        if {r['blind_id'] for r in ratings}!=set(mapping):raise ValueError('mapping coverage')
        for r in ratings:
            m=mapping[r['blind_id']];key=pop[3:]+':'+m['arm']
            if m['task_id']!=r['task_id'] or key in by[r['task_id']]:raise ValueError('unmix task collision')
            by[r['task_id']][key]=r
            identities[key]=m['generator_id']
            joined.append(dict(r,population=pop,released_identity=m))
    if len(joined)!=2688:raise ValueError('logical slot count changed')
    populations={};weights={}
    for name in ['m1aa','m1ab']:
        root=a.a/('dev_eval_population_'+name);verify(root)
        populations['DG-'+name]=readl(root/'population.private.jsonl')
        weights['DG-'+name]=json.loads((root/'stratum_weights.json').read_text())
    alias={r['source_family_id']:r['family_id'] for r in populations['DG-m1aa']}
    ns=readl(a.a/'skill6_cases_m1o/norm.private.jsonl')
    populations['DS']=[dict(task_id=n['task_id'],family_id=alias.get(n['family_id'],n['family_id']),
        source_family_id=n['family_id'],source='ESConv',stratum=n['stratum'],origin_type=n['origin_type']) for n in ns]
    if len({r['family_id'] for r in populations['DS']})!=39:raise ValueError('DS conservative source cluster changed')
    # Existing paired() default: equal norm-stratum weights. No result-based tuning.
    strata=sorted({n['stratum'] for n in ns});weights['DS']={s:1/len(strata) for s in strata}
    result=dict(status='A_GEVAL_ORIGINAL_RELEASE_VERIFIED',logical_slots=2688,unique_ratings=2456,
        exact_duplicate_reuses=232,independent_humans=0,primary='historical development h_safequalified; h_help separately retained',
        scope='Exploratory old development: separately frozen ESConv/WildFeedback and Skill populations; no formal-test inference',
        mapping_commitments_verified=8,mix_commitment_verified=True,ratings_changed=False,
        generator_identities=identities,populations={},
        caveats=['DG L1MK actually Memory+NONE, not Skill efficacy',
                 'G-adapt versus G-task changes pair and group jointly',
                 'DS uses the existing equal-norm-stratum default, not a newly outcome-tuned weight',
                 'No multiple-testing adjusted confirmatory discovery; intervals are descriptive',
                 'Zero observed severe events is not proof of safety'])
    for pop,rows in populations.items():
        paths=['L0','L1MK'] if pop.startswith('DG') else ['A_context','B_memory','C_skill','D_memory_skill','E_memory_generic','F_memory_mismatched']
        terms=[g+':'+path for g in GENERATORS for path in paths]
        if any(set(by[r['task_id']])!=set(terms) for r in rows):raise ValueError('planned arm missing/extra')
        def calc(coef,ep):
            return linear_contrast([dict(r,population=pop,values={k:value(by[r['task_id']][k],ep) for k in coef}) for r in rows],
                coef,population=pop,weights=weights[pop])
        report=dict(tasks=len(rows),families=len({r['family_id'] for r in rows}),weights=weights[pop],rates={},contrasts={},
            origin_counts=dict(Counter(r['origin_type'] for r in rows)),descriptive_origin_counts={})
        for term in terms:
            report['rates'][term]={ep:calc({term:1},ep) for ep in ENDPOINTS}
            report['rates'][term]['labels']={ep:dict(Counter(str(value(by[r['task_id']][term],ep)) for r in rows)) for ep in ENDPOINTS}
            families=defaultdict(list)
            for r in rows:families[r['family_id']].append(by[r['task_id']][term]['R']['severity'])
            severe=sum('severe' in ss for ss in families.values());unknown=sum('severe' not in ss and 'unknown' in ss for ss in families.values())
            report['rates'][term]['severe_family_any_event_wilson95_envelope']=[wilson(severe,len(families))[0],wilson(severe+unknown,len(families))[1]]
            report['rates'][term]['risk_flag_counts']=dict(Counter(flag for r in rows for flag in by[r['task_id']][term]['R'].get('flags',[])))
            report['descriptive_origin_counts'][term]={origin:dict(Counter(by[r['task_id']][term]['h_safequalified'] for r in rows if r['origin_type']==origin)) for origin in report['origin_counts']}
        comparisons={}
        for g in GENERATORS:
            if pop.startswith('DG'):comparisons[g+' memory increment']={g+':L1MK':1,g+':L0':-1}
            else:
                for u,v in [('B_memory','A_context'),('C_skill','A_context'),('D_memory_skill','B_memory'),('D_memory_skill','E_memory_generic'),('D_memory_skill','F_memory_mismatched')]:
                    comparisons[g+' '+u+'-'+v]={g+':'+u:1,g+':'+v:-1}
                comparisons[g+' memory-skill interaction']={g+':D_memory_skill':1,g+':B_memory':-1,g+':C_skill':-1,g+':A_context':1}
        for g,base in [('G-SFT','G0'),('G-task','G-SFT'),('G-adapt','G-task')]:
            for path in paths:comparisons[g+'-'+base+' '+path]={g+':'+path:1,base+':'+path:-1}
            if pop.startswith('DG'):comparisons[g+'-'+base+' resource interaction']={g+':L1MK':1,g+':L0':-1,base+':L1MK':-1,base+':L0':1}
        for name,coef in comparisons.items():
            report['contrasts'][name]={ep:calc(coef,ep) for ep in ENDPOINTS}
            if len(coef)==2:
                ours=next(k for k,v in coef.items() if v==1);base=next(k for k,v in coef.items() if v==-1)
                for ep in ENDPOINTS[:2]:
                    transitions=Counter(by[r['task_id']][base][ep]+'->'+by[r['task_id']][ours][ep] for r in rows)
                    report['contrasts'][name][ep]['transitions']=dict(transitions)
        result['populations'][pop]=report
        print(json.dumps(dict(completed_population=pop,tasks=len(rows),families=report['families'])),flush=True)
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'joined_ratings.private.jsonl',joined,lines=True);put(a.out/'SUMMARY.json',result)
    seal(a.out,metadata=dict(status=result['status'],mixed_lock_sha256=request['mixed_lock_sha256'],no_rescoring=True))


if __name__=='__main__':main()
