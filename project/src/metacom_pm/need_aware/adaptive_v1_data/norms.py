"""Freeze source-only reviews and explicitly authored controlled variants.

This module verifies provenance and structure, never assigns semantic labels.
Reviews are authored from input evidence before any candidate-output review.
"""
from collections import Counter
from copy import deepcopy

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import resolve
from .controlled_history import prepare_history, variant_task_id

MOVES = {"ordinary", "listen", "clarify", "analyze", "suggest", "information",
         "experience", "continuity", "repair", "conditional"}
LISTS = {"required_goals", "necessary_facts", "allowed_behavior_sets", "hard_constraints",
         "soft_preferences", "meaningful_unknowns", "evidence_refs", "scope_judgement",
         "provenance", "reviewer_ids"}


def validate_norm(norm, task, family):
    if norm["task_id"] != task["task_id"] or norm["family_id"] != family:
        raise ValueError("norm identity mismatch")
    if norm["reviewed_input_sha256"] != digest(task):
        raise ValueError("norm input changed since review")
    if norm["status"] not in {"verified", "partial", "unknown"}:
        raise ValueError("unsupported norm status")
    if not norm.get("review_timestamp") or not norm.get("annotation_kind"):
        raise ValueError("missing review provenance")
    if any(not isinstance(norm.get(k), list) for k in LISTS):
        raise ValueError("invalid norm list")
    allowed = set(task["allowed_scope"]["source_ids"]) | {"current:" + task["task_id"]}
    if not set(norm["evidence_refs"]) <= allowed:
        raise ValueError("norm references unavailable evidence")
    if norm["status"] == "verified" and not all(norm[k] for k in
            ("reviewer_ids", "required_goals", "allowed_behavior_sets", "provenance")):
        raise ValueError("verified norm lacks review or acceptable behaviors")
    for moves in norm["allowed_behavior_sets"]:
        if not moves or not set(moves) <= MOVES:
            raise ValueError("invalid behavior set")
    # These admission flags require separate control/intervention builders.
    if any(norm.get("applicability", {}).get(k) for k in
           ("skill6_controls_verified", "attribution_interventions_verified", "multiturn_replay_verified")):
        raise ValueError("source norm alone cannot admit experimental controls")


def review_norms(bundle, reviews_path, variants_path, out):
    manifest = verify(bundle)
    tasks = unique(readl(bundle / "runtime.private.jsonl"), "task_id")
    norms = unique(readl(bundle / "norm.private.jsonl"), "task_id")
    index = unique(readl(bundle / "task_index.host.private.jsonl"), "task_id")
    groups = unique(readl(bundle / "group.private.jsonl"), "family_id")
    allocation = {r["family_id"]: r["split"] for r in readl(bundle / "family_split.jsonl")}
    reviews = unique(readl(reviews_path), "task_id")
    variants = readl(variants_path) if variants_path else []
    unique(variants, "variant_id")
    previous_reviews = unique(readl(bundle / "source_reviews.private.jsonl"), "task_id") if (bundle / "source_reviews.private.jsonl").exists() else {}
    previous_edits = readl(bundle / "controlled_edits.private.jsonl") if (bundle / "controlled_edits.private.jsonl").exists() else []
    unique(previous_edits + variants, "variant_id")
    variant_tasks = {v["variant_id"]: variant_task_id(v) for v in previous_edits}
    binding_path = bundle / "history_edit_bindings.host.private.jsonl"
    history_bindings = readl(binding_path) if binding_path.exists() else []
    new_history_refs = set()
    for tid, norm in reviews.items():
        task = tasks[tid]
        validate_norm(norm, task, index[tid]["family_id"])
        resolve(task, norm["family_id"], bundle)
        norms[tid] = norm
        index[tid]["norm_status"] = norm["status"]
    source_reviews = dict(norms)
    for variant in variants:
        anchor = variant["anchor_id"]
        base = tasks[anchor]
        original = source_reviews[anchor]
        if anchor not in reviews or original["status"] != "verified":
            raise ValueError("variant requires reviewed native anchor")
        if allocation[original["family_id"]] not in {"fit", "dev"}:
            raise ValueError("variant of locked family")
        if variant["anchor_input_sha256"] != digest(base):
            raise ValueError("variant anchor changed")
        kind = variant["kind"]
        if kind not in {"change", "keep", "ambiguous"}:
            raise ValueError("invalid contrast")
        if not variant.get("rationale") or not variant.get("author_ids"):
            raise ValueError("variant requires explicit semantic review")
        query = variant["user_query"]
        has_history = "history_edits" in variant
        if not isinstance(query, str) or not query.strip() or (query == base["user_query"] and not has_history):
            raise ValueError("variant must change actual input")
        task = deepcopy(base)
        tid = variant_task_id(variant)
        if tid in tasks:
            raise ValueError("duplicate variant task")
        task.update(task_id=tid, user_query=query)
        task["current_messages"][-1]["content"] = query
        comparison = anchor
        if variant.get("compare_to_variant_id"):
            comparison = variant_tasks.get(variant["compare_to_variant_id"])
            if comparison not in tasks or norms[comparison]["family_id"] != original["family_id"]:
                raise ValueError("contrast requires a preceding variant in the same family")
        binding = None
        if has_history:
            binding = prepare_history(base, task, original["family_id"], variant,
                                      tasks[comparison], bundle, out)
            history_bindings.append(binding)
            new_history_refs.add(task["history_ref"])
        norm = deepcopy(original)
        for key, value in variant["norm_overrides"].items():
            if key not in LISTS - {"provenance", "reviewer_ids", "evidence_refs"} | {"applicability", "stratum"}:
                raise ValueError("invalid variant norm override")
            norm[key] = value
        norm.update(task_id=tid, origin_type="controlled_variant", variant_kind=kind,
                    annotation_kind="controlled_source_based_ai_review",
                    reviewed_input_sha256=digest(task), review_timestamp=variant["review_timestamp"],
                    reviewer_ids=variant["author_ids"], status=variant["status"])
        norm["evidence_refs"] = list(base["allowed_scope"]["source_ids"]) + ["current:" + tid]
        norm["provenance"] = original["provenance"] + [dict(
            anchor_task_id=anchor, anchor_input_sha256=digest(base),
            variant_id=variant["variant_id"], variant_spec_sha256=digest(variant),
            authoring="explicit controlled edit; not an observed user utterance",
            rationale=variant["rationale"])]
        if binding:
            norm["provenance"].append(deepcopy(binding))
        validate_norm(norm, task, original["family_id"])
        resolve(task, original["family_id"], out if has_history else bundle)
        task_index = dict(index[anchor], task_id=tid, origin_type="controlled_variant",
                          norm_status=norm["status"], anchor_task_id=anchor)
        tasks[tid], norms[tid], index[tid] = task, norm, task_index
        group = groups[original["family_id"]]
        edge = dict(a=comparison, b=tid, kind=kind,
            comparable_behavior_ids=variant["comparable_behavior_ids"],
            direction_or_allowed_sets=variant["direction_or_allowed_sets"],
            evidence_refs=["current:" + comparison, "current:" + tid],
            confidence=variant["confidence"], mask_reason=variant.get("mask_reason"))
        if binding:
            edge["evidence_refs"] += [e["source_id"] for e in binding["edits"]]
        if kind == "ambiguous" or norm["status"] != "verified" or norms[comparison]["status"] != "verified":
            if not edge["mask_reason"]:
                raise ValueError("uncertain edge requires mask reason")
        elif not edge["comparable_behavior_ids"] or not edge["direction_or_allowed_sets"]:
            raise ValueError("unmasked contrast lacks comparison semantics")
        group["anchor_ids"].append(tid)
        group["contrast_edges"].append(edge)
        group["status"] = "source_reviewed_controlled_group"
        variant_tasks[variant["variant_id"]] = tid
    replacements = {"runtime.private.jsonl": list(tasks.values()),
        "norm.private.jsonl": list(norms.values()), "task_index.host.private.jsonl": list(index.values()),
        "group.private.jsonl": list(groups.values())}
    audiences = {}
    for rel, entry in manifest["files"].items():
        if rel in {"receipt.json", "source_reviews.private.jsonl", "controlled_edits.private.jsonl",
                   "history_edit_bindings.host.private.jsonl"}:
            continue
        audiences[rel] = entry["audience"]
        if rel in replacements:
            put(out / rel, replacements[rel], lines=True)
        else:
            path = out / rel
            if rel in new_history_refs:
                if file_sha(path) != entry["sha256"]:
                    raise ValueError("controlled history conflicts with inherited artifact")
                continue
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as target:
                target.write((bundle / rel).read_bytes())
            path.chmod(0o600)
    combined_reviews = dict(previous_reviews, **reviews)
    put(out / "source_reviews.private.jsonl", list(combined_reviews.values()), lines=True)
    put(out / "controlled_edits.private.jsonl", previous_edits + variants, lines=True)
    if history_bindings:
        put(out / "history_edit_bindings.host.private.jsonl", history_bindings, lines=True)
    audiences.update({ref: "B_runtime" for ref in new_history_refs})
    edges = [e for g in groups.values() for e in g["contrast_edges"]]
    complete = sum({"change", "keep"} <= {e["kind"] for e in g["contrast_edges"]
                    if not e["mask_reason"]} for g in groups.values())
    receipt = dict(status="A_NORM_REVIEW_READY_PARTIAL", parent_manifest_sha256=file_sha(bundle / "manifest.json"),
        source_reviews=len(combined_reviews), source_reviews_added_or_revised=len(reviews),
        source_review_status=dict(Counter(r["status"] for r in combined_reviews.values())),
        controlled_variants=len(previous_edits)+len(variants), controlled_variants_added=len(variants),
        contrast_edges=dict(Counter(e["kind"] for e in edges)),
        complete_change_keep_groups=complete, native_tasks=sum(r.get("origin_type")!="controlled_variant" for r in index.values()),
        runtime_rows=len(tasks), independent_human_review=False, model_calls=0, actual_model_status="NOT_RUN",
        exposure_clearance="inherited; unresolved legacy screening is not cleared by norm review")
    if history_bindings:
        receipt.update(controlled_history_variants=len(history_bindings),
                       history_edges_with_fixed_current=sum(b["current_pair_invariant"] for b in history_bindings),
                       evidence_cache_identity="runtime/history/text hashes must bind source IDs")
    put(out / "receipt.json", receipt)
    audiences["receipt.json"] = "public_sanitized"
    seal(out, metadata=receipt, audiences=audiences)
    return receipt
