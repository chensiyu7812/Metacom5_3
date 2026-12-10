import pytest

from metacom_pm.need_aware.adaptive_v1_data.contrasts import linear_contrast


def row(task, family, values, stratum="s", population="DG-a"):
    return dict(task_id=task, family_id=family, source="source", stratum=stratum,
                population=population, values=values)


def test_family_weighting_prevents_large_family_domination():
    rows = [row(str(i), "large", dict(ours=1, base=0)) for i in range(9)]
    rows += [row("last", "small", dict(ours=0, base=1))]
    result = linear_contrast(rows, dict(ours=1, base=-1), population="DG-a", weights={"s": 1}, replicates=100)
    assert result["confirmed_estimate"] == 0
    assert result["source_families"] == 2
    assert result["ci95"] == [-1, 1]


def test_interaction_unknown_bounds_follow_coefficient_sign():
    values = dict(trained_l1=None, trained_l0=1, base_l1=None, base_l0=0)
    result = linear_contrast([row("t", "f", values)],
                             dict(trained_l1=1, trained_l0=-1, base_l1=-1, base_l0=1),
                             population="DG-a", weights={"s": 1}, replicates=10)
    assert result["confirmed_estimate"] == -1
    assert result["unknown_assignment_bounds"] == [-2, 0]
    assert result["unknown_counts"]["trained_l1"] == 1
    assert result["planned_tasks"] == 1


def test_preserves_frozen_stratum_weights():
    rows = [row("a", "f", dict(event=1), "first"), row("b", "g", dict(event=0), "second")]
    result = linear_contrast(rows, {"event": 1}, population="DG-a",
                             weights={"first": .2, "second": .8}, replicates=10)
    assert result["confirmed_estimate"] == .2
    assert result["ci95"] == [.2, .2]


@pytest.mark.parametrize("change", ["population", "term", "duplicate", "stratum"])
def test_refuses_changed_denominator_or_unbound_inputs(change):
    rows = [row("a", "f", dict(event=1))]
    if change == "population":
        rows.append(row("b", "g", dict(event=1), population="DS"))
    elif change == "term":
        rows[0]["values"] = {}
    elif change == "duplicate":
        rows.append(rows[0])
    else:
        rows.append(row("b", "f", dict(event=0), stratum="another"))
    with pytest.raises(ValueError):
        linear_contrast(rows, {"event": 1}, population="DG-a", weights={"s": 1}, replicates=10)
