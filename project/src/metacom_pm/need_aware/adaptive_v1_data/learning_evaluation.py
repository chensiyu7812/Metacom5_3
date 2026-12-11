"""Label-only dev scoring. Free-text grounding and end-to-end quality require separate review."""
from collections import defaultdict


def score(gold, predictions, edges):
    by={}
    for p in predictions:
        key=(p['arm'],p['case_id'])
        if key in by:raise ValueError('duplicate prediction identity')
        if p['arm'] not in {'gold_state','predicted_state'}:raise ValueError('invalid state source')
        if p['arm']=='predicted_state' and not p.get('assessment_output_sha256'):
            raise ValueError('predicted-state arm needs an actual assessment output hash')
        if p['arm']=='predicted_state' and 'gold_state' in p:raise ValueError('oracle state in predicted arm')
        by[key]=p
    cases={g['case_id']:g for g in gold}
    if any(cid not in cases for _,cid in by):raise ValueError('unknown prediction case')
    results={}
    for arm in ['gold_state','predicted_state']:
        strata=defaultdict(lambda:defaultdict(list));plan_lookup={};missing=0;rel_pairs=[]
        for g in gold:
            p=by.get((arm,g['case_id']),{});missing+=not bool(p)
            rel={(r['old_proposition'],r['new_proposition']):r for r in p.get('relations',[])}
            for r in g['supervision'].get('relations',[]):
                if r['annotation_status']!='annotated':continue
                pr=rel.get((r['old_proposition'],r['new_proposition']),{}).get('label','MISSING')
                strata[g['stratum']]['relation'].append((g['family_id'],pr==r['label']));rel_pairs.append((r['label'],pr))
            if not g['x2_admitted']:continue
            pp={r['aid']:r for r in p.get('plans',[])}
            for q in g['supervision'].get('plans',[]):
                if q['annotation_status']!='annotated':continue
                pr=pp.get(q['plan_id'],{});correct=pr.get('label')==q['label'];plan_lookup[g['case_id'],q['plan_id']]=correct
                strata[g['stratum']]['plan_3way'].append((g['family_id'],correct))
                strata[g['stratum']]['plan_unknown' if q['label']=='unknown' else 'plan_binary'].append((g['family_id'],correct))
                if q.get('condition_satisfaction') is not None:
                    strata[g['stratum']]['condition_satisfaction'].append((g['family_id'],pr.get('condition_satisfaction')==q['condition_satisfaction']))
        aggregate={}
        for stratum,metrics in strata.items():
            aggregate[stratum]={}
            for metric,rr in metrics.items():
                family=defaultdict(list)
                for f,ok in rr:family[f].append(ok)
                aggregate[stratum][metric]=dict(n=len(rr),correct=sum(ok for f,ok in rr),families=len(family),family_macro_accuracy=sum(sum(xs)/len(xs) for xs in family.values())/len(family))
        paired=defaultdict(list)
        for e in edges:
            pair=[plan_lookup.get((e[k],e['aid']),False) for k in ['before_case_id','after_case_id']]
            paired[e.get('expected',e.get('type'))].append(all(pair))
        f1=[]
        for label in {y for y,p in rel_pairs}:
            tp=sum(y==p==label for y,p in rel_pairs);fp=sum(y!=label and p==label for y,p in rel_pairs);fn=sum(y==label and p!=label for y,p in rel_pairs)
            f1.append(2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)
        results[arm]=dict(missing_cases=missing,relation_macro_f1=sum(f1)/len(f1) if f1 else None,strata=aggregate,pairs={k:dict(n=len(v),both_correct=sum(v)) for k,v in paired.items()})
    return dict(status='DIAGNOSTIC_LABEL_SCORING_ONLY',arms=results,free_text_state_grounding='REQUIRES_SEPARATE_REVIEW',end_to_end_quality='REQUIRES_EXISTING_REVIEW_PROTOCOL',unknown_not_negative=True)
