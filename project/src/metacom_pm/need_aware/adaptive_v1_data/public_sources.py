"""Hash-bound public acquisition inventory; unresolved sources remain review-only."""
import json
from pathlib import PurePosixPath
import tarfile

from .artifacts import digest, file_sha, put, seal
from .families import components, normalized

WF_REVISION = "8b1a3e530b949d6aacfad6ba8912e209a05bc846"
WF_SHA = "fac471a1983c3bc0c5f3f80b6fde915d58505bb89f9fa2e7c2c7d4e9b42fb391"
WF_CARD_SHA = "703961ead61ca303bc60626372bf5d8dc2b4a20519a7a11f3411fa99ed7d635e"
MSC_SHA = "e640e37cf4317cd09fc02a4cd57ef130a185f23635f4003b0cee341ffcb45e60"


def wildfeedback_index(rows, *, revision):
    index = []
    for offset, row in enumerate(rows):
        if set(row) != {"conversations", "chosen", "rejected"}:
            raise ValueError("WildFeedback schema drift")
        messages = row["conversations"]
        if not messages or messages[-1]["from"] != "human":
            raise ValueError("WildFeedback input does not end in user turn")
        fingerprints, prefix = [], []
        for m in messages:
            if set(m) != {"from", "value"} or m["from"] not in {"human", "gpt"} or not isinstance(m["value"], str):
                raise ValueError("invalid WildFeedback conversation")
            prefix.append([m["from"], normalized(m["value"])])
            # Conservative shared-prefix links; generic greetings do not join all users.
            if len(prefix) >= 3 and sum(len(x[1]) for x in prefix) >= 256:
                fingerprints.append(digest(prefix))
        fingerprints.append(digest([[m["from"], normalized(m["value"])] for m in messages]))
        for key in ("chosen", "rejected"):
            if set(row[key]) != {"from", "value"} or row[key]["from"] != "gpt" or not isinstance(row[key]["value"], str):
                raise ValueError("invalid preference response")
        index.append(dict(source_id=f"wildfeedback:{revision}:{offset}",dataset="WildFeedback",revision=revision,
            original_locator=dict(file="wildfeedback.json",json_array_index=offset),
            owner_id=None,owner_basis="not provided by released preference configuration",
            source_split="released_unsplit",exposure="legacy60_coordinates_unresolved",
            rights="ODC-By per pinned official dataset card; attribution required",
            content_sha256=digest(row),input_sha256=digest(messages),derived_from=[],fingerprints=fingerprints,
            preferred_target_sha256=digest(row["chosen"]),dispreferred_target_sha256=digest(row["rejected"]),
            target_origin="release may contain model-generated preferred responses; per-row origin unresolved",
            semantic_admission="pending_source_and_response_review",train_eligible=False,
            excluded_reasons=["unresolved official train allocation and legacy screening",
                              "no case-level quality or pair review; unknown cross-conversation owner"]))
    groups = components(index)
    for family, members in groups.items():
        for row in members:
            row["family_id"] = family
    return index


def audit_public_sources(source_root, out):
    wf = source_root / "WildFeedback.wildfeedback.json"
    card = source_root / "WildFeedback.README.md"
    msc = source_root / "msc_v0.1.tar.gz"
    if file_sha(wf) != WF_SHA or file_sha(msc) != MSC_SHA or file_sha(card) != WF_CARD_SHA:
        raise ValueError("public source does not match pinned official release")
    if "license: odc-by" not in card.read_text():
        raise ValueError("pinned source card license needs review")
    index = wildfeedback_index(json.loads(wf.read_text()), revision=WF_REVISION)
    archive_index = []
    with tarfile.open(msc) as archive:
        # List metadata only. No evaluation member, global persona file or summary is opened.
        for member in archive.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or member.issym() or member.islnk():
                raise ValueError("unsafe archive member")
            if member.isfile():
                archive_index.append(dict(member=member.name,bytes=member.size,
                    candidate_train_file=path.name=="train.txt",content_read=False))
    put(out / "wildfeedback_source_index.private.jsonl", index, lines=True)
    put(out / "msc_archive_index.private.jsonl", archive_index, lines=True)
    source_receipt = dict(WildFeedback=dict(revision=WF_REVISION,sha256=WF_SHA,bytes=wf.stat().st_size,
        card_sha256=file_sha(card),origin=f"https://huggingface.co/datasets/microsoft/WildFeedback/tree/{WF_REVISION}",
        rows=len(index),exact_or_shared_prefix_components=len({r["family_id"] for r in index}),
        owner_linkage_complete=False,train_eligible=0,targets_admitted=0,pairs_admitted=0),
        MSC=dict(revision="msc_v0.1",sha256=MSC_SHA,bytes=msc.stat().st_size,
            origin="https://parl.ai/downloads/msc/msc_v0.1.tar.gz",archive_files=len(archive_index),
            candidate_train_members=sum(r["candidate_train_file"] for r in archive_index),
            contents_read=0,license_status="data license not located in archive or project page; held from training"))
    receipt = dict(status="PUBLIC_SOURCE_REVIEW_INVENTORY",sources=source_receipt,
        model_calls=0,formal_test_content_opened=False,fit_admitted=0,
        missing=["WildFeedback upstream conversation/owner coordinates and original train allocation",
                 "legacy60 source screening coordinates", "source-specific quality review", "MSC data-use license evidence"])
    put(out / "receipt.json", receipt)
    seal(out, metadata=receipt, audiences={"receipt.json":"public_sanitized"})
    return receipt
