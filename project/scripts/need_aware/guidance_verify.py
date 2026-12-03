#!/usr/bin/env python3
"""CPU provenance and actual-request checks; no model score or semantic admission."""
import argparse
import collections
import hashlib
import json
from pathlib import Path


def rows(p):
    return [json.loads(l) for l in Path(p).open() if l.strip()]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(a):
    release, requests, old, out = map(Path, (a.release, a.requests, a.old_pilot, a.out))
    out.mkdir(parents=True, exist_ok=False)
    views=rows(release/'GUIDANCE_VIEWS.private.jsonl')
    normal={v['view_id']:v for v in rows(requests/'NORMAL_INPUTS.private.jsonl')}
    rr=rows(requests/'requests.private.jsonl')
    h3=rows(requests/'h3/H3_REQUESTS.private.jsonl')
    by_task=collections.defaultdict(dict)
    for r in rr:
        by_task[r['task_id']][r['arm']]=r
    mem={x['example_id']:x for x in rows(a.original_memcalib)}
    support={x['example_id']:x for x in rows(a.original_support)}
    deny_owners=set((release/'FORBIDDEN_OWNERS.txt').read_text().splitlines())
    deny_families=set((release/'FORBIDDEN_FAMILIES.txt').read_text().splitlines())
    assert len(views)==48 and len(normal)==48 and len(by_task)==48 and len(h3)==48
    for v in views:
        vid=v['view_id']; n=normal[vid]; runs=by_task[vid]
        assert v['owner_id'] not in deny_owners and v['source_family'] not in deny_families
        assert v['split']=='fit' and not v['provenance']['researcher_review_completed']
        assert runs['guide:H0']['messages']==n['R1_messages']==n['R0_messages']
        assert n['R1_messages'][-1]['content']==v['query']
        baseline=runs['guide:H0']['messages']
        for r in runs.values():
            if r['status']=='not_evaluable':
                assert r['arm']=='guide:H1' and not v['state_notes']
                continue
            assert r['messages'][0]==baseline[0] and r['messages'][-1]==baseline[-1]
            assert r['messages'][1]['content'].startswith(baseline[1]['content'])
            assert r['decode']['max_new_tokens']==384 and not r['decode']['enable_thinking']
        refs={r['source_id'] for r in v['records']}
        assert len(refs)==len(v['records'])
        assert all(r['reported_at'] is None for r in v['records'])
        for note in v['state_notes']+v['guidance']:
            assert set(note['units'])<=refs
        for rec in v['records']:
            assert rec['original_text_sha256']==hashlib.sha256(rec['original_text'].encode()).hexdigest()
        original_id=v['provenance']['original_source_id']
        if original_id in mem:
            src=mem[original_id]
            assert v['query']==src['question']
            assert [r['original_text'] for r in v['records']]==[b['memory_text'] for b in src['memory_blocks']]
        elif original_id in support:
            src=support[original_id]
            assert v['query']==src['messages'][-1]['content']
            assert [r['original_text'] for r in v['records']]==[m['content'] for m in src['messages'][:-1] if m['role']!='system']
        else:
            assert v['source_kind']=='implicit_state' and v['provenance']['synthetic']
    for r in h3:
        peer=by_task[r['view_id']]['guide:H2']
        assert r['messages']==peer['messages'] and r['h2_request_sha256']==peer['request_sha256']
    basis=rows(release/'BEHAVIOR_BASIS.private.jsonl')
    for r in basis:
        v=next(v for v in views if v['view_id']==r['view_id'])
        oid=v['provenance']['original_source_id']
        if oid in mem: assert r['original_atoms']==mem[oid]['atom_supervision']
    # This audit does not repair/rebuild the old dataset. Only actual preflight40 is in use.
    subset=json.loads((old/'eval/SUBSETS.json').read_text())['preflight40']
    audit=rows(old/'audit/GROUP_AUDIT.private.jsonl')
    historical=[]; selected=[]
    for x in audit:
        aa,bb=x['anchors']; aidx={r['original_text_sha256']:r for r in aa['actual_evidence']}
        common=[]; differences=[]
        for b in bb['actual_evidence']:
            if b['original_text_sha256'] not in aidx:continue
            ar=aidx[b['original_text_sha256']];common.append(b['original_text_sha256'])
            changed=[k for k in ('source_id','reported_at','order') if ar[k]!=b[k]]
            if changed:differences.append(dict(text_sha256=b['original_text_sha256'],changed=changed,side0={k:ar[k] for k in changed},side1={k:b[k] for k in changed}))
        item=dict(group_id=x['group_id'],axis=x['axis'],split=x['split'],shared_events=len(common),differences=differences,actually_used=x['group_id'] in subset)
        if item['actually_used']:selected.append(item)
        if differences:historical.append(item)
    assert len(selected)==40 and not any(x['differences'] for x in selected)
    assert all(x['source']=='A_authored_synthetic' for x in audit if x['group_id'] in subset)
    (out/'USED_CONTROL_AUDIT.private.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in selected))
    (out/'UNUSED_HISTORICAL_IDENTITY_ISSUES.private.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in historical))
    report=dict(views=48,groups=len({v['group_id'] for v in views}),source_original_bytes_preserved=True,original_MemCalib_atoms_preserved=True,source_references_present=True,source_references_are_not_semantic_certification=True,
        logical_H0_H1_H2_rows=len(rr),actual_ready_H0_H1_H2_requests=sum(r['status']=='ready' for r in rr),not_evaluable_H1=sum(r['status']=='not_evaluable' for r in rr),actual_H3_requests=len(h3),H2_H3_same_messages=48,H0_normal_inputs_equal=48,no_fabricated_utterance_dates=True,
        used_preflight_groups=40,used_preflight_shared_events=sum(x['shared_events'] for x in selected),used_preflight_identity_errors=0,used_preflight_MemCalib_groups=0,old_controls_changed=0,
        unused_historical_identity_affected_groups=len(historical),unused_historical_identity_by_axis_split=dict(collections.Counter(x['axis']+'|'+x['split'] for x in historical)),
        no_old_fit_or_full_Cdev_execution_authorized=True,human_review_completed=0,semantic_behavior_results='not yet available',
        inputs={str(p):sha(p) for p in [release/'GUIDANCE_VIEWS.private.jsonl',requests/'requests.private.jsonl',requests/'h3/H3_REQUESTS.private.jsonl',old/'eval/SUBSETS.json',old/'audit/GROUP_AUDIT.private.jsonl',Path(a.original_memcalib),Path(a.original_support)]})
    (out/'VERIFY.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='inputs'},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('release','requests','old-pilot','original-memcalib','original-support','out'):p.add_argument('--'+k,required=True)
    main(p.parse_args())
