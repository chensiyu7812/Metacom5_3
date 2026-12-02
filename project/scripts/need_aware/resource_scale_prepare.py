#!/usr/bin/env python3
"""Fixed-order CPU source, N/C and natural-input preparation; never calls a generator."""
import argparse,json
from metacom_pm.need_aware.data.resource_scale import prepare
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('candidates','source-root','frozen-splits','inventory','out'):p.add_argument('--'+k,required=True)
    p.add_argument('--limit',type=int,default=5000)
    p.add_argument('--shard-index',type=int,default=0);p.add_argument('--shard-count',type=int,default=1)
    print(json.dumps(prepare(**vars(p.parse_args())),ensure_ascii=False,indent=2))
