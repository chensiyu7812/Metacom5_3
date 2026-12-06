#!/usr/bin/env python3
"""Offline native PrefEval MCQ scoring. Never scores natural replies as option truth."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from metacom_pm.need_aware.data import gpref as G


def readl(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def score(requests, gold, outputs, parser):
    expected={r['request_id']:r for r in requests if r['protocol']=='native_mcq'}
    key={r['task_id']:r['gold'] for r in gold}
    got={r['request_id']:r for r in outputs}
    if len(got)!=len(outputs) or set(got)-set(expected):raise ValueError('duplicate/foreign MCQ output')
    tally=defaultdict(Counter);details=[]
    for rid,r in expected.items():
        out=got.get(rid);c=tally[r['arm']];c['scheduled']+=1
        if out is None:
            c['missing']+=1;continue
        if out.get('messages_sha256')!=r['messages_sha256']:raise ValueError('output/input binding differs')
        if out['status']!='complete':
            c['technical_failure']+=1;continue
        choice=parser(out['response']);strict=G.parse_mcq(out['response'])
        correct=choice==key[r['task_id']]
        c['completed']+=1;c['correct']+=correct;c['parser_failure']+=choice is None
        c['strict_correct']+=strict==key[r['task_id']]
        c['length_stops']+=out.get('finish_reason')=='length'
        details.append(dict(request_id=rid,task_id=r['task_id'],family=r['source_family'],arm=r['arm'],
                            official_choice=choice,strict_choice=strict,correct=correct))
    return dict(status='SCORED_ACTUAL_SUPPLIED_OUTPUTS',arms={a:dict(c,accuracy_all_scheduled=c['correct']/c['scheduled']) for a,c in tally.items()},
                details=details,natural_reply_truth_inferred=False,missing_and_failures_remain_in_denominator=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('bundle','prefeval','outputs','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();src=json.loads((a.bundle/'SOURCE_MANIFEST.json').read_text())
    path=a.prefeval/'utils/utils_mcq.py'
    if G.sha(path.read_bytes())!=src['prefeval']['files']['utils/utils_mcq.py']['sha256']:
        raise ValueError('official parser source changed')
    parser=G.native_mcq_helpers(path,include_parser=True)['extract_choice']
    result=score(readl(a.bundle/'EVAL_REQUESTS.private.jsonl'),readl(a.bundle/'DEV_MCQ_SIDECAR.private.jsonl'),readl(a.outputs),parser)
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result['arms'],indent=2))
