#!/usr/bin/env python3
"""CPU-only projection of existing frozen histories; no generator or eval loader."""
import argparse
import json
import os
from pathlib import Path
from metacom_pm.need_aware.data.contracts import load_runtime
from metacom_pm.need_aware.data.runtime_isolation import export

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--runtime', required=True)
    p.add_argument('--tasks', action='append', required=True, help='JSONL basename in runtime root')
    p.add_argument('--out', required=True)
    a = p.parse_args(); os.umask(0o077)
    tasks = {n:load_runtime(Path(a.runtime)/n) for n in a.tasks}
    print(json.dumps(export(a.runtime, tasks, a.out)))
