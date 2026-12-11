#!/usr/bin/env python3
"""CPU diagnostic using B's existing dependency module; no LLM or GPU calls.

Fixed silver dev labels are used only for scoring. No tuning on dev. This is
an oracle-state policy diagnostic, not end-to-end Assessment or human benefit.
Run with PYTHONPATH pointing to the separately pinned B project/src.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

def _analysis_dependencies():
    """Load analysis libraries only after CLI parsing; --help stays dependency-free."""
    global np, torch, TfidfVectorizer, LogisticRegression, roc_auc_score, f1_score, D
    import numpy as np
    import torch
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score, f1_score
    from metacom_pm.need_aware.adaptive_v1 import dependency as D


def readl(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(rows):
    cases = []
    for r in rows:
        props = [D.Proposition(p['pid'], p['text'],
                 'unknown' if p['status']=='unknown' else 'inferred' if p['status'] in {'inferred','hypothesis'} else 'source')
                 for p in r['propositions'] if p['attribute'] != 'relation_endpoint']
        actions = [D.Action(x['aid'], x['content']) for x in r['actions']]
        deps = {(x['pid'], x['aid']): D.RELATIONS.index(x['relation']) for x in r['dependencies']
                if x['annotation_status']=='annotated' and x['relation'] in D.RELATIONS}
        c = D.Case(r['case_id'], r['family_id'], ' '.join(e['text'] for e in r['evidence']), props, actions,
                   {a['aid']: a['y'] if a['y_mask'] else D.MASK for a in r['actions']}, deps)
        cases.append(c)
    return cases


def metrics(rows):
    y = np.array([x['y'] for x in rows]); p = np.array([x['p'] for x in rows])
    return dict(n=len(y), auc=float(roc_auc_score(y,p)), brier=float(np.mean((p-y)**2)),
                accuracy=float(np.mean((p>=.5)==y)), family_count=len({x['family'] for x in rows}))


def fit_predict(train, dev, arm, seed):
    vec = TfidfVectorizer(ngram_range=(1,2), sublinear_tf=True)
    vec.fit([s for c in train for s in [c.context]+[a.content for a in c.actions]+[p.text for p in c.props]])
    def tensor(c):
        def t(texts): return torch.tensor(vec.transform(texts).toarray(),dtype=torch.float32)
        return (t([a.content for a in c.actions]),t([c.context]),t([p.text for p in c.props]),
                torch.tensor([D.STATUSES.index(p.status) for p in c.props]),
                torch.tensor([c.y[a.aid] for a in c.actions]),
                torch.tensor([[c.dep.get((p.pid,a.aid),D.MASK) for a in c.actions] for p in c.props]))
    torch.manual_seed(seed)
    model = {'direct':D.DirectScorer,'stacked':D.StackedScorer}.get(arm,D.DependencyScorer)(len(vec.vocabulary_))
    opt = torch.optim.Adam(model.parameters(),lr=.05,weight_decay=.001)
    ts=[(c,tensor(c)) for c in train]; counts=Counter(c.family_id for c in train)
    for _ in range(150):
        opt.zero_grad()
        loss=sum(D.case_loss(model,*t[:5],t[5] if arm=='dependency' else None)/counts[c.family_id] for c,t in ts)/len(counts)
        loss.backward(); opt.step()
    rows=[]
    with torch.no_grad():
        for c in dev:
            t=tensor(c); ps=torch.sigmoid(model(*t[:4])).tolist()
            rows += [dict(family=c.family_id,case=c.case_id,aid=a.aid,y=c.y[a.aid],p=p)
                     for a,p in zip(c.actions,ps) if c.y[a.aid]>=0]
    return rows


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--challenge',type=Path)
    a=ap.parse_args();_analysis_dependencies();a.out.mkdir(exist_ok=False);torch.set_num_threads(1);start=time.monotonic()
    train=load(readl(a.bundle/'concrete_fit.private.jsonl')); dev=load(readl(a.bundle/'concrete_dev.private.jsonl'))
    challenge = load(readl(a.challenge/'concrete_dev.private.jsonl')) if a.challenge else []
    dev += challenge
    challenge_ids = {c.case_id for c in challenge}
    assert not {c.family_id for c in train}&{c.family_id for c in dev}
    results={};preds={}
    for arm in ['direct','stacked','dependency','dependency_noD']:
        preds[arm]=[fit_predict(train,dev,arm,seed) for seed in [17,23,42]]
        results[arm]=[metrics([x for x in r if x['case'] not in challenge_ids]) for r in preds[arm]]
    tr=[(i,c.y[x.aid],x.content) for c in train for i,x in enumerate(c.actions) if c.y[x.aid]>=0]
    tx=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True);xt=tx.fit_transform([x[2] for x in tr])
    model=LogisticRegression(C=1,max_iter=1000,random_state=17).fit(xt,[x[1] for x in tr])
    positions={i:np.mean([y for k,y,_ in tr if k==i]) for i in {x[0] for x in tr}}
    refs={'plan_only':[],'position_only':[]}
    for c in dev:
        for i,x in enumerate(c.actions):
            if c.y[x.aid]<0:continue
            base=dict(family=c.family_id,case=c.case_id,aid=x.aid,y=c.y[x.aid])
            refs['plan_only'].append(dict(base,p=float(model.predict_proba(tx.transform([x.content]))[0,1])))
            refs['position_only'].append(dict(base,p=float(positions.get(i,.5))))
    results.update({k:metrics([x for x in v if x['case'] not in challenge_ids]) for k,v in refs.items()});preds.update(refs)
    # X1 relation baseline uses only old/new propositions, not target rationale or IDs.
    source=readl(a.bundle/'cases.private.jsonl'); pairs={s:[] for s in ['fit','dev']}
    for c in source:
        for r in c['supervision'].get('relations',[]):
            if r['annotation_status']=='annotated':pairs[c['split']].append((r['old_proposition']+' [NEW] '+r['new_proposition'],r['label']))
    xvec=TfidfVectorizer(ngram_range=(1,2));xx=xvec.fit_transform([x for x,y in pairs['fit']])
    clf=LogisticRegression(C=1,max_iter=1000,random_state=17).fit(xx,[y for x,y in pairs['fit']])
    truth=[y for x,y in pairs['dev']];guess=clf.predict(xvec.transform([x for x,y in pairs['dev']])).tolist()
    majority=Counter(y for x,y in pairs['fit']).most_common(1)[0][0]
    x1=dict(fit=len(pairs['fit']),dev=len(truth),fit_classes=dict(Counter(y for x,y in pairs['fit'])),
            dev_classes=dict(Counter(truth)),tfidf_accuracy=float(np.mean(np.array(guess)==truth)),
            macro_f1=float(f1_score(truth,guess,average='macro',zero_division=0)),
            majority_accuracy=float(np.mean(np.array(truth)==majority)))
    report=dict(status='CPU_DEV_DIAGNOSTIC_NOT_METHOD_VALIDATION',executor='Codex A using B implementation',
        training_families=len({c.family_id for c in train}),dev_families=len({c.family_id for c in dev}),
        seeds=[17,23,42],epochs=150,lr=.05,weight_decay=.001,model_calls=0,gpu_calls=0,
        gold_state_input=True,dev_used_for_tuning=False,human_ratings=0,
        bundle_manifest_sha256=sha(a.bundle/'manifest.json'),b_dependency_module_sha256=sha(Path(D.__file__)),
        x2=results,x1_relation=x1,wall_seconds=time.monotonic()-start)
    if challenge:
        report['challenge_manifest_sha256']=sha(a.challenge/'manifest.json')
        report['challenge_is_post_diagnostic_controlled_dev']=True
        report['challenge']={arm:[metrics([r for r in run if r['case'] in challenge_ids]) for run in (v if isinstance(v[0],list) else [v])] for arm,v in preds.items()}
    (a.out/'PREDICTIONS.private.json').write_text(json.dumps(preds))
    (a.out/'SUMMARY.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
