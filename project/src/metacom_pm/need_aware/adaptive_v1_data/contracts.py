"""A producer checks CONTRACTS_ZH; B owns runtime and algorithm implementation."""
from pathlib import Path
import json

from .artifacts import digest, file_sha, unique
from ..data.contracts import RuntimeTask
from ..data.history import HistoryResolver

FORBIDDEN = {"gold", "expected", "reference", "chosen", "rejected", "future",
             "review_score", "variant_label", "family_id", "split", "source_dataset"}
RUNTIME_FIELDS = {"schema_version", "task_id", "owner_id", "cutoff", "history_ref",
                  "history_sha256", "current_messages", "user_query",
                  "available_resource_catalog", "allowed_scope", "budget"}
SCOPE_FIELDS = {"owner_id", "cutoff", "source_ids", "revoked_source_ids", "skill_ids"}


def reject_hidden(value):
    if isinstance(value, dict):
        if {k.casefold() for k in value} & FORBIDDEN:
            raise ValueError("evaluation/lineage field in runtime")
        for item in value.values():
            reject_hidden(item)
    elif isinstance(value, list):
        for item in value:
            reject_hidden(item)


def validate_runtime(row):
    reject_hidden(row)
    if set(row) != RUNTIME_FIELDS or row["schema_version"] != "nac-runtime-v1":
        raise ValueError("runtime allowlist/schema mismatch")
    if type(row["cutoff"]) is not int or row["cutoff"] < 0:
        raise ValueError("cutoff must be an exclusive message index")
    if not all(isinstance(row[k], str) and row[k] for k in
               ("task_id", "owner_id", "history_ref", "history_sha256", "user_query")):
        raise ValueError("missing runtime identity")
    if Path(row["history_ref"]).is_absolute() or ".." in Path(row["history_ref"]).parts:
        raise ValueError("unsafe history ref")
    scope = row["allowed_scope"]
    if set(scope) != SCOPE_FIELDS or scope["owner_id"] != row["owner_id"] or scope["cutoff"] != row["cutoff"]:
        raise ValueError("scope identity mismatch")
    for key in ("source_ids", "revoked_source_ids", "skill_ids"):
        if not isinstance(scope[key], list) or len(set(scope[key])) != len(scope[key]):
            raise ValueError("invalid scope IDs")
    if set(scope["source_ids"]) & set(scope["revoked_source_ids"]):
        raise ValueError("revoked evidence offered")
    if set(row["available_resource_catalog"]) != {"memory_available", "skill_ids"}:
        raise ValueError("catalog allowlist mismatch")
    if row["available_resource_catalog"]["skill_ids"] != scope["skill_ids"]:
        raise ValueError("skill permission mismatch")
    if not isinstance(row["budget"], dict) or set(row["budget"]) != {"max_evidence_expansions", "max_pre_calls"}:
        raise ValueError("budget allowlist mismatch")
    for k, cap in (("max_evidence_expansions", 1), ("max_pre_calls", 2)):
        if type(row["budget"][k]) is not int or not 0 <= row["budget"][k] <= cap:
            raise ValueError("budget exceeds NAC limits")
    if not row["current_messages"] or row["current_messages"][-1] != dict(role="user", content=row["user_query"]):
        raise ValueError("query/current turn mismatch")
    for msg in row["current_messages"]:
        if set(msg) != {"role", "content"} or msg["role"] not in {"user", "assistant"} or not isinstance(msg["content"], str):
            raise ValueError("invalid message")
    return row


def resolve(row, family_id, root):
    validate_runtime(row)
    task = RuntimeTask(task_id=row["task_id"], dataset_revision="nac-v1",
        split="train", persona_group=row["owner_id"], source_family=family_id,
        history_ref=row["history_ref"], history_sha256=row["history_sha256"],
        cutoff=row["cutoff"], current_messages=row["current_messages"],
        user_query=row["user_query"], task_mode="generation")
    records = HistoryResolver(root).resolve(task)
    if {r.source_id for r in records} != set(row["allowed_scope"]["source_ids"]):
        raise ValueError("scope/history mismatch")
    if any(r.owner_id != row["owner_id"] or r.order >= row["cutoff"] for r in records):
        raise ValueError("owner/future leak")
    return records


def reader_rows(fit, allocation):
    """Versioned bridge to existing B READER_SCHEMA; group semantics stay sidecar."""
    from ..runtime.training import validate_fit_rows
    partitions = {r["family_id"]: r["split"] for r in allocation}
    unique(fit, "fit_id")
    out = []
    for r in fit:
        if r["split"] != "fit" or partitions.get(r["family_id"]) != "fit":
            raise ValueError("non-fit family in supervision")
        if not r["train_only_authorization"] or not r["quality_review_id"]:
            raise ValueError("missing admission provenance")
        rejected = r.get("rejected", [])
        if isinstance(rejected, str):
            rejected = [rejected]
        if bool(rejected) != r["pair_mask"]:
            raise ValueError("pair mask mismatch")
        out.append(dict(schema="naa-rl-train-fit-v1", example_id=r["fit_id"],
            group_id=r["group_id"], owner_id=r["origin"]["owner_id"],
            source_family=r["family_id"], split="fit", messages=r["messages"],
            messages_sha256=digest(r["messages"]), chosen=r["chosen"], rejected=rejected,
            pair_mask=r["pair_mask"], source_type="L3" if r["task_type"] in {"response", "skill", "protect"} else "L1",
            source_ids=r["reference_evidence_ids"], provenance=r["origin"],
            verification=dict(accepted=True, quality_review_id=r["quality_review_id"],
                              independent_human=False, task_type=r["task_type"])))
    validate_fit_rows(out)
    return out
