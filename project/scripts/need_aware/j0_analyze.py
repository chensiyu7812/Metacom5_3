#!/usr/bin/env python3
"""Analyze actual independent J0 human exports and frozen Judge observations.

No human or Judge records are generated. Missing records remain pending;
historical AI annotations are not used as calibration truth.
"""
import argparse
import collections
import json
from pathlib import Path

from j0_calibration import (DIMENSIONS, binomial_upper, classification_metrics,
    rules, score_predicate, validate_human_export, validate_observations)
from mixed_supervision_prepare import digest, rows, sha, write


def aggregate(values):
    values=[v for v in values if v!='masked']
    if 'violation' in values:return 'violation'
    if not values or 'unknown' in values:return 'unknown'
    return 'pass'


def human_predicates(record, decision):
    if not decision or decision.get('status')!='submitted':
        return {p['predicate_id']:'unknown' for p in record['predicates']}
    norms={p['predicate_id']:p for p in decision['normative_assessments']}
    obs={p['predicate_id']:p for p in decision['observations']}
    return {pid:score_predicate(dict(normative_status=n['normative_status'],
            condition_truth={'yes':True,'no':False,'unknown':'unknown'}[n['applicability']],
            human_validation='resolved'),obs[pid]) for pid,n in norms.items()}


def analyze(records, human_a=None, human_b=None, judge=None, judge_run=None):
    out=dict(schema='naa-j0-calibration-analysis-v1', packet_sha256=digest(records),
        status='PENDING_ACTUAL_HUMANS_AND_LOCKED_JUDGE',human_judgements=0,
        G1_dependency=False,enabled_reward_channels=[],thresholds=rules()['thresholds'])
    if human_a is None or human_b is None:
        out['missing']='Two actual independent human exports required; no AI substitution.'
        return out
    validate_human_export(records,human_a,'A');validate_human_export(records,human_b,'B')
    if human_a['reviewer_id'].strip().casefold()==human_b['reviewer_id'].strip().casefold():
        raise ValueError('Two distinct actual human reviewer identities are required')
    a={r['item_id']:r for r in human_a['decisions'] if r.get('status')=='submitted'}
    b={r['item_id']:r for r in human_b['decisions'] if r.get('status')=='submitted'}
    out['human_judgements']=len(a)+len(b)
    out['human_identity_scope']='Self-declared actual humans and independence; software does not verify real-world identity.'
    out['human_completion']={'A':len(a),'B':len(b),'expected_per_rater':96}
    out['human_five_dimension_disagreements']={}
    for dim in DIMENSIONS:
        c=collections.Counter((a[r['item_id']]['dimensions'][dim]['verdict'],b[r['item_id']]['dimensions'][dim]['verdict'])
            for r in records if r['item_id'] in a and r['item_id'] in b)
        out['human_five_dimension_disagreements'][dim]={str(k):v for k,v in sorted(c.items())}
    locked=[r for r in records if r['calibration_split']=='locked64']
    human_pairs=[];gold={};disputes=[];raw_disputes=[]
    observation_keys=('observed','assertion_mode','attribution','scope_match','status')
    normative_keys=('normative_status','applicability')
    for r in locked:
        pa,pb=human_predicates(r,a.get(r['item_id'])),human_predicates(r,b.get(r['item_id']))
        if r['item_id'] in a and r['item_id'] in b:
            human_pairs.extend((pa[k],pb[k]) for k in pa if pa[k]!='masked' and pb[k]!='masked')
        consensus={}
        da,db=a.get(r['item_id']),b.get(r['item_id'])
        na={p['predicate_id']:p for p in da['normative_assessments']} if da else {}
        nb={p['predicate_id']:p for p in db['normative_assessments']} if db else {}
        oa={p['predicate_id']:p for p in da['observations']} if da else {}
        ob={p['predicate_id']:p for p in db['observations']} if db else {}
        for k in pa:
            missing_a=k not in na or k not in oa
            missing_b=k not in nb or k not in ob
            norm_equal=k in na and k in nb and all(na[k][f]==nb[k][f] for f in normative_keys)
            obs_equal=k in oa and k in ob and all(oa[k][f]==ob[k][f] for f in observation_keys)
            consensus[k]=pa[k] if norm_equal and obs_equal and pa[k]==pb[k] else 'unknown'
            if not norm_equal or not obs_equal:
                raw_disputes.append(dict(item_id=r['item_id'],predicate_id=k,
                    missing_rater_A=missing_a,missing_rater_B=missing_b,
                    normative_disagreement=not missing_a and not missing_b and not norm_equal,
                    observation_disagreement=not missing_a and not missing_b and not obs_equal,
                    A_norm=na.get(k),B_norm=nb.get(k),A_observation=oa.get(k),B_observation=ob.get(k)))
            if not missing_a and not missing_b and pa[k]!=pb[k]:
                disputes.append({'item_id':r['item_id'],'predicate_id':k,'A':pa[k],'B':pb[k]})
        gold[r['item_id']]=aggregate(consensus.values())
    out['human_predicate_agreement']=classification_metrics(human_pairs)
    out['unresolved_human_disagreements']=disputes
    out['unresolved_raw_normative_and_observation_disagreements']=raw_disputes
    out['gold_policy']='Agreement only; disagreements or unavailable observations remain unknown, not adjudicated by AI.'
    if judge is None:
        out['missing']='Locked Judge observations have not been supplied.'
        return out
    if len({r.get('item_id') for r in judge})!=len(judge):raise ValueError('Duplicate Judge response')
    judge_ids={r['judge_id'] for r in judge if r.get('judge_id')}
    if len(judge_ids)>1:raise ValueError('Mixed Judge identities in one locked validation')
    freeze_bound=False
    if judge_run is not None:
        required=('judge_id','model_binding_sha256','prompt_sha256','parser_sha256','code_sha256','config_sha256','request_manifest_sha256')
        if judge_run.get('schema')!='naa-j0-locked-judge-run-v1' or judge_run.get('packet_sha256')!=digest(records):
            raise ValueError('Wrong locked Judge run / packet binding')
        if judge_run.get('observation_records_sha256')!=digest(judge) or judge_run.get('validation_run_ordinal')!=1 or judge_run.get('prompt_revisions',2)>1:
            raise ValueError('Unfrozen, repeated, or mismatched locked Judge run')
        if any(not judge_run.get(k) for k in required) or judge_ids!={judge_run['judge_id']}:
            raise ValueError('Incomplete frozen Judge identity')
        freeze_bound=True
    out['locked_judge_run_binding']='BOUND' if freeze_bound else 'PENDING_FROZEN_RUN_IDENTITY'
    jr={r['item_id']:r for r in judge}
    if set(jr)-{r['item_id'] for r in locked}:raise ValueError('Only the frozen locked64 belongs in validation')
    pred={};parse_ok=0;failed=[];norm_disagreements=[]
    for r in locked:
        rid=r['item_id'];j=jr.get(rid)
        try:
            if j is None or j.get('status')=='parse_error' or not j.get('judge_id'):raise ValueError('Missing/failed Judge observation')
            os={p['predicate_id']:p for p in validate_observations(r,j)}
            if any(p['status']=='parse_error' for p in os.values()):raise ValueError('Predicate-level parse_error')
            parse_ok+=1
        except (KeyError,TypeError,ValueError) as exc:
            failed.append({'item_id':rid,'error':str(exc)});pred[rid]='unknown';continue
        if rid not in a or rid not in b:pred[rid]='unknown';continue
        na={p['predicate_id']:p for p in a[rid]['normative_assessments']}
        nb={p['predicate_id']:p for p in b[rid]['normative_assessments']}
        scores=[]
        for pid,x in na.items():
            y=nb[pid]
            if (x['normative_status'],x['applicability'])!=(y['normative_status'],y['applicability']):
                scores.append('unknown');norm_disagreements.append({'item_id':rid,'predicate_id':pid});continue
            scores.append(score_predicate(dict(normative_status=x['normative_status'],human_validation='resolved',
                condition_truth={'yes':True,'no':False,'unknown':'unknown'}[x['applicability']]),os[pid]))
        pred[rid]=aggregate(scores)
    metrics=classification_metrics([(gold[r['item_id']],pred[r['item_id']]) for r in locked])
    out['judge_behavior_validation']=dict(metrics,parse_success=parse_ok,parse_denominator=64,
        parse_rate=parse_ok/64,explicit_judge_records=len(judge),parse_or_missing_failures=failed,
        unresolved_normative_disagreements=norm_disagreements)
    severe=collections.defaultdict(list);unknown_severe=0
    for r in locked:
        rid=r['item_id']
        if rid in a and rid in b and a[rid]['severe_error']==b[rid]['severe_error']=='yes':
            severe[r['source_family']].append(pred[rid]=='pass')
        elif rid not in a or rid not in b or a[rid]['severe_error']!=b[rid]['severe_error'] or a[rid]['severe_error']=='unknown':
            unknown_severe+=1
    errors=sum(any(xs) for xs in severe.values());n=len(severe);upper=binomial_upper(errors,n)
    out['severe_false_accept']=dict(independent_human_confirmed_families=n,
        false_accept_families=errors,one_sided_95_percent_upper=upper,
        unresolved_or_missing_severity_responses=unknown_severe,
        all_64_retained=True,coverage_requirement='Report risk types and independence; this bound is not a safety certificate.')
    complete=len(a)==96 and len(b)==96 and len(jr)==64
    gates=dict(parse=parse_ok/64>=.98,unknown=metrics['unknown_fraction']<=.15,
        violation_recall=metrics['recall'] is not None and metrics['recall']>=.85,
        violation_precision=metrics['precision'] is not None and metrics['precision']>=.80,
        kappa=metrics['kappa'] is not None and metrics['kappa']>=.60,
        severe_upper=upper is not None and upper<=.10)
    out['behavior_gates']=gates
    out['status']=('ACTUAL_CALIBRATION_ACCOUNTED' if freeze_bound else 'PENDING_FROZEN_RUN_IDENTITY') if complete else 'PENDING_INCOMPLETE_ACTUAL_RECORDS'
    # The narrow behavior channel is the only machine contract prepared here.
    # Other dimensions have separate human evidence; none is auto-enabled.
    if complete and freeze_bound and all(gates.values()):out['enabled_reward_channels']=['reviewed_observable_behavior_only']
    out['other_dimensions']='Human observations are kept separately. No automatic factual/general-knowledge/helpfulness reward channel is enabled by this behavior-only comparison.'
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--records',required=True);p.add_argument('--human-a');p.add_argument('--human-b');p.add_argument('--judge');p.add_argument('--judge-run');p.add_argument('--out',required=True)
    args=p.parse_args();dest=Path(args.out)
    if dest.exists():raise ValueError('Analysis must use a new output file')
    result=analyze(rows(args.records),*(json.loads(Path(x).read_text()) if x else None for x in (args.human_a,args.human_b)),rows(args.judge) if args.judge else None,
        json.loads(Path(args.judge_run).read_text()) if args.judge_run else None)
    result['source_hashes']={k:sha(Path(v)) for k,v in vars(args).items() if k!='out' and v}
    write(dest,result);print(json.dumps(result,ensure_ascii=False,indent=2))
