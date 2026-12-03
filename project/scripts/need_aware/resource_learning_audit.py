#!/usr/bin/env python3
"""Read-only CPU audit of A's immutable first-batch artifacts; no model loading."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from metacom_pm.need_aware.data.resource_learning import jsonl,new_output
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.history import HistoryResolver

p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--source-root',required=True);p.add_argument('--out',required=True)
a=p.parse_args();root=Path(a.root);out=new_output(a.out);checked=0
for directory,manifest in [('census_v4','FREEZE.json'),('packets_v2','FREEZE.json'),('training_v2','data_manifest.json'),('handoff_v2','data_manifest.json'),('diagnostics_v3','FREEZE.json')]:
    m=json.loads((root/directory/manifest).read_text())
    for relative,expected in m['artifacts'].items():
        assert sha_file(root/directory/relative)==expected,(directory,relative)
        checked+=1
old=json.loads((root/'SOURCE_HASH_AUDIT.json').read_text())['expected']
for relative,expected in old.items():assert sha_file(Path(a.source_root)/relative)==expected,relative
lineage=jsonl(root/'census_v4/row_lineage.private.jsonl');sets={k:defaultdict(set) for k in ('owner_id','family_id','snippet_hash')}
for row in lineage:
    for key in sets:sets[key][row[key]].add(row['partition'])
assert all(len(s)==1 for key in sets for s in sets[key].values()),'cross-partition lineage'
tasks=jsonl(root/'packets_v2/runtime/runtime_dev.jsonl');resolver=HistoryResolver(root/'packets_v2/runtime')
for task in tasks:
    records=resolver.resolve(task)
    assert all(r.speaker in {'user','assistant'} and r.owner_id==task['persona_group'] and r.order<task['cutoff'] for r in records)
    assert not {'gold','gold_choice_id','source_spans','short_persona','expanded_persona'}&set(task)
fit=jsonl(root/'handoff_v2/training/training_fit.jsonl');tune=jsonl(root/'handoff_v2/evaluation/training_tune_private.jsonl')
assert {x['owner_id'] for x in fit}.isdisjoint(x['owner_id'] for x in tune)
assert {x['family_id'] for x in fit}.isdisjoint(x['family_id'] for x in tune)
for row in fit+tune:
    assert row['native']['native_turn_end']==248046 and row['native']['max_sequence_tokens']<=12000
    assert not row['training_eligible'] and row['g0_self_distilled'] is False
groups=defaultdict(list)
for row in fit:
    if row['source_type']=='L2':groups[row['group_id']].append(row)
for rows in groups.values():
    assert len(rows)==2 and {x['anchor'] for x in rows}=={'a','b'}
    assert rows[0]['source_ids']==rows[1]['source_ids']
    assert all(len(x['rejected'])==1 and x['rejected'][0]!=x['chosen'] for x in rows)
for name in ('reviewer_a','reviewer_b'):
    rows=list(csv.DictReader((root/'training_v2/review'/f'{name}_80.csv').open()))
    assert len(rows)==80 and all(not x['reviewer_id'] and not x['support_A'] for x in rows)
inputs=jsonl(root/'diagnostics_v3/diagnostic_inputs.jsonl');by=defaultdict(dict)
for row in inputs:
    if row['arm_id'] in {'Direct','Direct+seeded_background'}:by[row['task_id']][row['arm_id']]=row
for pair in by.values():
    c,cn=pair['Direct'],pair['Direct+seeded_background']
    assert c['reference_original_text_sha256']==cn['reference_original_text_sha256']
    assert set(c['delivered_source_ids'])<=set(cn['delivered_source_ids']) and cn['native_evidence_tokens']<=8192
controls=jsonl(root/'diagnostics_v3/controlled_candidates.jsonl')
assert all(not x['run_eligible'] for x in controls)
requests=jsonl(root/'g0_requests_v1/requests.private.jsonl')
summary=dict(status='PASS_CPU_STRUCTURAL_ONLY',artifact_hashes_checked=checked,historical_source_hashes_unchanged=len(old),
    lineage_rows=len(lineage),disjoint_keys=list(sets),legal_runtime_tasks=len(tasks),fit=len(fit),tune=len(tune),
    l2_same_evidence_two_anchor_groups=len(groups),
    l2_exact_string_swaps=sum(rows[0]['rejected']==[rows[1]['chosen']] and rows[1]['rejected']==[rows[0]['chosen']] for rows in groups.values()),
    diagnostic_reference_pairs=len(by),
    blind_audit_n_per_reviewer=80,independent_human_reviews=0,controlled_semantically_accepted=0,
    g0_requests=len(requests),g0_prompt_tokens=sum(len(x['input_ids']) for x in requests),
    proposed_g0_output_token_cap=sum(x['decode']['max_new_tokens'] for x in requests),
    actual_g0_outputs=0,training_steps=0,gpu_seconds=0,paid_calls=0,formal_answers_read=False,
    limits='CPU checks do not certify semantic labels, GPU feasibility, training readiness, or method effectiveness')
write_json(out/'AUDIT.json',summary);print(json.dumps(summary,indent=2))
