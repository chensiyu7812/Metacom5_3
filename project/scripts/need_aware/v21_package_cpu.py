#!/usr/bin/env python3
"""Immutable CPU handoff: actual gold-free calls/materials and bounded human review."""
import argparse, collections, hashlib, html, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from v21_pilot_assets import rows,put,jsonl,sha,fsha

def package(build,out,broot):
    build,out,broot=map(Path,(build,out,broot));out.mkdir(parents=True,exist_ok=False)
    manifest=json.load((build/'MANIFEST.json').open())
    assert all(fsha(build/p)==v for p,v in manifest.items())
    sys.path.insert(0,str(broot/'project/src'))
    from metacom_pm.need_aware.data.short_protocol import instruction
    from metacom_pm.need_aware.runtime.models import NativeTokenizer,QWEN35
    nat=NativeTokenizer(QWEN35)
    subsets=json.load((build/'eval/SUBSETS.json').open());pre=set(subsets['preflight40']);sn=set(subsets['state_natural80']);rs=set(subsets['Rstar60'])
    materials=[];calls=[]
    for r in rows(build/'eval/Cdev.runtime.private.jsonl'):
        for view in ['raw','meta']+(['rstar'] if r['group_id'] in rs else []):
            for mode in ['behavior']+(['state','natural'] if r['group_id'] in sn else []):
                msgs=[dict(m) for m in r['messages_by_representation'][view]]
                if mode=='behavior':msgs[-1]['content']+='\n\n'+instruction(r['options'])
                if mode=='state':msgs[-1]['content']+='\n\n'+r['state_query']
                mid=r['task_id']+'|'+view+'|'+mode;count=len(nat.chat_ids(msgs));cap=384 if mode=='natural' else 64
                assert count<=12000 and count+cap<=16384
                materials.append(dict(material_id=mid,task_id=r['task_id'],group_id=r['group_id'],source_family=r['source_family'],split='Cdev',view=view,mode=mode,messages=msgs,messages_sha256=sha(msgs),input_tokens=count,max_new_tokens=cap,evidence_source_ids=[x['source_id'] for x in r['evidence']],formal=False))
                for model in (['G0'] if view=='rstar' else ['G0','G1','G2']):
                    calls.append(dict(logical_id=mid+'|'+model,material_id=mid,reader=model,view=view,mode=mode,split='Cdev',preflight=r['group_id'] in pre and model=='G0' and mode in ('behavior','state'),adapter_binding=None if model!='G0' else 'existing base inventory',authorized=False))
    for r in rows(build/'eval/Open-dev.runtime.private.jsonl'):
        for view in ('raw','meta'):
            msgs=r['messages_by_representation'][view];mid=r['task_id']+'|'+view+'|natural';count=len(nat.chat_ids(msgs))
            assert count<=12000 and count+384<=16384
            materials.append(dict(material_id=mid,task_id=r['task_id'],source_family=r['source_family'],split='Open-dev',view=view,mode='natural',messages=msgs,messages_sha256=sha(msgs),input_tokens=count,max_new_tokens=384,formal=False))
            for model in ('G0','G1','G2'):calls.append(dict(logical_id=mid+'|'+model,material_id=mid,reader=model,view=view,mode='natural',split='Open-dev',preflight=False,adapter_binding=None,authorized=False))
    assert len(calls)==7440 and len({x['logical_id'] for x in calls})==7440
    jsonl(out/'eval/MATERIALS.private.jsonl',materials);jsonl(out/'eval/CALL_INDEX.private.jsonl',calls)
    # Cross-file parity, strict source equality per representation and isolation.
    canonical=rows(build/'train/G1_G2.fit.private.jsonl');backend=rows(build/'train/G1_G2.backend.private.jsonl')
    assert len(canonical)==len(backend)==500
    for c,b in zip(canonical,backend):
        assert c['example_id']==b['example_id'] and c['messages']==b['messages'] and c['chosen']==b['chosen'] and c['rejected']==b['rejected']
        assert b['provenance']['canonical_task_id']==c['task_id'] and b['task_id'] is None
    audit=rows(build/'audit/GROUP_AUDIT.private.jsonl');ag={a['group_id']:a for a in audit}
    for g in audit:
        a,b=g['anchors'];pair=g['bidirectional']
        if pair:
            assert a['rejected']==[b['chosen']] and b['rejected']==[a['chosen']] and a['chosen']!=b['chosen']
        else:assert a['chosen']==b['chosen'] and not a['rejected'] and not b['rejected']
    fit_sources={sha(' '.join(r['original_text'].split()).casefold()) for g in audit if g['split']=='fit' for a in g['anchors'] for r in a['actual_evidence']}
    dev_sources={sha(' '.join(r['original_text'].split()).casefold()) for g in audit if g['split']=='Cdev' for a in g['anchors'] for r in a['actual_evidence']}
    exact_overlap=fit_sources&dev_sources
    review=rows(build/'audit/TRAIN40.private.jsonl');parts=[]
    names={'I':'加入无关历史，行为保持','T':'真实状态或有效时段改变，行为适配','S':'主体、条件或范围改变，选择适用行为','U':'充分与不足证据，帮助且不编造'}
    for i,g in enumerate(review,1):
        anchors=''
        for k,a in enumerate(g['anchors']):
            messages=a['messages_by_representation']['raw'];body='\n\n'.join(m['role']+':\n'+m['content'] for m in messages)
            anchors+=f'<section><h3>侧 {k}</h3><pre>{html.escape(body)}</pre><p><b>正例</b></p><pre>{html.escape(a["chosen"])}</pre><p><b>负例（无则不参与排序）</b></p><pre>{html.escape(json.dumps(a["rejected"],ensure_ascii=False))}</pre></section>'
        parts.append(f'<article><h2>{i}. {g["axis"]}：{names[g["axis"]]}</h2><p>来源：{g["source"]}；构造/审查为AI，尚无研究者评分。家族：{g["source_family"]}</p><div class="sides">{anchors}</div><p>请核对：证据是否支持正例；两侧互换是否确实错误；回复是否实际完成任务；是否新增个人前提。合成场景的时间是编写事实，不是真人时间。</p><textarea data-id="{g["group_id"]}" placeholder="通过 / 具体错误 / 未知；请写理由"></textarea></article>')
    page='''<!doctype html><meta charset="utf-8"><title>NAA v2.1 40组训练核验</title><style>body{font:16px/1.6 sans-serif;margin:24px;background:#f5f6f2}article{padding:20px;background:white;margin:20px 0;border:1px solid #ccc}.sides{display:grid;grid-template-columns:1fr 1fr;gap:25px}pre{white-space:pre-wrap;font:14px/1.5 monospace}textarea{width:98%;height:100px}button{padding:12px;position:sticky;top:0}@media(max-width:850px){.sides{display:block}}</style><h1>固定40组研究者抽查</h1><p>每轴10组，40个来源/场景家族；I含5组MemCalib、5组合成。原文、正例、负例完整显示。R1在JSON中保留，只增加来源中实际存在的元数据。本页为R0方便并排核验。不得把此抽查称为独立双人评测。</p><button onclick="save()">导出审查 JSON</button>'''+''.join(parts)+'''<script>const key='naa-v21-train40-v1';let x=JSON.parse(localStorage.getItem(key)||'{}');for(const t of document.querySelectorAll('textarea')){t.value=x[t.dataset.id]||'';t.oninput=()=>{x[t.dataset.id]=t.value;localStorage.setItem(key,JSON.stringify(x))}}function save(){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({reviewer:'researcher self report',notes:x},null,2)],{type:'application/json'}));a.download='TRAIN40_human_review.json';a.click()}</script>'''
    (out/'TRAIN40_REVIEW_ZH.private.html').write_text(page)
    report=dict(logical_calls=len(calls),preflight_logical_calls=sum(c['preflight'] for c in calls),materials=len(materials),calls_by_mode=dict(collections.Counter(c['mode'] for c in calls)),max_actual_input_tokens=max(m['input_tokens'] for m in materials),fit_rows=len(canonical),fit_dev_normalized_exact_source_overlap=len(exact_overlap),fit_dev_overlap_is_not_semantic_independence_proof=True,
        training_backend='existing B as_given intake; same model-visible messages/order/targets, canonical task ID retained in provenance',
        train40_groups=len(review),train40_source_families=len({x['source_family'] for x in review}),
        remaining=['researcher40 review','B combined frozen execution identity and resource application','approved actual pilot runs','independent semantic evaluation of actual outputs'],
        statements=['500 positive anchors are not 500 independent scenarios.','All new constructed sequences are short; no 8k deployment capability claim.','Cdev synthetic families and templates are separate; abstract operators shared.','Open-dev is reserved from pre-existing development/training-source assets, not unseen public test.'])
    put(out/'CPU_HANDOFF_SUMMARY.json',report)
    put(out/'MANIFEST.json',{str(p.relative_to(out)):fsha(p) for p in sorted(out.rglob('*')) if p.is_file()})
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build',required=True);p.add_argument('--out',required=True);p.add_argument('--b-root',required=True);a=p.parse_args();package(a.build,a.out,a.b_root)
