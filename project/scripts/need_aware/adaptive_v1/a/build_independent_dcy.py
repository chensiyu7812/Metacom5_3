#!/usr/bin/env python3
"""Join separately locked D/C and Y onto frozen evidence/plans; no label derivation."""
import argparse,json
from pathlib import Path
from collections import Counter
from copy import deepcopy
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,file_sha,digest
from metacom_pm.need_aware.adaptive_v1_data.role_closure import package,SCOPE

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();o=a.root
 cs=readl(o/'dcy_evidence_plans_frozen.private.jsonl');dc=readl(o/'dcy_dc_locked.private.jsonl');ys=readl(o/'dcy_y_locked.private.jsonl')
 lock=json.loads((o/'DC_REVIEW_LOCK.json').read_text());yl=json.loads((o/'Y_REVIEW_LOCK.json').read_text())
 assert file_sha(o/'dcy_evidence_plans_frozen.private.jsonl')==lock['evidence_plan_sha256']==yl['evidence_plan_sha256']
 assert file_sha(o/'dcy_dc_locked.private.jsonl')==lock['DC_sha256'] and file_sha(o/'dcy_y_locked.private.jsonl')==yl['Y_sha256']
 assert not lock['Y_read'] and not yl['DC_loaded']
 yidx={(y['case_id'],y['aid']):y for y in ys};out=[]
 for c in cs:
  ds=[d for d in dc if d['case_id']==c['case_id']];changed=c['case_id'].endswith('-changed');rid=c['case_id'].removeprefix('DCY-').split('-')[0]
  # These are evidence interpretations for the host's state notes, not Y-derived conditions.
  source_values={('RC040','budget'):('Company reports EUR100 monthly reminder budget.' if changed else 'Company reports no budget for paid low-stock reminder software.'),
   ('RC068','budget'):('User reports money set aside for another paid psychologist session.' if changed else 'User reports being unable to afford more paid psychologist sessions.'),
   ('RC072','car'):('User reports daily car access and caregiving cover this week.' if changed else 'User reports shared-car outings limited to once or twice weekly.'),
   ('RC017','time'):('The controlled current plan may finish by23:00.' if changed else 'The current plan must finish by22:00.'),
   ('RC051','wish'):('User now wants to ask about resuming the romantic relationship.' if changed else 'User does not want to resume the romantic relationship.'),
   ('RC059','fish'):('User now wants a fish main course.' if changed else 'User dislikes fish.'),
   ('RC065','brief'):('User now requests a long all-topic guide for the next reply.' if changed else 'User wants less information focused on trains and private-room lodging.'),
   ('RX011','time'):('User confirms volunteering commitment and available time.' if changed else 'Whether the user has time to volunteer is unknown.')}
  props=[]
  for p0 in c['propositions']:
   text=source_values.get((rid,p0['pid']),p0['condition']);status=p0['epistemic']
   if changed and p0['pid']==c.get('changed_pid'):status='explicit'
   if status=='unknown' and (rid,p0['pid']) not in source_values:text='Unknown whether: '+text
   if p0['pid']=='text':status='inferred'
   props.append(dict(pid=p0['pid'],attribute='constraint' if p0['pid'] in ('budget','time','workout','car','length') else 'goal' if p0['pid']=='goal' else 'self_report',
    value=text,text=text,subject_ref='current user',event_ref=c['case_id'],scope=SCOPE,status=status,evidence=p0['source_refs'],annotation_status='annotated',
    condition_content=p0['condition'],condition_scope=p0['scope']))
  actions=[]
  for plan in c['candidates']:
   y=yidx[(c['case_id'],plan['aid'])];rel=[d for d in ds if d['aid']==plan['aid']]
   prs=[dict(pid=d['pid'],condition=d['condition'],source_refs=d['source_refs'],scope=d['scope'],satisfaction=d['C'],
       satisfaction_source='independent_review',review_sha256=lock['DC_sha256']) for d in rel if d['D'] in ('needs','limits')]
   actions.append(dict(aid=plan['aid'],actor=plan['actor'],content=plan['content'],prerequisites=prs,violated_pids=[],
    y=1 if y['Y']=='yes' else 0 if y['Y']=='no' else 'unknown',runtime_y=y['Y'],y_source='independent_review',
    unknown_type='independently_reviewed_conditional' if y['Y']=='conditional' else None,
    reason=y['reason'],y_review_sha256=yl['Y_sha256'],annotation_status='annotated'))
  deps=[dict(pid=d['pid'],aid=d['aid'],relation=d['D'],evidence=d['source_refs'],scope=d['scope'],reason=d['reason'],
     annotation_status='annotated',independent_C=d['C']) for d in ds]
  out.append(dict(protocol='nac-independent-dcy-v1',case_id=c['case_id'],family_id=c['family_id'],split='fit',
   situation=c['situation'],variant_kind=c['variant_kind'],origin_identity=c['origin_identity'],evidence=c['evidence'],
   propositions=props,actions=actions,dependencies=deps,source=c['source'],candidate_pool_exhaustive=False,
   unlabeled_is_irrelevant=False,review=dict(D_C_sha256=lock['DC_sha256'],Y_sha256=yl['Y_sha256'],independent_humans=0,
   independence='separate passes and files by same AI; not independent annotators'),supervision={}))
 report=package(a.out,out,[],[],out)
 stats=dict(cases=len(out),families=len({c['family_id'] for c in out}),plans=len(ys),dependencies=len(dc),
  Y=dict(Counter(y['Y'] for y in ys)),D=dict(Counter(d['D'] for d in dc)),C=dict(Counter(d['C'] for d in dc)),
  cross_DCY=dict(Counter(d['D']+'/'+d['C']+'/'+yidx[(d['case_id'],d['aid'])]['Y'] for d in dc)),
  input_hashes={p.name:file_sha(p) for p in [o/'dcy_evidence_plans_frozen.private.jsonl',o/'dcy_dc_locked.private.jsonl',o/'dcy_y_locked.private.jsonl']},
  independent_humans=0,scope='AI-silver development;8natural+12controlled,8family clusters; not confirmatory')
 put(o/'DCY_SUMMARY.json',stats);print(json.dumps(stats,indent=2))
if __name__=='__main__':main()
