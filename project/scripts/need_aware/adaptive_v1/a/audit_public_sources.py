#!/usr/bin/env python3
"""Audit pinned public data acquisitions without admitting training targets."""
import argparse
from pathlib import Path
import json
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.public_sources import audit_public_sources

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(audit_public_sources(args.source_root,new_dir(args.out)),sort_keys=True))
