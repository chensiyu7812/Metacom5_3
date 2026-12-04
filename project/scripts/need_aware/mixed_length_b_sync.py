#!/usr/bin/env python3
"""Bind B's independently versioned L1024 runtime to A's exact frozen 70 slots."""
import argparse
import json
from pathlib import Path
import shutil

from mixed_ai_admission import load_originals
from mixed_supervision_prepare import digest, rows, sha, write, writejl


def bind(ready, b_handoff, out):
    ready,b_handoff,out=map(Path,(ready,b_handoff,out))
    actual=load_originals(ready); h=json.loads(b_handoff.read_text())
    original={r['old_request_sha256']:r for r in rows(ready/'LENGTH_RECOVERY70.private.jsonl')}
    mp=Path(h['fixed_requests']['map']['path']);root=mp.parent
    files=dict(requests50=root/'requests.private.jsonl',requests20=root/'h3/H3_LENGTH_RECOVERY_REQUESTS.private.jsonl',
               recovery_map=mp,dev104=root.parent/'d1k_dev104/requests.private.jsonl')
    hashes=dict(requests50=h['fixed_requests']['L1']['requests_sha256'],requests20=h['fixed_requests']['L2']['requests_sha256'],
                recovery_map=h['fixed_requests']['map']['sha256'],dev104=h['fixed_requests']['D1_1024']['requests_sha256'])
    for name,path in files.items():
        if sha(path)!=hashes[name]:raise ValueError('B input changed: '+name)
    requests={r['request_sha256']:r for name in ('requests50','requests20') for r in rows(files[name])}
    maps=rows(mp)
    if len(maps)!=70 or {m['original_request_sha256'] for m in maps}!=set(original) or len(requests)!=70:
        raise ValueError('B recovery slots differ from the fixed 70')
    bound=[]
    for m in maps:
        old=actual[m['original_request_sha256']];a=original[m['original_request_sha256']]
        new=requests[m['new_request_sha256']];req=old['generation_request']
        expected=dict(req['decode'],max_new_tokens=1024)
        if new['messages']!=req['messages'] or new['decode']!=expected or m['original_output_sha256']!=old['output_sha256']:
            raise ValueError('B changed model-visible input/decode or original output identity')
        if m['view_id']!=old['view_id'] or m['arm']!=old['arm'] or old['finish_reason']!='length':
            raise ValueError('B changed view/arm/selection')
        if m['model']=='Qwen35':
            if new['input_ids']!=req['input_ids'] or new['g_id']!=req['g_id']:
                raise ValueError('B changed native IDs or model binding')
            expected_sha='naareq:'+digest(dict(version='naa-request-v1',g_id=new['g_id'],messages=new['messages'],input_ids=new['input_ids'],decode=new['decode']))
        else:
            if new['teacher']!=req['teacher']:raise ValueError('B changed teacher')
            expected_sha='naa-h3:'+digest(dict(protocol=new['protocol'],messages=new['messages'],decode=new['decode'],teacher=new['teacher']['teacher_commit']))
        if new['request_sha256']!=expected_sha:raise ValueError('B request hash mismatch')
        bound.append(dict(a,A_prebinding_request_sha256=a['new_request_sha256'],new_request_sha256=m['new_request_sha256'],
                          B_mapping=m,model_visible_parity=True))
    adev={r['logical_id']:r for r in rows(ready/'DEV104_1024.requests.private.jsonl')}
    bdev=rows(files['dev104'])
    if len(bdev)!=208 or len({r['request_sha256'] for r in bdev})!=104:raise ValueError('Dev104 aliases changed')
    for r in bdev:
        a=adev[r['logical_id']]
        if any(r[k]!=a[k] for k in ('messages','input_ids','g_id','decode','request_sha256')):
            raise ValueError('Development INPUTS mismatch')
    out.mkdir(parents=True,exist_ok=False)
    writejl(out/'B_LENGTH_RECOVERY70.private.jsonl',sorted(bound,key=lambda r:r['recovery_id']))
    for name,path in files.items():shutil.copyfile(path,out/(name+'.private.jsonl'))
    write(out/'B_INTERFACE_PARITY.json',dict(B_execution_sha=h['execution_sha'],B_handoff_sha256=sha(b_handoff),
        recovery_slots=70,only_model_visible_change='max_new_tokens 384 -> 1024',normal_stops_excluded=217,
        B_request_tag_changes='independent logical_id / arm :L1024; 27B recovery protocol identity',
        dev_logical_inputs_equal=208,dev_physical_requests=104,D1_actual_replies_read=False,
        status='CPU_SYNC_ONLY_WAITING_B_ACTUAL_RECOVERY',A_ready_seal_sha256=sha(ready/'LENGTH_RECOVERY_READY_SEAL.json')))
    write(out/'B_BINDING_SEAL.json',dict(files={p.name:dict(sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()}))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('ready','b-handoff','out'):p.add_argument('--'+k,required=True)
    bind(**vars(p.parse_args()))
