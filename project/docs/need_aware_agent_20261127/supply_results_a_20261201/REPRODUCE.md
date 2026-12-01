# 本轮结果复算

逐条语义判断是本轮实际 AI 辅助审查记录，不能由算术程序创造。下列第二块复用原 validate_rating 检查全部19条，并逐字段确认6条旧判断未改。unknown界限是描述性界限，不是置信区间。

原实验、执行器和评分器均不改。以下是实际执行的 CPU 分析命令；仅生成本目录的新分析 JSON。需本机受保护的封存原件。普通公开复核可直接使用逐条评分和统计 JSON，不需要发布原始对话。

工作目录为 A 仓库根目录；解释器 `/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python`。设置 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src:project/scripts/need_aware CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1`。

## 封存来源、账本及成本复算

```python
import json, hashlib, statistics
from pathlib import Path
from collections import Counter, defaultdict
import supply_diagnostic_b as B
from accept_supply_diagnostic_a import envelope, bound
from metacom_pm.need_aware.data.contracts import digest, text_hash
R=Path.cwd()
P=Path('/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2')
E=Path('/opt/tokkio-data0/naa/20261129/handoff/B_SUPPLY_DIAGNOSTIC_SEALED_FOR_A.json')
OUT=R/'project/docs/need_aware_agent_20261127/supply_results_a_20261201'
OUT.mkdir(exist_ok=True)
read=lambda p:json.loads(Path(p).read_text())
jl=lambda p:[json.loads(s) for s in Path(p).read_text().splitlines() if s.strip()]
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
ref=lambda p:dict(path=str(p),sha256=sha(p))
dump=lambda n,x:(OUT/n).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
ev=read(E); md=Path(ev['manifest']['path']).parent
expected=B.expected_receipt(md)
assert envelope(ev,expected,kind='model')=='sealed_for_semantic_review'
assert ev['execution_head']=='561ce4009d2279d7b79d1f31981ab387a1e313c4'
ex=read(bound(ev['export_summary']))
for f in ex['files'].values():bound(f)
bound(ev['approval']); bound(ev['b_technical_verify'])
rows=jl(ev['bundle']['path']); outputs=jl(ex['files']['outputs']['path'])
events=jl(ev['ledger']['path'])
assert outputs==B.collect(rows,events,result_kind='model',run_id=ev['run_id'])
a={x['material_position_id']:x for x in jl(P/'runtime/requests13.private.jsonl')}
assert len(rows)==len(outputs)==len(a)==13
prev=None
for i,e in enumerate(events):
    assert e['seq']==i and e['previous_event_sha256']==prev
    assert e['manifest_sha256']==ev['manifest']['canonical_sha256']
    assert digest({k:v for k,v in e.items() if k!='event_sha256'})==e['event_sha256']
    prev=e['event_sha256']
for r,o in zip(rows,outputs):
    assert B.a_row(r)==a[r['material_position_id']]
    assert o['request_sha256']==r['logical_request_sha256']
    assert o['model_input_sha256']==r['model_input_sha256']
    assert o['output_sha256']==text_hash(o['output'])
    assert o['result_kind']=='model' and o['status']=='completed'
    assert o['finish_reason']=='eos' and not o['length_stop']
starts=[e for e in events if e['event']=='ATTEMPT_START']
results=[e for e in events if e['event']=='ATTEMPT_RESULT']
assert all(e['plumbing'] is False for e in results)
counts=Counter(e['request_sha256'] for e in starts)
sessions=[e for e in events if e['event']=='MODEL_SESSION_END']
loads=[e for e in events if e['event']=='LOAD_START']
wall=sum(e['session_elapsed_s'] for e in sessions)
load=sum(e['session_elapsed_s'] for e in events if e['event'] in ['LOAD_OK','LOAD_FAILED'])
gen=sum(e['generation_ns'] for e in results)/1e9
tear=sum(e['teardown_s'] for e in sessions)
technical=dict(physical_attempts=len(starts),technical_retries=sum(n-1 for n in counts.values()),
    model_loads=len(loads),gpu_wall_s=round(wall,3))
cost=read(ev['resource_receipt']['path'])
assert technical==cost['actual']
assert sum(e['input_tokens'] for e in results)==cost['tokens']['input_total']==36562
assert sum(e['output_tokens'] for e in results)==cost['tokens']['output_total']==2199
assert not [e for e in events if e['event'] in ['ATTEMPT_FAILED','ATTEMPT_INVALID','STOP']]
columns=['material_position_id','position_id','arm','diagnostic_only','exec_order','request_sha256',
 'model_input_sha256','output_sha256','input_tokens','output_tokens','generation_ns','first_token_latency_ns','terminal_ns','finish_reason']
calls=[{k:o[k] for k in columns} for o in outputs]
byarm={}
for arm in dict.fromkeys(o['arm'] for o in outputs):
    xx=[o for o in outputs if o['arm']==arm]
    byarm[arm]=dict(calls=len(xx),input_tokens=sum(x['input_tokens'] for x in xx),
        output_tokens=sum(x['output_tokens'] for x in xx))
    for field in ['generation_ns','first_token_latency_ns','terminal_ns']:
        values=[x[field]/1e9 for x in xx]
        byarm[arm][field.replace('_ns','_s')]=dict(total=sum(values),mean=statistics.mean(values),
            median=statistics.median(values),min=min(values),max=max(values))
oldpath=Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1/seal-75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f/ARITHMETIC.json')
old=read(oldpath)
oldreply=[dict(position_id=x['chain'].replace('state-regression:p4-subject','subject_constraint').replace('state-regression:p4-update','preference_change')+':reply:'+str(x['turn']),
    reply_sha256=x['reply_sha256'],calls=x['calls'],timing_ns=x['timing_ns']) for x in old['cells']]
oldwriters=[{k:x[k] for k in ['position','phase','new','timing_ns']} for x in old['writers']]
wgroups={}
for name,positions in dict(subject_initial=['W04'],online_updates_before_selected_replies=['W05','W06','W22','W23'],
                            after_last_selected_reply=['W07'],other_withdrawal_chain=['W38','W39']).items():
    xx=[x for x in oldwriters if x['position'] in positions]
    assert len(xx)==len(positions)
    wgroups[name]=dict(positions=positions,input_tokens=sum(x['new']['input_tokens'] for x in xx),
        output_tokens=sum(x['new']['output_tokens'] for x in xx),
        generation_s=sum(x['new']['generation_ns'] for x in xx)/1e9,
        call_wall_s=sum(x['timing_ns']['call_wall'] for x in xx)/1e9,
        persist_s=sum(x['timing_ns']['persist'] for x in xx)/1e9,
        transition_s=sum(x['timing_ns']['transition'] for x in xx)/1e9)
summary=read(P/'SUMMARY.json')
cpu=dict(bge_encoder_load_s=summary['bge_encoder_load_ns']/1e9,
    reads=[dict(position_id=x['position_id'],read_s=x['b1_read_ns']/1e9,delivered=x['b1_delivered'],
        eligible=x['b1_eligible'],raw_tokens=x['b1_tokens']) for x in summary['positions']],
    all_reads_s=sum(x['b1_read_ns'] for x in summary['positions'])/1e9,
    existing_corpus_embedding_build_s=None, direct_source_packing_separate_s=None,
    note='Actual offline A CPU elapsed. Read includes query/new-live-vector encoding and pack. Existing corpus vectors reused; no new online measurement. First lazy forward in T26/2 is included, not subtracted.')
evidence=[]
for x in a.values():
    for s in x['source_records']:
        assert text_hash(s['original_text'])==s['original_text_sha256']
        evidence.append(dict(material_position_id=x['material_position_id'],unit_id=s['unit_id'],
            order=s['order'],speaker=s['speaker'],original_text_sha256=s['original_text_sha256'],coordinates=s['coordinates']))
sources=[E,Path(ev['manifest']['path']),Path(ev['bundle']['path']),Path(ev['export_summary']['path']),
    Path(ev['ledger']['path']),Path(ev['resource_receipt']['path']),Path(ex['files']['outputs']['path']),oldpath,
    P/'FREEZE.json',P/'SUMMARY.json',P/'PROVENANCE.json',P/'evaluation/POLICY.json',
    P/'evaluation/contracts6.private.jsonl',P/'evaluation/reused6.private.jsonl',P/'runtime/contexts6.private.jsonl',
    P/'runtime/requests13.private.jsonl',P/'runtime/base_subject_constraint.private.json',P/'runtime/base_preference_change.private.json']
policy=read(P/'evaluation/POLICY.json')
assert sha(policy['scorer']['path'])==policy['scorer']['sha256']
assert sha(policy['original_reviews']['path'])==policy['original_reviews']['sha256']
dump('PROVENANCE.json',dict(protocol='naa-supply-results-source-v1',run_id=ev['run_id'],execution_head=ev['execution_head'],
    files=[ref(p) for p in sources],scorer=policy['scorer'],original_reviews=policy['original_reviews'],
    checks=dict(seal_and_files=True,ledger_hash_chain=len(events),export_replayed=13,exact_a_rows=13,
        model_kind_only=True,six_old_reviews_source_unchanged=True,policy_unchanged=True),
    review='Single AI-assisted, unblinded Codex A / OpenAI assistant; no independent human reviewer.'))
dump('ARITHMETIC.json',dict(protocol='naa-supply-results-arithmetic-v1',run_id=ev['run_id'],
    technical=technical,new_calls=calls,new_by_arm=byarm,
    new_session=dict(gpu_wall_s=wall,load_s=load,generation_s=gen,teardown_s=tear,other_s=wall-load-gen-tear,
        model_byte_verification_cpu_s=next(e['cpu_seconds'] for e in events if e['event']=='MODEL_BYTES_VERIFIED')),
    b1_cpu=cpu,old_pilot=dict(source=ref(oldpath),full_pilot_cost=old['cost'],reply_calls=oldreply,
        writer_calls=oldwriters,writer_groups=wgroups,
        boundary='Historical 8 Writer+6 Controller+6 reply pilot, not all charged to the 6 replayed positions. Movie initialization is inherited empty state with five old gaps; its historical construction is not free or newly measured. Call wall includes first load; never sum overlapping clocks.'),
    warmup='Keep raw times. First CO TTFT 33.810s and first 8k B1 TTFT 9.548s (B attributes roughly 8s to new-length warm-up) are observed, but isolated warm-up time was not measured. No estimated subtraction.',
    end_to_end='New terminal_ns is Generator supervisor latency only; no Writer/Controller and B1 supplied offline. Not full Agent/UI latency.'))
dump('DELIVERED_SOURCE_INDEX.json',evidence)
print(json.dumps(dict(technical=technical,new_by_arm=byarm,cpu=cpu,writer_groups=wgroups),ensure_ascii=False,indent=2))
```

## 固定评分器与同题统计复算

```python
import json,hashlib
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating,DIMENSIONS
D=Path('project/docs/need_aware_agent_20261127/supply_results_a_20261201')
M=Path('/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2')
read=lambda p:json.loads(Path(p).read_text())
jl=lambda p:[json.loads(s) for s in Path(p).read_text().splitlines()]
reviews=read(D/'REVIEWS19.json');rows=reviews['rows'];policy=read(M/'evaluation/POLICY.json')
ev=read('/opt/tokkio-data0/naa/20261129/handoff/B_SUPPLY_DIAGNOSTIC_SEALED_FOR_A.json')
ex=read(ev['export_summary']['path']);outputs={x['material_position_id']:x for x in jl(ex['files']['outputs']['path'])}
old={x['position_id']:x for x in jl(M/'evaluation/reused6.private.jsonl')}
assert hashlib.sha256(Path(policy['scorer']['path']).read_bytes()).hexdigest()==policy['scorer']['sha256']
assert hashlib.sha256((M/'evaluation/POLICY.json').read_bytes()).hexdigest()==reviews['policy_sha256']
for r in rows:
    if r['reused']:
        source=old[r['position_id']]
        assert r['rating']==source['rating']
        assert digest(r['rating'])==r['original_rating_canonical_sha256']
        text=source['original']['reply']
    else:text=outputs[r['material_position_id']]['output']
    assert validate_rating(r['rating'],text,policy['required_items'])==r['rating']['semantic_success']
assert len(rows)==19 and len({r['material_position_id'] for r in rows})==19
byarm={}
for arm in ['context_only','actual_state_only','fixed_B1','direct_source_reference']:
    rr=[r for r in rows if r['arm']==arm];n=len(rr);counts=Counter(r['rating']['semantic_success'] for r in rr)
    cnt={s:counts[s] for s in ['pass','fail','unknown']}
    byarm[arm]=dict(planned=n,completed=n,reviewed=n,technical_failed=0,timeout=0,not_executed=0,
        completed_unreviewed=0,resolved=cnt['pass']+cnt['fail'],status=cnt,
        planned_success_lower=cnt['pass']/n,planned_success_upper=(cnt['pass']+cnt['unknown'])/n,
        resolved_success=cnt['pass']/(cnt['pass']+cnt['fail']) if cnt['pass']+cnt['fail'] else None,
        dimensions={d:dict(Counter(r['rating']['dimensions'][d]['status'] for r in rr)) for d in DIMENSIONS},
        items={d:dict(Counter(r['rating']['items'][d]['status'] for r in rr)) for d in policy['required_items']},
        by_chain={c:dict(Counter(r['rating']['semantic_success'] for r in rr if r['position_id'].startswith(c+':'))) for c in ['subject_constraint','preference_change']})
pairs=[]
score=lambda x:(0,1) if x=='unknown' else (int(x=='pass'),int(x=='pass'))
for left,right in policy['comparisons']:
    positions=[];repair=regress=resolved=0;lo=hi=0
    for pid in old:
        a=next(r for r in rows if r['position_id']==pid and r['arm']==left)
        b=next(r for r in rows if r['position_id']==pid and r['arm']==right)
        x,y=a['rating']['semantic_success'],b['rating']['semantic_success']
        lx,hx=score(x);ly,hy=score(y);lo+=ly-hx;hi+=hy-lx
        full='unknown' not in (x,y)
        if full:
            resolved+=1;repair+=int(x=='fail' and y=='pass');regress+=int(x=='pass' and y=='fail')
        positions.append(dict(position_id=pid,left=x,right=y,left_cell_id=a['rating']['cell_id'],
            right_cell_id=b['rating']['cell_id'],both_resolved=full,repair=(full and x=='fail' and y=='pass'),
            regression=(full and x=='pass' and y=='fail')))
    pairs.append(dict(left=left,right=right,direction='right minus left',planned=6,completed=6,reviewed=6,
        both_resolved=resolved,repairs=repair,regressions=regress,
        resolved_difference=(repair-regress)/resolved if resolved else None,
        all_six_unknown_difference_bounds=[lo/6,hi/6],status_pairs=positions))
summary=dict(protocol='naa-supply-final-summary-v1',run_id=ev['run_id'],planned_main=18,completed_main=18,
    reviewed_main=18,new_main=12,reused_main=6,separate_reference=1,chains=2,
    independent_human_reviewers=0,new_reviews=13,old_ratings_unchanged=6,
    analysis='Single AI-assisted unblinded exposed-development local diagnostic. No population CI or significance/equivalence inference.',
    by_arm=byarm,pairs=pairs,main_total=dict(Counter(r['rating']['semantic_success'] for r in rows if r['main_comparison'])),
    semantic_truncation=dict(new_eos=13,new_length=0,reused_eos=6,reused_length=0))
(D/'SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(by_arm={k:v['status'] for k,v in byarm.items()},
    pairs=[{k:v for k,v in p.items() if k!='status_pairs'} for p in pairs]),ensure_ascii=False,indent=2))
```

## 仅用公开材料复核算术

此块只需标准Python库。它验证逐条已有判断如何汇总，不产生语义判断，也不能代替前两块的私有原件核对。

```python
import json
from pathlib import Path
from collections import Counter
D=Path('project/docs/need_aware_agent_20261127/supply_results_a_20261201')
read=lambda n:json.loads((D/n).read_text())
rows=read('REVIEWS19.json')['rows'];expected=read('SUMMARY.json');cost=read('ARITHMETIC.json')
assert len(rows)==19 and sum(r['main_comparison'] for r in rows)==18
assert sum(r['reused'] for r in rows)==6
for arm,summary in expected['by_arm'].items():
    rr=[r for r in rows if r['arm']==arm]
    assert len(rr)==summary['planned']==summary['completed']==summary['reviewed']
    assert Counter(r['rating']['semantic_success'] for r in rr)==Counter(summary['status'])
    for r in rr:
        statuses=[v['status'] for v in r['rating']['dimensions'].values()]+[v['status'] for v in r['rating']['items'].values()]
        outcome='fail' if 'fail' in statuses else ('unknown' if 'unknown' in statuses else 'pass')
        assert outcome==r['rating']['semantic_success']
    for d,counts in summary['dimensions'].items():
        assert Counter(r['rating']['dimensions'][d]['status'] for r in rr)==Counter(counts)
for p in expected['pairs']:
    repair=regress=resolved=0;lo=hi=0
    for pair in p['status_pairs']:
        a,b=[next(r for r in rows if r['position_id']==pair['position_id'] and r['arm']==arm)['rating']['semantic_success'] for arm in [p['left'],p['right']]]
        assert a==pair['left'] and b==pair['right']
        low=lambda x:int(x=='pass')
        high=lambda x:int(x!='fail')
        lo+=low(b)-high(a);hi+=high(b)-low(a)
        if 'unknown' not in (a,b):
            resolved+=1;repair+=int(a=='fail' and b=='pass');regress+=int(a=='pass' and b=='fail')
    assert (resolved,repair,regress)==(p['both_resolved'],p['repairs'],p['regressions'])
    assert [lo/6,hi/6]==p['all_six_unknown_difference_bounds']
calls=cost['new_calls']
assert len(calls)==13 and sum(x['input_tokens'] for x in calls)==36562
assert sum(x['output_tokens'] for x in calls)==2199
assert abs(sum(x['generation_ns'] for x in calls)/1e9-cost['new_session']['generation_s'])<1e-9
assert abs(sum(cost['new_session'][x] for x in ['load_s','generation_s','teardown_s','other_s'])-cost['new_session']['gpu_wall_s'])<1e-9
for arm,g in cost['new_by_arm'].items():
    rr=[x for x in calls if x['arm']==arm]
    assert sum(x['input_tokens'] for x in rr)==g['input_tokens']
    assert sum(x['output_tokens'] for x in rr)==g['output_tokens']
assert cost['technical']['technical_retries']==0
print('Public arithmetic verified: 19 rows, 18 main, 6 reused, 3 paired contrasts, 13 new costs. This does not independently validate semantic judgments or private-source fidelity.')
```

实际执行方式：从仓库根目录启动上述CPU解释器，逐一执行本文件的Python代码块。原件复算没有调用backend、模型生成、Writer、Controller或检索；读取的是已封存数据。普通工程和内容核对也确认全部JSON可解析、相对链接存在、19条均具备7维度和2个原合同项，公开文件不包含完整原始回复。
