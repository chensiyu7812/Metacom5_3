"""Observed source replay with real append/reload and prefix-only runtime views.

Released assistant turns are source history, never this agent's new outputs.
The fixed continuation is not a causal response to a model under evaluation.
Only History's persistence API is reused; its live-agent attribution is not.
"""
from copy import deepcopy
import json

from ..agent.companion import History
from ..memory.writer import MemoryStore, MemoryWriter
from .artifacts import canonical, digest, file_sha, put, readl, seal, sha, unique, verify
from .contracts import resolve
from .norms import validate_norm

MODE = "observational_fixed_source_replay"


def checkpoint_task(original, family, messages, cutoff):
    """Deterministic task and exact prefix bytes, usable before norm authoring."""
    if (type(cutoff) is not int or not 0 < cutoff <= original["cutoff"]
            or len(messages) != original["cutoff"] + 1
            or messages[cutoff]["role"] != "user"):
        raise ValueError("invalid replay checkpoint")
    for message in messages:
        if (set(message) != {"role", "content"} or message["role"] not in {"user", "assistant"}
                or not isinstance(message["content"], str)):
            raise ValueError("invalid source message")
    task = deepcopy(original)
    tid = "nacmulti-" + digest([original["task_id"], digest(original), cutoff])[:24]
    history = dict(owner_id=original["owner_id"], source_family=family, messages=messages[:cutoff])
    task.update(task_id=tid, cutoff=cutoff, history_ref="histories/" + tid + ".json",
                history_sha256=sha(canonical(history) + b"\n"),
                current_messages=messages[max(0, cutoff-3):cutoff+1],
                user_query=messages[cutoff]["content"])
    # No skill is silently admitted by a source-replay review.
    task["available_resource_catalog"] = dict(memory_available=True, skill_ids=[])
    task["allowed_scope"] = dict(owner_id=task["owner_id"], cutoff=cutoff,
        source_ids=[f"{family}:m{i}" for i in range(cutoff)], revoked_source_ids=[], skill_ids=[])
    return task, history


def reload_source(path, owner, family, expected, source_binding):
    """Validate hash chain AND owner/source identity AND exact released prefix."""
    loaded = History(owner, path=path, source_family=family)
    actual = []
    for turn in loaded.turns:
        if (turn.get("owner_id") != owner or turn.get("source_family") != family
                or turn.get("source_binding") != source_binding or turn.get("origin") != MODE):
            raise ValueError("replay owner/source binding mismatch")
        actual.append(dict(role=turn["role"], content=turn["text"]))
    if actual != expected:
        raise ValueError("reloaded history differs from exact source prefix")
    return loaded, actual


def prepare_replay(bundle, reviews_path, out):
    """Build reviewed dev episodes; no target, generated reply or fit row is read."""
    verify(bundle)
    tasks = unique(readl(bundle / "runtime.private.jsonl"), "task_id")
    norms = unique(readl(bundle / "norm.private.jsonl"), "task_id")
    index = unique(readl(bundle / "task_index.host.private.jsonl"), "task_id")
    splits = unique(readl(bundle / "family_split.jsonl"), "family_id")
    sources = unique(readl(bundle / "source_index.private.jsonl"), "source_id")
    reviews = readl(reviews_path)
    unique(reviews, "source_task_id")
    runtime, private_norms, host, task_index, families = [], [], [], [], set()
    audiences = {}
    total_appends = total_reloads = assistant_turns = consecutive = 0
    for review in reviews:
        original = tasks[review["source_task_id"]]
        ix = index[original["task_id"]]
        family, owner = ix["family_id"], original["owner_id"]
        source = sources[ix["source_id"]]
        if (family in families or ix["split"] != "dev" or splits[family]["split"] != "dev"
                or ix["origin_type"] != "native_human" or norms[original["task_id"]]["status"] != "verified"
                or source["dataset"] != "ESConv" or source["owner_id"] != owner or source["family_id"] != family):
            raise ValueError("replay requires distinct reviewed native ESConv dev families")
        if (review["source_runtime_sha256"] != digest(original) or review["mode"] != MODE
                or review["status"] != "verified" or review["reviewer_kind"] not in {"ai", "human"}
                or not review["reviewer_id"] or not review["timestamp"]):
            raise ValueError("replay review does not bind source/protocol")
        records = resolve(original, family, bundle)
        if [r.order for r in records] != list(range(original["cutoff"])):
            raise ValueError("replay source history is not a complete prefix")
        messages = [dict(role=r.speaker, content=r.original_text) for r in records]
        messages.append(dict(role="user", content=original["user_query"]))
        if original["current_messages"] != messages[max(0, original["cutoff"]-3):]:
            raise ValueError("source current messages disagree with history")
        points = review["checkpoints"]
        cuts = [p["cutoff"] for p in points]
        if (len(cuts) < 2 or any(type(c) is not int for c in cuts)
                or cuts != sorted(set(cuts)) or cuts[-1] != original["cutoff"]):
            raise ValueError("checkpoints must advance uniquely to the source anchor")
        eid = "nacepisode-" + digest([original["task_id"], digest(review)])[:24]
        source_binding = digest(dict(parent=file_sha(bundle / "manifest.json"), source=source,
                                    original_runtime_sha256=digest(original)))
        log_ref = "replay_logs/" + eid + ".jsonl"
        path = out / log_ref
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Reserve a private fresh log before invoking the existing append API.
        with path.open("x"):
            pass
        path.chmod(0o600)
        log = History(owner, path=path, source_family=family)
        snapshots = []
        for ordinal, point in enumerate(points):
            cutoff = point["cutoff"]
            task, history = checkpoint_task(original, family, messages, cutoff)
            norm = deepcopy(point["norm"])
            validate_norm(norm, task, family)
            if norm["status"] != "verified" or norm["origin_type"] != "native_human":
                raise ValueError("checkpoint needs an input-bound verified native norm")
            before = len(log.turns)
            for message in messages[before:cutoff]:
                log.add(message["role"], message["content"], owner_id=owner,
                        source_family=family, source_binding=source_binding, origin=MODE)
                # Reopen after every actual append, not only in-memory verification.
                log, _ = reload_source(path, owner, family, messages[:len(log.turns)], source_binding)
                total_appends += 1
                total_reloads += 1
                assistant_turns += int(message["role"] == "assistant")
            log, loaded_messages = reload_source(path, owner, family, messages[:cutoff], source_binding)
            total_reloads += 1
            history["messages"] = loaded_messages
            put(out / task["history_ref"], history)
            if file_sha(out / task["history_ref"]) != task["history_sha256"]:
                raise ValueError("checkpoint prefix bytes changed")
            legal = resolve(task, family, out)
            store = MemoryWriter(dataset="ESConv").write(legal, owner_id=owner, source_family=family, cutoff=cutoff)
            store_ref = "stores/" + task["task_id"] + ".json"
            put(out / store_ref, store.to_dict())
            restored = MemoryStore.from_dict(json.loads((out / store_ref).read_text()))
            if restored.to_dict() != store.to_dict():
                raise ValueError("memory store reload changed content")
            if any(u.fact_subject != "not_determined" or u.preference_holder != "not_determined"
                   or (u.speaker == "assistant" and u.speaker_role != "earlier_assistant_unestablished")
                   for u in restored.units):
                raise ValueError("source history was misattributed to the evaluated agent")
            norm["applicability"].update(multiturn_replay_verified=True, replay_review_sha256=digest(review))
            runtime.append(task)
            private_norms.append(norm)
            task_index.append(dict(ix, task_id=task["task_id"], source_task_id=original["task_id"],
                                   norm_status="verified"))
            snapshots.append(dict(task_id=task["task_id"], ordinal=ordinal, cutoff=cutoff,
                runtime_sha256=digest(task), history_ref=task["history_ref"], history_sha256=task["history_sha256"],
                chain_head=log.head(), chain_file_prefix_sha256=file_sha(path), appended_turns=cutoff-before,
                store_ref=store_ref, store_sha256=file_sha(out / store_ref), store_id=restored.store_id))
            audiences[task["history_ref"]] = "B_runtime"
            audiences[store_ref] = "B_host_only"
            if ordinal and not any(m["role"] == "assistant" for m in messages[cuts[ordinal-1]:cutoff]):
                consecutive += 1
        host.append(dict(episode_id=eid, source_task_id=original["task_id"], family_id=family, owner_id=owner,
            split="dev", mode=MODE, source_binding=source_binding, source_runtime_sha256=digest(original),
            log_ref=log_ref, log_sha256=file_sha(path), checkpoints=snapshots,
            new_outputs_inserted_into_source=False, causal_feedback_claim=False))
        audiences[log_ref] = "B_host_only"
        families.add(family)
    if not host:
        raise ValueError("no reviewed replay episodes")
    for rel, rows, audience in [
        ("runtime.private.jsonl", runtime, "B_runtime"), ("norm.private.jsonl", private_norms, "A_only"),
        ("replay.host.private.jsonl", host, "B_host_only"), ("replay_reviews.private.jsonl", reviews, "A_only"),
        ("task_index.host.private.jsonl", task_index, "B_host_only"),
        ("family_split.jsonl", [splits[f] for f in sorted(families)], "B_host_only")]:
        put(out / rel, rows, lines=True)
        audiences[rel] = audience
    receipt = dict(status="A_OBSERVED_REPLAY_MATERIAL_READY", mode=MODE, episodes=len(host),
        independent_dev_families=len(families), checkpoints=len(runtime), actual_source_turn_appends=total_appends,
        actual_history_disk_reloads=total_reloads, actual_store_disk_reloads=len(runtime),
        source_assistant_turns=assistant_turns, transitions_without_intervening_assistant=consecutive,
        generated_turns=0, model_calls=0, actual_model_status="NOT_RUN", run_authorized=False,
        causal_feedback_claim=False, natural_training_targets_added=0, complete_change_keep_groups_added=0,
        parent_manifest_sha256=file_sha(bundle / "manifest.json"), reviews_sha256=file_sha(reviews_path),
        limitations=["Fixed released continuation; model outputs never cause the next source utterance.",
                     "AI source reviews are not independent human or prospective interaction evaluation.",
                     "B must bind actual runtime/renderer/model and authorize its physical budget."])
    put(out / "receipt.json", receipt)
    audiences["receipt.json"] = "public_sanitized"
    seal(out, metadata=receipt, audiences=audiences)
    return receipt


def validate_replay_binding(bundle, manifest, task, cases):
    """A Boolean applicability label alone cannot create multi-turn requests."""
    matches = [(e, p) for e in cases for p in e["checkpoints"] if p["task_id"] == task["task_id"]]
    if len(matches) != 1:
        raise ValueError("replay checkpoint missing or duplicated")
    episode, point = matches[0]
    if (episode["mode"] != MODE or episode["split"] != "dev"
            or episode["new_outputs_inserted_into_source"] is not False or episode["causal_feedback_claim"] is not False
            or episode["owner_id"] != task["owner_id"] or point["runtime_sha256"] != digest(task)
            or point["cutoff"] != task["cutoff"] or point["history_ref"] != task["history_ref"]
            or point["history_sha256"] != task["history_sha256"]):
        raise ValueError("replay checkpoint does not bind runtime")
    for ref, identity in [(episode["log_ref"], episode["log_sha256"]),
                          (point["store_ref"], point["store_sha256"]),
                          (point["history_ref"], point["history_sha256"])]:
        if ref not in manifest["files"] or manifest["files"][ref]["sha256"] != identity:
            raise ValueError("replay artifact missing from seal")
    legal = resolve(task, episode["family_id"], bundle)
    prefix = [dict(role=r.speaker, content=r.original_text) for r in legal]
    path = bundle / episode["log_ref"]
    log = History(task["owner_id"], path=path, source_family=episode["family_id"])
    reload_source(path, task["owner_id"], episode["family_id"],
                  [dict(role=t["role"], content=t["text"]) for t in log.turns], episode["source_binding"])
    cutoff = task["cutoff"]
    if ([dict(role=t["role"], content=t["text"]) for t in log.turns[:cutoff]] != prefix
            or len(log.turns) < cutoff or log.turns[cutoff-1]["turn_sha256"] != point["chain_head"]
            or sha(b"".join(path.read_bytes().splitlines(keepends=True)[:cutoff])) != point["chain_file_prefix_sha256"]):
        raise ValueError("replay log does not reproduce checkpoint prefix")
    store = MemoryStore.from_dict(json.loads((bundle / point["store_ref"]).read_text()))
    expected = MemoryWriter(dataset="ESConv").write(legal, owner_id=task["owner_id"],
        source_family=episode["family_id"], cutoff=cutoff)
    if store.to_dict() != expected.to_dict() or store.store_id != point["store_id"]:
        raise ValueError("replay store does not reproduce checkpoint prefix")
