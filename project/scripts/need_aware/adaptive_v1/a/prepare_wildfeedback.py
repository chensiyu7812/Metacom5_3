#!/usr/bin/env python3
"""Prepare source-cleared WildFeedback fit candidates without model calls."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.wildfeedback import prepare_wildfeedback

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('bundle','recovered','inventory','source-root','metadata','out'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--fit-count',type=int,default=120);p.add_argument('--dev-count',type=int,default=20)
    a=p.parse_args()
    print(json.dumps(prepare_wildfeedback(a.bundle,a.recovered,a.inventory,a.source_root,a.metadata,
        new_dir(a.out),fit_count=a.fit_count,dev_count=a.dev_count),sort_keys=True))
