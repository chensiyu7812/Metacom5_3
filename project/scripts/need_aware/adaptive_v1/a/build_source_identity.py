#!/usr/bin/env python3
"""Create host source identity bindings without replacing existing runtime seals."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.source_identity import build_source_identity

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime', type=Path, nargs='+', required=True)
    p.add_argument('--sources', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a=p.parse_args()
    print(json.dumps(build_source_identity(a.runtime,a.sources,new_dir(a.out))))
