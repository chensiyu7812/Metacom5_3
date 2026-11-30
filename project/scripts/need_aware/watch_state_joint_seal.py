#!/usr/bin/env python3
"""Deterministic CPU-only receiver for the single frozen state-joint package.

No launcher, GPU call or semantic reviewer. The run ID is derived from the first
hash-chained event in the pre-bound run directory, never trusted from a notice.
"""
import argparse,fcntl,json,os,subprocess,sys,time,traceback
from datetime import datetime,timezone
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.state_delivery import validate_seal_event,verify_file_ref
from metacom_pm.need_aware.runtime.ledger import Ledger


def atomic(path,obj):
    path=Path(path);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    with tmp.open('x') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)


def check_event(cfg,event):
    manifest=json.loads(verify_file_ref(cfg['manifest_ref']).read_text())
    root=Path(cfg['run_root'])/('model' if cfg['result_kind']=='model' else 'plumbing')
    if not root.is_dir() or not list(root.glob('LEDGER.*.jsonl')):raise ValueError('expected run ledger absent')
    ledger=Ledger(root,manifest_sha256=digest(manifest))  # validates every chain link; no append
    if not ledger.events:raise ValueError('empty expected ledger')
    run_id='naa-state-'+cfg['result_kind']+':'+ledger.events[0]['event_sha256'][:24]
    expected=dict(cfg,run_id=run_id)
    path=validate_seal_event(event,expected);head=json.loads(path.read_text())
    for k in ('manifest_sha256','bundle_sha256','material_freeze_sha256','evaluation_overlay_sha256','policy_sha256','run_id','result_kind','final'):
        if head.get(k)!=event.get(k):raise ValueError('event/export mismatch '+k)
    if head['execution_code_sha']!=cfg['execution_head'] or head['ledger_head_sha256']!=ledger.prev:raise ValueError('execution or ledger head mismatch')
    cost=json.loads((path.parent/head['files']['cost']['path']).read_text())
    if cost['gpu_seconds']!=round(ledger.gpu_seconds(),3) or cost['model_loads']!=sum(ledger.model_loads().values()):raise ValueError('cost not derived from expected ledger')
    starts=[e for e in ledger.events if e['event']=='ATTEMPT_START']
    if cost['physical_attempts']!=len(starts):raise ValueError('attempt count differs from ledger')
    return path


def main(a):
    os.umask(0o077);cp=Path(a.config)
    if sha_file(cp)!=a.config_sha256:raise ValueError('receiver configuration changed')
    cfg=json.loads(cp.read_text());state=Path(cfg['state_dir']);state.mkdir(parents=True,exist_ok=True)
    lock=(state/'WATCHER.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=cfg['exec_root'],text=True).strip()!=cfg['execution_head']:raise ValueError('evaluator checkout HEAD changed')
    for key in ('manifest_ref','binding_ref','prior_ratings_ref'):verify_file_ref(cfg[key])
    def status(s,**kw):atomic(state/'STATUS.json',dict(status=s,pid=os.getpid(),utc=datetime.now(timezone.utc).isoformat(),config_sha256=a.config_sha256,**kw))
    deadline=time.monotonic()+cfg['max_wait_seconds'];seen=None
    status('waiting_for_final_seal',event_path=cfg['event_path'],gpu_used=False)
    while time.monotonic()<deadline:
        event_path=Path(cfg['event_path'])
        if event_path.exists() and sha_file(event_path)!=seen:
            seen=sha_file(event_path)
            try:summary=check_event(cfg,json.loads(event_path.read_text()))
            except (ValueError,KeyError,OSError) as exc:
                with (state/'REJECTED_EVENTS.jsonl').open('a') as f:f.write(json.dumps(dict(event_sha256=seen,error=repr(exc)))+'\n')
                status('waiting_for_matching_seal',rejected_event_sha256=seen,error=repr(exc))
            else:
                target=Path(cfg['output_root'])/('seal-'+seen[:16]);status('scoring',output=str(target))
                command=[sys.executable,str(Path(cfg['exec_root'])/'project/scripts/need_aware/score_state_development.py'),
                    '--material',cfg['material'],'--joint-overlay',cfg['overlay'],'--bundle',cfg['bundle'],
                    '--sealed',str(summary.parent),'--binding',cfg['binding_ref']['path'],'--out',str(target),
                    '--expected-kind',cfg['result_kind']]
                if cfg['result_kind']=='model':command+=['--prior-ratings',cfg['prior_ratings_ref']['path']]
                env=dict(os.environ,CUDA_VISIBLE_DEVICES='',PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONPATH=str(Path(cfg['exec_root'])/'project/src'))
                with (state/'SCORER.log').open('a') as log:
                    result=subprocess.run(command,cwd=cfg['exec_root'],env=env,stdout=log,stderr=subprocess.STDOUT)
                if result.returncode:
                    status('scoring_failed',returncode=result.returncode,output=str(target));return 1
                status('sealed_scored_semantic_review_pending' if cfg['result_kind']=='model' else 'plumbing_scored_no_ability_claim',
                    output=str(target),scoring_receipt_sha256=sha_file(target/'SCORING_RECEIPT.json'));return 0
        if a.once:return 0
        time.sleep(cfg['poll_seconds'])
    status('wait_expired_no_model_run_started');return 0


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--config-sha256',required=True);p.add_argument('--once',action='store_true')
    raise SystemExit(main(p.parse_args()))
