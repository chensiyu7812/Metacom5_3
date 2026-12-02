#!/usr/bin/env python3
"""Score sealed development exports only; original results are read-only."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.data.resource_learning import jsonl,new_output
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.evaluation.resource_learning import score_rows,summarize,power_scenarios

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--evaluation',required=True);p.add_argument('--out',required=True)
    p.add_argument('--predictions');p.add_argument('--seal');p.add_argument('--arms',nargs='+');p.add_argument('--power-only',action='store_true')
    a=p.parse_args();ev=jsonl(a.evaluation);out=new_output(a.out)
    if a.power_only:
        result=power_scenarios(ev)
    else:
        if not all([a.predictions,a.seal,a.arms]):p.error('predictions, seal and arms are required')
        seal=json.loads(Path(a.seal).read_text())
        if seal.get('status')!='SEALED' or seal.get('predictions_sha256')!=sha_file(a.predictions) or seal.get('evaluation_sha256')!=sha_file(a.evaluation):
            raise ValueError('sealed output/evaluation identity mismatch')
        rows=score_rows(jsonl(a.predictions),ev,a.arms);write_jsonl(out/'scored.private.jsonl',rows);result=summarize(rows,a.arms)
    write_json(out/'result.json',result)
    write_json(out/'RECEIPT.json',dict(evaluation_sha256=sha_file(a.evaluation),model_called=False,
        result_sha256=sha_file(out/'result.json'),scoring_code_sha256=sha_file(Path(__file__).parents[2]/'src/metacom_pm/need_aware/evaluation/resource_learning.py')))
    print(json.dumps({'output':str(out),'power_only':a.power_only}))
