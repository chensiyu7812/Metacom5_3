#!/usr/bin/env python3
"""Final exploratory AI-admitted G1 assembly; all generation stays with B.

Requires actual 70-record recovery accounting and explicit per-view selection.
It does not select targets, infer semantic verdicts, or read development replies.
"""
import collections
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys

from mixed_ai_admission import actual_outputs, load_context, load_originals, validate_review, verify_inventory, b_ai_export, json_file_sha
from mixed_final_interface import assert_isolated
from mixed_supervision_prepare import digest, rows, sha, write, writejl


def recovery_actuals(b_binding, seals):
    b_binding=Path(b_binding);verify_inventory(b_binding/'B_BINDING_SEAL.json')
    selected = {r['new_request_sha256']:r for r in rows(b_binding/'B_LENGTH_RECOVERY70.private.jsonl')}
    expected = {r['request_sha256']:r for name in ('requests50.private.jsonl','requests20.private.jsonl') for r in rows(b_binding/name)}
    if len(selected)!=70 or set(selected)!=set(expected):
        raise ValueError('Frozen 70 recovery identities required')
    actual, calls, manifests = {}, collections.Counter(), {}
    for path in seals:
        found, requests, attempts = actual_outputs(path,allow_stopped=True)
        if set(manifests) & set(requests):
            raise ValueError('Recovery request repeated across B parts')
        for key, r in requests.items():
            if key not in expected or r != expected[key]:
                raise ValueError('Only exact frozen 1024 requests may be recovered')
        actual.update(found); calls.update(attempts); manifests.update(requests)
    if set(manifests)!=set(expected) or not set(calls)<=set(expected) or any(n!=1 for n in calls.values()):
        raise ValueError('Final fit waits for all fixed 70 requests to be accounted by B: at most one attempt, no retries/extras')
    for key,r in selected.items():
        r['execution_status']='completed' if key in actual else ('failed' if key in calls else 'not_executed')
    for key, r in actual.items():
        old = selected[key]
        r['generation_arm']=r['arm'];r['arm']=r['arm'].removesuffix(':L1024')
        r.update(category=old['category'], recovery_id=old['recovery_id'], old_request_sha256=old['old_request_sha256'])
        if r['view_id']!=old['view_id'] or r['arm']!=old['arm'] or r['max_new_tokens']!=1024:
            raise ValueError('Recovery model/view/arm identity changed')
    return actual, selected


def validate_comparisons(comparisons, selected, originals, recovered):
    by = {r['recovery_id']:r for r in comparisons}
    if len(comparisons)!=70 or len(by)!=70 or set(by)!={r['recovery_id'] for r in selected.values()}:
        raise ValueError('Actual individual comparisons required for all 70 fixed selected records')
    for key, item in selected.items():
        c, old, new = by[item['recovery_id']], originals[item['old_request_sha256']], recovered.get(key)
        if c['old_request_sha256']!=item['old_request_sha256'] or c['old_output_sha256']!=old['output_sha256'] \
                or c['new_request_sha256']!=key or c['category']!=item['category']:
            raise ValueError('Comparison original/new identities mismatch')
        if c['new_output_sha256'] != (new['output_sha256'] if new else None) \
                or c['actual_new_tokens'] != (new['output_tokens'] if new else None) \
                or c['actual_new_stop'] != (new['finish_reason'] if new else item['execution_status']):
            raise ValueError('Comparison must report actual new output, tokens and stop')
        if c['original_key_behavior'] not in ('correct','partial','incorrect','unknown') \
                or c['new_task_complete'] not in (True,False,'unknown') \
                or not isinstance(c['error_changes'], list) or not c['error_changes'] \
                or not set(c['error_changes']) <= {'none','persisted','corrected','new','unknown'}:
            raise ValueError('Missing separate behavior/completion/error judgements')
        if c.get('human_judgement') is not False or not c.get('reviewer') or not c.get('reviewed_at') or not c.get('reason_zh','').strip():
            raise ValueError('Actual AI review identity and specific grounds required')
        if not isinstance(c.get('reliable_natural_target'), bool):
            raise ValueError('Explicit natural-target judgement required')
        if not new and (c['reliable_natural_target'] or c['new_task_complete'] is True):
            raise ValueError('Missing/failed output is not a success or a natural target')


def natural_row(r, export_sha=None):
    actual = r['actual_generation']; revision = r['kind']=='minimal_revision'
    recovered = actual['max_new_tokens']==1024
    return dict(schema='naa-rl-train-fit-v1',example_id='final-ai-natural-'+r['review_id'],
        group_id='final-natural-'+r['view_id'],owner_id=r['owner_id'],split='fit',source_type='L1',
        source_family=r['source_family'],source_category=r['source_category'],
        source_ids=[s['source_id'] for s in r['full_source_records']],messages=r['normal_messages'],
        chosen=r['chosen']['output'],rejected=[],pair_mask=False,mode='natural',natural_target=True,
        target_origin='minimal_revision' if revision else ('length_recovery_1024' if recovered else 'original_actual_model_output'),
        verification=dict(copy.deepcopy(r['verification']),admission='ai'),
        provenance=dict(view_id=r['view_id'],review_id=r['review_id'],ai_review_sha256=digest(r),
            ai_review_export_sha256=export_sha,
            output_sha256=r['chosen']['output_sha256'],normal_messages_sha256=r['normal_messages_sha256'],
            chosen_arm=actual['arm'],chosen_request_sha256=actual['request_sha256'],
            original_output_sha256=actual['output_sha256'] if revision else None,
            generation_max_new_tokens=actual['max_new_tokens'],generation_output_tokens=actual['output_tokens'],
            generation_stop=actual['finish_reason'],source_seal=actual['source_seal'],
            recovery_id=actual.get('recovery_id'),old_request_sha256=actual.get('old_request_sha256'),
            recovered_from_request_sha256=actual.get('old_request_sha256'),
            counts_as_original_model_success=not revision and not recovered,
            counts_as_1024_recovery_model_success=not revision and recovered,
            counts_as_original_384_success=not revision and not recovered,
            negative_review='separate archived evidence; not a positive admission prerequisite'))


def verify_natural_fit(fit, reviews, export_sha=None):
    """B may call this after validate_review for every supplied review record."""
    seen=set()
    for row in fit:
        if row.get('mode')!='natural':continue
        r=reviews[row['provenance']['review_id']]
        if r['decision']!='accept' or row!=natural_row(r,export_sha):
            raise ValueError('Natural fit differs from its fully bound accepted AI review')
        if r['view_id'] in seen:raise ValueError('Only one natural target per view')
        seen.add(r['view_id'])
    if not seen:raise ValueError('G1 must contain actual qualified natural supervision')
    return len(seen)


def normal_complete_original(review):
    actual = review['actual_generation']
    return (review['kind'] != 'minimal_revision' and actual['finish_reason'] != 'length'
            and actual['generation_request']['messages'] == review['normal_messages'])


def validate_selection(choice, reviews):
    """Validate authored quality comparisons; never rank by model/arm/length.

    Every eligible view survives. Equal-quality ties prefer a complete original
    generated with the normal input; a materially better revision remains legal.
    """
    if choice.get('human_judgement') is not False or not choice.get('reviewer') or not choice.get('reviewed_at'):
        raise ValueError('Explicit final AI selection identity required')
    eligible = collections.defaultdict(dict)
    for rid, r in reviews.items():
        if r['decision'] == 'accept':
            eligible[r['view_id']][rid] = r
    chosen = {}
    dimensions = {'source_support', 'necessary_behavior', 'facts', 'completeness', 'actual_help'}
    for d in choice['selected']:
        r = reviews[d['review_id']]
        vid = r['view_id']
        if r['decision'] != 'accept' or vid in chosen:
            raise ValueError('Exactly one eligible natural target per view')
        if not d.get('reason_zh', '').strip():
            raise ValueError('Per-view substantive final selection reason required')
        compared = {}
        for c in d.get('comparisons', []):
            rid = c['other_review_id']
            if rid in compared or rid == d['review_id'] or rid not in eligible[vid]:
                raise ValueError('Comparison must identify a distinct eligible same-view alternative')
            if c.get('selected_quality') not in ('better', 'equal'):
                raise ValueError('Selected target must be at least as good on substantive quality')
            if set(c.get('basis', {})) != dimensions or any(not isinstance(v, str) or not v.strip() for v in c['basis'].values()):
                raise ValueError('Compare source, necessary behavior, facts, completeness and actual help')
            other = eligible[vid][rid]
            if c['selected_quality'] == 'equal' and normal_complete_original(other) and not normal_complete_original(r):
                raise ValueError('Equal quality prefers a complete normal-input original')
            compared[rid] = c
        if set(compared) != set(eligible[vid]) - {d['review_id']}:
            raise ValueError('Account for all eligible alternatives of the selected view')
        chosen[vid] = r
    if set(chosen) != set(eligible):
        raise ValueError('Do not trim eligible views to an old budget proxy')
    if len(chosen) > 92:
        raise ValueError('Frozen candidate union exceeds 92 views')
    return chosen


def compile_ai(preparation, sync, expansion_seal, b_runtime, out, ready, b_binding, ai_releases,
               recovery_seals, recovery_comparison, selection):
    from mixed_final_fit import check_expansion
    prep,sync,out,ready,b_runtime=map(Path,(preparation,sync,out,ready,b_runtime))
    views,normals=load_context(prep,sync); originals=load_originals(ready)
    parity=json.loads((Path(b_binding)/'B_INTERFACE_PARITY.json').read_text())
    if parity['A_ready_seal_sha256']!=sha(ready/'LENGTH_RECOVERY_READY_SEAL.json'):
        raise ValueError('B binding is for a different frozen 70 selection')
    _,expansion=check_expansion(expansion_seal,sync)
    recovered,selected=recovery_actuals(b_binding,recovery_seals)
    comparisons=rows(recovery_comparison)
    validate_comparisons(comparisons,selected,originals,recovered)
    actual=dict(originals,**recovered)
    revisions={r['review_id']:r for r in rows(prep/'REVIEW_QUEUE33.private.jsonl') if r.get('kind')=='minimal_revision'}
    reviews={}
    for release in ai_releases:
        files=verify_inventory(Path(release)/'AI_REVIEW_SEAL.json')
        for name,path in files.items():
            if name.startswith('AI_REVIEWS') and name.endswith('.private.jsonl'):
                for r in rows(path):
                    if r['review_id'] in reviews:raise ValueError('Review ID repeated across releases')
                    validate_review(r,views,normals,actual,revisions);reviews[r['review_id']]=r
    for c in comparisons:
        matching=[r for r in reviews.values() if r['actual_generation'].get('recovery_id')==c['recovery_id']]
        if c['new_output_sha256'] is not None and len(matching)!=1:
            raise ValueError('Each actual recovery requires its own substantive candidate audit')
        if c['reliable_natural_target'] != bool(matching and matching[0]['decision']=='accept'):
            raise ValueError('Comparison and candidate admission disagree')
    choice=json.loads(Path(selection).read_text())
    validate_selection(choice, reviews)
    export=b_ai_export(list(reviews.values()));export_sha=json_file_sha(export)
    natural=[]
    for d in choice['selected']:
        r=reviews[d['review_id']]
        natural.append(natural_row(r,export_sha))
    verify_natural_fit(natural,reviews,export_sha)
    aux=rows(prep/'G1_AUXILIARY_FIT135.private.jsonl')
    if len(aux)!=135 or sum(r['mode']=='state_behavior_qa' for r in aux)!=32:
        raise ValueError('Preserve all 103 atoms + 32 state_behavior_qa')
    support=[]
    for s in rows(sync/'SUPPORT_REUSE7.private.jsonl'):
        r=copy.deepcopy(s);r.update(mode='support',natural_target=True,source_category='ESConv')
        r['provenance'].update(reused_source_row_sha256=digest(s),reuse_review_sha256=sha(sync/'SUPPORT_REUSE_REVIEW7.private.jsonl'))
        support.append(r)
    if len(support)!=7:raise ValueError('Preserve all seven ESConv support targets')
    fit=aux+natural+support;assert_isolated(fit,rows(sync/'DEV104.runtime.private.jsonl'))
    sys.path.insert(0,str(b_runtime/'project/src'))
    spec=importlib.util.spec_from_file_location('existing_b_run',b_runtime/'project/scripts/need_aware/resource_learning_run.py')
    B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
    # B's existing auxiliary checker verifies unchanged labels and visible QA
    # evidence; it does not receive AI natural rows as pretend-human exports.
    sealed=collections.defaultdict(list)
    for a in actual.values():
        sealed[a['view_id']].append(dict(arm=a['arm'],output=a['output'],output_sha256=a['output_sha256'],
            finish=a['finish_reason'],request_sha256=a['request_sha256'],recovered_from=a.get('old_request_sha256')))
    b_identity=B.verify_fit_v21(fit,views=views,normals=normals,sealed=sealed,revisions=revisions,
        reviews={export_sha:export},packets={export['packet_sha256']:list(reviews.values())},
        supports={r['example_id']:r for r in rows(sync/'SUPPORT_REUSE7.private.jsonl')},
        support_reviews={r['example_id']:r for r in rows(sync/'SUPPORT_REUSE_REVIEW7.private.jsonl')})
    B.refuse_rstar(fit)
    contract=B.T.validate_fit_rows(fit,forbidden_owners=set((sync/'FORBIDDEN_OWNERS_DEV104.txt').read_text().split()),
                                 forbidden_families=set((sync/'FORBIDDEN_FAMILIES_FIT.txt').read_text().split()))
    cfg=B.reader_cfg('G1','v21');binding=B.M.bind_inventory(B.M.MODELS['Qwen35'],B.INV);native=B.M.NativeTokenizer(binding)
    enc,align=B.T.encode_reply(fit,B.T.native_encoder(native,B.T.TURN_END['Qwen35'],cfg['max_train_sequence']),
                              eos_ids=binding.decode()['eos_token_id'],turn_end_id=B.T.TURN_END['Qwen35'])
    enc_by={e['example_id']:e for e in enc};plan,steps=B.fit_composition(fit,enc_by,cfg)
    if len(fit) > 234 or len(steps) > 30:
        raise ValueError('Actual fit exceeds the frozen 234-row / 30-step ceiling')
    accounts=[dict(example_id=r['example_id'],mode=r['mode'],source=r['source_category'],
                   prompt_tokens=enc_by[r['example_id']]['chosen'].prompt_tokens,
                   target_tokens=enc_by[r['example_id']]['chosen'].target_tokens) for r in fit]
    totals=collections.defaultdict(collections.Counter)
    for r,a in zip(fit,accounts):
        kind='support_natural' if r['mode']=='support' else ('AI_admitted_natural' if r['mode']=='natural' else 'auxiliary')
        totals[kind].update(rows=1,target_tokens=a['target_tokens'],prompt_tokens=a['prompt_tokens'])
    out.mkdir(parents=True,exist_ok=False)
    writejl(out/'G1.fit.private.jsonl',fit);writejl(out/'TOKEN_ACCOUNT.private.jsonl',accounts);writejl(out/'STEP_COMPOSITION.jsonl',steps)
    writejl(out/'AI_REVIEWS_ALL.private.jsonl',list(reviews.values()))
    write(out/'AI_REVIEW_EXPORT.private.json',export)
    if sha(out/'AI_REVIEW_EXPORT.private.json')!=export_sha:raise ValueError('AI export serialization changed')
    shutil.copyfile(selection,out/'FINAL_SELECTION.private.json');shutil.copyfile(recovery_comparison,out/'RECOVERY_COMPARISON70.private.jsonl')
    write(out/'FINAL_FIT_RECEIPT.json',dict(schema='naa-v21-exploratory-ai-final-fit-v1',fit_sha256=sha(out/'G1.fit.private.jsonl'),
        auxiliary_rows=135,atom_rows=103,state_behavior_rows=32,support_reuse_rows=7,AI_admitted_natural_rows=len(natural),
        human_admitted_natural_rows=0,human_judgement=False,target_counts={k:dict(v) for k,v in totals.items()},
        by_source=dict(collections.Counter(r['source_category'] for r in fit)),contract=contract,native=align,plan=plan,
        B_independent_identity=b_identity,
        natural_generated_lengths=[r['provenance']['generation_output_tokens'] for r in natural],
        generation_lengths_are_original_lengths_for_revisions=True,actual_natural_target_tokens=[a['target_tokens'] for a in accounts if a['mode']=='natural'],
        expansion=expansion,recovery_seals=[dict(path=str(p),sha256=sha(Path(p))) for p in recovery_seals],
        negative_fit_rows=0,negative_review_independent=True,original_errors_and_pairs_preserved=True,
        D1_actual_replies_read=False,fit_frozen_before_D1_access=True,
        G1='NOT_RUN_READY_FOR_B_CPU_VALIDATION',G2='NOT_RUN',training_executor='B only'))
    write(out/'FINAL_FIT_SEAL.json',dict(files={p.name:dict(sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()},
        frozen_at=datetime_utc(),ai_review_seals=[dict(path=str(Path(p)/'AI_REVIEW_SEAL.json'),sha256=sha(Path(p)/'AI_REVIEW_SEAL.json')) for p in ai_releases],
        recovery_ready_seal_sha256=sha(ready/'LENGTH_RECOVERY_READY_SEAL.json')))


def datetime_utc():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
