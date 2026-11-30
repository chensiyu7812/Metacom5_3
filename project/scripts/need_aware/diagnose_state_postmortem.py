#!/usr/bin/env python3
"""Isolated, post-outcome CPU diagnostics; NEVER changes a frozen state or score.
Every counterfactual decodes one saved output against its ORIGINAL prestate.
No inference, output completion, semantic repair, or repaired-state chaining.
"""
import argparse,collections,copy,json,os,re
from pathlib import Path
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.data.valid_state import empty_state,verify_snapshot,apply_delta
from metacom_pm.need_aware.data.semantic_state_ops import semantic_writer_messages,bounded_decoder
from metacom_pm.need_aware.data.state_failure import failure_snapshot,classify_failure
from metacom_pm.need_aware.evaluation.state_seal import jl,writer_positions

BASE=Path('/opt/tokkio-data0/naa/20261129')
MATERIAL=BASE/'a_state/material_v4'
RUN=BASE/'agent_b/state_joint_final_v1/runs/state-joint-final-1'
OLD=BASE/'a_state/scientific_review_final_v1'
OUT=BASE/'a_state/postmortem_v1'
REVIEWER='Codex / OpenAI assistant; single AI-assisted post-outcome analysis; not independent human review'

def write_json(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def write_lines(p,rs):Path(p).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rs))

def strip_one_complete_fence(raw):
    m=re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*',raw,re.S)
    return (m.group(1),True) if m else (raw,False)

def recognizable_ops(raw):
    """Only actual complete objects, plus untouched partial fragments for reading.
    Never balance missing brackets/quotes or invent omitted values.
    """
    body,fenced=strip_one_complete_fence(raw);dec=json.JSONDecoder()
    try:
        obj=json.loads(body)
        if isinstance(obj,dict) and isinstance(obj.get('operations'),list):
            return [dict(operation=x,complete=True,offset=None) for x in obj['operations']],[],True
    except json.JSONDecodeError:pass
    marks=list(re.finditer(r'\{\s*"op"\s*:',raw));ops=[];fragments=[]
    for j,m in enumerate(marks):
        try:obj,end=dec.raw_decode(raw,m.start())
        except json.JSONDecodeError:
            end=marks[j+1].start() if j+1<len(marks) else len(raw)
            fragments.append(dict(offset=m.start(),raw=raw[m.start():end]))
        else:
            if isinstance(obj,dict) and 'op' in obj:ops.append(dict(operation=obj,complete=True,offset=m.start(),end=end))
    return ops,fragments,False

def normalize(raw,scenario,*,empty_previous):
    transformed=raw;changes=[]
    if scenario in ('fence','combined','neutral_defaults'):
        transformed,done=strip_one_complete_fence(transformed)
        if done:changes.append('remove_one_complete_external_fence')
    if scenario in ('active_null','combined','neutral_defaults'):
        try:obj=json.loads(transformed)
        except json.JSONDecodeError:return transformed,changes
        if isinstance(obj,dict) and isinstance(obj.get('operations'),list):
            for i,op in enumerate(obj['operations']):
                if not isinstance(op,dict) or op.get('op')!='upsert' or not isinstance(op.get('entry'),dict):continue
                e=op['entry']
                if e.get('status')=='active' and e.get('unknown_reason') is None:
                    changes.append(f'{i}:active_unknown_reason_null_or_absent_to_empty_string');e['unknown_reason']=''
                if scenario=='neutral_defaults':
                    if 'valid_until' not in e:e['valid_until']=None;changes.append(f'{i}:absent_valid_until_to_null')
                    # No previous entries exist in this run. No semantic links are inferred.
                    if 'supersedes' not in e and empty_previous:e['supersedes']=[];changes.append(f'{i}:absent_links_empty_when_original_prestate_empty')
            transformed=json.dumps(obj,ensure_ascii=False)
    return transformed,changes

def contexts():
    banks={b['bank_id']:b for b in jl(MATERIAL/'runtime/banks.private.jsonl')}
    histories={k:jl(MATERIAL/'runtime'/v['history_file']) for k,v in banks.items()}
    units={u['unit_id']:u for u in jl(MATERIAL/'runtime/tasks.private.jsonl')}
    bps={b['request_blueprint_id']:b for b in writer_positions(MATERIAL)}
    raw_rows=jl(RUN/'model_out/writers.private.jsonl');export={w['blueprint_id']:w for w in jl(RUN/'export/writers.private.jsonl')}
    states={}
    for p in (RUN/'model_out/states').rglob('*.json'):
        s=json.loads(p.read_text());verify_snapshot(s);states[s['snapshot_sha256']]=s
    assert len(states)==88
    for b in banks.values():
        s=empty_state(b['owner'],b['history_family']);states[s['snapshot_sha256']]=s
    out=[]
    for i,w in enumerate(raw_rows):
        bp=bps[w['blueprint_id']];prev=states[w['previous_sha256']];ew=export[w['blueprint_id']]
        assert w['output']==ew['output'] and w['snapshot']==ew['snapshot']
        key=bp.get('bank_id') or units[bp['unit_id']]['bank_id']
        records={r['source_id']:r for r in histories[key]}
        if bp['phase']=='initial_history_construction':
            delivered=[records[r['source_id']] for r in bp['legal_user_records']];cutoff=bp['cutoff']
        else:
            u=units[bp['unit_id']];t=bp['turn'];cutoff=bp['source_order']+1
            for n in range(t+1):
                q=u['user_turns'][n];r=dict(source_id=f"{u['unit_id']}:u{n}",owner_id=u['owner'],speaker='user',order=u['cutoff']+2*n,original_text=q,original_text_sha256=text_hash(q));records[r['source_id']]=r
            delivered=[records[f"{u['unit_id']}:u{t}"]]
        assert semantic_writer_messages(prev,delivered)==w['messages']
        assert digest(w['messages'])==w['messages_sha256']
        ops,fragments,envelope=recognizable_ops(w['output'])
        out.append(dict(index=i,writer=w,blueprint=bp,bank_id=key,previous=prev,delivered=delivered,records=records,cutoff=cutoff,ops=ops,fragments=fragments,envelope_after_fence_complete=envelope))
    assert len(out)==88
    return out,histories

def prepare():
    os.umask(0o077);OUT.mkdir(exist_ok=False)
    cc,hh=contexts();dossiers=[];proposals=[]
    for c in cc:
        w=c['writer'];source={r['order']:r for r in c['delivered']}
        for j,o in enumerate(c['ops']):
            p=o['operation'];e=p.get('entry',p) if isinstance(p,dict) else {};ev=e.get('evidence',[]) if isinstance(e,dict) else []
            refs=[x.get('source_order') for x in ev if isinstance(x,dict)] if isinstance(ev,list) else []
            proposals.append(dict(proposal_id=f'W{c["index"]:02d}.O{j:02d}',writer_index=c['index'],operation_index=j,operation=p,operation_sha256=digest(p),source_orders=refs,sources=[source[k] for k in refs if k in source],undelivered_orders=[k for k in refs if k not in source],fragment=False))
        dossiers.append(dict(index=c['index'],blueprint_id=w['blueprint_id'],bank_id=c['bank_id'],phase=w['phase'],previous_sha256=w['previous_sha256'],previous_entries=c['previous']['entries'],previous_gaps=c['previous'].get('coverage_gaps',[]),actual_input=w['messages'],actual_input_sha256=w['messages_sha256'],actual_output=w['output'],output_sha256=text_hash(w['output']),actual_transition=w['transition'],first_error=w['decode_error'],snapshot_sha256=w['snapshot']['snapshot_sha256'],delivered=c['delivered'],operations=c['ops'],unparsed_fragments=c['fragments'],complete_envelope_after_fence=c['envelope_after_fence_complete'],call=w['call'],timing_ns=w['timing_ns']))
    write_lines(OUT/'writers88.dossier.private.jsonl',dossiers);write_lines(OUT/'proposals.private.jsonl',proposals)
    write_json(OUT/'INPUTS.json',dict(execution_head='b02ed65476a9734be7498ffb76e3c8ca254914f8',results_commit='f2f314000e2bae72673526213d47582a48b82406',diagnosis_only=True,original_score_sha256=sha_file(OLD/'frozen_score_revision2/SUMMARY.json'),raw_writers_sha256=sha_file(RUN/'model_out/writers.private.jsonl'),export_sha256=sha_file(RUN/'export/EXPORT_SUMMARY.json'),all_actual_snapshots=88,all_lawful_histories=len(hh),lawful_records=sum(map(len,hh.values())),writer_inputs_reconstructed=88,complete_recognizable_operations=len(proposals)))
    print(json.dumps(dict(writers=len(dossiers),operations=len(proposals),fragments=sum(len(c['fragments']) for c in cc))))

def counterfactual():
    from metacom_pm.need_aware.evaluation.state_joint_adapter import JointAdapter
    binding=json.loads((BASE/'a_state/joint_final_v1/JOINT_STATE_BINDING.json').read_text())
    adapter=JointAdapter(BASE/'agent_b/state_joint_v4/bundle',RUN/'export',binding)
    decoder=bounded_decoder(adapter.native.count);cc,_=contexts();rows=[];opchecks=[]
    for c in cc:
        w=c['writer'];out=dict(index=c['index'],blueprint_id=w['blueprint_id'],original_previous_sha256=w['previous_sha256'],actual_input_sha256=w['messages_sha256'],actual_output_sha256=text_hash(w['output']),actual_transition=w['transition'],scenarios={})
        for scenario in ['frozen','active_null','fence','combined','neutral_defaults']:
            raw,changes=normalize(w['output'],scenario,empty_previous=not c['previous']['entries'])
            try:
                delta=decoder(raw,c['previous'],c['cutoff'],w['request_sha256'],c['delivered']);state=apply_delta(c['previous'],delta,c['records'])
            except (ValueError,KeyError,TypeError,IndexError) as e:
                result=dict(accepted=False,rejection=type(e).__name__+': '+str(e),changes=changes)
                if scenario=='frozen':assert classify_failure(e)==w['transition'] and failure_snapshot(c['previous'],c['delivered'],c['cutoff'],w['request_sha256'],classify_failure(e))==w['snapshot']
            else:
                result=dict(accepted=True,operation_count=len(delta['operations']),entry_statuses=dict(collections.Counter(e['status'] for e in state['entries'])),changes=changes,
                            counterfactual_snapshot_sha256=state['snapshot_sha256'],semantic_correctness='unknown_not_validated_by_host')
                if scenario=='frozen':assert state==w['snapshot']
            out['scenarios'][scenario]=result
        # Individual complete operations: diagnose additional barriers, never salvage a run.
        for j,o in enumerate(c['ops']):
            raw=json.dumps({'operations':[o['operation']]},ensure_ascii=False);raw,changes=normalize(raw,'neutral_defaults',empty_previous=not c['previous']['entries'])
            try:delta=decoder(raw,c['previous'],c['cutoff'],w['request_sha256'],c['delivered']);s=apply_delta(c['previous'],delta,c['records'])
            except (ValueError,KeyError,TypeError,IndexError) as e:result=dict(accepted=False,rejection=type(e).__name__+': '+str(e))
            else:result=dict(accepted=True,semantic_correctness='unknown')
            opchecks.append(dict(proposal_id=f'W{c["index"]:02d}.O{j:02d}',**result,changes=changes,isolated_original_prestate=True,cross_operation_lifecycle_not_tested=True))
        out['lengths']=dict(input_tokens=w['call']['input_tokens'],output_tokens=w['call']['output_tokens'],compact_valid_json_tokens=None,
            recognizable_value_characters=sum(len(str(o['operation'].get('entry',{}).get('value',''))) for o in c['ops'] if isinstance(o['operation'],dict)))
        cleaned,_=strip_one_complete_fence(w['output'])
        try:obj=json.loads(cleaned)
        except json.JSONDecodeError:pass
        else:out['lengths']['compact_valid_json_tokens']=adapter.native.count(json.dumps(obj,ensure_ascii=False,separators=(',',':')))
        rows.append(out)
    dest=OUT/'counterfactual';dest.mkdir(exist_ok=False)
    write_lines(dest/'writers88.jsonl',rows);write_lines(dest/'operations.jsonl',opchecks)
    summary={s:dict(accepted=sum(r['scenarios'][s]['accepted'] for r in rows),rejections=dict(collections.Counter(r['scenarios'][s].get('rejection') for r in rows if not r['scenarios'][s]['accepted']))) for s in rows[0]['scenarios']}
    write_json(dest/'SUMMARY.json',dict(scenarios=summary,disclaimer='CPU per-call counterfactual on original prestate/input. Never chain accepted proposals into later calls. Acceptance is not semantic correctness. No new facts or missing JSON endings added.'))
    print(json.dumps(summary,ensure_ascii=False))

def show(start,end,*,inputs=True):
    ps=jl(OUT/'proposals.private.jsonl')
    for w in jl(OUT/'writers88.dossier.private.jsonl')[start:end]:
        print('\nWRITER',w['index'],w['phase'],w['actual_transition'],w['first_error'])
        if inputs:
            for r in w['delivered']:print('SOURCE',r['order'],r['original_text'])
        for p in ps:
            if p['writer_index']==w['index']:print(p['proposal_id'],json.dumps(p['operation'],ensure_ascii=False,separators=(',',':')))
        for f in w['unparsed_fragments']:print('ACTUAL PARTIAL/UNPARSED',f['raw'])
        print('COUNTS',len(w['operations']),len(w['unparsed_fragments']))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','counterfactual','show']);p.add_argument('--start',type=int,default=0);p.add_argument('--end',type=int,default=4);p.add_argument('--no-inputs',action='store_true');a=p.parse_args()
    if a.command=='prepare':prepare()
    elif a.command=='counterfactual':counterfactual()
    else:show(a.start,a.end,inputs=not a.no_inputs)
