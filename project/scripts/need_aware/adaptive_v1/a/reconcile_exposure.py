#!/usr/bin/env python3
"""Reconcile recovered exposure without overwriting any existing seal."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.exposure import reconcile_exposure

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('bundle','inventory','registry','config','out'):
        parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(reconcile_exposure(args.bundle,args.inventory,args.registry,args.config,new_dir(args.out)),sort_keys=True))
