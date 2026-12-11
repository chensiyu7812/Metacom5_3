#!/usr/bin/env python3
"""Exercise actual B messages -> strict parser -> a2 renderer on real fit evidence.

No model is invoked. Sparse observations remain INTERFACE PROBES, not approved
full-assessment training targets. A cannot sign B's independent acceptance.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def readl(p):return [json.loads(l) for l in Path(p).read_text().splitlines() if l.strip()]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--b-root',type=Path,required=True);ap.add_argument('--cases',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True);a=ap.parse_args()
    sys.path.insert(0,str(a.b_root/'project/src'))
    from metacom_pm.need_aware.adaptive_v1 import assessment as S
    from metacom_pm.need_aware.adaptive_v1 import state as ST
    a.out.mkdir(parents=True,exist_ok=False);probes=[];receipts=[]
    for c in readl(a.cases):
        states=c['supervision'].get('states',[])
        if c['split']!='fit' or not states:continue
        ev=c['evidence'];query=ev[-1]['text']
        recent=[dict(role=e['role'],content=e['text']) for e in ev[:-1]]
        rec,dedupe=S.recent_units(c['case_id'],recent)
        obs=S.Observation('pre_retrieval',c['case_id'],c['family_id'],query,rec,[],{},dedupe=dedupe)
        labels={e['evidence_id']:('NOW' if i==len(ev)-1 else 'R'+str(i+1)) for i,e in enumerate(ev)}
        byid={e['evidence_id']:e for e in ev};lines=[];covered=[];unrepresentable=[]
        for s in states:
            if s['annotation_status']!='annotated':continue
            kind=s['kind'];value=s['proposition']
            if len(value)>200 or '\n' in value or '|' in value:
                unrepresentable.append(dict(state_id=s['state_id'],reason='native_field_limit'));continue
            if kind=='goal':
                if 'goal' in covered:
                    unrepresentable.append(dict(state_id=s['state_id'],reason='native_single_goal'));continue
                line='GOAL: '+value;field='goal'
            elif kind=='unknown':line='UNKNOWN: '+value;field='gaps'
            elif kind=='emotion':line='AFFECT: '+value;field='affect'
            elif kind=='constraint':
                refs=[x for x in s['evidence_refs'] if byid[x]['role']=='user']
                if not refs:continue
                rid=refs[-1];quote=byid[rid]['text'].split('"')[0].split('\n')[0][:180]
                if not quote:continue
                line=f'CONSTRAINT: {value} | {labels[rid]} "{quote}"';field='constraints'
            else:
                refs=[x for x in s['evidence_refs'] if byid[x]['role']=='user']
                if not refs:continue
                rid=refs[-1];quote=byid[rid]['text'].split('"')[0].split('\n')[0][:180]
                if not quote:continue
                epistemic=s['epistemic'] if s['epistemic']!='explicit' or labels[rid]=='NOW' else 'report'
                subject='user' if s['subject']=='current user' else s['subject']
                line=f'CLAIM: {subject} | {kind} | {value} | {epistemic} | turn | active | {labels[rid]} "{quote}"';field='claims'
            lines.append(line);covered.append(field)
        if not lines:continue
        target='\n'.join(lines);env=S.parse(target,obs,model_id='existing-A-silver-target-no-model')
        state=env.require(obs);notes,render_receipt=S.render_a2(state,env.receipt,obs.all_refs)
        consumed=S.consumption_check(state,notes)
        env.consume('render_a2',covered)
        row=dict(fit_id='native-probe-'+c['case_id'],task_id=c['case_id'],family_id=c['family_id'],
                 group_id=c['family_id'],task_type='semantic',split='fit',messages=S.messages(obs,''),
                 chosen=target,rejected=[],pair_mask=False,reference_evidence_ids=[],
                 quality_review_id=c['review']['review_id'],
                 train_only_authorization='INTERFACE_PROBE_ONLY; sparse coverage requires B task/loss contract before training',
                 origin=dict(owner_id=c['family_id'],source=c['source'],probe_only=True))
        probes.append(row)
        receipts.append(dict(case_id=c['case_id'],family_id=c['family_id'],observation_sha256=obs.sha(),
            input_sha256=hashlib.sha256(json.dumps(row['messages'],sort_keys=True).encode()).hexdigest(),
            target_sha256=hashlib.sha256(target.encode()).hexdigest(),parser_status=state['parser_status'],
            issues=env.receipt['issues'],dropped=env.receipt['dropped'],consumed_fields=covered,
            unrepresentable=unrepresentable,consumption=consumed,rendered_notes_sha256=hashlib.sha256(notes.encode()).hexdigest()))
    for name,rows in [('native_probe.private.jsonl',probes),('consumer_receipts.private.jsonl',receipts)]:
        (a.out/name).write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
    summary=dict(status='A_EXECUTED_B_NATIVE_PARSER_AND_RENDERER_NOT_B_INDEPENDENT_ACCEPTANCE',
        probes=len(probes),families=len({r['family_id'] for r in probes}),
        parser_status=dict(Counter(r['parser_status'] for r in receipts)),
        dropped_lines=sum(len(r['dropped']) for r in receipts),
        consumed_field_counts=dict(Counter(f for r in receipts for f in r['consumed_fields'])),
        omitted_native_unrepresentable_fields=sum(len(r['unrepresentable']) for r in receipts),
        a2_render_reached=len(receipts),presence_not_semantic_correctness=True,
        source_cases_sha256=sha(a.cases),b_assessment_sha256=sha(S.__file__),b_state_sha256=sha(ST.__file__),
        b_independent_semantic_acceptance='PENDING',sparse_native_training_admitted=0,model_calls=0)
    (a.out/'SUMMARY.json').write_text(json.dumps(summary,indent=2)+'\n')
    (a.out/'AUDIENCE.json').write_text(json.dumps(dict(audience='B_training_interface_probe',
        files={p.name:sha(p) for p in a.out.iterdir() if p.is_file()},no_dev_gold=True,training_use=False),indent=2)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
