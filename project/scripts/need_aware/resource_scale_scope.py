#!/usr/bin/env python3
import argparse,json
import resource_learning_run as B
from metacom_pm.need_aware.data.resource_scale_scope import build
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('prepared','query-cache','out'):p.add_argument('--'+name,required=True)
    p.add_argument('--reuse-caches',nargs='+',required=True);p.add_argument('--old-retrieval')
    p.add_argument('--scope',choices=['first500','all'],default='first500')
    print(json.dumps(build(**vars(p.parse_args()),counter=B.deploy_counter()),indent=2))
