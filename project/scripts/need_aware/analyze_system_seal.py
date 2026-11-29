#!/usr/bin/env python3
"""Summarize frozen system scores/costs; never replaces missing semantic review with traces.
Additional views implement the existing fixed-arm, same-task and clustered reporting rules.
"""
import argparse,json,math,os,random
from collections import Counter,defaultdict
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,DIMENSIONS,RESOURCE_ITEMS,paired,quantiles

COMPARISONS=(('PM60','fixed_B1','base_self_select','primary'),
             ('J06_24','fixed_MS_RS','base_self_select','primary'),
             ('J06_24','STOP','fixed_RS','secondary_fixed_skill'),
             ('J06_24','fixed_MS','fixed_MS_RS','secondary_fixed_skill'),
             ('constructed_writeback','fixed_B1_support','base_self_select','persistence'))


def paired_cost(rows,source,control,candidate,metric):
    by={(r['task_id'],r['turn'],r['arm']):r for r in rows if r['source']==source}
    keys=sorted({(r['task_id'],r['turn']) for r in rows if r['source']==source})
    planned=complete=0;values=[];groups=defaultdict(list)
    for tid,turn in keys:
        a,b=by.get((tid,turn,control)),by.get((tid,turn,candidate))
        if a is None or b is None:continue
        planned+=1
        if a['status']!='completed' or b['status']!='completed':continue
        complete+=1;x,y=a.get(metric),b.get(metric)
        if x is None or y is None:continue
        if any(not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in (x,y)):
            raise ValueError('invalid paired cost')
        values.append((x,y));groups[(a['owner'],a['history_family'])].append((x,y))
    def stat(v):
        if not v:return (None,None)
        x=sum(a for a,b in v);y=sum(b for a,b in v)
        return ((y-x)/len(v),1-y/x if x>0 else None)
    delta,reduction=stat(values);ci=None;ratio_ci=None
    if len(groups)>1:
        rng=random.Random(20261129);gg=list(groups.values());boot=[];ratios=[]
        for _ in range(2000):
            sampled=[v for g in rng.choices(gg,k=len(gg)) for v in g];d,r=stat(sampled);boot.append(d)
            if r is not None:ratios.append(r)
        boot.sort();ci=[boot[49],boot[1949]]
        if len(ratios)==2000:ratios.sort();ratio_ci=[ratios[49],ratios[1949]]
    return dict(source=source,control=control,candidate=candidate,metric=metric,planned_pairs=planned,
        complete_pairs=complete,paired_measurements=len(values),missing_pair_measurements=complete-len(values),
        clusters=len(groups),
        control_distribution=quantiles([x for x,y in values]),candidate_distribution=quantiles([y for x,y in values]),
        paired_mean_delta=delta,cluster_ci95_delta=ci,reduction_of_paired_mean=reduction,
        cluster_ci95_reduction=ratio_ci,quality_noninferiority_established=False,
        scope='same-task both completed; total run costs/failures are also retained; internal supervisor timing, not network round trip')


def run(a):
    os.umask(0o077);seal,score,material,out=map(Path,(a.sealed,a.score,a.material,a.out))
    if out.exists():raise FileExistsError('immutable analysis; use new review revision')
    export=json.loads((seal/'EXPORT_SUMMARY.json').read_text());summary=json.loads((score/'SUMMARY.json').read_text())
    if not export['final'] or export['result_kind']!='model' or summary['result_kind']!='model':raise ValueError('real sealed model results only')
    if summary['input_sha256']['seal']!=sha_file(seal/'EXPORT_SUMMARY.json') or summary['input_sha256']['material']!=sha_file(material/'FREEZE.json'):
        raise ValueError('scores not bound to this sealed run/material')
    for entry in export['files'].values():
        if sha_file(seal/entry['path'])!=entry['sha256']:raise ValueError('normalized seal changed')
    rows=jsonl(seal/export['files']['results']['path']);checks=jsonl(score/'checks.private.jsonl')
    by_check={r['cell_id']:r for r in checks};attempts=jsonl(seal/export['files']['attempts']['path'])
    if len(by_check)!=len(rows) or {r['cell_id'] for r in rows}!=set(by_check):raise ValueError('score denominator differs')
    tasks={r['task_id']:r for r in jsonl(material/'runtime/tasks.private.jsonl')}
    tasks.update({r['task_id']:r for r in jsonl(material/'runtime/episodes.private.jsonl')})
    costs=defaultdict(list)
    for x in attempts:costs[x['cell_id']].append(x)
    decisions=[];persistence=[];problems=[]
    for row in rows:
        check=by_check[row['cell_id']];trace=row.get('trace',{});decision=trace.get('decision',{})
        rr=dict(cell_id=row['cell_id'],task_id=row['task_id'],arm=row['arm'],turn=row['turn'],source=check['source'],
            status=row['status'],decision=decision.get('arm'),requested=decision.get('requested'),
            parse_failure=decision.get('parse_failure'),history_read_records=len(trace.get('memory_ids',[])),
            skill_read=bool(trace.get('skill_id')),actual_skill_help=check.get('dimensions',{}).get('skill_execution_quality',{}).get('status','unknown'),
            resource_review=check['resource_review'],physical_attempts=len(costs[row['cell_id']]),
            control_attempts=sum(x['kind']=='control' for x in costs[row['cell_id']]),
            input_tokens_known_sum=sum(x.get('input_tokens') or 0 for x in costs[row['cell_id']]),
            output_tokens_known_sum=sum(x.get('output_tokens') or 0 for x in costs[row['cell_id']]),
            input_tokens_unknown_attempts=sum(x.get('input_tokens') is None for x in costs[row['cell_id']]),
            output_tokens_unknown_attempts=sum(x.get('output_tokens') is None for x in costs[row['cell_id']]))
        decisions.append(rr)
        if check['source']=='constructed_writeback':
            user_record=tasks[row['task_id']]['owner']+':live:0'
            persistence.append(dict(cell_id=row['cell_id'],task_id=row['task_id'],arm=row['arm'],turn=row['turn'],
                status=row['status'],mechanical=check.get('mechanical'),actual_reload=trace.get('reloaded_from_disk'),
                first_user_record_in_longterm_read=user_record in trace.get('memory_ids',[]),
                semantic_success=check['semantic_success'],
                interpretation='Retrieval and reloading do not establish correct use; later recent replies may also carry information.'))
        if row['status']!='completed' or check.get('mechanical',{}).get('provenance_violations') or row.get('truncated') or decision.get('parse_failure'):
            problems.append(dict(cell_id=row['cell_id'],status=row['status'],mechanical=check.get('mechanical'),
                truncated=row.get('truncated'),selector_parse_failure=decision.get('parse_failure'),
                semantic_success=check['semantic_success'],not_automatic_semantic_failure=True))
    pair_reports=[]
    for source,control,candidate,label in COMPARISONS:
        pair_reports.append(dict(kind=label,quality=paired(checks,source,control,candidate),
            costs=[paired_cost(checks,source,control,candidate,k) for k in ('end_to_end_s','first_visible_s')]))
    source_arm={}
    for key in sorted({(x['source'],x['arm']) for x in decisions}):
        rr=[x for x in decisions if (x['source'],x['arm'])==key]
        source_arm['/'.join(key)]=dict(planned=len(rr),decisions=dict(Counter(x['decision'] or 'not_observed' for x in rr)),
            skill_read_count=sum(x['skill_read'] for x in rr),skill_help_status=dict(Counter(x['actual_skill_help'] for x in rr)),
            physical_attempts=sum(x['physical_attempts'] for x in rr),control_attempts=sum(x['control_attempts'] for x in rr),
            input_tokens_known_sum=sum(x['input_tokens_known_sum'] for x in rr),output_tokens_known_sum=sum(x['output_tokens_known_sum'] for x in rr),
            input_tokens_unknown_attempts=sum(x['input_tokens_unknown_attempts'] for x in rr),
            output_tokens_unknown_attempts=sum(x['output_tokens_unknown_attempts'] for x in rr))
    review=[]
    for packet in jsonl(score/'blind60.private.jsonl'):
        spec=packet['evaluation_spec'];items={f'{kind}:{x["id"]}':dict(status='unknown',evidence='')
            for kind in ('personal_fact_references','requirements','prohibitions') for x in spec.get(kind,[])}
        review.append(dict(packet_id=packet['packet_id'],reply_sha256=packet['reply_sha256'],method=None,reviewer_id=None,
            dimensions={k:dict(status='unknown',evidence='') for k in DIMENSIONS},items=items,
            resource_review={k:dict(status='unknown',evidence='',counterfactual_cell_ids=[]) for k in RESOURCE_ITEMS},
            template_only=True,not_a_completed_review=True))
    reviewed=sum(r['reviewed'] for r in checks);unresolved=sum(r['semantic_success']=='unknown' for r in checks)
    report=dict(protocol='naa-system-frozen-result-analysis-v1',run_id=summary['run_id'],result_kind='model',
        fixed_policy_sha256=digest(POLICY),quality_frozen_summary=summary['cells'],paired=pair_reports,
        resource_and_call_counts=source_arm,global_cost=summary['cost'],cost_checks=summary['cost_checks'],
        semantic_reviewed=reviewed,semantic_unknown=unresolved,selected_blind_reply_slots=len(review),
        research_questions={
            'self_selection_vs_fixed':'Use primary matched quality and end-to-end costs together; unknown without sufficient semantic review.',
            'missed_unnecessary_or_misused_resources':'Use actual source traces and frozen resource_review with same-task counterfactuals; invocation frequencies alone do not decide necessity.',
            'RS_actual_help':'Use same-task fixed_RS vs STOP and fixed_MS_RS vs fixed_MS plus actual response criteria; method selection is not demonstrated help.',
            'persistent_update_use':'Use per-turn frozen goals plus original own-arm persisted bytes; reload/retrieval alone is not semantic correctness.',
            'journal_level_evidence':'Development evidence only; preserve negative/missing results. No superiority or noninferiority claim from engineering completion or nonsignificance.'},
        limitations=['No independent human review is fabricated.','J06/persistence are exposed or constructed development; strata proportions are not natural prevalence.',
            'Timing pairs require both completed with observed timing; failed/unexecuted positions remain in the full status/cost report.',
            'No training, retrieval/rule/model redesign or stopping decision is generated from these results.'],
        input_sha256=dict(seal=sha_file(seal/'EXPORT_SUMMARY.json'),scores=sha_file(score/'SUMMARY.json'),checks=sha_file(score/'checks.private.jsonl')))
    write_jsonl(out/'resource_decisions.private.jsonl',decisions);write_jsonl(out/'persistence.private.jsonl',persistence)
    write_jsonl(out/'technical_attribution.private.jsonl',problems);write_jsonl(out/'blind_review_template.private.jsonl',review)
    write_json(out/'SUMMARY.json',report)
    lines=['# 完整 NAA Agent：封存结果自动汇总','',f'运行 `{summary["run_id"]}`；预定 {len(rows)} 个终局。已审语义 {reviewed}，unknown {unresolved}。',
        '','工程完成、来源/写回机械检查和实际语义帮助分别报告。盲审模板仍是未完成审阅，不算真实语义评价。','',
        '| 来源/条件 | 预定 | 完成 | 语义已解决 | 成功/预定下界 | 端到端 P50 | 端到端 P95 |','|---|---:|---:|---:|---:|---:|---:|']
    for key,v in summary['cells'].items():
        lines.append(f'| {key} | {v["planned"]} | {v["completed"]} | {v["resolved"]} | {v["planned_success_lower"]:.3f} | {v["end_to_end_s"]["p50"]} | {v["end_to_end_s"]["p95"]} |')
    lines+=['','完整配对数、修复/退步、聚类区间、unknown界限、资源决定、token/物理尝试及全程GPU成本见 SUMMARY.json。',
        '','尚未审阅的实际帮助质量不会从 trace 或关键词自动推断；真实语义审阅后使用同一冻结评分器生成新的审阅版本，原自动结果保留。']
    (out/'RESULTS_ZH.md').write_text('\n'.join(lines)+'\n')
    write_json(out/'FREEZE.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    print(json.dumps(dict(planned=len(rows),semantic_reviewed=reviewed,semantic_unknown=unresolved,output=str(out))))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('sealed','score','material','out'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
