#!/usr/bin/env python3
"""Family-held-out negative controls over the independently annotated development set."""
import argparse,json
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,file_sha

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--package',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 import numpy as np
 from sklearn.feature_extraction import DictVectorizer
 from sklearn.feature_extraction.text import TfidfVectorizer
 from sklearn.linear_model import LogisticRegression
 from sklearn.metrics import accuracy_score,balanced_accuracy_score,f1_score
 cases=readl(a.package/'concrete_fit.private.jsonl');data=[]
 for c in cases:
  for pos,act in enumerate(c['actions']):
   deps=[d for d in c['dependencies'] if d['aid']==act['aid']]
   data.append(dict(case=c['case_id'],aid=act['aid'],family=c['family_id'],Y=act['runtime_y'],
    Gold_D_only=dict(Counter(d['relation'] for d in deps)),C_only=dict(Counter(d['independent_C'] for d in deps)),
    position_only={'position:'+str(pos):1},actor_only={'actor:'+act['actor']:1},plan_only=act['content'],
    context_only=' '.join(e['text'] for e in c['evidence'] if e['role']=='user')))
 outputs={};preds={};families=sorted({d['family'] for d in data});y=np.array([d['Y'] for d in data])
 for feature in ('Gold_D_only','C_only','position_only','plan_only','context_only','actor_only'):
  pred=np.empty(len(data),dtype=object)
  for family in families:
   tr=[i for i,d in enumerate(data) if d['family']!=family];te=[i for i,d in enumerate(data) if d['family']==family]
   vec=TfidfVectorizer(ngram_range=(1,2),max_features=6000) if feature.endswith('_only') and feature in ('plan_only','context_only') else DictVectorizer()
   X=vec.fit_transform([data[i][feature] for i in tr]);Z=vec.transform([data[i][feature] for i in te])
   model=LogisticRegression(C=1,max_iter=1000,random_state=20261211,class_weight='balanced').fit(X,y[tr]);pred[te]=model.predict(Z)
  ix=[i for i,v in enumerate(y) if v!='conditional'];binary_pred=[pred[i] if pred[i]!='conditional' else 'abstain' for i in ix]
  lookup={(d['case'],d['aid']):i for i,d in enumerate(data)};pairs=[];invariants=[]
  for i,d in enumerate(data):
   if d['case'].endswith('-changed'):
    j=lookup[(d['case'].removesuffix('-changed'),d['aid'])]
    if y[i]!=y[j]:pairs.append(bool(pred[i]==y[i] and pred[j]==y[j]))
   if d['case'].endswith('-irrelevant'):
    j=lookup[(d['case'].removesuffix('-irrelevant'),d['aid'])];assert y[i]==y[j];invariants.append(bool(pred[i]==pred[j]))
  outputs[feature]=dict(rows=len(y),accuracy=float(accuracy_score(y,pred)),balanced_accuracy=float(balanced_accuracy_score(y,pred)),
   macro_f1=float(f1_score(y,pred,average='macro',zero_division=0)),binary_known_rows=len(ix),
   binary_correct_including_abstain_failure=sum(p==y[i] for i,p in zip(ix,binary_pred))/len(ix),
   changed_pairs=len(pairs),changed_both_correct=sum(pairs),irrelevant_pairs=len(invariants),irrelevant_same_prediction=sum(invariants))
  preds[feature]=pred.tolist()
 groups=defaultdict(set)
 for d in data:groups[tuple(sorted(d['Gold_D_only'].items()))].add(d['Y'])
 report=dict(protocol='family_LOFO_CPU_negative_controls_v1',rows=len(data),families=len(families),
  labels=dict(Counter(y)),controls=outputs,D_signatures=len(groups),D_signatures_with_multiple_Y=sum(len(s)>1 for s in groups.values()),
  actor_cross_Y=dict(Counter(next(iter(d['actor_only']))+'/'+d['Y'] for d in data)),
  input_sha256=file_sha(a.package/'concrete_fit.private.jsonl'),
  conclusion='Small AI-silver development audit. Correlation is allowed; no independent model benefit or natural population estimate established.',
  split='All natural/controlled variants and candidates of one family held out together. Vectorizers fit on training families only.',
  model_calls=0,LLM_training=False)
 a.out.mkdir(exist_ok=False);put(a.out/'CONTROLS.json',report);put(a.out/'predictions.private.json',preds);print(json.dumps(report,indent=2))
if __name__=='__main__':main()
