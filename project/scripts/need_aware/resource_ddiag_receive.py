#!/usr/bin/env python3
"""Receive B's final two-session Ddiag handoff; CPU-only existing scorer.

Wait only for B's queue completion marker, never poll GPU state or partial
accuracy. Keep incomplete/failed cells and structural C/Cn absence explicit.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import time

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file, write_json, write_jsonl
from metacom_pm.need_aware.data.resource_learning import jsonl, new_output
from metacom_pm.need_aware.evaluation.export import read_ledger, predictions_from_ledger
from metacom_pm.need_aware.evaluation.resource_learning import score_rows, summarize
from metacom_pm.need_aware.runtime.ledger import Ledger

ARMS=['diag:'+a for a in ['N','O','B1','E0','C','Cn']]


def receive(b_root, evaluation, out, wait_seconds=0):
    b_root=Path(b_root);evaluation=Path(evaluation);start=time.monotonic()
    score_path=Path(__file__).parents[2]/'src/metacom_pm/need_aware/evaluation/resource_learning.py'
    code_hashes={str(p):sha_file(p) for p in [Path(__file__),score_path]}
    done=b_root/'gpu_queue/DDIAG_DONE';report=b_root/'ddiag_v1/DDIAG_RUN_REPORT.json'
    while not (done.exists() and report.exists()):
        if time.monotonic()-start>=wait_seconds:
            raise RuntimeError('No sealed final two-session Ddiag handoff; no outcome read')
        time.sleep(min(60,max(0.01,wait_seconds-(time.monotonic()-start))))
    assert all(sha_file(p)==h for p,h in code_hashes.items()), 'scoring code changed during wait'
    out=new_output(out);snapshot=out/'input';snapshot.mkdir()
    manifest_path=b_root/'ddiag_v1/manifest_full/MANIFEST.json'
    manifest=json.loads(manifest_path.read_text());assert manifest['counts']['logical_ready']==5792
    assert manifest['counts']['exact_duplicates']==0
    assert sha_file(manifest_path.parent/manifest['requests_file'])==manifest['requests_sha256']
    sources={}
    for path in [manifest_path,report,*sorted((b_root/'ddiag_v1/runs/ddiag-1/model').glob('LEDGER.*.jsonl'))]:
        dest=snapshot/path.name;before=sha_file(path);shutil.copyfile(path,dest)
        assert before==sha_file(path)==sha_file(dest)
        sources[str(path)]=before
    events,tails=read_ledger(snapshot,digest(manifest))
    assert not tails and events[-1]['event']=='RUN_SUMMARY'
    ledger=Ledger(snapshot,manifest_sha256=digest(manifest))
    requests=[dict(r,model_id=manifest['bindings'][r['model_label']]['model_id']) for r in manifest['requests']]
    predictions,run_id=predictions_from_ledger(requests,events,kind='model')
    ev=[r for r in jsonl(evaluation) if r['split']=='diag'];assert len(ev)==500
    assert {r['task_id'] for r in requests}=={r['task_id'] for r in ev}
    completed=ledger.completed();results={};all_scored=[];normalized=[]
    for model in ('Qwen35','G0e'):
        rows=[]
        for p in predictions:
            if p['model_label']!=model:continue
            status=p['status']
            if status=='completed':status='completed'
            elif status=='not_evaluable':status='structural_na'
            elif status=='failed' or (status=='missing' and p['attempt_count']):status='technical_failure'
            elif status=='missing':status='NOT_RUN'
            else:raise ValueError('Unhandled final status: '+status)
            event=completed.get(p['request_sha256'],{})
            rows.append(dict(task_id=p['task_id'],arm_id=p['arm'],status=status,raw_output=p['output'],
                finish_reason=p['finish_reason'],output_tokens=event.get('output_tokens'),
                request_sha256=p['request_sha256'],failure_kind=p['failure_kind'],attempt_count=p['attempt_count']))
        assert len(rows)==3000
        scored=score_rows(rows,ev,ARMS)
        results[model]=summarize(scored,ARMS,comparisons=())
        for row in rows:normalized.append(dict(row,model_label=model))
        for row in scored:all_scored.append(dict(row,model_label=model))
    report_data=dict(protocol='naa-t1-ddiag-real-v1',run_id=run_id,manifest_sha256=digest(manifest),
        models=results,physical_calls=ledger.physical_calls(),gpu_seconds=ledger.gpu_seconds(),
        gpu_seconds_by_model={m:ledger.gpu_seconds(m) for m in ('Qwen35','G0e')},
        final_status=events[-1]['status'],terminal_summaries=[e for e in events if e['event']=='RUN_SUMMARY'],
        failed_attempts=dict(Counter(e['event'] for e in events if e['event'] in {'ATTEMPT_FAILED','ATTEMPT_INVALID','LOAD_FAILED'})),
        final_cell_statuses=dict(Counter(p['model_label']+'|'+p['arm']+'|'+p['status'] for p in predictions)),
        evidence_rule='B original native-render identity; no rerun or material replacement',
        source_semantics='C/Cn locations are not semantic sufficiency gold; Cn change is not proof of conflict resolution',
        formal_test_opened=False,new_gpu_seconds=0,training_executed=False)
    write_jsonl(out/'predictions.private.jsonl',normalized);write_jsonl(out/'scored.private.jsonl',all_scored)
    write_json(out/'RESULT.json',report_data)
    lines=['# T1 Ddiag 实际结果','',
        '固定 500 题/模型；C/Cn 无定位来源的 52 题单列，不按错误混入可执行准确率。',
        '这是 G0 开发诊断，不是学习后效果或正式测试结果。','',
        '| 模型 | 臂 | 正确/已执行 | 准确率 | 格式失败 | 长度截断 | 结构不可评估 | 其他未执行 |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for model in ('Qwen35','G0e'):
        for arm,metrics in results[model]['partitions']['diag']['arms'].items():
            acc=metrics['accuracy_executed'];rate=f'{100*acc:.2f}%' if acc is not None else 'NA'
            lines.append(f"| {model} | {arm} | {metrics['correct_n']}/{metrics['executed_n']} | {rate} | {metrics['format_failure_n']} | {metrics['length_truncated_n']} | {metrics['structural_na_n']} | {metrics['not_run_n']-metrics['structural_na_n']} |")
    lines+=['',f"物理调用 {ledger.physical_calls()}；GPU 账本总秒数 {ledger.gpu_seconds():.3f}；最终状态 {events[-1]['status']}。",'',
        'Cn−C 配对差、按来源簇计算的区间、技术失败与缺失界限见 RESULT.json。',
        'C/Cn 差距不自动证明冲突解决；未对 Direct 坐标作完整语义充分性认证。','']
    (out/'T1_TABLE_ZH.md').write_text('\n'.join(lines))
    write_json(out/'RECEIPT.json',dict(evaluation_sha256=sha_file(evaluation),source_files=sources,
        score_code_sha256=sha_file(score_path),
        adapter_sha256=sha_file(__file__),all_hash_chains_verified=True,formal_test_opened=False))
    write_json(out/'MANIFEST.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in out.rglob('*') if p.is_file()}))
    return report_data


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('b-root','evaluation','out'):p.add_argument('--'+name,required=True)
    p.add_argument('--wait-seconds',type=float,default=0)
    result=receive(**vars(p.parse_args()))
    print(json.dumps({k:result[k] for k in ['final_status','physical_calls','gpu_seconds']}))
