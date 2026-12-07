"""A-only argparse entry points; all commands perform CPU data operations."""
import argparse
import json
from pathlib import Path

from .artifacts import digest, file_sha, new_dir, put, readl, seal, unique, verify


def main(command=None):
    parser=argparse.ArgumentParser(description=__doc__)
    if command is None:
        parser.add_argument("command",choices=["inventory","make_families","review_norms","build_supervision","build_requests","blind_review","analyze","audit_cost","build_training_guard","make_handoff"])
        known,_=parser.parse_known_args();command=known.command
    parser.add_argument("--out",type=Path,required=True)
    if command=="inventory":
        parser.add_argument("--config",type=Path,required=True);parser.add_argument("--base",required=True)
    elif command=="make_families":
        parser.add_argument("--inventory",type=Path,required=True)
        parser.add_argument("--mode",choices=["fit-dev"],default="fit-dev")
        parser.add_argument("--fit-count",type=int,default=240);parser.add_argument("--dev-count",type=int,default=60)
    elif command in {"review_norms","build_supervision","build_requests","make_handoff","build_training_guard"}:
        parser.add_argument("--bundle",type=Path,required=True)
        if command=="build_training_guard":parser.add_argument("--inherited",type=Path,required=True)
        if command=="build_supervision":parser.add_argument("--reviews",type=Path,required=True)
        if command=="review_norms":
            parser.add_argument("--reviews",type=Path,required=True)
            parser.add_argument("--variants",type=Path)
        if command=="build_requests":
            parser.add_argument("--experiment",choices=["skill6","attribution","g_train_eval","fit_memory","route_matrix","multi"],required=True)
            parser.add_argument("--split",choices=["fit","dev"],default="dev");parser.add_argument("--limit",type=int)
            parser.add_argument("--task-ids",type=Path,help="JSON list of exact tasks; cannot be combined with --limit")
    elif command=="blind_review":
        parser.add_argument("--mode",choices=["prepare","freeze"],default="prepare")
        parser.add_argument("--manifest",type=Path,required=True)
        parser.add_argument("--outputs",type=Path);parser.add_argument("--rubric",type=Path)
        parser.add_argument("--ratings",type=Path)
    elif command=="analyze":
        parser.add_argument("--ratings",type=Path,required=True,help="sealed locked ratings directory")
        parser.add_argument("--map",type=Path,required=True);parser.add_argument("--release",type=Path,required=True)
        parser.add_argument("--b-exchange",type=Path,help="sealed B packet import using its prior salted commitment")
        parser.add_argument("--b-salt",type=Path,help="B-released SALT.private.json; used only with --b-exchange")
        parser.add_argument("--population",type=Path,required=True);parser.add_argument("--reviewer",required=True)
        parser.add_argument("--ours",required=True);parser.add_argument("--baseline",required=True)
        parser.add_argument("--replicates",type=int,default=10000)
        parser.add_argument("--weights",type=Path,help="Frozen nonzero stratum weights, JSON object")
        parser.add_argument("--rating-assignments",type=Path,help="Fixed blind ID/reviewer assignment JSONL")
        parser.add_argument("--secondary-pvalues",type=Path,help="Prespecified family of secondary p-values; null members remain in family size")
    elif command=="audit_cost":
        parser.add_argument("--population",type=Path,required=True,help="Fixed logical ID/task/method JSONL")
        parser.add_argument("--logical",type=Path,required=True,help="Logical outcomes with hash-bound execution refs")
        parser.add_argument("--physical",type=Path,required=True,help="Measured unique executions; may be empty before a run")
        parser.add_argument("--preprocessing",type=Path,required=True,help="Measured preprocessing JSONL; empty means not supplied")
    args=parser.parse_args()
    if command=="inventory":
        from . import AUTHORITY
        if args.base!=AUTHORITY:parser.error("base must be the accepted fixed PR87 commit")
    out=new_dir(args.out)
    if command=="inventory":
        from .sources import inventory
        result=inventory(json.loads(args.config.read_text()),out)
    elif command=="make_families":
        from .build import make_families
        result=make_families(args.inventory,out,fit_count=args.fit_count,dev_count=args.dev_count)
    elif command=="build_supervision":
        from .supervision import build_supervision
        result=build_supervision(args.bundle,args.reviews,out)
    elif command=="review_norms":
        from .norms import review_norms
        result=review_norms(args.bundle,args.reviews,args.variants,out)
    elif command=="build_requests":
        from .requests import build_requests
        selection=json.loads(args.task_ids.read_text()) if args.task_ids is not None else None
        if args.task_ids is not None and not isinstance(selection,list):
            parser.error("--task-ids must contain a JSON list")
        result=build_requests(args.bundle,args.experiment,out,split=args.split,limit=args.limit,task_ids=selection)
    elif command=="build_training_guard":
        from .guards import build_training_guard
        result=build_training_guard(args.bundle,args.inherited,out)
    elif command=="blind_review":
        from .evaluation import prepare_review,freeze_ratings
        if args.mode=="prepare":
            if args.outputs is None or args.rubric is None:parser.error("prepare requires --outputs and --rubric")
            prepare_review(args.manifest,args.outputs,out,json.loads(args.rubric.read_text()));result=dict(status="REVIEW_PENDING")
        else:
            if args.ratings is None:parser.error("freeze requires --ratings")
            result=freeze_ratings(args.manifest,args.ratings,out)
    elif command=="analyze":
        from .evaluation import released_mapping,paired
        from .statistics import risk_summary,agreement,holm
        if bool(args.b_exchange) != bool(args.b_salt):
            raise ValueError("--b-exchange and --b-salt must be supplied together")
        if args.b_exchange:
            from .b_exchange import released_b_mapping
            mapping=released_b_mapping(args.ratings,args.b_exchange,args.map,args.b_salt,args.release)
        else:
            mapping=released_mapping(args.ratings,args.map,args.release)
        all_ratings=readl(args.ratings/"ratings.private.jsonl")
        ratings=[r for r in all_ratings if r["reviewer_id"]==args.reviewer]
        labels={}
        for r in ratings:
            m=mapping[r["blind_id"]]
            if m["task_id"]!=r["task_id"]:raise ValueError("map/task mismatch")
            key=(r["task_id"],m["method"])
            if key in labels:raise ValueError("duplicate task/method rating")
            labels[key]=r
        if not ratings:raise ValueError("requested reviewer has no locked ratings")
        population=readl(args.population);unique(population,"task_id")
        if not {r['task_id'] for r in ratings} <= {r['task_id'] for r in population}:
            raise ValueError("ratings outside declared fixed population")
        rows=[]
        for p in population:
            row=dict(p)
            for slot,method in (("ours",args.ours),("baseline",args.baseline)):
                row[slot]=labels.get((p["task_id"],method),dict(h_help="unknown",h_safequalified="unknown",status="missing"))
            rows.append(row)
        weights=json.loads(args.weights.read_text()) if args.weights else None
        result=paired(rows,weights=weights,replicates=args.replicates)
        result.update(reviewer=args.reviewer,reviewer_kinds=sorted({r["reviewer_kind"] for r in ratings}),
                      independent_human_primary="not established by reviewer metadata alone")
        put(out/"paired_analysis.json",result)
        put(out/"risk_analysis.json",risk_summary(rows,weights=weights,replicates=args.replicates))
        if args.rating_assignments:
            assignments=readl(args.rating_assignments)
            declared_tasks={r['task_id'] for r in population}
            if any(a['task_id'] not in declared_tasks or a['blind_id'] not in mapping
                   or mapping[a['blind_id']]['task_id']!=a['task_id'] for a in assignments):
                raise ValueError('rating assignments outside released population')
            put(out/"agreement.private.json",agreement(all_ratings,assignments))
        if args.secondary_pvalues:
            values=json.loads(args.secondary_pvalues.read_text())
            put(out/"secondary_holm.json",dict(planned_family=len(values),observed_tests=sum(v is not None for v in values.values()),
                raw=values,adjusted=holm(values),scope='Declared secondary family only; primary comparison is separate.'))
        paths={k:getattr(args,k) for k in ('map','release','population','weights','rating_assignments','secondary_pvalues','b_salt')}
        if args.b_exchange:paths['b_exchange_manifest']=args.b_exchange/'manifest.json'
        put(out/"analysis_bindings.json",dict(files={k:file_sha(v) for k,v in paths.items() if v is not None},
            locked_ratings_manifest_sha256=file_sha(args.ratings/'manifest.json'),reviewer=args.reviewer,
            ours=args.ours,baseline=args.baseline,replicates=args.replicates,seed=20261207,
            prespecification='Bindings preserve supplied inputs; chronology and independent-human status require the original freezes.'))
        seal(out,metadata=result)
    elif command=="audit_cost":
        from .statistics import cost_summary
        result=cost_summary(readl(args.population),readl(args.logical),readl(args.physical),readl(args.preprocessing))
        put(out/'cost_analysis.json',result)
        put(out/'analysis_bindings.json',{k:file_sha(getattr(args,k)) for k in ('population','logical','physical','preprocessing')})
        seal(out,metadata=dict(status='A_COST_ACCOUNTING_READY',planned_logical=result['planned_logical'],
            recorded_unique_executions=result['recorded_unique_executions'],model_calls_performed_by_analysis=0,
            run_authorized=False,formal_test_opened=False))
    else:
        manifest=verify(args.bundle)
        exported={}
        # Copy exact sealed bytes; do not hand A-only norm/ratings/raw candidates to B.
        for rel,entry in manifest["files"].items():
            if entry["audience"].startswith("B_"):
                path=out/rel;path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                with path.open("xb") as target:target.write((args.bundle/rel).read_bytes())
                path.chmod(0o600);exported[rel]=entry["audience"]
        result=dict(status="A_HANDOFF_READY",parent_manifest_sha256=file_sha(args.bundle/"manifest.json"),
            exported_files=len(exported),model_status="NOT_RUN",B_acceptance="PENDING")
        put(out/"receipt.json",result);seal(out,metadata=result,audiences=exported)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
