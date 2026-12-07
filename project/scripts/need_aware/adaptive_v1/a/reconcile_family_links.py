"""Version an exact-source-bound link between previously unreviewed fit families."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir
from metacom_pm.need_aware.adaptive_v1_data.lineage import link_unreviewed_fit

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ["bundle", "links", "prior-reviews", "guard", "out"]:
        p.add_argument("--"+name, type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(link_unreviewed_fit(a.bundle, a.links, a.prior_reviews, a.guard, new_dir(a.out)), sort_keys=True))
