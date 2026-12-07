"""Append-only reconciliation of recovered exposure against frozen families."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .families import components, normalized

ES_SHA="aa0556c5b330562ba009c1cd5137486bfa2a7255f33225a6524cd58f7efdd9af"

def duplicate_links(natives, threshold=.85):
    """Conservative token-5gram overlap links for exclusion, not quality labels."""
    shingles={}; inverted=defaultdict(list); intersections=Counter()
    for row in sorted(natives,key=lambda r:r["source_id"]):
        sid=row["source_id"]
        words=normalized(" ".join(m["content"] for m in row["messages"])).split()
        grams={tuple(words[i:i+5]) for i in range(len(words)-4)}
        if len(grams)<100:
            continue
        shingles[sid]=grams
        for gram in grams:
            for other in inverted[gram]:
                intersections[(other,sid)]+=1
            inverted[gram].append(sid)
    links=[]
    for (a,b),n in sorted(intersections.items()):
        score=n/(len(shingles[a])+len(shingles[b])-n)
        if score>=threshold:
            links.append(dict(a=a,b=b,jaccard=score,shared_5grams=n,
                purpose="conservative duplicate isolation; not semantic equivalence or same-person proof"))
    return links


def reconcile_exposure(bundle, inventory, registry_path, config_path, out):
    original=verify(bundle); verify(inventory)
    registry=readl(registry_path)
    unique(registry,"audit_id")
    if len(registry)!=60 or Counter(r["source"] for r in registry)!={"ESConv":18,"WildFeedback":30,"MSC":12}:
        raise ValueError("recovered sixty-row registry incomplete")
    config=json.loads(config_path.read_text())
    for item in config["inputs"].values():
        if file_sha(item["path"])!=item["sha256"]:
            raise ValueError("source input changed since original inventory")
    if config["inputs"]["esconv"]["sha256"]!=ES_SHA:
        raise ValueError("ESConv recovered registry revision mismatch")
    forbidden=set(Path(config["inputs"]["forbidden_owners"]["path"]).read_text().split())
    sources=readl(inventory/"source_index.private.jsonl")
    explicit={r["original_key"] for r in registry if r["source"]=="ESConv"}
    if not explicit<={r["source_id"] for r in sources}:
        raise ValueError("ESConv recovered keys absent from verified train inventory")
    links=duplicate_links(readl(inventory/"esconv_train.private.jsonl"))
    closure=deepcopy(sources); by=unique(closure,"source_id")
    for link in links:
        by[link["a"]].setdefault("derived_from",[]).append(link["b"])
    connected=components(closure)
    blocked=set()
    for members in connected.values():
        if any(r["source_id"] in explicit or r["owner_id"] in forbidden for r in members):
            blocked.update(r["source_id"] for r in members)
    allocation=readl(bundle/"family_split.jsonl")
    by_source={s:r for r in allocation for s in r["connected_ids"]}
    duplicate_cross_split=[]
    for members in connected.values():
        selected=[by_source[r["source_id"]] for r in members if r["source_id"] in by_source]
        if {r["split"] for r in selected}>={"fit","dev"}:
            ids=[r["source_id"] for r in members];blocked.update(ids);duplicate_cross_split.append(ids)
    bad_families={r["family_id"] for r in allocation if set(r["connected_ids"]) & blocked}
    exclusions=[]
    for row in allocation:
        if row["family_id"] in bad_families:
            exclusions.append(dict(family_id=row["family_id"],source_ids=row["connected_ids"],
                previous_split=row["split"],exposure="previously_exposed_development",
                reason="recovered exposure or conservatively linked component; preserve old diagnostic seal"))
            row.update(split="locked",reason="recovered exposure exclusion; prior seal retained",
                       manifest_sha256=digest([row, file_sha(registry_path)]))
    replacements={"family_split.jsonl":allocation}; removed={}; excluded_histories=set()
    for rel in ("runtime.private.jsonl","task_index.host.private.jsonl","norm.private.jsonl",
                "group.private.jsonl","native_candidates.private.jsonl","fit.private.jsonl",
                "reader_fit.private.jsonl","source_index.private.jsonl"):
        rows=readl(bundle/rel);kept=[];count=0
        task_family={r["task_id"]:r["family_id"] for r in readl(bundle/"task_index.host.private.jsonl")}
        for row in rows:
            fid=row.get("family_id",row.get("source_family",task_family.get(row.get("task_id"))))
            if fid in bad_families or row.get("source_id") in blocked:
                count+=1
                if rel=="runtime.private.jsonl":excluded_histories.add(row["history_ref"])
                continue
            if row.get("exposure")=="legacy60_coordinates_unresolved":
                row=dict(row,exposure="verified_unexposed",
                    exposure_check=dict(registry_sha256=file_sha(registry_path),
                        inherited_forbidden_sha256=config["inputs"]["forbidden_owners"]["sha256"],
                        scope="not in recovered ESConv18, inherited protection, or linked available-source components; not a claim about unrecorded exposure"))
            kept.append(row)
        replacements[rel]=kept;removed[rel]=count
    # Drop every blocked history, including old-fit candidate histories outside runtime.
    for rel in original["files"]:
        if rel.startswith("histories/"):
            if json.loads((bundle/rel).read_text())["source_family"] in bad_families:
                excluded_histories.add(rel)
    audiences={}
    for rel,entry in original["files"].items():
        if rel=="receipt.json" or rel in excluded_histories:
            continue
        audiences[rel]=entry["audience"]
        if rel in replacements:
            put(out/rel,replacements[rel],lines=True)
        else:
            path=out/rel;path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            with path.open("xb") as target:target.write((bundle/rel).read_bytes())
            path.chmod(0o600)
    put(out/"exposure_exclusions.host.private.jsonl",exclusions,lines=True)
    put(out/"near_duplicate_exclusion_links.private.jsonl",links,lines=True)
    put(out/"recovered_exposure_registry.private.jsonl",registry,lines=True)
    receipt=dict(status="A_EXPOSURE_RECONCILED",parent_manifest_sha256=file_sha(bundle/"manifest.json"),
        registry_sha256=file_sha(registry_path),explicit_ESConv_exposure=len(explicit),
        linked_blocked_sources=len(blocked),blocked_families=len(bad_families),
        near_duplicate_links=len(links),cross_split_duplicate_components=len(duplicate_cross_split),
        removed_rows=removed,removed_histories=len(excluded_histories),
        runtime_rows=len(replacements["runtime.private.jsonl"]),
        native_candidate_rows=len(replacements["native_candidates.private.jsonl"]),
        runtime_split_counts=dict(Counter(r["split"] for r in replacements["task_index.host.private.jsonl"])),
        old_files_overwritten=0,model_calls=0,formal_test_opened=False,
        remaining=["WildFeedback720 original_idx screening reconstruction is separate", "MSC prior62 remains pending; no MSC fit/dev admitted"])
    audiences["exposure_exclusions.host.private.jsonl"]="B_host_only"
    audiences["receipt.json"]="public_sanitized"
    put(out/"receipt.json",receipt);seal(out,metadata=receipt,audiences=audiences)
    return receipt
