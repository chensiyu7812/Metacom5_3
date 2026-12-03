#!/usr/bin/env python3
"""Validate the actual B CPU materialization against the immutable A release."""
import argparse
import collections
import importlib.util
import json
from pathlib import Path
import sys

from mixed_final_interface import verify_preparation
from mixed_supervision_prepare import digest, rows, sha, write, writejl


def validate(preparation, sync, b_runtime, old_open_requests):
    prep, sync, b_runtime = map(Path,(preparation,sync,b_runtime))
    verify_preparation(prep)
    original = {r['view_id']:r for r in rows(prep/'DEVELOPMENT_RUNTIME44.private.jsonl')}
    actual = rows(sync/'COMPLEX_DEV44.runtime.private.jsonl')
    for r in actual:
        o=original[r['task_id']]
        assert r['messages_by_representation']==dict(raw=o['R0_messages'],meta=o['R1_messages'])
        assert r['provenance']==o['provenance']
        assert not {'chosen','reference','gold','necessary_behavior','state_notes','guidance'} & r.keys()
    designs={(r['view_id'],'guide:'+r['arm']):r for r in rows(prep/'CANDIDATE_REQUEST_DESIGN96.private.jsonl')}
    candidate=rows(sync/'candidate96_cpu/requests.private.jsonl')
    assert len(candidate)==96 and len({r['request_sha256'] for r in candidate})==96
    for r in candidate:
        d=designs[r['task_id'],r['arm']]
        assert r['status']=='ready' and r['messages']==d['messages'] and r['decode']==d['decode']
        assert len(r['input_ids'])==d['input_tokens']
    dev=rows(sync/'dev104_cpu/requests.private.jsonl')
    assert len(dev)==208 and all(r['status']=='ready' for r in dev)
    old={(r['task_id'],r['arm']):r for r in rows(old_open_requests)}
    for r in dev:
        key=r['task_id'],r['arm']
        if key in old:
            assert all(r[k]==old[key][k] for k in ('messages','input_ids','decode'))
    assert len(old)==120
    sys.path.insert(0,str(b_runtime/'project/src'))
    spec=importlib.util.spec_from_file_location('b_cpu',b_runtime/'project/scripts/need_aware/resource_learning_run.py')
    B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
    aux=rows(sync/'G1_AUXILIARY_FIT135.private.jsonl');support=rows(sync/'SUPPORT_REUSE7.private.jsonl')
    assert sha(sync/'G1_AUXILIARY_FIT135.private.jsonl')==sha(prep/'G1_AUXILIARY_FIT135.private.jsonl')
    for r in support:r['mode']='support';r['source_category']='ESConv'
    cfg=B.reader_cfg('G1','v21');binding=B.M.bind_inventory(B.M.MODELS['Qwen35'],B.INV)
    native=B.M.NativeTokenizer(binding)
    encode=B.T.native_encoder(native,B.T.TURN_END['Qwen35'],cfg['max_train_sequence'])
    account=[]
    for r in aux+support:
        e=encode(r['messages'],r['chosen'])
        account.append(dict(example_id=r['example_id'],mode=r['mode'],source=r['source_category'],
                            prompt_tokens=e.prompt_tokens,target_tokens=e.target_tokens,sequence_tokens=len(e.input_ids)))
    by=collections.defaultdict(collections.Counter)
    source=collections.defaultdict(collections.Counter)
    for r in account:
        by[r['mode']].update(rows=1,prompt_tokens=r['prompt_tokens'],target_tokens=r['target_tokens'])
        source[r['source']].update(rows=1,prompt_tokens=r['prompt_tokens'],target_tokens=r['target_tokens'])
    assert sum(r['target_tokens'] for r in account[:135])==4141
    writejl(sync/'AUXILIARY_AND_SUPPORT_TOKEN_ACCOUNT.private.jsonl',account)
    write(sync/'CPU_VALIDATION.json',dict(status='PASS',B_existing_runtime_head=B.git('rev-parse','HEAD'),
         auxiliary_bytes_unchanged=True,auxiliary_rows=135,atom_rows=103,state_behavior_qa_rows=32,
         auxiliary_target_tokens=4141,new_human_admitted_natural_rows=0,new_human_admitted_natural_target_tokens=0,
         support_rows=7,support_target_tokens=sum(x['target_tokens'] for x in account[135:]),
         tokens_by_mode={k:dict(v) for k,v in by.items()},tokens_by_source={k:dict(v) for k,v in source.items()},
         development=dict(complex44_messages_and_provenance_unchanged=True,old60_native_inputs_decode_unchanged=True,
                          tasks=104,logical_requests_per_model=208,physical_requests_per_model=104,reference_exported=False),
         candidate=dict(views=48,H0=48,H2=48,H1=0,H3=0,frozen_messages_decode_and_native_tokens_match=True,
                        physical_requests=96,actual_calls=0,total_input_tokens=sum(len(r['input_ids']) for r in candidate)),
         G1='NOT_RUN_NO_FINAL_FIT',G2='NOT_RUN',GPU=False,model_calls=0,formal_data_opened=False))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('preparation','sync','b-runtime','old-open-requests'):p.add_argument('--'+k,required=True)
    validate(**vars(p.parse_args()))
