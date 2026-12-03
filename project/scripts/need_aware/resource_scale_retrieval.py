#!/usr/bin/env python3
import argparse,json
from metacom_pm.need_aware.data.resource_scale_retrieval import build
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('prepared','encoder-path','out'):p.add_argument('--'+k,required=True)
    p.add_argument('--reuse-caches',nargs='*',default=[]);p.add_argument('--threads',type=int,default=2)
    p.add_argument('--query-cache')
    print(json.dumps(build(**vars(p.parse_args())),indent=2))
