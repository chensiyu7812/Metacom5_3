#!/usr/bin/env python3
"""Bind finite AI source review to actual view hashes. Never turn model flags into labels."""
import argparse,collections,json
from pathlib import Path
from v21_pilot_assets import rows,put,jsonl,fsha

def main(a):
    out=Path(a.out);out.mkdir(parents=True,exist_ok=False);pool=Path(a.pool)
    tasks={x['task_id']:x for x in rows(pool/'runtime/records.private.jsonl')};views={x['view_id']:x for x in rows(pool/'runtime/views.private.jsonl')}
    old=json.load(open(a.old_review));orig={x['task_id']:x for x in old['records']}
    new=json.load(open(a.new_review));rev={'g1fit-train-'+i:(st,note) for i,st,note in new['cases']}
    for x in orig.values():
        for side in ('G1','Gclean'):
            assert x[side+'_messages_sha256']==views[tasks[x['task_id']]['views'][side]]['messages_sha256']
    result=[];seen=set();disc=[]
    for x in rows(a.model_flags):
        t=tasks[x['example_id']];same=t['views']['G1']==t['views']['Gclean'];full=x['side']=='Gclean' or same or x['example_id']=='g1fit-train-12126'
        if x['phase']=='original':
            z=orig[x['example_id']];x['source_review']=dict(identity=old['reviewer'],scope=z['review_scope'],decision=z['decision'] if x['side']=='Gclean' or same else 'unknown_additional_history',note_zh=z['note_zh'],historical_review=True,full_side_read=x['side']=='Gclean' or same)
        else:
            st,n=rev[x['example_id']];x['source_review']=dict(identity=new['reviewer'],decision=st if full else 'unknown_additional_history',note_zh=n,full_side_read=full)
        x['common_target_infeasible']='not established; never inferred from a tool rejection or evidence volume'
        result.append(x);k=(x['phase'],x['example_id'],x['view_id'])
        if k in seen:continue
        seen.add(k)
        for item in x['item_issues']:
            m=item['M'];j=item['merged']
            if m and m['pred_label']==1 and j.get('j_status') in ('not_in_evidence','contradicted'):
                disc.append(dict(phase=x['phase'],example_id=x['example_id'],view_id=x['view_id'],item=item))
    jsonl(out/'SIDE_ADJUDICATION.private.jsonl',result);jsonl(out/'RAW_SIGNAL_DISAGREEMENT.private.jsonl',disc)
    pergroup=collections.defaultdict(dict)
    for x in result:
        if x['phase']=='repaired':pergroup[x['example_id']][x['side']]=x['source_review']['decision']
    put(out/'SUMMARY.json',dict(repaired_clean_categories=dict(collections.Counter(st for st,n in rev.values())),repaired_full_logical_sides=sum(x['source_review']['full_side_read'] for x in result if x['phase']=='repaired'),repaired_unknown_extra_history_sides=sum(not x['source_review']['full_side_read'] for x in result if x['phase']=='repaired'),
        both_sides_grounded_AI_category=sum(all(z=='grounded_task_response' for z in v.values()) for v in pergroup.values()),this_is_not_certified_repair_success=True,
        raw_J_negative_M_positive={phase:dict(items=sum(x['phase']==phase for x in disc),tasks=len({x['example_id'] for x in disc if x['phase']==phase}),J_statuses=dict(collections.Counter(x['item']['merged']['j_status'] for x in disc if x['phase']==phase))) for phase in ('original','repaired')},
        common_target_infeasible_confirmed=0,all_original_review_side_hashes_match=True,independent_human_gold=0,old_ratings_modified=False,
        decision='NO_GO for spending the unique old J/R GPU correction now: heterogeneous task/source/judge failures; no established path to 80% useful paired repair. Preserve concrete conditional-premise and boundary errors; prioritize evidence-first pilot.',
        inputs={str(p):fsha(p) for p in [a.model_flags,a.old_review,a.new_review,pool/'runtime/records.private.jsonl',pool/'runtime/views.private.jsonl']}))
    put(out/'MANIFEST.json',{str(p.relative_to(out)):fsha(p) for p in out.iterdir() if p.is_file()})
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('out','pool','model-flags','old-review','new-review'):p.add_argument('--'+k,required=True)
    main(p.parse_args())
