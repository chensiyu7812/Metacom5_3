"""Audit already materialized B stage0 requests without executing any model.

This compares delivered bytes and source framing, not support effectiveness.
Primary Skill contrasts require B/D/E/F to differ only in the named method text.
Secondary A/C comparisons disclose path scaffolding differences separately.
"""
from collections import Counter, defaultdict
import json

from metacom_pm.rl1v3.semcap.identity import SAME_AGENT_NOTE, SAME_AGENT
from .artifacts import digest, file_sha, readl, unique, verify


def audit_stage(stage_root, runtime_root, identities, *, skill6=False, chat_ids=None, count_tokens=None):
    verify(runtime_root)
    man = json.loads((stage_root/"MANIFEST.json").read_text())
    stage = json.loads((stage_root/"STAGE.json").read_text())
    path = stage_root/"requests.private.jsonl"
    if man.get("requests_file") != path.name or man["requests_sha256"] != file_sha(path):
        raise ValueError("B stage requests differ from sealed manifest")
    rows = readl(path)
    unique(rows, "logical_id")
    tasks = unique(readl(runtime_root/"runtime.private.jsonl"), "task_id")
    root_sha = file_sha(runtime_root/"manifest.json")
    if stage.get("provenance", {}).get("a_runtime_manifest_sha256") != root_sha:
        raise ValueError("B stage binds a different A runtime package")
    identity = {r["task_id"]: r for r in identities if r["runtime_package_manifest_sha256"] == root_sha}
    conflicts, grouped, per_row = Counter(), defaultdict(dict), []
    for r in rows:
        t = tasks[r["task_id"]]
        i = identity[r["task_id"]]
        if (i["runtime_sha256"] != digest(t) or i["history_sha256"] != t["history_sha256"] or
                digest(r["messages"]) != r["messages_sha256"] or
                digest(r["input_ids"]) != r["input_ids_sha256"]):
            raise ValueError("runtime/source/request identity mismatch")
        if r["kind"] != "final":
            raise ValueError("this stage0 audit handles only final-generation requests")
        if chat_ids and chat_ids(r["messages"]) != r["input_ids"]:
            raise ValueError("native tokenizer ids do not reproduce B stage")
        msgs = r["messages"]
        facts = dict(same_agent_system=SAME_AGENT_NOTE in msgs[0]["content"],
            native_imported_assistant=any(m["role"] == "assistant" for m in msgs[1:]),
            same_agent_memory="you (this AI companion, earlier)" in msgs[-1]["content"])
        if i["situation"] != SAME_AGENT:
            conflicts.update(k for k, v in facts.items() if v)
        arm = r["arm"].removesuffix(":final")
        if arm in grouped[r["task_id"]]:
            raise ValueError("duplicate task/arm")
        grouped[r["task_id"]][arm] = r
        per_row.append(dict(task_id=r["task_id"], logical_id=r["logical_id"], arm=arm,
            messages_sha256=r["messages_sha256"], expected_situation=i["situation"], **facts))
    comparisons = []
    if skill6:
        cases = unique(readl(runtime_root/"skill6_cases.host.private.jsonl"), "task_id")
        expected = {"A_context", "B_memory", "C_skill", "D_memory_skill", "E_memory_generic", "F_memory_mismatched"}
        for tid, arms in grouped.items():
            if set(arms) != expected:
                raise ValueError("incomplete six-arm task")
            case = cases[tid]
            stripped, tokens = {}, {}
            for arm, r in arms.items():
                msgs = [dict(m) for m in r["messages"]]
                refs = case["arm_resources"][arm]
                if refs:
                    if len(refs) != 1:
                        raise ValueError("expected one complete named skill text")
                    # B TextLibrary strips file-boundary whitespace. Match that
                    # declared rendering exactly; never alter interior content.
                    text = (runtime_root/refs[0]).read_text().strip()
                    fragment = text+"\n\n"
                    if msgs[-1]["content"].count(fragment) != 1:
                        raise ValueError("assigned method missing, edited or repeated")
                    msgs[-1]["content"] = msgs[-1]["content"].replace(fragment, "", 1)
                    tokens[arm] = count_tokens(text) if count_tokens else None
                stripped[arm] = msgs
            base = stripped["B_memory"]
            invariant = all(stripped[a] == base for a in ("D_memory_skill", "E_memory_generic", "F_memory_mismatched"))
            comparisons.append(dict(task_id=tid, primary_nonmethod_equal=invariant,
                all_prefix_equal=len({digest(r["messages"][:-1]) for r in arms.values()}) == 1,
                all_decode_equal=len({digest(r["decode"]) for r in arms.values()}) == 1,
                all_generator_equal=len({r["g_id"] for r in arms.values()}) == 1,
                c_minus_method_equals_a=stripped["C_skill"] == stripped["A_context"],
                method_tokens=tokens,
                full_input_tokens={a: len(r["input_ids"]) for a, r in arms.items()},
                generic_to_matched_token_ratio=(tokens["E_memory_generic"]/tokens["D_memory_skill"] if count_tokens else None)))
    return dict(stage_dir=str(stage_root), stage_code_head=stage["code_head"],
        manifest_file_sha256=file_sha(stage_root/"MANIFEST.json"),
        stage_file_sha256=file_sha(stage_root/"STAGE.json"), requests_sha256=file_sha(path),
        runtime_manifest_sha256=root_sha, requests=len(rows), tasks=len(grouped),
        native_ids_verified=chat_ids is not None, source_frame_conflicts=dict(conflicts),
        rows=per_row, skill_comparisons=comparisons, model_calls=0,
        interpretation="Source framing and delivery audit only; no quality or efficacy labels.")
