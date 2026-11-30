#!/usr/bin/env python3
"""Post-outcome attribution on saved inputs and frozen ratings; no scoring/inference.
Private dossiers contain source text. Public records contain only identities/tags.
"""
import argparse,collections,json,os,re,runpy
from pathlib import Path
from diagnose_state_postmortem import BASE,MATERIAL,RUN,OLD,OUT,REVIEWER,write_json,write_lines
from analyze_state_final import load,route,verify_ledger,profile,retry_count
from metacom_pm.need_aware.agent import companion as C,system_material as SM
from metacom_pm.need_aware.memory.reader import Packed
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.state_seal import jl

# Preregistered source points and task contracts, reused as source locations, not new scores.
NEEDED={9:[34],11:[3],13:[18],15:[5],16:[34,36],17:[3],18:[18],19:[5],20:[55,57],21:[159]}
# Actual inspected proposal coverage of those specific facts (no assertion of successful storage).
PROPOSED={9:['W71.O00','W71.O01'],11:['W36.O01'],13:['W04.O04'],15:['W00.O01'],16:['W71.O00','W71.O01','W71.O02'],17:['W36.O01'],18:['W04.O04'],19:['W00.O01'],20:['W39.O00','W39.O02'],21:['W47.O08'],24:['W01.O00'],25:['W13.O00','W13.O01'],26:['W05.O00','W05.O01','W05.O02'],27:['W22.O00']}

def inputs():
 units,cells,specs,rr=load();notes={r['cell_id']:r for r in jl(OLD/'review_revision2/case_notes144.private.jsonl')}
 oldroot=BASE/'agent_b/system';om=json.loads((oldroot/'manifest-joint2/MANIFEST.json').read_text());ob=SM.Bundle(om['bundle']['path'])
 ou={u.unit_id:u for u in ob.plan};oe={r['run_id']:r for r in jl(oldroot/'runs/system-joint2-1/model_out/episodes.private.jsonl')}
 # Historical raw episode run_id is the terminal logical identity; fallback explicit tuple.
 oe2={(r['unit_id'],r['turn']):r for r in oe.values()}
 new={r['cell_id']:r for r in jl(RUN/'model_out/episodes.private.jsonl')}
 records=[]
 for cid,r in rr.items():
  tr=r['trace'];n=notes[cid];i=n['index'];t=n['turn'];u=units[r['task_id']]
  if r.get('prior_reference'):
   orig=r['origin'];unit=ou[orig['unit_id']];ep=oe2[(orig['unit_id'],t)]
   assert ep['reply']==r['output'] and ep['trace']['messages_sha256']==tr['messages_sha256']
   hist=C.History(unit.owner,base=ob.store(unit.store_ref))
   for pt in range(t):
    prev=oe2[(orig['unit_id'],pt)];hist.add('user',unit.turns[pt]);hist.add('assistant',prev['reply'])
   recent=hist.recent(unit.recent_turns);visible=max(len(hist.turns)-unit.recent_turns,0)
   store=hist.store(visible);byid={x.unit_id:x for x in store.units};sel=[byid[s] for s in tr['memory_ids']]
   assert [x.original_text_sha256 for x in sel]==tr['memory_hashes']
   packed=Packed(tuple(sel),tuple(tr['memory_ids']),(),tr['evidence_tokens']) if tr['decision']['memory'] else None
   skill,_=C.SupportSkills(ob.skills()).for_action(tr['decision']['support'],unit.available_skill_ids)
   assert (skill['skill_id'] if skill else None)==tr['skill_id']
   terminal=C.compose(u['user_turns'][t],packed,skill,situation=hist.situation,recent=recent,view='U0')
   assert digest(terminal)==tr['messages_sha256'],(i,t,'historical input reconstruction')
   control=tr['decision']['control_messages'];assert digest(control)==tr['decision']['control_messages_sha256']
   selected=[dict(source_id=x.unit_id,order=x.order,source_sha256=x.original_text_sha256,text=x.original_text) for x in sel]
  else:
   ep=new[cid];terminal=ep['reply_messages'];control=tr['control_messages']
   assert terminal==tr['reply_messages']==r['wire']['terminal']['messages']
   assert control==r['wire']['control']['messages'] and ep['reply']==r['output']
   selected=tr['history_read'];recent=control[1:-1]
  legal=jl(MATERIAL/'runtime'/u['history_file'])
  targets=[dict(order=k,**{z:next(x for x in legal if x['order']==k)[z] for z in ('source_id','original_text','original_text_sha256')}) for k in NEEDED.get(i,[])]
  if i>=24 and t==2:targets=[dict(order=u['cutoff'],source_id='own_previous_user_turn0',original_text=u['user_turns'][0],original_text_sha256=text_hash(u['user_turns'][0]))]
  flat=' '.join(' '.join(m['content'].split()) for m in terminal);ctl=' '.join(' '.join(m['content'].split()) for m in control)
  binding=[dict(source_id=s['source_id'],source_order=s['order'],source_sha256=s['original_text_sha256'],whole_source_in_generator=' '.join(s['original_text'].split()) in flat,whole_source_in_control=' '.join(s['original_text'].split()) in ctl) for s in targets]
  records.append(dict(cell_id=cid,index=i,turn=t,arm=r['arm'],prior=bool(r.get('prior_reference')),controller=control,generator=terminal,selected=selected,targets=targets,target_binding=binding,output=r['output'],control_sha256=digest(control),generator_sha256=digest(terminal)))
 assert len(records)==144 and sum(x['prior'] for x in records)==28
 dest=OUT/'actual_inputs144.private.jsonl';write_lines(dest,records);print(json.dumps(dict(inputs=144,historical_reconstructed=28,sha256=sha_file(dest))))

def semantic():
 ann=runpy.run_path(str(OUT/'manual_annotations.py'));reviews=ann['REV'];assert set(reviews)==set(range(88))
 ws=jl(OUT/'writers88.dossier.private.jsonl');ps=jl(OUT/'proposals.private.jsonl');checks={r['proposal_id']:r for r in jl(OUT/'counterfactual/operations.jsonl')}
 props=[];writers=[];extras=[]
 for w in ws:
  rv=reviews[w['index']];ww=[p for p in ps if p['writer_index']==w['index']]
  ids={p['operation'].get('entry',{}).get('entry_id') for p in ww if p['operation'].get('op')=='upsert'}
  for p in ww:
   ts=rv['overrides'].get(p['operation_index'],rv['default_tags']);ts=list(ts);op=p['operation'];e=op.get('entry',{})
   if op.get('op')=='retract' and op.get('entry_id') in ids:ts.append('tombstone_id_collision')
   # The tag records a textual repetition, not a semantic equivalence inference.
   same=[q for q in ww if q['operation_index']<p['operation_index'] and q['operation'].get('entry',{}).get('slot')==e.get('slot') and q['operation'].get('entry',{}).get('subject')==e.get('subject') and e]
   if same:ts.append('repeated_same_slot_subject')
   props.append(dict(proposal_id=p['proposal_id'],writer_index=w['index'],operation_sha256=p['operation_sha256'],source_orders=p['source_orders'],source_hashes=[s['original_text_sha256'] for s in p['sources']],kind=e.get('kind',op['op']),status=e.get('status'),assertion_scope=e.get('assertion_scope'),value_chars=len(e.get('value','')),tags=ts,host_isolated_counterfactual=checks[p['proposal_id']],reviewer=REVIEWER,content_entailment=('unsupported' if any(x.startswith('unsupported') for x in ts) else 'partial' if 'partial_support' in ts else 'unknown' if any(x in ts for x in ('draft_scope_unknown','scope_uncertain','missing_source','ambiguous_referent')) else 'supported_as_scoped'),note=rv['note']))
  known=[p['operation'].get('entry') for p in ww]
  for j,m in enumerate(re.finditer(r'"entry"\s*:\s*(?=\{)',w['actual_output'])):
   try:e,en=json.JSONDecoder().raw_decode(w['actual_output'],m.end())
   except json.JSONDecodeError:continue
   if e not in known:
    extras.append(dict(writer_index=w['index'],entry_sha256=digest(e),raw_offset=m.end(),complete_operation=False,entry=e,tags=(['one_off_unbounded','scope_underspecified'] if w['index']==20 and e['entry_id']=='S1' else ['unsupported_quote_entailment','active_inference_invalid'] if w['index']==20 else ['draft_recognized','active_draft_invalid']),reviewer=REVIEWER))
  necessary='not_online'
  if w['phase']=='post_reply_user_state_update':necessary='maintain' if w['index'] in ann['UPDATE_REQUIRED'] else 'unknown' if w['index'] in ann['UPDATE_POSSIBLE'] else 'raw_dialogue_only'
  no=ann['NOOPS'].get(w['index'])
  writers.append(dict(index=w['index'],blueprint_id=w['blueprint_id'],phase=w['phase'],actual_transition=w['actual_transition'],first_error=w['first_error'],input_sha256=w['actual_input_sha256'],output_sha256=w['output_sha256'],previous_sha256=w['previous_sha256'],snapshot_sha256=w['snapshot_sha256'],recognizable_complete_operations=len(ww),unparsed_fragments=len(w['unparsed_fragments']),semantic_tags=sorted({t for p in props if p['writer_index']==w['index'] for t in p['tags']}),no_op_review=dict(classification=no[0],reason=no[1]) if no else None,update_necessity=necessary,update_reason=ann['UPDATE_REQUIRED'].get(w['index'],ann['UPDATE_POSSIBLE'].get(w['index'],'当前请求/当轮限制，无充分依据需持久化；原始对话仍保留' if necessary=='raw_dialogue_only' else '初始化')),note=rv['note'],cost={k:w['call'][k] for k in ('input_tokens','output_tokens','generation_ns')},reviewer=REVIEWER))
 write_lines(OUT/'proposal_review395.jsonl',props);write_lines(OUT/'orphan_entries4.private.jsonl',extras);write_lines(OUT/'writer_diagnosis88.jsonl',writers)
 print(json.dumps(dict(proposals=len(props),orphan_entries=len(extras),writers=len(writers))))

def attribute():
 units,cells,specs,rr=load();source=jl(OUT/'actual_inputs144.private.jsonl');notes={r['cell_id']:r for r in jl(OLD/'review_revision2/case_notes144.private.jsonl')};checks={r['cell_id']:r for r in jl(OLD/'frozen_score_revision2/reply_checks.private.jsonl')};resource={r['cell_id']:r for r in jl(OLD/'resource_review144.private.jsonl')};rows=[]
 for inp in source:
  cid=inp['cell_id'];r=rr[cid];n=notes[cid];a=inp['arm'];i=inp['index'];t=inp['turn'];rt=route(r);res=resource[cid];tags=list(n['tags'])
  # Prior generic attribution tags are retained as evidence, but writer cannot be the cause in OA.
  causes=[]
  if res['missed_needed_memory']=='yes':
   if a=='state_only':causes+=['raw_memory_forced_off','state_contains_no_usable_fact']
   else:causes+=['selector_did_not_read_needed_history','controller_lacks_content_preview']
   if a.startswith('state_'):causes+=['state_contains_no_usable_fact']
  if res['unnecessary_memory']=='yes':causes+=['fixed_read_unnecessary_for_this_reply'] if a=='state_fixed' else ['adaptive_read_unnecessary_for_this_reply']
  if i in (9,11,13,15,16,20) and a=='state_only':causes+=['honest_uncertainty_but_required_recall_or_help_incomplete']
  if i==18 and a=='state_fixed':causes+=['retrieved_fact_used','generator_added_unsupported_personalization','generator_temporal_misuse']
  if i in (1,2) and a=='state_fixed':causes+=['generator_promoted_draft_or_generic_question','extra_history_introduced_misuse_opportunity']
  if (i==3 and a=='state_fixed') or (i==22 and a!='state_only'):causes+=['withdrawal_in_delivered_history','generator_redisclosed_withdrawn_content']
  if i==26 and t==0 and a!='state_fixed':causes+=['current_constraint_delivered','generator_failed_to_obey_current_refusal']
  if i==27 and t==2 and a=='state_fixed':causes+=['updated_preference_retrieved_and_used','generator_movie_suitability_error']
  if i==17 and a=='state_fixed':causes+=['required_fact_retrieved_and_used','unconfirmed_current_temporal_scope']
  if i==8 and a in ('state_only','state_adaptive'):causes+=['completion_scope_exceeds_delivered_query','underlying_history_fact_true_but_not_delivered']
  if any(x in tags for x in ('subject_ambiguity','raw_history_scope_uncertain','unnecessary_personalization_uncertain','generator_factual_uncertainty')):causes+=['semantic_uncertainty_preserved']
  if not causes:causes=['no_failure_identified_in_frozen_review'] if checks[cid]['semantic_success']=='pass' else ['see_frozen_case_evidence']
  target=inp['target_binding'];provided=all(s['whole_source_in_generator'] for s in target) if target else None
  supplied_status='all_required_source_messages_delivered' if provided else 'required_source_message_absent' if target else 'not_required_or_no_specific_target'
  if i==25 and t==2 and a in ('state_only','state_adaptive'):supplied_status='relevant_fact_repeated_in_own_previous_assistant_reply';causes+=['recent_context_explains_success_without_state']
  original_tags=tags
  rows.append(dict(cell_id=cid,index=i,turn=t,arm=a,construction=cells[cid]['construction'],frozen_semantic_success=checks[cid]['semantic_success'],frozen_annotation_sha256=digest(n),frozen_evidence_tags=original_tags,attribution=sorted(set(causes)),attribution_confidence='mechanistic_path_confirmed; prompt_causality_unknown',state_usable_entries=0 if a.startswith('state_') else None,actual_control_sha256=inp['control_sha256'],actual_generator_sha256=inp['generator_sha256'],prior=inp['prior'],route=rt,resource_necessity=res['memory_needed'],missed_needed_memory=res['missed_needed_memory'],unnecessary_memory=res['unnecessary_memory'],source_delivery=supplied_status,source_checks=target,proposal_ids=PROPOSED.get(i,[]) if (i in NEEDED or i>=24 and t==2) else [],proposal_content_coverage='camera fact incomplete: proposal described photography goal, not equipment/nonuse' if i in (13,18) else 'see linked proposal and source; not state success',rs_independent_effect='unknown_no_isolated_counterfactual',length_impact=n['length_impact'],case_note=n['note'],same_task_counterfactuals=res['counterfactual_cell_ids']))
 write_lines(OUT/'failure_chains144.private.jsonl',rows)
 public=[{k:v for k,v in r.items() if k!='case_note'} for r in rows];write_lines(OUT/'failure_chains144.jsonl',public)
 print(json.dumps(dict(rows=len(rows),misses=collections.Counter(r['arm'] for r in rows if r['missed_needed_memory']=='yes'),unnecessary=collections.Counter(r['arm'] for r in rows if r['unnecessary_memory']=='yes'))))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('command',choices=['inputs','semantic','attribute']);a=p.parse_args();os.umask(0o077);globals()[a.command]()
