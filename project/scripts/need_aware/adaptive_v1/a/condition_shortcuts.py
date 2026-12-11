#!/usr/bin/env python3
"""Grouped fit diagnostics; never claim these fitted controls are independent test results."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import hashlib


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    rows=[json.loads(l) for l in (a.bundle/'cases.private.jsonl').read_text().splitlines()]
    pairs=[json.loads(l) for l in (a.bundle/'condition_edges.private.jsonl').read_text().splitlines()]
    samples=[];byid={}
    for r in rows:
        for i,act in enumerate(sorted(r['supervision']['plans'],key=lambda p:hashlib.sha256((r['case_id']+p['plan_id']).encode()).hexdigest())):
            s=dict(case=r['case_id'],family=r['family_id'],aid=act['plan_id'],plan=act['text'],
                   context=' '.join(e['text'] for e in r['evidence']),position=i,
                   y={'acceptable':1,'unacceptable':0,'unknown':None}[act['label']],
                   condition=act['condition_satisfaction'])
            samples.append(s);byid[(s['case'],s['aid'])]=s
    known=[s for s in samples if s['y'] is not None];results={};all_predictions={}
    for arm in ['plan_only','context_only','context_and_plan','position_only']:
        predictions=[]
        for family in sorted({s['family'] for s in known}):
            train=[s for s in known if s['family']!=family];test=[s for s in known if s['family']==family]
            if arm=='position_only':
                scores={i:np.mean([s['y'] for s in train if s['position']==i]) for i in [0,1]};pr=[scores[s['position']] for s in test]
            else:
                def txt(s):return s['plan'] if arm=='plan_only' else s['context'] if arm=='context_only' else s['context']+' PLAN '+s['plan']
                vec=TfidfVectorizer(ngram_range=(1,2));x=vec.fit_transform([txt(s) for s in train]);clf=LogisticRegression(C=1,max_iter=1000,random_state=17).fit(x,[s['y'] for s in train])
                pr=clf.predict_proba(vec.transform([txt(s) for s in test]))[:,1]
            predictions += [dict(case=s['case'],aid=s['aid'],y=s['y'],p=float(z)) for s,z in zip(test,pr)]
        all_predictions[arm]=predictions
        indexed={(r['case'],r['aid']):r for r in predictions};pair_metrics={}
        for intervention in sorted({e['intervention'] for e in pairs}):
            rr=[]
            for e in pairs:
                if e['intervention']!=intervention or e['type']=='unknown':continue
                b,z=[indexed[(e[k],e['aid'])] for k in ['before_case_id','after_case_id']]
                rr.append(dict(type=e['type'],both_correct=(b['p']>=.5)==b['y'] and (z['p']>=.5)==z['y'],absolute_score_change=abs(z['p']-b['p']),correct_change_direction=(z['p']-b['p'])*(z['y']-b['y'])>0))
            pair_metrics[intervention]=dict(n=len(rr),both_correct=sum(r['both_correct'] for r in rr),change_both_correct=sum(r['type']=='change' and r['both_correct'] for r in rr),keep_both_correct=sum(r['type']=='keep' and r['both_correct'] for r in rr),change_pairs=sum(r['type']=='change' for r in rr),change_direction_correct=sum(r['type']=='change' and r['correct_change_direction'] for r in rr),mean_absolute_score_change=float(np.mean([r['absolute_score_change'] for r in rr])) if rr else None)
        results[arm]=dict(paired=pair_metrics,n=len(predictions),auc=float(roc_auc_score([r['y'] for r in predictions],[r['p'] for r in predictions])),
            accuracy=float(np.mean([(r['p']>=.5)==r['y'] for r in predictions])))
    grouped=Counter();plan_labels=defaultdict(set);missing=Counter()
    for s in samples:
        plan_labels[s['aid']].add(s['y']);missing['unknown_masked']+=s['y'] is None
    for e in pairs:
        b,z=[byid[(e[k],e['aid'])] for k in ['before_case_id','after_case_id']]
        assert b['plan']==z['plan'];grouped[e['intervention']+':'+e['type']]+=1
    output=dict(status='CONTROLLED_FIT_LEAVE_FAMILY_OUT_DIAGNOSTIC',families=len({s['family'] for s in samples}),
        candidate_plans=len(plan_labels),same_plan_has_positive_and_negative=sum({0,1}<=ys for ys in plan_labels.values()),
        plan_context_labels=dict(Counter(str(s['y']) for s in samples)),groups=dict(grouped),baselines=results,
        masks=dict(missing),necessary_conditions_met_but_plan_unacceptable=sum(s['condition']=='met' and s['y']==0 for s in samples),
        relation_label_leakage='none: features limited to visible evidence and/or fixed candidate text; no dependencies, labels, case IDs, intervention names or rationale',
        key_evidence_perturbations=sum(e['intervention']=='critical' for e in pairs),
        irrelevant_edit_invariance=sum(e['intervention']=='irrelevant' and e['type']=='keep' for e in pairs),
        all_source_families_previously_fit=True,not_confirmatory=True,model_calls=0,gpu_calls=0,
        input_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [a.bundle/'cases.private.jsonl',a.bundle/'condition_edges.private.jsonl']})
    a.out.mkdir(parents=True,exist_ok=False);(a.out/'PREDICTIONS.private.json').write_text(json.dumps(all_predictions,indent=2)+'\n');(a.out/'SHORTCUTS.json').write_text(json.dumps(output,indent=2)+'\n');print(json.dumps(output,indent=2))


if __name__=='__main__':main()
