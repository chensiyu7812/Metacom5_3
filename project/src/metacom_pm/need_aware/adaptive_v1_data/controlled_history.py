"""Authoring support for controlled, pre-cutoff user evidence; never model output.

Original families and message coordinates stay fixed. Evidence identity is scoped
by the runtime/history hash, since alternative texts can share a source ID.
"""
from .artifacts import digest, file_sha, put
from .contracts import resolve
from ..data.contracts import text_hash


def variant_task_id(variant):
    identity = [variant["anchor_id"], variant["variant_id"], variant["user_query"]]
    if "history_edits" in variant:
        identity.append(variant["history_edits"])
    return "nacv-" + digest(identity)[:24]


def prepare_history(base, task, family, variant, comparison, bundle, out):
    edits = variant["history_edits"]
    if not isinstance(edits, list) or not edits:
        raise ValueError("history edits require a nonempty list")
    invariant = variant.get("current_pair_invariant")
    if type(invariant) is not bool:
        raise ValueError("history edit must declare current pair invariance")
    if invariant:
        if (task["current_messages"] != comparison["current_messages"]
                or task["user_query"] != comparison["user_query"]):
            raise ValueError("history pair changed the current request/context")
    elif variant["kind"] != "ambiguous" or not variant.get("mask_reason"):
        raise ValueError("changed-current history anchor requires a masked edge")
    records = resolve(base, family, bundle)
    context = base["current_messages"][:-1]
    if len(context) > len(records) or (context and context != [
            dict(role=r.speaker, content=r.original_text) for r in records[-len(context):]]):
        raise ValueError("current context is not the native history suffix")
    protected = {r.order for r in records[-len(context):]} if context else set()
    by_order = {r.order: r for r in records}
    changes = {}
    for edit in edits:
        if set(edit) != {"message_index", "original_text_sha256", "content"}:
            raise ValueError("history edit allowlist mismatch")
        order = edit["message_index"]
        if type(order) is not int or order not in by_order or order in changes:
            raise ValueError("history edit has duplicate/unavailable/future coordinate")
        record = by_order[order]
        if order in protected or record.speaker != "user":
            raise ValueError("history edit must be an earlier user turn outside current context")
        if edit["original_text_sha256"] != record.original_text_sha256:
            raise ValueError("history edit source text hash mismatch")
        if (not isinstance(edit["content"], str) or not edit["content"].strip()
                or edit["content"] == record.original_text):
            raise ValueError("history edit must change actual text")
        changes[order] = edit["content"]
    obj = dict(schema_version="naa-legal-history-v2", owner_id=base["owner_id"],
        source_family=family, source_history_sha256=base["history_sha256"],
        original_cutoff=base["cutoff"], messages=[dict(message_index=r.order,
            role=r.speaker, content=changes.get(r.order, r.original_text),
            original_text_sha256=text_hash(changes.get(r.order, r.original_text))) for r in records])
    ref = "histories/controlled/" + digest(obj) + ".json"
    if (out / ref).exists():
        # The same alternative evidence may be shared by multiple requests.
        import json
        if json.loads((out / ref).read_text()) != obj:
            raise ValueError("controlled history content-address collision")
    else:
        put(out / ref, obj)
    task.update(history_ref=ref, history_sha256=file_sha(out / ref))
    resolved = resolve(task, family, out)
    bindings = dict(task_id=task["task_id"], anchor_task_id=base["task_id"],
        family_id=family, owner_id=base["owner_id"], cutoff=base["cutoff"],
        runtime_sha256=digest(task), history_ref=ref, history_sha256=task["history_sha256"],
        parent_history_sha256=base["history_sha256"], comparison_task_id=comparison["task_id"],
        current_pair_invariant=invariant, current_messages_sha256=digest(task["current_messages"]),
        origin_type="controlled_variant", observed_user_feedback=False,
        evidence_identity="task/runtime/history hash + source ID + text hash; not source ID alone",
        edits=[dict(source_id=r.source_id, message_index=r.order,
            before_text_sha256=by_order[r.order].original_text_sha256,
            after_text_sha256=r.original_text_sha256) for r in resolved if r.order in changes])
    return bindings
