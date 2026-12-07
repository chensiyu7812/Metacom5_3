#!/usr/bin/env python3
"""Convert B FINAL_EXPORTED anonymous packet without opening any method map."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import import_packet

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--packet', type=Path, required=True)
    p.add_argument('--stage', type=Path, required=True)
    p.add_argument('--requests', type=Path, nargs='+', required=True)
    p.add_argument('--result-kind', choices=['model','mock'], default='model')
    p.add_argument('--out', type=Path, required=True)
    a=p.parse_args()
    print(json.dumps(import_packet(a.packet,a.stage,a.requests,new_dir(a.out),result_kind=a.result_kind)))
