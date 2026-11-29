#!/usr/bin/env python3
"""A-only CPU check of hidden-profile/reference absence in the actual runtime bundle.
Never called or mounted by the model executor. Exact matches are signals, not semantic judges.
"""
import argparse,json,re
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.response_data import jsonl


def run(a):
    bundle,material,old,out=map(Path,(a.bundle,a.material,a.original,a.out))
    if out.exists():raise FileExistsError('immutable A verification receipt')
    meta=json.loads((bundle/'BUNDLE.json').read_text())
    for n,h in meta['files_sha256'].items():
        if sha_file(bundle/n)!=h:raise ValueError('bundle changed')
    def strings(v):
        if isinstance(v,str):yield v
        elif isinstance(v,dict):
            for x in v.values():yield from strings(x)
        elif isinstance(v,list):
            for x in v:yield from strings(x)
    data={n:jsonl(bundle/n) for n in meta['files_sha256']}
    texts=[' '.join(x.split()) for v in data.values() for x in strings(v)]
    profiles=[]
    for t in jsonl(old/'runtime/tasks.private.jsonl'):
        if 'task' not in t:continue
        path=Path(t['runtime_root'])/t['task']['history_ref']
        if sha_file(path)!=t['task']['history_sha256']:raise ValueError('old source hash changed')
        history=json.loads(path.read_text())
        profiles.extend(' '.join(m['content'].split()) for m in history['messages'] if m['role']=='system')
    refs=[s['official_reference_candidate'] for s in jsonl(material/'evaluation/specs.private.jsonl') if 'official_reference_candidate' in s]
    # Match normalized full references/profile prefixes in decoded strings, not JSON-escaped bytes.
    profile_hits=sum(any(p[:400] in x for x in texts) for p in profiles)
    reference_hits=[i for i,r in enumerate(refs) if any(' '.join(r.split()) in x for x in texts)]
    if len(profiles)!=60 or len(refs)!=60:raise ValueError('wrong original open60 source scope')
    def keys(v):
        if isinstance(v,dict):
            for k,x in v.items():yield k;yield from keys(x)
        elif isinstance(v,list):
            for x in v:yield from keys(x)
    forbidden={'correct_answer','incorrect_answers','reference_answer','official_reference_candidate','who','expanded_persona','short_persona','needs_stratum_private'}
    bad=Counter(k for v in data.values() for k in keys(v) if k in forbidden)
    plan=data['plan.jsonl'];skills={x['candidate_id'] for x in data['skills.jsonl']}
    unequal=[u['unit_id'] for u in plan if set(u['available_skill_ids'])!=skills]
    report=dict(protocol='naa-a-system-bundle-source-canary-v1',bundle_sha256=sha_file(bundle/'BUNDLE.json'),
        material_freeze_sha256=sha_file(material/'FREEZE.json'),hidden_profiles_checked=len(profiles),hidden_profile_hits=profile_hits,
        official_references_checked=len(refs),full_reference_hits=len(reference_hits),evaluation_key_hits=dict(bad),
        unequal_skill_catalog_units=len(unequal),plan_units=len(plan),
        passed=not profile_hits and not reference_hits and not bad and not unequal,
        no_model_calls=True,formal_test_answers_open=False,
        limitation='Exact text/key absence plus provenance verification; not proof against arbitrary semantic inference. If a reference ever occurs verbatim in legal dialogue, inspect its source instead of deleting the source.')
    write_json(out,report);print(json.dumps(report))
    if not report['passed']:raise SystemExit('source/canary issue retained in receipt; inspect, do not silently remove')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('bundle','material','original','out'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
