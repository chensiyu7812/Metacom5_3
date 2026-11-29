#!/usr/bin/env python3
"""Unattended CPU-only closure; verifies receipts and writes A acceptance, never runs a model.
Waits for the existing CPU job, never launches or retries it. No research approval is issued.
"""
import argparse,datetime,json,time,subprocess
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.evaluation.system_v2 import POLICY


def run(a):
    joint,material,code=map(Path,(a.joint,a.material,a.scorer_root));deadline=time.monotonic()+a.wait_seconds
    result=joint/'CPU_CLOSURE.json';receipt=joint/'A_PRERUN_RECEIPT.json'
    if result.exists() or receipt.exists():raise FileExistsError('CPU closure already recorded')
    while not (joint/'CPU_DONE.json').exists():
        if time.monotonic()>=deadline:
            write_json(result,dict(status='incomplete',reason='CPU job has no completion marker; no retry or run authorized'))
            return
        time.sleep(30) # unattended machine polling, not an AI interaction
    try:
        done=json.loads((joint/'CPU_DONE.json').read_text())
        if any(done[k]!=0 for k in ('run_exit','export_exit','adapter_exit')) or done['model_calls']!=0:
            raise ValueError('CPU pipeline reported failure')
        ns=joint/'normalized-plumbing';seal=json.loads((ns/'EXPORT_SUMMARY.json').read_text())
        if seal['result_kind']!='plumbing' or not seal['final'] or seal['scope_mismatches']:
            raise ValueError('unexpected CPU output scope/kind')
        for entry in seal['files'].values():
            if sha_file(ns/entry['path'])!=entry['sha256']:raise ValueError('CPU normalized seal changed')
        rows=jsonl(ns/seal['files']['results']['path']);attempts=jsonl(ns/seal['files']['attempts']['path'])
        if len(rows)!=408 or any(r['result_kind']!='plumbing' or r['status']!='completed' for r in rows) or len(attempts)!=504:
            raise ValueError('CPU plan incomplete or unexpected retry')
        manifest=json.loads((joint/'manifest-final/MANIFEST.json').read_text())
        bundle_sha=sha_file(joint/'bundle/BUNDLE.json');material_sha=sha_file(material/'FREEZE.json')
        source=json.loads((joint/'A_BUNDLE_CHECK.json').read_text());sandbox=json.loads((joint/'SANDBOX_CHECK.json').read_text())
        if not source['passed'] or not sandbox['passed'] or source['bundle_sha256']!=bundle_sha or source['material_freeze_sha256']!=material_sha:
            raise ValueError('source/isolation acceptance missing')
        if manifest['bundle']['sha256']!=bundle_sha or seal['material_freeze_sha256']!=material_sha or seal['policy_sha256']!=digest(POLICY):
            raise ValueError('joint material/policy identity differs')
        if seal['manifest_sha256']!=sha_file(joint/'manifest-final/MANIFEST.json'):
            raise ValueError('normalized CPU run used different manifest')
        if sandbox['inside_guards']['head']!=manifest['executor_checkout_head']:
            raise ValueError('sandbox executor differs')
        tests=json.loads((joint/'TEST_RECEIPT.json').read_text())
        if tests['exit_code']!=0 or tests['passed']!=153:raise ValueError('integration tests missing')
        files=['project/src/metacom_pm/need_aware/evaluation/system_v2.py',
            'project/scripts/need_aware/score_system_v2.py','project/scripts/need_aware/adapt_system_export.py',
            'project/scripts/need_aware/close_system_cpu.py','project/scripts/need_aware/check_system_bundle.py']
        current=subprocess.check_output(['git','rev-parse','HEAD'],cwd=code,text=True).strip()
        if current!=a.scorer_head:raise ValueError('A evaluation checkout moved before closure')
        acceptance=dict(protocol='naa-system-prerun-receipt-v1',side='A',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            prepared_by='Codex A; automated CPU closure against A reviewed code and prospective contracts; not an independent human or researcher signature',
            accepted_cpu_material_and_evaluation=True,gpu_authorized=False,training_authorized=False,formal_answers_open=False,
            decision=dict(commit='b4b2fd15a6f06043c4c3f7d1f7d1613afa66b115'),
            executor=dict(head=manifest['executor_checkout_head'],worktree='/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-system-joint'),
            data=dict(bundle=str(joint/'bundle'),bundle_sha256=bundle_sha,material=str(material),material_freeze_sha256=material_sha),
            evaluation=dict(policy_sha256=digest(POLICY),scorer_head=current,files_sha256={f:sha_file(code/f) for f in files},
                blind_pairs=30,semantic_ratings=0,model_results=0),
            execution=dict(manifest=str(joint/'manifest-final'),manifest_sha256=digest(manifest),caps_in_manifest=manifest['caps'],
                runtime_sha256=digest(manifest['runtime']),g_id=manifest['bindings']['Qwen35']['g_id']),
            cpu_acceptance=dict(completed_terminal_positions=408,physical_plumbing_calls=504,tests=153,
                source_canary_sha256=sha_file(joint/'A_BUNDLE_CHECK.json'),sandbox_sha256=sha_file(joint/'SANDBOX_CHECK.json'),
                original_B_prerun_not_reused=True,normalized_seal_sha256=sha_file(ns/'EXPORT_SUMMARY.json')),
            pending=['B must issue its own receipt for this common code/bundle/manifest/evaluation SHA; old sys-v1 receipt is not concurrence.',
                     'Researcher must explicitly authorize this exact GPU scope. No automatic model launch.'])
        write_json(receipt,acceptance)
        write_json(result,dict(status='passed',result_kind='CPU_plumbing_only',receipt=str(receipt),receipt_sha256=sha_file(receipt),model_results=0))
        handoff=Path(a.handoff)
        if handoff.exists():raise FileExistsError('handoff already exists')
        write_json(handoff,dict(protocol='naa-a-system-final-for-b-v1',utc=acceptance['utc'],A_receipt=str(receipt),
            A_receipt_sha256=sha_file(receipt),scorer_head=current,execution=acceptance['execution'],data=acceptance['data'],
            action='B review/co-sign this corrected common package; then one researcher approval. No GPU or training authorized.',
            training='U3 stopped; U2 materials retained with no training request this round'))
    except Exception as exc:
        write_json(result,dict(status='failed',error=type(exc).__name__+': '+str(exc),no_model_launch=True,no_retry=True))
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('joint','material','scorer-root','scorer-head','handoff'):p.add_argument('--'+n,required=True)
    p.add_argument('--wait-seconds',type=int,default=7200);run(p.parse_args())
