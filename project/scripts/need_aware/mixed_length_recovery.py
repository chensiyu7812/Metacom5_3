#!/usr/bin/env python3
"""Freeze the researcher-selected 38 + 20 + 12 length recovery requests.

CPU only. Reads fit-side original seals and frozen development INPUTS only.
No D1 responses, references, weights, inference or training are accessed.
"""
import argparse
import copy
import json
from pathlib import Path
from collections import Counter

from mixed_final_fit import sealed_files
from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl


def qwen_request(r):
    q=copy.deepcopy(r)
    if q['decode']['max_new_tokens']!=384:
        raise ValueError('Expected original 384 request')
    q['decode']['max_new_tokens']=1024
    q['request_sha256']='naareq:'+digest(dict(version='naa-request-v1',g_id=q['g_id'],
        messages=q['messages'],input_ids=q['input_ids'],decode=q['decode']))
    q['versions']=dict(q['versions'],max_new_tokens=1024)
    if len(q['input_ids'])+1024>q['capacity']['backend_cap']:
        raise ValueError('1024 request exceeds original backend capacity')
    return q


def h3_request(r):
    q=copy.deepcopy(r)
    if q['decode']['max_new_tokens']!=384:raise ValueError('Expected 384 H3 request')
    q['decode']['max_new_tokens']=1024
    q['request_sha256']='naa-h3:'+digest(dict(protocol=q['protocol'],messages=q['messages'],
        decode=q['decode'],teacher=q['teacher']['teacher_commit']))
    return q


def build(guidance_seal,h3_seal,e1_seal,dev_inputs,out):
    out=Path(out); selected=[]; excluded=[]; new9=[]; new27=[]; originals=[]; seals={}
    for category,seal_path in [('GUIDANCE_9B',guidance_seal),('GUIDANCE_27B',h3_seal),('E1_9B',e1_seal)]:
        seal_path=Path(seal_path);files=sealed_files(seal_path);seals[category]=dict(path=str(seal_path),sha256=sha(seal_path))
        h3=category=='GUIDANCE_27B'
        if h3:
            reqs=rows(files['manifest/H3_REQUESTS.private.jsonl'])
            preds=rows(files['run/H3_OUTPUTS.private.jsonl']); tokens={r['request_sha256']:r['completion_tokens'] for r in preds}
        else:
            reqs=rows(files['manifest/requests.private.jsonl'])
            preds=[r for name,p in files.items() if name.startswith('export/predictions.') for r in rows(p) if r['status']=='completed']
            tokens={r['request_sha256']:r['output_tokens'] for name,p in files.items() if 'LEDGER.' in name for r in rows(p) if r.get('event')=='ATTEMPT_RESULT'}
        by={r['request_sha256']:r for r in reqs if r.get('request_sha256')}
        for p in preds:
            if h3 and p['status']!='ok':continue
            req=by[p['request_sha256']];finish=p['finish'] if h3 else p['finish_reason']
            view=p['view_id'] if h3 else p['task_id'];arm='guide:H3' if h3 else p['arm']
            ident=dict(category=category,view_id=view,arm=arm,old_request_sha256=p['request_sha256'],
                       old_output_sha256=textsha(p['output']),old_finish=finish,old_output_tokens=tokens[p['request_sha256']],
                       messages_sha256=digest(req['messages']),source_seal_sha256=sha(seal_path))
            originals.append(dict(ident,output=p['output'],request=req))
            if finish!='length':excluded.append(ident);continue
            if tokens[p['request_sha256']]!=384:raise ValueError('Selected length stop did not reach 384')
            new=h3_request(req) if h3 else qwen_request(req)
            # The model-visible change is exactly the upper output length.
            assert new['messages']==req['messages']
            assert {k:v for k,v in new['decode'].items() if k!='max_new_tokens'}=={k:v for k,v in req['decode'].items() if k!='max_new_tokens'}
            if not h3:assert new['input_ids']==req['input_ids'] and new['g_id']==req['g_id']
            else:assert new['teacher']==req['teacher']
            selected.append(dict(ident,recovery_id='LR%02d'%(len(selected)+1),new_request_sha256=new['request_sha256'],
                                 new_max_new_tokens=1024,max_attempts=1,retry_allowed=False))
            (new27 if h3 else new9).append(new)
    counts=Counter(r['category'] for r in selected)
    if counts!=dict(GUIDANCE_9B=38,GUIDANCE_27B=20,E1_9B=12) or len(excluded)!=217 or len(originals)!=287:
        raise ValueError('Selection differs from researcher-fixed 70/217/287 denominators: '+str(counts))
    if len({r['new_request_sha256'] for r in selected})!=70:raise ValueError('Duplicate recovery requests')
    dev=rows(dev_inputs)
    if len(dev)!=208 or len({r['task_id'] for r in dev})!=104:raise ValueError('Frozen 104 development inputs required')
    newdev=[qwen_request(r) for r in dev]
    if len({r['request_sha256'] for r in newdev})!=104:raise ValueError('Dev R0/R1 physical aliases changed')
    out.mkdir(parents=True,exist_ok=False);b=out/'for_b';b.mkdir()
    writejl(b/'LENGTH_RECOVERY70.private.jsonl',selected)
    writejl(b/'QWEN9B_RECOVERY50.requests.private.jsonl',new9)
    writejl(b/'H3_RECOVERY20.requests.private.jsonl',new27)
    writejl(b/'EXCLUDED_NORMAL_STOP217.private.jsonl',excluded)
    writejl(b/'DEV104_1024.requests.private.jsonl',newdev)
    writejl(out/'ORIGINALS287.private.jsonl',originals)
    write(b/'INTERFACE.json',dict(schema='naa-v21-length-recovery-ready-v1',date_jst='2026-12-04',
         source_seals=seals,selection_counts=dict(counts),calls_cap=70,one_attempt_per_record=True,
         normal_stop_excluded=217,new_output_cap=1024,only_model_visible_change='decode.max_new_tokens',
         original_messages_evidence_model_other_decode_unchanged=True,original_results_preserved=True,
         inference_executor='B only',A_GPU_calls=0,actual_recovery_outputs=0,
         main_eval=dict(frozen_views=104,logical_requests=208,physical_per_model=104,G0_max_new_tokens=1024,G1_max_new_tokens=1024,
                        D1_384_results_preserved=True,D1_outputs_read_by_A=False,fit_freeze_before_any_D1_response_access=True),
         admission=dict(AI_verified_natural_allowed=True,human_judgement=False,actual_human_records_separate=True,
                        require_source_behavior_fact_completeness_checks=True,one_natural_target_per_view=True,
                        prefer_complete_unmodified_actual_output=True,existing_revisions_preserved=8),
         G1='NOT_RUN_WAITING_RECOVERY_ANALYSIS_FINAL_FIT',G2='NOT_RUN',
         files={p.name:dict(sha256=sha(p)) for p in sorted(b.iterdir()) if p.is_file()}))
    write(b/'LENGTH_RECOVERY_READY_SEAL.json',dict(schema='naa-v21-length-recovery-ready-seal-v1',
         files={p.name:dict(sha256=sha(p)) for p in sorted(b.iterdir()) if p.is_file()},source_seals=seals,
         code_sha256=sha(Path(__file__)),D1_actual_replies_read=False))
    print(json.dumps(dict(counts=dict(counts),excluded=len(excluded),seal_sha256=sha(b/'LENGTH_RECOVERY_READY_SEAL.json'))))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('guidance-seal','h3-seal','e1-seal','dev-inputs','out'):p.add_argument('--'+k,required=True)
    build(**vars(p.parse_args()))
