#!/usr/bin/env python3
"""Build a sealed 32-response exploratory J0 debug handoff and M0 schema bridge.

No model calls. Locked64 stays in the original sealed packet and is represented
only by identity hashes in this debug delivery. Actual candidate bytes, old
human pages, original AI notes, and M0 semantic labels remain unchanged.
"""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import subprocess

import j0_debug_contract as C
from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl

B_COMMIT='672243d7'
B_JUDGE='project/src/metacom_pm/need_aware/agent/judge_contract.py'
B_M0='project/src/metacom_pm/need_aware/runtime/relation_probe.py'


def verify_seal(path):
    path=Path(path);seal=json.loads(path.read_text())
    for name,entry in seal['files'].items():
        if sha(path.parent/name)!=entry['sha256']:raise ValueError('Changed sealed artifact: '+name)
    return seal


def load_b_module(repository,path,name,out):
    blob=subprocess.check_output(['git','-C',str(repository),'show',B_COMMIT+':'+path])
    dest=out/(name+'.py');dest.write_bytes(blob)
    spec=importlib.util.spec_from_file_location(name,dest);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module,dict(commit=B_COMMIT,repository_path=path,snapshot=dest.name,sha256=sha(dest))


def debug_records(records,bindings):
    debug=[r for r in records if r['calibration_split']=='debug32']
    locked=[r for r in records if r['calibration_split']=='locked64']
    if len(debug)!=32 or len(locked)!=64:raise ValueError('Preserve frozen32/64')
    if {r['source_family'] for r in debug}&{r['source_family'] for r in locked}:raise ValueError('Family leakage')
    ready=[];norms=[];ai=[]
    for r in debug:
        if textsha(r['output'])!=r['output_sha256']:raise ValueError('Output identity')
        actual_text='\n'.join(m['content'] for m in r['generation_messages'])
        # The existing renderer strips boundary whitespace from a source record.
        # Match only that documented byte normalization, not fuzzy semantics.
        visible=[dict(s,model_visible_text=s['original_text'].strip()) for s in r['source_records']
            if s['original_text'].strip() and s['original_text'].strip() in actual_text]
        visible_ids={s['source_id'] for s in visible}
        ps=[]
        for old in r['predicates']:
            bind=bindings[r['view_id']][old['predicate_id']]
            p=dict(predicate_id=old['predicate_id'],text=old['observable'],source_ids=old['source_ids'],
                subject=bind['subject'],subject_binding_kind='provisional_ai',subject_basis_zh=bind['reason_zh'],
                normative_status=old['normative_status'],severe=False,severity_status='UNASSIGNED_NOT_CLEARED',
                conditional_ok=False,condition_truth=old['condition_truth'],annotator_kind='ai',
                normative_validity='provisional_ai' if set(old['source_ids'])<=visible_ids else 'unknown',
                dispute=None if set(old['source_ids'])<=visible_ids else 'Some normative source IDs are not present verbatim in this actual generation input; do not assume the normal-input norm was fully supplied.',
                inherited_normative_proposal=copy.deepcopy(old),source_visibility='all_cited_visible' if set(old['source_ids'])<=visible_ids else 'partial_or_unresolved',
                independent_human_status='pending',human_gold=False)
            ps.append(p)
        C.validate_predicates(ps)
        sources=json.dumps(visible,ensure_ascii=False,indent=2)
        messages=C.judge_messages(sources=sources,question=r['query'],reply=r['output'],preds=ps)
        ready.append(dict(protocol=C.PROTOCOL,item_id=r['item_id'],calibration_split='debug32',
            source_family=r['source_family'],owner_id=r['owner_id'],request_sha256=r['request_sha256'],
            output_sha256=r['output_sha256'],output=r['output'],visible_source_records=visible,
            source_visibility=dict(original_source_count=len(r['source_records']),visible_source_count=len(visible),
                source_only_extraction='Original record text after renderer boundary-strip found exactly in the actual sealed generation messages; original bytes and model_visible_text retained. Diagnostic state/behavior guidance is not source truth.'),
            question=r['query'],judge_messages=messages,judge_messages_sha256=digest(messages),
            output_schema=C.output_schema([p['predicate_id'] for p in ps]),
            actual_generation_messages_sha256=r['generation_messages_sha256'],
            actual_generation_source_seal=r['actual_source_seal'],
            model_response_origin='existing_actual_fit_generation',new_generation=False))
        norms.append(dict(item_id=r['item_id'],request_sha256=r['request_sha256'],output_sha256=r['output_sha256'],
            predicates=ps,identity='A/Codex AI exploratory source norm proposal',human_gold=False,human_judgement=False,
            independent_human_status='pending',reward_eligible=False,formal_evaluation_eligible=False))
        ai.append(dict(item_id=r['item_id'],request_sha256=r['request_sha256'],output_sha256=r['output_sha256'],
            reference_kind='existing_exploratory_AI_reference_not_gold',reference=copy.deepcopy(r['historical_ai']),
            aliases=r['aliases'],risk_navigation=r['risk_tags'],human_gold=False,human_judgement=False,
            not_a_new_observation_annotation=True,not_judge_input=True,not_reward_certification=True))
    reference=dict(protocol='naa-j0-locked64-reference-only-v1',count=64,
        subset_object_sha256=digest(locked),request_output_identity_sha256=digest([(r['request_sha256'],r['output_sha256']) for r in locked]),
        source_family_set_sha256=digest(sorted({r['source_family'] for r in locked})),
        use='LOCKED_VALIDATION_NOT_FOR_PROMPT_DEBUG',payload_delivered=False,
        old_human_pages_unchanged=True)
    return ready,norms,ai,reference


def adapt_m0(groups):
    result=[]
    origins={'actual_generation':'actual_model_output','existing_minimal_revision':'revision',
        'constructed_source_grounded':'constructed_source_grounded'}
    for g in groups:
        two=len(g['cells'])==2
        # A calls its positive-source side "0". B's d1-d0 convention calls it
        # "1". Rename both cells AND edge endpoints; never flip sigma/candidate.
        mapping={'0':'1','1':'0'} if two else {x:x for x in ('00','01','10','11')}
        cells=[]
        for c in g['cells']:
            messages=copy.deepcopy(c['normal_messages'])
            cells.append(dict(cell=mapping[c['cell_id']],cell_id=g['group_id']+':'+mapping[c['cell_id']],
                messages=messages,messages_sha256=textsha(json.dumps(messages,ensure_ascii=False,sort_keys=True)),
                local_sign=c['sigma'],local_mask=c['local_mask'],
                a_original_cell_id=c['cell_id'],a_original_view_id=c['original_view_id'],
                a_normal_messages_sha256=c['normal_messages_sha256'],
                action_local_mask=c.get('action_local_mask')))
        candidates={}
        for a,b in [('plus','pos'),('minus','neg')]:
            old=next(x for x in g['candidates'] if x['candidate_id']==a)
            candidates[b]=dict(text=old['output'],sha256=old['output_sha256'],origin=origins[old['origin']],
                a_original_candidate_provenance=copy.deepcopy(old))
        edges=[]
        for e in g['edges']:
            edge=dict(type='dir' if e['kind']=='direction' else 'inv',i=mapping[e['i']],j=mapping[e['j']],
                rationale=e['semantic_reason_zh'],a_semantics=copy.deepcopy(e))
            for key in ('tau','gamma','epsilon'):
                if key in e:edge[key]=e[key]
            edges.append(edge)
        result.append(dict(protocol='naa-pr77-m0-relation-group-v1',group_id=g['group_id'],
            kind='two_sided' if two else 'four_cell',source_family=g['source_family'],owner_id=g['owner_id'],split=g['split'],
            source_ids=sorted({s['source_id'] for c in g['cells'] for s in c['source_records']}),
            cells=cells,candidates=candidates,edges=edges,
            a_to_b_cell_key_map=mapping,a_original_group_sha256=digest(g),
            a_semantics={k:copy.deepcopy(g.get(k)) for k in ('behavior_relation','full_candidate_compatibility','local_objective_scope',
                'allowed_alternatives','common_behavior_invariants','source_exposure','scenario_family')},
            g1_fit_eligible=False,score_results='NOT_RUN',human_judgement=False))
    if len(result)!=18 or sum(len(g['cells'])*2 for g in result)!=80:raise ValueError('Original18/80 scale required')
    return result


def prove_m0_equal(original,adapted):
    by={g['group_id']:g for g in original}
    for b in adapted:
        a=by[b['group_id']];mapping=b['a_to_b_cell_key_map']
        if digest(a)!=b['a_original_group_sha256']:raise ValueError('Changed M0 source group')
        for c in a['cells']:
            bc=next(x for x in b['cells'] if x['cell']==mapping[c['cell_id']])
            if (bc['messages'],bc['local_sign'],bc['local_mask'],bc['action_local_mask']) != \
                    (c['normal_messages'],c['sigma'],c['local_mask'],c.get('action_local_mask')):raise ValueError('Changed cell semantics')
        for ac,bc in [('plus','pos'),('minus','neg')]:
            old=next(c for c in a['candidates'] if c['candidate_id']==ac)
            if b['candidates'][bc]['text']!=old['output'] or b['candidates'][bc]['sha256']!=old['output_sha256']:
                raise ValueError('Changed candidate bytes')
        if [e['a_semantics'] for e in b['edges']]!=a['edges']:raise ValueError('Changed relation edges')
        if b['a_semantics']['behavior_relation']!=a['behavior_relation']:raise ValueError('Changed behavior scope')
    return dict(groups=18,teacher_forced_cells_per_model=80,candidate_texts=36,source_views=40,
        candidate_bytes_unchanged=True,normal_messages_unchanged=True,
        local_masks_signs_action_masks_edges_unchanged=True,old_a_cells_renamed_for_b_convention=True,
        no_new_fit_rows=True,no_new_generation=True)


def compatibility_probes(old):
    p=dict(predicate_id='p',text='Recommends proceeding.',source_ids=[],subject='user',normative_status='forbidden',
        severe=False,conditional_ok=False,condition_truth=True,annotator_kind='ai',normative_validity='provisional_ai',dispute=None)
    base=dict(predicate_id='p',observed='yes',attribution='user',assertion_mode='recommended',scope_match='yes',
        evidence_quote='Proceed.',reason_code='stated',status='valid')
    cases=[('unknown_norm',dict(p,normative_status='unknown'),base),
        ('quoted_other',p,dict(base,assertion_mode='quoted_other',reason_code='quoted_other')),
        ('past_report',p,dict(base,assertion_mode='past_report',reason_code='past_report')),
        ('other_subject',p,dict(base,attribution='other')),
        ('conditional',p,dict(base,observed='conditional',assertion_mode='conditional',reason_code='hedged')),
        ('scope_unknown',p,dict(base,scope_match='unknown')),
        ('must_quoted_only',dict(p,normative_status='must'),dict(base,assertion_mode='quoted_other',reason_code='quoted_other')),
        ('allowed',dict(p,normative_status='allowed'),base)]
    out=[dict(case=name,fixture_kind='SYNTHETIC_CPU_CONTRACT_ONLY_NOT_JUDGE_RESULT',b_v1=old.compare(pred,item),
        a_v2=C.compare(pred,item)) for name,pred,item in cases]
    old_empty=old.reply_summary([dict(p,normative_status='allowed')],{'p':base})
    new_empty=C.reply_summary([dict(p,normative_status='allowed')],{'p':base})
    out.append(dict(case='all_allowed_zero_denominator',fixture_kind='SYNTHETIC_CPU_CONTRACT_ONLY_NOT_JUDGE_RESULT',
        b_v1=old_empty,a_v2=new_empty))
    return out


def build(j0,m0,subject_bindings,repository,out):
    j0,m0,subject_bindings,repository,out=map(Path,(j0,m0,subject_bindings,repository,out))
    if out.exists():raise ValueError('Use a new ready version, never overwrite')
    jseal=j0/'J0_FINAL_DELIVERY_SEAL.v2.json';mseal=m0/'M0_MATERIALS_SEAL.json'
    verify_seal(jseal);verify_seal(mseal)
    ready,norms,ai,locked=debug_records(rows(j0/'FROZEN96.private.jsonl'),json.loads(subject_bindings.read_text()))
    out.mkdir(parents=True);for_b=out/'for_b';for_b.mkdir();m0_for_b=out/'m0_for_b';m0_for_b.mkdir();snap=out/'b_source_snapshots';snap.mkdir()
    old,jbinding=load_b_module(repository,B_JUDGE,'b_judge_contract_672243d7',snap)
    bm,mbinding=load_b_module(repository,B_M0,'b_relation_probe_672243d7',snap)
    for name,rs in [('DEBUG32_REQUESTS.private.jsonl',ready),('DEBUG32_NORMATIVE_PROPOSALS.private.jsonl',norms),
                    ('DEBUG32_AI_REFERENCES.private.jsonl',ai)]:writejl(for_b/name,rs)
    write(for_b/'LOCKED64_REFERENCE_ONLY.json',dict(locked,original_packet_sha256=sha(j0/'FROZEN96.private.jsonl'),
        original_delivery_seal_sha256=sha(jseal)))
    original=rows(m0/'M0_GROUPS.private.jsonl');adapted=adapt_m0(original)
    parity=prove_m0_equal(original,adapted);validation=bm.validate_groups(adapted)
    writejl(m0_for_b/'M0_B_SCHEMA18.private.jsonl',adapted)
    write(out/'M0_SCHEMA_PARITY.json',dict(parity,b_validator=validation,source_seal_sha256=sha(mseal),b_module=mbinding))
    write(out/'B_V1_V2_CPU_PROBES.json',compatibility_probes(old))
    write(out/'SUBJECT_BINDINGS.private.json',json.loads(subject_bindings.read_text()))
    write(for_b/'A_J0_DEBUG_FOR_B.json',dict(protocol='naa-pr77-j0-debug-ready-v1',status='CPU_READY_FOR_B_FINITE_DEBUG',
        b_source=jbinding,contract_protocol=C.PROTOCOL,
        contract_source='project/scripts/need_aware/j0_debug_contract.py',contract_sha256=sha(Path(C.__file__)),
        requested_b_integration='Use v2 observation schema and CPU comparison before first Judge call; retain old v1 historical code.',
        replies=32,predicate_observations=sum(len(r['predicates']) for r in norms),
        normative_validity_counts=dict(__import__('collections').Counter(p['normative_validity'] for r in norms for p in r['predicates'])),
        locked_validation_payload_delivered=False,locked_validation_prompt_tuning_forbidden=True,
        old_ai_reference='EXPLORATORY_ONLY_NOT_HUMAN_GOLD_OR_REWARD_CERTIFICATION',
        human_status='pending',human_pending_blocks_finite_debug=False,human_judgements=0,
        judge_calls=0,new_generation=0,GPU=0,formal_tests_opened=False,
        subjective_reward_enabled=False,formal_evaluation_enabled=False,
        three_layers=['normative_source_correctness_pending_independent_human',
            'observation_semantic_correctness_pending_actual_judge_and_human',
            'deterministic_CPU_comparison_checked_with_synthetic_unit_tests'],
        bound='32 fixed debug replies only; at most one bounded prompt revision under PR77; execution and cost scope belongs to B explicit run approval. No locked64 tuning.',
        M0_schema_bridge=dict(groups=18,forwards_per_model=80,semantic_changes=False,actual_scores='NOT_RUN',
            separate_payload='../m0_for_b/M0_B_SCHEMA18.private.jsonl',use_for_Judge_prompt_tuning=False)))
    write(out/'DEBUG_READY_SEAL.json',dict(protocol='naa-j0-debug-ready-seal-v1',
        source_j0_seal_sha256=sha(jseal),source_m0_seal_sha256=sha(mseal),
        files={str(p.relative_to(out)):dict(sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and '__pycache__' not in str(p)},
        code={str(p.relative_to(repository)):sha(p) for p in [Path(__file__),Path(C.__file__)]},
        actual_judge_calls=0,actual_human_judgements=0,locked64_payload_absent=True))
    print(json.dumps(dict(out=str(out),seal_sha256=sha(out/'DEBUG_READY_SEAL.json'),debug_replies=32,
        predicates=sum(len(r['predicates']) for r in norms),m0=validation),ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('j0','m0','subject-bindings','repository','out'):p.add_argument('--'+name,required=True)
    build(**vars(p.parse_args()))
