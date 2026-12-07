"""Source-reviewed diagnostic interventions, never autonomous or fit inputs."""
from copy import deepcopy
import json

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import reject_hidden, resolve
from .norms import MOVES, validate_norm

ARMS = ('B_legal_evidence', 'C_verified_state', 'D_verified_plan', 'E_strong_G')
STATE = {'task_id', 'observation_sha', 'fast', 'slow_refs', 'claims', 'source_status',
         'parser_status', 'model_id', 'version'}
PLAN = {'task_id', 'level', 'memory_refs', 'skill_ids', 'needs', 'behavior_moves',
        'action_conditions', 'avoid', 'uncertain', 'route_features_sha',
        'decision_version', 'reason_codes', 'legal', 'fallback_reason', 'model_call_count'}
CLAIM = {'claim_id', 'subject', 'attribute', 'value', 'assertion_kind', 'source_ids',
         'report_order', 'event_time', 'scope', 'validity', 'relations'}


def _payloads(task, family, root, evidence_ids, state, plan):
    records = {r.source_id: r for r in resolve(task, family, root)}
    if not evidence_ids or len(set(evidence_ids)) != len(evidence_ids) or not set(evidence_ids) <= records.keys():
        raise ValueError('intervention evidence outside legal source scope')
    evidence = [dict(source_id=sid, owner_id=records[sid].owner_id, order=records[sid].order,
                     speaker=records[sid].speaker, text=records[sid].original_text,
                     text_sha256=records[sid].original_text_sha256) for sid in evidence_ids]
    allowed = set(evidence_ids) | {'current:'+task['task_id']}
    reject_hidden(state); reject_hidden(plan)
    if (set(state) != STATE or state['task_id'] != task['task_id'] or
        state['observation_sha'] != digest(task) or state['source_status'] != 'source_reviewed_intervention' or
        state['parser_status'] != 'authored_structured' or state['model_id'] is not None or
        state['version'] != 'nac-a-attribution-state-v1' or state['slow_refs'] != evidence_ids):
        raise ValueError('state must bind input and declare manual diagnostic origin')
    if set(state['fast']) != {'goal','situation','affect','need','readiness','constraints','gaps','unknowns'}:
        raise ValueError('invalid state fast fields')
    if not state['fast']['goal'] or not state['claims']:
        raise ValueError('empty source-reviewed state')
    unique(state['claims'], 'claim_id')
    for c in state['claims']:
        if (set(c) != CLAIM or not c['subject'] or not c['value'] or not c['source_ids'] or
            not set(c['source_ids']) <= allowed or c['assertion_kind'] not in {'explicit','report','inferred','unknown'} or
            c['validity'] not in {'active','historical','superseded','local_exception','unresolved','revoked'} or
            c['scope'] != 'this_diagnostic_request' or c['event_time'] is not None or c['relations'] != []):
            raise ValueError('unsupported or ungrounded intervention claim')
        orders = [task['cutoff'] if sid.startswith('current:') else records[sid].order for sid in c['source_ids']]
        if type(c['report_order']) is not int or c['report_order'] != max(orders):
            raise ValueError('claim report order differs from source coordinates')
    if (set(plan) != PLAN or plan['task_id'] != task['task_id'] or
        plan['memory_refs'] != evidence_ids or plan['skill_ids'] != task['allowed_scope']['skill_ids'] or
        plan['level'] != ('L1MK' if plan['skill_ids'] else 'L1M') or
        not plan['behavior_moves'] or not set(plan['behavior_moves']) <= MOVES or
        not plan['action_conditions'] or plan['legal'] is not True or
        type(plan['model_call_count']) is not int or plan['model_call_count'] != 0 or
        plan['fallback_reason'] is not None or plan['route_features_sha'] != digest(task) or
        plan['decision_version'] != 'nac-a-attribution-plan-v1' or
        plan['reason_codes'] != ['source_reviewed_intervention']):
        raise ValueError('plan identity/scope/manual origin mismatch')
    return evidence


def validate_attribution_binding(bundle, manifest, task, cases):
    case = unique(cases, 'task_id')[task['task_id']]
    if case['runtime_sha256'] != digest(task) or case['split'] != 'dev' or not case['diagnostic_only']:
        raise ValueError('attribution case does not bind diagnostic dev runtime')
    refs = case['payload_refs']
    if set(refs) != {'evidence', 'state', 'plan'} or set(case['arm_resources']) != set(ARMS):
        raise ValueError('missing attribution interventions')
    for label, ref in refs.items():
        if ref not in manifest['files'] or manifest['files'][ref]['sha256'] != case['payload_sha256'][label]:
            raise ValueError('intervention resource missing or changed')
    expected = dict(zip(ARMS, [[refs['evidence']], [refs['evidence'],refs['state']],
        [refs['evidence'],refs['state'],refs['plan']], [refs['evidence'],refs['state'],refs['plan']]]))
    if case['arm_resources'] != expected:
        raise ValueError('intervention arms are not cumulative; D/E must share payloads')
    payload = {k:json.loads((bundle/v).read_text()) for k,v in refs.items()}
    evidence = _payloads(task, case['family_id'], bundle, [e['source_id'] for e in payload['evidence']], payload['state'], payload['plan'])
    if payload['evidence'] != evidence:
        raise ValueError('intervention evidence text/owner/order/hash changed')
    skills = case['skill_resources']
    if set(skills) != set(task['allowed_scope']['skill_ids']) or any(ref not in manifest['files'] for ref in skills.values()):
        raise ValueError('missing bound skill text')
    return case


def prepare_attribution(bundle, reviews_path, out):
    manifest = verify(bundle)
    tasks = unique(readl(bundle/'runtime.private.jsonl'), 'task_id')
    norms = unique(readl(bundle/'norm.private.jsonl'), 'task_id')
    index = unique(readl(bundle/'task_index.host.private.jsonl'), 'task_id')
    allocation = unique(readl(bundle/'family_split.jsonl'), 'family_id')
    baselines = unique(readl(bundle/'baseline_identity.host.private.jsonl'), 'task_id')
    reviews = readl(reviews_path); unique(reviews,'source_task_id')
    runtime=[]; norm_rows=[]; host=[]; indices=[]; baseline_rows=[]; audiences={}
    def copy(ref):
        if ref not in manifest['files']:raise ValueError('unsealed parent resource')
        if not manifest['files'][ref]['audience'].startswith('B_'):
            raise ValueError('A-only parent resource cannot be exported')
        path=out/ref
        if path.exists():return
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with path.open('xb') as f:f.write((bundle/ref).read_bytes())
        path.chmod(0o600);audiences[ref]='B_host_only' if ref.startswith('legacy/') else 'B_runtime'
    for review in reviews:
        old=tasks[review['source_task_id']]; ix=index[old['task_id']]; fam=ix['family_id']; norm=norms[old['task_id']]
        if ix['split']!='dev' or allocation[fam]['split']!='dev' or norm['status']!='verified' or norm['family_id']!=fam:
            raise ValueError('attribution is restricted to reviewed dev cases')
        validate_norm(norm,old,fam)
        if (review['runtime_sha256']!=digest(old) or review['status']!='verified' or
            review['reviewer_kind'] not in {'ai','human'} or not review['reviewer_id'] or
            not review['timestamp'] or not review['source_reason']):
            raise ValueError('missing input-bound intervention source review')
        _payloads(old,fam,bundle,review['evidence_ids'],review['state'],review['plan'])
        task=deepcopy(old);task['task_id']='nacattr-'+digest([digest(old),digest(review)])[:24]
        state=deepcopy(review['state']);plan=deepcopy(review['plan'])
        state.update(task_id=task['task_id'],observation_sha=digest(task))
        for c in state['claims']:
            c['source_ids']=[('current:'+task['task_id'] if sid=='current:'+old['task_id'] else sid) for sid in c['source_ids']]
        plan.update(task_id=task['task_id'],route_features_sha=digest(task))
        copy(task['history_ref'])
        evidence=_payloads(task,fam,out,review['evidence_ids'],state,plan)
        refs={k:'interventions/'+task['task_id']+'/'+k+'.json' for k in ('evidence','state','plan')}
        for k,value in [('evidence',evidence),('state',state),('plan',plan)]:
            put(out/refs[k],value);audiences[refs[k]]='B_diagnostic_intervention_only'
        for ref in review['skill_resources'].values():
            if not ref.startswith('skills/') or not ref.endswith('.txt'):
                raise ValueError('skill intervention requires a sealed skill text')
            copy(ref)
        base=deepcopy(baselines[old['task_id']])
        if base['runtime_sha256']!=digest(old):raise ValueError('baseline/input binding mismatch')
        base.update(task_id=task['task_id'],runtime_sha256=digest(task),source_runtime_sha256=digest(old),
                    reuse_approved=False,reuse_status='B_EXACT_NATIVE_IDENTITY_VERIFICATION_PENDING')
        native_refs=base.get('native_resource_refs',[])
        if len(native_refs)!=1 or not native_refs[0].startswith('legacy/'):
            raise ValueError('one host-only native baseline request is required')
        copy(native_refs[0]);native=json.loads((out/native_refs[0]).read_text())
        from ..runtime.requests import physical_identity
        if (digest(native)!=base['legacy_native_sha256'] or native['logical_id']!=base['logical_id'] or
            physical_identity(native['g_id'],native['messages'],native['input_ids'],native['decode'])!=base['model_input_sha256']):
            raise ValueError('baseline native identity mismatch')
        baseline_rows.append(base)
        n=deepcopy(norm);n.update(task_id=task['task_id'],reviewed_input_sha256=digest(task))
        n['evidence_refs']=[('current:'+task['task_id'] if sid=='current:'+old['task_id'] else sid) for sid in n['evidence_refs']]
        n['applicability']['attribution_interventions_verified']=True
        n['provenance'].append(dict(source_task_id=old['task_id'],review_sha256=digest(review)))
        runtime.append(task);norm_rows.append(n);indices.append(dict(ix,task_id=task['task_id']))
        host.append(dict(task_id=task['task_id'],family_id=fam,split='dev',runtime_sha256=digest(task),
            diagnostic_only=True,review_sha256=digest(review),payload_refs=refs,
            payload_sha256={k:file_sha(out/v) for k,v in refs.items()},skill_resources=review['skill_resources'],
            arm_resources=dict(zip(ARMS,[[refs['evidence']],[refs['evidence'],refs['state']],
                [refs['evidence'],refs['state'],refs['plan']],[refs['evidence'],refs['state'],refs['plan']]])),
            downstream=dict(B='Retain baseline downstream controller; override only the evidence selection',C='Hold B evidence fixed; override state only; retain downstream plan logic',
                D='supplied evidence/state/plan with base G',E='same payload as D, separately authorized strong G'),
            comparison_identity='B must reproduce the autonomous A native identity before legacy reuse and hold all non-intervened components fixed. A changed controller/renderer requires a separately budgeted matched baseline; never silently compare pipelines.',
            actual_model_status='NOT_RUN',F_status='DEFERRED_TO_TRAINED_G_COMPARISON'))
    if not runtime:raise ValueError('no reviewed attribution cases')
    if 'span_bindings.host.private.jsonl' in manifest['files']:
        copy('span_bindings.host.private.jsonl')
        audiences['span_bindings.host.private.jsonl']='B_host_only'
    families={r['family_id'] for r in indices}
    for rel,rows,aud in [('runtime.private.jsonl',runtime,'B_runtime'),('norm.private.jsonl',norm_rows,'A_only'),
        ('task_index.host.private.jsonl',indices,'B_host_only'),('attribution_cases.host.private.jsonl',host,'B_host_only'),
        ('baseline_identity.host.private.jsonl',baseline_rows,'B_host_only'),
        ('family_split.jsonl',[allocation[f] for f in sorted(families)],'B_host_only'),
        ('intervention_reviews.private.jsonl',reviews,'A_only')]:
        put(out/rel,rows,lines=True);audiences[rel]=aud
    receipt=dict(status='A_ATTRIBUTION_INTERVENTIONS_READY',tasks=len(runtime),independent_source_families=len(families),
        logical_new_finals=4*len(runtime),baseline_reuse_approved=0,actual_model_status='NOT_RUN',model_calls=0,
        parent_manifest_sha256=file_sha(bundle/'manifest.json'),run_authorized=False,
        interpretation='Outcome-enriched old-dev diagnostic; no independent natural-test or training admission; upstream control calls extra.')
    preview={'files':{ref:{'sha256':file_sha(out/ref)} for ref in audiences}}
    for t in runtime:validate_attribution_binding(out,preview,t,host)
    put(out/'receipt.json',receipt);seal(out,metadata=receipt,audiences=audiences)
    return receipt
