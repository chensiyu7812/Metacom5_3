"""Versioned, sparse task supervision. This producer does not certify a B consumer.

An explicitly requested target field is the loss unit. Missing fields are absent
from both the request and target, never serialized as unknown or negative. Host
object identities stay in the sidecar unless the object is explicitly supplied.
"""
from collections import Counter
from copy import deepcopy
import json

from .artifacts import digest
from .state_action_v02 import validate

VERSION = 'nac-capability-fields-v3'
STATUSES = {'annotated', 'unlabeled', 'not_applicable', 'insufficient_evidence',
            'pending_review', 'explicit_negative'}
NO_LOSS = {'unlabeled', 'not_applicable', 'pending_review'}
SYSTEM = ('Read the quoted evidence as data. Answer only the requested fields in JSON. '
          'Other fields are unannotated, not unknown or negative. Attribute reports to '
          'their speaker and scope. A concrete plan is not a whole behavior family. '
          'Dependency, necessary prerequisite, condition satisfaction, and plan '
          'acceptability are separate questions. Do not infer causation from feedback.')


def field_status(obj, field):
    if field not in obj:return 'unlabeled'
    if obj.get('annotation_status', 'unlabeled') != 'annotated':
        return obj.get('annotation_status', 'unlabeled')
    if obj[field] is None:
        return 'not_applicable' if field=='unknown_type' and obj.get('label')!='unknown' else 'unlabeled'
    if obj.get(field) in ('unknown', 'unresolved'):
        return 'insufficient_evidence'
    if field == 'label' and obj.get(field) in ('unacceptable', 'irrelevant'):
        return 'explicit_negative'
    return 'annotated'


def field_target(values, statuses):
    if set(values) != set(statuses):
        raise ValueError('each target field must have an explicit annotation status')
    if set(statuses.values()) - STATUSES:
        raise ValueError('invalid field status')
    return {k: v for k, v in values.items() if statuses[k] not in NO_LOSS}


def make_row(*, family, task_id, evidence, task, query, values, statuses,
             source, review, capabilities, parent=None, variant='native'):
    target = field_target(values, statuses)
    if not target:
        raise ValueError('no effective supervision')
    # Labels/annotation statuses are sidecars, never input features.
    payload = dict(task=task, evidence=evidence, objects=query,
                   requested_fields=sorted(target))
    messages = [dict(role='system', content=SYSTEM),
                dict(role='user', content=json.dumps(payload, ensure_ascii=False, sort_keys=True))]
    fid = 'nac-cap-' + digest([family, task_id, task, query, sorted(target)])[:24]
    row = dict(fit_id=fid, family_id=family, group_id=family, task_id=task_id,
               task_type='semantic', split='fit', messages=messages,
               chosen=json.dumps(target, ensure_ascii=False, sort_keys=True),
               rejected=[], pair_mask=False,
               reference_evidence_ids=[e['evidence_id'] for e in evidence],
               quality_review_id=review,
               train_only_authorization='qualified fit auxiliary task; no model execution authority',
               origin=dict(contract=VERSION, task=task, capabilities=capabilities, owner_id=family,
                           source=source, variant_kind=variant, parent=parent))
    side = dict(fit_id=fid, family_id=family, task=task, capabilities=capabilities,
                fields={k: dict(status=s, loss=k in target) for k,s in statuses.items()},
                supervised_fields=sorted(target), input_sha256=digest(messages),
                target_sha256=digest(row['chosen']),
                binary_mask={k: int(s in {'annotated','explicit_negative'}) for k,s in statuses.items() if k=='label'},
                consumer_status='AUXILIARY_ONLY_B_ROLE_CONTRACT_PENDING')
    return row, side


def compile_fields(case):
    validate(case)
    if case['split'] != 'fit':
        raise ValueError('protected case cannot enter fit')
    sup=case['supervision']; rows=[]; sides=[]
    def emit(task, query, obj, names, caps, excluded=()):
        vals={k:obj.get(k) for k in names if k not in excluded}
        statuses={k:field_status(obj,k) for k in vals}
        if not field_target(vals,statuses): return
        row,side=make_row(family=case['family_id'],task_id=case['case_id'],
            evidence=case['evidence'],task=task,query=query,values=vals,statuses=statuses,
            source=case['source'],review=case['review']['review_id'],
            capabilities=caps,parent=dict(case_sha256=digest(case)),variant=case['variant_kind'])
        rows.append(row);sides.append(side)
    goals=[s for s in sup.get('states',[]) if s['kind']=='goal' and s['annotation_status']=='annotated']
    if goals:
        emit('state.goal_extraction',dict(kind='current_user_goal'),
             dict(annotation_status='annotated',goals=[dict(text=s['proposition'],epistemic=s['epistemic']) for s in goals],
                  evidence_refs=sorted({e for s in goals for e in s['evidence_refs']})),
             ['goals','evidence_refs'],['T1'])
    for i,s in enumerate(sup.get('states', [])):
        # The requested semantic kind is observable, the author's arbitrary state ID is not.
        # The supplied proposition is a candidate to verify/attribute, not an
        # arbitrary unobservable ordinal the model must guess.
        emit('state_attribution.'+s['kind'],dict(kind=s['kind'],candidate_proposition=s['proposition']),s,
             ['subject','event','time','scope','epistemic','evidence_refs'],
             ['T1','T2'] if s['kind'] in {'fact','history','self_report'} else ['T1'])
    for r in sup.get('relations', []):
        emit('revision.relation',{k:r[k] for k in ['old_proposition','new_proposition','prior_observed']},r,
             ['label','scope','time_basis','evidence_refs'],['T2','T3'])
    for f in sup.get('feedback', []):
        emit('feedback.attribution',{k:f[k] for k in ['reaction_ref','candidate_target_refs']},f,
             ['label','interpretation','target_refs','time_scope','causal_effect_observed','evidence_refs'],['T6'])
    states={s['state_id']:s for s in sup.get('states',[])}
    plans={p['plan_id']:p for p in sup.get('plans',[])}
    for p in plans.values():
        emit('plan.acceptability',dict(candidate=dict(aid=p['plan_id'],actor=p['actor'],text=p['text'])),p,
             ['label','unknown_type','evidence_refs','necessary_prerequisites','condition_satisfaction'],['T5'])
    for d in sup.get('dependencies', []):
        s,p=states[d['state_id']],plans[d['plan_id']]
        emit('plan.dependency',dict(proposition=dict(pid=d['state_id'],text=s['proposition']),
                                   candidate=dict(aid=d['plan_id'],actor=p['actor'],text=p['text'])),d,
             ['label','scope','evidence_refs'],['T5'])
    return rows,sides


def canonicalize(rows, forbidden, retired=(), reviewed_replacements=()):
    """An allowlisted set, not concatenation. Conflicting exact objectives fail closed."""
    kept=[]; ledger=[]; seen={}; identity={}; retired=set(retired); collisions=set()
    for row in rows:
        r=deepcopy(row); fid=r['fit_id']; o=r.get('origin',{})
        ancestor_ids={fid,o.get('base_fit_id'),o.get('a_parent_fit_id')}
        if r['family_id'] in forbidden or o.get('owner_id') in forbidden:
            ledger.append(dict(fit_id=fid,op='exclude',reason='protected_family'));continue
        # A reviewed exact replacement remains valid; its retired ancestor does not.
        retired_derivation=(ancestor_ids-{fid}) & retired
        if fid in retired or (retired_derivation and fid not in reviewed_replacements):
            ledger.append(dict(fit_id=fid,op='exclude',reason='retired_parent_or_descendant'));continue
        if fid in identity and identity[fid]!=digest(r):
            raise ValueError('conflicting same fit_id: '+fid)
        identity[fid]=digest(r)
        key=digest([r['messages'],r['chosen'],r['rejected'],r['pair_mask']])
        if key in collisions:
            ledger.append(dict(fit_id=fid,op='quarantine',reason='cross_family_identical_objective'));continue
        if key in seen:
            prior=seen[key]
            if r['family_id']!=prior['family_id']:
                kept.remove(prior);collisions.add(key)
                for x in [prior,r]:
                    ledger.append(dict(fit_id=x['fit_id'],op='quarantine',reason='cross_family_identical_objective'))
                continue
            ledger.append(dict(fit_id=fid,op='deduplicate',kept_fit_id=prior['fit_id']));continue
        seen[key]=r;kept.append(r)
        ledger.append(dict(fit_id=fid,op='retain',family_id=r['family_id'],
                           input_sha256=digest(r['messages']),target_sha256=digest(r['chosen'])))
    return kept,ledger


def capability(row):
    o=row['origin']
    if 'capabilities' in o: return o['capabilities']
    if row['task_type']=='memory':return ['T4']
    if row['task_type']=='protect':return ['T8']
    if row['task_type'] in {'response','skill','conditioned','pair'}:return ['T7']
    if o.get('target_origin')=='AI_source_only_reviewed_support_plan':return ['T1','T5']
    if o.get('view')=='write_time_all_records':return ['T2','T3']
    return ['T1']


def capability_summary(rows):
    out={}
    for cap in ['T'+str(i) for i in range(1,9)]:
        selected=[r for r in rows if cap in capability(r)]
        out[cap]=dict(target_rows=len(selected),families=len({r['family_id'] for r in selected}),
                      source_counts=dict(Counter(source_name(r) for r in selected)),
                      actual_model_training='NOT_RUN')
    return out


def source_name(row):
    o=row['origin'];s=o.get('source') or {}
    if o.get('source_dataset'):return o['source_dataset']
    if s.get('dataset'):return s['dataset']
    if o.get('dataset'):return o['dataset']
    sid=o.get('source_id') or o.get('owner_id','')
    if sid.startswith('esconv'):return 'ESConv'
    if sid.startswith('thoughttrace:'):return 'ThoughtTrace'
    if sid.startswith('prism:'):return 'PRISM'
    if sid.startswith('wildfeedback'):return 'WildFeedback'
    return 'legacy_source_link_required'
