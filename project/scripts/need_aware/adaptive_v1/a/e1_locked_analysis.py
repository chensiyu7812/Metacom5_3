#!/usr/bin/env python3
"""Open B releases only after existing immutable rating locks; never run models."""
import argparse
from collections import Counter
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import released_b_mapping
from metacom_pm.need_aware.adaptive_v1_data.e1_analysis import summarize
from metacom_pm.need_aware.adaptive_v1_data.evaluation import validate_rating


def preflight(parts, population, cfg):
    """Inspect every blind lock before any part can open a released mapping."""
    seen=set();validated=[];counts=Counter()
    if not parts:raise ValueError('no actual locked release parts')
    for part in parts:
        lock=Path(part['lock_root']);verify(lock)
        receipt=json.loads((lock/'receipt.json').read_text())
        if (receipt.get('status')!='BLIND_RATINGS_LOCKED'
                or receipt.get('ratings_sha256')!=file_sha(lock/'ratings.private.jsonl')
                or receipt.get('rubric_sha')!=cfg['rubric_digest']
                or receipt.get('map_accessed') is not False):
            raise ValueError('every E1 part needs a valid blind rating lock before any map access')
        rows=readl(lock/'ratings.private.jsonl')
        for r in rows:
            validate_rating(r,cfg['rubric_digest'])
            if (r['reviewer_id']!=cfg['primary_reviewer_id']
                    or r['reviewer_kind']!=cfg['primary_reviewer_kind']):
                raise ValueError('unfrozen primary reviewer; do not select favourable reviews')
            if r['rubric_sha']!=cfg['rubric_digest']:
                raise ValueError('E1 rubric differs from pre-result lock')
            diagnostic=r.get('mechanism_diagnostics',{})
            for field in ['factual_error','condition_error','behavior_appropriateness']:
                allowed={'pass','fail','unknown'}
                if field!='behavior_appropriateness':allowed.add('not_applicable')
                if diagnostic.get(field,{}).get('label') not in allowed:
                    raise ValueError('E1 needs separate factual, condition and behavior review')
            if r['task_id'] not in {x['task_id'] for x in population}:
                raise ValueError('unplanned E1 rating')
            goals=next(x['required_goals'] for x in population if x['task_id']==r['task_id'])
            if (len(diagnostic.get('goal_coverage',[]))!=len(goals)
                    or any(x.get('label') not in {'pass','fail','unknown'} for x in diagnostic['goal_coverage'])):
                raise ValueError('E1 per-goal fixed coverage missing')
            if r['blind_id'] in seen:raise ValueError('repeated output across releases')
            seen.add(r['blind_id']);counts[r['task_id']]+=1
        validated.append((part,rows))
    if (len(population)!=24 or len({x['task_id'] for x in population})!=24
            or len({x['family_id'] for x in population})!=15
            or counts!=Counter({x['task_id']:4 for x in population})):
        raise ValueError('lock all 96 E1 outputs before opening any part mapping')
    return validated


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ['preparation','parts','out']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();verify(a.preparation)
    cfg=json.loads((a.preparation/'evaluation_lock.json').read_text())
    population=readl(a.preparation/'population.private.jsonl')
    parts=json.loads(a.parts.read_text());joined=[]
    validated=preflight(parts,population,cfg)
    for part, rows in validated:
        lock,exchange=Path(part['lock_root']),Path(part['exchange_root'])
        # All 96 blind ratings are locked; each original salted release is still checked.
        mapping=released_b_mapping(lock,exchange,Path(part['mapping']),Path(part['salt']),Path(part['release']))
        for r in rows:
            m=mapping[r['blind_id']]
            if m['task_id']!=r['task_id']:raise ValueError('task identity mismatch')
            fam=next(x['family_id'] for x in population if x['task_id']==r['task_id'])
            joined.append(dict(r,arm=m['arm'],family_id=fam))
    result=summarize(population,joined)
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'joined_ratings.private.jsonl',joined,lines=True)
    put(a.out/'SUMMARY.json',result)
    seal(a.out,metadata=dict(preparation_manifest_sha256=file_sha(a.preparation/'manifest.json'),parts_sha256=file_sha(a.parts)))


if __name__=='__main__':main()
