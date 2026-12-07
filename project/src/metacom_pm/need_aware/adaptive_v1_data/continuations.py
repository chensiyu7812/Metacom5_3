"""Materialize selected native fit continuations without exposing their targets.

Selection is input-only and pre-existing family allocation remains fixed. New
runtime rows contain only the strict-past history and current user message.
Semantic norms/controlled variants are authored separately before target review.
"""
from copy import deepcopy

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import resolve


def materialize_continuations(bundle, selected_path, out):
    manifest = verify(bundle)
    selected = readl(selected_path)
    unique(selected, "candidate_id")
    unique(selected, "task_id")
    if not selected:
        raise ValueError("empty continuation selection")
    candidates = unique(readl(bundle/"native_candidates.private.jsonl"), "candidate_id")
    sources = unique(readl(bundle/"source_index.private.jsonl"), "source_id")
    allocation = unique(readl(bundle/"family_split.jsonl"), "family_id")
    tasks = unique(readl(bundle/"runtime.private.jsonl"), "task_id")
    norms = unique(readl(bundle/"norm.private.jsonl"), "task_id")
    index = unique(readl(bundle/"task_index.host.private.jsonl"), "task_id")
    groups = unique(readl(bundle/"group.private.jsonl"), "family_id")
    excluded_path = bundle/"exposure_exclusions.host.private.jsonl"
    excluded = {r["family_id"] for r in readl(excluded_path)} if excluded_path.exists() else set()
    additions, new_history = [], set()
    binding_name = "continuation_bindings.host.private.jsonl"
    old_bindings = readl(bundle/binding_name) if (bundle/binding_name).exists() else []
    for x in selected:
        c = candidates[x["candidate_id"]]
        src = sources[c["source_id"]]
        family, tid = c["family_id"], c["task_id"]
        if (c["split"] != "fit" or allocation[family]["split"] != "fit" or family in excluded or
                c["origin_type"] != "native_human" or src["dataset"] != "ESConv" or
                c["exposure"] not in {"prior_fit", "inherited_fit", "verified_unexposed"}):
            raise ValueError("continuation is not an admitted native fit source")
        if (x["messages"] != c["messages"] or x["messages_sha256"] != digest(c["messages"]) or
                x["source_id"] != c["source_id"] or x["family_id"] != family or x["task_id"] != tid or
                x["source_turn"] != c["source_turn"] or src["family_id"] != family):
            raise ValueError("selected input differs from its sealed native candidate")
        messages = deepcopy(c["messages"][1:])
        cutoff = len(messages)-1
        if (cutoff < 4 or c["source_turn"] != len(messages) or messages[-1]["role"] != "user" or
                any(set(m) != {"role", "content"} or m["role"] not in {"user", "assistant"} for m in messages)):
            raise ValueError("invalid native user cutoff/messages")
        if tid in tasks:
            t = tasks[tid]
            history = resolve(t, family, bundle)
            if ([dict(role=r.speaker, content=r.original_text) for r in history] != messages[:-1] or
                    t["user_query"] != messages[-1]["content"] or t["owner_id"] != src["owner_id"] or
                    t["cutoff"] != cutoff or t["current_messages"] != messages[max(0, cutoff-3):] or
                    index[tid]["family_id"] != family or index[tid]["source_id"] != src["source_id"]):
                raise ValueError("existing runtime differs from selected native prefix")
            continue
        ref = "histories/"+tid+".json"
        put(out/ref, dict(owner_id=src["owner_id"], source_family=family, messages=messages[:-1]))
        new_history.add(ref)
        ids = [f"{family}:m{j}" for j in range(cutoff)]
        t = dict(schema_version="nac-runtime-v1", task_id=tid, owner_id=src["owner_id"], cutoff=cutoff,
            history_ref=ref, history_sha256=file_sha(out/ref), current_messages=messages[max(0, cutoff-3):],
            user_query=messages[-1]["content"], available_resource_catalog=dict(memory_available=True, skill_ids=[]),
            allowed_scope=dict(owner_id=src["owner_id"], cutoff=cutoff, source_ids=ids, revoked_source_ids=[], skill_ids=[]),
            budget=dict(max_evidence_expansions=1, max_pre_calls=2))
        resolve(t, family, out)
        tasks[tid] = t
        index[tid] = dict(task_id=tid, family_id=family, split="fit", source_id=src["source_id"],
            origin_type="native_human", exposure=c["exposure"], exposure_check=src.get("exposure_check"), norm_status="unknown")
        norms[tid] = dict(task_id=tid, family_id=family, origin_type="native_human", stratum="listening_support",
            variant_kind="native", required_goals=[], necessary_facts=[], allowed_behavior_sets=[], hard_constraints=[],
            soft_preferences=[], meaningful_unknowns=["source-input review pending"], evidence_refs=ids,
            scope_judgement=[], applicability={}, provenance=[dict(source_id=src["source_id"], turn=cutoff,
            source_sha256=src["content_sha256"])], annotation_kind="source_native_unreviewed", status="unknown", reviewer_ids=[])
        if family not in groups:
            groups[family] = dict(family_id=family, anchor_ids=[], contrast_edges=[], status="pending_source_review_not_group_supervision")
        groups[family]["anchor_ids"].append(tid)
        additions.append(dict(task_id=tid, family_id=family, runtime_sha256=digest(t), history_sha256=t["history_sha256"]))
    replacements = {"runtime.private.jsonl": list(tasks.values()), "norm.private.jsonl": list(norms.values()),
        "task_index.host.private.jsonl": list(index.values()), "group.private.jsonl": list(groups.values())}
    audiences = {}
    for rel, entry in manifest["files"].items():
        if rel in {"receipt.json", binding_name}:
            continue
        audiences[rel] = entry["audience"]
        if rel in replacements:
            put(out/rel, replacements[rel], lines=True)
        elif rel in new_history:
            # Initial family construction also archived histories for inherited
            # fit sources without runtime rows. Reuse only exact sealed bytes.
            if file_sha(out/rel) != entry["sha256"]:
                raise ValueError("new continuation history collides with inherited file")
        else:
            p = out/rel
            p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with p.open("xb") as f:
                f.write((bundle/rel).read_bytes())
            p.chmod(0o600)
    receipt = dict(status="A_NATIVE_CONTINUATION_RUNTIME_PREPARED", selected=len(selected), new_runtime_rows=len(additions),
        existing_runtime_rows_reused=len(selected)-len(additions), runtime_rows=len(tasks),
        selected_inputs_sha256=file_sha(selected_path), parent_manifest_sha256=file_sha(bundle/"manifest.json"),
        split_changed=False, new_targets_admitted=0, new_groups_verified=0, model_calls=0, formal_test_opened=False)
    put(out/binding_name, old_bindings+additions, lines=True)
    put(out/"receipt.json", receipt)
    audiences.update({ref: "B_runtime" for ref in new_history})
    audiences.update({"continuation_bindings.host.private.jsonl": "B_host_only", "receipt.json": "public_sanitized"})
    seal(out, metadata=receipt, audiences=audiences)
    return receipt
