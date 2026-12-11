#!/usr/bin/env python3
"""Compare B parser/consumer results to A source objects, not B's generated expect."""
import argparse,json,sys,subprocess
from pathlib import Path
from collections import Counter

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--b-tree',type=Path,required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--compiled',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 # Use B's untouched pinned implementation only. File serialization stays local.
 sys.path.insert(0,str(a.b_tree/'project/src'));sys.path.insert(0,str(a.b_tree/'project/scripts/need_aware/adaptive_v1/b'))
 import compile_role_tasks as CR
 from metacom_pm.need_aware.adaptive_v1 import assess3 as A3,policy as PO,role_tasks as RT
 import hashlib
 def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
 def read(p):return [json.loads(l) for l in open(p) if l.strip()]
 def ws(s):return ' '.join(s.split()).replace('|','/')
 source={r['fit_id']:r for r in read(a.source/'fit.private.jsonl')}
 concrete={r['case_id']:r for r in read(a.source/'concrete_fit.private.jsonl')}
 res,err=CR.compile_package(a.source);assert err is None
 live={r['row_id']:r for r in res['rows']};rows=read(a.compiled/'role_tasks.private.jsonl')
 rts={r['row_id']:r for r in read(a.compiled/'roundtrip.private.jsonl')}
 kind={'emotion':'feeling','self_report':'situation','history':'event','need_hypothesis':'need'}
 relmap={'same_meaning':'same_or_refine','explicit_correction':'correction','temporal_change':'temporal_change',
  'local_exception':'local_exception','coexistence':'coexist','withdrawal':'retract','unresolved':'unresolved','different_proposition':'unrelated'}
 records=[];good=[]
 for row in rows:
  assert row==json.loads(json.dumps(live[row['row_id']])),'compiled artifact differs from exact B source build'
  errors=[];scope='partial annotated fields only; event/time beyond text are not supervised'
  def check(test,why):
   if not test:errors.append(why)
  rt=rts[row['row_id']];check(rt['ok'],'B_roundtrip_failure')
  if row['task_key'].startswith('assess.'):
   src=source[row['source']['a_fit_id']];u=json.loads(src['messages'][-1]['content']);ch=json.loads(src['chosen']);ev=u['evidence'];last=ev[-1]['evidence_id'];obs=res['obs_of'][row['row_id']]
   check(row['situation_basis']=='A_supplied','situation_missing')
   if row['task_key']=='assess.state':
    parsed=A3.parse(row['target'],obs).state;claims=iter(parsed['claims'])
    for s in ch['states']:
     text=ws(s['proposition'])
     if s['kind']=='goal':check(parsed['fast']['goal']==text,'goal_changed');continue
     if s['kind']=='unknown':check(text in parsed['fast']['gaps'],'unknown_changed');continue
     if s['kind']=='constraint':check(text in parsed['fast']['constraints'],'constraint_changed');continue
     got=next(claims,None);check(got is not None,'claim_missing')
     if not got:continue
     expected_assertion='inferred' if s['epistemic']=='inferred' else 'unknown' if s['epistemic']=='unknown' else 'explicit' if last in s['evidence_refs'] else 'report'
     expected_subject='user' if s['subject']=='current user' else s['subject']
     check(got['subject']==expected_subject,'subject_changed');check(got['value']==text,'value_changed_or_clipped')
     check(got['assertion_kind']==expected_assertion,'epistemic_changed');check(got['kind']==kind.get(s['kind'],s['kind']),'kind_changed');check(got['scope']=='session','scope_changed')
     refs=s['evidence_refs'];check(len(refs)==1,'citation_not_uniquely_reviewed')
     if refs==[last]:check(any(r.get('kind')=='current_request' for r in got['relations']),'current_citation_changed')
     else:check(got['source_ids']==[src['origin']['case_id']+':'+refs[0]],'historical_citation_changed')
   elif row['task_key']=='assess.feedback':
    fbs=A3.parse(row['target'],obs).receipt['feedback'];closed=ch.get('kind')
    scope='closed kind and target binding' if closed else 'target binding only; open interpretation has no closed-kind gold'
    if not closed and row['source'].get('runtime_kind'):
     check(False,'unreviewed_closed_feedback_mapping')
    check(len(fbs)==len(ch['target_refs']),'feedback_count_changed')
    for got,ref in zip(fbs,ch['target_refs']):
     check(got['target'].get('unit_id')==src['origin']['case_id']+':'+ref,'feedback_target_changed')
     if closed:check(got['kind']==closed,'feedback_kind_changed')
   else:
    label=relmap[ch['label']];q=u['query'];check(row['claims']['old'][0]['value']==ws(q['old_proposition']),'old_proposition_changed');check(row['claims']['new'][0]['value']==ws(q['new_proposition']),'new_proposition_changed')
    check(all(x['subject']=='user' for x in row['claims']['old']+row['claims']['new']),'relation_subject_changed')
    log=rt['consumer']['log'];check(len(log)==1 and log[0]['op']==label,'relation_consumer_changed_meaning')
    scope='reviewed relation meaning and revision operation; event/time identities remain in source sidecar'
  else:
   c=concrete[row['source']['case_id']]
   # Independently check each original edge and Y. B expect can omit edges;
   # absence here is a semantic failure even when its own round-trip says OK.
   parsed,choice,parse_receipt=PO.parse(row['target'],row['notes_labels'],row['candidates'])
   for j,act in enumerate(c['actions'],1):
    ex=parsed[f'P{j}'];check(ex['fits']==act['runtime_y'],'independent_Y_changed')
    check(row['expect']['plans'][f'P{j}']['fits'] is not None,'independent_Y_masked')
    carried={row['notes_labels'][d['ref']]:d for d in ex['needs'] if d['ref'] in row['notes_labels']}
    for d in [d for d in c['dependencies'] if d['aid']==act['aid']]:
     got=carried.get(d['pid']);check(got is not None,'independent_D_edge_dropped')
     if got:
      check(got['relation']==d['relation'],'independent_D_changed')
      if d['relation'] in ('needs','limits'):check(got['status']==d['independent_C'],'independent_C_missing_or_changed')
   scope='independent D/C/Y source preservation; policy consumer gating checked separately'
  rec=dict(row_id=row['row_id'],task=row['task_key'],source_case_id=row['source']['case_id'],
    status='PASS_PARTIAL_FIELDS' if not errors else 'WITHHOLD',errors=sorted(set(errors)),scope=scope)
  records.append(rec)
  if not errors:good.append(row)
 a.out.mkdir(exist_ok=False)
 for name,data in [('meaning.private.jsonl',records),('admitted_role_tasks.private.jsonl',good)]:
  p=a.out/name;p.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in data));p.chmod(0o600)
 result=dict(status='PARTIAL_SEMANTIC_FIELD_AUDIT',rows=len(rows),admitted=len(good),withheld=len(rows)-len(good),
  tasks=dict(Counter(r['task_key'] for r in good)),failures=dict(Counter(e for r in records for e in r['errors'])),
  scope_counts=dict(Counter(r['scope'] for r in records)),B_commit=subprocess.check_output(['git','-C',str(a.b_tree),'rev-parse','HEAD'],text=True).strip(),
  contract_digest=RT.contract_digest(),source_manifest_sha256=sha(a.source/'manifest.json'),compiled_rows_sha256=sha(a.compiled/'role_tasks.private.jsonl'),
  admitted_file_sha256=sha(a.out/'admitted_role_tasks.private.jsonl'),independent_humans=0,
  independent_B_acceptance='PENDING; A running B code is not a B reviewer',model_calls=0,
  not_claimed=['model capability','full event/time loss supervision','independent human labels','online end-to-end effectiveness'])
 (a.out/'MEANING_RECEIPT.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
