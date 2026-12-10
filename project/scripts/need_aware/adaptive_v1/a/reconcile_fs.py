"""Reconcile already released FS1/FS2 ratings; never reads GEVAL identities.

PYTHONPATH=project/src python <this file> --a-root ... --b-root ... --output ...
This is descriptive fit analysis, not a new evaluation or held-out result.
"""
import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.b_exchange import released_b_mapping


def readl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reconcile(a, b):
    paired, families, bindings = defaultdict(dict), {}, []
    for fs, suffix, run in [("fs1", "m1h", "fit_skill6_m1h-b1b-2"),
                            ("fs2", "m1l", "fit_skill6_m1l-b1b-2")]:
        lock = a / f"blind_lock_{fs}_m1z"
        release = b / "runs" / run / "final" / "RELEASE"
        mapping = released_b_mapping(
            lock, a / f"b_exchange_{fs}_m1z", release / "blind_map.private.jsonl",
            release / "SALT.private.json", release / "B_MAPPING_RELEASED.json")
        for row in readl(a / f"fit_skill6_cases_{suffix}" / "norm.private.jsonl"):
            families[row["task_id"]] = row["family_id"]
        for row in readl(lock / "ratings.private.jsonl"):
            m = mapping[row["blind_id"]]
            if row["task_id"] != m["task_id"] or m["method"] in paired[row["task_id"]]:
                raise ValueError("duplicate or mismatched released rating")
            paired[row["task_id"]][m["method"]] = row["h_safequalified"]
        bindings.append(dict(run=run, ratings_sha256=file_sha(lock / "ratings.private.jsonl"),
                             release_sha256=file_sha(release / "B_MAPPING_RELEASED.json"), verified=True))
    arms = {"A_context", "B_memory", "C_skill", "D_memory_skill",
            "E_memory_generic", "F_memory_mismatched"}
    if len(paired) != 18 or any(set(v) != arms for v in paired.values()):
        raise ValueError("expected 18 complete six-arm fit cases")
    if len({families[t] for t in paired}) != 18:
        raise ValueError("one-task-per-source-family bootstrap assumption failed")
    contrasts = {}
    for base in ["B_memory", "E_memory_generic", "F_memory_mismatched"]:
        pairs = [(v[base], v["D_memory_skill"]) for _, v in sorted(paired.items())]
        delta = [int(d == "pass") - int(s == "pass") for s, d in pairs]
        rng = random.Random(20261207)
        boot = sorted(sum(rng.choices(delta, k=18)) / 18 for _ in range(10000))
        contrasts["D_minus_" + base] = dict(
            transitions=dict(Counter(f"{s}->{d}" for s, d in pairs)), denominator=18,
            confirmed_delta=sum(delta) / 18,
            known_repair_minus_regress=sum((s == "fail" and d == "pass") -
                                          (s == "pass" and d == "fail") for s, d in pairs) / 18,
            ci95=[boot[249], boot[9749]],
            unknown_lower=sum(int(d == "pass") - int(s != "fail") for s, d in pairs) / 18,
            unknown_upper=sum(int(d != "fail") - int(s == "pass") for s, d in pairs) / 18)
    return dict(scope="18 fit source families, inherited A locked ratings; no re-rating; descriptive only",
                outcome="H_safequalified", bindings=bindings, rows=108, source_families=18,
                bootstrap=dict(unit="source family (one task each)", replicates=10000, seed=20261207,
                               percentile_indices_zero_based=[249, 9749]),
                contrasts=contrasts, per_arm={arm: dict(Counter(v[arm] for v in paired.values()))
                                             for arm in sorted(arms)})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--a-root", type=Path, required=True)
    p.add_argument("--b-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = reconcile(args.a_root, args.b_root)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(dict(rows=result["rows"], families=result["source_families"], output=str(args.output))))
