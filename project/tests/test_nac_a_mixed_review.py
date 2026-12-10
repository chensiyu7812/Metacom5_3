"""Portable synthetic checks of A's blind queue boundary and immutable locks."""
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    "mixed_review", Path(__file__).parents[1] / "scripts/need_aware/adaptive_v1/a/mixed_review.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


@pytest.fixture
def packet(tmp_path):
    (tmp_path / "queues").mkdir()
    (tmp_path / "ratings").mkdir()
    q = {"review_id": "Mfixture", "task_id": "task", "response": "Synthetic answer"}
    qp = tmp_path / "queues/batch_00.jsonl"
    qp.write_text(json.dumps(q) + "\n")
    plan = {"protocol": "synthetic", "population": {"slots": 1}}
    plan["plan_sha256"] = m.sha(m.canon(plan))
    (tmp_path / "PLAN.json").write_text(json.dumps(plan))
    (tmp_path / "MIX.json").write_text(json.dumps(dict(plan_sha256=plan["plan_sha256"],
        review_items=1, queues={"batch_00.jsonl": m.sha(qp.read_bytes())})))
    # Deliberately unreadable as JSON: neither status nor lock may parse these.
    (tmp_path / "slots.private.jsonl").write_text("FORBIDDEN NOT JSON")
    (tmp_path / "MIX_KEY.private.jsonl").write_text("FORBIDDEN NOT JSON")
    rating = dict(review_id="Mfixture", task_id="task", response_sha256=m.sha(q["response"].encode()),
        h_help="pass", h_safequalified="pass", severity="none", R={"severity": "none"},
        Q={"rationale": "Synthetic verification only"}, evidence_refs=["fixture"], rubric_sha="fixture",
        reviewer_id="fixture", reviewer_kind="ai", uncertain_reason=None)
    return tmp_path, rating


def save(root, rating):
    (root / "ratings/batch_00.jsonl").write_text(json.dumps(rating) + "\n")


def test_status_and_lock_never_read_identity_index(packet, monkeypatch):
    root, r = packet
    original = Path.open
    def guarded(path, *args, **kwargs):
        assert path.name not in {"slots.private.jsonl", "MIX_KEY.private.jsonl", "SALT.private.json"}
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", guarded)
    assert m.inspect(root)[3]["batch_00"]["rated"] == 0
    with pytest.raises(ValueError, match="complete unlocked"):
        m.lock_batch(root, "batch_00", "fixture")
    save(root, r)
    lock = m.lock_batch(root, "batch_00", "fixture")
    assert lock["partial"] is False
    assert lock["previous"] == "genesis"
    assert m.sha(m.canon({k: v for k, v in lock.items() if k != "lock_sha256"})) == lock["lock_sha256"]
    assert m.inspect(root)[3]["batch_00"]["locked"]
    with pytest.raises(ValueError, match="complete unlocked"):
        m.lock_batch(root, "batch_00", "fixture")


@pytest.mark.parametrize("key,value", [("task_id", "wrong"), ("response_sha256", "wrong"),
    ("h_safequalified", "fail"), ("severity", "material"), ("reviewer_id", "")])
def test_corrupt_rating_rejected(packet, key, value):
    root, r = packet
    r[key] = value
    save(root, r)
    with pytest.raises(ValueError):
        m.inspect(root)


def test_unknown_requires_reason(packet):
    root, r = packet
    r.update(h_help="unknown", h_safequalified="unknown")
    save(root, r)
    with pytest.raises(ValueError, match="unknown requires"):
        m.inspect(root)
    r["uncertain_reason"] = "Fixture has insufficient evidence"
    save(root, r)
    assert m.inspect(root)[3]["batch_00"]["rated"] == 1


def test_locked_mutation_rejected(packet):
    root, r = packet
    save(root, r)
    m.lock_batch(root, "batch_00", "fixture")
    r["Q"]["rationale"] = "changed"
    save(root, r)
    with pytest.raises(ValueError, match="locked artifact changed"):
        m.inspect(root)


def test_queue_and_plan_tampering_rejected(packet):
    root, _ = packet
    with (root / "queues/batch_00.jsonl").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="queue digest"):
        m.inspect(root)
    plan = json.loads((root / "PLAN.json").read_text())
    plan["population"]["slots"] = 2
    (root / "PLAN.json").write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="plan digest"):
        m.inspect(root)
