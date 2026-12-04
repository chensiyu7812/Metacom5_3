#!/usr/bin/env python3
"""Local Chinese inspection page; full actual English text, AI identity explicit."""
import argparse
import html
from pathlib import Path

from mixed_ai_admission import verify_inventory
from mixed_supervision_prepare import rows, sha, write


def build(release, out):
    release,out=Path(release),Path(out)
    files=verify_inventory(release/'AI_REVIEW_SEAL.json')
    data=[r for name,p in files.items() if name.startswith('AI_REVIEWS') for r in rows(p)]
    recoveries=sum(r['actual_generation'].get('max_new_tokens')==1024 for r in data)
    introduction=(f'{len(data)} 个完整保留的实际候选版本，其中 {recoveries} 个为已接收的1024恢复。'
        'AI 通过表示本轮来源、行为、事实和完整性核验合格，不是人工金标，不改写原实验得分。'
        '最终 fit 另见冻结回执；同视图至多一个目标，先比较实质质量，同等质量时优先正常输入下完整原始生成。'
        '该核验页不读取任何 D1 实际回复。')
    esc=lambda x:html.escape(str(x))
    pre=lambda x:'<pre>'+esc(x)+'</pre>'
    cards=[]
    for r in data:
        a=r['actual_generation']; v=r['verification']
        full='\n\n'.join(m['role'].upper()+':\n'+m['content'] for m in r['normal_messages'])
        generation='\n\n'.join(m['role'].upper()+':\n'+m['content'] for m in a['generation_request']['messages'])
        revised=r['kind']=='minimal_revision'
        cards.append('<article data-source="'+esc(r['source_category'])+'" data-decision="'+r['decision']+'">'
            '<h2>'+esc(r['review_id'])+' · '+esc(r['view_id'])+'</h2>'
            '<p class="badge">'+('AI 复核通过 · 仍待最终去重' if r['decision']=='accept' else 'AI 暂扣')+
            ' | '+esc(r['source_category'])+' | '+('独立最小修订' if revised else '完整保留的实际原始生成')+'</p>'
            '<p>'+esc(r['note']['reason'])+'</p><p>人工判断：无记录；human_judgement=false。'
            '该页面不生成或代签人工导出。</p><p>实际原生成：'+esc(a['arm'])+' / '+str(a['max_new_tokens'])+
            ' 上限 / '+str(a['output_tokens'])+' tokens / '+esc(a['finish_reason'])+' 停止。</p>'
            '<details><summary>完整正常输入与证据（英文；训练输入）</summary>'+pre(full)+'</details>'
            '<details><summary>完整实际生成输入（英文；可能包含 H2 引导）</summary>'+pre(generation)+'</details>'
            '<details open><summary>'+('独立修订目标全文' if revised else '实际回复全文')+'</summary>'+pre(r['chosen']['output'])+'</details>'
            + ('<details><summary>未改动原始回复与修订操作</summary>'+pre(r['revision']['original_output'])+pre(r['revision']['edits'])+'</details>' if revised else '')
            +'<details><summary>身份、来源与核验依据</summary>'+pre(dict(owner_id=r['owner_id'],source_family=r['source_family'],
                input_sha256=r['normal_messages_sha256'],output_sha256=r['chosen']['output_sha256'],
                generation_request_sha256=a['request_sha256'],source_seal=a['source_seal'],checks=r['checks'],verification=v))+
            '</details></article>')
    out.mkdir(parents=True,exist_ok=False)
    (out/'AI_REVIEW_ZH.private.html').write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>探索性 G1 · 实际候选 AI 核验</title>
<style>body{font:16px/1.65 system-ui;background:#f3f5f8;color:#172534;max-width:1100px;margin:24px auto;padding:0 16px}
header,article{background:white;padding:22px;margin:18px 0;border-radius:10px;border:1px solid #d9e1ea}
h1{font-size:25px}h2{font-size:19px;overflow-wrap:anywhere}.badge{color:#174a70;font-weight:650}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.6 system-ui;background:#f7f9fc;padding:16px}
summary{cursor:pointer;padding:10px 0}select,input{font:inherit;padding:7px;max-width:95%}label{display:inline-block;margin:5px}</style>
<header><h1>探索性 G1：实际候选 AI 核验</h1><p>'''+esc(introduction)+'''</p>
<label>来源 <select id="source"><option value="">全部</option><option>MemCalib</option><option>implicit</option><option>ESConv</option></select></label>
<label>AI 判断 <select id="decision"><option value="">全部</option><option value="hold">暂扣 / 争议</option><option value="accept">复核通过</option></select></label>
<label>搜索 <input id="query" placeholder="编号、视图或核验理由"></label><p id="count"></p></header>
'''+''.join(cards)+'''<script>
const cards=[...document.querySelectorAll('article')];
function filter(){const s=document.querySelector('#source').value,d=document.querySelector('#decision').value,q=document.querySelector('#query').value.toLowerCase();let n=0;
for(const a of cards){a.hidden=!!((s&&a.dataset.source!==s)||(d&&a.dataset.decision!==d)||(q&&!a.textContent.toLowerCase().includes(q)));if(!a.hidden)n++;}
document.querySelector('#count').textContent=`显示 ${n} / ${cards.length} 个版本；同题版本可按视图名称搜索。`;}
document.querySelectorAll('select,input').forEach(x=>x.addEventListener('input',filter));filter();</script></html>''')
    write(out/'PAGE_SEAL.json',dict(AI_review_seal_sha256=sha(release/'AI_REVIEW_SEAL.json'),
         page_sha256=sha(out/'AI_REVIEW_ZH.private.html'),records=len(data),human_judgements=0))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--release',required=True);p.add_argument('--out',required=True)
    build(**vars(p.parse_args()))
