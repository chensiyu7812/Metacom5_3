#!/usr/bin/env python3
"""Read B's sealed system export and ledger into A's deterministic scoring interface.

Preserves model/plumbing kind. No model calls, source mutation, or semantic ratings.
The raw export remains authoritative; every normalized identity retains its origin.
"""
import argparse,copy,json,os,shutil
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.runtime.ledger import Ledger
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,cell_id


def arm(family,policy):
    if policy=='fixed_STOP':return 'STOP'
    if policy=='fixed_MS' and family=='PM60':return 'fixed_B1'
    if policy=='fixed_MS_RS' and family=='P4':return 'fixed_B1_support'
    return policy


def run(a):
    os.umask(0o077)
    root,raw,bundle,material,out=map(Path,(a.run_root,a.export,a.bundle,a.material,a.out))
    if out.exists():raise FileExistsError('immutable normalized export')
    summary=json.loads((raw/'EXPORT_SUMMARY.json').read_text());kind=summary['result_kind']
    if kind not in ('model','plumbing') or (not summary['final'] and not (kind=='plumbing' and a.allow_provisional_plumbing)):
        raise ValueError('final typed seal required')
    for entry in [*summary['files'].values(),summary['episodes']]:
        path=(raw/entry['path']).resolve()
        if not path.is_relative_to(raw.resolve()) or sha_file(path)!=entry['sha256']:raise ValueError('B seal changed')
    if sha_file(raw/'COST_RECEIPT.json')!=summary['cost_receipt_sha256']:raise ValueError('B cost changed')
    manifest_path=Path(a.manifest_dir)/'MANIFEST.json';manifest=json.loads(manifest_path.read_text())
    if digest(manifest)!=summary['manifest_sha256']:raise ValueError('B canonical manifest mismatch')
    bm=json.loads((bundle/'BUNDLE.json').read_text())
    if sha_file(bundle/'BUNDLE.json')!=summary['bundle_sha256']:raise ValueError('B bundle mismatch')
    for name,h in bm['files_sha256'].items():
        if sha_file(bundle/name)!=h:raise ValueError('B bundle file changed')
    frozen=json.loads((material/'FREEZE.json').read_text())
    for name,h in frozen['artifacts'].items():
        if sha_file(material/name)!=h:raise ValueError('A material changed')
    if json.loads((material/'evaluation/POLICY.json').read_text())!=POLICY:raise ValueError('A policy mismatch')
    ledger_root=root/('model' if kind=='model' else 'plumbing')
    if not ledger_root.is_dir():raise ValueError('missing raw ledger')
    ledger=Ledger(ledger_root,manifest_sha256=digest(manifest)) # read/verify only, never add
    if ledger.prev!=summary['ledger_head_sha256'] or ledger.torn_tail_seen:raise ValueError('unsealed or torn ledger')
    if kind=='model' and any(e.get('plumbing') for e in ledger.events):raise ValueError('plumbing in model ledger')
    approval=None
    if kind=='model':
        if not a.approval:raise ValueError('model scoring requires the actual approval already used by B')
        approval=json.loads(Path(a.approval).read_text())
        admission=next((e for e in ledger.events if e['event']=='ADMISSION'),{})
        if (approval.get('authorized') is not True or digest(approval)!=admission.get('approval_sha256')
                or approval.get('manifest_sha256')!=digest(manifest)
                or approval.get('bundle_sha256')!=summary['bundle_sha256']
                or approval.get('executor_checkout_head')!=admission.get('executor_head')):
            raise ValueError('approval not bound to the actual admitted run')
    tasks={r['task_id']:r for r in jsonl(material/'runtime/tasks.private.jsonl')}
    episodes={r['task_id']:r for r in jsonl(material/'runtime/episodes.private.jsonl')}
    cells={r['cell_id']:r for r in jsonl(material/'evaluation/cells.private.jsonl')}
    plans={r['unit_id']:r for r in jsonl(bundle/'plan.jsonl')};scope=[];mapping={}
    for u in plans.values():
        tid=u['group'];target=episodes[tid] if u['family']=='P4' else tasks[tid]
        query=target['user_turns'] if u['family']=='P4' else [target['task']['user_query'] if u['family']=='PM60' else target['current']['query']]
        if u['owner']!=target['owner'] or u['turns']!=query:raise ValueError('B owner/query differs from frozen A task')
        if set(u['available_skill_ids'])!=set(target['available_skill_ids']):scope.append(dict(unit=u['unit_id'],issue='unequal_skill_catalog'))
        if u['recent_turns']!=2:scope.append(dict(unit=u['unit_id'],issue='recent_window_not_two'))
        for k in range(len(query)):
            cid=cell_id(tid,arm(u['family'],u['policy']),k)
            if cid not in cells:raise ValueError('unexpected B logical terminal')
            mapping[(u['unit_id'],k)]=cid
    if set(mapping.values())!=set(cells) or len(mapping)!=len(cells):raise ValueError('B plan omits/repeats A cell')
    if kind=='model' and scope:raise ValueError('actual model scope differs: '+json.dumps(scope[:3]))
    # Bind complete source pools, not only the read records. J06 aliases are verified from registry coordinates.
    from score_system_v2 import source_maps
    legal=source_maps(tasks)
    stores={r['store_ref']:r['store'] for r in jsonl(bundle/'stores.jsonl')}
    checked=set()
    for u in plans.values():
        tid=u['notes']['base_task_id'] if u['family']=='P4' else u['group']
        key=(tid,u['store_ref'])
        if key in checked:continue
        ss=stores[u['store_ref']];units=ss['units']
        if ss['owner_id']!=tasks[tid]['owner']:raise ValueError('B store owner differs')
        if any(legal[tid].get(x['unit_id'])!=x['original_text_sha256'] or text_hash(x['original_text'])!=x['original_text_sha256'] or x['speaker'] not in ('user','assistant') for x in units):
            raise ValueError('B source pool contains nonlegal records')
        expected=len(json.loads(Path(tasks[tid]['legal_history']['path']).read_text())['records']) if tasks[tid]['source']=='J06_24' else len(legal[tid])
        if len(units)!=expected or len({x['unit_id'] for x in units})!=expected:raise ValueError('B source pool not complete')
        checked.add(key)
    run_id='naa-system:'+digest([summary['bundle_sha256'],summary['manifest_sha256'],ledger.prev,kind])
    by_episode={(r['unit_id'],r['turn']):r for r in jsonl(raw/summary['episodes']['path'])}
    preds=[r for e in summary['files'].values() for r in jsonl(raw/e['path'])]
    if len(preds)!=len(cells):raise ValueError('missing prediction accounting')
    starts=[e for e in ledger.events if e['event']=='ATTEMPT_START']
    ended={(e['request_sha256'],e['attempt']):e for e in ledger.events if e['event'] in ('ATTEMPT_RESULT','ATTEMPT_FAILED','ATTEMPT_INVALID')}
    attempts=[];attempt_by_cell={cid:[] for cid in cells}
    for e in starts:
        result=ended.get((e['request_sha256'],e['attempt']));status='completed' if result and result['event']=='ATTEMPT_RESULT' else 'failed'
        if result and 'timeout' in str(result.get('error','')).lower():status='timeout'
        cid=mapping[(e['unit_id'],e['turn'])];aid=e['event_sha256'];attempt_by_cell[cid].append(aid)
        attempts.append(dict(attempt_id=aid,cell_id=cid,run_id=run_id,result_kind=kind,
            kind='terminal' if e['kind']=='reply' else 'control',status=status,request_sha256=e['request_sha256'],
            model_input_sha256=e['model_input_sha256'],input_tokens=e.get('input_tokens'),
            output_tokens=result.get('output_tokens') if result else None,
            reply_sha256=text_hash(result['text']) if status=='completed' else None,
            original_ledger_event_sha256=result['event_sha256'] if result else None,
            original_failure=result if result and status!='completed' else None,
            incomplete_attempt=result is None))
    histories={}
    for e in ledger.events:
        if e['event']=='UNIT_START':
            if e['unit_id'] in histories:raise ValueError('multiple unit histories need explicit resume reconciliation')
            histories[e['unit_id']]=Path(e['history'])
    files={};rows=[]
    def put(name,path):files[name]=dict(path=str(path.relative_to(out)),sha256=sha_file(path))
    out.mkdir(parents=True)
    for r in preds:
        cid=mapping[(r['unit_id'],r['turn'])];c=cells[cid];ep=by_episode.get((r['unit_id'],r['turn']))
        row=dict(cell_id=cid,task_id=c['task_id'],arm=c['arm'],turn=c['turn'],run_id=run_id,result_kind=kind,
            status=r['status'],output=r['output'],request_sha256=r['request_sha256'],attempt_ids=attempt_by_cell[cid],
            origin=dict(unit_id=r['unit_id'],task_id=r['task_id'],run_id=r['run_id']))
        terminal_attempts=[x for x in attempts if x['cell_id']==cid and x['kind']=='terminal']
        if r['status']!='completed' and terminal_attempts:
            # An interrupted physical call is a technical failure, not unexecuted.
            # Retain B's original status and raw failure event; never turn it into a wrong semantic answer.
            row['origin']['status']=r['status']
            row['status']='timeout' if terminal_attempts[-1]['status']=='timeout' else 'failed'
        if r['status']=='completed':
            if ep is None or ep['reply']!=r['output'] or ep['request_sha256']!=r['request_sha256'] or ep['result_kind']!=kind:
                raise ValueError('prediction differs from original trace')
            trace=copy.deepcopy(ep['trace']);trace['original_task_id']=r['task_id']
            for event in trace['events']:
                if event['task_id']!=r['task_id']:raise ValueError('foreign raw trace task')
                event['task_id']=c['task_id'] # explicit identity translation only
            hpath=histories[r['unit_id']]
            if not hpath.resolve().is_relative_to(root.resolve()):raise ValueError('history outside run root')
            data=b''.join(hpath.read_bytes().splitlines(keepends=True)[:2*(r['turn']+1)])
            import hashlib
            if hashlib.sha256(data).hexdigest()!=trace['reload']['file_sha256']:raise ValueError('persisted prefix bytes differ from actual reload')
            hp=out/'histories'/f'{cid}.jsonl';hp.parent.mkdir(exist_ok=True);hp.write_bytes(data);put('history:'+cid,hp)
            trace['history_file']=str(hp.relative_to(out));trace['reloaded_from_disk']=True
            trace['reloaded_head']=by_episode[(r['unit_id'],r['turn']-1)]['trace']['reload']['head'] if r['turn'] else 'genesis'
            gc=trace['generator_call'];timing=trace['timing_ns']
            row.update(trace=trace,input_tokens=gc['input_tokens'],output_tokens=gc['output_tokens'],
                truncated=gc['finish_reason']=='length',end_to_end_s=timing['terminal_total']/1e9,
                first_visible_s=timing['first_visible']/1e9 if timing.get('first_visible') is not None else None)
        rows.append(row)
    cost0=json.loads((raw/'COST_RECEIPT.json').read_text())
    if cost0['physical_calls']!=len(attempts) or abs(cost0['gpu_seconds_total']-ledger.gpu_seconds())>.051 or cost0['loads']!=dict(ledger.model_loads()):
        raise ValueError('raw cost receipt differs from ledger')
    cost=dict(run_id=run_id,result_kind=kind,physical_attempts=len(attempts),gpu_wall_including_load_teardown=ledger.gpu_seconds(),
        model_loads=sum(ledger.model_loads().values()),original_cost_receipt=cost0,
        effective_caps=dict(max_physical_calls=min(manifest['caps']['max_physical_calls'],(approval or {}).get('max_physical_calls',manifest['caps']['max_physical_calls'])),
            max_gpu_seconds=min(manifest['caps']['max_gpu_seconds'],(approval or {}).get('max_gpu_seconds',manifest['caps']['max_gpu_seconds'])),
            max_model_loads_per_model=min(manifest['caps']['max_model_loads_per_model'],(approval or {}).get('max_model_loads',manifest['caps']['max_model_loads_per_model'])),
            max_attempts_per_request=manifest['caps']['max_attempts_per_request']),
        cost_scope='GPU ledger session including load/teardown; end-to-end is supervisor scope, not client network delay')
    write_jsonl(out/'results.private.jsonl',rows);put('results',out/'results.private.jsonl')
    write_jsonl(out/'attempts.private.jsonl',attempts);put('attempts',out/'attempts.private.jsonl')
    write_json(out/'cost.json',cost);put('cost',out/'cost.json')
    shutil.copyfile(manifest_path,out/'MANIFEST.json');put('manifest',out/'MANIFEST.json')
    # Preserve exact raw bytes with their hashes, not an assertion that A independently watched execution.
    originals=[raw/'EXPORT_SUMMARY.json',raw/'COST_RECEIPT.json',raw/summary['episodes']['path'],bundle/'BUNDLE.json',bundle/'plan.jsonl',*sorted(ledger_root.glob('LEDGER.*.jsonl'))]
    for n,p in enumerate(originals):
        dest=out/'raw'/f'{n}-{p.name}';dest.parent.mkdir(exist_ok=True);shutil.copyfile(p,dest);put('raw:'+str(n),dest)
    if approval is not None:
        shutil.copyfile(a.approval,out/'raw/APPROVAL.json');put('actual_approval',out/'raw/APPROVAL.json')
    admission=next((e for e in ledger.events if e['event']=='ADMISSION'),{})
    write_json(out/'EXPORT_SUMMARY.json',dict(protocol='naa-system-normalized-export-v1',final=summary['final'],result_kind=kind,run_id=run_id,
        files=files,material_freeze_sha256=sha_file(material/'FREEZE.json'),policy_sha256=digest(POLICY),
        manifest_sha256=sha_file(manifest_path),original_manifest_canonical_sha256=digest(manifest),
        execution_code_sha=admission.get('executor_head') if kind=='model' else 'plumbing-uncommitted-CPU-only',
        original_seal_sha256=sha_file(raw/'EXPORT_SUMMARY.json'),scope_mismatches=scope,
        original_source_pools_verified=len(checked),scoring_authorized_by_adapter=False))
    print(json.dumps(dict(result_kind=kind,terminal_rows=len(rows),physical_attempts=len(attempts),scope_mismatches=len(scope),output=str(out))))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('material','bundle','manifest-dir','run-root','export','out'):p.add_argument('--'+n,required=True)
    p.add_argument('--allow-provisional-plumbing',action='store_true',help='CPU format check only; cannot admit model output or score semantics')
    p.add_argument('--approval',help='Actual researcher approval file consumed by B; required only for model results')
    run(p.parse_args())
