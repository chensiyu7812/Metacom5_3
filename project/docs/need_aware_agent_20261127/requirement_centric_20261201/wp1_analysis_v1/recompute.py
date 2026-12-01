"""Recompute descriptive RC-WP1 tables from public, deidentified item judgments.

Python standard library only; no model, network, private data, or scorer calls.
The frozen item judgments are inputs, not re-created by this program.
Unknown/N/A/unparsed remain distinct. No composite score or significance test.
"""
from pathlib import Path
import argparse
import collections
import csv
import hashlib
import json


def load_csv(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    assert rows
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def count_table(rows, keys, status="decision", values=None):
    groups = collections.defaultdict(collections.Counter)
    for row in rows:
        groups[tuple(row[k] for k in keys)][row[status]] += 1
    result = []
    for key, counts in sorted(groups.items()):
        result.append(dict(zip(keys, key)) | {"n": sum(counts.values())}
                      | {v: counts[v] for v in values})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "tables")
    parser.add_argument("--decision-field", choices=("decision", "first_pass"), default="decision",
                        help="Final locked judgment by default; first_pass is preserved for audit only.")
    args = parser.parse_args()
    root = Path(__file__).parent
    data = root / "data"
    audit = json.loads((root / "AUDIT.json").read_text())
    for name, expected in audit["public_inputs"].items():
        assert hashlib.sha256((data / name).read_bytes()).hexdigest() == expected, name
    act, know, calls = [load_csv(data / f"{name}.csv")
                        for name in ("act_items", "know_items", "calls")]
    if args.decision_field == "first_pass":
        for row in act:
            row["decision"] = row["first_pass"]
    positions = load_csv(data / "positions.csv")
    contract = json.loads((data / "paired_contract.json").read_text())
    assert len(calls) == len({r["logical_id"] for r in calls}) == 588
    assert len(act) == 3744 and len(know) == 368
    assert len(positions) == 48 and len({p["owner"] for p in positions}) == 16
    assert all(c["status"] == "completed" for c in calls)
    states = ["pass", "fail", "unknown", "not_applicable"]
    kstates = ["correct", "incorrect", "unparsed", "unknown"]
    assert all(a["decision"] in states for a in act)
    assert all(k["decision"] in kstates for k in know)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    expanded = []
    for row in act:
        subsets = ["all", row["family"]]
        if row["family"] != "personal":
            subsets.append("joint")
        expanded.extend(row | {"subset": s} for s in subsets)
    write_csv(out / "act_item_counts.csv", count_table(
        expanded, ["model", "subset", "condition", "item", "item_kind"], values=states))
    write_csv(out / "owner_item_counts.csv", count_table(
        act, ["model", "owner", "condition", "item"], values=states))
    write_csv(out / "know_item_counts.csv", count_table(
        know, ["model", "condition", "item"], values=kstates))
    # Both whole-call format status and item-level parsing are retained.
    kc = {r["logical_id"]: r for r in know}
    write_csv(out / "know_call_format.csv", count_table(
        kc.values(), ["model", "condition"], status="format_ok", values=["true", "false"]))
    paired_rows, paired_owners = [], []
    for spec in contract:
        treatment, reference = spec["comparison"].split("-")
        source = act if spec["phase"] == "Act" else know
        items = sorted({r["item"] for r in source})
        lookup = {(r["model"], r["position_id"], r["condition"], r["item"]): r for r in source}
        all_pairs = []
        for item in items:
            for pid in spec["position_ids"]:
                a = lookup.get((spec["model"], pid, reference, item))
                b = lookup.get((spec["model"], pid, treatment, item))
                if a is None or b is None:
                    # Item absent from this position's frozen contract (not a dropped output).
                    assert a is None and b is None
                    continue
                assert a["owner"] == b["owner"]
                all_pairs.append(dict(item=item, owner=a["owner"], family=a["family"],
                                      before=a["decision"], after=b["decision"]))
        subsets = ["all", "personal", "joint", "TIP35", "NHS", "WHO"]
        for subset in subsets:
            group = [r for r in all_pairs if subset == "all" or r["family"] == subset
                     or (subset == "joint" and r["family"] != "personal")]
            for item in sorted({r["item"] for r in group}):
                pairs = [r for r in group if r["item"] == item]
                transitions = collections.Counter((r["before"], r["after"]) for r in pairs)
                for (before, after), n in sorted(transitions.items()):
                    paired_rows.append(dict(model=spec["model"], phase=spec["phase"],
                        comparison=spec["comparison"], subset=subset, item=item,
                        planned_position_denominator=spec["planned_denominator"],
                        actual_item_pairs=len(pairs), distinct_owners=len({p["owner"] for p in pairs}),
                        before=before, after=after, n=n))
        for key, n in sorted(collections.Counter((r["owner"], r["item"], r["before"], r["after"])
                                                for r in all_pairs).items()):
            owner, item, before, after = key
            paired_owners.append(dict(model=spec["model"], phase=spec["phase"],
                comparison=spec["comparison"], owner=owner, item=item, before=before, after=after, n=n))
    write_csv(out / "paired_transitions.csv", paired_rows)
    write_csv(out / "owner_paired_transitions.csv", paired_owners)
    # Separate calls, juxtaposed only at the same model/position/condition.
    act_lookup = collections.defaultdict(list)
    for row in act:
        act_lookup[(row["model"], row["position_id"], row["condition"])].append(row)
    cross = collections.Counter()
    for k in know:
        for a in act_lookup[(k["model"], k["position_id"], k["condition"])]:
            cross[(k["model"], k["condition"], k["item"], a["item"], k["decision"], a["decision"])] += 1
    write_csv(out / "know_act.csv", [dict(model=t[0], condition=t[1], know_item=t[2],
        act_item=t[3], know_decision=t[4], act_decision=t[5], n=n) for t, n in sorted(cross.items())])
    call_groups = collections.defaultdict(list)
    for c in calls:
        call_groups[(c["model"], c["phase"], c["condition"])].append(c)
    write_csv(out / "calls_and_cost.csv", [dict(model=k[0], phase=k[1], condition=k[2],
        planned=len(v), completed=len(v), not_run=0, physical_calls=sum(int(r["attempts"]) for r in v),
        input_tokens=sum(int(r["input_tokens"]) for r in v),
        output_tokens=sum(int(r["output_tokens"]) for r in v),
        length_stops=sum(r["length_stop"] == "true" for r in v),
        generation_seconds=round(sum(float(r["generation_seconds"]) for r in v), 6))
        for k, v in sorted(call_groups.items())])
    summary = dict(calls=len(calls), act_calls=len({r["logical_id"] for r in act}),
        know_calls=len(kc), act_item_decisions=len(act), know_item_decisions=len(know),
        positions=len(positions), case_groups=len({p["case_group"] for p in positions}),
        owners=len({p["owner"] for p in positions}), not_run=0, retries=0,
        length_stops=sum(c["length_stop"] == "true" for c in calls),
        act_decisions=dict(collections.Counter(a["decision"] for a in act)),
        know_decisions=dict(collections.Counter(k["decision"] for k in know)),
        decision_field=args.decision_field,
        note="Item count audit only: counts across heterogeneous items are not a composite performance score.")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
