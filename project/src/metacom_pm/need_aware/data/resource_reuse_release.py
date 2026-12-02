"""Admit inspected source replies to the existing B contract, without inference.

Reviews are explicit input artifacts. No sampled pass is extrapolated to PrefEval;
the prior repaired PersonaMem batch retains its prior admission except audit holds.
"""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from .contracts import digest
from .personamem import sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output


def choose_rows(legacy,prefeval,esconv,review):
    admitted=[];quarantine=[]
    pf={r['example_id']:r for r in review['prefeval']}
    lg={r['example_id']:r for r in review['legacy']}
    if not set(pf)<=set(r['example_id'] for r in prefeval):raise ValueError('unknown PrefEval review id')
    if not set(lg)<=set(r['example_id'] for r in legacy):raise ValueError('unknown legacy review id')
    for source,rows in [('legacy',legacy),('prefeval',prefeval),('esconv',esconv)]:
        for original in rows:
            r=deepcopy(original)
            if r['split']!='fit':raise ValueError('non-fit row')
            if source=='prefeval' and pf.get(r['example_id'],{}).get('status')!='accept':
                quarantine.append(dict(example_id=r['example_id'],source=source,reason=pf.get(r['example_id'],{}).get('reason','not sampled; batch semantic audit failed')));continue
            if source=='legacy' and lg.get(r['example_id'],{}).get('status')=='hold':
                quarantine.append(dict(example_id=r['example_id'],source=source,reason=lg[r['example_id']]['reason']));continue
            if source=='esconv' and (r['source_type']!='L3' or r['target_origin']!='ESConv_original_human'):
                raise ValueError('only original human ESConv supplemental rows allowed')
            r['rejected']=[];r['pair_mask']=False;r['training_eligible']=True
            r['g0_self_distilled']=False
            r['verification']=dict(r['verification'],accepted=True,
                reuse_basis='bounded per-row audit' if source=='prefeval' else 'existing repaired source target plus program checks and bounded batch audit' if source=='legacy' else 'existing original human supplemental target',
                independent_human=False,all_rows_semantically_audited=source=='prefeval',scope='pilot natural SFT; not expert gold or scientific result')
            r['reuse_source']=source
            admitted.append(r)
    ids=[r['example_id'] for r in admitted]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate example ids')
    return admitted,quarantine


def release(prepared,old_root,review_path,out):
    prepared=Path(prepared);old_root=Path(old_root);out=new_output(out)
    manifest=json.loads((prepared/'data_manifest.json').read_text())
    for p,h in manifest['artifacts'].items():
        if sha_file(prepared/p)!=h:raise ValueError('prepared artifact changed: '+p)
    review=json.loads(Path(review_path).read_text())
    for filename,h in review['reviewed_artifact_hashes'].items():
        if sha_file(prepared/filename)!=h:raise ValueError('review input changed: '+filename)
    esconv=[r for r in jsonl(old_root/'handoff_v2/training/training_fit.jsonl') if r['source_type']=='L3']
    legacy=jsonl(prepared/'legacy_sft.filtered.jsonl');pf=jsonl(prepared/'prefeval_sft.filtered.jsonl')
    fit,quarantine=choose_rows(legacy,pf,esconv,review)
    protected=json.loads((old_root/'census_v4/splits.json').read_text())['groups']
    families=set().union(*(protected[x] for x in ['diag','select','tune']))
    lineage=jsonl(old_root/'census_v4/row_lineage.private.jsonl')
    owners={r['owner_id'] for r in lineage if r['family_id'] in families or r['source_status']!='available'}
    owners.update(r['owner_id'] for r in jsonl(old_root/'handoff_v2/evaluation/training_tune_private.jsonl'))
    for r in fit:
        if r['owner_id'] in owners or r['source_family'] in families:raise ValueError('frozen family leak')
        if r['native']['max_sequence_tokens']>12000:raise ValueError('over cap')
    (out/'forbidden_owners.txt').write_text('\n'.join(sorted(owners))+'\n')
    write_json(out/'forbidden_families.json',sorted(families))
    write_jsonl(out/'train_fit.jsonl',fit)
    write_jsonl(out/'memory_core_fit.jsonl',[r for r in fit if r['reuse_source']!='esconv'])
    write_jsonl(out/'quarantine.jsonl',quarantine)
    write_json(out/'BOUNDED_REVIEW.json',review)
    # Keep existing B tasks/stores renderable; no alternative renderer or trainer.
    admitted_ids={r['example_id'] for r in fit}
    tasks=[r for r in jsonl(prepared/'runtime_legacy/tasks.jsonl') if r['task_id'] in admitted_ids]
    write_jsonl(out/'runtime_fit/tasks.jsonl',tasks)
    for t in tasks:
        rel=t['history_ref'];p=out/'runtime_fit'/rel;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes((prepared/'runtime_legacy'/rel).read_bytes())
    generation=jsonl(prepared/'generation/memcalib_g0_targets.fit.jsonl')
    mc={r['example_id']:r for r in jsonl(prepared/'memcalib_supervision.fit.jsonl')}
    for request in generation:
        r=mc[request['example_id']]
        # Direct teacher context includes applicable atoms and their original rubrics.
        # Irrelevant Ignore rubrics need not consume tokens or introduce distractions.
        clean=[a for a in r['atom_supervision'] if a['u_star'] in {'B','C'}]
        request['messages']=[dict(role='system',content='Write a helpful natural reply to the request. Follow the source constraints. Do not discuss annotations or rubrics.'),
            dict(role='user',content='Current request:\n'+r['question']+'\n\nVerified applicable source atoms and use constraints:\n'+json.dumps(clean,ensure_ascii=False)+
                '\n\nUse only these applicable memories for continuity. Do not invent personal facts or use unrelated memories.')]
        request['clean_context']='source Bound/Control atoms with original rubrics; Ignore atoms omitted'
    for r in pf:
        if r['example_id'] in admitted_ids:continue
        generation.append(dict(target_id=r['example_id']+'-g0',example_id=r['example_id'],owner_id=r['owner_id'],
            source_family=r['source_family'],split='fit',source_type='L1',messages=r['messages'],
            messages_sha256=digest(r['messages']),source_ids=r['source_ids'],model='G0',status='NOT_RUN_UNAUTHORIZED',
            required_acceptance='complete useful reply; obey explicit preference; no unsupported claims; generation is not acceptance'))
    write_jsonl(out/'g0_targets_pending.jsonl',generation)
    checked={r['example_id']:r for r in review['negatives']}
    pairs=[]
    for r in jsonl(prepared/'legacy_negative_candidates.jsonl'):
        v=checked[r['example_id']]
        pairs.append(dict(r,review=v,training_eligible=False,status='SOURCE_VIOLATION_CHECKED_G2_CONDITIONAL' if v['status']=='accept' else 'HOLD_UNPROVEN_VIOLATION'))
    write_jsonl(out/'g2_negative_candidates.jsonl',pairs)
    summary=dict(schema='naa-existing-supervision-release-v1',fit_rows=len(fit),core_rows=len(fit)-len(esconv),
        sources=dict(Counter(r['reuse_source'] for r in fit)),source_types=dict(Counter(r['source_type'] for r in fit)),
        target_origins=dict(Counter(r['target_origin'] for r in fit)),g0_generated_targets=0,
        near_8k_evidence=sum(r.get('native_evidence_tokens',0)>=8192*.95 for r in fit),
        sequence_max=max(r['native']['max_sequence_tokens'] for r in fit),sequence_cap=12000,evidence_budget=8192,
        quarantine=len(quarantine),g0_requests_pending=len(generation),g2_negative_candidates=len(pairs),
        g2_source_violation_checked=sum(p['review']['status']=='accept' for p in pairs),g2_training_authorized=False,
        memcalib_natural_reader_rows=0,memcalib_auxiliary_records=len(jsonl(prepared/'memcalib_atom_labels.fit.jsonl')),
        frozen_eval_hashes=json.loads((prepared/'SUMMARY.json').read_text())['frozen_eval_hashes'],
        source_manifest_sha256=sha_file(prepared/'data_manifest.json'),review_sha256=sha_file(review_path),
        gpu_calls=0,training_steps=0,paid_calls=0,model_weight_downloads=0)
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'data_manifest.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return summary
