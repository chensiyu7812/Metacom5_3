#!/usr/bin/env python3
"""Extract more real fit-side source replies; targets still require review."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.fit_candidates import expand_fit_candidates

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('bundle','inventory','out'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(expand_fit_candidates(a.bundle,a.inventory,new_dir(a.out)),sort_keys=True))
