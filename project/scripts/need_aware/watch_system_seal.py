#!/usr/bin/env python3
"""A's unattended CPU evaluator: final-seal event -> frozen scorer -> cost/review package.
No inference/training/approval generation. Does not read intermediate model outputs.
"""
import argparse,datetime,fcntl,json,os,shlex,subprocess,sys,time,traceback
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.runtime.ledger import Ledger


def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def read(path):return json.loads(Path(path).read_text())


def validate_scope(config):
    receipt=read(config['A_receipt'])
    if sha_file(config['A_receipt'])!=config['A_receipt_sha256']:raise ValueError('A pre-run receipt changed')
    manifest=read(Path(config['manifest'])/'MANIFEST.json')
    expected=receipt['execution'];data=receipt['data']
    if digest(manifest)!=expected['manifest_sha256'] or manifest['executor_checkout_head']!=receipt['executor']['head']:
        raise ValueError('different frozen manifest/executor')
    if manifest['counts']['terminals']!=408 or manifest['counts']['control_calls']!=96:
        raise ValueError('task counts changed')
    if manifest['caps']['max_gpu_seconds']!=10000 or manifest['caps']['max_physical_calls']!=550 or manifest['caps']['max_model_loads_per_model']!=2:
        raise ValueError('approved bound changed')
    bundle=Path(config['bundle']);bm=read(bundle/'BUNDLE.json')
    if sha_file(bundle/'BUNDLE.json')!=data['bundle_sha256']:raise ValueError('bundle identity changed')
    for name,h in bm['files_sha256'].items():
        if sha_file(bundle/name)!=h:raise ValueError('bundle bytes changed')
    material=Path(config['material']);frozen=read(material/'FREEZE.json')
    if sha_file(material/'FREEZE.json')!=data['material_freeze_sha256']:raise ValueError('material identity changed')
    for name,h in frozen['artifacts'].items():
        if sha_file(material/name)!=h:raise ValueError('frozen tasks/evaluation changed')
    if digest(read(material/'evaluation/POLICY.json'))!=receipt['evaluation']['policy_sha256']:
        raise ValueError('frozen policy changed')
    code=Path(config['scorer_root'])
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=code,text=True).strip()!=receipt['evaluation']['scorer_head']:
        raise ValueError('scorer HEAD changed')
    if subprocess.check_output(['git','status','--porcelain'],cwd=code,text=True).strip():raise ValueError('frozen scorer checkout dirty')
    for name,h in receipt['evaluation']['files_sha256'].items():
        if sha_file(code/name)!=h:raise ValueError('frozen scorer file changed')
    for name,h in config['automation_files_sha256'].items():
        if sha_file(name)!=h:raise ValueError('automation code changed')
    return receipt,manifest


def find_approval(marker,run_root):
    if marker.get('approval'):return Path(marker['approval'])
    # Read launcher arguments as data only; never source or execute the shell file.
    tokens=shlex.split((run_root/'RUN.sh').read_text(),comments=True)
    hits=[tokens[i+1] for i,t in enumerate(tokens[:-1]) if t=='--approval']
    if len(hits)!=1:raise ValueError('sealed event needs approval path or unambiguous recorded RUN.sh argument')
    return Path(hits[0])


def values(obj):
    if isinstance(obj,str):yield obj
    elif isinstance(obj,dict):
        for v in obj.values():yield from values(v)
    elif isinstance(obj,list):
        for v in obj:yield from values(v)


def check_prerun(approval,receipt,manifest,A_receipt_sha):
    if (approval.get('protocol')!='naa-system-approval-v1' or approval.get('authorized') is not True
            or approval.get('manifest_sha256')!=digest(manifest)
            or approval.get('bundle_sha256')!=receipt['data']['bundle_sha256']
            or approval.get('executor_checkout_head')!=receipt['executor']['head']
            or approval.get('runtime_sha256')!=receipt['execution']['runtime_sha256']
            or approval.get('g_id')!=receipt['execution']['g_id'] or approval.get('models')!=['Qwen35']):
        raise ValueError('B actual approval does not match this conditionally approved package')
    for key,cap in [('max_physical_calls',550),('max_gpu_seconds',10000),('max_model_loads',2)]:
        v=approval.get(key,cap)
        if not isinstance(v,(int,float)) or not 0<v<=cap:raise ValueError('approval cap outside approved scope')
    refs=approval['prerun_receipts'];rr={}
    for side in ('a','b'):
        ref=refs[side]
        if sha_file(ref['path'])!=ref['sha256']:raise ValueError('pre-run receipt hash changed')
        rr[side]=read(ref['path'])
    if refs['a']['sha256']!=A_receipt_sha:raise ValueError('approval reused different A receipt')
    b=rr['b']
    if (b.get('side')!='B' or b.get('executor',{}).get('head')!=receipt['executor']['head']
            or b.get('execution',{}).get('manifest_sha256')!=digest(manifest)
            or b.get('data',{}).get('bundle_sha256')!=receipt['data']['bundle_sha256']):
        raise ValueError('B receipt does not concur on the actual common package')
    # B can bind the policy directly, or bind the entire A receipt containing it.
    if not {receipt['evaluation']['policy_sha256'],A_receipt_sha}&set(values(b)):
        raise ValueError('B receipt has not bound the frozen A evaluation')
    return rr


def check_model_ledger(run_root,raw,manifest,approval,receipts):
    if not (run_root/'model').is_dir():raise ValueError('no raw model ledger')
    ledger=Ledger(run_root/'model',manifest_sha256=digest(manifest))
    if ledger.prev!=raw['ledger_head_sha256'] or ledger.torn_tail_seen:raise ValueError('raw ledger seal mismatch')
    if any(e.get('plumbing') for e in ledger.events):raise ValueError('plumbing in model ledger')
    starts=[e for e in ledger.events if e['event']=='ATTEMPT_START']
    admits=[e for e in ledger.events if e['event']=='ADMISSION']
    verified=[e for e in ledger.events if e['event']=='MODEL_BYTES_VERIFIED']
    if not admits and not starts:return dict(pre_admission_failure=True,physical_attempts=0,ledger_head=ledger.prev)
    if not admits or not verified:raise ValueError('model admission/file-byte verification missing')
    for e in admits:
        if (e['approval_sha256']!=digest(approval) or e['executor_head']!=manifest['executor_checkout_head']
                or e['runtime_sha256']!=digest(manifest['runtime']) or e['bundle_sha256']!=manifest['bundle']['sha256']):
            raise ValueError('actual admission differs from expected identities')
    if any(e['files']!=manifest['bindings']['Qwen35']['files_sha256'] for e in verified):
        raise ValueError('actual model file SHA receipt differs from frozen inventory')
    first_start=min((e['utc'] for e in ledger.events if e['event'] in ('ADMISSION','LOAD_START')),default=None)
    if first_start:
        for side,r in receipts.items():
            if datetime.datetime.fromisoformat(r['utc'].replace('Z','+00:00'))>datetime.datetime.fromisoformat(first_start.replace('Z','+00:00')):
                raise ValueError(side+' receipt postdates execution; do not back-sign')
    positions={p['position']:p for p in manifest['positions']};seen=set()
    for e in starts:
        p=positions.get(e['logical_id'])
        if p is None:raise ValueError('attempt outside frozen logical positions')
        mid=e['model_input_sha256']
        if p['mode']=='static' and mid!=p['model_input_sha256']:raise ValueError('static request identity changed')
        if p['mode']=='candidates' and mid not in p['candidates']:raise ValueError('selector final input outside frozen alternatives')
        expected='naasys:'+digest(dict(version='naa-system-run-v1',position=e['logical_id'],model_input=mid))
        if e['request_sha256']!=expected:raise ValueError('physical request identity changed')
        seen.add(e['logical_id'])
    return dict(pre_admission_failure=False,physical_attempts=len(starts),logical_positions_attempted=len(seen),
        ledger_head=ledger.prev,model_inventory_records=len(verified),model_files=len(verified[0]['files']),
        model_files_rehashed_by_B=True,A_rehashed_weights_again=False,
        dynamic_input_scope='own-arm provenance/actual persisted bytes checked by frozen adapter/scorer; full dynamic wire not independently replayed')


def execute(config,out):
    receipt,manifest=validate_scope(config);marker=read(config['sealed_event'])
    if marker.get('export_rc',0)!=0:raise ValueError('B final export failed; preserve B failure and do not read unfinished output')
    export=Path(marker['export']).resolve();run_root=Path(marker.get('run_root',export.parent)).resolve()
    raw=read(export/'EXPORT_SUMMARY.json')
    if not raw['final'] or raw['result_kind']!='model':raise ValueError('final real-model event required')
    if raw['manifest_sha256']!=digest(manifest) or raw['bundle_sha256']!=receipt['data']['bundle_sha256']:
        raise ValueError('sealed run differs from approved common package')
    approval_path=find_approval(marker,run_root);approval=read(approval_path)
    receipts=check_prerun(approval,receipt,manifest,config['A_receipt_sha256'])
    identity=check_model_ledger(run_root,raw,manifest,approval,receipts)
    write_json(out/'RUN_IDENTITY_CHECK.json',identity)
    if identity['pre_admission_failure']:
        write_json(out/'PRE_ADMISSION_FAILURE.json',dict(planned_terminal=408,planned_control=96,physical_attempts=0,
            semantic_success='unknown',model_capability_results=False,raw_export_sha256=sha_file(export/'EXPORT_SUMMARY.json'),
            note='Execution stopped before model admission; no automatic restart and no conversion to wrong answers.'))
        return 'pre_admission_failure_retained'
    code=Path(config['scorer_root']);py=config['python'];env={**os.environ,'CUDA_VISIBLE_DEVICES':'','PYTHONDONTWRITEBYTECODE':'1',
        'PYTHONNOUSERSITE':'1','PYTHONPATH':str(code/'project/src'),'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'}
    def call(name,args):
        with (out/(name+'.log')).open('x') as log:
            r=subprocess.run([py,'-B',*args],cwd=code,env=env,stdout=log,stderr=subprocess.STDOUT)
        if r.returncode:raise RuntimeError(name+' failed; original inputs and log retained')
    normalized=out/'sealed';scored=out/'score';analysis=out/'analysis'
    call('adapt',[str(code/'project/scripts/need_aware/adapt_system_export.py'),'--material',config['material'],
        '--bundle',config['bundle'],'--manifest-dir',config['manifest'],'--run-root',str(run_root),'--export',str(export),
        '--approval',str(approval_path),'--out',str(normalized)])
    call('score',[str(code/'project/scripts/need_aware/score_system_v2.py'),'--material',config['material'],
        '--sealed',str(normalized),'--out',str(scored)])
    call('analysis',[config['analysis_script'],'--material',config['material'],'--sealed',str(normalized),
        '--score',str(scored),'--out',str(analysis)])
    write_json(out/'EVALUATION_DONE.json',dict(utc=now(),result_kind='model',status='sealed_scored_semantic_review_pending',
        scope='Frozen deterministic source/scoring/cost report complete; actual help remains unknown where not reviewed.',
        raw_export_sha256=sha_file(export/'EXPORT_SUMMARY.json'),normalized_seal_sha256=sha_file(normalized/'EXPORT_SUMMARY.json'),
        score_sha256=sha_file(scored/'SUMMARY.json'),analysis_sha256=sha_file(analysis/'SUMMARY.json'),
        blind_packet=str(scored/'blind60.private.jsonl'),policy_sha256=receipt['evaluation']['policy_sha256'],
        training_route='U2/U3 closed; no reconstruction or training application',no_new_model_calls=True))
    return 'sealed_scored_semantic_review_pending'


def main(a):
    os.umask(0o077);config=read(a.config);root=Path(config['output_root']);root.mkdir(parents=True,exist_ok=True)
    lock=(root/'WATCHER.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def status(state,**kw):
        obj=dict(utc=now(),pid=os.getpid(),status=state,**kw);temp=root/'STATUS.tmp'
        temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');temp.replace(root/'STATUS.json')
        with (root/'EVENTS.jsonl').open('a') as f:f.write(json.dumps(obj,ensure_ascii=False)+'\n')
    validate_scope(config);status('waiting_for_final_seal',event=config['sealed_event'],model_calls=0,
        scope='CPU watcher only; B owns approved GPU; no intermediate result reads')
    until=time.monotonic()+a.max_wait_seconds
    while not Path(config['sealed_event']).exists():
        if time.monotonic()>=until:status('waiting_window_elapsed',no_model_calls=True);return
        time.sleep(a.poll_seconds)
    # A shell heredoc may briefly expose an incomplete marker. Wait for a complete JSON object.
    for _ in range(3):
        try:read(config['sealed_event']);break
        except json.JSONDecodeError:time.sleep(2)
    event_hash=sha_file(config['sealed_event']);run=root/('seal-'+event_hash[:16])
    if run.exists():raise FileExistsError('event already processed; never overwrite scores')
    run.mkdir();status('processing_final_seal',event_sha256=event_hash,output=str(run))
    try:
        outcome=execute(config,run);status(outcome,output=str(run))
        write_json(config['completion_event'],dict(utc=now(),status=outcome,output=str(run),
            only_frozen_evaluation=True,no_new_model_calls=True,independent_human_review_not_claimed=True))
    except Exception as exc:
        write_json(run/'ERROR.json',dict(utc=now(),error=type(exc).__name__+': '+str(exc),
            trace=traceback.format_exc(),original_assets_preserved=True,no_model_restart=True))
        status('evaluation_error_retained',output=str(run),error=str(exc))
        write_json(config['completion_event'],dict(utc=now(),status='evaluation_error_retained',output=str(run),
            no_model_restart=True,error=str(exc)))
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--poll-seconds',type=int,default=60)
    p.add_argument('--max-wait-seconds',type=int,default=172800);main(p.parse_args())
