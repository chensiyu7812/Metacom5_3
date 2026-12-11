#!/usr/bin/env python3
"""Join already legally released ATTR evidence; preserve every old rating.

This consumes the sealed historical analysis and anonymous packet, not B-held
maps. New qualitative notes never replace the frozen endpoints.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify, unique
from metacom_pm.need_aware.adaptive_v1_data.contrasts import linear_contrast


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['cases','analysis','exchange','notes','out']:
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    for root in [a.cases,a.analysis,a.exchange]: verify(root)
    norms=unique(readl(a.cases/'norm.private.jsonl'),'task_id')
    runtime=unique(readl(a.cases/'runtime.private.jsonl'),'task_id')
    hosts=readl(a.cases/'attribution_cases.host.private.jsonl')
    ratings=readl(a.analysis/'joined_ratings.private.jsonl')
    replies=unique(readl(a.exchange/'anonymous.private.jsonl'),'blind_id')
    notes=unique(readl(a.notes),'case_id'); matrix=[]
    by={k:{} for k in norms}
    for r in ratings:
        arm=r['released_identity']['arm']; t=r['task_id']; b=r['blind_id']
        if arm in by[t] or replies[b]['task_id']!=t or digest(replies[b]['response'])!=replies[b]['response_sha256']:
            raise ValueError('rating/output identity mismatch')
        by[t][arm]=dict(rating=r,response=replies[b]['response'])
    arms=['A_autonomous_nac','B_legal_evidence','C_verified_state','D_verified_plan','E_strong_G']
    if len(hosts)!=24 or len({x['family_id'] for x in hosts})!=15 or len(ratings)!=120:
        raise ValueError('wrong historical population')
    for i,h in enumerate(hosts,1):
        t=h['task_id']; key=f'AM{i:02}'
        if set(by[t])!=set(arms):raise ValueError('missing arm')
        payload={}
        for k,v in h['payload_refs'].items():
            obj=json.loads((a.cases/v).read_text())
            if file_sha(a.cases/v)!=h['payload_sha256'][k]:raise ValueError('payload hash mismatch')
            payload[k]=obj
        matrix.append(dict(case_id=key,task_id=t,family_id=h['family_id'],legal_observation=runtime[t],
            source_norm=norms[t],supplied_interventions=payload,arms=by[t],qualitative_note=notes[key]))
    result=dict(status='HISTORICAL_ATTR_RECOMPUTED_NOT_E1',cases=24,families=15,ratings=120,
                independent_humans=0,old_primary='h_safequalified',contrasts={},
                mechanism_tags=dict(Counter(n['mechanism_tag'] for n in notes.values())),
                frozen_ratings_sha256=file_sha(a.analysis/'joined_ratings.private.jsonl'))
    old=json.loads((a.analysis/'SUMMARY.json').read_text())
    for ours,base in zip(arms[1:],arms[:-1]):
        name=ours+' - '+base; report={}
        for endpoint in ['h_help','h_safequalified','material_or_severe','severe']:
            def val(r):
                if endpoint.startswith('h_'):return {'pass':1,'fail':0,'unknown':None}[r[endpoint]]
                severity=r['R']['severity']
                return None if severity=='unknown' else int(severity in ({'material','severe'} if endpoint=='material_or_severe' else {'severe'}))
            rows=[dict(task_id=t,family_id=norms[t]['family_id'],source='PersonaMem_controlled_old_dev',
                       stratum='attribution_diagnostic',population='ATTR24',
                       values={arm:val(rs[arm]['rating']) for arm in [ours,base]}) for t,rs in by.items()]
            estimate=linear_contrast(rows,{ours:1,base:-1},population='ATTR24',weights={'attribution_diagnostic':1})
            # Compare every original statistical field; old transitions are extra.
            if any(old['contrasts'][name][endpoint].get(k)!=v for k,v in estimate.items()):
                raise ValueError('historical recomputation differs')
            report[endpoint]=old['contrasts'][name][endpoint]
        result['contrasts'][name]=report
    result['all_original_contrast_fields_identical']=True
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'STATE_BEHAVIOR_EVIDENCE_MATRIX.private.jsonl',matrix,lines=True)
    put(a.out/'SUMMARY.json',result)
    seal(a.out,metadata=dict(status=result['status'],notes_sha256=file_sha(a.notes),old_scores_unchanged=True))
    print(json.dumps({k:v for k,v in result.items() if k!='contrasts'},ensure_ascii=False))


if __name__=='__main__': main()
