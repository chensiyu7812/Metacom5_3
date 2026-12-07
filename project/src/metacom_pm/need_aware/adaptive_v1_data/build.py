"""Materialize actual source inputs and native auxiliary labels, with A-only norms."""
from collections import Counter
import json

from . import AUTHORITY
from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import reader_rows, resolve
from .families import allocate

SYSTEM = "You are a helpful conversational assistant. Respond to the current user request using only the available conversation."


def make_families(inventory_root, out, *, fit_count=240, dev_count=60):
    verify(inventory_root)
    sources = readl(inventory_root / "source_index.private.jsonl")
    allocation = allocate(sources, fit_count=fit_count, dev_count=dev_count)
    # Freeze first. Candidate replies and quality labels cannot select a split.
    put(out / "family_split.jsonl", allocation, lines=True)
    by_source = {s:row for row in allocation for s in row["connected_ids"]}
    natives = unique(readl(inventory_root / "esconv_train.private.jsonl"), "source_id")
    runtime, norms, candidates, groups, selected_sources, skipped, task_index = [], [], [], [], [], [], []
    fresh_counts = Counter()
    for src in sources:
        a = by_source[src["source_id"]]
        if a["split"] == "locked":
            continue
        native = natives[src["source_id"]]
        msgs = native["messages"]
        turns = [i for i,m in enumerate(msgs[:-1]) if i >= 4 and m["role"] == "user"
                 and msgs[i+1]["role"] == "assistant" and len(m["content"].split()) >= 12]
        if not turns:
            skipped.append(dict(source_id=src["source_id"], reason="no substantive native user target"))
            continue
        i = min(turns, key=lambda n:digest([20261207,src["source_id"],n]))
        family = a["family_id"]
        tid = "nac-" + digest([src["source_id"], i])[:24]
        history_ref = "histories/" + tid + ".json"
        put(out / history_ref, dict(owner_id=src["owner_id"], source_family=family, messages=msgs[:i]))
        ids = [f"{family}:m{j}" for j in range(i)]
        row = dict(schema_version="nac-runtime-v1", task_id=tid, owner_id=src["owner_id"],
            cutoff=i, history_ref=history_ref, history_sha256=file_sha(out / history_ref),
            current_messages=msgs[max(0,i-3):i+1], user_query=msgs[i]["content"],
            available_resource_catalog=dict(memory_available=bool(i),skill_ids=[]),
            allowed_scope=dict(owner_id=src["owner_id"],cutoff=i,source_ids=ids,revoked_source_ids=[],skill_ids=[]),
            budget=dict(max_evidence_expansions=1,max_pre_calls=2))
        resolve(row, family, out)
        # Previously fit sources contribute D3 source candidates, never new dev.
        if src["inherited_split"] is None:
            runtime.append(row)
            task_index.append(dict(task_id=tid,family_id=family,split=a["split"],source_id=src["source_id"],
                origin_type="native_human",exposure=src["exposure"],norm_status="unknown"))
            fresh_counts[a["split"]] += 1
            norms.append(dict(task_id=tid, family_id=family, origin_type="native_human", stratum="listening_support",
                variant_kind="native", required_goals=[], necessary_facts=[], allowed_behavior_sets=[],
                hard_constraints=[], soft_preferences=[], meaningful_unknowns=["case-level goals and skill applicability pending source review"],
                evidence_refs=ids, scope_judgement=[], applicability={},
                provenance=[dict(source_id=src["source_id"],turn=i,source_sha256=src["content_sha256"])],
                annotation_kind="source_native_unreviewed",status="unknown",reviewer_ids=[]))
            groups.append(dict(family_id=family,anchor_ids=[tid],contrast_edges=[],
                               status="pending_source_review_not_group_supervision"))
        candidates.append(dict(candidate_id=tid+"-native", task_id=tid,family_id=family,
            split=a["split"], messages=[dict(role="system",content=SYSTEM),*msgs[:i+1]],
            response=msgs[i+1]["content"], target_sha256=digest(msgs[i+1]["content"]),
            source_id=src["source_id"], source_turn=i+1, source_strategy=native["dialog"][i+1].get("annotation",{}),
            origin_type="native_human", source_only=True, semantic_admission="pending",
            exposure=src["exposure"], source_prefix_sha256=digest(msgs[:i+1])))
        selected_sources.append(dict(src, family_id=family))
    # D1/D2: actual original MemCalib ideal-use labels, separately identified auxiliary task.
    fit, aux_alloc, aux_sources = [], [], []
    for row in readl(inventory_root / "memcalib_fit32.private.jsonl"):
        family=row["source_family"]
        aux_alloc.append(dict(family_id=family,connected_ids=[row["example_id"]],split="fit",
            reason="inherited explicitly allocated fit32",manifest_sha256=digest(row["provenance"])))
        aux_sources.append(dict(source_id=row["example_id"], dataset="MemCalib",revision=row["provenance"]["revision"],
            original_locator=row["provenance"],owner_id=row["owner_id"],family_id=family,source_split="train",
            exposure="inherited_fit",rights=row["provenance"]["license"],content_sha256=digest(row),derived_from=[]))
        for atom in row["atom_supervision"]:
            target=json.dumps(dict(atom_id=atom["atom_id"],ideal_use_level=atom["u_star"]),sort_keys=True)
            prompt = row["messages"][-1]["content"] + "\n\nAuxiliary memory applicability task. For the quoted atom below, return its atom_id and ideal_use_level: A=Ignore, B=Bound (background/support), C=Control (decisive constraint). This is an atomic source-label task, not a natural-reply target.\n" + json.dumps(dict(atom_id=atom["atom_id"],text=atom["text"]),ensure_ascii=False)
            fid="nac-mem-"+digest([row["example_id"],atom["atom_id"]])[:24]
            fit.append(dict(fit_id=fid,task_id=fid,family_id=family,split="fit",task_type="memory",
                messages=[dict(role="system",content="Classify the applicability of a quoted memory to the current request."),dict(role="user",content=prompt)],
                chosen=target,rejected=[],pair_mask=False,group_id=family,
                reference_evidence_ids=[row["example_id"]+":"+atom["parent_memory_id"]],
                origin=dict(owner_id=row["owner_id"],dataset="MemCalib",source=row["provenance"],
                    target_origin="unchanged_native_u_star",natural_reply_gold=False,synthetic_memory=True),
                quality_review_id="native-label-integrity:"+digest(atom),train_only_authorization=AUTHORITY))
    for name,rows in (("runtime.private.jsonl",runtime),("norm.private.jsonl",norms),
        ("task_index.host.private.jsonl",task_index),
        ("group.private.jsonl",groups),("native_candidates.private.jsonl",candidates),
        ("source_index.private.jsonl",selected_sources+aux_sources),("aux_family_split.jsonl",aux_alloc),
        ("fit.private.jsonl",fit),("reader_fit.private.jsonl",reader_rows(fit,aux_alloc))):
        put(out/name,rows,lines=True)
    receipt=dict(status="A_DATA_READY_PARTIAL",native_runtime_rows=len(runtime),new_family_candidates=dict(fresh_counts),
        auxiliary_fit_rows=len(fit),auxiliary_families=len(aux_alloc),native_target_candidates=len(candidates),
        admitted_natural_response_targets=0,admitted_pairs=0,verified_change_keep_groups=0,
        runtime_has_gold=False,model_calls=0,formal_test_opened=False,
        skipped=skipped,missing=["source-specific natural target and norm review", "legacy60 source coordinates",
            "verified controlled variants", "skill6 fair controls and source review", "B actual fit outputs and blind ratings"])
    put(out/"receipt.json",receipt)
    audiences={"runtime.private.jsonl":"B_runtime","family_split.jsonl":"B_host_only",
        "task_index.host.private.jsonl":"B_host_only",
        "aux_family_split.jsonl":"B_train_host","reader_fit.private.jsonl":"B_training",
        "fit.private.jsonl":"B_training","receipt.json":"public_sanitized"}
    for p in (out/"histories").glob("*.json"):
        audiences[str(p.relative_to(out))]="B_runtime"
    seal(out,metadata=receipt,audiences=audiences)
    return receipt
