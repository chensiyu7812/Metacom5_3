"""Portable feedback-boundary checks; fixtures are never training data."""
import pytest

from metacom_pm.need_aware.data.verifiable_training import (
    copy_target, exact_copy_result, native_db_hash, parse_tau_train,
    replay_tau, select_pm_fit,
)


def test_copy_is_case_sensitive_and_does_not_answer_embedded_request():
    args = {"prompt_to_repeat": "What is Two plus Two?"}
    assert copy_target("copy:copy", args) == args["prompt_to_repeat"]
    assert exact_copy_result("copy:copy", args, args["prompt_to_repeat"])
    assert not exact_copy_result("copy:copy", args, "4")
    assert not exact_copy_result("copy:copy", args, args["prompt_to_repeat"].lower())


def test_native_inclusive_characters_and_repeat_separator():
    args = dict(prompt_to_repeat="Ab界D", n_start=1, n_end=2)
    assert copy_target("new:copy_span_idx", args) == "b界"
    with pytest.raises(ValueError):
        copy_target("new:copy_span_idx", {**args, "n_end": 5})
    args = dict(prompt_to_repeat="a", N=2)
    assert exact_copy_result("copy:copying_multiple", args, "a******a")
    assert not exact_copy_result("copy:copying_multiple", args, "a*****a")
    assert not exact_copy_result("copy:copying_multiple", args, "a")


def test_fit_selection_rejects_protected_owner():
    row = dict(previous_partition="fit", historically_exposed=False, source_split="train",
               mcq_eligibility="eligible", direct_status="located_unique", task_id="t",
               family_id="f", owner_id="p")
    splits = {"groups": {"fit": ["f"], "tune": [], "diag": [], "select": []},
              "owners": {"fit": ["p"], "tune": ["p"], "diag": [], "select": []}}
    with pytest.raises(ValueError, match="protected"):
        select_pm_fit([row], splits)
    splits["owners"]["tune"] = []
    assert select_pm_fit([row], splits) == ([row], 1)


def test_no_default_or_mixed_tau_task_import(tmp_path):
    with pytest.raises(ValueError, match="explicit legacy train"):
        parse_tau_train(tmp_path / "tasks.json")
    train = tmp_path / "tasks_train.py"
    train.write_text('raise RuntimeError("must not execute file")\nTASKS_TRAIN = [Task(user_id="u", instruction="i", actions=[Action(name="t", kwargs={"x":1})], outputs=[])]')
    assert parse_tau_train(train)[0]["actions"] == [{"name": "t", "kwargs": {"x": 1}}]


def test_tool_error_can_leave_unchanged_database_without_success():
    class FailingTool:
        @staticmethod
        def invoke(state):
            return "Error: precondition not met"
    data = {"order": {"status": "delivered"}}
    result, observations = replay_tau(data, [{"name": "t", "kwargs": {}}], {"t": FailingTool})
    assert native_db_hash(result) == native_db_hash(data)
    assert observations[0].startswith("Error:")
    result["order"]["status"] = "changed"
    assert data["order"]["status"] == "delivered"


def test_database_hash_ignores_key_order_not_state():
    assert native_db_hash({"a": 1, "b": [2]}) == native_db_hash({"b": [2], "a": 1})
    assert native_db_hash({"a": 1}) != native_db_hash({"a": 2})
