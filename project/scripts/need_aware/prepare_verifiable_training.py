#!/usr/bin/env python3
"""Prepare the one-off, no-model training candidate and verifier diagnostics."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
import time

from metacom_pm.need_aware.data import verifiable_training as v
from metacom_pm.need_aware.data.personamem import load_rows, load_history, parse_literal
from metacom_pm.need_aware.data.prompts import RECALL_SUFFIX
from metacom_pm.need_aware.data.short_protocol import instruction
from metacom_pm.need_aware.evaluation.mcq import make_options, extract_final_answer
from metacom_pm.need_aware.evaluation.short_mcq import extract_short_answer


def readl(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def write(path, obj, lines=False):
    Path(path).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in obj)
                          if lines else json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    for name in ("config", "upstream", "pm-source", "pm-candidates", "pm-splits", "mem-fit32", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.output.mkdir(parents=True, exist_ok=False)
    config = json.loads(args.config.read_text())
    for ref, expected in config["upstream_sha256"].items():
        if v.sha_file(args.upstream / ref) != expected:
            raise ValueError("upstream hash mismatch: " + ref)
    started = time.monotonic()
    sys.path.insert(0, str(args.upstream))
    from open_instruct.IFEvalG.instructions_registry import INSTRUCTION_DICT
    import pyarrow.parquet as pq
    rows = pq.read_table(args.upstream / "IF_multi_constraints_upto5.train.parquet").to_pylist()
    selected, diagnostics, summary = v.build_if_subset(rows, INSTRUCTION_DICT, config["if_per_constraint"])
    write(args.output / "IF_RUNTIME.private.jsonl", [dict(task_id="if-train-" + str(r["source_row"]),
        messages=r["messages"]) for r in selected], True)
    write(args.output / "IF_SUPERVISION.private.jsonl", selected, True)
    write(args.output / "IF_VERIFIER_DIAGNOSTICS.private.jsonl", diagnostics, True)
    print("IF complete:", len(selected), flush=True)

    splits = json.loads(args.pm_splits.read_text())
    pm_candidates = readl(args.pm_candidates)
    pm, pool_size = v.select_pm_fit(pm_candidates, splits)
    train = load_rows(args.pm_source, "train")
    pm_runtime, pm_supervision, pm_diagnostics = [], [], []
    history_manifest = []
    for candidate in pm:
        row = train[candidate["source_row"]]
        if "pm2:" + row["persona_id"] != candidate["owner_id"]:
            raise ValueError("source owner differs")
        path = Path(candidate["legal_history_file"])
        if v.sha_file(path) != candidate["legal_history_sha256"]:
            raise ValueError("legal source history differs")
        history = [m for m in load_history(path, row["persona_id"]) if m["role"] in {"user", "assistant"}]
        query = parse_literal(row["user_query"])["content"]
        if query != candidate["query"]:
            raise ValueError("source query differs")
        options, gold = make_options(row["correct_answer"], parse_literal(row["incorrect_answers"]),
                                     int(v.digest([20261206, candidate["task_id"]])[:12], 16))
        messages = history + [dict(role="user", content=query + RECALL_SUFFIX),
                              dict(role="system", content=instruction(options))]
        target = "Final Answer: " + gold
        assert extract_short_answer(target) == extract_final_answer(target) == gold
        pm_runtime.append(dict(task_id=candidate["task_id"], messages=messages))
        pm_supervision.append(dict(task_id=candidate["task_id"], source_row=candidate["source_row"],
            family_id=candidate["family_id"], owner_id=candidate["owner_id"], options=options,
            gold_choice=gold, target=target, categories=candidate["categories"],
            feedback_scope="native_mcq_label_only_not_natural_behavior", history_sha256=candidate["legal_history_sha256"]))
        history_manifest.append(dict(path=str(path), sha256=v.sha_file(path), task_id=candidate["task_id"]))
        wrong = next(x for x in "ABCD" if x != gold)
        probes = {"reference": target, "wrong_option": "Final Answer: " + wrong,
                  "contradictory": target + "\nFinal Answer: " + wrong, "plain_letter": gold}
        for kind, output in probes.items():
            pm_diagnostics.append(dict(task_id=candidate["task_id"], kind=kind,
                official_correct=extract_final_answer(output) == gold,
                short_correct=extract_short_answer(output) == gold))
    write(args.output / "PM_RUNTIME.private.jsonl", pm_runtime, True)
    write(args.output / "PM_SUPERVISION.private.jsonl", pm_supervision, True)
    write(args.output / "PM_DIAGNOSTICS.private.jsonl", pm_diagnostics, True)
    write(args.output / "PM_SOURCE_HISTORIES.private.json", history_manifest)
    pm_summary = dict(original_fit_rows=sum(r["previous_partition"] == "fit" and not r["historically_exposed"]
                                          for r in pm_candidates), located_eligible_pool=pool_size, selected_tasks=len(pm),
        source_families=len({r["family_id"] for r in pm}), owners=len({r["owner_id"] for r in pm}),
        protected_owner_overlap=len({r["owner_id"] for r in pm} & set().union(*(set(splits["owners"][k]) for k in ("tune", "diag", "select")))),
        categories={k: dict(Counter(r["categories"][k] for r in pm)) for k in ("pref_type", "who", "updated", "sensitive_info")},
        full_visible_history_characters=dict(min=min(sum(len(m["content"]) for m in r["messages"]) for r in pm_runtime),
                                            max=max(sum(len(m["content"]) for m in r["messages"]) for r in pm_runtime)),
        diagnostics={kind: dict(n=sum(x["kind"] == kind for x in pm_diagnostics),
            official_accept=sum(x["kind"] == kind and x["official_correct"] for x in pm_diagnostics),
            short_accept=sum(x["kind"] == kind and x["short_correct"] for x in pm_diagnostics))
            for kind in probes})
    print("PersonaMem complete:", len(pm), flush=True)

    mem = readl(args.mem_fit32)
    if len(mem) != 32 or any(r["split"] != "fit" for r in mem):
        raise ValueError("expected previously allocated fit32 only")
    atoms = [a for r in mem for a in r["atom_supervision"]]
    write(args.output / "MEMCALIB_NATIVE_LABELS.private.jsonl", mem, True)
    mem_summary = dict(source_tasks=len(mem), query_families=len({r["source_family"] for r in mem}),
        original_person_independence="not released", atoms=len(atoms),
        u_star=dict(Counter(a["u_star"] for a in atoms)), use_level=dict(Counter(a["use_level"] for a in atoms)),
        complete_behavior_native_verifier_available=False, primary_admitted=0,
        reason="native atom labels are semantic annotations; usage rubrics do not execute natural reply verification")

    tau_root = args.upstream / "tau-bench"
    sys.path.insert(0, str(tau_root))
    tasks = v.parse_tau_train(tau_root / "tau_bench/envs/retail/tasks_train.py")
    tools = v.load_tau_tools(tau_root, [a["name"] for t in tasks for a in t["actions"]])
    data = {k: json.loads((tau_root / "tau_bench/envs/retail/data" / (k + ".json")).read_text())
            for k in ("orders", "products", "users")}
    # Fixed bounded source-only selection BEFORE executing any native tool.
    chosen, users, orders, counts = [], set(), set(), Counter()
    for i in sorted(range(len(tasks)), key=lambda i: v.digest([20261206, "tau", i])):
        task = tasks[i]; kind = task["actions"][0]["name"]
        touched = {a["kwargs"]["order_id"] for a in task["actions"] if "order_id" in a["kwargs"]}
        if task["user_id"] in users or touched & orders or counts[kind] >= config["tau_per_first_action"]:
            continue
        chosen.append((i, task)); users.add(task["user_id"]); orders |= touched; counts[kind] += 1
    write(args.output / "TAU_SELECTED_BEFORE_REPLAY.private.jsonl", [dict(source_row=i, **t) for i, t in chosen], True)
    replay = []
    initial_hash = v.native_db_hash(data)
    for i, task in chosen:
        result, observations = v.replay_tau(data, task["actions"], tools)
        expected_hash = v.native_db_hash(result)
        omitted, _ = v.replay_tau(data, task["actions"][:-1], tools)
        replay.append(dict(source_row=i, user_id=task["user_id"], actions=task["actions"],
            observations=observations, native_expected_hash=expected_hash,
            reference_errors=sum(str(x).startswith("Error:") for x in observations),
            changed_from_initial=expected_hash != initial_hash,
            no_action_accepted=initial_hash == expected_hash,
            omitted_last_action_accepted=v.native_db_hash(omitted) == expected_hash,
            confirmation_observed=False, database_check_requires_confirmation=False,
            training_status="diagnostic_only_no_complete_interaction_target"))
    write(args.output / "TAU_ACTUAL_REPLAY.private.jsonl", replay, True)
    tau_summary = dict(official_train_tasks=len(tasks), official_train_users=len({t["user_id"] for t in tasks}),
        selected_tasks=len(chosen), selected_users=len(users), shared_initial_database=True,
        selected_by_first_action=dict(counts), executed_reference_actions=sum(len(t["actions"]) for _, t in chosen),
        reference_error_tasks=sum(r["reference_errors"] > 0 for r in replay),
        changed_tasks=sum(r["changed_from_initial"] for r in replay),
        no_action_accepted=sum(r["no_action_accepted"] for r in replay),
        omitted_last_action_accepted=sum(r["omitted_last_action_accepted"] for r in replay),
        all_without_confirmation=True, complete_interaction_training_admitted=0,
        legacy_upstream_warns_outdated_tasks=True)
    out = dict(status="ACTUAL_CPU_DATA_AND_VERIFIER_RUN_NO_MODEL", if_rlvr=summary,
        personamem=pm_summary, memcalib=mem_summary, tau_bench=tau_summary,
        primary_native_text_operation_tasks=len(selected), auxiliary_mcq_tasks=len(pm),
        full_dynamic_conversational_behavior_tasks=0, model_calls=0, training_runs=0,
        gpu_runs=0, formal_test_contents_opened=False,
        cpu_data_verification_wall_seconds=round(time.monotonic() - started, 3))
    write(args.output / "SUMMARY_PUBLIC.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
