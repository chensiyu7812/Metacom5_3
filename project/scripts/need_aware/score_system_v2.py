#!/usr/bin/env python3
"""CPU sealing/score port for B's final full-system export. No model calls."""
import argparse,json,os
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest,text_hash,RuntimeTask
from metacom_pm.need_aware.data.history import HistoryResolver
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


def source_maps(tasks):
    by={}
    for tid,t in tasks.items():
        if t['source']=='PM60':
            records=[r.to_dict() for r in HistoryResolver(t['runtime_root']).resolve(RuntimeTask.from_dict(t['task']))]
        elif t['source']=='J06_24':
            entry=t['legal_history'];p=Path(entry['path'])
            if sha_file(p)!=entry['sha256']:raise ValueError('J06 legal source changed')
            records=json.loads(p.read_text())['records']
        else:continue
        by[tid]={r['source_id']:r['original_text_sha256'] for r in records}
        if t['source']=='J06_24':
            # B's historical adapter uses owner:session:registry-turn; the new A
            # export also preserves original indices. Both IDs refer to this exact
            # verified registry turn, not to text-search matches or Direct spans.
            by[tid].update({f"{t['owner']}:{r['session']}:{r['coordinates']['source_turn_index']}":
                           r['original_text_sha256'] for r in records})
    return by


def verify_sources(task,row,legal):
    for event in row.get('trace',{}).get('events',[]):
        if event['event']!='history_read':continue
        ids=event.get('source_ids',[]);hashes=event.get('source_hashes',[])
        if len(ids)!=len(hashes) or len(set(ids))!=len(ids):raise ValueError('history source list shape')
        if any(legal.get(i)!=h for i,h in zip(ids,hashes)):
            raise ValueError('read not bound to original legal source')


def verify_attempts(results,cost,attempts,cells,run_id):
    aid=indexed(attempts,lambda r:r['attempt_id']);used=[];counts=Counter()
    if cost.get('run_id')!=run_id or cost.get('result_kind')!='model':raise ValueError('cost identity mismatch')
    if cost['physical_attempts']!=len(aid):raise ValueError('physical count mismatch')
    for r in attempts:
        cid=r['cell_id']
        if cid not in cells or r['run_id']!=run_id or r['result_kind']!='model' or r['kind'] not in ('control','terminal'):
            raise ValueError('foreign/plumbing attempt')
        if r['kind']=='control' and cells[cid]['arm']!='base_self_select':raise ValueError('extra model selector for fixed/rule arm')
        if not r.get('request_sha256') or r['status'] not in ('completed','failed','timeout'):raise ValueError('unbound actual attempt')
        counts[(cid,r['kind'])]+=1
    for cid,r in results.items():
        ids=r.get('attempt_ids',[]);used+=ids
        if any(i not in aid or aid[i]['cell_id']!=cid for i in ids):raise ValueError('missing/foreign actual attempt')
        terminals=[aid[i] for i in ids if aid[i]['kind']=='terminal']
        successful=[x for x in terminals if x['status']=='completed']
        if r['status']=='completed':
            if len(successful)!=1 or successful[0]['request_sha256']!=r['request_sha256'] or successful[0].get('reply_sha256')!=text_hash(r['output']):
                raise ValueError('terminal result not bound to its successful physical attempt')
        elif successful:raise ValueError('completed attempt hidden by terminal failure')
        if r['status']=='not_executed' and terminals:raise ValueError('executed terminal called not_executed')
    if len(used)!=len(set(used)) or set(used)!=set(aid):raise ValueError('unclaimed/reused physical attempt')
    violations=[];caps=cost.get('effective_caps',dict(max_physical_calls=550,max_gpu_seconds=12000,
        max_model_loads_per_model=2,max_attempts_per_request=2))
    if len(aid)>caps['max_physical_calls']:violations.append('physical_attempts_over_effective_cap')
    if any(v>caps['max_attempts_per_request'] for v in counts.values()):violations.append('per_request_attempts_over_effective_cap')
    for field,cap in [('gpu_wall_including_load_teardown',caps['max_gpu_seconds']),('model_loads',caps['max_model_loads_per_model'])]:
        value=cost.get(field)
        if not isinstance(value,(int,float)) or value<0:raise ValueError('missing/invalid actual cost '+field)
        if value>cap:violations.append(field+'_over_effective_cap')
    # An overrun remains a scored, disclosed result; never trim the ledger to hide it.
    return dict(budget_violations=violations,effective_caps=caps,attempt_kinds=dict(Counter(x['kind'] for x in attempts)),
        cost_identity_checked=True,authorization_proved_by_this_check=False)


def verify_writeback(task,cell,row,results,seal,files,base_legal=None):
    trace=row['trace'];rel=trace['history_file']
    if rel not in {x['path'] for x in files.values()}:raise ValueError('unsealed persisted history')
    from metacom_pm.need_aware.agent.companion import History
    history=History(task['owner'],path=seal/rel,source_family=task['history_family'])
    if len(history.turns)!=2*(cell['turn']+1) or history.head()!=trace['history_head']:
        raise ValueError('persisted history length/head mismatch')
    for i in range(cell['turn']+1):
        prior=results[digest([cell['task_id'],cell['arm'],i])]
        user,assistant=history.turns[2*i:2*i+2]
        if user['role']!='user' or user['text']!=task['user_turns'][i] or assistant['role']!='assistant' or assistant['text']!=prior['output']:
            raise ValueError('persisted content differs from actual own-arm exchange')
    legal=dict(base_legal or {})
    legal.update({r.source_id:r.original_text_sha256 for r in history.records(2*cell['turn'])})
    verify_sources(task,row,legal)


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
    if summary['files']['manifest']['sha256']!=summary['manifest_sha256']:raise ValueError('manifest identity mismatch')
    tasks=indexed(jsonl(material/'runtime/tasks.private.jsonl'),lambda r:r['task_id'])
    legal=source_maps(tasks)
    for e in jsonl(material/'runtime/episodes.private.jsonl'):
        tasks[e['task_id']]={**e,'cutoff':0}
    specs=indexed(jsonl(material/'evaluation/specs.private.jsonl'),lambda r:(r['task_id'],r.get('turn',0)))
    ratings=indexed(jsonl(a.ratings) if a.ratings else [],lambda r:r['cell_id'])
    if not set(ratings)<=set(cells):raise ValueError('foreign rating')
    for cid,rating in ratings.items():
        for judgment in rating.get('resource_review',{}).values():
            for counter in judgment.get('counterfactual_cell_ids',[]):
                if counter not in cells or any(cells[counter][k]!=cells[cid][k] for k in ('task_id','turn')) or counter==cid:
                    raise ValueError('resource counterfactual is not same-task other-arm')
    checks=[];used_history_paths=set()
    for cid,c in cells.items():
        r=results[cid]
        if r['run_id']!=summary['run_id'] or any(r[k]!=c[k] for k in ('task_id','arm','turn')):
            raise ValueError('result identity mismatch')
        task=tasks[c['task_id']]
        if c['source']!='constructed_writeback':verify_sources(task,r,legal[c['task_id']])
        if c['source']=='constructed_writeback':
            # Actual prefix grows separately in each arm; check its saved/reloaded head.
            task={**task,'cutoff':task.get('base_message_cutoff',0)+2*c['turn']}
            if r['status']=='completed':
                tr=r['trace']
                if not tr.get('history_head'):raise ValueError('missing actual written history head')
                if tr.get('history_file') in used_history_paths:raise ValueError('history snapshot reused across positions')
                used_history_paths.add(tr.get('history_file'))
                verify_writeback(task,c,r,results,seal,summary['files'],legal.get(task.get('initial_history_task_id')))
                if c['turn']>0:
                    prev=results[digest([c['task_id'],c['arm'],c['turn']-1])]
                    if prev['status']!='completed':raise ValueError('later turn cannot ignore failed prior turn')
                    if tr.get('reloaded_head')!=prev['trace'].get('history_head') or not tr.get('reloaded_from_disk'):
                        raise ValueError('writeback not actually reloaded or different-arm state')
        checks.append(outcome(task,specs[(c['task_id'],c['turn'])],r,ratings.get(cid)))
    # Provenance/timing cost receipt is bound by final seal; actual runner is B's responsibility.
    cost=json.loads((seal/summary['files']['cost']['path']).read_text())
    attempts=jsonl(seal/summary['files']['attempts']['path'])
    cost_checks=verify_attempts(results,cost,attempts,cells,summary['run_id'])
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
        cost=cost,cost_checks=cost_checks,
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
