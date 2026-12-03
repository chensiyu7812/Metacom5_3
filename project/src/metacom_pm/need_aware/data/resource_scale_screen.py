"""Receive the existing runner's N/C ledger and compile matched natural SFT.

CPU only. Missing, truncated, malformed and plumbing outputs never become an
N-wrong label. Admission is conditional on real bound results and a finite
source audit; no artificial completions or independent-evidence gold is made.
"""
from collections import Counter
import json
from pathlib import Path

from .contracts import digest
from .personamem import sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output
from ..evaluation.short_mcq import extract_short_answer
from ..runtime.requests import physical_identity
from ..runtime.training import validate_fit_rows

VERSION='naa-g1-nc-screen-v2-scoped-native'


def supplement_order(rows):
    """Fixed role rotation keeps small first500 pilots from exhausting their cap before ESC/no-memory rows."""
    roles=('ordinary_ESC','ordinary_no_memory','boundary','explicit_preference','legacy_memory')
    groups={k:[r for r in rows if r.get('supplement_role')==k] for k in roles}
    if sum(map(len,groups.values()))!=len(rows):raise ValueError('supplement role missing/unknown')
    return [groups[k][i] for i in range(max(map(len,groups.values()),default=0)) for k in roles if i<len(groups[k])]


def verify_package(root):
    root=Path(root)
    for rel,h in json.loads((root/'MANIFEST.json').read_text())['artifacts'].items():
        if sha_file(root/rel)!=h:raise ValueError('sealed input changed: '+rel)


def outcome(event,gold):
    if event is None:return dict(status='not_run',correct=False,format_failure=None,length_truncated=None,cap_reached=None)
    if event.get('plumbing'):raise ValueError('plumbing output is not a screening result')
    choice=extract_short_answer(event['text'])
    if event['finish_reason'] not in ('eos','length') or not 1<=event['output_tokens']<=64:
        raise ValueError('not a valid bounded runner termination')
    truncated=event['finish_reason']=='length'
    status='truncated' if truncated else ('format_failure' if not choice else ('correct' if choice==gold else 'wrong'))
    return dict(status=status,correct=status=='correct',format_failure=not bool(choice),
                length_truncated=truncated,cap_reached=event['output_tokens']==64,
                predicted_choice=choice,output_tokens=event['output_tokens'],
                request_sha256=event['request_sha256'])


def score_records(requests,golds,events):
    bound={r['request_sha256']:r for r in requests};logical={r['logical_id']:r for r in requests}
    for r in requests:
        if r['request_sha256']!=physical_identity(r['g_id'],r['messages'],r['input_ids'],r['decode']):
            raise ValueError('request identity mismatch')
        if r['decode']['max_new_tokens']!=64:raise ValueError('screen must use 64-token protocol')
    completed={};attempts=[]
    for e in events:
        if e['event']!='ATTEMPT_RESULT':continue
        sha=e['request_sha256'];r=logical.get(e['logical_id'])
        if sha not in bound or r is None or r['request_sha256']!=sha:
            raise ValueError('result outside the frozen screening requests')
        for k in ('task_id','arm','model_label'):
            if e[k]!=r[k]:raise ValueError('result binding mismatch: '+k)
        if e['input_tokens']!=len(r['input_ids']) or e.get('plumbing'):
            raise ValueError('result input length/plumbing mismatch')
        attempts.append(e);completed.setdefault(sha,e)  # existing Ledger.completed: first success wins
    slots={(r['task_id'],r['arm']):r for r in requests}
    if len(slots)!=len(requests):raise ValueError('duplicate logical screening slot')
    scored=[]
    for g in sorted(golds,key=lambda x:x['screen_rank']):
        arms={}
        for arm in ('N','C'):
            r=slots[(g['task_id'],'diag:'+arm)]
            arms[arm]=outcome(completed.get(r['request_sha256']),g['gold_choice_id'])
        scored.append(dict(task_id=g['task_id'],screen_rank=g['screen_rank'],**arms,
            priority_memory_signal=arms['C']['status']=='correct' and arms['N']['status']=='wrong',
            sufficient_evidence_gold=False))
    def aggregate(rows):
        return dict(tasks=len(rows),joint_status=dict(Counter(r['N']['status']+' / '+r['C']['status'] for r in rows)),
            arms={a:dict(status=dict(Counter(r[a]['status'] for r in rows)),
                observed=sum(r[a]['status']!='not_run' for r in rows),
                format_failures=sum(r[a]['format_failure'] is True for r in rows),
                length_truncations=sum(r[a]['length_truncated'] is True for r in rows),
                output_cap_reached=sum(r[a]['cap_reached'] is True for r in rows)) for a in ('N','C')},
            priority_memory_signal=sum(r['priority_memory_signal'] for r in rows))
    times=[e.get('generation_ns') for e in attempts]
    seconds=sum(times)/1e9 if times and all(isinstance(x,(int,float)) for x in times) else None
    session={}
    for e in events:
        if e.get('session_id') and 'session_elapsed_s' in e:
            session[e['session_id']]=max(session.get(e['session_id'],0),e['session_elapsed_s'])
    summary=dict(schema=VERSION,all=aggregate(scored),first500=aggregate(scored[:500]),
        physical_successes=len(completed),successful_attempts_including_retries=len(attempts),
        generation_seconds=seconds,observed_attempts_per_generation_second=len(attempts)/seconds if seconds else None,
        ledger_session_seconds=sum(session.values()) if session else None,
        timing_scope='observed runner events only; session accounting includes load/teardown when recorded; not an approved budget',
        missing_outputs_are_not_errors=True,signal_is_not_sufficiency_gold=True)
    return scored,summary


def receive(prepared,ledgers,out):
    prepared=Path(prepared);verify_package(prepared);out=new_output(out)
    events=[e for p in ledgers for e in jsonl(p)]
    scored,summary=score_records(jsonl(prepared/'screen/requests.all.private.jsonl'),
        jsonl(prepared/'evaluation/screen_gold.private.jsonl'),events)
    summary.update(prepared_manifest_sha256=sha_file(prepared/'MANIFEST.json'),
                   ledgers={str(p):sha_file(p) for p in ledgers})
    write_jsonl(out/'screen_scores.private.jsonl',scored);write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(artifacts={p.name:sha_file(p) for p in out.iterdir() if p.is_file()}))
    return summary


def pair_rows(candidate,gold,g1,clean,screen,audit_sha):
    """Same identifiers preserve the existing trainer's seeded group ordering."""
    if not screen['priority_memory_signal']:raise ValueError('no observed N-wrong/C-correct signal')
    if any(not m['original_target_allowed'] or not m['reference_complete'] for m in (g1,clean)):
        raise ValueError('official target requires all located references in the actual student input')
    if any(m['native']['max_sequence_tokens']>12000 or m['native_evidence_tokens']>8192 for m in (g1,clean)):
        raise ValueError('native sequence/evidence budget exceeded')
    tid=gold['task_id']
    if any(m['task_id']!=tid for m in (g1,clean)) or candidate['base_task_id']!=tid or screen['task_id']!=tid:
        raise ValueError('paired task identity mismatch')
    out=[]
    for method,mat in [('G1',g1),('Gclean',clean)]:
        out.append(dict(schema='naa-rl-train-fit-v1',example_id=tid,group_id=tid,task_id=tid,
            owner_id=candidate['owner_id'],source_family=candidate['family_id'],split='fit',source_type='L1',
            messages=mat['messages'],chosen=gold['official_reply'],rejected=[],pair_mask=False,
            source_ids=mat['source_ids'],reference_source_ids=mat['reference_source_ids'],native=mat['native'],
            native_evidence_tokens=mat['native_evidence_tokens'],messages_sha256=mat['messages_sha256'],method=method,
            condition=mat['condition'],target_origin='PersonaMem official correct reply verbatim',
            provenance=dict(source='PersonaMem-v2',source_split='train',source_row=gold['source_row'],
                revision='ed956dea41521fc4499acbc63f966e0fd3c053ba',license='CC-BY-4.0',
                source_record_sha256=gold['source_record_sha256'],official_reply_sha256=gold['official_reply_sha256'],
                source_history_sha256=gold['source_history_sha256'],source_spans=gold['source_spans'],
                screen_results_sha256=digest(screen),bounded_audit_sha256=audit_sha),
            verification=dict(accepted=True,all_rows_semantically_audited=False,independent_human=False,
                basis='official train response + source identity + visible references + N/C signal + finite source audit',
                sufficient_evidence_gold=False)))
    return out


def compile_pairs(prepared,retrieval,scores,audit,out,supplements=None,pre_screen_audit=None,scope='all'):
    """Conservative memory-use tier. Boundaries/ordinary ESC stay separately bounded supplements."""
    prepared=Path(prepared);retrieval=Path(retrieval);scores=Path(scores)
    for p in (prepared,retrieval,scores):verify_package(p)
    a=json.loads(Path(audit).read_text());pmsha=sha_file(prepared/'MANIFEST.json')
    if not pre_screen_audit:raise ValueError('known pre-screen source holds must be preserved')
    prior=json.loads(Path(pre_screen_audit).read_text())
    if prior['prepared_manifest_sha256']!=pmsha or prior['phase']!='pre_screen':
        raise ValueError('pre-screen audit belongs to another package')
    if a['prepared_manifest_sha256']!=pmsha or a['decision']!='proceed_with_filters' or a.get('phase')!='post_screen':
        raise ValueError('finite batch source audit is missing or for another package')
    ss=json.loads((scores/'SUMMARY.json').read_text())
    if ss['prepared_manifest_sha256']!=pmsha:raise ValueError('screen scores bind another package')
    if a.get('screen_scores_manifest_sha256')!=sha_file(scores/'MANIFEST.json'):
        raise ValueError('finite post-screen source audit must bind these actual screening outputs')
    rr=json.loads((retrieval/'SUMMARY.json').read_text())
    if rr['prepared_manifest_sha256']!=pmsha:raise ValueError('retrieval binds another package')
    if scope not in ('all','first500'):raise ValueError('scope must be all or the fixed first500 prefix')
    expected=5000 if scope=='all' else 500
    if any(ss[scope]['arms'][arm]['observed']!=expected for arm in ('N','C')):
        raise ValueError('the selected fixed screening stage must finish before matched admission')
    out=new_output(out);rows={r['task_id']:r for r in jsonl(scores/'screen_scores.private.jsonl')}
    gold={r['task_id']:r for r in jsonl(prepared/'evaluation/screen_gold.private.jsonl')}
    # Every condition in the requested scope comes from the SAME B packer.
    # Do not require a full-5000 retrieval manifest or silently mix old Cn with new R.
    from .resource_scale_scope import scope_ids,validate_scope
    expected_ids=scope_ids(prepared,scope)
    mats={}
    for k in ('C','Cn','R'):
        material_rows=jsonl(retrieval/rr['material_files'][k])
        validate_scope(rr,material_rows,expected_ids,pmsha)
        mats[k]={r['task_id']:r for r in material_rows}
    hold=set(a['withheld_task_ids'])|set(prior['withheld_task_ids']);counts=Counter();g1=[];gc=[];decisions=[]
    candidates=jsonl(prepared/'evaluation/candidates.private.jsonl')[:expected]
    for p in candidates:
        tid=p['base_task_id'];m=mats[p['g1_condition']][tid];reason=None
        if tid in hold:reason='source_audit_hold'
        elif p['categories']['who']!='self' or p['categories']['pref_type']=='ask_to_forget':reason='boundary_supplement_only'
        elif not rows[tid]['priority_memory_signal']:reason='no_valid_priority_signal'
        elif not m['original_target_allowed']:reason='assigned_input_cannot_support_official_target'
        elif len(g1)>=2500:reason='fixed_memory_task_cap'
        if reason:counts[reason]+=1;decisions.append(dict(task_id=tid,decision=reason));continue
        x,y=pair_rows(p,gold[tid],m,mats['C'][tid],rows[tid],sha_file(audit));g1.append(x);gc.append(y)
        decisions.append(dict(task_id=tid,decision='matched_memory_training',condition=p['g1_condition']))
    memory_n=len(g1);supplement_n=0;boundary_n=0
    # A separate, capped suppression tier; these rows never inflate the memory-use count.
    for p in candidates:
        if boundary_n>=min(100,memory_n//20):break
        tid=p['base_task_id'];cat=p['categories'];m=mats[p['g1_condition']][tid]
        if cat['who']=='self' and cat['pref_type']!='ask_to_forget':continue
        if tid in hold or not rows[tid]['priority_memory_signal'] or not m['original_target_allowed']:continue
        x,y=pair_rows(p,gold[tid],m,mats['C'][tid],rows[tid],sha_file(audit))
        for r in (x,y):r.update(source_type='L3',supplement_role='forget_boundary' if cat['pref_type']=='ask_to_forget' else 'third_party_boundary')
        g1.append(x);gc.append(y);supplement_n+=1;boundary_n+=1
        decisions.append(dict(task_id=tid,decision='bounded_suppression_supplement',condition=p['g1_condition']))
    if supplements:
        supplements=Path(supplements);verify_package(supplements)
        other={r['example_id']:r for r in jsonl(supplements/'Gclean.supplements.jsonl')}
        main_sources={r['provenance']['source_row'] for r in g1}
        for x in supplement_order(jsonl(supplements/'G1.supplements.jsonl')):
            if supplement_n>=memory_n//4:break  # <=20% of combined rows, independent of yield
            y=other[x['example_id']]
            if x['reuse_source']=='legacy' and x['provenance']['source_row'] in main_sources:continue
            if x['chosen']!=y['chosen'] or x['group_id']!=y['group_id']:raise ValueError('unmatched supplement')
            g1.append(x);gc.append(y);supplement_n+=1
    validate_fit_rows(g1);validate_fit_rows(gc)
    from ..runtime.training import validate_clean_pairing
    matched=validate_clean_pairing(g1,gc)
    for name,records in [('G1',g1),('Gclean',gc)]:write_jsonl(out/(name+'.fit.jsonl'),records)
    write_jsonl(out/'admission.private.jsonl',decisions)
    summary=dict(schema=VERSION,screen_scope=scope,actual_memory_base_tasks=memory_n,supplements_included=supplement_n,
        screened_boundary_supplements=boundary_n,counts=dict(counts),
        actual_total_training_rows=len(g1),
        main_condition_counts=dict(Counter(r['condition'] for r in g1[:memory_n])),
        condition_counts=dict(Counter(r.get('condition','original_short_context') for r in g1)),
        target_source_counts=dict(Counter(r['target_origin'] for r in g1)),
        supplement_role_counts=dict(Counter(r['supplement_role'] for r in g1[memory_n:])),
        source_holds=dict(prior=len(prior['withheld_task_ids']),post=len(a['withheld_task_ids']),union=len(hold)),
        training_tokens={k:sum(r['native']['max_sequence_tokens'] for r in rs) for k,rs in [('G1',g1),('Gclean',gc)]},
        matched=['base task','target bytes','example/group identifiers','seeded order','base/LoRA/update counts required by B'],
        source='actual observed N/C and original official train targets; no generated natural replies',
        target_shortfall=max(0,2000-memory_n),training_authorized=False)
    summary.update(paired_contract=matched,material_scope_manifest_sha256=sha_file(retrieval/'MANIFEST.json'),
                   pack_version=rr['pack_version'],pre_screen_audit_sha256=sha_file(pre_screen_audit),
                   post_screen_audit_sha256=sha_file(audit))
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(artifacts={p.name:sha_file(p) for p in out.iterdir() if p.is_file()}))
    return summary
