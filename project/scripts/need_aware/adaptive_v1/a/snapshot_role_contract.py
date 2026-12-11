#!/usr/bin/env python3
"""Record the actual pinned B interface; A cannot freeze a joint contract or sign B acceptance."""
import argparse,json,sys,hashlib,subprocess
from pathlib import Path


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--b-root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 sys.path.insert(0,str(a.b_root/'project/src'))
 from metacom_pm.need_aware.adaptive_v1 import assessment as S
 from metacom_pm.need_aware.adaptive_v1 import state as ST
 from metacom_pm.need_aware.adaptive_v1 import revision as R
 files=['assessment.py','state.py','agent.py','dependency.py','generator_train.py','revision.py','render.py','feedback.py']
 roles=[]
 for cap,role,output,consumer,evaluation,gap in [
  ('T1','Assessment pre/post retrieval','GOAL, NEED with epistemic status, CLAIM, CONSTRAINT, AFFECT, UNKNOWN','assessment.parse → Envelope.require → render_a2 → agent final prompt','state attribution/evidence and uncertain-need retention','Sparse labels are auxiliary; full native output loss/missing-field behavior not contracted'),
  ('T2','Assessment','CLAIM subject/attribute/value/assertion/time/validity and evidence','state parser and revision state merge','subject/time/relation confusion, same-observation binding','JSON candidate-attribution tasks do not directly train native full extraction'),
  ('T3','Assessment/state update','state relation/validity short lines','state merge, revoked applicability','X1 relation label/scope and preservation','Native relation binding and sparse loss require B review'),
  ('T4','Assessment/evidence use','evidence roles constrain/contextualize/background/defer/none/unknown','host assessment.evidence_roles plus generator evidence prompt','MemCalib native atom labels separate from end-to-end evidence use','Native MemCalib A/B/C and PM MCQ labels are auxiliary, not automatic role equivalence'),
  ('T5','offline dependency model only at pinned B HEAD','dependency, prerequisite, satisfaction, acceptability kept distinct','dependency.py CPU diagnostic; no online plan executor acceptance','X2 per-plan acceptability and condition groups','No B online planning schema/prompt/consumer for these JSON objectives yet'),
  ('T6','Assessment feedback plus separate native preference learner','FEEDBACK / attribution JSON / native ratings','native FEEDBACK parsing; JSON auxiliary; ranking-only consumer pending','target-specific rejection vs family rejection, correction/scope','PRISM human score ≠ need/plan/fact gold; NLL must not replace ranking-only consumption'),
  ('T7','Generator','natural assistant response under selected prompt','agent generation / native turn-end reader','helpfulness, supported facts, constraints, plan execution, risk','Gpref defects retained; native feedback score prediction is not response execution training'),
  ('T8','Generator ordinary task preservation','native text-operation target plus prior qualified protect','native response NLL; original deterministic verifier','exact operation verifier; broader capability degradation still unmeasured','128 operations are three narrow operation families, not broad task coverage')]:
  roles.append(dict(capability=cap,online_role=role,legal_input='current request + legal recent prefix + allowed delivered evidence; no private thought/gold/future',output_schema=output,downstream_consumer=consumer,independent_evaluation=evaluation,unresolved_alignment=gap))
 out=dict(version='nac-role-task-contract-a-snapshot-v1',status='A_SNAPSHOT_B_INDEPENDENT_ACCEPTANCE_AND_JOINT_FREEZE_PENDING',b_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=a.b_root,text=True).strip(),b_assessment_version=S.ASSESSMENT_VERSION_A2,
  revision_interface=dict(version=R.REVISION_VERSION,relation_enum=list(R.RELATIONS),consumer='revision.revise(old_claims,new_claims,judgments) with guards G1-G7',judgment_schema=dict(new='host-supplied new claim index',old='host-supplied old claim_id',relation='enum',p='optional confidence'),actual_model_prompt=None,actual_model_prompt_status='No dedicated learned relation prompt or agent.revise call present at pinned HEAD; do not invent one',proposed_label_mapping=dict(same_meaning='same_or_refine',explicit_correction='correction',temporal_change='temporal_change',local_exception='local_exception',coexistence='coexist',withdrawal='retract',unresolved='unresolved',different_proposition='unrelated',addition=None),mapping_status='NOT_JOINTLY_FROZEN; addition needs finer semantic review, not a blanket alias; host source/order/subject guards still required'),
  prompt=dict(system=S.ASSESS_SYSTEM,rules=S.ASSESS_RULES,output_format=S.ASSESS_FORMAT,constructor='assessment.messages(obs, records_text); optional system_prompt must be hashed at use'),
  source_sha256={f:hashlib.sha256((a.b_root/'project/src/metacom_pm/need_aware/adaptive_v1'/f).read_bytes()).hexdigest() for f in files},
  roles=roles,field_statuses=dict(annotated='requested field receives loss',unlabeled='absent from request and target',not_applicable='absent from request and target',insufficient_evidence='explicit unknown receives categorical loss; binary mask 0',pending_review='absent from request and target',explicit_negative='explicit negative label; never inferred from absence'),
  identity='host assigns state_id/plan_id/observation_sha; reference IDs must appear with supplied objects; no unobservable target IDs',
  native_probe='66 real fit-source targets parse and render; A-executed plumbing, zero native full-target admissions; not independent semantic acceptance',
  missing_contract=['B version and sign-off','native sparse field loss and complete-target eligibility','A nine-label versus B eight-label relation mapping and dedicated prompt/consumer','online T5 consumer or explicit auxiliary-only status','ranking-only PRISM consumer without chosen-response NLL','capability T1-T8 sampling configuration instead of existing broad G-task buckets','96 PM native template relocation and long-context policy'],
  source_speaker_caveat='Pinned recent_units labels assistant history as you, earlier; provenance-sensitive cross-source identity needs B acceptance; probes do not certify that assumption',
  training_authorized=False,model_calls=0)
 a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
