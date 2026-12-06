"""Bounded training-asset audit. No inference, downloading or environment agent.

These utilities verify operations and native labels, not human preferences or
complete conversational quality. Official verifiers are supplied by pinned path.
"""
import ast
from collections import Counter
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path


COPY_IDS = ("copy:copy", "copy:copying_simple", "copy:copying_multiple", "new:copy_span_idx")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def copy_target(instruction_id, kwargs):
    """Derive the native requested operation, never answer the embedded request."""
    source = kwargs["prompt_to_repeat"]
    if instruction_id in COPY_IDS[:2]:
        return source
    if instruction_id == "copy:copying_multiple":
        n = kwargs["N"]
        if type(n) is not int or n not in (2, 3):
            raise ValueError("unexpected native repeat count")
        return "******".join([source] * n)
    if instruction_id == "new:copy_span_idx":
        start, end = kwargs["n_start"], kwargs["n_end"]
        if not (type(start) is int and type(end) is int and 0 <= start <= end < len(source)):
            raise ValueError("invalid native inclusive character range")
        return source[start:end + 1]
    raise ValueError("unsupported operation")


def exact_copy_result(instruction_id, kwargs, output):
    """Case-sensitive companion to official checks; only edge whitespace ignored.

    Repeat separators and count are exact. Keep official results separately;
    this check is explicitly a local strengthening, not the upstream metric.
    """
    expected = copy_target(instruction_id, kwargs)
    if instruction_id == "copy:copying_multiple":
        return [x.strip() for x in output.split("******")] == [x.strip() for x in expected.split("******")]
    return output.strip() == expected.strip()


def build_if_subset(rows, registry, per_id=32):
    eligible = {key: [] for key in COPY_IDS}
    excluded = Counter()
    for index, row in enumerate(rows):
        gt = ast.literal_eval(row["ground_truth"])
        if len(gt) != 1 or len(gt[0]["instruction_id"]) != 1:
            excluded["multiple_constraints_not_admitted"] += 1
            continue
        instruction_id = gt[0]["instruction_id"][0]
        if instruction_id not in COPY_IDS:
            excluded["other_single_constraint_not_full_result_verification"] += 1
            continue
        kwargs = gt[0]["kwargs"][0]
        checker = registry[instruction_id](instruction_id)
        description = checker.build_description(**kwargs)
        prompt = row["messages"][0]["content"]
        source = kwargs["prompt_to_repeat"]
        if (len(row["messages"]) != 1 or row["messages"][0]["role"] != "user"
                or not prompt.startswith(source) or not prompt.endswith(description)
                or prompt[len(source):len(prompt)-len(description)].strip()):
            excluded["prompt_kwargs_mismatch"] += 1
            continue
        target = copy_target(instruction_id, kwargs)
        if not target.strip() or not checker.check_following(target):
            excluded["empty_or_native_rejection"] += 1
            continue
        # No truncation. Bound this finite learning candidate's output size.
        if len(target) > 4096:
            excluded["target_over_4096_characters"] += 1
            continue
        eligible[instruction_id].append(dict(
            source_row=index, source_key=row["key"], source_family=digest(source),
            messages=row["messages"], instruction_id=instruction_id, kwargs=kwargs,
            target=target, target_origin="deterministic_native_operation",
            feedback_scope="requested_text_operation_only"))
    selected, seen_keys, seen_sources = [], set(), set()
    for key in COPY_IDS:
        for row in sorted(eligible[key], key=lambda x: digest([20261206, x["source_key"], x["source_row"]])):
            if row["source_key"] in seen_keys or row["source_family"] in seen_sources:
                continue
            selected.append(row); seen_keys.add(row["source_key"]); seen_sources.add(row["source_family"])
            if sum(x["instruction_id"] == key for x in selected) == per_id:
                break
        if sum(x["instruction_id"] == key for x in selected) != per_id:
            raise ValueError("insufficient distinct native tasks; do not silently refill")
    diagnostics = []
    for row in selected:
        checker = registry[row["instruction_id"]](row["instruction_id"])
        checker.build_description(**row["kwargs"])
        target = row["target"]
        probes = {"reference": target, "empty": "", "extra_text": target + "\nUNREQUESTED",
                  "deleted_character": target[:-1]}
        if target.swapcase() != target:
            probes["changed_case"] = target.swapcase()
        for kind, output in probes.items():
            diagnostics.append(dict(source_row=row["source_row"], kind=kind,
                output_changed=output != target,
                official=bool(checker.check_following(output)),
                case_sensitive=exact_copy_result(row["instruction_id"], row["kwargs"], output)))
    return selected, diagnostics, dict(
        source_rows=len(rows), eligible_by_id={k: len(v) for k, v in eligible.items()},
        exclusions=dict(excluded), selected_rows=len(selected), distinct_source_keys=len(seen_keys),
        distinct_source_texts=len(seen_sources), selected_by_id=dict(Counter(x["instruction_id"] for x in selected)),
        operation_families=3, diagnostics={kind: dict(n=sum(x["kind"] == kind for x in diagnostics),
            official_accept=sum(x["kind"] == kind and x["official"] for x in diagnostics),
            case_sensitive_accept=sum(x["kind"] == kind and x["case_sensitive"] for x in diagnostics))
            for kind in sorted({x["kind"] for x in diagnostics})})


def select_pm_fit(candidates, splits):
    """Original fit families only; never inspect validation/test outcomes."""
    protected_families = set().union(*(set(splits["groups"][k]) for k in ("tune", "diag", "select")))
    protected_owners = set().union(*(set(splits["owners"][k]) for k in ("tune", "diag", "select")))
    pool = [r for r in candidates if r["previous_partition"] == "fit"
            and not r["historically_exposed"] and r["source_split"] == "train"
            and r["mcq_eligibility"] == "eligible" and r["direct_status"] == "located_unique"]
    selected = {}
    for row in sorted(pool, key=lambda x: digest([20261206, x["task_id"]])):
        if row["family_id"] in protected_families or row["owner_id"] in protected_owners:
            raise ValueError("protected evaluation family/owner in fit pool")
        if row["family_id"] not in splits["groups"]["fit"] or row["owner_id"] not in splits["owners"]["fit"]:
            raise ValueError("not original fit allocation")
        selected.setdefault(row["family_id"], row)
    return list(selected.values()), len(pool)


def parse_tau_train(path):
    """Read only the standalone official train file, without importing Env/LLMs."""
    path = Path(path)
    if path.name != "tasks_train.py":
        raise ValueError("only explicit legacy train task file allowed")
    tree = ast.parse(path.read_text())
    value = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "TASKS_TRAIN" for t in n.targets))
    rows = []
    for node in value.elts:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "Task":
            raise ValueError("unexpected native task declaration")
        row = {}
        for k in node.keywords:
            if k.arg == "actions":
                actions = []
                for action in k.value.elts:
                    if not isinstance(action, ast.Call) or action.func.id != "Action":
                        raise ValueError("unexpected native action")
                    actions.append({a.arg: ast.literal_eval(a.value) for a in action.keywords})
                row[k.arg] = actions
            else:
                row[k.arg] = ast.literal_eval(k.value)
        rows.append(row)
    return rows


def load_tau_tools(root, names):
    """Import official state tools only, never the LLM-backed Env constructor."""
    result = {}
    for name in sorted(set(names)):
        path = Path(root) / "tau_bench/envs/retail/tools" / (name + ".py")
        spec = importlib.util.spec_from_file_location("native_" + name, path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        candidates = [x for x in vars(module).values() if isinstance(x, type)
                      and x.__module__ == module.__name__ and hasattr(x, "invoke")]
        if len(candidates) != 1:
            raise ValueError("ambiguous official tool")
        result[name] = candidates[0]
    return result


def replay_tau(data, actions, tools):
    state, observations = deepcopy(data), []
    for action in actions:
        try:
            observation = tools[action["name"]].invoke(state, **action["kwargs"])
        except Exception as exc:
            observation = "Error: " + type(exc).__name__ + ": " + str(exc)
        observations.append(observation)
    return state, observations


def native_db_hash(state):
    """Same sorted recursive representation as pinned tau-bench base.py."""
    def freeze(x):
        if isinstance(x, dict):
            return tuple((k, freeze(v)) for k, v in sorted(x.items()))
        if isinstance(x, list):
            return tuple(freeze(v) for v in x)
        if isinstance(x, set):
            return tuple(sorted(freeze(v) for v in x))
        return x
    return hashlib.sha256(str(freeze(state)).encode()).hexdigest()
