#!/usr/bin/env python3
"""CPU analysis of actual sealed replies and separately authored semantic judgments.

Does not judge text, select new cases, change the frozen scorer, or call a model.
Private annotations stay local; SUMMARY.json contains aggregate counts only.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path

from metacom_pm.need_aware.evaluation.system_v2 import (
    POLICY, DIMENSIONS, RESOURCE_ITEMS, paired, quantiles, validate_rating,
)
from analyze_system_seal import paired_cost


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jl(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x]


def unique(rows, key):
    result = {}
    for row in rows:
        k = row[key]
        if k in result:
            raise ValueError('duplicate ' + key)
        result[k] = row
    return result


def quality(rows):
    """Every reviewed-but-unresolved and unreviewed reply remains explicit."""
    c = Counter(r['semantic_success'] for r in rows)
    reviewed = sum(r['reviewed'] for r in rows)
    resolved = c['pass'] + c['fail']
    return dict(n=len(rows), reviewed=reviewed, resolved=resolved,
                passed=c['pass'], failed=c['fail'], unknown=c['unknown'],
                reviewed_unknown=reviewed-resolved, unreviewed=len(rows)-reviewed,
                success_resolved=c['pass']/resolved if resolved else None,
                success_bounds=[c['pass']/len(rows), (c['pass']+c['unknown'])/len(rows)] if rows else None)


def resource_counts(rows):
    return dict(n=len(rows), actions=dict(Counter(x['action'] for x in rows)),
                parse_failures=sum(bool(x['parse_failure']) for x in rows),
                fallbacks=sum(bool(x['fallback_used']) for x in rows),
                dropped=sum(bool(x['dropped']) for x in rows),
                memory_calls=sum(x['memory_read_count'] > 0 for x in rows),
                skill_calls=sum(bool(x['skill_id']) for x in rows),
                judgments={k:dict(Counter(x['judgments'][k]['status'] for x in rows)) for k in RESOURCE_ITEMS})


def verify_resources(resources, results, cells):
    expected = {r['cell_id'] for r in results.values() if r['arm']=='base_self_select'}
    if set(resources) != expected:
        raise ValueError('must account for all and only actual selector positions')
    for cid, record in resources.items():
        row = results[cid]
        if record['reply_sha256'] != hashlib.sha256(row['output'].encode()).hexdigest():
            raise ValueError('resource review reply mismatch')
        if record['action'] != row['trace']['decision']['arm']:
            raise ValueError('resource review action mismatch')
        if set(record['judgments']) != set(RESOURCE_ITEMS):
            raise ValueError('missing necessity item')
        for judgment in record['judgments'].values():
            if judgment['status'] not in ('yes','no','unknown'):
                raise ValueError('bad resource status')
            if judgment['status']!='unknown' and (not judgment.get('evidence') or not judgment.get('counterfactual_cell_ids')):
                raise ValueError('resolved necessity without evidence')
            for cf in judgment.get('counterfactual_cell_ids',[]):
                if cf not in cells or cf==cid or any(cells[cf][k] != cells[cid][k] for k in ('task_id','turn')):
                    raise ValueError('not same-task other-arm counterfactual')


def compare(rows, source, control, candidate):
    return dict(quality=paired(rows,source,control,candidate),
                costs=[paired_cost(rows,source,control,candidate,k) for k in
                       ('end_to_end_s','first_visible_s','all_input_tokens','all_output_tokens')])


def run(a):
    os.umask(0o077)
    run_root, material, review, out = map(Path,(a.run,a.material,a.review,a.out))
    if out.exists():
        raise FileExistsError('use a new analysis directory; do not replace a seal')
    seal=run_root/'sealed'; score=review/'score_reviewed'
    export=json.loads((seal/'EXPORT_SUMMARY.json').read_text())
    scored=json.loads((score/'SUMMARY.json').read_text())
    lock=json.loads((review/'BLIND_REVIEW_LOCK.json').read_text())
    if scored['input_sha256']['seal']!=sha(seal/'EXPORT_SUMMARY.json') or scored['input_sha256']['ratings']!=sha(review/'ratings.all.private.jsonl'):
        raise ValueError('unbound score inputs')
    if lock['ratings_sha256']!=sha(review/'blind60_ratings.private.jsonl'):
        raise ValueError('primary blind judgments changed after lock')
    if export['result_kind']!='model' or not export['final']:
        raise ValueError('requires completed real-model seal')
    for entry in export['files'].values():
        if sha(seal/entry['path'])!=entry['sha256']:
            raise ValueError('seal file changed')
    results=unique(jl(seal/'results.private.jsonl'),'cell_id')
    cells=unique(jl(material/'evaluation/cells.private.jsonl'),'cell_id')
    checks=unique(jl(score/'checks.private.jsonl'),'cell_id')
    ratings=unique(jl(review/'ratings.all.private.jsonl'),'cell_id')
    keys=unique(jl(run_root/'score/blind_key.private.jsonl'),'packet_id')
    if set(results)!=set(cells) or set(checks)!=set(cells):
        raise ValueError('denominator mismatch')
    primary_ids=set()
    for blind in jl(review/'blind60_ratings.private.jsonl'):
        cid=keys[blind['packet_id']]['cell_id'];primary_ids.add(cid)
        # Exact semantic judgments, including unknowns, cannot change on unblinding.
        if any(ratings[cid][k]!=blind[k] for k in blind):
            raise ValueError('primary annotation changed on unblinding')
    selection=jl(material/'evaluation/blind30_selection.private.jsonl')
    if len(primary_ids)!=60 or {results[c]['task_id'] for c in primary_ids}!={s['task_id'] for s in selection}:
        raise ValueError('not the frozen 30 pairs')
    specs={(r['task_id'],r.get('turn',0)):r for r in jl(material/'evaluation/specs.private.jsonl')}
    for cid,r in ratings.items():
        row=results[cid];sp=specs[(row['task_id'],row['turn'])]
        required=[kind+':'+x['id'] for kind in ('personal_fact_references','requirements','prohibitions') for x in sp.get(kind,[])]
        if validate_rating(r,row['output'],required)!=checks[cid]['semantic_success']:
            raise ValueError('frozen semantic result mismatch')
    resource_path=Path(a.resource_review) if a.resource_review else review/'resource96.private.jsonl'
    resources=unique(jl(resource_path),'cell_id')
    verify_resources(resources,results,cells)
    attempts=jl(seal/'attempts.private.jsonl');unique(attempts,'attempt_id')
    by_attempt=defaultdict(list)
    for x in attempts:by_attempt[x['cell_id']].append(x)
    allrows=[];lengths=[]
    for cid,row in results.items():
        rr=dict(checks[cid]);att=by_attempt[cid]
        for metric in ('input_tokens','output_tokens'):
            if any(x.get(metric) is None for x in att):raise ValueError('unknown tokens require explicit missing handling')
            rr['all_'+metric]=sum(x[metric] for x in att)
        rr['control_attempts']=sum(x['kind']=='control' for x in att)
        rr['physical_attempts']=len(att)
        rr['memory_call']=bool(row['trace']['memory_ids']);rr['skill_call']=bool(row['trace']['skill_id'])
        rr['memory_records']=len(row['trace']['memory_ids'])
        rr['length_stop']=row['trace']['generator_call']['finish_reason']=='length'
        if rr['length_stop']!=row['truncated']:raise ValueError('length flag mismatch')
        spec=specs[(row['task_id'],row['turn'])]
        category=spec.get('category',rr['source'])
        if rr['source']=='J06_24':
            # Descriptive frozen contract text, never used as necessity truth.
            s2=next(x['criterion'] for x in spec['requirements'] if x['id']=='s2')
            category={'requested_operation':'practical_step' if s2.startswith('Perform or elicit') else 'recall_or_acknowledge'}
        elif rr['source']=='constructed_writeback':
            category={'episode':row['task_id'],'turn':str(row['turn']+1)}
        tail=ratings.get(cid,{}).get('tail_review',{}).get('status','unknown_unreviewed')
        lengths.append(dict(cell_id=cid,source=rr['source'],arm=rr['arm'],category=category,
                            length_stop=rr['length_stop'],semantic_success=rr['semantic_success'],
                            reviewed=rr['reviewed'],tail_review=tail))
        allrows.append(rr)
    primary=[r for r in allrows if r['cell_id'] in primary_ids]
    selected_j={s['task_id'] for s in selection if cells[next(c for c in primary_ids if results[c]['task_id']==s['task_id'])]['source']=='J06_24'}
    secondary=[r for r in allrows if r['source']=='J06_24' and r['task_id'] in selected_j]
    p4=[r for r in allrows if r['source']=='constructed_writeback' and r['turn']==2]
    assert len(allrows)==408 and len(attempts)==504 and len(primary)==60 and len(secondary)==72 and len(p4)==8
    groups={}
    for src,arm in sorted({(r['source'],r['arm']) for r in allrows}):
        rr=[r for r in allrows if (r['source'],r['arm'])==(src,arm)]
        ll=[r for r in lengths if (r['source'],r['arm'])==(src,arm)];cap=[r for r in ll if r['length_stop']]
        groups[src+'/'+arm]=dict(quality=quality(rr),statuses=dict(Counter(r['status'] for r in rr)),
            physical_attempts=sum(r['physical_attempts'] for r in rr),control_attempts=sum(r['control_attempts'] for r in rr),
            memory_calls=sum(r['memory_call'] for r in rr),skill_calls=sum(r['skill_call'] for r in rr),
            memory_records=sum(r['memory_records'] for r in rr),
            input_tokens=sum(r['all_input_tokens'] for r in rr),output_tokens=sum(r['all_output_tokens'] for r in rr),
            end_to_end_s={**quantiles([r['end_to_end_s'] for r in rr]),'total':sum(r['end_to_end_s'] for r in rr)},
            first_visible_s=quantiles([r['first_visible_s'] for r in rr]),length_stops=len(cap),
            cap_review_status=dict(Counter(r['tail_review'] for r in cap)),
            cap_semantic=dict(Counter(r['semantic_success'] for r in cap)))
    by_category={}
    # Category dimensions overlap; only sum within a single axis, never across axes.
    tagged=defaultdict(list)
    for x in lengths:
        cats=x['category'] if isinstance(x['category'],dict) else {'task_type':x['category']}
        for axis,value in cats.items():tagged[(x['source'],axis,str(value))].append(x)
    for (source,axis,value),rr in sorted(tagged.items()):
        by_category[source+'/'+axis+'='+value]=dict(n=len(rr),length_stops=sum(x['length_stop'] for x in rr),
            by_arm={arm:dict(n=sum(x['arm']==arm for x in rr),length_stops=sum(x['length_stop'] and x['arm']==arm for x in rr)) for arm in sorted({x['arm'] for x in rr})})
    qs=lambda rs:{src+'/'+arm:quality([r for r in rs if (r['source'],r['arm'])==(src,arm)]) for src,arm in sorted({(r['source'],r['arm']) for r in rs})}
    dims=lambda rs:{src+'/'+arm:{d:dict(Counter(r.get('dimensions',{}).get(d,{}).get('status','unknown') for r in rs if (r['source'],r['arm'])==(src,arm))) for d in DIMENSIONS} for src,arm in sorted({(r['source'],r['arm']) for r in rs})}
    campaign=json.loads((run_root/'CAMPAIGN_COST.json').read_text())
    report=dict(protocol='naa-system-semantic-science-v1',run_id=export['run_id'],
        frozen_policy=POLICY,primary_blind_review_count=60,additional_secondary_review_count=48,p4_final_review_count=8,
        review_method='ai_assisted_single_review',independent_human_review=False,
        primary_quality=qs(primary),secondary_selected_J06_quality=qs(secondary),p4_final_quality=qs(p4),
        primary_dimensions=dims(primary),secondary_J06_dimensions=dims(secondary),p4_final_dimensions=dims(p4),
        primary_pairs=[compare(primary,src,*arms) for src,arms in POLICY['primary_comparisons'].items()],
        all_planned_primary_pairs=[compare(allrows,src,*arms) for src,arms in POLICY['primary_comparisons'].items()],
        secondary_RS_pairs=[compare(secondary,'J06_24',a,b) for a,b in [('STOP','fixed_RS'),('fixed_MS','fixed_MS_RS')]],
        secondary_memory_pairs=[compare(secondary,'J06_24','STOP','fixed_MS')],
        p4_pair=compare(p4,'constructed_writeback','fixed_B1_support','base_self_select'),
        all_method_cost_and_coverage=groups,length_by_task_category=by_category,
        selector_by_source={s:resource_counts([r for r in resources.values() if r['source']==s]) for s in sorted({r['source'] for r in resources.values()})},
        selector_total=resource_counts(list(resources.values())),
        corpus_quality=quality(allrows),cost=dict(corrected_gpu_s=campaign['corrected_launch']['gpu_wall_including_load_teardown'],
            first_failed_gpu_s=campaign['first_failed_launch']['gpu_wall_including_load_teardown'],
            campaign_total=campaign['total'],corrected_physical=len(attempts),corrected_loads=campaign['corrected_launch']['model_loads'],
            physical_by_kind=dict(Counter(x['kind'] for x in attempts)),failures=sum(x['status']!='completed' for x in attempts),
            input_tokens=sum(x['input_tokens'] for x in attempts),output_tokens=sum(x['output_tokens'] for x in attempts),
            per_kind_tokens={k:{m:sum(x[m] for x in attempts if x['kind']==k) for m in ('input_tokens','output_tokens')} for k in ('control','terminal')},
            budget_violations=campaign['budget_violations'],paid_api_calls=0,
            timing_scope='internal supervisor incl selector/read/compose/generation/write/reload; not client network; no per-arm allocation of shared model load'),
        length_review=dict(length_stops=sum(x['length_stop'] for x in lengths),
            capped_reviewed=sum(x['length_stop'] and x['reviewed'] for x in lengths),
            capped_semantic=dict(Counter(x['semantic_success'] for x in lengths if x['length_stop'])),
            capped_tail=dict(Counter(x['tail_review'] for x in lengths if x['length_stop'])),
            causal_effect_of_longer_cap='not identified; no rerun'),
        analyzer_sha256=sha(__file__),
        source_sha256={str(p.relative_to(review)) if p.is_relative_to(review) else str(p):sha(p) for p in
            [material/'FREEZE.json',material/'evaluation/POLICY.json',seal/'EXPORT_SUMMARY.json',seal/'results.private.jsonl',seal/'attempts.private.jsonl',
             review/'BLIND_REVIEW_LOCK.json',review/'blind60_ratings.private.jsonl',review/'ratings.all.private.jsonl',resource_path,score/'SUMMARY.json']})
    out.mkdir(parents=True)
    (out/'SUMMARY.json').write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    (out/'length408.private.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in lengths))
    persistence=[]
    for rr in p4:
        r=results[rr['cell_id']];tr=r['trace']
        prior=[results[next(cid for cid,c in cells.items() if (c['task_id'],c['arm'],c['turn'])==(r['task_id'],r['arm'],i))] for i in (0,1)]
        persistence.append(dict(cell_id=r['cell_id'],task_id=r['task_id'],arm=r['arm'],
            semantic_success=rr['semantic_success'],review_note=ratings[r['cell_id']]['note'],
            actual_disk_reload=tr['reloaded_from_disk'],history_file=tr['history_file'],
            history_file_sha256=sha(seal/tr['history_file']),reloaded_head=tr['reloaded_head'],
            previous_head=prior[-1]['trace']['history_head'],
            memory_ids=tr['memory_ids'],memory_hashes=tr['memory_hashes'],recent_messages=tr['recent_messages'],
            prior_reply_sha256=[hashlib.sha256(x['output'].encode()).hexdigest() for x in prior],
            cross_process_recovery_tested=False))
    (out/'p4_final8.private.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in persistence))
    (out/'FREEZE.json').write_text(json.dumps({'artifacts':{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()}},indent=2)+'\n')
    print(json.dumps(dict(output=str(out),reviewed=len(ratings),unknown=report['corpus_quality']['unknown'],selectors=len(resources))))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('run','material','review','out'):p.add_argument('--'+k,required=True)
    p.add_argument('--resource-review',help='Explicit reviewed resource annotation revision; no automatic relabeling')
    run(p.parse_args())
