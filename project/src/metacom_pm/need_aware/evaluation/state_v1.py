"""Prospective state experiment policy; historical system_v2 is unchanged."""
from collections import Counter
import math
from ..data.contracts import digest, text_hash
from .system_v2 import DIMENSIONS, validate_rating, paired, quantiles

ARMS=('original_adaptive','state_only','state_fixed','state_adaptive')
POLICY=dict(protocol='naa-state-evaluation-v1',arms=list(ARMS),
    main_units=24,regression_episodes=4,regression_turns=3,
    reuse='Original adaptive: reuse 16 unchanged main queries and 12 old regression turns from joint2; run only 8 new controlled queries. 144 comparison positions, 116 new replies. Never rerun the old408.',
    primary=[['original_adaptive','state_adaptive'],['state_fixed','state_adaptive']],
    secondary=[['original_adaptive','state_only'],['state_only','state_fixed']],
    primary_population='24 preselected development units; original/constructed and owner/family separate',
    regression_population='4 previously exposed P4 cases, never independent generalization',
    semantic_rule='same 7 dimensions and item pass/fail/unknown/not_applicable semantics as frozen system_v2; no trace-to-quality conversion',
    dimensions=list(DIMENSIONS),missing='all planned positions retained; technical missing distinct from wrong/unknown; no unreviewed success',
    necessity='same-task counterfactual and reviewed sufficiency, not category/action oracle',
    state_fidelity='model-generated entries individually source-reviewed; source hash validity is not semantic entailment',
    state_cost='initial history construction + every update + I/O/reload + selector + retrieval + reply; cold total and observed amortization only',
    inference='owner/history-family cluster bootstrap 2000 seed 20261129; complete paired tasks, resolved subset and unknown bounds',
    multiplicity='two ordered primary contrasts; second interpreted confirmatorily only if first is supported; all estimates always reported',
    meaningful_difference_pp=5,quality_noninferiority_pp=-5,candidate_latency_reduction=.10,
    qualification='24 units have inadequate power for a 5pp equivalence/superiority claim; developmental effect and failure patterns only',
    human_review='preselected 12 main pairs, 24 replies, state_adaptive vs original_adaptive; real independent reviewers pending, identity recorded privately',
    no_training=True,no_formal_answers=True,gpu_authorized=False)


def route_contract(arm, action):
    if arm not in ARMS or action not in ('STOP','MS','RS','MS_RS'):raise ValueError('unknown arm/action')
    memory=action in ('MS','MS_RS')
    if arm=='state_only':memory=False
    if arm=='state_fixed':memory=True
    return dict(memory=memory,support=action in ('RS','MS_RS'),state_visible=arm!='original_adaptive',
                memory_intervention=arm in ('state_only','state_fixed'))


def evaluate_response(cell, result, spec, rating=None):
    if result['result_kind']!='model':raise ValueError('CPU plumbing is not a real response')
    if any(result[k]!=cell[k] for k in ('cell_id','task_id','arm','turn')):raise ValueError('response identity')
    if result['status'] not in ('completed','failed','timeout','not_executed'):raise ValueError('response status')
    r=dict(cell,status=result['status'],semantic_success='unknown',reviewed=False)
    if result['status']=='completed':
        if not result.get('request_sha256') or not isinstance(result.get('output'),str):raise ValueError('unbound completed output')
        if rating:
            items=[kind+':'+x['id'] for kind in ('personal_fact_references','requirements','prohibitions') for x in spec.get(kind,[])]
            r.update(semantic_success=validate_rating(rating,result['output'],items),reviewed=True,dimensions=rating['dimensions'])
    elif rating:raise ValueError('cannot judge missing reply')
    for key in ('end_to_end_s','first_visible_s','input_tokens','output_tokens'):
        value=result.get(key)
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<0):raise ValueError('invalid cost value')
        r[key]=value
    r['truncated']=result.get('truncated')
    return r


def evaluate_state_entry(entry, review=None):
    """An exact source span is still not automatic semantic correctness."""
    if review is None:return dict(entry_sha256=digest(entry),semantic_fidelity='unknown',reviewed=False)
    if review['entry_sha256']!=digest(entry) or not review.get('reviewer_id'):
        raise ValueError('state review identity')
    fields=('subject','claim_support','scope','validity','withdrawal_update')
    if set(review['fields'])!=set(fields):raise ValueError('state fidelity dimensions')
    for value in review['fields'].values():
        if value['status'] not in ('pass','fail','unknown','not_applicable'):raise ValueError('state review status')
        if value['status']!='unknown' and not value.get('evidence'):raise ValueError('state review evidence')
    statuses=[v['status'] for v in review['fields'].values()]
    return dict(entry_sha256=digest(entry),semantic_fidelity='fail' if 'fail' in statuses else 'unknown' if 'unknown' in statuses else 'pass',reviewed=True)


def evaluate_source_target(target, review=None):
    if review is None:return dict(target_id=target['target_id'],status='unknown',reviewed=False)
    if review['target_sha256']!=digest(target) or not review.get('reviewer_id') or review.get('method') not in ('human','ai_assisted_single_review'):
        raise ValueError('source-target review identity')
    if set(review['fields'])!={'applicable_information_retention','excluded_material_handling','subject_and_validity'}:
        raise ValueError('source-target dimensions')
    values=[]
    for field in review['fields'].values():
        value=field['status'];values.append(value)
        if value not in ('pass','fail','unknown','not_applicable') or (value!='unknown' and not field.get('evidence')):raise ValueError('source-target evidence')
    return dict(target_id=target['target_id'],reviewed=True,status='fail' if 'fail' in values else 'unknown' if 'unknown' in values else 'pass')


def planned_human_pairs(cells):
    """Selection fixed without reading outputs; 4 original PM, 4 J06, 4 new controlled."""
    groups={}
    for c in cells:
        if c['source']=='state_main':groups[c['task_id']]=c
    result=[]
    for kind in ('original_PM','existing_constructed_J06','new_controlled'):
        pool=sorted((c for c in groups.values() if c['construction']==kind),key=lambda c:digest(['human-state-v1',c['task_id']]))
        for c in pool[:4]:
            result.append(dict(task_id=c['task_id'],pair_id=digest(['state-human',c['task_id']]),
                               arms=['original_adaptive','state_adaptive'],reviewer_assignments=[],status='waiting_for_actual_sealed_replies'))
    if len(result)!=12:raise ValueError('insufficient preselected human population')
    return result
