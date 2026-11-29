"""Strict B->A state-experiment seal (joint integration 2026-11-30). No models or GPU access.

Every writer row is replayed with the SAME deterministic transition B ran (valid_state.advance) from the actual
model output; failed / unusable / over-capacity writer positions are explicit uncovered snapshots, never a
reference state. The state text actually delivered to the selector and the generator must equal
render_state(prior snapshot). All planned failures/missing calls survive. Invalid provenance raises; quality and
model extraction success stay unknown until an attributed source review. `allow_plumbing` runs the identical
checks on a CPU plumbing seal (interface verification only; never results).
"""
import json,math
from pathlib import Path
from collections import Counter
from ..data.contracts import digest,text_hash
from ..data.personamem import sha_file
from ..data.valid_state import empty_state,writer_messages,advance,render_state,verify_snapshot
from ..agent.companion import parse_action
from .state_v1 import POLICY,route_contract,evaluate_response,evaluate_state_entry,evaluate_source_target
from .system_v2 import aggregate,paired,RESOURCE_ITEMS


def jl(p):return [json.loads(x) for x in Path(p).read_text().splitlines() if x]
def index(rows,key):
    out={}
    for r in rows:
        k=key(r)
        if k in out:raise ValueError('duplicate identity')
        out[k]=r
    return out

def checked_files(root,files):
    for rel,h in files.items():
        p=(root/rel).resolve()
        if not p.is_relative_to(root.resolve()) or sha_file(p)!=h:raise ValueError('sealed file path/hash mismatch')

def read_material(root):
    root=Path(root);freeze=json.loads((root/'FREEZE.json').read_text());checked_files(root,freeze['artifacts'])
    if json.loads((root/'evaluation/POLICY.json').read_text())!=POLICY:raise ValueError('different frozen policy')
    return (index(jl(root/'runtime/tasks.private.jsonl'),lambda r:r['unit_id']),
            index(jl(root/'evaluation/cells.private.jsonl'),lambda r:r['cell_id']),
            index(jl(root/'evaluation/tasks.private.jsonl'),lambda r:(r['task_id'],r['turn'])))


def writer_positions(material):
    return jl(material/'runtime/writer_initial.private.jsonl')+jl(material/'runtime/writer_updates.private.jsonl')


def replay_writers(material, units, writers, count_tokens):
    banks=index(jl(material/'runtime/banks.private.jsonl'),lambda r:r['bank_id'])
    records={k:index(jl(material/'runtime'/b['history_file']),lambda r:r['source_id']) for k,b in banks.items()}
    bank_state={k:empty_state(b['owner'],b['history_family']) for k,b in banks.items()};branch_state={}
    snapshots={};prior_for_turn={};checks=[]
    for blueprint in writer_positions(material):
        wid=blueprint['request_blueprint_id'];row=writers[wid]
        if blueprint['phase']=='initial_history_construction':
            key=blueprint['bank_id'];prev=bank_state[key];rec=records[key]
            chunk=[rec[r['source_id']] for r in blueprint['legal_user_records']];cutoff=blueprint['cutoff']
        else:
            uid=blueprint['unit_id'];unit=units[uid];key=unit['bank_id'];prev=branch_state.get(uid,bank_state[key]);rec=dict(records[key])
            turn=blueprint['turn'];prior_for_turn[(uid,turn)]=prev
            for n in range(turn+1):
                q=unit['user_turns'][n];r=dict(source_id=f'{uid}:u{n}',owner_id=unit['owner'],speaker='user',order=unit['cutoff']+2*n,original_text=q,original_text_sha256=text_hash(q));rec[r['source_id']]=r
            chunk=[rec[f'{uid}:u{turn}']];cutoff=blueprint['source_order']+1
        if row['status']=='not_executed':
            if row.get('snapshot') is not None:raise ValueError('a writer that never ran cannot export a state')
            state=None;checks.append(dict(blueprint_id=wid,semantic_fidelity='unknown',technical_state='not_executed'))
        else:
            if row['status'] not in ('completed','failed','timeout'):raise ValueError('writer status')
            if prev is None:raise ValueError('writer cannot follow a predecessor that never ran')
            expected=writer_messages(prev,chunk)
            if row['messages']!=expected or row['messages_sha256']!=digest(expected):raise ValueError('writer saw different/future/reference input')
            # The same deterministic transition B executed: quotes located exactly, coordinates and SHA bound by the
            # host, invalid operations rejected and recorded, unusable output -> explicit uncovered messages.
            state,report=advance(prev,status=row['status'],raw=row['output'],finish_reason=row.get('finish_reason'),
                                 delivered=chunk,records=rec,cutoff=cutoff,request_sha256=row['request_sha256'],
                                 count_tokens=count_tokens)
            if row.get('snapshot')!=state:raise ValueError('exported snapshot not reconstructed from the actual writer output')
            snapshots[state['snapshot_sha256']]=state
            checks.append(dict(blueprint_id=wid,semantic_fidelity='unknown',technical_state=row['status']+'/'+report['coverage'],
                               accepted_operations=len(report['accepted']),rejected_operations=len(report['rejected'])))
        if blueprint['phase']=='initial_history_construction':bank_state[key]=state
        else:branch_state[blueprint['unit_id']]=state
    return snapshots,prior_for_turn,checks,records


def score(material, sealed, binding, ratings=(), state_reviews=(), target_reviews=(), *, count_tokens, allow_plumbing=False):
    material=Path(material);sealed=Path(sealed);units,cells,specs=read_material(material)
    head=json.loads((sealed/'EXPORT_SUMMARY.json').read_text());rkind='plumbing' if allow_plumbing else 'model'
    if allow_plumbing and (ratings or state_reviews or target_reviews):raise ValueError('plumbing seals are never reviewed')
    if head.get('result_kind')!=rkind or (rkind=='model' and head.get('final') is not True):raise ValueError('final real-model seal required')
    if head['material_freeze_sha256']!=sha_file(material/'FREEZE.json') or head['policy_sha256']!=digest(POLICY):raise ValueError('material/policy identity')
    for k in ('manifest_sha256','execution_code_sha','material_freeze_sha256','policy_sha256'):
        if not binding.get(k) or binding[k]!=head[k]:raise ValueError('expected execution binding '+k)
    # Approval is a separate researcher record; matching these bytes does not grant it.
    checked_files(sealed,{x['path']:x['sha256'] for x in head['files'].values()})
    if head['files']['manifest']['sha256']!=head['manifest_sha256']:raise ValueError('manifest bytes')
    results=index(jl(sealed/head['files']['results']['path']),lambda r:r['cell_id'])
    writers=index(jl(sealed/head['files']['writers']['path']),lambda r:r['blueprint_id'])
    new_cells={k:c for k,c in cells.items() if c.get('execution','new_request')=='new_request'}
    if set(results)!=set(new_cells) or set(writers)!={w['request_blueprint_id'] for w in writer_positions(material)}:raise ValueError('all planned NEW positions must remain; no duplicate old generation')
    attempts=index(jl(sealed/head['files']['attempts']['path']),lambda r:r['attempt_id']);used=[]
    cost=json.loads((sealed/head['files']['cost']['path']).read_text())
    if cost['physical_attempts']!=len(attempts) or cost['run_id']!=head['run_id']:raise ValueError('cost ledger identity')
    for aid,a in attempts.items():
        if a['result_kind']!=rkind or a['run_id']!=head['run_id'] or a['kind'] not in ('terminal','control','state_writer') or a['status'] not in ('completed','failed','timeout') or not a.get('request_sha256'):raise ValueError('foreign/plumbing/unbound attempt')
    for key,row in list(results.items())+list(writers.items()):
        if row['result_kind']!=rkind or row['run_id']!=head['run_id'] or row['status'] not in ('completed','failed','timeout','not_executed'):raise ValueError('foreign/plumbing result')
        ids=row.get('attempt_ids',[]);used+=ids
        if any(i not in attempts or attempts[i]['logical_id']!=key for i in ids):raise ValueError('foreign attempt ownership')
        kind='state_writer' if key in writers else 'terminal'
        aa=[attempts[i] for i in ids if attempts[i]['kind']==kind and attempts[i]['status']=='completed']
        if row['status']=='completed':
            if len(aa)!=1 or aa[0]['request_sha256']!=row['request_sha256'] or aa[0]['reply_sha256']!=text_hash(row['output']):raise ValueError('reply not bound to a real completed attempt')
        elif aa:raise ValueError('successful attempt hidden as failure')
    if len(used)!=len(set(used)) or set(used)!=set(attempts):raise ValueError('unclaimed/reused attempt')
    snapshots,prior,writer_checks,records=replay_writers(material,units,writers,count_tokens)
    reuse_path=material/'evaluation/reused_original_results.private.jsonl'
    reused=index(jl(reuse_path) if reuse_path.exists() else [],lambda r:r['cell_id'])
    if set(reused)!=set(cells)-set(new_cells):raise ValueError('prior reuse positions mismatch')
    for cid,reference in reused.items():
        old=reference['original']
        if old['result_kind']!='model' or old['status']!='completed' or old['cell_id']!=reference['original_cell_id'] or text_hash(old['output'])!=reference['original_reply_sha256']:raise ValueError('prior reply identity')
        results[cid]=dict(old,cell_id=cid,task_id=cells[cid]['task_id'],arm=cells[cid]['arm'],prior_reference=True)
    rating_map=index(ratings,lambda r:r['cell_id']);review_map=index(state_reviews,lambda r:r['entry_sha256'])
    if not set(rating_map)<=set(cells):raise ValueError('foreign reply review')
    checks=[];entry_checks=[]
    for cid,cell in cells.items():
        row=results[cid];unit=units[cell['task_id']]
        if row['status']=='completed' and cid not in reused:
            trace=row['trace'];decision=trace['controller_action'];route=route_contract(cell['arm'],decision)
            controls=[attempts[i] for i in row['attempt_ids'] if attempts[i]['kind']=='control']
            succeeded=[x for x in controls if x['status']=='completed']
            legal_actions=['STOP','MS']+(['RS','MS_RS'] if unit['available_skill_ids'] else [])
            if not controls:raise ValueError('controller call missing from real ledger')
            if succeeded:
                if len(succeeded)!=1 or succeeded[0]['reply_sha256']!=text_hash(trace['controller_raw']):raise ValueError('controller output binding')
                parsed,reason=parse_action(trace['controller_raw'],legal_actions)
            else:parsed,reason=None,'control_call_failed'
            if decision!=(parsed or 'MS') or trace['controller_parse_failure']!=reason or trace['controller_fallback']!=(parsed is None):raise ValueError('controller parsing/fallback changed')
            expected=prior[(cell['task_id'],cell['turn'])] if route['state_visible'] else None
            if route['state_visible'] and expected is None:raise ValueError('missing state cannot be concealed as completed arm')
            if trace.get('state_snapshot_sha256')!=(expected['snapshot_sha256'] if expected else None):raise ValueError('unequal/foreign state between arms')
            if expected is not None:
                # the state actually delivered, not only its snapshot hash: selector system prompt and generator input
                shown=render_state(expected,count_tokens=count_tokens)
                if trace.get('state_rendered')!=shown or trace.get('state_rendered_sha256')!=text_hash(shown):raise ValueError('delivered state differs from the prior snapshot rendering')
                if not trace.get('control_messages') or shown not in trace['control_messages'][0]['content']:raise ValueError('selector did not receive the state')
                if not trace.get('reply_messages') or shown not in trace['reply_messages'][-1]['content']:raise ValueError('generator did not receive the state')
            elif trace.get('state_rendered') is not None or any('Maintained user state' in m['content'] for m in trace.get('reply_messages') or []):
                raise ValueError('original arm received a state')
            if bool(trace['history_read'])!=route['memory'] or bool(trace['skill_read'])!=route['support']:raise ValueError('actual reads differ from fixed arm/controller action')
            legal=dict(records[unit['bank_id']])
            for t in range(cell['turn']):
                prev=results[digest([cell['task_id'],cell['arm'],t])]
                if prev['status']!='completed':raise ValueError('later turn conceals missing own-arm exchange')
                legal[f"{cell['task_id']}:u{t}"]=dict(original_text_sha256=text_hash(unit['user_turns'][t]))
                legal[f"{cell['task_id']}:{cell['arm']}:a{t}"]=dict(original_text_sha256=text_hash(prev['output']))
            for read in trace['history_read']:
                if read['source_id'] not in legal or legal[read['source_id']]['original_text_sha256']!=read['source_sha256']:raise ValueError('illegal raw-history read')
            if any(s['skill_id'] not in unit['available_skill_ids'] for s in trace['skill_read']):raise ValueError('unavailable skill')
        r=evaluate_response(cell,dict(row,result_kind='model') if rkind=='plumbing' and cid not in reused else row,
                            specs[(cell['task_id'],cell['turn'])],rating_map.get(cid))
        review=rating_map.get(cid,{})
        for item in review.get('resource_review',{}).values():
            for other in item.get('counterfactual_cell_ids',[]):
                if other==cid or other not in cells or any(cells[other][k]!=cell[k] for k in ('task_id','turn')):raise ValueError('resource counterfactual not same task/turn')
        r['resource_review']={k:review.get('resource_review',{}).get(k,dict(status='unknown')) for k in RESOURCE_ITEMS}
        if row['status']=='completed' and cid not in reused:r['resource_execution']=dict(decision=dict(arm=row['trace']['controller_action']),history_reads=row['trace']['history_read'],skill_reads=row['trace']['skill_read'])
        if cid in reused:r['prior_run_reference']=dict(cell_id=reused[cid]['original_cell_id'],run_id=row['run_id'],cost_is_historical_not_current_session=True)
        checks.append(r)
    all_entries={digest(e):e for s in snapshots.values() for e in s['entries']}
    if not set(review_map)<=set(all_entries):raise ValueError('foreign state review')
    entry_checks=[evaluate_state_entry(e,review_map.get(k)) for k,e in all_entries.items()]
    target_map=index(target_reviews,lambda r:r['target_id'])
    targets=jl(material/'evaluation/state_fidelity_targets.private.jsonl')
    if not set(target_map)<={t['target_id'] for t in targets}:raise ValueError('foreign source-target review')
    for review in target_map.values():
        if review.get('snapshot_sha256') not in snapshots:raise ValueError('target review not tied to actual model state')
    target_checks=[evaluate_source_target(t,target_map.get(t['target_id'])) for t in targets]
    caps=binding['caps'];violations=[]
    for field,cap in [('physical_attempts','max_physical_attempts'),('gpu_seconds','max_gpu_seconds'),('model_loads','max_model_loads')]:
        value=cost[field]
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError('invalid measured cost')
        if value>caps[cap]:violations.append(field)
    groups=Counter((x['logical_id'],x['kind']) for x in attempts.values());retries=sum(n-1 for n in groups.values())
    if retries>caps['max_retries']:violations.append('retries')
    pairs=[paired(checks,'state_main',a,b) for a,b in POLICY['primary']+POLICY['secondary']]
    final_regression=[x for x in checks if x['source']=='state_regression' and x['turn']==2]
    summary=dict(protocol=POLICY['protocol'],real_results=rkind=='model',plumbing_interface_check=rkind=='plumbing',cells=aggregate(checks),primary_and_secondary=pairs,
        regression_final=aggregate(final_regression),writer_checks=dict(Counter(x['technical_state'] for x in writer_checks)),
        state_fidelity=dict(Counter(x['semantic_fidelity'] for x in entry_checks)),cost=cost,budget_violations=violations,
        physical_attempt_kinds=dict(Counter(x['kind'] for x in attempts.values())),retries=retries,reused_old_replies=len(reused),new_reply_positions=len(new_cells),
        mechanical_success_not_semantic_success=True,independent_human_review_established=False)
    summary['state_source_target_coverage']=dict(planned=len(targets),reviewed=sum(t['reviewed'] for t in target_checks),
        semantic=dict(Counter(t['status'] for t in target_checks)),checks=target_checks)
    summary['construction_counts']={kind:aggregate([r for r in checks if r['source']=='state_main' and r['construction']==kind]) for kind in ('original_PM','existing_constructed_J06','new_controlled')}
    summary['cost_views']=cost_views(attempts.values(),cells,writer_positions(material))
    return summary,checks,writer_checks,entry_checks


def cost_views(attempts,cells,blueprints):
    """Do not hide maintenance or assume missing timings are zero."""
    writers={b['request_blueprint_id']:b for b in blueprints};groups={}
    for row in attempts:
        logical=row['logical_id']
        if row['kind']=='state_writer':group='shared_writer/'+writers[logical]['phase']
        else:group=cells[logical]['arm']+'/'+row['kind']
        groups.setdefault(group,[]).append(row)
    result={}
    for key,rr in groups.items():
        result[key]=dict(attempts=len(rr),statuses=dict(Counter(r['status'] for r in rr)))
        for field in ('input_tokens','output_tokens','generation_s'):
            values=[r[field] for r in rr if r.get(field) is not None]
            if any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in values):raise ValueError('invalid attempt cost')
            result[key][field]=dict(measured=len(values),total=sum(values) if len(values)==len(rr) else None,observed_subtotal=sum(values))
    return dict(physical_groups=result,attribution='Writer performed once and shared for experimental fairness. Cold deployment of each state arm owes full relevant bank construction and own update cost, not one third. Report per-bank/episode attribution from ledger; amortization only at observed interaction counts.',
        cold_latency_available_from_this_sum=False,reason='GPU call sums are not end-to-end latency; CPU I/O, retrieval and initial construction need their separate measured spans.')
