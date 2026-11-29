#!/usr/bin/env python3
"""Real-source CPU request/transport check, explicitly NOT model capability."""
import argparse,json,os,subprocess,sys,time
from collections.abc import Mapping
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import digest,text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.data.valid_state import VERSION,empty_state,writer_messages,apply_delta,render_state,save_snapshot
from metacom_pm.need_aware.evaluation.state_seal import read_material,jl
from metacom_pm.need_aware.evaluation.state_v1 import POLICY,route_contract


def run(a):
    os.umask(0o077);start=time.monotonic();root=Path(a.material);out=Path(a.out)
    if out.exists():raise FileExistsError('preserve prior CPU receipt')
    units,cells,specs=read_material(root)
    from transformers import AutoTokenizer
    tokenizer=AutoTokenizer.from_pretrained(a.tokenizer,local_files_only=True)
    count=lambda s:len(tokenizer.encode(s,add_special_tokens=False))
    banks={x['bank_id']:x for x in jl(root/'runtime/banks.private.jsonl')}
    records={k:jl(root/'runtime'/v['history_file']) for k,v in banks.items()}
    forbidden={'correct_answer','incorrect_answers','persona','who','official_reference_candidate','personal_fact_references','task_specific_goal','requirements','prohibitions','category','expected_review'}
    def walk(x):
        if isinstance(x,dict):
            if set(x)&forbidden:raise ValueError('evaluation fields in runtime')
            for v in x.values():walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    for p in (root/'runtime').rglob('*.jsonl'):
        for r in jl(p):walk(r)
    for key,rr in records.items():
        b=banks[key];assert len(rr)==b['records'] and sha_file(root/'runtime'/b['history_file'])==b['history_sha256']
        assert len({r['source_id'] for r in rr})==len(rr)
        for r in rr:
            assert r['speaker'] in ('user','assistant') and r['owner_id']==b['owner'] and r['order']<b['cutoff']
            assert text_hash(r['original_text'])==r['original_text_sha256']
    initial=jl(root/'runtime/writer_initial.private.jsonl');wire=[];covered=Counter()
    for w in initial:
        b=banks[w['bank_id']];rr={r['source_id']:r for r in records[w['bank_id']]};chunk=[rr[r['source_id']] for r in w['legal_user_records']]
        for r in chunk:covered[(w['bank_id'],r['source_id'])]+=1
        messages=writer_messages(empty_state(b['owner'],b['history_family']),chunk)
        encoded=tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
        ids=encoded['input_ids'] if isinstance(encoded,Mapping) else encoded
        if not ids or not isinstance(ids[0],int):raise ValueError('unexpected tokenizer output shape')
        n=len(ids)
        if n>w['input_cap']:raise ValueError('real-source writer prefix cannot fit')
        wire.append(dict(blueprint_id=w['request_blueprint_id'],messages_sha256=digest(messages),
            tokens_with_empty_previous_state=n,not_final_model_request=True,reason='previous state requires actual authorized model output'))
    expected={(k,r['source_id']) for k,rs in records.items() for r in rs if r['speaker']=='user'}
    assert set(covered)==expected and all(v==1 for v in covered.values())
    for c in cells.values():
        u=units[c['task_id']];assert c['owner']==u['owner'] and c['history_family']==u['history_family']
        assert (c['task_id'],c['turn']) in specs
        for action in ('STOP','MS','RS','MS_RS'):route_contract(c['arm'],action)
    # A real withdrawal source becomes a CPU transport tombstone, not a model result.
    audits=jl(root/'evaluation/source_audit.private.jsonl');target=next(t for t in jl(root/'evaluation/state_fidelity_targets.private.jsonl') if any(x['target_id']==t['target_id'] and x['classification']=='withdrawal' for x in audits))
    r=target['source_record'];b=banks[target['bank_id']]
    s=empty_state(b['owner'],b['history_family'],origin='cpu_contract_probe')
    op=dict(op='retract',entry_id='cpu-source-transport-only',subject=dict(type='self',entity=b['owner']),slot='withdrawn-topic',evidence=[dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],char_start=0,char_end=len(r['original_text']),quote=r['original_text'])])
    d=dict(protocol=VERSION,owner=s['owner'],history_family=s['history_family'],previous_sha256=s['snapshot_sha256'],cutoff=b['cutoff'],origin=s['origin'],request_sha256='cpu-contract-probe-not-model',operations=[op])
    s=apply_delta(s,d,{r['source_id']:r});visible=render_state(s,count_tokens=count,allow_cpu_probe=True)
    assert r['original_text'] not in visible and 'withdrawn' in visible
    out.mkdir(parents=True);save_snapshot(out/'cpu_probe_snapshot.private.json',s)
    subprocess.run([sys.executable,'-B','-c','import json,sys; from metacom_pm.need_aware.data.valid_state import verify_snapshot; verify_snapshot(json.load(open(sys.argv[1])))',str(out/'cpu_probe_snapshot.private.json')],check=True)
    (out/'writer_wire_prefix_checks.private.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in wire))
    receipt=dict(protocol='naa-state-cpu-receipt-v1',result_kind='cpu_source_contract_check',model_capability_claim=False,
        material_freeze_sha256=sha_file(root/'FREEZE.json'),policy_sha256=digest(POLICY),units=len(units),planned_terminals=len(cells),
        banks=len(banks),legal_records=sum(map(len,records.values())),writer_user_sources_checked=len(expected),initial_writer_wire_checks=len(wire),
        max_native_writer_tokens_with_empty_state=max(w['tokens_with_empty_previous_state'] for w in wire),
        actual_new_model_calls=0,actual_model_states=0,gpu_seconds=0,
        source_backed_cpu_tombstone_reloaded_in_separate_process=True,model_cross_process_ability_tested=False,
        elapsed_cpu_wall_s=time.monotonic()-start,code_files_sha256={str(p):sha_file(p) for p in [Path('project/src/metacom_pm/need_aware/data/valid_state.py'),Path('project/src/metacom_pm/need_aware/evaluation/state_v1.py'),Path('project/src/metacom_pm/need_aware/evaluation/state_seal.py'),Path(__file__)]})
    (out/'CPU_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('material','tokenizer','out'):p.add_argument('--'+k,required=True)
    run(p.parse_args())
