#!/usr/bin/env python3
"""Apply the one bounded source-review overlay to an already frozen guidance pool.

No selection or allocation. H0/H1, evidence, queries and implicit worlds must stay
unchanged. Original labels and previous releases remain intact.
"""
import argparse
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path
from guidance_prepare import B_EXEC, dump, fsha, jsonl, render_page, rows


def finalize(a):
    prior, decisions, out, broot = map(Path, (a.prior, a.decisions, a.out, a.b_root))
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=broot,text=True).strip()==B_EXEC
    out.mkdir(parents=True,exist_ok=False)
    old=rows(prior/'GUIDANCE_VIEWS.private.jsonl');views=copy.deepcopy(old)
    reviews=rows(prior/'BEHAVIOR_BASIS.private.jsonl')
    fixes=json.loads(decisions.read_text());by_id={x['view_id']:x for x in fixes}
    assert len(by_id)==len(fixes)==11 and sum(x['prior_registered_ten'] for x in fixes)==10
    assert set(by_id)<={v['view_id'] for v in views}
    for v,review in zip(views,reviews):
        assert v['view_id']==review['view_id']
        if v['view_id'] not in by_id:continue
        fix=by_id[v['view_id']]
        assert v['guidance']==fix['guidance_before']
        assert review['original_atoms']==fix['original_atoms']
        v['guidance']=fix['guidance_after']
        v['provenance']['finite_source_review']=dict(file=str(decisions),sha256=fsha(decisions),identity=fix['review_identity'],human_decision=None)
        review['finite_source_review']=dict(note_zh=fix['note_zh'],identity=fix['review_identity'],human_decision=None,source_ids=[x['source_id'] for x in fix['evidence']])
        review['prior_behavior_basis']=review['behavior_basis']
        review['behavior_basis']=dict(independent_source_requirements=v['guidance'],original_labels_unchanged=True,source_review_sha256=fsha(decisions))
        review['source_adjudication_pending']=True
        assert review['human_decision'] is None and not v['provenance']['researcher_review_completed']
    for before,after in zip(old,views):
        assert all(before[k]==after[k] for k in before if k not in ('guidance','provenance'))
        if before['source_kind']=='implicit_state':assert before==after
    # Carry forward the existing transaction; do not allocate any source a second time.
    for name in ('RESERVATION_DELTA.private.jsonl','FORBIDDEN_OWNERS.txt','FORBIDDEN_FAMILIES.txt'):
        shutil.copyfile(prior/name,out/name)
        assert fsha(prior/name)==fsha(out/name)
    jsonl(out/'GUIDANCE_VIEWS.private.jsonl',views)
    jsonl(out/'BEHAVIOR_BASIS.private.jsonl',reviews)
    sys.path.insert(0,str(broot/'project/src'))
    from metacom_pm.need_aware.agent import guidance as GD
    from metacom_pm.need_aware.runtime.models import NativeTokenizer,QWEN35,G0E
    q,g=NativeTokenizer(QWEN35),NativeTokenizer(G0E);checks=[]
    for before,v in zip(old,views):
        GD.validate_view(v)
        for arm in ('H0','H1'):
            if arm=='H1' and not before['state_notes']:
                assert not v['state_notes']
                continue
            assert GD.condition_messages(before,arm)==GD.condition_messages(v,arm)
        seg=GD.segments(v);counts={k:max(q.count(seg[k]),g.count(seg[k])) for k in ('raw','meta')}
        assert max(counts.values())<=8192
        msgs={k:GD.condition_messages(v,k) for k in ('H0','H1','H2') if k!='H1' or v['state_notes']}
        GD.assert_nested(v,msgs)
        counts_input={k:len(q.chat_ids(m)) for k,m in msgs.items()}
        assert max(counts_input.values())<=12000 and max(counts_input.values())+384<=16384
        guide=q.count('\n\n'+seg['guidance']);assert guide<=512
        checks.append(dict(view_id=v['view_id'],source_kind=v['source_kind'],evidence_tokens=counts,guidance_tokens=guide,notes_tokens=q.count(seg['notes']),input_tokens=counts_input,h1_status='ready' if v['state_notes'] else 'N/A',r1_equals_r0=seg['r1_equals_r0']))
    jsonl(out/'NATIVE_CHECK.private.jsonl',checks)
    render_page(views,reviews,out)
    summary=json.loads((prior/'SUMMARY.json').read_text())
    summary.update(source_rubric_issues=11,original_registered_rubric_cases=10,additional_applicability_case=1,finite_AI_reviewed=11,human_review_completed=0,new_allocations_this_revision=0,guidance_changed=sum(x['guidance_changed'] for x in fixes),H0_H1_changed=0,implicit_views_changed=0,
        max_input=max(n for c in checks for n in c['input_tokens'].values()),max_H2_segment=max(c['guidance_tokens'] for c in checks),
        H1_contrast_interpretation='Evidence focusing plus state assistance; not an isolated causal effect of state understanding.',prior_release=str(prior))
    dump(out/'SUMMARY.json',summary)
    dump(out/'INPUT_IDENTITY.json',{str(p):fsha(p) for p in [prior/'MANIFEST.json',decisions,Path(__file__),Path(__file__).with_name('guidance_prepare.py')]})
    dump(out/'MANIFEST.json',{p.name:fsha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('prior','decisions','out','b-root'):p.add_argument('--'+k,required=True)
    finalize(p.parse_args())
