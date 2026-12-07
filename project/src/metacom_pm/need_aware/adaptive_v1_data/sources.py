"""Hash-bound, train-side source adapters. No formal test parser or model calls."""
from collections import Counter
import json
from pathlib import Path

from ..data.gpref import selected_array_rows
from .artifacts import digest, file_sha, put, readl, seal, verify
from .families import normalized


def bound(config, key):
    identity = config["inputs"][key]
    path = Path(identity["path"])
    if file_sha(path) != identity["sha256"]:
        raise ValueError("source changed: " + key)
    return path


def inventory(config, out):
    """Hashes are supplied by an explicit local invocation; no recursive data scan."""
    for key in config["inputs"]:
        bound(config, key)
    put(out / "input_bindings.private.json", config)
    split = readl(bound(config, "esconv_split"))
    legacy_split = {r["dialogue_id"]:r for r in readl(bound(config, "esconv_split_legacy"))}
    forbidden = set(bound(config, "forbidden_owners").read_text().split())
    old_fit = readl(bound(config, "esconv_old_fit"))
    old_ids = {r["owner_id"] for r in old_fit}
    # Only train/non-overlap records are decoded; test and validation remain opaque.
    legal = [r for r in split if r["split"] == "train" and not r["excluded_for_evoemo_overlap"]
             and legacy_split.get(r["dialogue_id"], {}).get("split") == "train"
             and not legacy_split[r["dialogue_id"]]["excluded_for_evoemo_overlap"]
             and r["dialogue_id"] not in forbidden]
    data = selected_array_rows(bound(config, "esconv").read_bytes(), {r["index"] for r in legal})
    source_rows, native = [], []
    for entry in legal:
        sid = entry["dialogue_id"]
        raw = data[entry["index"]]
        dialog = raw["dialog"]
        if not all(t["speaker"] in {"seeker", "supporter"} and isinstance(t["content"], str) for t in dialog):
            raise ValueError("unknown ESConv turn structure")
        msgs = [dict(role="user" if t["speaker"] == "seeker" else "assistant", content=t["content"]) for t in dialog]
        source_rows.append(dict(source_id=sid, dataset="ESConv", revision=config["inputs"]["esconv"]["sha256"],
            original_locator=dict(index=entry["index"]), owner_id=sid, family_id=None,
            source_split="project_train", exposure="prior_fit" if sid in old_ids else "legacy60_coordinates_unresolved",
            rights="academic_research_only_no_public_text", content_sha256=digest(raw),
            derived_from=[], fingerprints=[digest(normalized("\n".join(m["content"] for m in msgs)))],
            inherited_split="fit" if sid in old_ids else None, excluded_reasons=[]))
        native.append(dict(source_id=sid, messages=msgs, dialog=dialog))
    put(out / "source_index.private.jsonl", source_rows, lines=True)
    put(out / "esconv_train.private.jsonl", native, lines=True)
    mem = readl(bound(config, "memcalib_fit32"))
    if len(mem) != 32 or any(r["split"] != "fit" or r["provenance"]["source_split"] != "train" for r in mem):
        raise ValueError("expected inherited MemCalib fit32")
    # The historical 32-family allocation is reused, never the entire 3375-row candidate pool.
    put(out / "memcalib_fit32.private.jsonl", mem, lines=True)
    facts = dict(esconv_available_records=len(split),
        esconv_split_counts={str(k):v for k,v in Counter((r["split"],r["excluded_for_evoemo_overlap"]) for r in split).items()},
        esconv_readable_train=len(native), esconv_prior_fit=sum(r["inherited_split"] == "fit" for r in source_rows),
        memcalib_admitted_source_families=len({r["source_family"] for r in mem}),
        memcalib_native_atoms=sum(len(r["atom_supervision"]) for r in mem),
        unknowns=config["missing"], source_text_public=False, formal_test_opened=False)
    put(out / "receipt.json", facts)
    seal(out, metadata=facts)
    return facts
