#!/usr/bin/env python3
"""Release CPU-checked source replies using an explicit bounded audit artifact."""
import argparse
import json
from metacom_pm.need_aware.data.resource_reuse_release import release

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('prepared','old-root','review-path','out'):
        p.add_argument('--'+key,required=True)
    print(json.dumps(release(**vars(p.parse_args())),ensure_ascii=False,indent=2))
