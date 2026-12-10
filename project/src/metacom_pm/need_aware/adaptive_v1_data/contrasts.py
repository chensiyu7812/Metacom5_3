"""Explicit-population, family-weighted linear contrasts of reviewed outcomes.

Accepts observed binary values or None, never derives a reply-quality label.
The caller supplies the frozen population, stratum weights and contrast terms.
This also supports resource-by-Generator interactions with paired cluster draws.
"""
from collections import defaultdict
import math
import random
import statistics

from .artifacts import unique


def linear_contrast(rows, coefficients, *, population, weights, replicates=10000,
                    seed=20261207):
    """None stays in the denominator; bounds assign each unknown adversely.

    Rows have task_id, family_id, source, stratum, population, and values.
    Values are named 0/1/None endpoints. Positive coefficients count successes
    (or risk events for a risk endpoint); negative coefficients subtract them.
    Families are sampled within source/stratum as in the existing A protocol.
    """
    if (not rows or not population or type(replicates) is not int or replicates < 1
            or not coefficients or not weights):
        raise ValueError("explicit nonempty population, contrast and weights required")
    unique(rows, "task_id")
    for values in (coefficients, weights):
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
               for v in values.values()):
            raise ValueError("finite coefficients and weights required")
    if not math.isclose(sum(weights.values()), 1) or any(w <= 0 for w in weights.values()):
        raise ValueError("positive frozen weights must sum to one")
    families = defaultdict(list)
    identity = {}
    unknown = {term: 0 for term in coefficients}
    for row in rows:
        if row["population"] != population or set(row["values"]) != set(coefficients):
            raise ValueError("different population or missing/unplanned contrast term")
        fid = row["family_id"]
        cell = (row["source"], row["stratum"])
        if identity.setdefault(fid, cell) != cell:
            raise ValueError("cross-source/stratum family requires a frozen joint cluster rule")
        point = lower = upper = 0.0
        for term, coefficient in coefficients.items():
            value = row["values"][term]
            if value is not None and (type(value) not in (int, float) or value not in (0, 1)):
                raise ValueError("reviewed binary value or None required")
            if value is None:
                unknown[term] += 1
                lower += min(0, coefficient)
                upper += max(0, coefficient)
            else:
                point += coefficient * value
                lower += coefficient * value
                upper += coefficient * value
        families[fid].append((point, lower, upper))
    if {s for _, s in identity.values()} != set(weights):
        raise ValueError("population strata differ from frozen weights")
    values = {fid: tuple(statistics.mean(x[i] for x in rs) for i in range(3))
              for fid, rs in families.items()}
    cells = defaultdict(list)
    for fid, cell in identity.items():
        cells[cell].append(fid)
    def estimate(draws, index):
        return sum(weights[s] * statistics.mean(values[f][index] for f in ids)
                   for s, ids in draws.items())
    original = defaultdict(list)
    for fid, (_, stratum) in identity.items():
        original[stratum].append(fid)
    rng = random.Random(seed)
    distribution = []
    for _ in range(replicates):
        draws = defaultdict(list)
        for (_, stratum), ids in sorted(cells.items()):
            ids = sorted(ids)
            draws[stratum].extend(rng.choice(ids) for __ in ids)
        distribution.append(estimate(draws, 0))
    distribution.sort()
    return dict(population=population, planned_tasks=len(rows), source_families=len(families),
                coefficients=coefficients, stratum_weights=weights,
                confirmed_estimate=estimate(original, 0),
                ci95=[distribution[int(.025*(replicates-1))], distribution[int(.975*(replicates-1))]],
                unknown_assignment_bounds=[estimate(original, 1), estimate(original, 2)],
                unknown_counts=unknown,
                bootstrap=dict(replicates=replicates, seed=seed, unit="family",
                               stratified_by=["source", "stratum"]),
                unknown_policy="fixed denominator; confirmed estimate uses zero for unconfirmed outcomes; bounds are not confidence intervals")
