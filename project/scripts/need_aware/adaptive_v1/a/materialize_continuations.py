#!/usr/bin/env python3
"""Materialize input-only selected fit continuations; no target admission/model run."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.continuations import materialize_continuations

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--selected',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(materialize_continuations(a.bundle,a.selected,new_dir(a.out))))
