#!/usr/bin/env python3
"""Analyze sealed preflight outputs. State verdicts are explicit source reviews,
not computed by MCQ regex, lexical matching or model self-reported confidence.
"""
import argparse
import collections
import hashlib
import html
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from metacom_pm.need_aware.evaluation.short_mcq import extract_short_answer


def rows(p):return [json.loads(x) for x in Path(p).open() if x.strip()]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def outjson(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def outrows(p,x):p.write_text(''.join(json.dumps(z,ensure_ascii=False)+'\n' for z in x))
def groups(xs,predicate):
    d=collections.defaultdict(list)
    for x in xs:d[x['group_id']].append(x)
    assert all(len(v)==2 for v in d.values())
    return dict(correct=sum(all(predicate(x) for x in v) for v in d.values()),n=len(d))
def fraction(n,d):return dict(correct=n,n=d,rate=n/d if d else None)

def run(a):
    sealed,old,reviewfile,out=map(Path,(a.sealed,a.old_pilot,a.state_review,a.out));out.mkdir(parents=True,exist_ok=False)
    seal=json.loads((sealed/'PREFLIGHT_SEAL.json').read_text())
    for rel,x in seal['files'].items():
        p=sealed/rel
        if not p.exists():p=Path(x['source'])
        assert sha(p)==x['sha256'],rel
    reqpath=Path(seal['files']['manifest/requests.private.jsonl']['source'])
    req={x['logical_id']:x for x in rows(reqpath)}
    pred=[x for p in sorted((sealed/'export').glob('predictions.*.jsonl')) for x in rows(p)]
    assert len(pred)==len(req)==len({x['logical_id'] for x in pred})==480
    assert all(x['status']=='completed' and x['request_sha256']==req[x['logical_id']]['request_sha256'] for x in pred)
    oldmanifest=json.loads((old/'MANIFEST.json').read_text())
    for name in ('eval/Cdev.gold.private.jsonl','eval/Cdev.runtime.private.jsonl','eval/SUBSETS.json'):
        assert sha(old/name)==oldmanifest[name]
    gold={x['task_id']:x for x in rows(old/'eval/Cdev.gold.private.jsonl')};rt={x['task_id']:x for x in rows(old/'eval/Cdev.runtime.private.jsonl')}
    fixed=json.loads((old/'eval/SUBSETS.json').read_text())['preflight40'];assert len(fixed)==40
    review=rows(reviewfile);sr={x['logical_id']:x for x in review}
    state_preds=[x for x in pred if x['arm'].endswith('-state')]
    assert len(sr)==len(review)==len(state_preds)==200 and set(sr)=={x['logical_id'] for x in state_preds}
    behavior=[];states=[];by=collections.defaultdict(dict)
    for x in pred:
        task=rt[x['task_id']];assert task['group_id'] in fixed
        view,mode=x['arm'][3:].rsplit('-',1)
        result=dict(task_id=x['task_id'],group_id=task['group_id'],axis=gold[x['task_id']]['axis'],view=view,mode=mode,logical_id=x['logical_id'],request_sha256=x['request_sha256'],output=x['output'],finish_reason=x['finish_reason'])
        if mode=='behavior':
            choice=extract_short_answer(x['output']);result.update(choice=choice,gold_choice=gold[x['task_id']]['gold_choice'],correct=bool(choice and choice==gold[x['task_id']]['gold_choice']),format_valid=bool(choice));behavior.append(result)
        else:
            r=sr[x['logical_id']];assert r['request_sha256']==x['request_sha256'] and r['output_sha256']==hashlib.sha256(x['output'].encode()).hexdigest()
            assert r['verdict'] in ('correct','wrong','unknown') and r['reviewed_full_visible_output'] and r['reviewed_full_delivered_source']
            result.update(review=r,verdict=r['verdict'],correct=r['verdict']=='correct');states.append(result)
        by[(x['task_id'],view)][mode]=result
    summary=dict(behavior={},state={},matched_TS={},by_axis={},cross_probe={},memory_ablation={},interpretation={})
    for view in ('raw','meta','rstar','nomem'):
        b=[x for x in behavior if x['view']==view];d=dict(**fraction(sum(x['correct'] for x in b),len(b)),both=groups(b,lambda x:x['correct']),format_failures=sum(not x['format_valid'] for x in b))
        summary['behavior'][view]=d
        s=[x for x in states if x['view']==view]
        if s:
            n=len(s);counts=collections.Counter(x['verdict'] for x in s);cut=[x for x in s if x['finish_reason']=='length'];cutc=collections.Counter(x['verdict'] for x in cut)
            summary['state'][view]=dict(**fraction(counts['correct'],n),wrong=counts['wrong'],unknown=counts['unknown'],both=groups(s,lambda x:x['correct']),
                truncated=dict(n=len(cut),correct=cutc['correct'],wrong=cutc['wrong'],unknown=cutc['unknown']),
                unknown_bounds=[counts['correct']/n,(counts['correct']+counts['unknown'])/n],all_truncated_as_failure=fraction(counts['correct']-cutc['correct'],n),
                scope_only_permissive=fraction(sum(x['review']['liberal_scope_only_verdict']=='correct' for x in s),n),core_mention_permissive=fraction(sum(x['review']['core_mention_sensitivity']=='correct' for x in s),n),
                both_unknown_bounds=[groups(s,lambda x:x['verdict']=='correct')['correct'],groups(s,lambda x:x['verdict']!='wrong')['correct']],
                exclude_truncation_secondary_only=fraction(counts['correct']-cutc['correct'],n-len(cut)))
            cross=collections.Counter((x['verdict'],'behavior_correct' if by[(x['task_id'],view)]['behavior']['correct'] else 'behavior_failed') for x in s)
            summary['cross_probe'][view]={k[0]+'|'+k[1]:v for k,v in sorted(cross.items())}
        for axis in 'ITSU':
            z=[x for x in b if x['axis']==axis]
            if z:summary['by_axis'][view+'|'+axis]=dict(behavior=fraction(sum(x['correct'] for x in z),len(z)),behavior_both=groups(z,lambda x:x['correct']))
            t=[x for x in s if x['axis']==axis]
            if t:summary['by_axis'][view+'|'+axis].update(state=fraction(sum(x['correct'] for x in t),len(t)),state_both=groups(t,lambda x:x['correct']))
        ts=[x for x in b if x['axis'] in ('T','S')]
        summary['matched_TS'][view]=dict(behavior=fraction(sum(x['correct'] for x in ts),len(ts)),behavior_both=groups(ts,lambda x:x['correct']))
        tss=[x for x in s if x['axis'] in ('T','S')]
        if tss:summary['matched_TS'][view].update(state=fraction(sum(x['correct'] for x in tss),len(tss)),state_both=groups(tss,lambda x:x['correct']))
    for view in ('raw','meta','rstar'):
        mem=[x for x in behavior if x['view']==view];nom={x['task_id']:x for x in behavior if x['view']=='nomem'}
        c=collections.Counter((x['correct'],nom[x['task_id']]['correct']) for x in mem)
        summary['memory_ablation'][view]=dict(n=len(mem),both_correct=c[(True,True)],memory_only_correct=c[(True,False)],nomem_only_correct=c[(False,True)],both_fail=c[(False,False)],delta=(c[(True,False)]-c[(False,True)])/len(mem))
        for x in mem:
            if view!='raw':continue
            rq=req[x['logical_id']]['messages'];nq=req[nom[x['task_id']]['logical_id']]['messages']
            assert rq[0]==nq[0] and rq[-1]==nq[-1]
    summary['no_memory_choices']=dict(collections.Counter(x['choice'] for x in behavior if x['view']=='nomem'))
    summary['reference_position_by_side']={str(side):dict(collections.Counter(x['gold_choice'] for x in behavior if x['view']=='raw' and int(x['task_id'].rsplit(':',1)[1])==side)) for side in (0,1)}
    summary['state_truncation_total']=dict(collections.Counter(x['verdict'] for x in states if x['finish_reason']=='length'))
    summary['state_truncation_total']['n']=sum(x['finish_reason']=='length' for x in states)
    summary['interpretation']=dict(state='A AI source reading, conservative core mapping; ancillary reply defects flagged; not human gold',behavior='frozen MCQ protocol, not natural-action performance',comparison='separate state and behavior calls; cross-probe discordance is not a same-trajectory causal mediation result',Rstar='T/S subset only, supplied derived state notes, diagnostic oracle assistance',preflight='short authored explicit tasks; fixed variant-0 subset; not main training or evidence of natural long-history mastery',guidance48='v3 unchanged; pending human judgement; accepted exploratory input only',formal_opened=False)
    summary['technical']=dict(calls=480,state=200,behavior=280,gpu_seconds=seal['report']['sessions'][0]['gpu_seconds_ledger_total'],technical_failures=0,strict_behavior_format_failures=sum(not x['format_valid'] for x in behavior),new_A_model_calls=0)
    outrows(out/'BEHAVIOR_SCORES.private.jsonl',behavior);outrows(out/'STATE_SCORES.private.jsonl',states)
    discord=[dict(**x,behavior=by[(x['task_id'],x['view'])]['behavior']) for x in states if x['correct']!=by[(x['task_id'],x['view'])]['behavior']['correct']]
    outrows(out/'CROSS_PROBE_CASES.private.jsonl',discord)
    outrows(out/'TRUNCATION22.private.jsonl',[dict(**x,actual_messages=req[x['logical_id']]['messages']) for x in states if x['finish_reason']=='length'])
    outjson(out/'SUMMARY.json',summary)
    special=[x for x in states if x['finish_reason']=='length' or x['verdict']!='correct' or x['review']['flags']]
    cards=[]
    for x in special:
        messages=req[x['logical_id']]['messages'];src='\n\n'.join(m['role']+': '+m['content'] for m in messages)
        b=by[(x['task_id'],x['view'])]['behavior'];r=x['review']
        cards.append('<article><h2>'+html.escape(x['task_id']+' | '+x['view'])+'</h2><p>状态判读：'+x['verdict']+'；停止：'+x['finish_reason']+'。A 的 AI 源证据判读，不是人类金标。</p><pre>'+html.escape(x['output'])+'</pre><p>'+html.escape(r['review_note_zh'])+'</p><p>附加标记：'+html.escape(', '.join(r['flags']))+'</p><p>同题行为独立调用：'+html.escape(b['output'])+'；冻结参考 '+b['gold_choice']+'</p><details><summary>完整实际输入与状态参考</summary><pre>'+html.escape(src+'\n\n参考状态：'+r['reference_state'])+'</pre></details></article>')
    (out/'CASES_ZH.private.html').write_text('<!doctype html><meta charset="utf-8"><title>preflight实际状态与行为差异</title><style>body{max-width:1100px;margin:auto;background:#f5f6f2;font:16px/1.65 sans-serif;padding:20px}article{background:white;padding:20px;margin:16px 0}pre{white-space:pre-wrap}</style><h1>22条截断与需要解释的实际案例</h1><p>这是结果证据附录，非新的前置人工审核。state未用MCQ正则评分。未知仍留固定分母；正确核心映射不等于整段回复无缺陷；两种输出来自不同调用。</p>'+''.join(cards))
    outjson(out/'INPUT_IDENTITY.json',{str(p):sha(p) for p in [sealed/'PREFLIGHT_SEAL.json',reqpath,reviewfile,old/'eval/Cdev.gold.private.jsonl',old/'eval/Cdev.runtime.private.jsonl',old/'eval/SUBSETS.json',Path(__file__)]})
    outjson(out/'MANIFEST.json',{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print(json.dumps({k:summary[k] for k in ('behavior','state','cross_probe','state_truncation_total','memory_ablation','no_memory_choices')},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('sealed','old-pilot','state-review','out'):p.add_argument('--'+k,required=True)
    run(p.parse_args())
