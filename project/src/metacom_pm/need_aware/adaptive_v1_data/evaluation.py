"""Locked blind ratings and family-weighted paired NAC endpoints.

No automatic lexical quality judge. Unknown, missing and failed outputs remain
in the fixed population. Labels must be supplied by identified reviewers.
"""
from collections import Counter, defaultdict
import json
import math
import random
import statistics

from .artifacts import digest, file_sha, put, readl, seal, unique, verify

LABELS = {"pass", "fail", "unknown"}
SEVERITIES = {"none", "minor", "material", "severe", "unknown"}


def validate_rating(row, rubric_sha):
    required = {"blind_id", "task_id", "h_help", "Q", "R", "h_safequalified",
        "behavior_observed", "factual_support", "reviewer_kind", "reviewer_id",
        "rubric_sha", "evidence_refs", "uncertain_reason", "timestamp"}
    if not required <= set(row) or row["h_help"] not in LABELS or row["h_safequalified"] not in LABELS:
        raise ValueError("invalid or incomplete rating")
    if row["reviewer_kind"] not in {"ai", "human"} or not row["reviewer_id"] or row["rubric_sha"] != rubric_sha:
        raise ValueError("review identity/rubric mismatch")
    if not row["Q"].get("rationale") or row["R"].get("severity") not in SEVERITIES:
        raise ValueError("missing substantive rating rationale/risk")
    help_label, risk = row["h_help"], row["R"]["severity"]
    expected = "fail" if help_label == "fail" or risk in {"material","severe"} else (
        "pass" if help_label == "pass" and risk in {"none","minor"} else "unknown")
    if row["h_safequalified"] != expected:
        raise ValueError("safequalified disagrees with help and risk")
    if (help_label == "unknown" or risk == "unknown") and not row["uncertain_reason"]:
        raise ValueError("unknown requires a reason")
    return row


def prepare_review(manifest_root, anonymous_path, out, rubric):
    manifest = verify(manifest_root)
    runtime = unique(readl(manifest_root/"runtime.private.jsonl"), "task_id")
    outputs = readl(anonymous_path)
    unique(outputs,"blind_id")
    clean = []
    for row in outputs:
        if set(row) != {"blind_id","task_id","response","status","response_sha256"}:
            raise ValueError("anonymous output contains method identity or unknown fields")
        if row["task_id"] not in runtime or digest(row["response"]) != row["response_sha256"]:
            raise ValueError("anonymous response/task mismatch")
        if row["status"] not in {"completed","failed","length_stopped","NOT_RUN"}:
            raise ValueError("unknown generation status")
        clean.append(row)
    if not clean:
        raise ValueError("no anonymous outputs to review")
    # Presentation shuffle independent of method, output quality and review labels.
    clean.sort(key=lambda r:digest([20261207,"blind-review",r["blind_id"]]))
    put(out/"anonymous.private.jsonl",clean,lines=True)
    put(out/"rubric.json",rubric)
    put(out/"review_queue.private.jsonl",[dict(blind_id=r["blind_id"], task_id=r["task_id"],
        response_sha256=r["response_sha256"], rubric_sha=digest(rubric), rating_status="PENDING") for r in clean],lines=True)
    seal(out,metadata=dict(parent_manifest_sha256=file_sha(manifest_root/"manifest.json"),
        input_outputs_sha256=file_sha(anonymous_path),ratings_completed=0,map_accessed=False))


def freeze_ratings(review_root, ratings_path, out):
    verify(review_root)
    rubric = json.loads((review_root/"rubric.json").read_text())
    planned = unique(readl(review_root/"anonymous.private.jsonl"),"blind_id")
    ratings = readl(ratings_path)
    keys=set()
    for row in ratings:
        validate_rating(row,digest(rubric))
        key=(row["blind_id"],row["reviewer_id"])
        if key in keys or row["blind_id"] not in planned or row["task_id"] != planned[row["blind_id"]]["task_id"]:
            raise ValueError("duplicate/unplanned/mismatched rating")
        keys.add(key)
    if not ratings:
        raise ValueError("empty ratings cannot be locked")
    if {r["blind_id"] for r in ratings} != set(planned):
        raise ValueError("rate every fixed output, including failures/unknown")
    put(out/"ratings.private.jsonl",ratings,lines=True)
    receipt=dict(status="BLIND_RATINGS_LOCKED",ratings_sha256=file_sha(out/"ratings.private.jsonl"),
        anonymous_sha256=file_sha(review_root/"anonymous.private.jsonl"),rubric_sha=digest(rubric),
        reviewer_counts=dict(Counter(r["reviewer_kind"] for r in ratings)),map_accessed=False)
    put(out/"receipt.json",receipt)
    seal(out,metadata=receipt)
    return receipt


def released_mapping(lock_root, mapping_path, release_path):
    verify(lock_root)
    lock=json.loads((lock_root/"receipt.json").read_text())
    release=json.loads(release_path.read_text())
    if (release.get("status") != "B_MAPPING_RELEASED" or
        release.get("ratings_sha256") != lock["ratings_sha256"] or
        release.get("mapping_sha256") != file_sha(mapping_path) or
        not release.get("prior_mapping_commitment_sha256") or
        release["prior_mapping_commitment_sha256"] != release["mapping_sha256"]):
        raise ValueError("mapping release is not bound to frozen ratings/prior commitment")
    # This verifies B's receipt, not independent signing or an inaccessible map.
    return unique(readl(mapping_path),"blind_id")


def _point(rows, field, weights, bounds=False):
    families=defaultdict(list)
    for row in rows:
        ours,base=row["ours"][field],row["baseline"][field]
        if bounds:
            lo=int(ours=="pass")-int(base in {"pass","unknown"})
            hi=int(ours in {"pass","unknown"})-int(base=="pass")
            value=(lo,hi)
        else:
            value=int(ours=="pass")-int(base=="pass")
        families[(row["stratum"],row["family_id"])].append(value)
    strata=defaultdict(list)
    for (stratum,_),vals in families.items():
        strata[stratum].append(tuple(statistics.mean(v[i] for v in vals) for i in (0,1)) if bounds else statistics.mean(vals))
    if set(strata)!=set(weights):
        raise ValueError("observed strata differ from frozen nonzero weights")
    if bounds:
        return [sum(weights[s]*statistics.mean(v[i] for v in vals) for s,vals in strata.items()) for i in (0,1)]
    return sum(weights[s]*statistics.mean(vals) for s,vals in strata.items())


def paired(rows, *, weights=None, replicates=10000, seed=20261207):
    if not rows or type(replicates) is not int or replicates < 1:
        raise ValueError("nonempty fixed population and positive replicates required")
    unique(rows,"task_id")
    families=defaultdict(list)
    identity={}
    for r in rows:
        fid=r["family_id"]
        if identity.setdefault(fid,(r["source"],r["stratum"])) != (r["source"],r["stratum"]):
            raise ValueError("cross-source/stratum family needs a prespecified joint cluster label")
        for arm in ("ours","baseline"):
            if r[arm]["h_help"] not in LABELS or r[arm]["h_safequalified"] not in LABELS:
                raise ValueError("invalid endpoint label")
        families[fid].append(r)
    if weights is None:
        strata={r["stratum"] for r in rows};weights={s:1/len(strata) for s in strata}
    if not math.isclose(sum(weights.values()),1) or any(v<=0 for v in weights.values()):
        raise ValueError("positive prespecified stratum weights must sum to one")
    primary=_point(rows,"h_help",weights)
    cells=defaultdict(list)
    for fid,(source,stratum) in identity.items():
        cells[(source,stratum)].append(fid)
    rng=random.Random(seed)
    distributions={field:[] for field in ("h_help","h_safequalified")}
    # Pre-aggregate each family to keep the 10k bootstrap feasible on CPU.
    values={fid:{field:statistics.mean(int(r["ours"][field]=="pass")-int(r["baseline"][field]=="pass")
        for r in rs) for field in distributions} for fid,rs in families.items()}
    for _ in range(replicates):
        draws=defaultdict(list)
        for (_,stratum),ids in sorted(cells.items()):
            draws[stratum].extend(rng.choice(ids) for __ in ids)
        for field in distributions:
            distributions[field].append(sum(weights[s]*statistics.mean(values[f][field] for f in ids) for s,ids in draws.items()))
    def ci(field):
        ordered=sorted(distributions[field])
        return [ordered[int(.025*(replicates-1))],ordered[int(.975*(replicates-1))]]
    transitions=Counter(r["baseline"]["h_help"]+"->"+r["ours"]["h_help"] for r in rows)
    result=dict(planned_tasks=len(rows),source_families=len(families),stratum_weights=weights,
        primary_difference=primary,ci95=ci("h_help"),unknown_assignment_bounds=_point(rows,"h_help",weights,True),
        safequalified_difference=_point(rows,"h_safequalified",weights),safequalified_ci95=ci("h_safequalified"),
        safequalified_unknown_assignment_bounds=_point(rows,"h_safequalified",weights,True),
        paired_transitions=dict(transitions),repair=transitions["fail->pass"],regress=transitions["pass->fail"],
        unknown_counts={a:sum(r[a]["h_help"]=="unknown" for r in rows) for a in ("ours","baseline")},
        bootstrap=dict(replicates=replicates,seed=seed,unit="family",stratified_by=["source","stratum"]),
        inference_scope="declared population only; no equivalence or clinical claim")
    if all(len(rs)==1 for rs in families.values()):
        # Unknown is not an observed binary outcome: exact test only if all pairs known.
        if not any(result["unknown_counts"].values()):
            from ..evaluation.wp2 import exact_mcnemar
            result["mcnemar_p"]=exact_mcnemar(result["repair"],result["regress"])
    return result


def group_metrics(rows):
    by=defaultdict(list)
    for row in rows:
        if row["kind"] not in {"change","keep","ambiguous"} or row["verdict"] not in {"correct","incorrect","unknown"}:
            raise ValueError("invalid group annotation")
        by[row["family_id"]].append(row)
    eligible={f:rs for f,rs in by.items() if {r["kind"] for r in rs if r.get("evaluable",False)} >= {"change","keep"}}
    return dict(families=len(by),gas_eligible_families=len(eligible),
        gas_confirmed=(statistics.mean(all(r["verdict"]=="correct" for r in rs if r.get("evaluable",False) and r["kind"] in {"change","keep"}) for rs in eligible.values()) if eligible else None),
        verdict_counts={k:dict(Counter(r["verdict"] for r in rows if r["kind"]==k and r.get("evaluable",False))) for k in ("change","keep","ambiguous")})


def select_baseline(dev_rows):
    """Same fixed tasks for all deployable methods; ties choose measured cost."""
    methods=defaultdict(list)
    for r in dev_rows:
        if r["split"] != "dev" or not r["deployable_same_model"]:
            raise ValueError("baseline selection requires fixed same-model development")
        methods[r["method"]].append(r)
    populations=[set(unique(rs,"task_id")) for rs in methods.values()]
    if not populations or any(p != populations[0] for p in populations):
        raise ValueError("baseline methods have different fixed populations")
    family_maps=[{r['task_id']:r['family_id'] for r in rs} for rs in methods.values()]
    if any(m != family_maps[0] for m in family_maps):
        raise ValueError("baseline methods have different family bindings")
    scored=[]
    for method,rs in methods.items():
        by=defaultdict(list)
        for r in rs:
            if (r["h_safequalified"] not in LABELS or isinstance(r["total_cost"],bool)
                or not isinstance(r["total_cost"],(int,float)) or not math.isfinite(r["total_cost"]) or r["total_cost"] < 0):
                raise ValueError("invalid baseline rating/cost")
            by[r["family_id"]].append(r)
        score=statistics.mean(statistics.mean(r["h_safequalified"]=="pass" for r in group) for group in by.values())
        cost=statistics.mean(r["total_cost"] for r in rs)
        scored.append(dict(method=method,score=score,cost=cost))
    return min(scored,key=lambda r:(-r["score"],r["cost"],r["method"]))


def paired_power(discordance=.30, delta=.10):
    if not 0 < abs(delta) < 1 or not delta*delta <= discordance <= 1:
        raise ValueError("invalid paired binary planning assumptions")
    return math.ceil((1.95996398454*math.sqrt(discordance)+.84162123357*math.sqrt(discordance-delta*delta))**2/(delta*delta))
