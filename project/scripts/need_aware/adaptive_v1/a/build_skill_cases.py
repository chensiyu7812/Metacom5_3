#!/usr/bin/env python3
"""Bind reviewed source cases to isolated fit/dev six-arm controls; no model calls."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.skills import prepare_skill_cases

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('bundle','controls','reviews','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--split',choices=['fit','dev'],default='dev')
    a=p.parse_args()
    print(json.dumps(prepare_skill_cases(a.bundle,a.controls,a.reviews,new_dir(a.out),split=a.split),sort_keys=True))
