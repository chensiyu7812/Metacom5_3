#!/usr/bin/env python3
"""Reconstruct recovered public exposure keys from pinned source versions."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.recovered_sources import recover_sources

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source-root','registry','out'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(recover_sources(a.source_root,a.registry,new_dir(a.out)),sort_keys=True))
