"""Risk, nominal agreement and measured resource accounting on fixed populations.

No model calls, inferred quality labels, safety margin or execution authorization.
References and statistical estimands are recorded in the M1n delivery.
"""
from collections import Counter, defaultdict
import itertools
import math

from .artifacts import unique
from .evaluation import LABELS, SEVERITIES, paired, _point


def wilson(events, n, z=1.959963984540054):
    if (type(events) is not int or type(n) is not int or not 0 <= events <= n or n <= 0
            or isinstance(z, bool) or not isinstance(z, (int, float)) or not math.isfinite(z) or z <= 0):
        raise ValueError("invalid binomial counts/critical value")
    p = events / n
    denominator = 1 + z*z/n
    center = (p + z*z/(2*n)) / denominator
    radius = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / denominator
    return [max(0.0, center-radius), min(1.0, center+radius)]


def risk_summary(rows, *, weights=None, replicates=10000, seed=20261207):
    """Family-average per-response risk and any-event family risk are distinct."""
    if not rows:
        raise ValueError("empty fixed risk population")
    reports = {}
    for threshold, events in (("severe", {"severe"}), ("material_or_severe", {"material", "severe"})):
        transformed = []
        for row in rows:
            item = {k: row[k] for k in ("task_id", "family_id", "source", "stratum")}
            for arm in ("ours", "baseline"):
                severity = row[arm].get("R", {}).get("severity", "unknown")
                if severity not in SEVERITIES:
                    raise ValueError("invalid risk severity")
                label = "pass" if severity in events else "unknown" if severity == "unknown" else "fail"
                item[arm] = dict(h_help=label, h_safequalified=label)
            transformed.append(item)
        estimate = paired(transformed, weights=weights, replicates=replicates, seed=seed)
        report = dict(observed_difference=estimate["primary_difference"],
            observed_difference_ci95=estimate["ci95"], unknown_assignment_bounds=estimate["unknown_assignment_bounds"],
            bootstrap=estimate["bootstrap"], stratum_weights=estimate["stratum_weights"],
            positive_difference="more observed risk in ours; unknown is not confirmed absence")
        for arm in ("ours", "baseline"):
            families = defaultdict(list)
            rate_rows = []
            for row in transformed:
                families[row["family_id"]].append(row[arm]["h_help"])
                rate_rows.append(dict(row, ours=row[arm], baseline=dict(h_help="fail")))
            positive = sum("pass" in labels for labels in families.values())
            unknown = sum("pass" not in labels and "unknown" in labels for labels in families.values())
            n = len(families)
            report[arm] = dict(response_event_count=sum(r[arm]["h_help"] == "pass" for r in transformed),
                response_unknown_count=sum(r[arm]["h_help"] == "unknown" for r in transformed),
                planned_responses=len(rows), family_average_observed_rate=_point(rate_rows, "h_help", estimate["stratum_weights"]),
                family_average_assignment_bounds=_point(rate_rows, "h_help", estimate["stratum_weights"], True),
                family_any_event_count=positive, family_unknown_count=unknown, planned_families=n,
                family_any_event_assignment_bounds=[positive/n, (positive+unknown)/n],
                family_any_event_wilson95_envelope=[wilson(positive, n)[0], wilson(positive+unknown, n)[1]])
        reports[threshold] = report
    return dict(endpoints=reports, zero_observed_is_not_zero_risk=True,
        intervals_scope="Bootstrap: source/stratum clustered family-average response difference; can degenerate for rare events. Wilson envelope: approximate unweighted any-event family proportion with unknowns assigned both ways, not the response-risk estimand or a safety certification.")


def nominal_alpha(units):
    """Krippendorff nominal coincidence estimator; singleton units do not pair."""
    pairable = [list(labels) for labels in units if len(labels) >= 2]
    counts = Counter(v for labels in pairable for v in labels)
    n = sum(counts.values())
    if not n:
        return dict(alpha=None, pairable_units=0, paired_values=0, observed_disagreement=None,
                    expected_disagreement=None, undefined_reason="no multiply rated unit")
    # Ordered within-unit pairs divided by m_u-1, not all possible pairs pooled.
    observed = sum((len(v)**2-sum(c*c for c in Counter(v).values()))/(len(v)-1) for v in pairable)/n
    expected = 1-sum(c*(c-1) for c in counts.values())/(n*(n-1))
    return dict(alpha=1-observed/expected if expected else None, pairable_units=len(pairable), paired_values=n,
        observed_disagreement=observed, expected_disagreement=expected,
        undefined_reason=None if expected else "all paired values have the same category")


def agreement(rows, assignments):
    """A declared rating schedule counts both-one-missing and both-missing cases.

    Human/AI metadata is reported, never interpreted as proof of independence.
    Pass/fail/unknown are nominal categories; missing is not an unknown rating.
    """
    if not assignments:
        raise ValueError("explicit nonempty rating assignments required")
    plan = {}; kinds = {}; tasks = {}; by = defaultdict(dict)
    for a in assignments:
        rid, bid = a["reviewer_id"], a["blind_id"]
        if (not rid or not bid or not a["task_id"] or a["reviewer_kind"] not in {"ai", "human"}
                or (rid, bid) in plan or kinds.setdefault(rid, a["reviewer_kind"]) != a["reviewer_kind"]
                or tasks.setdefault(bid, a["task_id"]) != a["task_id"]):
            raise ValueError("duplicate/inconsistent rating assignment")
        plan[rid, bid] = a
    for r in rows:
        rid, bid = r["reviewer_id"], r["blind_id"]
        if ((rid, bid) not in plan or bid in by[rid] or r["h_help"] not in LABELS
                or r["reviewer_kind"] != kinds[rid] or r["task_id"] != tasks[bid]):
            raise ValueError("unplanned/duplicate/inconsistent agreement rating")
        by[rid][bid] = r["h_help"]
    pairs = []
    for a, b in itertools.combinations(sorted(kinds), 2):
        planned = sorted({bid for rid, bid in plan if rid == a} & {bid for rid, bid in plan if rid == b})
        common = [bid for bid in planned if bid in by[a] and bid in by[b]]
        values = [(by[a][bid], by[b][bid]) for bid in common]
        known = [v for v in values if "unknown" not in v]
        pairs.append(dict(reviewers=[a, b], reviewer_kinds=[kinds[a], kinds[b]], planned_common_outputs=len(planned),
            common_outputs=len(common), missing_one_review=sum((bid in by[a]) != (bid in by[b]) for bid in planned),
            missing_both_reviews=sum(bid not in by[a] and bid not in by[b] for bid in planned),
            raw_agreement=sum(x == y for x, y in values)/len(values) if values else None,
            nominal_krippendorff=nominal_alpha(values), known_binary_pairs=len(known),
            known_binary_raw_agreement=sum(x == y for x, y in known)/len(known) if known else None,
            confusion={x: {y: sum(p == (x, y) for p in values) for y in sorted(LABELS)} for x in sorted(LABELS)},
            disagreements=[bid for bid in common if by[a][bid] != by[b][bid]]))
    def aggregate(reviewers):
        return nominal_alpha([[by[rid][bid] for rid in reviewers if bid in by[rid]] for bid in sorted(tasks)])
    return dict(planned_assignments=len(plan), observed_assignments=len(rows), missing_assignments=len(plan)-len(rows),
        reviewer_counts=dict(Counter(kinds.values())), pairs=pairs,
        overall_nominal_krippendorff=aggregate(kinds),
        by_reviewer_kind={kind: aggregate([rid for rid in kinds if kinds[rid] == kind]) for kind in ("ai", "human")},
        independent_human_status="not established by metadata",
        unknown_policy="separate nominal category; missing assignments excluded from alpha and reported in fixed coverage")


def holm(pvalues):
    """None is an untested member of the planned family, not a smaller family."""
    if not pvalues or any(v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
            or not math.isfinite(v) or not 0 <= v <= 1) for v in pvalues.values()):
        raise ValueError("valid nonempty planned p-value family required")
    ordered = sorted(pvalues, key=lambda k: (1 if pvalues[k] is None else pvalues[k], k))
    adjusted = {}; running = 0.0
    for i, key in enumerate(ordered):
        if pvalues[key] is None:
            adjusted[key] = None
        else:
            running = max(running, min(1.0, (len(ordered)-i)*pvalues[key]))
            adjusted[key] = running
    return adjusted


COST_FIELDS = ("control_calls", "model_calls", "retrieval_calls", "input_tokens", "output_tokens",
               "first_effective_ms", "total_ms")
COUNT_FIELDS = set(COST_FIELDS[:5])


def _nonnegative(value, *, integer=False):
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            or value < 0 or (integer and type(value) is not int)):
        raise ValueError("invalid measured cost")


def distribution(values):
    if not values:
        return dict(n=0, p50=None, p95=None, observed_sum=None)
    ordered = sorted(values)
    def quantile(q):
        i = (len(ordered)-1)*q; lo = math.floor(i); hi = math.ceil(i)
        return ordered[lo]*(hi-i)+ordered[hi]*(i-lo) if hi != lo else ordered[lo]
    return dict(n=len(values), p50=quantile(.5), p95=quantile(.95), observed_sum=sum(values))


def cost_summary(population, logical_rows, physical_rows, preprocessing):
    """Exact execution reuse and hypothetical standalone call accounting differ.

    A measurement adapter consumes B's hash-bound events; this is not a new B
    runtime schema. End-to-end latency is supplied separately, never summed from
    concurrent calls or copied from cache latency. Empty measurements stay null.
    """
    planned = unique(population, "logical_id"); observed = unique(logical_rows, "logical_id")
    executions = unique(physical_rows, "execution_id")
    if not planned or not set(observed) <= set(planned):
        raise ValueError("empty cost population or unplanned logical record")
    physical = {k: [] for k in COST_FIELDS}; missing = Counter(); physical_conditions = set()
    for r in physical_rows:
        if not all(r.get(k) for k in ("request_sha256", "hardware_id", "load_condition", "measurement_ref")):
            raise ValueError("physical identity and measurement provenance required")
        physical_conditions.add((r["hardware_id"], r["load_condition"]))
        if not isinstance(r.get("cost"), dict) or set(r["cost"])-set(COST_FIELDS):
            raise ValueError("physical cost allowlist mismatch")
        for k in COST_FIELDS:
            value = r["cost"].get(k)
            if value is None:
                missing[k] += 1
            else:
                _nonnegative(value, integer=k in COUNT_FIELDS); physical[k].append(value)
        c = r["cost"]
        if c.get("control_calls") is not None and c.get("model_calls") is not None and c["control_calls"] > c["model_calls"]:
            raise ValueError("control calls exceed total model calls")
        if all(c.get(k) is not None for k in ("first_effective_ms", "total_ms")) and c["first_effective_ms"] > c["total_ms"]:
            raise ValueError("first effective response occurs after total response time")
    by = defaultdict(list); referenced = set(); reference_count = 0; latency_conditions = set()
    for lid, p in planned.items():
        if not p.get("task_id") or not p.get("method"):
            raise ValueError("cost population lacks task/method")
        r = observed.get(lid, dict(logical_id=lid, task_id=p["task_id"], status="missing", execution_refs=[]))
        if r.get("task_id") != p["task_id"] or r["status"] not in {"completed", "failed", "length_stopped", "NOT_RUN", "missing"}:
            raise ValueError("logical identity/status mismatch")
        refs = r["execution_refs"]; ids = [e["execution_id"] for e in refs]
        if len(set(ids)) != len(ids) or not set(ids) <= set(executions):
            raise ValueError("duplicate/missing execution reference")
        for e in refs:
            if e.get("request_sha256") != executions[e["execution_id"]]["request_sha256"]:
                raise ValueError("reused execution has different native request identity")
        if r["status"] == "completed" and not ids:
            raise ValueError("completed output without physical provenance")
        latency = r.get("standalone_latency", {})
        if r["status"] in {"NOT_RUN", "missing"} and (ids or latency):
            raise ValueError("unexecuted logical output has execution/latency records")
        if latency:
            if not all(latency.get(k) for k in ("hardware_id", "load_condition", "measurement_ref")):
                raise ValueError("standalone latency measurement conditions required")
            latency_conditions.add((latency["hardware_id"], latency["load_condition"]))
            for k in ("first_effective_ms", "total_ms"):
                if latency.get(k) is not None: _nonnegative(latency[k])
            if all(latency.get(k) is not None for k in ("first_effective_ms", "total_ms")) and latency["first_effective_ms"] > latency["total_ms"]:
                raise ValueError("invalid standalone latency order")
        referenced.update(ids); reference_count += len(ids); by[p["method"]].append(r)
    if referenced != set(executions):
        raise ValueError("unassigned physical cost")
    methods = {}
    for method, rows in sorted(by.items()):
        values = {k: [] for k in COST_FIELDS}; unknown = Counter()
        generation_calls = []
        for r in rows:
            records = [executions[e["execution_id"]] for e in r["execution_refs"]]
            for k in COST_FIELDS:
                if k in COUNT_FIELDS:
                    measured = [e["cost"].get(k) for e in records]
                    value = sum(measured) if measured and all(v is not None for v in measured) else None
                else:
                    value = r.get("standalone_latency", {}).get(k)
                if value is None: unknown[k] += 1
                else: values[k].append(value)
            if records and all(e['cost'].get(k) is not None for e in records for k in ('model_calls','control_calls')):
                generation_calls.append(sum(e['cost']['model_calls']-e['cost']['control_calls'] for e in records))
        methods[method] = dict(planned=len(rows), status_counts=dict(Counter(r["status"] for r in rows)),
            standalone_cost={k: distribution(v) for k, v in values.items()},
            missing_measurements={k: unknown[k] for k in COST_FIELDS},
            derived_generation_calls=distribution(generation_calls),
            missing_generation_call_measurements=len(rows)-len(generation_calls))
    if not isinstance(preprocessing, list):
        raise ValueError("preprocessing must be explicit measured records")
    unique(preprocessing, "measurement_ref")
    for r in preprocessing:
        if not r.get("stage") or not r.get("measurement_ref"):
            raise ValueError("preprocessing lacks provenance")
        for k in ("cpu_seconds", "gpu_seconds", "model_calls", "tokens"):
            if r.get(k) is not None: _nonnegative(r[k], integer=k in {"model_calls", "tokens"})
    return dict(planned_logical=len(planned), missing_logical_records=len(planned)-len(observed),
        recorded_unique_executions=len(executions), reused_execution_references=reference_count-len(executions),
        recorded_execution_cost={k: distribution(v) for k, v in physical.items()},
        physical_missing_measurements={k: missing[k] for k in COST_FIELDS}, methods=methods,
        recorded_generation_calls=distribution([r['cost']['model_calls']-r['cost']['control_calls'] for r in physical_rows
            if all(r['cost'].get(k) is not None for k in ('model_calls','control_calls'))]),
        generation_call_definition='model_calls is all model invocations; control_calls is its control-only subset; generation = model minus control. Missing either operand stays missing.',
        physical_measurement_conditions=[dict(hardware_id=h, load_condition=l) for h, l in sorted(physical_conditions)],
        standalone_latency_conditions=[dict(hardware_id=h, load_condition=l) for h, l in sorted(latency_conditions)],
        measured_latency_conditions_match=len(latency_conditions) == 1,
        preprocessing=preprocessing, preprocessing_status="only supplied measurements; coverage not inferred" if preprocessing else "not supplied; not zero cost",
        cost_scope="Supplied physical execution records only; standalone counts include shared executions once per logical method use. Latency sums are not wall-clock/occupied GPU time; missing and unexecuted slots are not free successes.")
