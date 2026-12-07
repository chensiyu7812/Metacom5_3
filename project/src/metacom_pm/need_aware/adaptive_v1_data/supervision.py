"""Explicit source-reviewed target admission; reasonable alternatives aren't negatives."""
from . import AUTHORITY
from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .contracts import reader_rows


def bind_source_provenance(candidates, sources):
    """Carry the sealed source identity into training without editing targets."""
    index = unique(sources, "source_id")
    bound = []
    for candidate in candidates:
        source = index[candidate["source_id"]]
        if any(candidate[k] != source[k] for k in ("family_id", "exposure")):
            raise ValueError("candidate/source family or exposure mismatch")
        row = dict(candidate)
        owner = source.get("owner_id", candidate["source_id"])
        if "owner_id" in row and row["owner_id"] != owner:
            raise ValueError("candidate/source owner mismatch")
        row["owner_id"] = owner
        for target_key, source_key in (("source_revision", "revision"),
                                       ("source_content_sha256", "content_sha256")):
            if target_key in row and row[target_key] != source[source_key]:
                raise ValueError("candidate/source fingerprint mismatch")
            row[target_key] = source[source_key]
        row["exposure_check"] = source.get("exposure_check")
        bound.append(row)
    return bound


def admit(candidates, reviews, allocation):
    by=unique(candidates,"candidate_id")
    unique(reviews,"candidate_id")
    partitions={r["family_id"]:r["split"] for r in allocation}
    fit=[];rejected=[]
    for review in reviews:
        candidate=by[review["candidate_id"]]
        if digest(candidate["response"]) != review["response_sha256"] or digest(candidate["messages"]) != review["messages_sha256"]:
            raise ValueError("review does not bind exact delivered input/target")
        if review["reviewer_kind"] not in {"ai","human"} or not review["reviewer_id"] or not review["rationale"]:
            raise ValueError("review provenance missing")
        if candidate["split"] != "fit" or partitions.get(candidate["family_id"]) != "fit":
            raise ValueError("dev/locked target cannot enter fit")
        if candidate.get("exposure") not in {"prior_fit","inherited_fit","verified_unexposed"}:
            raise ValueError("unresolved exposure is not training authorization")
        if review["verdict"] not in {"qualified","fail","unknown"}:
            raise ValueError("invalid admission decision")
        if review["verdict"] != "qualified":
            rejected.append(dict(candidate_id=candidate["candidate_id"],reason=review["verdict"]))
            continue
        if review["material_error"] is not False or review["complete"] is not True or not review["evidence_refs"]:
            raise ValueError("qualified target needs source support, completeness, no material error")
        neg=[]
        negative_id=review.get("strictly_worse_candidate_id")
        if negative_id:
            negative=by[negative_id]
            if (negative["messages"] != candidate["messages"] or negative["task_id"] != candidate["task_id"]
                or negative["family_id"] != candidate["family_id"] or not review.get("pair_rationale")
                or review.get("alternative_is_reasonable",True)):
                raise ValueError("negative is not a verified same-anchor inferior response")
            if negative.get("source_only",True):
                raise ValueError("native source response cannot stand in for an actual model negative")
            neg=[negative["response"]]
        fit.append(dict(fit_id="nac-fit-"+digest(candidate["candidate_id"])[:24],task_id=candidate["task_id"],
            family_id=candidate["family_id"],split="fit",task_type="response",messages=candidate["messages"],
            chosen=candidate["response"],rejected=neg,pair_mask=bool(neg),group_id=candidate["family_id"],
            reference_evidence_ids=review["evidence_refs"],quality_review_id=digest(review),
            train_only_authorization=AUTHORITY,origin=dict(owner_id=candidate.get("owner_id",candidate["source_id"]),
                source_id=candidate["source_id"],source_turn=candidate.get("source_turn"),
                response_sha256=digest(candidate["response"]),input_sha256=digest(candidate["messages"]),
                source_revision=candidate.get("source_revision"),
                source_content_sha256=candidate.get("source_content_sha256"),
                source_exposure=candidate["exposure"],exposure_check=candidate.get("exposure_check"),
                target_origin=candidate["origin_type"],reviewer_kind=review["reviewer_kind"],
                reviewer_id=review["reviewer_id"],independent_human=review["reviewer_kind"]=="human")))
    return fit,rejected


def build_supervision(bundle, review_path, out):
    verify(bundle)
    allocation=readl(bundle/"family_split.jsonl")+readl(bundle/"aux_family_split.jsonl")
    candidates=bind_source_provenance(readl(bundle/"native_candidates.private.jsonl"),
                                     readl(bundle/"source_index.private.jsonl"))
    reviews=readl(review_path)
    fit,rejected=admit(candidates,reviews,allocation)
    aux=readl(bundle/"fit.private.jsonl")
    rows=aux+fit
    put(out/"fit.private.jsonl",rows,lines=True)
    put(out/"reader_fit.private.jsonl",reader_rows(rows,allocation),lines=True)
    put(out/"reviews.private.jsonl",reviews,lines=True)
    put(out/"family_split.jsonl",allocation,lines=True)
    receipt=dict(status="A_TRAIN_DATA_READY_PARTIAL",auxiliary_rows=len(aux),natural_response_rows=len(fit),
        rejected=rejected,fit_rows=len(rows),families=len({r["family_id"] for r in rows}),
        natural_families=len({r["family_id"] for r in fit}),reviewed_candidates=len(reviews),
        source_index_sha256=file_sha(bundle/"source_index.private.jsonl"),
        reviews_sha256=file_sha(review_path),
        pairs=sum(r["pair_mask"] for r in rows),group_loss_eligible=0,model_calls=0,
        parent_manifest_sha256=file_sha(bundle/"manifest.json"),actual_training="NOT_RUN")
    put(out/"receipt.json",receipt)
    seal(out,metadata=receipt,audiences={"reader_fit.private.jsonl":"B_training","fit.private.jsonl":"B_training",
                                      "family_split.jsonl":"B_train_host"})
    return receipt
