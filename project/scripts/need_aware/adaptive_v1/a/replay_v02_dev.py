#!/usr/bin/env python3
"""Reproduce PR125 filtering, pair checks, and X1 scoring with frozen inputs.

Use --rerun to regenerate predictions through the original CPU baseline entry;
otherwise reaggregate the preserved predictions. Neither path changes old files.
"""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys


def jl(p):return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-root',type=Path,required=True);p.add_argument('--expected',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--rerun',action='store_true')
    a=p.parse_args();root=a.private_root;a.out.mkdir(parents=True,exist_ok=False)
    import numpy as np
    from sklearn.metrics import roc_auc_score,f1_score
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    input_paths=[root/'dev_baselines_challenge_r1/PREDICTIONS.private.json',root/'v02_r2/concrete_dev.private.jsonl',
                 root/'v02_r2/cases.private.jsonl',root/'dev_challenge_edges.private.jsonl',a.expected,
                 root/'v02_r1/manifest.json',root/'v02_r2/manifest.json',root/'dev_challenge_r1/manifest.json']
    predpath=input_paths[0]
    if a.rerun:
        # Exact original training population and all original scoring cases; filter afterwards.
        cmd=[sys.executable,str(Path(__file__).with_name('v02_dev_baselines.py')),
             '--bundle',str(root/'v02_r1'),'--challenge',str(root/'dev_challenge_r1'),'--out',str(a.out/'rerun')]
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL)
        predpath=a.out/'rerun/PREDICTIONS.private.json'
    preds=json.loads(predpath.read_text());expected=json.loads(a.expected.read_text())
    allowed={c['case_id'] for c in jl(input_paths[1])};edges=jl(input_paths[3]);challenge={e[k] for e in edges for k in ['before_case_id','after_case_id']}
    def metrics(rows):
        y=np.array([r['y'] for r in rows]);s=np.array([r['p'] for r in rows])
        return dict(n=len(rows),auc=float(roc_auc_score(y,s)),brier=float(np.mean((s-y)**2)),accuracy=float(np.mean((s>=.5)==y)))
    natural={};controlled={};paired={}
    for arm,rr in preds.items():
        runs=rr if rr and isinstance(rr[0],list) else [rr]
        natural[arm]=[metrics([r for r in run if r['case'] in allowed]) for run in runs]
        controlled[arm]=[metrics([r for r in run if r['case'] in challenge]) for run in runs]
        paired[arm]=[]
        for run in runs:
            byid={(r['case'],r['aid']):r for r in run};count=Counter()
            for e in edges:
                b,z=[byid[(e[k],e['aid'])] for k in ['before_case_id','after_case_id']]
                count[e['expected']+'_pairs_both_correct']+=int((b['p']>=.5)==b['y'] and (z['p']>=.5)==z['y'])
                if e['expected']=='change':count['change_pairs_score_decreases']+=z['p']<b['p']
            paired[arm].append(dict(count))
    pairs={s:[] for s in ['fit','dev']}
    for c in jl(input_paths[2]):
        for r in c['supervision'].get('relations',[]):
            if r['annotation_status']=='annotated':pairs[c['split']].append((r['old_proposition']+' [NEW] '+r['new_proposition'],r['label']))
    vec=TfidfVectorizer(ngram_range=(1,2));tr=vec.fit_transform([x for x,y in pairs['fit']])
    clf=LogisticRegression(C=1,max_iter=1000,random_state=17).fit(tr,[y for x,y in pairs['fit']])
    truth=[y for x,y in pairs['dev']];guess=clf.predict(vec.transform([x for x,y in pairs['dev']])).tolist()
    x1=dict(tfidf_accuracy=float(np.mean(np.array(guess)==truth)),macro_f1=float(f1_score(truth,guess,average='macro',zero_division=0)))
    differences=[]
    for section,actual in [('x2',natural),('challenge',controlled),('controlled_pairs',paired)]:
        for arm,runs in actual.items():
            for i,row in enumerate(runs):
                for k,v in row.items():
                    ev=expected[section][arm][i][k]
                    if abs(v-ev)>1e-10:differences.append(dict(section=section,arm=arm,seed_index=i,metric=k,expected=ev,actual=v))
    for k,v in x1.items():
        if abs(v-expected['x1_relation'][k])>1e-10:differences.append(dict(section='x1',metric=k))
    result=dict(status='MATCH' if not differences else 'MISMATCH',reran_cpu_learning=a.rerun,
        filtered_natural_cases=len(allowed),controlled_edges=len(edges),differences=differences,
        x2=natural,challenge=controlled,controlled_pairs=paired,x1=x1,
        hashes={p.name+'@'+p.parent.name:sha(p) for p in input_paths},prediction_sha256=sha(predpath),
        entry_sha256=sha(Path(__file__)),baseline_entry_sha256=sha(Path(__file__).with_name('v02_dev_baselines.py')),
        model_calls=0,gpu_calls=0,independent_humans=0)
    (a.out/'REPRODUCTION.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['status','reran_cpu_learning','filtered_natural_cases','controlled_edges','differences']},indent=2))
    if differences:raise SystemExit(1)


if __name__=='__main__':main()
