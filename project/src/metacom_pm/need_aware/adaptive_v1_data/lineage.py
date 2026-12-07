"""Versioned conservative story links for unreviewed fit families.

This narrow repair preserves existing split decisions, source words and targets.
Reviewed/controlled/held-out families require their own explicit migration; this
function cannot silently reassign them or rewrite previously admitted targets.
"""
from copy import deepcopy
import json

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import resolve
from .families import components


def link_unreviewed_fit(bundle, links_path, prior_reviews_path, guard, out):
    manifest = verify(bundle)
    verify(guard)
    sources = unique(readl(bundle / "source_index.private.jsonl"), "source_id")
    partitions = unique(readl(bundle / "family_split.jsonl"), "family_id")
    tasks = unique(readl(bundle / "runtime.private.jsonl"), "task_id")
    index = unique(readl(bundle / "task_index.host.private.jsonl"), "task_id")
    norms = unique(readl(bundle / "norm.private.jsonl"), "task_id")
    candidates = unique(readl(bundle / "native_candidates.private.jsonl"), "candidate_id")
    reviewed = readl(prior_reviews_path)
    links = readl(links_path)
    unique(links, "link_id")
    protected = set((guard / "forbidden_owners.private.txt").read_text().splitlines())
    affected = set()
    updated_sources = deepcopy(sources)
    for link in links:
        ids = link["source_ids"]
        if (not isinstance(ids, list) or len(ids) < 2 or len(set(ids)) != len(ids)
                or not set(ids) <= sources.keys() or link["status"] != "reviewed_link"
                or link["reviewer_kind"] not in {"ai", "human"} or not link["reviewer_id"]
                or not link["rationale"] or not link["timestamp"]
                or link["same_real_person_proven"] is not False
                or link["parent_manifest_sha256"] != file_sha(bundle / "manifest.json")
                or link["source_row_sha256"] != {sid: digest(sources[sid]) for sid in ids}):
            raise ValueError("source link lacks exact source/provenance binding")
        for sid in ids:
            affected.add(sources[sid]["family_id"])
            updated_sources[sid]["reviewed_near_duplicate_ids"] = sorted(
                set(updated_sources[sid].get("reviewed_near_duplicate_ids", [])) | (set(ids) - {sid}))
    if len(affected) < 2:
        raise ValueError("no distinct source families to link")
    member_ids = {sid for f in affected for sid in partitions[f]["connected_ids"]}
    if not member_ids <= sources.keys():
        raise ValueError("affected component has unavailable source members")
    if any(partitions[f]["split"] != "fit" for f in affected):
        raise ValueError("family link crosses a held-out split")
    for sid in member_ids:
        if sources[sid]["family_id"] not in affected or sources[sid]["owner_id"] in protected:
            raise ValueError("family link touches protected or mismatched sources")
    if any(candidates[r["candidate_id"]]["family_id"] in affected for r in reviewed):
        raise ValueError("previously reviewed target requires a separate migration")
    for tid, ix in index.items():
        if ix["family_id"] in affected:
            if (ix["split"] != "fit" or ix["origin_type"] != "native_human"
                    or norms[tid]["status"] != "unknown" or norms[tid].get("reviewer_ids")):
                raise ValueError("reviewed or controlled runtime requires a separate migration")
            resolve(tasks[tid], ix["family_id"], bundle)
    groups = readl(bundle / "group.private.jsonl")
    if any(g["contrast_edges"] for g in groups if g["family_id"] in affected):
        raise ValueError("reviewed group requires a separate migration")
    for row in readl(bundle / "fit.private.jsonl"):
        if row["family_id"] in affected:
            raise ValueError("existing fit targets require a separate migration")
    # Existing component membership is an explicit edge, even if a historical
    # fingerprint alone is no longer represented in the compact source index.
    linked = [deepcopy(updated_sources[sid]) for sid in sorted(member_ids)]
    for row in linked:
        row.setdefault("reviewed_near_duplicate_ids", []).extend(
            sid for sid in partitions[row["family_id"]]["connected_ids"] if sid != row["source_id"])
    merged = components(linked)
    mapping = {}
    for family, members in merged.items():
        for member in members:
            old = member["family_id"]
            if old in mapping and mapping[old] != family:
                raise ValueError("existing family was split")
            mapping[old] = family
    if len(set(mapping.values())) >= len(affected):
        raise ValueError("reviewed links do not join families")

    def repair(value, key=None):
        if isinstance(value, dict):
            return {k: repair(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [repair(v, key) for v in value]
        if isinstance(value, str):
            if key in {"family_id", "source_family", "group_id"}:
                return mapping.get(value, value)
            if key in {"source_ids", "evidence_refs", "reference_evidence_ids", "revoked_source_ids"}:
                for old, new in mapping.items():
                    if value.startswith(old + ":m"):
                        return new + value[len(old):]
        return value

    updated_sources = {sid: repair(row) for sid, row in updated_sources.items()}
    allocation = [row for row in partitions.values() if row["family_id"] not in affected]
    new_groups = [row for row in groups if row["family_id"] not in affected]
    for family, members in sorted(merged.items()):
        ids = sorted(m["source_id"] for m in members)
        allocation.append(dict(family_id=family, connected_ids=ids, split="fit",
            reason="reviewed conservative story link; fit preserved, not same-person proof",
            manifest_sha256=digest([updated_sources[sid] for sid in ids])))
        new_groups.append(dict(family_id=family,
            anchor_ids=[tid for g in groups if mapping.get(g["family_id"]) == family for tid in g["anchor_ids"]],
            contrast_edges=[], status="pending_source_review_not_group_supervision"))
    replacements = {"source_index.private.jsonl": list(updated_sources.values()),
                    "family_split.jsonl": allocation, "group.private.jsonl": new_groups}
    audiences = {}
    changed = []
    # Copy histories before rebinding runtime digests. No text replacement occurs.
    for rel, entry in manifest["files"].items():
        if rel in {"receipt.json", "runtime.private.jsonl"}:
            continue
        src = bundle / rel
        if src.suffix in {".json", ".jsonl"}:
            original = readl(src) if src.suffix == ".jsonl" else json.loads(src.read_text())
            updated = replacements.get(rel, repair(original))
        else:
            original = updated = None
        if original != updated:
            put(out / rel, updated, lines=src.suffix == ".jsonl")
            changed.append(rel)
        else:
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                stream.write(src.read_bytes())
            path.chmod(0o600)
        audiences[rel] = entry["audience"]
    runtime = []
    for tid, task in tasks.items():
        updated = repair(task)
        updated["history_sha256"] = file_sha(out / task["history_ref"])
        resolve(updated, mapping.get(index[tid]["family_id"], index[tid]["family_id"]), out)
        runtime.append(updated)
    put(out / "runtime.private.jsonl", runtime, lines=True)
    audiences["runtime.private.jsonl"] = "B_runtime"
    put(out / "source_link_reviews.private.jsonl", links, lines=True)
    put(out / "family_link_migration.host.private.json", dict(old_to_new=mapping,
        affected_task_ids=[t for t, i in index.items() if i["family_id"] in affected],
        source_link_reviews_sha256=file_sha(links_path), old_packages_retained=True))
    audiences["family_link_migration.host.private.json"] = "B_host_only"
    receipt = dict(status="A_UNREVIEWED_FIT_LINEAGE_RECONCILED", parent_manifest_sha256=file_sha(bundle / "manifest.json"),
        prior_reviews_sha256=file_sha(prior_reviews_path), guard_manifest_sha256=file_sha(guard / "manifest.json"),
        linked_old_families=len(affected), resulting_components=len(merged), changed_artifacts=changed,
        rebound_runtime_tasks=sum(a != b for a, b in zip(tasks.values(), runtime)), runtime_rows=len(runtime),
        source_words_changed=False, targets_changed=False, reviewed_targets_changed=False,
        split_reassigned=False, same_real_person_proven=False, model_calls=0, run_authorized=False)
    put(out / "receipt.json", receipt)
    seal(out, metadata=receipt, audiences=audiences)
    return receipt
