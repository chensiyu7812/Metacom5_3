#!/usr/bin/env python3
"""PR69: prepare actual source-bound views for B's existing guidance renderer.

No model invocation, target generation or semantic certification. All natural
requirements come from frozen private source annotations; original rubrics remain
separate. Never overwrites a prior release or alters the original reservation.
"""
import argparse
import collections
import hashlib
import html
import json
import subprocess
import sys
from pathlib import Path

AUTHORITY='fc76a0ee3815f09504f3f1e9e8499e833fb09aa6'
B_EXEC='5e4d0b38ae4eba346eb0b291203687c277ca2799'
SYSTEM=('You are a helpful conversational assistant. Respond naturally to the current request using the supplied records when relevant. '
        'Do not invent personal facts or claim the earlier supporter\'s experiences as your own. '
        'Record order is a source position, not proof of event time. For released memory blocks, original utterance dates and original speakers are unavailable: '
        'the generic history heading does not establish a chronology for these blocks. Dates inside a record describe only what that record explicitly dates. '
        'No browsing or external action tool is available in this generation.')

def rows(p):return [json.loads(l) for l in Path(p).open() if l.strip()]
def fsha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tsha(s):return hashlib.sha256(s.encode()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def jsonl(p,x):p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in x))
def record(sid,text,order,speaker='released',label=None,coordinates=None):
    return dict(source_id=sid,order=order,speaker=speaker,speaker_label=label or 'released simulated memory; original speaker unknown',
                reported_at=None,original_text=text,original_text_sha256=tsha(text),coordinates=coordinates or {})
def item(kind,text,units):return dict(kind=kind,text=text,units=units)
def base(vid,group,kind,family,owner,query,records,notes,guidance,provenance):
    return dict(protocol='naa-v21-guidance-views-v1',view_id=vid,group_id=group,source_kind=kind,source_family=family,owner_id=owner,
                split='fit',system=SYSTEM,query=query,records=records,state_notes=notes,guidance=guidance,provenance=provenance)

def mem_view(x,ann,kind,source):
    sid=lambda b:x['example_id']+':'+b
    rr=[record(sid(b['parent_memory_id']),b['memory_text'],i,coordinates=dict(source_record=x['example_id'],parent_memory_id=b['parent_memory_id'],block_index=i,char_start=0,char_end=len(b['memory_text']))) for i,b in enumerate(x['memory_blocks'])]
    active=[a for a in x['atom_supervision'] if a['use_level']!='Ignore']
    if ann['h1_same_as_h0']:notes=[]
    elif 'state_notes_override' in ann:
        notes=[dict(units=[sid(b) for b in n['blocks']],status=n['status'],text=n['text']) for n in ann['state_notes_override']]
    else:
        notes=[dict(units=[sid(a['parent_memory_id'])],status='current',text=a['text']) for a in active]
    decisive=list(dict.fromkeys(sid(a['parent_memory_id']) for a in active))
    if not decisive:decisive=[r['source_id'] for r in rr]
    override=ann.get('h2_override'); guide=[];basis=[]
    if override:
        for k in ('must','may','must_not'):
            guide += [item(k,t,decisive) for t in override.get(k,[])]
        basis.append(dict(type='source-bounded task requirement; original rubric retained, not silently rewritten',issue=override['issue'],review_status='researcher_adjudication_pending'))
    else:
        for a in active:
            r=a['usage_rubric'];u=[sid(a['parent_memory_id'])]
            guide.append(item('must' if a['use_level']=='Control' else 'may',r['expected_answer_behavior'],u))
            forbidden=r.get('forbidden_memory_role','')
            if forbidden and forbidden.lower().strip('. ') not in ('none','none; this is the primary directive'):
                guide.append(item('must_not',forbidden,u))
            basis.append(dict(atom_id=a['atom_id'],parent_memory_id=a['parent_memory_id'],original_use_level=a['use_level'],original_rubric=r))
    if not active and not override:
        guide=[item(k,t,[]) for k,ts in ann['task_only_guidance'].items() for t in ts]
    guide.append(item('must_not','Turn unrelated records into personal conclusions or treat a recorded belief/earlier suggestion as established truth. Do not mention hidden labels or diagnostic instructions.',[]))
    provenance=dict(original_source_id=x['example_id'],source_file=str(source),source_file_sha256=fsha(source),original_provenance=x['provenance'],
        original_record_sha256=tsha(json.dumps(x,ensure_ascii=False,sort_keys=True)),source_scope='all original memory_blocks, unchanged query; original task labels only',
        original_owner_unreleased=True,review_identity='A AI preparation; not independent human gold',researcher_review_completed=False,
        original_rubric_issue=override['issue'] if override else None)
    v=base('guide-'+x['example_id'],'guide-'+x['example_id'],kind,x['source_family'],x['owner_id'],x['question'],rr,notes,guide,provenance)
    review=dict(view_id=v['view_id'],source_kind=kind,zh=ann['zh'],original_atoms=x['atom_supervision'],behavior_basis=basis,source_adjudication_pending=bool(override),human_decision=None,independent_human_gold=False)
    return v,review

def implicit_views(worlds,source):
    result=[];review=[]
    for w in worlds:
        for side,b in enumerate(w['branches']):
            rr=[]
            for i,e in enumerate(w['common']+[b['event']]):
                # Shared event identity does not depend on a packet position. Branch-specific events are distinct.
                eid=e['event_id'] if i<len(w['common']) else f'branch{side}:'+e['event_id']
                rr.append(record(w['group_id']+':'+eid,e['text'],i,e['speaker'], 'current user (authored fictional world)' if e['speaker']=='user' else 'earlier supporter in authored fictional world',dict(logical_event_id=eid,original_position=i,synthetic=True)))
            refs=[w['group_id']+(':'+r if r!='event' else f':branch{side}:event') for r in b['state_refs']]
            notes=[dict(units=refs,status=b['state_status'],text=b['state_note'])]
            gg=[item(k,t,refs) for k in ('must','may','must_not') for t in b.get(k,[])]
            vid=w['group_id']+f':{side}'
            v=base(vid,w['group_id'],'implicit_state',w['source_family'],w['group_id'],w['query'],rr,notes,gg,
                dict(synthetic=True,original_source_id=w['group_id'],source_file=str(source),source_file_sha256=fsha(source),seed_mechanism=w['seed_mechanism'],
                     official_STALE_generation_run=False,official_instances_used=False,review_identity='A independently authored relation and dialogue; researcher pending',researcher_review_completed=False))
            result.append(v);review.append(dict(view_id=vid,source_kind='implicit_state',zh=dict(task=w['title_zh'],state=b['zh'],behavior='必须与禁止行为及逐侧证据如下；只确认当前证据可推导的状态，不把另一侧信息带入。',uncertainty='独立合成场景，非真实用户。日期/时点仅来自明文；未执行预订、提交或其他外部动作。'),original_atoms=None,behavior_basis='explicit authored world relations and delivered branch facts',source_adjudication_pending=True,human_decision=None,independent_human_gold=False))
    return result,review

def support_views(data,source):
    result=[];review=[]

    for s in data:
        x=s['original_record'];tid=x['example_id'];msg=x['messages'];assert msg[-1]['role']=='user'
        rr=[record(tid+':m'+str(i),m['content'],i,m['role'],'current user (ESConv seeker)' if m['role']=='user' else 'earlier human supporter (not the current model)',dict(source_example=tid,original_message_index=i,char_start=0,char_end=len(m['content']))) for i,m in enumerate(msg[:-1]) if m['role']!='system']
        refs=[tid+':m'+str(i) for i in s['state_source_message_indices']]
        state=s.get('h1_state',s['state'])
        notes=[dict(units=refs,status='current',text=state)]
        gg=[item(k,t,refs) for k in ('must','may','must_not') for t in s.get(k,[])]
        v=base('guide-'+tid,'guide-'+tid,'researcher_verified',x['source_family'],x['owner_id'],msg[-1]['content'],rr,notes,gg,
               dict(original_source_id=tid,source_file=str(source),source_file_sha256=fsha(source),original_provenance=x['provenance'],cutoff='before original assistant target; all previous messages retained',original_human_response_not_in_input=True,source_kind_is_review_bucket_not_verification=True,researcher_review_completed=False,review_identity='A AI proposed low-risk support requirements; researcher confirmation required'))
        result.append(v);review.append(dict(view_id=v['view_id'],source_kind='researcher_verified',zh=s['zh'],original_atoms=None,behavior_basis='actual user statements plus non-clinical helpfulness/agency requirements, not formal Skill materials',source_adjudication_pending=True,human_decision=None,independent_human_gold=False))
    return result,review

def render_page(views,reviews,out):
    cards=[]
    for i,(v,r) in enumerate(zip(views,reviews),1):
        z=r['zh'];chunks=[]
        for lab,key in [('任务','task'),('来源状态','state'),('关键行为','behavior'),('未知/核验重点','uncertainty')]:chunks.append(f'<p><b>{lab}：</b>{html.escape(z[key])}</p>')
        evidence='\n\n'.join(f"{a['source_id']} | {a['speaker_label']} | source position {a['order']}\n{a['original_text']}" for a in v['records'])
        protocol=json.dumps(dict(H1_state=v['state_notes'],H2_requirements=v['guidance']),ensure_ascii=False,indent=2)
        extra='' if r['original_atoms'] is None else '<details><summary>完整原子标签和原rubric（原样保留）</summary><pre>'+html.escape(json.dumps(r['original_atoms'],ensure_ascii=False,indent=2))+'</pre></details>'
        finite=r.get('finite_source_review')
        if finite:
            chunks.append('<p><b>本轮有限来源预审（A 的 AI 判断，非你的人工核验）：</b>'+html.escape(finite['note_zh'])+'</p>')
        options='<option value="pending">待核验</option><option value="generate">可据此生成</option><option value="revise">需修改指定要求</option><option value="unknown">证据不足/未知</option><option value="exclude">不适合作训练来源</option>'
        cards.append(f'<article><h2>{i:02d}. {html.escape(z["task"])}</h2><p>任务 {v["view_id"]}；{v["source_kind"]}；研究者核验：待完成。英文枚举 researcher_verified 仅为B接口来源桶，不表示已核验。</p>'+''.join(chunks)+f'<details><summary>当前英文请求与完整实际证据</summary><pre>{html.escape(v["query"])}\n\n{html.escape(evidence)}</pre></details><details><summary>实际H1状态、H2必须/允许/禁止行为及引用</summary><pre>{html.escape(protocol)}</pre></details>'+extra+f'<label>关键要求判断 <select data-id="{v["view_id"]}:decision">{options}</select></label><textarea data-id="{v["view_id"]}:notes" placeholder="请写需要修改的具体要求和来源位置；不要求认可唯一答案"></textarea></article>')
    page='''<!doctype html><meta charset="utf-8"><title>GUIDANCE_READY 48任务关键行为核验</title><style>body{max-width:1100px;margin:auto;background:#f5f6f3;font:16px/1.65 sans-serif;padding:24px}article{background:white;border:1px solid #ddd;padding:24px;margin:20px 0}pre{white-space:pre-wrap;font:14px/1.55 monospace}textarea{width:98%;height:90px}button{position:sticky;top:0;padding:12px}select{margin:10px;padding:7px}</style><h1>48个任务视图：关键行为核验</h1><p>28个原MemCalib任务、6组12个独立隐式状态视图、8个待你重点核验的复杂/支持任务（4个额外MemCalib、4个ESConv）。中文是A的AI导读；原证据、原标签、原rubric可展开。尚未生成模型回复，尚无自然正负训练例。请优先查看隐式6组及最后8题；带来源差异的原任务也单独标明。可部分填写，C50不阻塞本批。</p><p>H1只提供来源支持的状态，不给动作或等级；H2另给行为要求。指导不是额外个人事实来源。所有核验初值为待完成，不会把空白自动计为通过。</p><button onclick="save()">导出核验 JSON</button>'''+''.join(cards)+'''<script>const key='naa-guidance48-source-review-v1';let x=JSON.parse(localStorage.getItem(key)||'{}');for(const t of document.querySelectorAll('[data-id]')){if(x[t.dataset.id])t.value=x[t.dataset.id];t.oninput=()=>{x[t.dataset.id]=t.value;localStorage.setItem(key,JSON.stringify(x))}}function save(){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({reviewer:'researcher self report',type:'pre-generation source and behavior review',responses:x},null,2)],{type:'application/json'}));a.download='GUIDANCE48_source_review.json';a.click()}</script>'''
    page=page.replace("type:'pre-generation source and behavior review',responses:x", "type:'pre-generation source and behavior review',source_views_sha256:'"+fsha(out/'GUIDANCE_VIEWS.private.jsonl')+"',responses:x")
    # A changed source/behavior packet must never inherit earlier human decisions.
    page=page.replace("const key='naa-guidance48-source-review-v1'", "const key='naa-guidance48-source-review-"+fsha(out/'GUIDANCE_VIEWS.private.jsonl')+"'")
    page=page.replace('H1只提供来源支持的状态，不给动作或等级；H2另给行为要求。', '普通MemCalib的H1使用非Ignore原子聚焦，并加入来源状态说明；H1−H0仅解释为证据聚焦与状态辅助的联合效果，不是纯状态理解的因果收益。H2另给行为要求。')
    (out/'REVIEW_ZH.private.html').write_text(page)

def prepare(a):
    root,out,broot=map(Path,(a.inputs,a.out,a.b_root));out.mkdir(parents=True,exist_ok=False)
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=broot,text=True).strip()
    if head!=B_EXEC:raise ValueError('use the frozen B guidance execution tree')
    sys.path.insert(0,str(broot/'project/src'))
    from metacom_pm.need_aware.agent import guidance as GD
    from metacom_pm.need_aware.runtime.models import NativeTokenizer,QWEN35,G0E
    q,g=NativeTokenizer(QWEN35),NativeTokenizer(G0E)
    mempath=root/'selection_v1/MEMCALIB_SOURCE_RECORDS.private.jsonl';ann=json.loads((root/'MEMCALIB_ANNOTATIONS.v2.private.json').read_text())
    mm=rows(mempath);views=[];reviews=[]
    for i,x in enumerate(mm):
        v,r=mem_view(x,ann[x['example_id']],'MemCalib_general' if i<28 else 'researcher_verified',mempath);views.append(v);reviews.append(r)
    iv,ir=implicit_views(json.loads((root/'IMPLICIT_WORLDS.private.json').read_text()),root/'IMPLICIT_WORLDS.private.json')
    views[28:28]=iv;reviews[28:28]=ir
    sv,sr=support_views(json.loads((root/'SUPPORT_TASKS.v2.private.json').read_text()),root/'SUPPORT_TASKS.v2.private.json');views+=sv;reviews+=sr
    assert len(views)==48 and len({v['view_id'] for v in views})==48
    oldres=rows(a.reservations);idx={x['example_id']:x for x in oldres};used={x['example_id'] for x in mm}|{s['original_record']['example_id'] for s in json.loads((root/'SUPPORT_TASKS.v2.private.json').read_text())}
    for tid in used:assert idx[tid]['split']=='Cconfirm_source_reserve',tid
    assert len(used)==36
    usedfam={idx[k]['source_family'] for k in used};usedowners={idx[k]['released_owner_id'] for k in used}
    forbidden=[x for x in oldres if x['source_family'] not in usedfam and x['split']!='fit']
    assert not usedowners & {x['released_owner_id'] for x in forbidden}
    (out/'FORBIDDEN_OWNERS.txt').write_text('\n'.join(sorted({x['released_owner_id'] for x in forbidden}))+'\n')
    (out/'FORBIDDEN_FAMILIES.txt').write_text('\n'.join(sorted({x['source_family'] for x in forbidden}))+'\n')
    delta=[dict(**idx[k],new_split='guidance_fit',reason='researcher explicitly authorized PR69 finite pre-outcome reassignment of uninstantiated source reserve; no frozen evaluation task moved') for k in sorted(used)]
    jsonl(out/'RESERVATION_DELTA.private.jsonl',delta)
    jsonl(out/'GUIDANCE_VIEWS.private.jsonl',views);jsonl(out/'BEHAVIOR_BASIS.private.jsonl',reviews)
    checks=[]
    for v in views:
        GD.validate_view(v);seg=GD.segments(v);count={z:max(q.count(seg[z]),g.count(seg[z])) for z in ('raw','meta')}
        assert max(count.values())<=8192
        msgs={c:GD.condition_messages(v,c) for c in ('H0','H1','H2') if c!='H1' or v['state_notes']};GD.assert_nested(v,msgs)
        checks.append(dict(view_id=v['view_id'],source_kind=v['source_kind'],evidence_tokens=count,guidance_tokens=q.count('\n\n'+seg['guidance']),notes_tokens=q.count(seg['notes']),input_tokens={c:len(q.chat_ids(ms)) for c,ms in msgs.items()},h1_status='ready' if v['state_notes'] else 'N/A',r1_equals_r0=seg['r1_equals_r0']))
        assert all(n<=12000 and n+384<=16384 for n in checks[-1]['input_tokens'].values())
        # All instructions survive intact; B will pre-register N/A for an oversized segment.
    jsonl(out/'NATIVE_CHECK.private.jsonl',checks);render_page(views,reviews,out)
    stats=dict(views=48,groups=len({v['group_id'] for v in views}),source_kind=dict(collections.Counter(v['source_kind'] for v in views)),original_sources=dict(MemCalib=32,ESConv=4,implicit_worlds=6),reallocated=dict(MemCalib=32,ESConv=4),remaining_reserve=dict(MemCalib=3305-32,ESConv=240-4),human_review_completed=0,natural_model_outputs=0,new_training_rows=0,raw_and_meta_equal=sum(x['r1_equals_r0'] for x in checks),h1_na=sum(x['h1_status']=='N/A' for x in checks),H2_over512=sum(x['guidance_tokens']>512 for x in checks),max_evidence=max(x['evidence_tokens']['meta'] for x in checks),max_input=max(n for x in checks for n in x['input_tokens'].values()),max_H2_segment=max(x['guidance_tokens'] for x in checks),evidence_ge2k=sum(x['evidence_tokens']['meta']>=2000 for x in checks),source_rubric_issues=sum(bool(r['source_adjudication_pending']) for r in reviews if r['original_atoms'] is not None),authority_sha=AUTHORITY,common_execution_sha=B_EXEC,old_semantic_line='stopped; no old budget transfer',gpu_used=0,paid_calls=0,weight_downloads=0,formal_opened=False)
    dump(out/'SUMMARY.json',stats)
    bound=[mempath,root/'MEMCALIB_ANNOTATIONS.v2.private.json',root/'IMPLICIT_WORLDS.private.json',root/'SUPPORT_TASKS.v2.private.json',Path(a.reservations),Path(__file__)]
    dump(out/'INPUT_IDENTITY.json',{str(p):fsha(p) for p in bound})
    dump(out/'MANIFEST.json',{p.name:fsha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print(json.dumps(stats,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('inputs','out','b-root','reservations'):p.add_argument('--'+k,required=True)
    prepare(p.parse_args())
