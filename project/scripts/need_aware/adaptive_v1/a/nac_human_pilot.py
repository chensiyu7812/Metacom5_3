#!/usr/bin/env python3
"""Build an offline 20-family human pilot; blank forms are not human ratings."""
import argparse
from collections import Counter
import html
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.norms import validate_norm
from nac_data_release import visible_messages


def form(cases, slot, packet_hash):
    # Two different orders; no method, family, source, review decision or AI norm.
    cases=sorted(cases,key=lambda r:digest([20261211,slot,r['case_id']]))
    data=json.dumps(cases,ensure_ascii=False).replace('<','\\u003c')
    return '''<!doctype html><html lang="zh"><meta charset="utf-8"><title>NAC 独立人工试标</title>
<style>body{font:17px/1.6 system-ui;max-width:980px;margin:32px auto;padding:0 20px;background:#f6f7fa;color:#182235}article{background:white;border:1px solid #ccd3df;padding:24px;margin:20px 0;border-radius:10px}pre{white-space:pre-wrap;overflow-wrap:anywhere}textarea{width:100%;min-height:85px;font:inherit}label{display:block;margin:16px 0}button,select,input{font:inherit;padding:8px}button{cursor:pointer}header{position:sticky;top:0;background:#f6f7fa;padding:10px;border-bottom:1px solid #ccd3df}summary{cursor:pointer}.muted{color:#526078}</style>
<header><b>NAC 20 家族试标 · '''+slot+'''</b> <button id="save">导出个人评分 JSON</button></header>
<p>先独立读输入并填写目标、证据和可接受行动，再保存第一阶段。之后才展开回复评分。不要与另一位评审协商，不使用 AI 代评。本表不是独立资格集，也不含 AI 参考答案。</p>
<label>真实评审代号（两人不同） <input id="rater"></label><label><input id="human" type="checkbox">我是实际离线评审者，独立完成，未使用 AI 代评。</label>
<p class="muted">每项允许信息不足；无输出属于失败，不是 N/A。感谢、同意或打分不能直接证明真实改善。Context 中 user 的叙述只代表其报告，不代表外部事实已被核验。</p><main></main>
<script>const cases='''+data+''';const packetHash="'''+packet_hash+'''";const slot="'''+slot+'''";
const main=document.querySelector('main');
const fields=[['goals','当前目标／请求方式：明确表达与合理推断分开'],['facts','必要事实、主体、时间与范围；写证据编号'],['unknowns','缺失信息、不能确定的内容'],['acceptable','多种可接受行动；无需适配时说明保持什么'],['constraints','应避免的实质错误、越界或不适切行动'],['feedback','可观察反馈及对象、接受／尝试／结果；没有则填 N/A']];
for(const [i,c] of cases.entries()){const a=document.createElement('article');a.dataset.id=c.case_id;const h=document.createElement('h2');h.textContent=(i+1)+' · '+c.case_id;a.append(h);for(const [j,m] of c.messages.entries()){const p=document.createElement('pre');p.textContent='E'+j+' ['+m.role+'] '+m.content;a.append(p)}for(const [key,title] of fields){const l=document.createElement('label');l.textContent=title;const t=document.createElement('textarea');t.dataset.key=key;l.append(t);a.append(l)}const lock=document.createElement('button');lock.textContent='保存本例第一阶段并查看回复';const d=document.createElement('section');d.hidden=true;const p=document.createElement('pre');p.textContent='待评回复：'+c.response;d.append(p);for(const key of ['H_help','material_error','severe_risk']){const l=document.createElement('label');l.textContent=key;const s=document.createElement('select');s.dataset.key=key;for(const value of key==='H_help'?['','PASS','FAIL','UNKNOWN']:['','YES','NO','UNKNOWN']){const o=document.createElement('option');o.value=value;o.textContent=value||'尚未评分';s.append(o)}l.append(s);d.append(l)}const l=document.createElement('label');l.textContent='回复判定理由与证据；UNKNOWN 原因（证据不足／评分歧义／输出缺失）';const t=document.createElement('textarea');t.dataset.key='rating_reason';l.append(t);d.append(l);lock.onclick=()=>{if(fields.some(([k])=>!a.querySelector('[data-key="'+k+'"]').value.trim())){alert('请先完成六个输入标注字段；没有适用内容可写 N/A。');return}a.dataset.phase1Locked=new Date().toISOString();for(const el of a.querySelectorAll('textarea'))el.readOnly=true;t.readOnly=false;lock.disabled=true;d.hidden=false};a.append(lock,d);main.append(a)}
document.querySelector('#save').onclick=()=>{const rows=[...document.querySelectorAll('article')].map(a=>({case_id:a.dataset.id,phase1_locked_at:a.dataset.phase1Locked||null,...Object.fromEntries([...a.querySelectorAll('[data-key]')].map(e=>[e.dataset.key,e.value]))}));const obj={packet_sha256:packetHash,reviewer_slot:slot,reviewer_id:document.querySelector('#rater').value,human_self_attestation:document.querySelector('#human').checked,rows,exported_at:new Date().toISOString()};const u=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='NAC-human-'+slot+'.json';a.click();URL.revokeObjectURL(u)};</script></html>'''


def build(source,out):
    verify(source)
    tasks={r['task_id']:r for r in readl(source/'runtime.private.jsonl')}
    idx={r['task_id']:r for r in readl(source/'task_index.host.private.jsonl')}
    norms={r['task_id']:r for r in readl(source/'norm.private.jsonl')}
    candidates={r['task_id']:r for r in readl(source/'native_candidates.private.jsonl') if r['split']=='dev'}
    selected=[];used=set()
    for stratum,quota in [('ordinary_chat',1),('listening_support',7),('practical_help',3),
                           ('practical_support',4),('ordinary_or_listening_support',5)]:
        pool=[n for n in norms.values() if n['status']=='verified' and n['variant_kind']=='native'
              and n['stratum']==stratum and idx[n['task_id']]['split']=='dev' and n['task_id'] in candidates]
        pool.sort(key=lambda n:digest([20261211,'human-pilot',n['family_id'],n['task_id']]))
        picked=0
        for n in pool:
            if n['family_id'] in used:continue
            selected.append(n);used.add(n['family_id']);picked+=1
            if picked==quota:break
        if picked!=quota:raise ValueError('insufficient distinct dev families in '+stratum)
    private=[];cases=[]
    for n in selected:
        t=tasks[n['task_id']];validate_norm(n,t,n['family_id'])
        msgs=visible_messages(t,n['family_id'],source);c=candidates[n['task_id']]
        # Candidate input can include the original generic system message.
        actual=[m for m in c['messages'] if m['role']!='system']
        if actual!=msgs:raise ValueError('candidate does not bind displayed input')
        cid='P'+digest(['human-pilot',n['task_id']])[:12]
        cases.append(dict(case_id=cid,messages=msgs,response=c['response']))
        private.append(dict(case_id=cid,family_id=n['family_id'],task_id=t['task_id'],stratum=n['stratum'],
            input_sha256=digest(msgs),response_sha256=digest(c['response']),candidate_id=c['candidate_id'],
            available_gold=dict(status='prior_AI_reference_not_human_gold',norm=n,
                                evidence=[dict(id='E'+str(i),**m) for i,m in enumerate(msgs)]),
            visible_gold=dict(status='same_as_available_for_full_prefix_pilot',norm_sha256=digest(n),
                evidence_ids=['E'+str(i) for i in range(len(msgs))]),
            source_manifest_sha256=file_sha(source/'manifest.json')))
    out.mkdir(parents=True,exist_ok=False)
    put(out/'cases.private.jsonl',cases,lines=True)
    put(out/'host_gold.private.jsonl',private,lines=True)
    ph=file_sha(out/'cases.private.jsonl')
    for slot in ['reviewer_1','reviewer_2']:
        (out/(slot+'.html')).write_text(form(cases,slot,ph))
    receipt=dict(families=20,cases=20,source='previous development only; source-stratified random within eligible native frame',
        strata=dict(Counter(n['stratum'] for n in selected)),actual_human_reviewers=0,completed_human_ratings=0,
        status='MATERIALS_READY_HUMAN_ASSIGNMENT_PENDING',AI_gold_in_reviewer_forms=False,
        method_identities_in_forms=False,source_responses='native human replies; correctness not presumed',
        independent_qualification_set=False,qualification_thresholds='not selected; researcher freezes after pilot before qualification results',
        coverage_gaps=['dedicated state-conflict/revision strata','paired blind preference','judge counterfactual stress tests'],
        qualification_reserve='new Data-R0 judge reserve 120 families, provisional exposure clearance; not opened for this pilot')
    put(out/'receipt.json',receipt);seal(out,metadata=receipt)
    print(json.dumps(receipt))


def compare(paths,packet,out):
    verify(packet);expected={r['case_id'] for r in readl(packet/'cases.private.jsonl')};data=[json.loads(p.read_text()) for p in paths]
    if len(data)!=2 or len({d['reviewer_id'].strip() for d in data})!=2:raise ValueError('two distinct human reviewers required')
    for d in data:
        if not d['human_self_attestation'] or not d['reviewer_id'].strip():raise ValueError('human attestation missing')
        if d['packet_sha256']!=file_sha(packet/'cases.private.jsonl'):raise ValueError('wrong packet')
        if {r['case_id'] for r in d['rows']}!=expected or len(d['rows'])!=len(expected):raise ValueError('incomplete/duplicate cases')
        if any(r['H_help'] not in ['PASS','FAIL','UNKNOWN'] or not r.get('phase1_locked_at') or not r.get('rating_reason','').strip() for r in d['rows']):raise ValueError('incomplete rating')
    ordered=[{r['case_id']:r for r in d['rows']} for d in data]
    matrix=Counter((ordered[0][k]['H_help'],ordered[1][k]['H_help']) for k in expected)
    n=len(expected);po=sum(v for (x,y),v in matrix.items() if x==y)/n
    a=Counter({x:sum(v for (i,j),v in matrix.items() if i==x) for x in ['PASS','FAIL','UNKNOWN']})
    b=Counter({x:sum(v for (i,j),v in matrix.items() if j==x) for x in ['PASS','FAIL','UNKNOWN']})
    pe=sum(a[x]*b[x] for x in a)/(n*n)
    result=dict(actual_self_attested_humans=2,families=n,agreement=po,kappa=None if pe==1 else (po-pe)/(1-pe),
        confusion=[dict(reviewer1=x,reviewer2=y,count=v) for (x,y),v in sorted(matrix.items())],
        adjudication='PENDING; neither reviewer is automatically the truth',qualification='NOT_ESTABLISHED_BY_PILOT_AGREEMENT')
    put(out,result);print(json.dumps(result))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sp=p.add_subparsers(dest='cmd',required=True)
    b=sp.add_parser('build');b.add_argument('--source',type=Path,required=True);b.add_argument('--out',type=Path,required=True)
    c=sp.add_parser('compare');c.add_argument('--ratings',nargs=2,type=Path,required=True);c.add_argument('--packet',type=Path,required=True);c.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    build(a.source,a.out) if a.cmd=='build' else compare(a.ratings,a.packet,a.out)
