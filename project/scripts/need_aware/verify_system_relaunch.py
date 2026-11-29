#!/usr/bin/env python3
"""Bounded A CPU check for the 2026-11-29 decode repair; no inference, approval or scoring.
Keeps the original technical failure and all frozen research/evaluation bytes intact.
"""
import argparse,copy,datetime,json,os,subprocess
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.runtime.authorization import executor_clean
from metacom_pm.need_aware.runtime.ledger import Ledger

FIX='535d00e08931ef92759bd537c1bf8440a09739d4'
NEW_MANIFEST='b25120928c7323792849250e84cde5717d706107330e521a547c3e9102f777e2'
OLD_MANIFEST='b268c0490bd6c7b9f79b2a5388a1fb428381431045eaa79d419986383b68550e'
OLD_A_SHA='010061807d195ffb102ed9cce3d723a3ec45a301b2d1b8de09affc416cfa4a47'
REMAINING=dict(max_physical_calls=544,max_gpu_seconds=9859.,per_model_gpu_seconds=9859.,
               max_model_loads_per_model=1,max_retries_total=40)
RUN_PATH=['project/scripts/need_aware/naa_system.py','project/src/metacom_pm/need_aware/runtime/backend.py',
          'project/src/metacom_pm/need_aware/runtime/hf_worker.py']
def read(p):return json.loads(Path(p).read_text())
def git(root,*args):return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
def require(ok,message):
    if not ok:raise ValueError(message)


def compare_manifests(old,new):
    allowed={'utc','executor_checkout_head','caps','scope_sha256'}
    require(set(old)==set(new),'manifest schema changed')
    unchanged=[k for k in sorted(old) if k not in allowed]
    require(all(old[k]==new[k] for k in unchanged),'frozen task/input/binding/decode/runtime changed')
    require(new['caps']==dict(old['caps'],**REMAINING),'remaining caps differ or unrelated guard changed')
    require(len(new['positions'])==504 and len({p['position'] for p in new['positions']})==504,'504 distinct positions required')
    require(new['scope_sha256']==digest({k:new[k] for k in ('positions_sha256','model_order','caps','versions')}),'scope hash mismatch')
    return dict(unchanged_fields=unchanged,positions=504,
        differences={k:dict(before=old[k],after=new[k]) for k in sorted(allowed) if old[k]!=new[k]})


def run(a):
    os.umask(0o077);out=Path(a.out)
    require(not out.exists(),'new immutable output directory required')
    oldp=Path(a.old_A_receipt);old=read(oldp)
    require(sha_file(oldp)==OLD_A_SHA,'original A receipt changed')
    handoff=read(a.B_handoff);bref=handoff['b_receipt'];bp=Path(bref['path'])
    require(sha_file(bp)==bref['sha256'],'B receipt hash mismatch');b=read(bp)
    require(b['side']=='B' and b['executor']['head']==FIX,'wrong B/fix identity')
    executor=Path(b['executor']['worktree']);require(git(executor,'rev-parse','HEAD')==FIX,'executor HEAD')
    clean=executor_clean(executor);require(clean['clean'],'executor not clean')
    fixfiles=git(executor,'diff-tree','--no-commit-id','--name-only','-r',FIX).splitlines()
    require(sorted(fixfiles)==sorted([*RUN_PATH,'project/tests/test_need_aware_system_decode.py']),'fix touched other files')
    delta=git(executor,'diff','--name-only',old['executor']['head'],FIX,'--','project/src','project/scripts').splitlines()
    active=[f for f in delta if f.startswith('project/src/') or f.endswith('/naa_system.py')]
    require(sorted(active)==RUN_PATH,'other execution-path changes')
    olddir=Path(old['execution']['manifest']);newdir=Path(b['execution']['manifest'])
    om=read(olddir/'MANIFEST.json');nm=read(newdir/'MANIFEST.json')
    require(digest(om)==OLD_MANIFEST and digest(nm)==NEW_MANIFEST==b['execution']['manifest_sha256'],'manifest identities')
    comparison=compare_manifests(om,nm);require(nm['executor_checkout_head']==FIX,'manifest executor')
    for directory,m in ((olddir,om),(newdir,nm)):
        require(sha_file(directory/m['positions_file'])==m['positions_sha256'],'positions bytes')
    require((olddir/om['positions_file']).read_bytes()==(newdir/nm['positions_file']).read_bytes(),'full positions not identical')
    require(sha_file(newdir/'MANIFEST.json')==b['execution']['manifest_file_sha256'],'B manifest file hash')
    # A's CPU evaluator has a separate environment. Inspect the manifest's actual
    # executor interpreter/packages without loading weights or querying devices.
    env={**os.environ,'CUDA_VISIBLE_DEVICES':'','PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1',
         'PYTHONPATH':str(executor/'project/src')}
    rt=json.loads(subprocess.check_output([nm['runtime']['python_executable'],'-B','-c',
        'import json; from metacom_pm.need_aware.runtime.authorization import runtime_identity; print(json.dumps(runtime_identity()))'],
        cwd=executor,env=env,text=True))
    require(digest(rt)==digest(nm['runtime'])==b['execution']['runtime_sha256'],'actual executor runtime differs')
    require(b['data']['bundle_sha256']==old['data']['bundle_sha256']==nm['bundle']['sha256'],'bundle binding')
    bundle=Path(old['data']['bundle']);require(sha_file(bundle/'BUNDLE.json')==old['data']['bundle_sha256'],'bundle bytes')
    for name,h in read(bundle/'BUNDLE.json')['files_sha256'].items():require(sha_file(bundle/name)==h,'bundle file changed')
    material=Path(old['data']['material']);require(sha_file(material/'FREEZE.json')==old['data']['material_freeze_sha256'],'material freeze')
    for name,h in read(material/'FREEZE.json')['artifacts'].items():require(sha_file(material/name)==h,'task/evaluation material changed')
    require(digest(read(material/'evaluation/POLICY.json'))==old['evaluation']['policy_sha256']==b['evaluation']['policy_sha256'],'policy changed')
    scorer=Path(a.scorer_root);require(git(scorer,'rev-parse','HEAD')==old['evaluation']['scorer_head'],'scorer head')
    require(executor_clean(scorer)['clean'],'scorer tree not clean')
    for name,h in old['evaluation']['files_sha256'].items():require(sha_file(scorer/name)==h,'frozen scorer changed')
    for name in ('joint_check','sandbox_canary'):
        ref=b['b_verified'][name];require(sha_file(ref['path'])==ref['sha256'],'B check changed')
        require(read(ref['path'])['passed'] is True,'B check failed')

    # Original failure: cost and identity only, no reading/scoring the three reply texts.
    first=b['first_launch'];root=Path(first['run_root']);export=root/'export';raw=read(export/'EXPORT_SUMMARY.json')
    note=read(first['stop_note']['path'])
    require(sha_file(first['stop_note']['path'])==first['stop_note']['sha256'],'stop note hash')
    require(sha_file(export/'EXPORT_SUMMARY.json')==note['refers_to']['export_summary_sha256'],'original seal changed')
    require(sha_file(export/'COST_RECEIPT.json')==first['cost_receipt_sha256']==raw['cost_receipt_sha256'],'original cost changed')
    require(raw['manifest_sha256']==OLD_MANIFEST and raw['result_kind']=='model' and raw['final'],'original seal identity')
    ledger=Ledger(root/'model',manifest_sha256=OLD_MANIFEST)
    require(ledger.prev==raw['ledger_head_sha256'] and not ledger.torn_tail_seen,'original ledger chain')
    require(raw['statuses']=={'completed':3,'not_executed':405},'first launch status differs')
    cost=dict(physical_attempts=ledger.physical_calls(),gpu_wall_including_load_teardown=ledger.gpu_seconds(),
              model_loads=sum(ledger.model_loads().values()))
    require(cost['physical_attempts']==6 and cost['model_loads']==1 and 140<cost['gpu_wall_including_load_teardown']<141,'first launch consumption differs')
    cr=read(export/'COST_RECEIPT.json')
    require(cr['physical_calls']==6 and cr['failures']==3 and round(cost['gpu_wall_including_load_teardown'],1)==cr['gpu_seconds_total'],'raw cost not backed by ledger')
    require(cost['gpu_wall_including_load_teardown']+9859<=10000,'remaining time exceeds total')
    sources=[export/'EXPORT_SUMMARY.json',export/'COST_RECEIPT.json',root/'LAUNCH.json',Path(first['stop_note']['path']),
             *sorted((root/'model').glob('LEDGER.*.jsonl'))]
    for entry in [*raw['files'].values(),raw['episodes']]:
        p=export/entry['path'];require(sha_file(p)==entry['sha256'],'original output bytes changed');sources.append(p)
    old_auto=Path(a.old_automation_root)
    sources.extend(p for p in old_auto.rglob('*') if p.is_file())
    prior=dict(protocol='naa-first-system-launch-technical-only-v1',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        export=str(export),manifest_sha256=OLD_MANIFEST,completed_replies=3,cost=cost,
        include_in_scientific_comparisons=False,merge_outputs_with_relaunch=False,
        old_automatic_report='Retained, superseded for interpretation: automation finished before B STOPPED notice; not a main scientific result.',
        source_files_sha256={str(p):sha_file(p) for p in sources})
    write_json(out/'FIRST_LAUNCH_TECHNICAL_ONLY.json',prior)
    report=dict(passed=True,fix=FIX,executor_clean=clean,fix_files=fixfiles,active_run_path_changes=active,
        manifest_comparison=comparison,old_manifest=OLD_MANIFEST,new_manifest=NEW_MANIFEST,
        runtime_sha256=digest(nm['runtime']),frozen_scorer_head=old['evaluation']['scorer_head'],
        frozen_scorer_files_sha256=old['evaluation']['files_sha256'],policy_sha256=old['evaluation']['policy_sha256'],
        bundle_sha256=old['data']['bundle_sha256'],first_launch_cost=cost,
        previous_waiter_pid=read(old_auto/'LAUNCH.json')['pid'],previous_waiter_process_present=Path('/proc/'+str(read(old_auto/'LAUNCH.json')['pid'])).exists(),
        no_model_calls=True,training_route='closed')
    write_json(out/'A_RELAUNCH_CHECK.json',report)
    receipt=dict(protocol='naa-system-prerun-receipt-v1',side='A',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        prepared_by='Codex A; CPU verification; not a researcher or independent human signature',
        accepted_cpu_material_and_evaluation=True,gpu_authorized_by_this_receipt=False,training_authorized=False,
        researcher_conditional_approval='Current researcher instruction explicitly permits B launch after this receipt; no further researcher approval required.',
        original_A_receipt=dict(path=str(oldp),sha256=OLD_A_SHA),B_receipt=bref,
        executor=b['executor'],data=copy.deepcopy(old['data']),evaluation=copy.deepcopy(old['evaluation']),
        execution=dict(manifest=str(newdir),manifest_sha256=NEW_MANIFEST,manifest_file_sha256=sha_file(newdir/'MANIFEST.json'),
            caps_in_manifest=nm['caps'],runtime_sha256=digest(nm['runtime']),g_id=nm['bindings']['Qwen35']['g_id']),
        checks=dict(path=str(out/'A_RELAUNCH_CHECK.json'),sha256=sha_file(out/'A_RELAUNCH_CHECK.json')),
        prior_technical_run=dict(path=str(out/'FIRST_LAUNCH_TECHNICAL_ONLY.json'),sha256=sha_file(out/'FIRST_LAUNCH_TECHNICAL_ONLY.json')))
    write_json(out/'A_PRERUN_RECEIPT.joint2.json',receipt)
    print(json.dumps(dict(passed=True,new_manifest=NEW_MANIFEST,receipt=str(out/'A_PRERUN_RECEIPT.joint2.json'),
        receipt_sha256=sha_file(out/'A_PRERUN_RECEIPT.joint2.json'),cost=cost)))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('old-A-receipt','B-handoff','scorer-root','old-automation-root','out'):p.add_argument('--'+k,required=True)
    run(p.parse_args())
