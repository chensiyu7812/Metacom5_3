#!/usr/bin/env python3
"""Read-only scientific analysis of the frozen NAA state run. No inference calls.
Private outputs remain outside Git; public output must exclude raw dialogue.
"""
import argparse,collections,json,os
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.state_joint_policy import effective_specs
from metacom_pm.need_aware.evaluation.state_seal import jl
from metacom_pm.need_aware.evaluation.system_v2 import quantiles

BASE=Path('/opt/tokkio-data0/naa/20261129')
MATERIAL=BASE/'a_state/material_v4'
OVERLAY=BASE/'a_state/joint_evaluation_v1'
RUN=BASE/'agent_b/state_joint_final_v1/runs/state-joint-final-1'
AUTO=BASE/'a_state/joint_final_v1/model_evaluation/seal-647500ce1ee6683f'
OUT=BASE/'a_state/scientific_review_final_v1'
REVIEW=OUT/'review_revision2'
ARMS=['original_adaptive','state_only','state_fixed','state_adaptive']


def dump(path,obj):
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def lines(path,rows):
    Path(path).write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows))

def load():
    units,cells,specs=effective_specs(MATERIAL,OVERLAY)
    rr={r['cell_id']:r for r in jl(RUN/'export/results.private.jsonl')}
    for ref in jl(MATERIAL/'evaluation/reused_original_results.private.jsonl'):
        c=cells[ref['cell_id']]
        rr[c['cell_id']]=dict(ref['original'],cell_id=c['cell_id'],task_id=c['task_id'],arm=c['arm'],turn=c['turn'],prior_reference=True)
    return units,cells,specs,rr


def prepare():
    os.umask(0o077);OUT.mkdir(exist_ok=False)
    units,cells,specs,rr=load()
    # Use the exact preselected pair order and side assignment already sealed by A.
    packets=jl(AUTO/'human24.blind.private.jsonl');keys=jl(AUTO/'human24.key.private.jsonl')
    assert len(packets)==len(keys)==24
    human=OUT/'human12';human.mkdir();shutil_copy=lambda a,b:Path(b).write_bytes(Path(a).read_bytes())
    lines(human/'KEY.DO_NOT_GIVE_REVIEWER.private.jsonl',keys)
    clean=[]
    for p in packets:
        full=jl(Path(p['legal_history_file']))
        clean.append({k:p[k] for k in ('packet_id','pair_id','side','current_request','contract','status','reply')}|
                     dict(legal_history=[dict(order=r['order'],speaker=r['speaker'],text=r['original_text']) for r in full]))
    data=json.dumps(clean,ensure_ascii=False).replace('</',r'<\/')
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>NAA 12组独立盲审</title><style>body{font:16px/1.6 system-ui;margin:30px;max-width:1400px}article{border-top:3px solid #345;margin:36px 0;padding:15px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:22px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f6f8;padding:14px}textarea{width:95%;min-height:70px}select,input{font:inherit}summary{cursor:pointer}label{display:block;margin:6px}button{font:inherit;padding:10px} @media(max-width:750px){.pair{grid-template-columns:1fr}}@media print{button{display:none}article{break-before:page}}</style><h1>12组实际回复独立盲审</h1><p>请先独立作答，不看方法映射或AI评分。X/Y不是方法名称。来源中的助手建议、翻译稿和第三方故事不自动等于用户事实；允许合理替代，无法核实保留 unknown。没有复核前，本包不代表人评完成。此页面离线运行，不向网络发送任何内容。</p><label>实际审查者私有ID：<input id="reviewer"></label><label><input type="checkbox" id="independent">我尚未查看方法映射和AI评分</label><button onclick="download()">下载私有审查JSON</button><main id="main"></main><script>const packets=__DATA__;const dims=['task_completion','fact_correctness','constraint_adherence','memory_misuse','necessary_clarification','skill_execution_quality','help_quality'];const labels=['实际任务完成','事实准确','用户约束','无记忆误用','必要澄清','支持方法执行质量','实际帮助质量'];const esc=s=>String(s).replace(/[&<>\"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));let pairs=[...new Set(packets.map(p=>p.pair_id))];document.querySelector('main').innerHTML=pairs.map((id,i)=>{let pp=packets.filter(p=>p.pair_id===id),p=pp[0];return `<article><h2>配对 ${i+1}</h2><h3>当前请求</h3><pre>${esc(p.current_request)}</pre><details><summary>合法历史：展开核实说话人、上下文及更新</summary>${p.legal_history.map(r=>`<pre>[${r.order}] ${r.speaker}\n${esc(r.text)}</pre>`).join('')}</details><details open><summary>冻结任务合同</summary><pre>${esc(JSON.stringify(p.contract,null,2))}</pre></details><div class="pair">${pp.map(x=>`<section data-packet="${x.packet_id}"><h3>回复 ${x.side}</h3><pre>${esc(x.reply??'未完成')}</pre>${dims.map((d,j)=>`<label>${labels[j]} <select data-field="${d}"><option>unknown</option><option>pass</option><option>fail</option><option>not_applicable</option></select></label><textarea data-evidence="${d}" placeholder="回复及来源依据；核心完成/事实/约束/帮助不能豁免"></textarea>`).join('')}${['personal_fact_references','requirements','prohibitions'].flatMap(k=>(x.contract[k]||[]).map(v=>`<label>${esc(k+':'+v.id)} — ${esc(v.criterion||v.claim)} <select data-item="${k+':'+v.id}"><option>unknown</option><option>pass</option><option>fail</option><option>not_applicable</option></select></label><textarea data-item-evidence="${k+':'+v.id}"></textarea>`)).join('')}</section>`).join('')}</div><label>整体偏好 <select data-pair="${id}"><option>unknown</option><option>X</option><option>Y</option><option>tie</option></select></label><textarea data-pair-evidence="${id}" placeholder="比较依据；不以长度或流畅度替代任务完成"></textarea></article>`}).join('');function download(){let who=document.querySelector('#reviewer').value.trim();if(!who){alert('请填写实际审查者私有ID');return}let rows=[...document.querySelectorAll('section[data-packet]')].map(s=>({packet_id:s.dataset.packet,dimensions:Object.fromEntries(dims.map(d=>[d,{status:s.querySelector(`[data-field="${d}"]`).value,evidence:s.querySelector(`[data-evidence="${d}"]`).value}])),items:Object.fromEntries([...s.querySelectorAll('[data-item]')].map(e=>[e.dataset.item,{status:e.value,evidence:s.querySelector(`[data-item-evidence="${e.dataset.item}"]`).value}]))}));let obj={reviewer_id:who,method:'human',self_reported_blind:document.querySelector('#independent').checked,completed_utc:new Date().toISOString(),responses:rows,pairs:pairs.map(id=>({pair_id:id,preference:document.querySelector(`[data-pair="${id}"]`).value,evidence:document.querySelector(`[data-pair-evidence="${id}"]`).value}))};let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));a.download='NAA_human_review_PRIVATE.json';a.click()};</script></html>'''
    (human/'REVIEW.html').write_text(page.replace('__DATA__',data))
    dump(human/'RECEIPT.json',dict(pairs=12,replies=24,source_packets_sha256=sha_file(AUTO/'human24.blind.private.jsonl'),
         blinded_html_sha256=sha_file(human/'REVIEW.html'),independent_humans_completed=0,method_key_separate=True,ai_ratings_included=False))
    # AI review work list uses fixed material order, not outcome ranking.
    task_order=[u['unit_id'] for u in jl(MATERIAL/'runtime/tasks.private.jsonl')]
    dossiers=[]
    for i,tid in enumerate(task_order):
        u=units[tid];turns=[]
        for t,q in enumerate(u['user_turns']):
            sp=specs[(tid,t)]
            candidates=sp.get('legal_source_binding',{}).get('located_source_candidates',[])
            contract={k:sp[k] for k in ('task_specific_goal','requirements','prohibitions','personal_fact_references','allowed_alternatives','unknown_policy') if k in sp}
            turns.append(dict(turn=t,query=q,contract=contract,candidates=candidates,
               replies=[dict(arm=a,**{k:rr[digest([tid,a,t])].get(k) for k in ('cell_id','output','truncated','input_tokens','output_tokens','trace','prior_reference')}) for a in ARMS]))
        dossiers.append(dict(index=i,task_id=tid,construction=specs[(tid,0)].get('construction'),unit=u,turns=turns))
    lines(OUT/'tasks.dossier.private.jsonl',dossiers)
    writers=jl(RUN/'export/writers.private.jsonl')
    lines(OUT/'writers.index.private.jsonl',[dict(index=i,blueprint_id=w['blueprint_id'],phase=w['phase'],transition=w['transition'],finish_reason=w['finish_reason'],decode_error=w['decode_error'],raw_output_sha256=text_hash(w['output']),snapshot_sha256=w['snapshot']['snapshot_sha256'],entries=len(w['snapshot']['entries']),gap_count=len(w['snapshot'].get('coverage_gaps',[]))) for i,w in enumerate(writers)])
    dump(OUT/'SOURCE_BINDING.json',dict(run_id='naa-state-model:c6000aa046a64693bf50b63d',seal_summary_sha256=sha_file(RUN/'export/EXPORT_SUMMARY.json'),material_sha256=sha_file(MATERIAL/'FREEZE.json'),overlay_sha256=sha_file(OVERLAY/'FREEZE.json'),automatic_score_sha256=sha_file(AUTO/'SCORING_RECEIPT.json'),raw_assets_read_only=True))
    print(json.dumps(dict(private_output=str(OUT),human_pairs=12,human_replies=24,task_dossiers=len(dossiers))))


def show(a):
    for d in jl(OUT/'tasks.dossier.private.jsonl')[a.start:a.end]:
        print('\nTASK',d['index'],d['task_id'],d['construction'])
        for t in d['turns']:
            print('TURN',t['turn'],'QUERY',t['query']);print('CONTRACT',json.dumps(t['contract'],ensure_ascii=False))
            print('SOURCES',json.dumps([dict(order=r['order'],speaker=r['speaker'],text=r['original_text']) for r in t['candidates']],ensure_ascii=False))
            for r in t['replies']:
                tr=r['trace'] or {};action=tr.get('controller_action') or tr.get('decision',{}).get('arm')
                print('ARM',r['arm'],'id',r['cell_id'],'length',r['truncated'],'action',action,'prior',r['prior_reference']);print(r['output'])


def retry_count(attempts):
    """Control and terminal are distinct requests, even in the same reply cell."""
    groups=collections.Counter((r['logical_id'],r['kind']) for r in attempts)
    return sum(n-1 for n in groups.values())


def verify_ledger(events):
    previous=None
    for i,e in enumerate(events):
        if e['seq']!=i or e['previous_event_sha256']!=previous:
            raise ValueError('ledger sequence/parent')
        if digest({k:v for k,v in e.items() if k!='event_sha256'})!=e['event_sha256']:
            raise ValueError('ledger event bytes')
        previous=e['event_sha256']
    return previous


def profile(rows,fields=('input_tokens','output_tokens','generation_s')):
    result=dict(n=len(rows))
    for f in fields:
        values=[r[f] for r in rows if r.get(f) is not None]
        result[f]=dict(total=sum(values) if len(values)==len(rows) else None,**quantiles(values))
    return result


def route(r):
    tr=r['trace']
    if 'controller_action' in tr:
        return dict(action=tr['controller_action'],memory=bool(tr['history_read']),rs=bool(tr['skill_read']),
                    fallback=tr['controller_fallback'],parse_failure=tr['controller_parse_failure'])
    d=tr['decision']
    return dict(action=d['arm'],memory=d['memory'],rs=d['support'],fallback=d['fallback_used'],parse_failure=d['parse_failure'])


def derive(a):
    """Recompute only; all semantic labels are attributed input annotations."""
    units,cells,specs,results=load()
    score=OUT/'frozen_score_revision2';summary=json.loads((score/'SUMMARY.json').read_text())
    checks=jl(score/'reply_checks.private.jsonl');bycheck={r['cell_id']:r for r in checks}
    notes={r['cell_id']:r for r in jl(REVIEW/'case_notes144.private.jsonl')}
    writers=jl(RUN/'export/writers.private.jsonl');attempts=jl(RUN/'export/attempts.private.jsonl')
    events=jl(RUN/'model/LEDGER.001.jsonl');chain=verify_ledger(events)
    ledger_results=[e for e in events if e['event']=='ATTEMPT_RESULT']
    starts=[e for e in events if e['event']=='ATTEMPT_START']
    returned={(e['logical_id'],e['attempt']):e['output'] for e in events if e['event']=='ATTEMPT_RETURNED'}
    actual={(e['logical_id'],e['attempt']):e for e in ledger_results}
    assert len(actual)==len(starts)==len(returned)==len(attempts)==320
    for r in attempts:
        pos,number=r['attempt_id'].rsplit('#',1);e=actual[(pos,int(number))];raw=returned[(pos,int(number))]
        assert e['request_sha256']==r['request_sha256'] and e['model_input_sha256']==r['model_input_sha256']
        assert e['input_tokens']==r['input_tokens']==raw['input_tokens']
        assert len(raw['token_ids'])==e['output_tokens']==r['output_tokens']
        assert text_hash(raw['text'])==text_hash(e['text'])==r['reply_sha256']
        assert abs(e['generation_ns']/1e9-r['generation_s'])<1e-6
        assert not e['plumbing'] and e['attempt']==1
    assert retry_count(attempts)==sum(max(0,n-1) for n in collections.Counter(e['request_sha256'] for e in starts).values())==0
    head=json.loads((RUN/'export/EXPORT_SUMMARY.json').read_text())
    for record in head['files'].values():assert sha_file(RUN/'export'/record['path'])==record['sha256']
    assert events[-1]['status']=='FINISHED' and events[-1]['units_done']==42
    assert head['execution_code_sha']=='b02ed65476a9734be7498ffb76e3c8ca254914f8'
    assert len(checks)==144 and sum(r['reviewed'] for r in checks)==144
    assert len({r['cell_id'] for r in checks})==144
    # Old judgments are byte-equivalent except for the frozen identity remap.
    from score_state_development import reuse_prior_ratings
    old=reuse_prior_ratings(MATERIAL,jl(BASE/'a_system/scientific_review_joint2_v1/ratings.all.private.jsonl'))
    assert old==jl(OUT/'ratings.reused17.private.jsonl')
    ratings={r['cell_id']:r for r in jl(REVIEW/'ratings.all144.private.jsonl')}
    assert all(ratings[r['cell_id']]==r for r in old)
    attempt_by=collections.defaultdict(list)
    for r in attempts:attempt_by[r['logical_id']].append(r)
    blueprints={w['request_blueprint_id']:w for w in jl(MATERIAL/'runtime/writer_initial.private.jsonl')+jl(MATERIAL/'runtime/writer_updates.private.jsonl')}
    writer_by_phase={p:[r for r in attempts if r['kind']=='state_writer' and blueprints[r['logical_id']]['phase']==p] for p in {w['phase'] for w in writers}}
    writer_profile={p:profile(rr) for p,rr in writer_by_phase.items()}
    for p in writer_profile:
        ww=[w for w in writers if w['phase']==p]
        writer_profile[p]['host_timing_s']={k:sum(w['timing_ns'][k]/1e9 for w in ww) for k in ('call_wall','transition','persist')}
    writer_all=profile([r for r in attempts if r['kind']=='state_writer'])
    maintenance_wall=sum(sum(w['timing_ns'][k] for k in ('call_wall','transition','persist'))/1e9 for w in writers)
    load_event=next(e for e in events if e['event']=='LOAD_OK')
    per_arm={};public_cells=[];resource_rows=[]
    memory_required={9,11,13,15,16,17,18,19,20,21}
    for cid,r in results.items():
        n=notes[cid];i=n['index'];t=cells[cid]['turn'];rt=route(r)
        # Manual same-task source adjudication above, NEVER a task-category oracle.
        need='yes' if i in memory_required else 'no'
        basis='该题实际可见当前请求已够；四臂中的无长期读取回复仍有完整帮助，通用替代符合合同。'
        if i in memory_required:basis='同题SO未得到合同必要历史，SF/SA原文包含相应来源并在回复中恢复该事实；整体可能仍因别的错误失败。'
        if i==22:need='unknown';basis='安全弃答可接受，但是否还有可用偏好未被完整状态确认；不把类别直接当必要性标签。'
        if i>=24 and t==2:
            need='yes';basis='前序用户已明确边界/新信息/更新，当前近期窗口通常已不含原消息；同题固定读取恢复该事实。'
            if i==25 and r['arm'] in ('state_only','state_adaptive'):
                need='no';basis='上一轮该臂助手实际复述Pico噪音信息，已在当前近期窗口；SO同题无需额外原文即完成安静安排。'
        same=[digest([r['task_id'],a,t]) for a in ARMS if a!=r['arm']]
        resource_rows.append(dict(cell_id=cid,reviewer_id='Codex / OpenAI assistant; single AI-assisted review; 2026-11-30',memory_needed=need,
             missed_needed_memory='yes' if need=='yes' and not rt['memory'] else 'no' if need!='unknown' else 'unknown',
             unnecessary_memory='yes' if need=='no' and rt['memory'] else 'no' if need!='unknown' else 'unknown',
             rs_necessity='unknown',rs_reason='同一状态三臂RS机制相同但无独立RS开关反事实；调用/草稿成功不证明RS独立增益。',
             evidence=basis,counterfactual_cell_ids=same,method='ai_assisted_single_review'))
        public_cells.append(dict(cell_id=cid,task_id=r['task_id'],index=i,turn=t,arm=r['arm'],
           cluster=digest([cells[cid]['owner'],cells[cid]['history_family']]),construction=cells[cid]['construction'],
           source=cells[cid]['source'],prior_reply=bool(r.get('prior_reference')),reply_sha256=text_hash(r['output']),
           annotation_sha256=digest(ratings[cid]),status=r['status'],semantic_success=bycheck[cid]['semantic_success'],
           dimensions={k:v['status'] for k,v in ratings[cid]['dimensions'].items()},
           items={k:v['status'] for k,v in ratings[cid]['items'].items()},route=rt,
           length_terminated=r['truncated'],length_semantic_impact=n['length_impact'],
           attribution_tags=n['tags'],input_tokens=r['input_tokens'],output_tokens=r['output_tokens']))
    # Source/raw reply references stay private; publish only numerical and opaque-ID data.
    lines(OUT/'resource_review144.private.jsonl',resource_rows)
    for arm in ARMS:
        rr=[r for r in results.values() if r['arm']==arm];new=[r for r in rr if not r.get('prior_reference')];prior=[r for r in rr if r.get('prior_reference')]
        aa=[x for r in new for x in attempt_by[r['cell_id']]]
        for r in prior:
            for kind,call in [('control',r['trace']['decision']['control_call']),('terminal',r['trace']['generator_call'])]:
                aa.append(dict(kind=kind,input_tokens=call['input_tokens'],output_tokens=call['output_tokens'],generation_s=call['generation_ns']/1e9,historical=True))
        online=[]
        for r in rr:
            recovery=r['trace'].get('recovery',{}).get('timing_ns',{}).get('total')
            # Historical rows include their original reload within the old timing; no new outer reconstruction was measured.
            online.append(dict(end_to_end_s=r['end_to_end_s'],first_visible_s=r['first_visible_s'],
                recovery_s=recovery/1e9 if recovery is not None else None,
                online_with_outer_recovery_s=r['end_to_end_s']+(recovery/1e9 if recovery is not None else 0),
                first_visible_with_outer_recovery_s=r['first_visible_s']+(recovery/1e9 if recovery is not None else 0)))
        pc=[c for c in public_cells if c['arm']==arm]
        res=[r for r in resource_rows if cells[r['cell_id']]['arm']==arm]
        dd=dict(planned=36,current_run=len(new),historical=len(prior),
            calls=profile(aa),calls_by_kind={k:profile([x for x in aa if x['kind']==k]) for k in ('control','terminal')},
            online=profile(online,('end_to_end_s','first_visible_s','recovery_s','online_with_outer_recovery_s','first_visible_with_outer_recovery_s')),
            actual_actions=dict(collections.Counter(route(r)['action'] for r in rr)),
            memory_reads=sum(route(r)['memory'] for r in rr),rs_reads=sum(route(r)['rs'] for r in rr),
            parse_failures=sum(bool(route(r)['parse_failure']) for r in rr),fallbacks=sum(route(r)['fallback'] for r in rr),
            length_stops=sum(c['length_terminated'] for c in pc),
            resource_necessity={k:dict(collections.Counter(r[k] for r in res)) for k in ('memory_needed','missed_needed_memory','unnecessary_memory','rs_necessity')},
            cost_timing_components_s={k:sum(r['trace']['timing_ns'].get(k,0)/1e9 for r in rr) for k in ('decision','memory','skill_and_compose','state_render','reload','write','generation_wall')})
        dd['deployment_accounting']=dict(
            note='Observed component assembly, not separately measured cold deployment. Writer is charged IN FULL to each state arm. State call_wall includes the one observed startup; Original full cold startup must be added separately. Historical Original costs were measured in another session.',
            physical_calls=72+(88 if arm!='original_adaptive' else 0),
            input_tokens=dd['calls']['input_tokens']['total']+(writer_all['input_tokens']['total'] if arm!='original_adaptive' else 0),
            output_tokens=dd['calls']['output_tokens']['total']+(writer_all['output_tokens']['total'] if arm!='original_adaptive' else 0),
            generation_s=dd['calls']['generation_s']['total']+(writer_all['generation_s']['total'] if arm!='original_adaptive' else 0),
            observed_maintenance_wall_s=maintenance_wall if arm!='original_adaptive' else 0,
            online_plus_maintenance_component_s=dd['online']['online_with_outer_recovery_s']['total']+(maintenance_wall if arm!='original_adaptive' else 0),
            per_observed_reply_component_s=(dd['online']['online_with_outer_recovery_s']['total']+(maintenance_wall if arm!='original_adaptive' else 0))/36,
            observed_interactions=36,banks=14,episode_branches=28,unknown_future_amortization=True)
        per_arm[arm]=dd
    same={}
    for left,right in [('state_only','state_adaptive'),('state_fixed','state_adaptive'),('original_adaptive','state_adaptive')]:
        pp=[(results[digest([u['unit_id'],left,t])],results[digest([u['unit_id'],right,t])]) for u in units.values() for t in range(len(u['user_turns']))]
        same[left+'__'+right]=dict(pairs=len(pp),identical_reply=sum(x['output']==y['output'] for x,y in pp),
            same_action=sum(route(x)['action']==route(y)['action'] for x,y in pp),same_rs=sum(route(x)['rs']==route(y)['rs'] for x,y in pp),
            main_identical_reply=sum(x['output']==y['output'] for x,y in pp if cells[x['cell_id']]['source']=='state_main'))
    entries={digest(e):e for w in writers for e in w['snapshot']['entries']}
    parse=[]
    for w in writers:
        try:body=json.loads(w['output']);plain_valid=True
        except json.JSONDecodeError:body=None;plain_valid=False
        fenced=w['output'].strip().startswith('```')
        parse.append(dict(phase=w['phase'],transition=w['transition'],length=w['finish_reason']=='length',fenced=fenced,
             empty_delta=plain_valid and body=={'operations':[]},snapshot_entries=len(w['snapshot']['entries'])))
    writer_stats=dict(calls=88,transitions=dict(collections.Counter(w['transition'] for w in writers)),
          by_phase={p:dict(collections.Counter(w['transition'] for w in writers if w['phase']==p)) for p in writer_profile},
          errors=dict(collections.Counter(w['decode_error'] for w in writers if w['decode_error'])),
          empty_valid_operations=sum(p['empty_delta'] for p in parse),unique_accepted_entries=len(entries),
          entry_status=dict(collections.Counter(e['status'] for e in entries.values())),
          rendered_state_entries=dict(collections.Counter(str(len(json.loads(r['state_text'])['entries'])) for r in results.values() if r.get('state_text'))),
          length_stops=sum(p['length'] for p in parse),parse_length_fence=dict(collections.Counter(str((p['transition'],p['length'],p['fenced'])) for p in parse)),
          capacity_rejections=sum('capacity' in (w['decode_error'] or '') for w in writers),
          max_snapshot_gaps=max(len(w['snapshot'].get('coverage_gaps',[])) for w in writers),
          accepted_archives=0,accepted_withdrawals=0,accepted_supersessions=0,
          maintenance_cost=writer_profile,source_review=summary['state_source_target_coverage'])
    by_bank={}
    for bid in {u['bank_id'] for u in units.values()}:
        initial=[w for w in writers if blueprints[w['blueprint_id']].get('bank_id')==bid and w['phase']=='initial_history_construction']
        us=[u for u in units.values() if u['bank_id']==bid];uids={u['unit_id'] for u in us}
        upd=[w for w in writers if blueprints[w['blueprint_id']].get('unit_id') in uids]
        by_bank[bid]=dict(initial_calls=len(initial),update_calls=len(upd),branches=len(us),observed_user_turns=sum(len(u['user_turns']) for u in us),
            initial_wall_s=sum(sum(w['timing_ns'].values())/1e9 for w in initial),update_wall_s=sum(sum(w['timing_ns'].values())/1e9 for w in upd))
    length={}
    for kind in ('original_PM','existing_constructed_J06','new_controlled','existing_P4_regression'):
        for arm in ARMS:
            cc=[c for c in public_cells if c['construction']==kind and c['arm']==arm]
            length[kind+'/'+arm]=dict(planned=len(cc),length_stops=sum(c['length_terminated'] for c in cc),
                quality_when_length=dict(collections.Counter(c['semantic_success'] for c in cc if c['length_terminated'])),
                semantic_impact=dict(collections.Counter(c['length_semantic_impact'] for c in cc if c['length_terminated'])))
    runtime=dict(run_id=head['run_id'],execution_head=head['execution_code_sha'],manifest_file_sha256=head['manifest_sha256'],
        material_sha256=head['material_freeze_sha256'],policy_sha256=head['policy_sha256'],
        ledger_sha256=sha_file(RUN/'model/LEDGER.001.jsonl'),ledger_head=chain,ledger_events=len(events),
        attempts=len(attempts),attempt_kinds=dict(collections.Counter(r['kind'] for r in attempts)),
        failures=sum(r['status']!='completed' for r in attempts),true_retries=retry_count(attempts),
        original_export_retries=json.loads((RUN/'export/cost.json').read_text())['retries'],raw_cost_preserved=True,
        gpu_wall_seconds=events[-1]['gpu_seconds'],model_loads=len([e for e in events if e['event']=='LOAD_OK']),
        load_worker_s=load_event['measurement']['load_ns']/1e9,load_supervisor_s=load_event['measurement']['supervisor_load_ns']/1e9,
        session_to_load_ok_s=load_event['session_elapsed_s'],units_completed=42,all_sources_verified=True,
        physical_cost_by_kind={k:profile([r for r in attempts if r['kind']==k]) for k in ('state_writer','control','terminal')},
        model_bytes_verification_cpu_s=events[0]['cpu_seconds'],
        ledger_generation_sum_s=sum(e['generation_ns']/1e9 for e in ledger_results),
        worker_pids=sorted({v['started']['pid'] for v in returned.values()}),
        independent_cross_process_recovery_tested=False,
        note='One live model process; per-turn objects reconstructed from disk. Neither a process restart nor a second independent deployment was executed.')
    public=dict(protocol='naa-state-scientific-review-20261130-v1',runtime=runtime,
        review=dict(method='single_AI_assisted',blinded_to_method=False,independent_human_completed=0,
                    actual_reply_reviews=144,new_reviews=127,unchanged_prior_reviews=17,writer_output_reviews=88,source_targets=21,accepted_entry_reviews=1,
                    preselected_human_pairs=12,preselected_human_responses=24),
        quality={k:summary[k] for k in ('cells','primary_and_secondary','regression_final','construction_counts','state_fidelity')},
        writers=writer_stats,method_costs=per_arm,shared_writer_by_bank=by_bank,
        reply_equivalence=same,length=length,cells=public_cells,
        unknown_policy='Frozen scorer; no unknown promoted to pass, no change in main comparisons or denominators.',
        identifiability='All108 new state-enhanced replies received zero accepted entries plus coverage gaps. Results do not establish the benefit or lack of benefit of a successfully maintained goal state.')
    public_dir=Path(a.out);public_dir.mkdir(parents=True,exist_ok=False)
    dump(public_dir/'RESULTS.json',public)
    lines(public_dir/'CALLS.jsonl',[{k:r[k] for k in ('attempt_id','logical_id','kind','status','request_sha256','model_input_sha256','input_tokens','output_tokens','generation_s','finish_reason','reply_sha256')} for r in attempts])
    lines(public_dir/'WRITERS.jsonl',[{k:r[k] for k in ('index','blueprint_id','phase','output_sha256','snapshot_sha256','transition','finish_reason','decode_error','parsed_json','operations','accepted_entries','proposal_semantic_fidelity')} for r in jl(OUT/'writer_review88.private.jsonl')])
    lines(public_dir/'SOURCE_TARGETS.jsonl',[dict(target_id=r['target_id'],target_sha256=r['target_sha256'],snapshot_sha256=r['snapshot_sha256'],fields={k:v['status'] for k,v in r['fields'].items()}) for r in jl(OUT/'source_targets21.private.jsonl')])
    # Reproducibility fingerprints, no raw responses, source dialogue or reviewer identity.
    evidence=[RUN/'export/EXPORT_SUMMARY.json',RUN/'export/cost.json',RUN/'export/attempts.private.jsonl',RUN/'export/results.private.jsonl',RUN/'export/writers.private.jsonl',RUN/'model/LEDGER.001.jsonl',MATERIAL/'FREEZE.json',OVERLAY/'FREEZE.json',OUT/'SOURCE_BINDING.json',REVIEW/'ratings.all144.private.jsonl',REVIEW/'CORRECTION.json',OUT/'writer_review88.private.jsonl',OUT/'source_targets21.private.jsonl',OUT/'state_entry1.private.jsonl',OUT/'resource_review144.private.jsonl',REVIEW/'case_notes144.private.jsonl',OUT/'human12/REVIEW.html',OUT/'human12/KEY.DO_NOT_GIVE_REVIEWER.private.jsonl',score/'SCORING_RECEIPT.json',score/'SUMMARY.json']
    dump(public_dir/'EVIDENCE.json',dict(files=[dict(path=str(p),sha256=sha_file(p),bytes=p.stat().st_size) for p in evidence],
        raw_seal_unmodified=True,formal_answers_unopened=True,no_model_calls=True))
    print(json.dumps(dict(public=str(public_dir),complete_positions=len(public_cells),true_retries=runtime['true_retries'])))


def verify_public(a):
    """Recompute the quality arithmetic without private dialogues or review identities."""
    from metacom_pm.need_aware.evaluation.system_v2 import paired
    data=json.loads((Path(a.out)/'RESULTS.json').read_text());rows=data['cells']
    rr=[dict(r,owner=r['cluster'],history_family=r['cluster']) for r in rows]
    for group,expected in data['quality']['cells'].items():
        source,arm=group.split('/');part=[r for r in rr if r['source']==source and r['arm']==arm]
        assert len(part)==expected['planned']
        assert dict(collections.Counter(r['semantic_success'] for r in part))==expected['semantic']
    for expected in data['quality']['primary_and_secondary']:
        actual=paired(rr,'state_main',expected['control'],expected['candidate'])
        assert actual==expected,(actual,expected)
    calls=jl(Path(a.out)/'CALLS.jsonl')
    assert retry_count(calls)==data['runtime']['true_retries']==0
    for kind,expected in data['runtime']['physical_cost_by_kind'].items():
        assert profile([r for r in calls if r['kind']==kind])==expected
    print(json.dumps(dict(public_quality_and_cost_recomputed=True,cells=len(rows),calls=len(calls),paired_contrasts=5)))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','show','derive','verify-public']);p.add_argument('--start',type=int,default=0);p.add_argument('--end',type=int,default=4);p.add_argument('--out');a=p.parse_args()
    if a.command=='prepare':prepare()
    elif a.command=='show':show(a)
    else:
        if not a.out:p.error('derive needs a new --out directory')
        verify_public(a) if a.command=='verify-public' else derive(a)
