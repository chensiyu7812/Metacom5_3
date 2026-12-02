"""Reuse the 472 admitted pilot replies, with matched C inputs and the new guard.

No new response or negative label is generated. The catalog is not a final mix;
its old generic/ESC rows cannot be counted toward 2,000 memory-use tasks.
"""
from collections import Counter
from pathlib import Path
import json

from .contracts import load_runtime,digest
from .personamem import sha_file,write_json,write_jsonl
from .resource_learning import jsonl,new_output
from .resource_learning_materialize import native_counts
from ..agent import resource_learning as RL,native_budget as NB
from ..memory import reader as R
from ..memory.writer import StoreCache,WRITER_VERSION
from ..runtime import models as M,training as T


def build(release,store_root,out):
    release=Path(release);store_root=Path(store_root);out=new_output(out)
    rows=jsonl(release/'train_fit.jsonl');tasks={t.task_id:t for t in load_runtime(release/'runtime_fit/tasks.jsonl')}
    smap={r['task_id']:r['store_id'] for r in jsonl(store_root/f'task_stores.{WRITER_VERSION}.jsonl')}
    stores=StoreCache(store_root/'stores');native=M.NativeTokenizer(M.MODELS['Qwen35']);gemma=M.NativeTokenizer(M.MODELS['G0e'])
    count=lambda text:max(native.count(text),gemma.count(text))
    known_boundary={r['example_id'] for r in jsonl(release/'g2_negative_candidates.jsonl') if r['review']['status']=='accept'}
    g1=[];gc=[];counts=Counter();changed=0
    for original in rows:
        x=dict(original);y=dict(original);task=tasks.get(x.get('task_id'));role=None
        if task:
            store=stores.get(smap[task.task_id]);by=store.by_id();refs=x.get('reference_source_ids',[])
            packed=R.Packed(tuple(by[i] for i in x['source_ids']),(),(),x.get('native_evidence_tokens',0))
            packed,receipt=NB.enforce(packed,count,8192,protected=refs)
            b=RL.provide('diag','X:reused_supplement',task,store,count_tokens=count,
                explicit=dict(material_id=x['example_id'],task_id=task.task_id,source_ids=[u.unit_id for u in packed.units],order='given'))
            clean=RL.provide('diag','C' if refs else 'N',task,store,count_tokens=count,direct_ids=refs if refs else None)
            for row,bundle in [(x,b),(y,clean)]:
                row.update(messages=RL.render(task,store,bundle,RL.NATURAL),source_ids=bundle.delivered_ids(),
                    native_evidence_tokens=bundle.packed.tokens,condition=bundle.arm)
            x['provenance']=dict(x['provenance'],new_full_render_budget=receipt)
            changed+=bool(receipt['removed_background_ids'])
            role='boundary' if x['example_id'] in known_boundary else ('ordinary_no_memory' if x['source_type']=='L3' else 'legacy_memory')
        else:role='ordinary_ESC' if x['reuse_source']=='esconv' else 'explicit_preference'
        counts[role]+=1
        for method,row,output in [('G1',x,g1),('Gclean',y,gc)]:
            row.pop('task_id',None)  # verified supplied messages; runtime source remains in provenance
            row.update(method=method,supplement_role=role,messages_sha256=digest(row['messages']),
                native=native_counts(native.tok,row['messages'],row['chosen']))
            row['provenance']=dict(row['provenance'],prior_release_sha256=sha_file(release/'train_fit.jsonl'),
                prior_example_id=original['example_id'],prior_task_id=original.get('task_id'),
                paired_clean_policy='same task/reply; refs-only C or N for source-certified generic; unchanged ESC/explicit preference')
            if row['native']['max_sequence_tokens']>12000:raise ValueError('supplement sequence exceeds 12000')
            if row['chosen']!=original['chosen']:raise ValueError('source response modified')
            output.append(row)
    owners=set((release/'forbidden_owners.txt').read_text().split());families=json.loads((release/'forbidden_families.json').read_text())
    for name,records in [('G1',g1),('Gclean',gc)]:
        T.validate_fit_rows(records,forbidden_owners=owners,forbidden_families=families)
        write_jsonl(out/(name+'.supplements.jsonl'),records)
    summary=dict(rows=len(g1),roles=dict(counts),source_counts=dict(Counter(x['target_origin'] for x in g1)),
        native_sequence_max={k:max(r['native']['max_sequence_tokens'] for r in rs) for k,rs in [('G1',g1),('Gclean',gc)]},
        changed_background_packs=changed,budget_policy=NB.POLICY,novel_natural_targets=0,gpu_calls=0,
        final_mix=False,max_fraction=0.2,source_replies_unchanged=True,
        insufficient_evidence_explicit_abstention_targets=0,
        missing_target_policy='missing-reference R candidates are withheld, not relabeled as abstention targets',
        total_cap_note='At final assembly keep supplements <= 20% of combined rows; preserve matching and deduplicate source tasks against main.')
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'MANIFEST.json',dict(artifacts={p.name:sha_file(p) for p in out.iterdir() if p.is_file()}))
    return summary
