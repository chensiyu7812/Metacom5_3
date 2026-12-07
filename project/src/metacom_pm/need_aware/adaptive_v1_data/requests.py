"""A's fixed logical request population. B binds native prompts and physical budget."""
from collections import Counter
from .artifacts import digest, file_sha, put, readl, seal, unique, verify

ARMS={"skill6":["A_context","B_memory","C_skill","D_memory_skill","E_memory_generic","F_memory_mismatched"],
      "attribution":["B_legal_evidence","C_verified_state","D_verified_plan","E_strong_G"],
      "g_train_eval":["L0","L1MK"],"route_matrix":["L0","L1M","L1K","L1MK","L2"],
      "fit_memory":["L0","L1M"],
      "multi":["L0","adaptive"]}


def build_requests(bundle, experiment, out, *, split="dev", limit=None, task_ids=None):
    if experiment == 'attribution' and split != 'dev':
        raise ValueError('attribution interventions are development-only')
    if experiment == "fit_memory" and split != "fit":
        raise ValueError("fit candidate preparation requires the fit split")
    manifest=verify(bundle)
    tasks=unique(readl(bundle/"runtime.private.jsonl"),"task_id")
    norms=unique(readl(bundle/"norm.private.jsonl"),"task_id")
    allocation={r["family_id"]:r["split"] for r in readl(bundle/"family_split.jsonl")}
    selected=None
    if task_ids is not None:
        if (not isinstance(task_ids,list) or not task_ids
            or any(not isinstance(tid,str) or not tid for tid in task_ids)
            or len(set(task_ids)) != len(task_ids) or limit is not None):
            raise ValueError("task selection requires a nonempty unique string list and no limit")
        selected=set(task_ids)
        if not selected <= tasks.keys():
            raise ValueError("task selection contains an unknown task")
        if any(allocation[norms[tid]["family_id"]] != split for tid in selected):
            raise ValueError("task selection crosses the requested split")
    eligible=[];excluded=[]
    for tid,task in sorted(tasks.items()):
        if selected is not None and tid not in selected:
            continue
        norm=norms[tid]
        if allocation[norm["family_id"]] != split:
            continue
        reason=None
        if norm["status"] != "verified":reason="norm_not_verified"
        elif experiment=="skill6" and not norm["applicability"].get("skill6_controls_verified"):reason="controls_not_verified"
        elif experiment=="attribution" and not norm["applicability"].get("attribution_interventions_verified"):reason="interventions_not_verified"
        elif experiment=="multi" and not norm["applicability"].get("multiturn_replay_verified"):reason="replay_not_verified"
        if reason:excluded.append(dict(task_id=tid,reason=reason))
        else:
            if experiment=='skill6':
                controls=unique(readl(bundle/'skill6_cases.host.private.jsonl'),'task_id')
                case=controls[tid]
                if case['runtime_sha256']!=digest(task) or set(case['arm_resources'])!=set(ARMS['skill6']):
                    raise ValueError('skill controls do not bind runtime/six arms')
                if any(ref not in manifest['files'] for refs in case['arm_resources'].values() for ref in refs):
                    raise ValueError('skill control resource missing from sealed bundle')
            if experiment=='multi':
                from .replay import validate_replay_binding
                validate_replay_binding(bundle,manifest,task,readl(bundle/'replay.host.private.jsonl'))
            if experiment=='attribution':
                from .attribution import validate_attribution_binding
                validate_attribution_binding(bundle,manifest,task,readl(bundle/'attribution_cases.host.private.jsonl'))
            eligible.append(tid)
    if limit is not None:eligible=eligible[:limit]
    rows=[dict(logical_id=digest([experiment,tid,arm]),task_id=tid,arm=arm,
        runtime_sha256=digest(tasks[tid]),status="NOT_RUN",request_sha256=None,
        native_input_ids_hash=None,generator_id=None) for tid in eligible for arm in ARMS[experiment]]
    put(out/"logical_requests.private.jsonl",rows,lines=True)
    put(out/"excluded.private.jsonl",excluded,lines=True)
    receipt=dict(status="A_LOGICAL_REQUESTS_READY" if rows else "NO_ADMITTED_REQUESTS",
        experiment=experiment,split=split,tasks=len(eligible),logical_outputs=len(rows),
        independent_families=len({norms[tid]["family_id"] for tid in eligible}),
        origins=dict(Counter(norms[tid]["origin_type"] for tid in eligible)),
        use="development or fit preparation only; not formal evaluation clearance",
        physical_calls="B must bind renderer/model/control calls before run approval",
        excluded_count=len(excluded),run_authorized=False,actual_model_status="NOT_RUN",
        parent_manifest_sha256=file_sha(bundle/"manifest.json"))
    if selected is not None:
        receipt.update(selection="explicit_task_ids",selection_requested_tasks=len(selected),
                       selection_task_ids_sha256=digest(sorted(selected)))
    put(out/"receipt.json",receipt)
    seal(out,metadata=receipt,audiences={"logical_requests.private.jsonl":"B_prepare_only"})
    return receipt
