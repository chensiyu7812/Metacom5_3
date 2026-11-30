#!/usr/bin/env python3
"""Reproducible public postmortem aggregates. Semantic tags are attributed annotations.
No new score/model result is inferred from a parser or a diagnostic tag.
"""
import argparse,collections,json,statistics
from pathlib import Path
from diagnose_state_postmortem import BASE,MATERIAL,RUN,OLD,OUT,write_json,write_lines
from analyze_state_final import retry_count,verify_ledger
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.evaluation.state_seal import jl
DOC=Path(__file__).resolve().parents[2]/'docs/need_aware_agent_20261127'

def counts(rows,k):return dict(collections.Counter('null' if r[k] is None else r[k] for r in rows))
def distribution(values):
 values=sorted(values)
 if not values:return dict(n=0)
 position=(len(values)-1)*0.9;lo=int(position);hi=min(lo+1,len(values)-1)
 return dict(n=len(values),total=sum(values),min=values[0],median=statistics.median(values),p90=values[lo]+(values[hi]-values[lo])*(position-lo),max=values[-1])
def cost(rows):
 return dict(n=len(rows),input_tokens=sum(r['cost']['input_tokens'] for r in rows),output_tokens=sum(r['cost']['output_tokens'] for r in rows),generation_s=sum(r['cost']['generation_ns'] for r in rows)/1e9)

def aggregate(root):
 root=Path(root);ws=jl(root/'WRITERS88.jsonl');ps=jl(root/'PROPOSALS395.jsonl');chains=jl(root/'CHAINS144.jsonl');cf=jl(root/'COUNTERFACTUAL88.jsonl');ext=jl(root/'REPRESENTATION88.jsonl');op=jl(root/'REPRESENTATION395.jsonl');prior=json.loads((DOC/'state_scientific_results_20261130/RESULTS.json').read_text());att=jl(root/'CALLS320.jsonl')
 scen={s:dict(accepted=sum(r['scenarios'][s]['accepted'] for r in cf),nonempty_accepted=sum(r['scenarios'][s]['accepted'] and r['scenarios'][s].get('operation_count',0)>0 for r in cf),by_phase={ph:sum(r['scenarios'][s]['accepted'] for r in cf if ws[r['index']]['phase']==ph) for ph in {w['phase'] for w in ws}},rejections=dict(collections.Counter(r['scenarios'][s].get('rejection') for r in cf if not r['scenarios'][s]['accepted']))) for s in cf[0]['scenarios']}
 compact=[r for r in cf if r['lengths']['compact_valid_json_tokens'] is not None]
 summary=dict(protocol='naa-state-postmortem-v1',post_outcome=True,original_scoring_changed=False,new_inference=0,review_method='single AI-assisted analysis; independent humans=0',counts=dict(writers=88,complete_operations=395,orphan_entries=4,unparsed_fragments=27,fragments_overlapping_orphan_entries=2,reply_positions=144,new_replies=116,reused_replies=28),
  counterfactual=scen,representation_alias=dict(accepted=sum(r['accepted'] for r in ext),rejections=dict(collections.Counter(r.get('rejection') for r in ext if not r['accepted'])),isolated_operations_accepted=sum(r['accepted'] for r in op),isolated_rejections=dict(collections.Counter(r.get('rejection') for r in op if not r['accepted'])),interpretation='Original per-call prestate, never chained; exact text-to-quote alias preserves quote bytes; host acceptance is not semantic fidelity.'),
  proposals=dict(kinds=counts(ps,'kind'),scopes=counts(ps,'assertion_scope'),tags=dict(collections.Counter(t for p in ps for t in p['tags'])),source_text_consistency=counts(ps,'content_entailment'),note='Overlapping posthoc tags, not accuracy; quoted/draft/withdrawn content can be textually present yet invalid as active user state; 4 orphan entries and 27 fragments reported separately.'),
  noops=dict(counts=dict(collections.Counter(w['no_op_review']['classification'] for w in ws if w['no_op_review'])),cost=cost([w for w in ws if w['no_op_review']])),
  writer_cost_by_outcome={k:cost([w for w in ws if w['actual_transition']==k]) for k in {w['actual_transition'] for w in ws}},writer_cost_by_phase={k:cost([w for w in ws if w['phase']==k]) for k in {w['phase'] for w in ws}},update_necessity={k:cost([w for w in ws if w['update_necessity']==k]) for k in ('maintain','raw_dialogue_only','unknown')},
  compact_json_diagnostic=dict(complete_json_envelopes=len(compact),actual_generated_tokens=sum(r['lengths']['output_tokens'] for r in compact),cpu_compact_body_tokens=sum(r['lengths']['compact_valid_json_tokens'] for r in compact),real_model_savings_measured=False),
  runtime=prior['runtime'],frozen_quality=prior['quality'],method_costs=prior['method_costs'],length=prior['length'],reply_equivalence=prior['reply_equivalence'],
  decisions={a:dict(n=len(sub:=[r for r in chains if r['arm']==a]),actions=dict(collections.Counter(r['route']['action'] for r in sub)),memory_reads=sum(r['route']['memory'] for r in sub),rs_reads=sum(r['route']['rs'] for r in sub),memory_needed=counts(sub,'resource_necessity'),misses=counts(sub,'missed_needed_memory'),unnecessary=counts(sub,'unnecessary_memory'),parse_failures=sum(bool(r['route']['parse_failure']) for r in sub),fallbacks=sum(r['route']['fallback'] for r in sub),frozen_quality=counts(sub,'frozen_semantic_success')) for a in {r['arm'] for r in chains}},
  failure_attribution=dict(collections.Counter(c for r in chains for c in r['attribution'])),
  preserved_limitations=['No active state reached any reply; state-method effect is not identified.','All current semantic analysis is posthoc, AI assisted, not independent human review.','No inference causal effect from counterfactual host acceptance.','No formal dataset opened; no prompt/weight change tested.'])
 assert len(att)==320 and retry_count(att)==0
 summary['proposal_volume']={phase:dict(complete_operations=distribution([w['recognizable_complete_operations'] for w in ws if w['phase']==phase]),input_tokens=distribution([w['cost']['input_tokens'] for w in ws if w['phase']==phase]),output_tokens=distribution([w['cost']['output_tokens'] for w in ws if w['phase']==phase]),upsert_value_characters=distribution([p['value_chars'] for p in ps if p['kind']!='retract' and ws[p['writer_index']]['phase']==phase])) for phase in sorted({w['phase'] for w in ws})}
 summary['proposal_volume_note']='Complete recognizable operations only; truncated/malformed material remains separate. Character length is Unicode code points, not model tokens; p90 uses linear interpolation.'
 summary['no_entry_content_change_online']=cost([w for w in ws if w['phase']=='post_reply_user_state_update' and w['index']!=83])
 summary['terminal_updates_no_observed_future']=cost([w for w in ws if w.get('no_future_reply_in_branch')])
 return summary

def build(out):
 out=Path(out);out.mkdir(parents=True,exist_ok=False)
 ws=jl(OUT/'writer_diagnosis88.jsonl');raw=jl(OUT/'writers88.dossier.private.jsonl');bps={r['request_blueprint_id']:r for r in jl(MATERIAL/'runtime/writer_updates.private.jsonl')};units={r['unit_id']:r for r in jl(MATERIAL/'runtime/tasks.private.jsonl')}
 for w in ws:
  w.pop('reviewer');w.pop('note');b=bps.get(w['blueprint_id']);w['no_future_reply_in_branch']=bool(b and b['turn']==len(units[b['unit_id']]['user_turns'])-1)
  if w['no_op_review']:w['no_op_review'].pop('reason')
  w.pop('update_reason')
 ps=jl(OUT/'proposal_review395.jsonl')
 for p in ps:p.pop('note');p.pop('reviewer')
 for name,rows in [('WRITERS88.jsonl',ws),('PROPOSALS395.jsonl',ps),('CHAINS144.jsonl',jl(OUT/'failure_chains144.jsonl')),('COUNTERFACTUAL88.jsonl',jl(OUT/'counterfactual/writers88.jsonl')),('REPRESENTATION88.jsonl',jl(OUT/'counterfactual/exact_text_alias88.jsonl')),('REPRESENTATION395.jsonl',jl(OUT/'counterfactual/exact_text_alias395.jsonl')),('CALLS320.jsonl',jl(RUN/'export/attempts.private.jsonl'))]:write_lines(out/name,rows)
 extras=[{k:v for k,v in r.items() if k not in ('entry','reviewer')} for r in jl(OUT/'orphan_entries4.private.jsonl')];write_lines(out/'ORPHAN_ENTRIES4.jsonl',extras)
 # Incomplete bytes remain private; identities and recognisable semantics are inspectable locally.
 fragment_notes={(17,0):'one-off email interpretation; cited source supports request',(26,0):'recipe/restaurant task content recognizable; evidence not yet generated',(27,0):'draft kitchen routine; incomplete source number must not be completed',(33,0):'draft explicitly recognized but active; complete inner entry retained separately',(33,1):'draft explicitly recognized but active; complete inner entry retained separately',(36,0):'recognition preference fragment; evidence not generated',(44,0):'partial value supported as current fatigue, not stable preference',(61,0):'one-off writing task; evidence missing'}
 fragments=[dict(writer_index=w['index'],fragment_index=j,raw_sha256=digest(f['raw']),offset=f['offset'],complete_operation=False,diagnosis=fragment_notes.get((w['index'],j),'Insufficient complete semantic value; keep unknown; do not complete output.')) for w in raw for j,f in enumerate(w['unparsed_fragments'])];write_lines(out/'FRAGMENTS27.jsonl',fragments)
 target_rows=jl(OLD/'source_targets21.private.jsonl');praw=jl(OUT/'proposals.private.jsonl');targets=[]
 tref={r['target_id']:r for r in jl(MATERIAL/'evaluation/state_fidelity_targets.private.jsonl')}
 for j,r in enumerate(target_rows):
  source=tref[r['target_id']]['source_record'];assert digest(source)==r['source_record_sha256']
  candidates=[p['proposal_id'] for p in praw if any(s['source_id']==source['source_id'] and s['original_text_sha256']==source['original_text_sha256'] for s in p['sources'])]
  targets.append(dict(index=j,target_id=r['target_id'],source_record_sha256=r['source_record_sha256'],source_order=source['order'],source_text_sha256=source['original_text_sha256'],frozen_fields={k:v['status'] for k,v in r['fields'].items()},complete_proposals_citing_same_record=candidates,qualification='Same-record linkage only; value may omit the target proposition. Frozen labels unchanged.'))
 write_lines(out/'SOURCE_POINTS21.jsonl',targets)
 # Ledger rehash and cost identity; no new scientific score calculation.
 events=jl(RUN/'model/LEDGER.001.jsonl');verify_ledger(events)
 summary=aggregate(out);assert summary['runtime']['ledger_sha256']==sha_file(RUN/'model/LEDGER.001.jsonl');write_json(out/'SUMMARY.json',summary)
 files=[OUT/'INPUTS.json',OUT/'manual_annotations.py',OUT/'actual_inputs144.private.jsonl',OUT/'writers88.dossier.private.jsonl',OUT/'proposal_review395.jsonl',OUT/'orphan_entries4.private.jsonl',OUT/'failure_chains144.private.jsonl',OLD/'review_revision2/ratings.all144.private.jsonl',OLD/'frozen_score_revision2/SUMMARY.json',RUN/'model/LEDGER.001.jsonl',RUN/'export/EXPORT_SUMMARY.json',RUN/'export/cost.json',RUN/'model_out/writers.private.jsonl',RUN/'model_out/episodes.private.jsonl',MATERIAL/'FREEZE.json']
 write_json(out/'EVIDENCE.json',dict(execution_head='b02ed65476a9734be7498ffb76e3c8ca254914f8',baseline_results_head='f2f314000e2bae72673526213d47582a48b82406',review_method='Codex/OpenAI assistant, single AI-assisted posthoc review; zero independent humans',private=[dict(path=str(p),sha256=sha_file(p)) for p in files],public={p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()},frozen_assets_modified=False))
 print(json.dumps(dict(output=str(out),writers=88,proposals=395,reply_chains=144,ledger_events=len(events),true_retries=0)))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('command',choices=['build','verify']);p.add_argument('--out',required=True);a=p.parse_args()
 if a.command=='build':build(a.out)
 else:
  out=Path(a.out);assert aggregate(out)==json.loads((out/'SUMMARY.json').read_text());ev=json.loads((out/'EVIDENCE.json').read_text());assert all(sha_file(out/k)==v for k,v in ev['public'].items());print('Public statistics and source-bound file digests reproduced; no model call.')
