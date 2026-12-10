"""Blind ingestion of B's NAC packet; salted mapping opens only after rating lock.

No candidate traces or B-held maps are needed at ingestion. Engineering mocks
must be explicitly requested; neither mock packets nor status conversion create
observed model quality. Original statuses and B's commitment remain immutable.
"""
from collections import Counter
import json

from .artifacts import digest, file_sha, put, readl, seal, unique, verify

STATUS = {"completed": "completed", "length": "length_stopped",
          "not_run": "NOT_RUN", "failed": "failed", "missing": "failed",
          "capacity_exceeded": "failed", "not_evaluable": "failed"}
SCHEME = "nac-b-map-salt-v1"
JOINT_SCHEME = "nac-b-joint-of-salted-maps-v1"


def import_packet(packet_path, stage_path, request_roots, out, *, result_kind="model"):
    stage = json.loads(stage_path.read_text())
    if result_kind not in {"model", "mock"} or stage.get("result_kind") != result_kind:
        raise ValueError("result kind mismatch; mocks require explicit mock mode")
    if (stage.get("status") != "FINAL_EXPORTED" or
            stage.get("blind_packet_sha256") != file_sha(packet_path)):
        raise ValueError("packet does not match FINAL_EXPORTED stage")
    commitment = stage.get("blind_commitment")
    if not isinstance(commitment, str) or len(commitment) != 64 or any(c not in "0123456789abcdef" for c in commitment):
        raise ValueError("missing B prior salted commitment")
    scheme = stage.get("commitment_scheme", SCHEME)
    if scheme == JOINT_SCHEME:
        parts = stage.get("parts", [])
        if (not parts or len({p["name"] for p in parts}) != len(parts)
                or any(p.get("commitment_scheme") != SCHEME or p.get("result_kind") != result_kind for p in parts)
                or sum(p["rows"] for p in parts) != stage.get("candidates")
                or digest(dict(scheme=scheme, parts=[(p["name"], p["blind_commitment"]) for p in parts])) != commitment):
            raise ValueError("invalid joint packet commitment")
    elif scheme != SCHEME:
        raise ValueError("unsupported B commitment scheme")
    planned, parents = [], []
    for root in request_roots:
        verify(root)
        parents.append(file_sha(root/"manifest.json"))
        planned.extend(readl(root/"logical_requests.private.jsonl"))
    unique(planned, "logical_id")
    if not planned:
        raise ValueError("empty fixed request population")
    packet = readl(packet_path)
    unique(packet, "blind_id")
    anonymous = []
    for r in packet:
        if (set(r) != {"blind_id", "task_id", "response", "status"} or
                not all(isinstance(r[k], str) for k in r) or not r["blind_id"] or
                r["status"] not in STATUS):
            raise ValueError("invalid B blind packet or method-bearing fields")
        if r["status"] == "completed" and not r["response"].strip():
            raise ValueError("completed response is empty")
        anonymous.append(dict(r, status=STATUS[r["status"]], response_sha256=digest(r["response"])))
    if (Counter(r["task_id"] for r in packet) != Counter(r["task_id"] for r in planned)
            or stage.get("candidates") != len(packet)):
        raise ValueError("packet must retain every planned task/arm slot, including failures")
    anonymous.sort(key=lambda r: digest([20261207, "blind-review", r["blind_id"]]))
    put(out/"anonymous.private.jsonl", anonymous, lines=True)
    put(out/"b_packet.private.jsonl", packet, lines=True)
    put(out/"b_stage.private.json", stage)
    put(out/"planned.private.jsonl", planned, lines=True)
    receipt = dict(status="B_BLIND_PACKET_IMPORTED", result_kind=result_kind,
        prior_mapping_commitment_sha256=commitment, commitment_scheme=scheme,
        original_packet_sha256=file_sha(packet_path), original_stage_sha256=file_sha(stage_path),
        request_manifest_sha256=parents, rows=len(packet),
        original_statuses=dict(Counter(r["status"] for r in packet)),
        normalized_statuses=dict(Counter(r["status"] for r in anonymous)), map_accessed=False)
    put(out/"receipt.json", receipt)
    seal(out, metadata=receipt)
    return receipt


def released_b_mapping(lock_root, exchange_root, mapping_path, salt_path, release_path):
    """B releases original map + SALT + receipt AFTER receiving A's lock receipt.

    Method is the exact planned A arm. Generator identity is kept separately;
    multiple generators sharing one task/arm require separate frozen populations.
    The release is evidence binding, not an independent signature/authentication.
    """
    verify(lock_root)
    verify(exchange_root)
    lock = json.loads((lock_root/"receipt.json").read_text())
    ex = json.loads((exchange_root/"receipt.json").read_text())
    release = json.loads(release_path.read_text())
    if (lock.get("status") != "BLIND_RATINGS_LOCKED" or
            lock.get("anonymous_sha256") != file_sha(exchange_root/"anonymous.private.jsonl") or
            release.get("status") != "B_MAPPING_RELEASED" or
            release.get("ratings_sha256") != lock["ratings_sha256"] or
            release.get("prior_mapping_commitment_sha256") != ex["prior_mapping_commitment_sha256"] or
            release.get("blind_packet_sha256") != ex["original_packet_sha256"] or
            release.get("commitment_scheme") != SCHEME):
        raise ValueError("B release is not bound to locked ratings and prior packet commitment")
    # Only after the locked-release conditions above do we open B-held material.
    mapping = readl(mapping_path)
    salt = json.loads(salt_path.read_text())
    if (set(salt) != {"salt"} or not isinstance(salt["salt"], str) or not salt["salt"] or
            release.get("mapping_sha256") != file_sha(mapping_path) or
            digest(dict(map=mapping, salt=salt["salt"])) != ex["prior_mapping_commitment_sha256"]):
        raise ValueError("B mapping/salt differs from prior commitment")
    by = unique(mapping, "blind_id")
    packets = unique(readl(exchange_root/"anonymous.private.jsonl"), "blind_id")
    planned = unique(readl(exchange_root/"planned.private.jsonl"), "logical_id")
    if set(by) != set(packets) or {m["logical_id"] for m in mapping} != set(planned) or len(mapping) != len(planned):
        raise ValueError("released mapping does not cover the fixed population exactly")
    out = {}
    for bid, m in by.items():
        if set(m) != {"blind_id", "logical_id", "arm", "generator_id"}:
            raise ValueError("unexpected B mapping fields")
        p = planned[m["logical_id"]]
        if m["arm"] != p["arm"] or p["task_id"] != packets[bid]["task_id"]:
            raise ValueError("released arm/task differs from A's frozen plan")
        out[bid] = dict(m, task_id=p["task_id"], method=m["arm"])
    return out
