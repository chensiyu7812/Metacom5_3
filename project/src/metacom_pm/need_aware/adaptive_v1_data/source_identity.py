"""Source-frame supplement bound to unchanged runtime/history seals (host only).

It does not edit runtime allowlists or infer identity from words/role names.
ESConv is human-source; controlled variants retain their separate origin flag.
Other datasets stay unknown unless a separate actual deployment log establishes
same-agent identity. No such log is accepted implicitly by this builder.
"""
from collections import Counter
import json

from metacom_pm.rl1v3.semcap.identity import classify_source
from .artifacts import digest, file_sha, put, readl, seal, unique, verify


def build_source_identity(runtime_roots, source_bundle, out):
    verify(source_bundle)
    sources = unique(readl(source_bundle/"source_index.private.jsonl"), "source_id")
    bindings, packages = [], []
    for root in runtime_roots:
        verify(root)
        manifest_sha = file_sha(root/"manifest.json")
        if manifest_sha in packages:
            raise ValueError("duplicate runtime package")
        packages.append(manifest_sha)
        index = unique(readl(root/"task_index.host.private.jsonl"), "task_id")
        tasks = unique(readl(root/"runtime.private.jsonl"), "task_id")
        for tid, task in tasks.items():
            entry = index[tid]
            source = sources[entry["source_id"]]
            history = json.loads((root/task["history_ref"]).read_text())
            if (history["owner_id"] != task["owner_id"] or
                    file_sha(root/task["history_ref"]) != task["history_sha256"] or
                    history["source_family"] != entry["family_id"] or
                    entry["family_id"] != source["family_id"]):
                raise ValueError("source/runtime/history binding mismatch")
            identity = classify_source(source["dataset"])
            bindings.append(dict(task_id=tid, runtime_package_manifest_sha256=manifest_sha,
                runtime_sha256=digest(task), history_sha256=task["history_sha256"],
                source_id=source["source_id"], source_family=entry["family_id"],
                dataset=source["dataset"], source_revision=source["revision"],
                source_content_sha256=source["content_sha256"], input_origin=entry["origin_type"],
                situation=identity.situation, basis=identity.basis, same_agent_log_match=False,
                source_author_note=identity.note, destination="host_source_frame_only"))
    if not bindings:
        raise ValueError("no runtime bindings")
    receipt = dict(status="A_SOURCE_IDENTITY_SUPPLEMENT_READY", rows=len(bindings),
        runtime_manifests=packages, source_manifest_sha256=file_sha(source_bundle/"manifest.json"),
        situations=dict(Counter(r["situation"] for r in bindings)),
        input_origins=dict(Counter(r["input_origin"] for r in bindings)),
        old_seals_changed=False, model_calls=0, same_agent_inferred_from_role=False)
    put(out/"source_identity.host.private.jsonl", bindings, lines=True)
    put(out/"receipt.json", receipt)
    seal(out, metadata=receipt, audiences={"source_identity.host.private.jsonl": "B_host_only",
                                         "receipt.json": "public_sanitized"})
    return receipt
