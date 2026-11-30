# 本轮结果的只读复算

运行目录为本次 A 工作树；代码仍使用事前冻结实现，没有修改。以下命令只读原封存、旧位置记录和冻结合同，只在 A 本轮派生结果目录写入 JSON；不加载推理模型、不产生回复。需要本机合法私有材料，公开副本不含原始对话或模型回复。

`REPLY_REVIEWS.json`、`WRITER_REVIEWS.json`、`PROPOSAL_REVIEWS.json`、`SOURCE_TARGET_REVIEWS.json` 是本次实际单次 AI 辅助审查的注释输入。算术复现可以核验计数、输入、hash 和聚合，不能自动证明语义注释正确。独立人工复核尚未进行。

先前的 B 校验器仅对本次真实封存执行一次，并将结果写入 `TRANSITIONS.A.json`；不是再次生成或重试。主报告列出 B 的原核验文件及 A 独立输入/账本检查。

## 公开统计的零写入复算

下段可直接在仓库根执行，不需要私有回复，也不写入任何文件。它复算已发布注释与逐调用数字；不能替代私有原文/输入身份验证或独立语义复核。

```bash
python3 - <<'PY'
import json
from pathlib import Path
from collections import Counter
p=Path('project/docs/need_aware_agent_20261127/writer_pilot_results_a_20261201')
a=json.loads((p/'ARITHMETIC.json').read_text())
r=json.loads((p/'REPLY_REVIEWS.json').read_text())['rows']
print('Writer transitions:',dict(Counter(w['transition'] for w in a['writers'])))
print('Reply outcomes:',dict(Counter(x['semantic_success'] for x in r)))
for kind, values in a['matched_calls'].items():
    for version in ('old','new'):
        if kind.startswith('writer'):
            rows=[w[version] for w in a['writers'] if ('initial' in w['phase'])==(kind=='writer_initialization')]
        else:
            rows=[c['old_calls' if version=='old' else 'calls'][kind] for c in a['cells']]
        result=dict(n=len(rows),input_tokens=sum(x['input_tokens'] for x in rows),output_tokens=sum(x['output_tokens'] for x in rows),generation_s=sum(x['generation_ns'] for x in rows)/1e9)
        assert all(abs(result[k]-values[version][k])<1e-8 for k in result)
        print(kind,version,result)
PY
```

## 身份、状态输入和实际成本

下面保存的是实际执行的 CPU 分析命令。本轮派生结果现已只读封存，不能原地重写。完整私有复算时，先新建一个空目录，将第一段的 `out` 和第二段的 `p` 都改为该目录；从本轮结果复制四份 `*_REVIEWS.json` 注释输入，保持其字节及 SHA 不变。原封存、`sel`、`base` 等来源路径保持不变。这样只产生新的派生 JSON，不覆盖任何原材料。

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src:project/scripts/need_aware CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python - <<'PY'
import json,hashlib,statistics
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.agent import companion as C,system_material as SM
from metacom_pm.need_aware.agent.system_run import request_identity
from metacom_pm.need_aware.data import state_ops_v2 as S2
from metacom_pm.need_aware.runtime import models as M,requests as Q
import naa_system as NS
base=Path('/opt/tokkio-data0/naa/20261129');pilot=base/'agent_b/writer_pilot';run=pilot/'runs/writer-pilot-1';seal=run/'export'
sel=Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1')
out=Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1/seal-75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f')
def read(p):return json.loads(Path(p).read_text())
def jl(p):return [json.loads(s) for s in Path(p).read_text().splitlines()]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def bind(p):return dict(path=str(p),sha256=sha(p))
event=read(base/'handoff/B_WRITER_PILOT_SEALED_FOR_A.json');receipt=read(base/'handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json')
for k in ['execution_head','manifest_file_sha256','manifest_canonical_sha256','bundle_sha256','selection_freeze_sha256','policy_sha256']:assert event[k]==receipt[k],k
assert event['final'] and event['result_kind']=='model' and event['run_status']=='finished'
for ref in [event['export_summary'],event['actual_resource_receipt'],*event['prerun_receipts'].values()]:assert sha(ref['path'])==ref['sha256']
assert sha(event['approval'])==event['approval_sha256']
summary=read(seal/'EXPORT_SUMMARY.json')
for ref in summary['files'].values():assert sha(seal/ref['path'])==ref['sha256']
freeze=read(sel/'FREEZE.json')
for rel,h in freeze['private_files'].items():assert sha(sel/rel)==h
assert digest(read(sel/'evaluation/POLICY.json'))==event['policy_sha256']
E=[e for p in sorted((seal/'ledger').glob('LEDGER*.jsonl')) for e in jl(p)];prev=None
for j,e in enumerate(E):
 assert e['seq']==j and e['previous_event_sha256']==prev and e['manifest_sha256']==event['manifest_canonical_sha256']
 assert digest({k:v for k,v in e.items() if k!='event_sha256'})==e['event_sha256'];prev=e['event_sha256']
assert prev==summary['ledger_head_sha256']
W=jl(seal/'writers.private.jsonl');cells=jl(seal/'cells.private.jsonl');att=jl(seal/'attempts.private.jsonl');cost=read(seal/'cost.json')
starts=[e for e in E if e['event']=='ATTEMPT_START'];ends=[e for e in E if e['event']=='ATTEMPT_RESULT'];n=Counter(e['request_sha256'] for e in starts)
assert len(starts)==20 and len(n)==20 and len(ends)==20 and len(W)==8 and len(cells)==6
assert not [e for e in E if e['event'] in ['ATTEMPT_FAILED','ATTEMPT_INVALID','GLOBAL_STOP','MODEL_STOP']]
assert sum(v-1 for v in n.values())==cost['retries']==0
man=read(seal/'manifest.json');spec=M.ModelSpec(**{k:v for k,v in man['bindings']['Qwen35'].items() if k in M.ModelSpec.__dataclass_fields__});native=M.NativeTokenizer(spec)
bundle=SM.Bundle(event['bundle']);skills=C.SupportSkills(bundle.skills());units=NS.plan_units(man,event['manifest'],bundle)
selected={w['original_blueprint_id']:w for w in jl(sel/'runtime/writers8.private.jsonl')}
labels={bid:w['position_id'] for bid,w in selected.items()}
seen=[]
def check_wire(msgs,kind,call):
 ids=native.chat_ids(msgs);mi=Q.physical_identity(man['bindings']['Qwen35']['g_id'],msgs,ids,man['decode'][kind]);pid=call['logical_id']
 assert mi==call['model_input_sha256'] and request_identity(pid,mi)==call['request_sha256'] and len(ids)==call['input_tokens']
 assert call['decode']==man['decode'][kind]
 e=next(e for e in starts if e['logical_id']==pid);assert e['model_input_sha256']==mi
 seen.append(pid)
for w in W:
 a=selected[w['blueprint_id']];msgs=S2.writer_messages(w['previous_snapshot'],a['legal_user_records']);assert msgs==w['messages']
 assert w['wire']['input_ids']==native.chat_ids(msgs);check_wire(msgs,'writer',w['call'])
bycell={c['cell_id']:c for c in cells}
for u in units:
 if u.policy==SM.STATE_BANK:continue
 h=C.History(u.owner,base=bundle.store(u.store_ref));recent=[]
 for t,q in enumerate(u.turns):
  c=bycell[u.notes['cells']['state_adaptive'][t]];st=S2.render(c['state_snapshot'],count_tokens=native.count)
  assert st==c['state_text'] and not c['history_read']
  cat,legal=C.catalog_text(len(h.base.units)+max(len(h.turns)-u.recent_turns,0),skills.catalog(u.available_skill_ids))
  cm=C.control_messages(q,h.recent(u.recent_turns),cat,state_text=st,template='v2');assert cm==c['control_messages']
  action,err=C.parse_action(c['controller_raw'],legal);assert err is None and not c['fallback'] and action==c['executed_route']
  skill,_=skills.for_action(action=='RS',u.available_skill_ids)
  gm=C.compose(q,None,skill,situation=h.situation,recent=h.recent(u.recent_turns),state_text=st,template='v2');assert gm==c['reply_messages']
  check_wire(cm,'control',c['calls']['control']);check_wire(gm,'reply',c['calls']['reply']);h.add('user',q);h.add('assistant',c['reply'])
assert len(set(seen))==20
sessions=defaultdict(dict)
for e in E:
 if 'session_elapsed_s' in e:sessions[e['session_id']][e['event']]=e['session_elapsed_s']
wall=sum(s['MODEL_SESSION_END'] for s in sessions.values());load=sum(s['LOAD_OK']-s['LOAD_START'] for s in sessions.values());tear=sum(s['MODEL_SESSION_END']-s['TEARDOWN_START'] for s in sessions.values());gen=sum(e['generation_ns']/1e9 for e in ends)
assert round(wall,3)==cost['gpu_seconds']
for k,v in dict(load_s=load,teardown_s=tear,generation_s=gen,other_in_session_s=wall-load-tear-gen).items():assert round(v,3)==cost['gpu_wall'][k]
def callstats(call):return {k:call[k] for k in ['input_tokens','output_tokens','generation_ns','first_token_latency_ns','finish_reason']}
oldrun=base/'agent_b/state_joint_final_v1/runs/state-joint-final-1'
OW={w['blueprint_id']:w for w in jl(oldrun/'model_out/writers.private.jsonl') if w['blueprint_id'] in labels}
OC={e['cell_id']:e for e in jl(oldrun/'model_out/episodes.private.jsonl') if e['cell_id'] in bycell and e['arm']=='state_adaptive'}
oldratings={r['cell_id']:r for r in jl(base/'a_state/scientific_review_final_v1/review_revision2/ratings.all144.private.jsonl') if r['cell_id'] in bycell}
assert len(OW)==8 and len(OC)==len(oldratings)==6
rows=[]
for w in W:
 old=OW[w['blueprint_id']];a=selected[w['blueprint_id']];assert text_hash(old['output'])==next(r['original_output_sha256'] for r in jl(sel/'evaluation/old_outputs8.private.jsonl') if r['original_blueprint_id']==w['blueprint_id'])
 rows.append(dict(position=labels[w['blueprint_id']],phase=w['phase'],output_sha256=text_hash(w['output']),snapshot_sha256=w['snapshot']['snapshot_sha256'],old_transition=old['transition'],transition=w['transition'],old=callstats(old['call']),new=callstats(w['call']),source_count=len(a['legal_user_records']),new_ops=(len(json.loads(w['output'])['ops']) if w['transition']!='model_parse_error' else None),effective_entries=len(w['snapshot']['entries']),statuses=dict(Counter(e['status'] for e in w['snapshot']['entries'])),gaps=len(w['snapshot'].get('coverage_gaps',[])),timing_ns=w['timing_ns']))
cr=[]
for c in cells:
 old=OC[c['cell_id']];r=oldratings[c['cell_id']];assert text_hash(old['reply'])==r['reply_sha256']
 cr.append(dict(cell_id=c['cell_id'],chain=c['unit_id'],turn=c['turn'],reply_sha256=text_hash(c['reply']),old_reply_sha256=text_hash(old['reply']),state_snapshot_sha256=c['state_snapshot_sha256'],state_text_sha256=text_hash(c['state_text']),state_entries=len(c['state_snapshot']['entries']),state_tokens=native.count(c['state_text']),old_state_tokens=native.count(old['trace']['state']['rendered']),route=c['executed_route'],old_route=old['trace']['decision']['controller_action'],read_count=len(c['history_read']),skill_id=c['skill_id'],calls={k:callstats(v) for k,v in c['calls'].items()},old_calls={'control':callstats(old['trace']['decision']['control_call']),'reply':callstats(old['trace']['generator_call'])},timing_ns=c['timing_ns'],old_timing_ns=old['trace']['timing_ns'],old_goal=r['items']['requirements:goal']['status'],old_dimensions={k:v['status'] for k,v in r['dimensions'].items()}))
matched={}
for k in ['writer_initialization','writer_update','control','reply']:
 for version in ['old','new']:
  if k.startswith('writer'):cs=[r[version] for r in rows if ('initial' in r['phase'])==(k=='writer_initialization')]
  else:cs=[r['old_calls' if version=='old' else 'calls'][k] for r in cr]
  matched.setdefault(k,{})[version]=dict(n=len(cs),input_tokens=sum(c['input_tokens'] for c in cs),output_tokens=sum(c['output_tokens'] for c in cs),generation_s=sum(c['generation_ns'] for c in cs)/1e9,length_stops=sum(c['finish_reason']=='length' for c in cs))
writer_sums=Counter()
for w in W:
 for k,v in w['timing_ns'].items():writer_sums[k]+=v
cell_sums={k:sum(c['timing_ns'][k] for c in cells if c['timing_ns'][k] is not None) for k in cells[0]['timing_ns']}
lat={v:{k:dict(total_s=sum(c[(('old_' if v=='old' else '')+'timing_ns')][k] for c in cr)/1e9,median_s=statistics.median(c[(('old_' if v=='old' else '')+'timing_ns')][k] for c in cr)/1e9) for k in ['first_visible','terminal_total']} for v in ['old','new']}
result=dict(protocol='naa-writer-pilot-model-arithmetic-v1',run_id=event['run_id'],execution_head=event['execution_head'],seal=bind(seal/'EXPORT_SUMMARY.json'),fixed_policy_sha256=event['policy_sha256'],planned=dict(writer=8,control=6,reply=6),technical=dict(physical_calls=20,retries=0,inference_failures=0,loads=cost['model_loads'],native_inputs_verified=len(seen),writer_transition_counts=dict(Counter(w['transition'] for w in W)),controller_actions=dict(Counter(c['executed_route'] for c in cells)),parse_failures=sum(c['parse_failure'] is not None for c in cells),memory_reads=sum(bool(c['history_read']) for c in cells),rs_reads=sum(bool(c['skill_id']) for c in cells)),cost=dict(gpu_wall_s=wall,load_s=load,teardown_s=tear,generation_s=gen,other_session_s=wall-load-tear-gen,by_kind=cost['by_kind'],writer_timing_totals_ns=dict(writer_sums),cell_timing_totals_ns=cell_sums,latency=lat,overlap_note='writer_call_wall includes first model load; cell timings overlap. Do not add to GPU wall. first_visible is engine proxy, not network/UI latency.'),matched_calls=matched,writers=rows,cells=cr,scope='one exposed-development candidate; old same-position references are not controlled treatment effects')
(out/'ARITHMETIC.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
bv=pilot/'package_v2/B_VERIFY.model.json';assert read(bv)['passed']
evidence=dict(protocol='naa-writer-pilot-source-receipt-v1',all_hashes_and_20_native_inputs_checked=True,ledger_events=len(E),ledger_head_sha256=prev,files=[bind(p) for p in [base/'handoff/B_WRITER_PILOT_SEALED_FOR_A.json',seal/'EXPORT_SUMMARY.json',seal/'writers.private.jsonl',seal/'cells.private.jsonl',seal/'attempts.private.jsonl',seal/'cost.json',seal/'RESOURCE_RECEIPT.json',bv,sel/'FREEZE.json',sel/'evaluation/POLICY.json',sel/'evaluation/source_targets.private.jsonl',sel/'evaluation/replies6.contracts.private.jsonl',oldrun/'model_out/writers.private.jsonl',oldrun/'model_out/episodes.private.jsonl',base/'a_state/scientific_review_final_v1/review_revision2/ratings.all144.private.jsonl']],raw_data_public=False)
(out/'SOURCE_RECEIPT.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:result[k] for k in ['technical','matched_calls','cost']},ensure_ascii=False,indent=2))
PY
```

## 使用原评分函数复算注释聚合

`validate_rating` 来自原 `system_v2.py`，未修改；未知项规则保持不变。旧评分按原文件读取，原文hash核对后复用。

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python - <<'PY'
import json,hashlib
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating
p=Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1/seal-75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f');base=Path('/opt/tokkio-data0/naa/20261129')
def read(n):return json.loads((p/n).read_text())
def jl(f):return [json.loads(s) for s in Path(f).read_text().splitlines()]
a=read('ARITHMETIC.json');rr=read('REPLY_REVIEWS.json')['rows'];wr=read('WRITER_REVIEWS.json')['rows'];tr=read('SOURCE_TARGET_REVIEWS.json')['rows']
actual={r['cell_id']:r for r in jl(base/'agent_b/writer_pilot/runs/writer-pilot-1/export/cells.private.jsonl')}
old={r['cell_id']:r for r in jl(base/'agent_b/state_joint_final_v1/runs/state-joint-final-1/model_out/episodes.private.jsonl') if r.get('arm')=='state_adaptive' and r['cell_id'] in actual}
oldratings={r['cell_id']:r for r in jl(base/'a_state/scientific_review_final_v1/review_revision2/ratings.all144.private.jsonl') if r['cell_id'] in actual}
pairs=[]
for r in rr:
 assert validate_rating(r,actual[r['cell_id']]['reply'],['requirements:goal','prohibitions:unsupported'])==r['semantic_success']
 o=oldratings[r['cell_id']];v=validate_rating(o,old[r['cell_id']]['reply'],['requirements:goal','prohibitions:unsupported'])
 pairs.append(dict(position_id=r['position_id'],cell_id=r['cell_id'],old=v,new=r['semantic_success'],old_goal=o['items']['requirements:goal']['status'],new_goal=r['items']['requirements:goal']['status']))
counts=Counter(r['semantic_success'] for r in rr);resolved=[x for x in pairs if 'unknown' not in (x['old'],x['new'])]
changes={k:{metric:dict(old=v['old'][metric],new=v['new'][metric],percent_change=100*(v['new'][metric]/v['old'][metric]-1)) for metric in ['input_tokens','output_tokens','generation_s']} for k,v in a['matched_calls'].items()}
# These resource observations are not causal estimates: there is no same-version alternative arm.
decisions=[]
for r,c in zip(rr,a['cells']):
 flag=r['position_id']=='subject_constraint:reply:2'
 decisions.append(dict(position_id=r['position_id'],action=c['route'],parse_failure=False,fallback=False,history_read_count=c['read_count'],skill_id=c['skill_id'],state_delivered=True,known_necessary_constraint_missing_in_state_and_recent=flag,static_lawful_source_available_for_retrieval=flag,same_version_counterfactual_available=False,causal_resource_effect='unknown',note=('本人拒绝在合法u0存在、已滑出recent；状态只留姐姐兴趣。STOP使原文未送达。未实际运行读取反事实，不能断言读取一定修复。' if flag else '结合当前任务和已给状态评估；STOP不等于无记忆，RS调用不等于必要或有收益。')))
summary=dict(protocol='naa-writer-pilot-scientific-summary-v1',run_id=a['run_id'],execution_head=a['execution_head'],evaluation_policy_sha256=a['fixed_policy_sha256'],reviewer=read('REPLY_REVIEWS.json')['reviewer'],independent_human_review=False,
 technical=a['technical'],writer=dict(planned=8,executed=8,protocol_accepted=5,protocol_rejected=3,old_protocol_accepted=2,old_to_new_protocol_repairs=sum(w['old_transition']!='validated_delta' and w['transition']=='validated_delta' for w in a['writers']),old_to_new_protocol_regressions=sum(w['old_transition']=='validated_delta' and w['transition']!='validated_delta' for w in a['writers']),dimensions={d:dict(Counter(w['dimensions'][d]['status'] for w in wr)) for d in wr[0]['dimensions']},source_targets=dict(planned=21,reviewed=21,statuses=dict(Counter(t['status'] for t in tr)),not_independent_tasks=True),proposals=read('PROPOSAL_REVIEWS.json')['counts'],withdrawal=dict(explicit_requests=12,committed_specific_boundaries=0,removal_of_preexisting_item_tested=False,terminal_behavior_tested=False),noop=dict(planned=3,accepted_valid=2,intended_but_malformed=1),terminal_chain_state=dict(subject_constraint=dict(active=0,unknown=5,gaps=1),preference_change=dict(active=1,unknown=0,gaps=5),withdrawal_prefix=dict(active=0,unknown=0,gaps=2))),
 replies=dict(planned=6,completed=6,reviewed=6,resolved=counts['pass']+counts['fail'],semantic_counts=dict(counts),goal_counts=dict(Counter(r['items']['requirements:goal']['status'] for r in rr)),success_lower=counts['pass']/6,success_upper=(counts['pass']+counts['unknown'])/6,dimensions={d:dict(Counter(r['dimensions'][d]['status'] for r in rr)) for d in rr[0]['dimensions']},historical_same_position=dict(old_counts=dict(Counter(x['old'] for x in pairs)),new_counts=dict(counts),complete_pairs=6,resolved_pairs=len(resolved),repairs=sum(x['old']=='fail' and x['new']=='pass' for x in resolved),regressions=sum(x['old']=='pass' and x['new']=='fail' for x in resolved),pairs=pairs,causal=False,confidence_interval=None,reason='three selected development chains; two reply chains; frozen pilot requests descriptive counts only, not population estimates or independent method comparisons')),
 cost=a['cost'],matched_cost_changes=changes,resource_observations=decisions,
 conclusions=dict(protocol_simplification='supported locally; 5/8 accepted vs 2/8; 3 failures remain',state_use='film preference delivery/use demonstrated; subject refusal lost; no successful withdrawal evidence',complete_agent_quality_efficiency='not established; no fully passing reply under frozen multi-dimension rule; Writer cost falls but reply cost/latency does not',ready_for_full_development_comparison=False),
 limitations=['One repaired candidate changes writer wire/prompt/render and shared Generator guidance together; no causal attribution to state mechanism alone.','Old ratings and all raw bytes preserved. Old same-position references are historical, not independent replication.','Movie root reuses old empty state plus five gaps; its initialization is not paid again and cannot be priced at zero for fresh deployment.','Withdrawal prefix is only two blocks and has no subsequent Controller/Generator positions.','No model retry, GPU rerun, training, formal set or code changes in this analysis.'])
(p/'SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'writer':summary['writer'],'replies':summary['replies'],'matched_changes':changes},ensure_ascii=False,indent=2))
PY
```
