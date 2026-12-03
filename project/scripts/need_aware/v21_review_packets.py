#!/usr/bin/env python3
"""Freeze human review order and retain actual inputs; never infer semantic gold."""
import argparse, collections, hashlib, html, json
from pathlib import Path

def rows(p):
    return [json.loads(l) for l in Path(p).open() if l.strip()]
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def lines(p,x):p.write_text(''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in x))
def sample(pool,n,gold):
    buckets=collections.defaultdict(list)
    for x in pool:
        c=gold[x['task_id']]['categories'];buckets[(c['pref_type'],c['who'],c['updated'])].append(x)
    for k in buckets:buckets[k].sort(key=lambda x:digest('v21-C-review-20261203|'+x['task_id']))
    out=[]
    while len(out)<n:
        for k in sorted(buckets):
            if buckets[k] and len(out)<n:out.append(buckets[k].pop(0))
    return out

def c_packet(root,out):
    root,out=Path(root),Path(out);out.mkdir(parents=True,exist_ok=False)
    scores=rows(root/'first500_observed_scores_v1/screen_scores.private.jsonl')
    gold={x['task_id']:x for x in rows(root/'scale5000_v1/evaluation/screen_gold.private.jsonl')}
    candidates={x['base_task_id']:x for x in rows(root/'scale5000_v1/evaluation/candidates.private.jsonl')}
    requests={x['task_id']:x for x in rows(root/'scale5000_v1/screen/requests.first500.private.jsonl') if x['arm']=='diag:C'}
    predictions={x['task_id']:x for x in rows(root/'first500_observed_inputs_v1/export/predictions.Qwen35.diag:C.jsonl')}
    bad=[x for x in scores if x['C']['status']=='wrong' and not x['C']['format_failure']]
    good=[x for x in scores if x['C']['correct']]
    errors=[x for x in scores if x['C']['format_failure']]
    chosen=sample(bad,40,gold)+sample(good,10,gold)
    result=[]
    for i,x in enumerate(chosen):
        tid=x['task_id'];req=requests[tid];pred=predictions[tid]
        assert req['request_sha256']==pred['request_sha256']==x['C']['request_sha256']
        result.append(dict(review_index=i+1,task_id=tid,kind='C有效错误' if i<40 else 'C正确参考',
            categories=gold[tid]['categories'],query=candidates[tid]['query'],
            messages=req['messages'],actual_output=pred['output'],official_reference=gold[tid],
            actual_score=x['C'],request_sha256=req['request_sha256'],
            source_spans=gold[tid]['source_spans'],reviewer_identity='researcher pending',
            human_judgement=None,translation_zh=None,official_answer_is_not_semantic_gold=True))
    lines(out/'CASES.private.jsonl',result);lines(out/'FORMAT_FAILURE.private.jsonl',errors)
    write(out/'SAMPLING.json',dict(seed_string='v21-C-review-20261203',rule='round-robin pref_type/who/updated strata; SHA256 within stratum; errors then references; no resampling',
        eligible_wrong=len(bad),correct=len(good),format_failures=len(errors),selected_ids=[x['task_id'] for x in result]))
    return result

def render_review(result, translations, out):
    """Chinese AI navigation plus complete English source; no invented translation."""
    out=Path(out);zh=json.loads(Path(translations).read_text())
    assert len(zh)==len(result)==50
    articles=[];key=[]
    for x,(question,guide) in zip(result,zh):
        alias=f'C{x["review_index"]:03d}'
        key.append(dict(review_id=alias,task_id=x['task_id'],request_sha256=x['request_sha256']))
        source='\n\n'.join(m['role']+':\n'+m['content'] for m in x['messages'])
        reference=dict(output=x['actual_output'],official_reference=x['official_reference'],source_spans=x['source_spans'])
        articles.append(f'<article><h2>{alias} · {html.escape(question)}</h2><p>{html.escape(guide)}</p><details><summary>全文实际输入与全部选项（英文原文）</summary><pre>{html.escape(source)}</pre></details><details><summary>实际模型输出、官方答案及来源坐标</summary><pre>{html.escape(json.dumps(reference,ensure_ascii=False,indent=2))}</pre></details><p>请核对：当前任务、事实支持、主体归属、条件/时间范围、任务完成度；允许多个合理答案或未知。不得把选择题差异自动判为语义错误。</p><textarea data-id="{alias}" placeholder="有效错误 / 官方答案问题 / 多解 / 正确参考 / 未知；理由与来源位置"></textarea></article>')
    page='''<!doctype html><meta charset="utf-8"><title>NAA v2.1 C50研究者核验</title><style>body{max-width:1100px;margin:auto;font:17px/1.7 sans-serif;padding:24px;background:#f8f8f5}article{background:white;padding:24px;margin:24px 0;border:1px solid #ddd}pre{white-space:pre-wrap;font:14px/1.6 monospace}textarea{width:98%;height:110px}summary,button{cursor:pointer}button{padding:12px;position:sticky;top:5px}</style><h1>40个 C 计分错误 + 10个正确参考</h1><p>固定分层抽样，另1条格式失败单列。编号匿名化；原证据中的角色名称原样保留以核查归属。中文是A的AI导读，含模型与参考的比较，属于辅助核验材料，不是盲态人评或完整逐句翻译。官方答案不自动等于语义金标。涉及专业内容时，本页只审查证据归属，不替代专业判断。</p><button onclick="save()">导出我的审查 JSON</button>'''+''.join(articles)+'''<script>const key='naa-v21-C50-human-v2';let x=JSON.parse(localStorage.getItem(key)||'{}');for(const t of document.querySelectorAll('textarea')){t.value=x[t.dataset.id]||'';t.oninput=()=>{x[t.dataset.id]=t.value;localStorage.setItem(key,JSON.stringify(x))}}function save(){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({reviewer:'researcher self report',notes:x},null,2)],{type:'application/json'}));a.download='C50_human_review.json';a.click()}</script>'''
    (out/'REVIEW_ZH.private.html').write_text(page)
    write(out/'TRANSLATIONS.private.json',zh);write(out/'PRIVATE_KEY.json',key)
    write(out/'MANIFEST.json',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.is_file() and p.name!='MANIFEST.json'})

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--root',required=True);a.add_argument('--out',required=True);a.add_argument('--translations');x=a.parse_args();z=c_packet(x.root,x.out)
    if x.translations:render_review(z,x.translations,x.out)
    print(json.dumps({'records':len(z),'out':x.out},ensure_ascii=False))
