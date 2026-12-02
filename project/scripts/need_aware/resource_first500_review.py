#!/usr/bin/env python3
"""CPU-only first500 review packet; same frozen stratum/hash sampling rule.

This prepares inspectable source material, never semantic pass labels.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import write_json, write_jsonl, sha_file
from metacom_pm.need_aware.data.resource_learning import jsonl, new_output
from metacom_pm.need_aware.data.resource_scale_screen import verify_package
from metacom_pm.need_aware.evaluation.short_mcq import extract_short_answer


def prepare(root, out):
    root=Path(root);out=new_output(out);p=root/'scale5000_v1';score=root/'first500_observed_scores_v1'
    for package in (p,score,root/'scale_native_first500_v1',root/'first500_observed_inputs_v1'):
        verify_package(package)
    sc={r['task_id']:r for r in jsonl(score/'screen_scores.private.jsonl')[:500]}
    candidates=jsonl(p/'evaluation/candidates.private.jsonl')[:500]
    mats={k:{r['task_id']:r for r in jsonl(root/f'scale_native_first500_v1/{k}.private.jsonl')} for k in ['C','Cn','R']}
    gold={r['task_id']:r for r in jsonl(p/'evaluation/screen_gold.private.jsonl')}
    checked={}
    for arm in ['N','C']:
        for r in jsonl(root/f'first500_observed_inputs_v1/export/predictions.Qwen35.diag:{arm}.jsonl'):
            tid=r['task_id'];answer=extract_short_answer(r['output'])
            assert r['status']=='completed' and r['result_kind']=='model'
            status='truncated' if r['finish_reason']=='length' else ('format_failure' if not answer else ('correct' if answer==gold[tid]['gold_choice_id'] else 'wrong'))
            assert status==sc[tid][arm]['status'] and r['request_sha256']==sc[tid][arm]['request_sha256']
            assert (tid,arm) not in checked
            checked[tid,arm]=status
    assert len(checked)==1000
    joint=Counter(checked[t,'N']+' / '+checked[t,'C'] for t in sc)
    write_json(out/'INDEPENDENT_SCORE_CHECK.json',dict(source='B export independently parsed against frozen A gold',matched_ledger_scores=1000,joint_status=dict(joint)))
    strata=defaultdict(list)
    for c in candidates:
        if sc[c['base_task_id']]['priority_memory_signal']:
            strata[c['categories']['who'],c['categories']['pref_type']].append(c)
    sample=[]
    for key,rows in sorted(strata.items()):
        sample+=sorted(rows,key=lambda x:digest(['scale-audit',x['base_task_id']]))[:3]
    packet=[]
    for c in sample:
        tid=c['base_task_id'];m=mats[c['g1_condition']][tid];clean=mats['C'][tid]
        packet.append(dict(task_id=tid,screen_rank=c['screen_rank'],categories=c['categories'],assigned_condition=c['g1_condition'],
            query=c['query'],official_reply=gold[tid]['official_reply'],clean_messages=clean['messages'],
            actual_g1_messages_sha256=m['messages_sha256'],actual_g1_source_ids=m['source_ids'],
            reference_source_ids=m['reference_source_ids'],reference_complete=m['reference_complete'],original_target_allowed=m['original_target_allowed'],
            actual_g1_reference_ids_present=sorted(set(m['source_ids'])&set(m['reference_source_ids'])),screen=sc[tid]))
    write_jsonl(out/'SAMPLE.private.jsonl',packet)
    receipt=dict(selection='Actual N-valid-wrong/C-correct first500; frozen scale-audit digest order; up to 3 per (who,pref_type); no resampling',
        screen_scores_manifest_sha256=sha_file(score/'MANIFEST.json'),prepared_manifest_sha256=sha_file(p/'MANIFEST.json'),
        sample_size=len(packet),sample_sha256=sha_file(out/'SAMPLE.private.jsonl'),
        stratum_population={':'.join(k):len(v) for k,v in strata.items()},whole_population_estimator=False,independent_human=False)
    write_json(out/'SAMPLING.json',receipt)
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',required=True);parser.add_argument('--out',required=True)
    print(json.dumps(prepare(**vars(parser.parse_args())),indent=2))
