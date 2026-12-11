#!/usr/bin/env python3
"""Open B releases only after existing immutable rating locks; never run models."""
import argparse
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import released_b_mapping
from metacom_pm.need_aware.adaptive_v1_data.e1_analysis import summarize
from metacom_pm.need_aware.adaptive_v1_data.evaluation import validate_rating


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ['preparation','parts','out']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();verify(a.preparation)
    cfg=json.loads((a.preparation/'evaluation_lock.json').read_text())
    population=readl(a.preparation/'population.private.jsonl')
    parts=json.loads(a.parts.read_text());joined=[];seen=set()
    if not parts:raise ValueError('no actual locked release parts')
    for part in parts:
        lock,exchange=Path(part['lock_root']),Path(part['exchange_root'])
        # Existing gate checks prior salted commitment, all output IDs, and lock.
        mapping=released_b_mapping(lock,exchange,Path(part['mapping']),Path(part['salt']),Path(part['release']))
        for r in readl(lock/'ratings.private.jsonl'):
            validate_rating(r,cfg['rubric_digest'])
            if r['reviewer_id']!=cfg['primary_reviewer_id']:
                raise ValueError('unfrozen primary reviewer; do not select favourable reviews')
            if r['rubric_sha']!=cfg['rubric_digest']:
                raise ValueError('E1 rubric differs from pre-result lock')
            diagnostic=r.get('mechanism_diagnostics',{})
            for field in ['factual_error','condition_error','behavior_appropriateness']:
                if diagnostic.get(field,{}).get('label') not in {'pass','fail','unknown','not_applicable'}:
                    raise ValueError('E1 needs separate factual, condition and behavior review')
            goals=next(x['required_goals'] for x in population if x['task_id']==r['task_id'])
            if (len(diagnostic.get('goal_coverage',[]))!=len(goals)
                    or any(x.get('label') not in {'pass','fail','unknown'} for x in diagnostic['goal_coverage'])):
                raise ValueError('E1 per-goal fixed coverage missing')
            if r['blind_id'] in seen:raise ValueError('repeated output across releases')
            seen.add(r['blind_id']);m=mapping[r['blind_id']]
            if m['task_id']!=r['task_id']:raise ValueError('task identity mismatch')
            fam=next(x['family_id'] for x in population if x['task_id']==r['task_id'])
            joined.append(dict(r,arm=m['arm'],family_id=fam))
    result=summarize(population,joined)
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'joined_ratings.private.jsonl',joined,lines=True)
    put(a.out/'SUMMARY.json',result)
    seal(a.out,metadata=dict(preparation_manifest_sha256=file_sha(a.preparation/'manifest.json'),parts_sha256=file_sha(a.parts)))


if __name__=='__main__':main()
