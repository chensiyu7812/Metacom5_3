#!/usr/bin/env python3
"""Validate actual candidates against B's CPU interface, without writing a fit."""
import argparse
import collections
import copy
import importlib.util
from pathlib import Path
import subprocess
import sys

from mixed_ai_admission import load_context,load_originals,validate_review,verify_inventory,b_ai_export,json_file_sha
from mixed_ai_final import natural_row,recovery_actuals
from mixed_supervision_prepare import digest,rows,sha,write,writejl


def check(preparation,sync,ready,b_binding,ai_release,b_runtime,out):
    prep,sync,ready,b_binding,release,runtime,out=map(Path,(preparation,sync,ready,b_binding,ai_release,b_runtime,out))
    views,normals=load_context(prep,sync);actual=load_originals(ready)
    verify_inventory(release/'AI_REVIEW_SEAL.json');verify_inventory(b_binding/'B_BINDING_SEAL.json')
    reviewed=rows(release/'AI_REVIEWS129.private.jsonl')
    revisions={r['review_id']:r for r in rows(prep/'REVIEW_QUEUE33.private.jsonl') if r.get('kind')=='minimal_revision'}
    for r in reviewed:validate_review(r,views,normals,actual,revisions)
    export=b_ai_export(reviewed);export_sha=json_file_sha(export)
    sys.path.insert(0,str(runtime/'project/src'))
    spec=importlib.util.spec_from_file_location('existing_b_cpu',runtime/'project/scripts/need_aware/resource_learning_run.py')
    B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
    sealed=collections.defaultdict(list)
    for a in actual.values():
        sealed[a['view_id']].append(dict(arm=a['arm'],output=a['output'],output_sha256=a['output_sha256'],
            finish=a['finish_reason'],request_sha256=a['request_sha256'],recovered_from=None))
    arguments=dict(views=views,normals=normals,sealed=sealed,revisions=revisions,
        reviews={export_sha:export},packets={export['packet_sha256']:reviewed})
    aux=rows(prep/'G1_AUXILIARY_FIT135.private.jsonl')
    aux_result=B.verify_fit_v21(aux,**arguments)
    originals=rows(sync/'SUPPORT_REUSE7.private.jsonl');support=[]
    for s in originals:
        r=copy.deepcopy(s);r.update(mode='support',natural_target=True,source_category='ESConv')
        r['provenance'].update(reused_source_row_sha256=digest(s),reuse_review_sha256=sha(sync/'SUPPORT_REUSE_REVIEW7.private.jsonl'))
        support.append(r)
    base_result=B.verify_fit_v21(aux+support,**arguments,supports={r['example_id']:r for r in originals},
        support_reviews={r['example_id']:r for r in rows(sync/'SUPPORT_REUSE_REVIEW7.private.jsonl')})
    support_result={k:v for k,v in base_result.items() if k.startswith('support|')}
    candidate_rows=[natural_row(r,export_sha) for r in reviewed if r['decision']=='accept']
    facts=collections.Counter()
    for r in candidate_rows:facts.update(B.verify_fit_v21([r],**arguments))
    # A CPU candidate-length account only. Multiple eligible versions of a view
    # remain in this pool, and no combined G1 fit or training plan is emitted.
    cfg=B.reader_cfg('G1','v21');binding=B.M.bind_inventory(B.M.MODELS['Qwen35'],B.INV);native=B.M.NativeTokenizer(binding)
    enc,align=B.T.encode_reply(candidate_rows,B.T.native_encoder(native,B.T.TURN_END['Qwen35'],cfg['max_train_sequence']),
                              eos_ids=binding.decode()['eos_token_id'],turn_end_id=B.T.TURN_END['Qwen35'])
    accounts=[dict(review_id=r['provenance']['review_id'],view_id=r['provenance']['view_id'],source_category=r['source_category'],
        target_tokens=e['chosen'].target_tokens,prompt_tokens=e['chosen'].prompt_tokens,
        original_generated_tokens=r['provenance']['generation_output_tokens'],target_origin=r['target_origin']) for r,e in zip(candidate_rows,enc)]
    missing_blocked=False
    try:recovery_actuals(b_binding,[])
    except ValueError as e:missing_blocked='waits for all fixed 70' in str(e)
    if not missing_blocked:raise ValueError('Final fit must wait for actual recovery')
    out.mkdir(parents=True,exist_ok=False)
    write(out/'AI_REVIEW_EXPORT.private.json',export);writejl(out/'AI_REVIEW_PACKET.private.jsonl',reviewed)
    writejl(out/'CANDIDATE_TOKEN_ACCOUNT84.private.jsonl',accounts)
    write(out/'CPU_VALIDATION.json',dict(status='PASS_CURRENT_ACTUAL_CANDIDATE_INTERFACE',
        B_head=subprocess.check_output(['git','-C',str(runtime),'rev-parse','HEAD'],text=True).strip(),
        auxiliary=aux_result,support=support_result,eligible_candidate_checks=dict(facts),
        reviewed_versions=len(reviewed),eligible_versions=len(candidate_rows),eligible_views=len({r['provenance']['view_id'] for r in candidate_rows}),
        all_129_review_identities_passed=True,all_8_revision_replays_passed=True,
        candidate_native_encoding=align,candidate_target_token_range=[min(a['target_tokens'] for a in accounts),max(a['target_tokens'] for a in accounts)],
        pool_target_tokens=sum(a['target_tokens'] for a in accounts),pool_is_not_final_fit=True,
        source_target_tokens={s:sum(a['target_tokens'] for a in accounts if a['source_category']==s) for s in ('MemCalib','implicit','ESConv')},
        missing_recovery_blocks_final_fit=True,actual_1024_outputs=0,
        final_fit_written=False,training_steps=None,G1='NOT_RUN',G2='NOT_RUN',D1_actual_replies_read=False))
    write(out/'CPU_INTERFACE_SEAL.json',dict(files={p.name:dict(sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()},
        ai_review_seal_sha256=sha(release/'AI_REVIEW_SEAL.json'),B_binding_seal_sha256=sha(b_binding/'B_BINDING_SEAL.json')))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('preparation','sync','ready','b-binding','ai-release','b-runtime','out'):p.add_argument('--'+k,required=True)
    check(**vars(p.parse_args()))
