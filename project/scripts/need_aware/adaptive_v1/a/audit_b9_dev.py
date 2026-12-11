#!/usr/bin/env python3
"""Audit B9 diagnostic identities and paired inputs, without reading model outputs."""
import argparse,json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,verify,file_sha,put


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--naa',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 old=a.naa/'20261211/nac_integration_learning_a';b=a.naa/'20261207/nac_v1/b/v12int';dev=old/'dev_interface_r3';verify(dev);verify(old/'for_b_mixed_final_v2')
 gold=readl(dev/'gold.private.jsonl');families={g['family_id'] for g in gold};split=json.loads((b/'learn_plans_r1/spec_cap/SPLIT.private.json').read_text());held=set(split['heldout_families']);fitids=set(split['fit_row_ids'])
 # Only identities are inspected from the compiled reference; no target text used for new supervision.
 br=readl(b/'role_tasks_v02r2_r1/role_tasks.private.jsonl');bfit={r['family_id'] for r in br if r['row_id'] in fitids}
 active={r['family_id'] for r in readl(old/'for_b_mixed_final_v2/fit.private.jsonl')}
 raw={r['case_id']:r for r in readl(dev/'x2_predicted_state_inputs.private.jsonl')};oracle={r['case_id']:r for r in readl(dev/'x2_gold_state_inputs.private.jsonl')};assert raw.keys()==oracle.keys()
 illegal={'gold_state','supervision','rationale','label','y','reason','target','chosen','rejected'}
 def keys(x):
  if isinstance(x,dict):return set(x)|set().union(*(keys(v) for v in x.values()))
  if isinstance(x,list):return set().union(*(keys(v) for v in x)) if x else set()
  return set()
 for cid,r in raw.items():
  assert r['evidence']==oracle[cid]['evidence'] and r['candidate_plans']==oracle[cid]['candidate_plans']
  assert not keys(r)&illegal
 result=dict(status='PASS' if not families&(bfit|held|active) else 'OVERLAP_REQUIRES_RESTRICTION',a_dev_families=len(families),b_fit_families=len(bfit),b_heldout_families=len(held),overlap_dev_bfit=len(families&bfit),overlap_dev_bheldout=len(families&held),overlap_dev_Acanonical=len(families&active),old_A_fit_overlapping_new_B_heldout=len(active&held),x1_inputs=len(readl(dev/'x1_inputs.private.jsonl')),x2_cases=len(raw),same_evidence_and_candidates=True,predicted_inputs_no_privileged_fields=True,protected_for_future_fit='new B heldout27; retain old seals but exclude families from new role/mixed selections',evaluation_translation=dict(acceptable='yes',unacceptable='no',unknown='not automatically conditional; conditional is a separate helpfulness judgment, mask unless reviewed'),format_only=['B expect/roundtrip generated from lossy compiler maps; no independent semantic credit for modified inferred epistemic, forced addition, derived C or clipped values'],semantic_evaluation=['A-only evidence-supported state/subject/time/scope review','relation meaning and guarded state outcome separately','D, C and Y separate; unknown and conditional distinct','help, facts, constraints, plan execution and risk via unchanged blind review protocol'],population='old8 diagnostic families, natural/controlled separate, not confirmatory',model_outputs_available=False,model_calls=0,input_sha256={str(p):file_sha(p) for p in [dev/'manifest.json',b/'learn_plans_r1/spec_cap/SPLIT.private.json',old/'for_b_mixed_final_v2/manifest.json']})
 a.out.mkdir(exist_ok=False);put(a.out/'B9_DEV_AUDIT.json',result);put(a.out/'new_protected_families.private.json',sorted(held));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
