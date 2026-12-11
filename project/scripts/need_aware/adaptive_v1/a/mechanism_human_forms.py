#!/usr/bin/env python3
"""Offline human plan-admissibility forms; no gold labels and no network."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import file_sha, put, readl, seal, verify


def form(rows, slot, packet_sha):
    payload=json.dumps(rows,ensure_ascii=False).replace('<','\\u003c')
    template='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>NAC 计划独立试标</title>
<style>body{font:17px/1.6 system-ui;max-width:960px;margin:30px auto;padding:0 20px;background:#f7f8fa;color:#172332}article{background:white;border:1px solid #ccd3df;border-radius:8px;padding:20px;margin:20px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}textarea{width:100%;min-height:65px;font:inherit}label{display:block;margin:12px 0}button,select,input{font:inherit;padding:8px}header{position:sticky;top:0;background:#f7f8fa;padding:10px}</style>
<header><b>NAC 20 家族计划试标</b> <button id="save">导出个人标注</button></header>
<p>先独立阅读输入，记录当前目标、条件和未知；再逐项评计划。允许多个计划可接受。信息不足用 unresolved；不知道资源是否存在不是断定不存在，也不是批准执行。可接受下一步不等于已经产生帮助。请勿查看另一评审或 AI 标注。</p>
<label>真实评审代号 <input id="rater"></label><label><input type="checkbox" id="human">本人独立标注，未使用 AI 代评</label><main></main>
<script>const rows=PAYLOAD;const packetHash=PACKETHASH;const slot=SLOT;
for(const [i,c] of rows.entries()){const a=document.createElement('article');a.dataset.id=c.blind_id;const h=document.createElement('h2');h.textContent=(i+1)+' · '+c.blind_id;a.append(h);for(const e of c.evidence){const p=document.createElement('pre');p.textContent=e.evidence_id+' ['+e.role+'] '+e.text;a.append(p)}const label=document.createElement('label');label.textContent='输入阶段：当前目标、重要条件、缺失信息，写证据编号';const notes=document.createElement('textarea');notes.dataset.key='source_notes';label.append(notes);a.append(label);const lock=document.createElement('button');lock.textContent='锁定输入观察并查看候选计划';const panel=document.createElement('section');panel.hidden=true;for(const cnd of c.candidates){const part=document.createElement('article');part.dataset.option=cnd.option_id;const p=document.createElement('p');p.textContent=cnd.option_id+' · '+cnd.plan;part.append(p);const s=document.createElement('select');for(const v of ['', 'acceptable','unacceptable','unresolved']){const o=document.createElement('option');o.value=v;o.textContent=v||'尚未标注';s.append(o)}part.append(s);const t=document.createElement('textarea');t.placeholder='简短理由及证据编号；unresolved 写缺失前提。';part.append(t);panel.append(part)}lock.onclick=()=>{if(!notes.value.trim()){alert('请先记录输入观察。');return}a.dataset.sourceLockedAt=new Date().toISOString();notes.readOnly=true;lock.disabled=true;panel.hidden=false};a.append(lock,panel);document.querySelector('main').append(a)}
document.querySelector('#save').onclick=()=>{const rater=document.querySelector('#rater').value.trim();if(!rater||!document.querySelector('#human').checked){alert('填写真实评审代号并确认独立完成。');return}const answers=[...document.querySelector('main').children].map(a=>({blind_id:a.dataset.id,source_locked_at:a.dataset.sourceLockedAt||null,source_notes:a.querySelector('[data-key]').value,candidates:[...a.querySelectorAll('[data-option]')].map(p=>({option_id:p.dataset.option,label:p.querySelector('select').value,reason:p.querySelector('textarea').value}))}));if(answers.some(a=>!a.source_locked_at||a.candidates.some(c=>!c.label||!c.reason.trim()))){alert('请完成所有候选标签和依据。');return}const obj={packet_sha256:packetHash,reviewer_slot:slot,reviewer_id:rater,human_self_attestation:true,exported_at:new Date().toISOString(),answers};const url=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='NAC-plan-'+slot+'.json';link.click();URL.revokeObjectURL(url)};</script></html>'''
    return template.replace('PACKETHASH',json.dumps(packet_sha)).replace('SLOT',json.dumps(slot)).replace('PAYLOAD',payload)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pilot',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();verify(a.pilot);a.out.mkdir(parents=True,exist_ok=False)
    counts={}
    for slot in ['human-rater-1','human-rater-2']:
        source=a.pilot/(slot+'.private.jsonl');rows=readl(source)
        if len(rows)!=20 or any(c['label'] is not None for r in rows for c in r['candidates']):
            raise ValueError('expected 20 blank forms without silver labels')
        html=form(rows,slot,file_sha(source));(a.out/(slot+'.html')).write_text(html)
        counts[slot]=sum(len(r['candidates']) for r in rows)
    receipt=dict(status='MATERIALS_READY_NO_HUMAN_RATINGS',families=20,forms=40,candidate_judgements_planned=counts,
                 actual_human_reviewers=0,actual_human_ratings=0,source='fit development pilot, not independent qualification',
                 parent_manifest_sha256=file_sha(a.pilot/'manifest.json'),network_requests=0,
                 identity_note='Browser attestation is self-report, not independent identity authentication')
    put(a.out/'receipt.json',receipt);seal(a.out,metadata=receipt)
    print(json.dumps(receipt))


if __name__=='__main__':main()
