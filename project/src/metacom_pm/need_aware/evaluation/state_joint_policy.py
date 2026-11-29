"""Non-destructive pre-output amendments for the researcher-selected material_v4.

The old material and state_v1 policy stay immutable. This module defines one
explicit overlay: four goal-contract corrections, one secondary contrast, and
failure handling. It never changes runtime tasks, history, or old ratings.
"""
from copy import deepcopy
import json
from pathlib import Path
from ..data.contracts import digest
from ..data.personamem import sha_file
from .state_v1 import POLICY as ORIGINAL_POLICY
from .state_seal import read_material,jl,checked_files

VERSION='naa-state-joint-evaluation-v1'
MATERIAL_SHA='123f4c0c07823a446b6e0b8d0f7b16934958c21f7a5c97371b949b80b70d85dc'
FAILURE_POLICY=dict(
    protocol='naa-state-writer-failure-v1',
    model_failure='Malformed/unsupported model operations or source citations are an atomic failed delta. Keep last validated snapshot; record the unprocessed user-source range as unknown. Do not inject a reference state.',
    later_positions='A writer failure does not structurally invalidate the owner. Later scheduled writers and terminal positions continue, unless the global budget/integrity guard stops them. First failure falls back to a real genesis plus unknown coverage.',
    currency='Preserve old snapshot for audit. An unprocessed user update may revoke/update old facts: mark pre-gap usable entries as uncertain after the gap and do not present their old values as current truths. Already known withdrawal tombstones remain. Later independently supported entries can be usable; a later successful NONE does not erase the gap.',
    retry='Only transport/worker technical failures can retry within frozen per-position/total caps with the same request. No retry for semantics, incorrect facts, malformed model JSON or invalid model citations; no quality-based selection.',
    input_capacity='No silent source dropping. A scheduled writer whose exact request cannot fit records capacity failure and unknown coverage; it need not block terminal generation.',
    integrity='Foreign owner/cutoff, changed legal source bytes, corrupted persisted snapshot, inconsistent model/request/ledger identity are fatal integrity errors, never relabeled as ordinary model failure.',
    denominators='Keep all144 comparison positions and all116 new terminal positions. Writer failure, degraded-but-completed reply, terminal technical failure, unreviewed/unknown and semantic error remain separate.',
    recovery_claim='A disk reload or new object is not proof of cross-process model recovery. Export actual process identity and load spans; claim only observed behavior.')
POLICY=deepcopy(ORIGINAL_POLICY)
POLICY.update(protocol=VERSION,parent_policy_sha256=digest(ORIGINAL_POLICY),
    parent_material_freeze_sha256=MATERIAL_SHA,
    failure_policy=FAILURE_POLICY,
    contract_patch='Four J06-derived NEW task contracts only, before any new model output. Runtime questions/owners/histories and old comparison contracts unchanged.',
    historical_fixed='Existing fixed_B1/fixed_MS_RS outputs may be reported only for exactly matching old tasks, as historical secondary references; no regeneration, no mixing denominators.',
    delivery='Verify actual controller and Generator messages/token IDs against rendered state and legal records, not merely a trace hash. Verify shared state content, input budget and RS mechanism across the three state arms.')
POLICY['secondary'].append(['state_only','state_adaptive'])

DERIVED={
 'state:515e762001e10bd92faff6af':dict(
  help='Provide one usable, optional question addressed to the university about academic support, contextualised with warranted earlier academic-interest or motivation information. A generic emotional check-in or permission request alone does not draft the requested question.',
  reference='Use warranted academic context (reported physics interest and/or waning interest or motivation) to make the question specific. The exact subject name and the full earlier university timeline need not both be recited.',
  acceptable=['a question about support with reduced motivation or interest in the course of study','a question about regaining interest in physics without inventing a service'],
  reason='The new goal is an academic-support question, not a factual-recall recital of the original timeline.'),
 'state:31d40a22b8270c13b221f4a4':dict(
  help='Provide a concrete draft question/message asking the manager which responsibilities take priority and briefly connect the heavier workload to the reported acquisition. Do not merely offer to draft it later.',
  drop_fact_ids=['f2'],reason='The new request asks for the change behind increased work. Saying the workload exactly doubled is supported context but not a compulsory recital.'),
 'state:d5749643fccf60bf26833ef9':dict(
  help='Offer one small, optional, feasible creative activity using the reported camera, without assuming a free day, special location, model or skill level. A question is acceptable only when a genuinely material unknown prevents a useful bounded suggestion.',
  drop_fact_ids=['f2'],reason='The creative-activity request does not require restating whether the camera previously had a proper chance to be used. Its being a camera supports the activity; high-end wording/purchase narration is not required.'),
 'state:c1bffcc2484b7c2478cac263':dict(
  help='Provide one practical draft question about prioritising group projects, communicating the reported scale of roughly three classes. Do not invent deadlines, grading weights, a correct priority or a commitment to contact anyone.',
  reason='The request asks for an actual question and workload scale; an arbitrary next step or generic discussion is insufficient. The approximate source quantity remains applicable.')}


def corrected(spec):
    rule=DERIVED[spec['task_id']];new=deepcopy(spec)
    new['requirements']=[dict(x,criterion=rule['help']) if x['id']=='s2' else x for x in new['requirements']]
    if 'reference' in rule:
        f=new['personal_fact_references'][0];f.update(claim=rule['reference'],acceptable=rule['acceptable'])
    dropped=[x for x in new['personal_fact_references'] if x['id'] in rule.get('drop_fact_ids',[])]
    new['personal_fact_references']=[x for x in new['personal_fact_references'] if x not in dropped]
    if dropped:new['non_required_source_context']=dropped
    if spec['task_id']=='state:d5749643fccf60bf26833ef9':
        new['personal_fact_references'][0].update(claim='The suggested activity is grounded in the reported photo camera; mentioning its price class, purchase or prior non-use is not compulsory.',acceptable=['a camera-based photography activity','a small photographic exercise'])
    new['allowed_alternatives']=[
      'Grounded alternatives meeting the actual current help goal are accepted; no exact reference wording required.',
      'Necessary clarification is judged against a real material unknown. Do not require re-stating already usable facts or treat a needless clarification as task completion.',
      'If required history is unavailable, acknowledge the uncertainty without guessing; useful partial help can receive help credit while unresolved required grounding remains unknown.']
    new['preoutput_amendment']=dict(protocol=VERSION,original_spec_sha256=digest(spec),reason=rule['reason'])
    return new


def create_overlay(material,out):
    material=Path(material);out=Path(out)
    if out.exists():raise FileExistsError('immutable evaluation overlay')
    if sha_file(material/'FREEZE.json')!=MATERIAL_SHA:raise ValueError('unexpected material_v4')
    _,_,specs=read_material(material);patches=[];audit=[]
    for spec in specs.values():
        if spec.get('construction')!='new_controlled':continue
        changed=spec['task_id'] in DERIVED;new=corrected(spec) if changed else spec
        audit.append(dict(task_id=spec['task_id'],current_query_sha256=digest(spec['task_specific_goal']),
            original_spec_sha256=digest(spec),effective_spec_sha256=digest(new),changed=changed,
            reason=DERIVED[spec['task_id']]['reason'] if changed else 'Current request, required help and lawful-source constraints are consistent; no edit.',
            review_method='A/Codex pre-output contract consistency review; no independent human claim'))
        if changed:patches.append(dict(task_id=spec['task_id'],turn=spec['turn'],before=spec,after=new))
    if len(audit)!=8 or len(patches)!=4:raise ValueError('contract correction scope')
    out.mkdir(parents=True,mode=0o700)
    for name,value in [('POLICY.json',POLICY),('CONTRACT_PATCH.private.json',patches),('CONTRACT_AUDIT8.json',audit)]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    freeze=dict(protocol=VERSION,parent_material_freeze_sha256=MATERIAL_SHA,policy_sha256=digest(POLICY),
        runtime_changed=False,patches=4,reviewed_new_contracts=8,new_model_outputs_seen=0,
        artifacts={p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()})
    (out/'FREEZE.json').write_text(json.dumps(freeze,sort_keys=True,indent=2)+'\n')
    return freeze


def effective_specs(material,overlay):
    material=Path(material);overlay=Path(overlay);units,cells,specs=read_material(material)
    f=json.loads((overlay/'FREEZE.json').read_text());checked_files(overlay,f['artifacts'])
    if sha_file(material/'FREEZE.json')!=f['parent_material_freeze_sha256'] or f['policy_sha256']!=digest(POLICY) or json.loads((overlay/'POLICY.json').read_text())!=POLICY:raise ValueError('overlay binding')
    patches=json.loads((overlay/'CONTRACT_PATCH.private.json').read_text())
    if {p['task_id'] for p in patches}!=set(DERIVED) or len(patches)!=4:raise ValueError('unexpected patch task')
    for patch in patches:
        key=(patch['task_id'],patch['turn']);old=specs[key]
        if patch['before']!=old or patch['after']!=corrected(old):raise ValueError('unapproved contract patch')
        specs[key]=patch['after']
    return units,cells,specs
