#!/usr/bin/env python3
"""One bounded CPU continuation of the fixed 5,000 candidates.

Reuse caches, B's materializer, the real sealed screen, the completed first500
finite audit, and the same compiler. No new sampling, generation or training.
The shell caller must supply a wall deadline. Incomplete phase2 stops pending.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

import resource_learning_run as B
from metacom_pm.need_aware.agent.retrieval import BGEEncoder, EmbeddingCache, RetrievalSpec
from metacom_pm.need_aware.data.personamem import sha_file, write_json
from metacom_pm.need_aware.data.resource_learning import jsonl, new_output
from metacom_pm.need_aware.data.resource_scale_scope import build
from metacom_pm.need_aware.data.resource_scale_screen import receive, compile_pairs, verify_package
from metacom_pm.need_aware.memory.writer import StoreCache, WRITER_VERSION
from metacom_pm.need_aware.runtime.authorization import manifest_sha256
from metacom_pm.need_aware.runtime.ledger import Ledger


def run(root, b_root, encoder_path, out, threads=4):
    start=time.monotonic();root=Path(root);b_root=Path(b_root);out=new_output(out)
    prepared=root/'scale5000_v1';verify_package(prepared)
    inv=json.loads((root/'full_scope_cache_inventory_v2.json').read_text())
    spec=RetrievalSpec(backend='dense',unit_filter='all')
    caches=[EmbeddingCache(p,spec.dense_model) for p in inv['reuse_caches']]
    fresh=EmbeddingCache(out/'new_embeddings',spec.dense_model)
    stores=StoreCache(prepared/'store_root/stores');seen=set();encoder=None;added=[];reused=0
    for row in jsonl(prepared/'store_root'/f'task_stores.{WRITER_VERSION}.jsonl'):
        sid=row['store_id']
        if sid in seen:continue
        seen.add(sid);store=stores.get(sid)
        if any(c.load(store) is not None for c in caches):reused+=1;continue
        if encoder is None:encoder=BGEEncoder(encoder_path,threads=threads)
        fresh.get_or_build(store,store.units,encoder)
        added.append(dict(store_id=sid,owner_id=store.owner_id,units=len(store.units),sha256=sha_file(fresh.path_for(store))))
        write_json(out/'CACHE_PROGRESS.json',dict(new=len(added),reused=reused,cpu_wall_seconds=time.monotonic()-start))
    write_json(out/'CACHE_COMPLETION.json',dict(reused=reused,new=len(added),records=added,cpu_only=True))
    material=out/'native_all'
    build(prepared,root/'scale_retrieval_v1/query_vectors.private.jsonl',inv['reuse_caches']+[str(out/'new_embeddings')],material,B.deploy_counter(),scope='all')
    # First500's actual evidence and lengths must survive expansion unchanged.
    for condition in ('C','Cn','R'):
        old=jsonl(root/f'scale_native_first500_v1/{condition}.private.jsonl')
        new=jsonl(material/f'{condition}.private.jsonl')[:500]
        keys=('task_id','messages','messages_sha256','source_ids','reference_source_ids','reference_complete','original_target_allowed','native','native_evidence_tokens')
        assert len(old)==len(new)==500
        assert all(all(a[k]==b[k] for k in keys) for a,b in zip(old,new))
    # Read only a completed handoff; never inspect or supervise active GPU work.
    phase2=b_root/'screen/runs/phase2/model'
    segments=sorted(phase2.glob('LEDGER.*.jsonl'))
    if not segments:
        write_json(out/'RESULT.json',dict(status='WAITING_SEALED_PHASE2',material_ready=True));return
    last_lines=segments[-1].read_bytes().splitlines()
    try:last=json.loads(last_lines[-1])
    except (IndexError,json.JSONDecodeError):last={}
    if last.get('event')!='RUN_SUMMARY' or last.get('status')!='FINISHED' or last.get('pending_logical'):
        write_json(out/'RESULT.json',dict(status='WAITING_SEALED_PHASE2',material_ready=True));return
    snapshot=out/'phase2_input';snapshot.mkdir();model=snapshot/'model';model.mkdir()
    for src in segments:
        before=sha_file(src);shutil.copyfile(src,model/src.name)
        assert before==sha_file(src)==sha_file(model/src.name)
    manifest_source=b_root/'screen/phase2_remaining/MANIFEST.json'
    shutil.copyfile(manifest_source,snapshot/'RUN_MANIFEST.json')
    manifest=json.loads((snapshot/'RUN_MANIFEST.json').read_text())
    assert manifest['requests_sha256']==sha_file(prepared/'screen/requests.remaining.private.jsonl')
    ledger=Ledger(model,manifest_sha256=manifest_sha256(manifest))
    assert not ledger.torn_tail_seen and len(ledger.completed())==9000
    assert ledger.events[-1]['status']=='FINISHED' and not ledger.events[-1]['pending_logical']
    write_json(snapshot/'RECEIPT.json',dict(hash_chain_verified=True,completed=9000,physical_calls=ledger.physical_calls(),gpu_seconds=ledger.gpu_seconds(),source=str(phase2)))
    write_json(snapshot/'MANIFEST.json',dict(artifacts={str(p.relative_to(snapshot)):sha_file(p) for p in snapshot.rglob('*') if p.is_file()}))
    scored=out/'scores'
    receive(prepared,[root/'first500_observed_inputs_v1/model/LEDGER.001.jsonl',*sorted(model.glob('LEDGER.*.jsonl'))],scored)
    first=jsonl(root/'first500_observed_scores_v1/screen_scores.private.jsonl')[:500]
    assert jsonl(scored/'screen_scores.private.jsonl')[:500]==first
    audit_path=root/'first500_post_screen_audit_v2/AUDIT.private.json'
    audit=json.loads(audit_path.read_text())
    audit.update(screen_scores_manifest_sha256=sha_file(scored/'MANIFEST.json'),
        material_scope_manifest_sha256=sha_file(material/'MANIFEST.json'),
        review_scope='Completed first500 finite review reused unchanged; remaining4500 not manually certified',
        reused_first500_audit_sha256=sha_file(audit_path),first500_results_and_delivered_material_unchanged=True)
    write_json(out/'POST_SCREEN_AUDIT_REBOUND.private.json',audit)
    fit=out/'matched_fit'
    summary=compile_pairs(prepared,material,scored,out/'POST_SCREEN_AUDIT_REBOUND.private.json',fit,
        supplements=root/'scale_supplements_B_native_v1',pre_screen_audit=root/'scale_source_audit_v1/AUDIT.private.json',scope='all')
    for method in ('G1','Gclean'):
        check=out/(method+'.check.json')
        subprocess.run([sys.executable,str(Path(__file__).with_name('resource_learning_run.py')),'check-reader',
            '--fit',str(fit/(method+'.fit.jsonl')),'--store-root',str(prepared/'store_root'),
            '--tasks',str(prepared/'runtime/tasks.natural.jsonl'),'--forbidden-owners',str(root/'reuse_release_v2/forbidden_owners.txt'),
            '--max-seq','12000','--out',str(check)],check=True)
        result=json.loads(check.read_text())
        assert result['over_cap_refused']==0 and result['encoded']==summary['actual_total_training_rows']
        assert result['time_bound']['tokens_per_arm']==2*summary['training_tokens'][method]
    write_json(out/'RESULT.json',dict(status='COMPILED_ACTUAL_FULL_SCREEN',summary=summary,
        cpu_wall_seconds=time.monotonic()-start,new_gpu_seconds=0,training_executed=False,formal_test_opened=False))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('root','b-root','encoder-path','out'):p.add_argument('--'+name,required=True)
    p.add_argument('--threads',type=int,default=4)
    run(**vars(p.parse_args()))
