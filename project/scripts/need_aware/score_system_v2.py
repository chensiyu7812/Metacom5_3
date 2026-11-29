#!/usr/bin/env python3
"""CPU sealing/score port for B's final full-system export. No model calls."""
import argparse,json,os
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,outcome,aggregate,paired


def indexed(rows,key):
    result={}
    for r in rows:
        k=key(r)
        if k in result:raise ValueError('duplicate identity: '+str(k))
        result[k]=r
    return result


def verify_files(root,files):
    for entry in files.values():
        p=(root/entry['path']).resolve()
        if not p.is_relative_to(root.resolve()) or sha_file(p)!=entry['sha256']:
            raise ValueError('seal file path/hash changed')


def run(a):
    os.umask(0o077);material=Path(a.material);seal=Path(a.sealed);out=Path(a.out)
    if out.exists():raise FileExistsError('immutable scored output; use new review revision')
    freeze=json.loads((material/'FREEZE.json').read_text())
    for rel,h in freeze['artifacts'].items():
        p=(material/rel).resolve()
        if not p.is_relative_to(material.resolve()) or sha_file(p)!=h:raise ValueError('frozen material changed')
    if json.loads((material/'evaluation/POLICY.json').read_text())!=POLICY:raise ValueError('scorer policy version mismatch')
    summary=json.loads((seal/'EXPORT_SUMMARY.json').read_text())
    if summary.get('final') is not True or summary.get('result_kind')!='model':raise ValueError('requires final real model seal')
    verify_files(seal,summary['files'])
    cells=indexed(jsonl(material/'evaluation/cells.private.jsonl'),lambda r:r['cell_id'])
    results=indexed(jsonl(seal/summary['files']['results']['path']),lambda r:r['cell_id'])
    if set(results)!=set(cells):raise ValueError('must account for every planned terminal position')
    if summary.get('material_freeze_sha256')!=sha_file(material/'FREEZE.json'):raise ValueError('wrong material identity')
    if summary.get('policy_sha256')!=digest(POLICY):raise ValueError('wrong policy binding')
    if not summary.get('manifest_sha256') or not summary.get('execution_code_sha'):raise ValueError('unbound execution')
    tasks=indexed(jsonl(material/'runtime/tasks.private.jsonl'),lambda r:r['task_id'])
    for e in jsonl(material/'runtime/episodes.private.jsonl'):
        tasks[e['task_id']]={**e,'cutoff':0,'available_skill_ids':[]}
    specs=indexed(jsonl(material/'evaluation/specs.private.jsonl'),lambda r:(r['task_id'],r.get('turn',0)))
    ratings=indexed(jsonl(a.ratings) if a.ratings else [],lambda r:r['cell_id'])
    if not set(ratings)<=set(cells):raise ValueError('foreign rating')
    checks=[]
    for cid,c in cells.items():
        r=results[cid]
        if r['run_id']!=summary['run_id'] or any(r[k]!=c[k] for k in ('task_id','arm','turn')):
            raise ValueError('result identity mismatch')
        task=tasks[c['task_id']]
        if c['source']=='constructed_writeback':
            # Actual prefix grows separately in each arm; check its saved/reloaded head.
            task={**task,'cutoff':2*c['turn']}
            if r['status']=='completed':
                tr=r['trace']
                if c['turn']>0:
                    prev=results[digest([c['task_id'],c['arm'],c['turn']-1])]
                    if prev['status']!='completed':raise ValueError('later turn cannot ignore failed prior turn')
                    if tr.get('reloaded_head')!=prev['trace'].get('history_head') or not tr.get('reloaded_from_disk'):
                        raise ValueError('writeback not actually reloaded or different-arm state')
        checks.append(outcome(task,specs[(c['task_id'],c['turn'])],r,ratings.get(cid)))
    # Provenance/timing cost receipt is bound by final seal; actual runner is B's responsibility.
    cost=json.loads((seal/summary['files']['cost']['path']).read_text())
    if cost.get('run_id')!=summary['run_id'] or cost.get('result_kind')!='model':raise ValueError('cost identity mismatch')
    attempts=jsonl(seal/summary['files']['attempts']['path'])
    aid=indexed(attempts,lambda r:r['attempt_id'])
    if any(r['run_id']!=summary['run_id'] or r['result_kind']!='model' or r['kind'] not in ('control','terminal') for r in attempts):
        raise ValueError('foreign/plumbing attempt')
    if cost['physical_attempts']!=len(aid):raise ValueError('physical count mismatch')
    if any(x not in aid for r in results.values() for x in r.get('attempt_ids',[])):raise ValueError('missing actual attempt')
    blind=[];keys=[]
    for select in jsonl(material/'evaluation/blind30_selection.private.jsonl'):
        arms=select['arms'][:]
        if int(digest(['blind-order',select['task_id']]),16)%2:arms.reverse()
        for label,arm in zip(('X','Y'),arms):
            cid=digest([select['task_id'],arm,0]);r=results[cid];tid=select['task_id']
            packet_id=select['blind_pair_id']+':'+label
            t=tasks[tid]
            # Omit arm, request/trace hashes, timings and control text from reviewer packet.
            query=t['task']['user_query'] if t['source']=='PM60' else t['current']['query']
            blind.append(dict(packet_id=packet_id,pair_id=select['blind_pair_id'],task_id=tid,current_request=query,
                status=r['status'],reply=r.get('output'),reply_sha256=text_hash(r['output']) if isinstance(r.get('output'),str) else None,
                evaluation_spec=specs[(tid,0)],review_status='unknown',independent_human_review=False))
            keys.append(dict(packet_id=packet_id,cell_id=cid,arm=arm))
    report=dict(protocol=POLICY['protocol'],run_id=summary['run_id'],planned=len(cells),result_kind='model',
        cells=aggregate(checks),paired=[paired(checks,src,*arms) for src,arms in POLICY['primary_comparisons'].items()],
        cost=cost,attempt_kinds=dict(Counter(r['kind'] for r in attempts)),
        review_methods=dict(Counter(r.get('review_method') for r in checks if r['reviewed'])),
        independent_human_review_established=False,mechanical_checks_not_semantic_success=True,
        input_sha256=dict(material=sha_file(material/'FREEZE.json'),seal=sha_file(seal/'EXPORT_SUMMARY.json'),ratings=sha_file(a.ratings) if a.ratings else None))
    write_jsonl(out/'checks.private.jsonl',checks);write_jsonl(out/'blind60.private.jsonl',blind)
    write_jsonl(out/'blind_key.private.jsonl',keys);write_json(out/'SUMMARY.json',report)
    print(json.dumps({'planned':len(cells),'reviewed':sum(r['reviewed'] for r in checks),'output':str(out)}))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('material','sealed','out'):p.add_argument('--'+n,required=True)
    p.add_argument('--ratings');run(p.parse_args())
