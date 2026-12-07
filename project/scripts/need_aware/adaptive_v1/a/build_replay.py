"""Prepare observed source replay on CPU; this does not run the evaluated agent."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.replay import prepare_replay

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--reviews", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(prepare_replay(a.bundle, a.reviews, new_dir(a.out)), sort_keys=True))
