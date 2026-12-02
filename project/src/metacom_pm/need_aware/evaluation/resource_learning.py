"""Strict PR55 scoring, fixed denominators and owner/source-cluster inference.

No model execution. Formal data remain unsupported in this CPU preparation.
Sign-flip p-values assume independent clusters with symmetric paired differences.
"""
from collections import Counter, defaultdict
import itertools
import math
from statistics import NormalDist

from .short_mcq import extract_short_answer

SEED=20261202
REPLICATES=10000
PRIMARY=(('method:B','method:E'),('method:D','method:A'))
STATISTICAL_PROTOCOL='naa-resource-learning-cluster-v1'


def unique(rows,fields):
    out={}
    for row in rows:
        key=tuple(row[f] for f in fields)
        if key in out:raise ValueError('duplicate final row; attempts must be resolved by sealed runner')
        out[key]=row
    return out


def score_rows(predictions,evaluation,arms):
    ev=unique(evaluation,['task_id']);pred=unique(predictions,['task_id','arm_id'])
    if any(row['split'] not in {'diag','select'} for row in evaluation):raise ValueError('formal test remains closed')
    if len(set(arms))!=len(arms):raise ValueError('duplicate arm')
    if any((tid,) not in ev or arm not in arms for tid,arm in pred):raise ValueError('unexpected task or arm')
    scored=[]
    for (tid,),row in sorted(ev.items()):
        for arm in arms:
            p=pred.get((tid,arm),{});status=p.get('status','NOT_RUN')
            if status not in {'completed','technical_failure','NOT_RUN','budget_not_run','structural_na'}:raise ValueError('unknown status')
            if status=='completed' and not isinstance(p.get('raw_output'),str):raise ValueError('completed trace lacks raw output')
            choice=extract_short_answer(p.get('raw_output','')) if status=='completed' else ''
            executed=status in {'completed','technical_failure'}
            finish=p.get('finish_reason') if status=='completed' else None
            if finish not in {None,'eos','length','stop'}:raise ValueError('unrecognized finish reason')
            tokens=p.get('output_tokens') if status=='completed' else None
            if tokens is not None and (not isinstance(tokens,int) or tokens<0):raise ValueError('invalid output token count')
            scored.append(dict(task_id=tid,arm_id=arm,family_id=row['family_id'],owner_id=row['owner_id'],split=row['split'],
                status=status,executed=executed,parse_valid=bool(choice),predicted_choice=choice,
                finish_reason=finish,output_tokens=tokens,
                length_truncated=(finish=='length') if finish is not None else None,
                protocol_64_token_violation=(tokens>64) if tokens is not None else None,
                correct=int(bool(choice) and choice==row['gold_choice_id']) if executed else None,
                outcome=('structural_na' if status=='structural_na' else 'not_run' if not executed else 'technical_failure' if status!='completed' else
                    'format_failure' if not choice else 'correct' if choice==row['gold_choice_id'] else 'semantic_error')))
    return scored


def arm_summary(rows):
    n=len(rows);run=sum(x['executed'] for x in rows);good=sum(x['correct'] or 0 for x in rows)
    done=[x for x in rows if x['status']=='completed']
    known=[x for x in done if x.get('length_truncated') is not None]
    failure=sum(not x['parse_valid'] for x in done)
    return dict(fixed_n=n,executed_n=run,not_run_n=n-run,correct_n=good,
        structural_na_n=sum(x['status']=='structural_na' for x in rows),budget_not_run_n=sum(x['status']=='budget_not_run' for x in rows),
        accuracy_executed=good/run if run else None,
        completed_n=len(done),format_failure_n=failure,
        format_failure_rate_completed=failure/len(done) if done else None,
        length_metadata_known_n=len(known),length_metadata_missing_n=len(done)-len(known),
        length_truncated_n=sum(x['length_truncated'] for x in known),
        length_truncation_rate_known=sum(x['length_truncated'] for x in known)/len(known) if known else None,
        output_token_metadata_missing_n=sum(x.get('output_tokens') is None for x in done),
        over_64_token_n=sum(x.get('protocol_64_token_violation') is True for x in done),
        fixed_denominator_bounds=[good/n,(good+n-run)/n] if n else [None,None],outcomes=dict(Counter(x['outcome'] for x in rows)))


def paired_cluster(rows,left,right,*,replicates=REPLICATES,seed=SEED):
    import numpy as np
    by=unique(rows,['task_id','arm_id']);ids=sorted({x['task_id'] for x in rows});clusters=defaultdict(list)
    lower=upper=0;discordant=0
    for tid in ids:
        if (tid,left) not in by or (tid,right) not in by:raise ValueError('missing fixed denominator cell')
        a,b=by[tid,left],by[tid,right]
        if a['family_id']!=b['family_id']:raise ValueError('paired cluster mismatch')
        av,bv=a['correct'],b['correct']
        lower+=(av if av is not None else 0)-(bv if bv is not None else 1)
        upper+=(av if av is not None else 1)-(bv if bv is not None else 0)
        if av is not None and bv is not None:
            clusters[a['family_id']].append(av-bv);discordant+=int(av!=bv)
    n=sum(map(len,clusters.values()));g=len(clusters)
    result=dict(comparison=left+'-'+right,fixed_n=len(ids),complete_pairs=n,clusters=g,
        fixed_delta_bounds=[lower/len(ids),upper/len(ids)] if ids else [None,None],
        discordance=discordant/n if n else None,delta=None,ci95=None,p_value=None,
        p_assumption='independent owner/source clusters; symmetry of cluster paired differences under null',
        unit='whole source cluster, task-weighted mean within resampled population',
        inference_scope='complete executed pairs including technical/format failures; missing-run bounds separate')
    if not n:return result
    sums=np.array([sum(v) for _,v in sorted(clusters.items())],dtype=float)
    counts=np.array([len(v) for _,v in sorted(clusters.items())],dtype=int)
    result['delta']=float(sums.sum()/n)
    if g<2:result['inference_scope']+='; <2 clusters: no inferential CI/p';return result
    rng=np.random.default_rng(seed);values=[];extreme=0;observed=abs(sums.sum())
    for start in range(0,replicates,256):
        b=min(256,replicates-start);ix=rng.integers(0,g,size=(b,g))
        values.extend((sums[ix].sum(axis=1)/counts[ix].sum(axis=1)).tolist())
    result['ci95']=np.quantile(values,[.025,.975]).tolist()
    if g<=16:
        extreme=sum(abs(float(np.dot(sums,sign)))>=observed-1e-12 for sign in itertools.product([-1,1],repeat=g))
        result['p_value']=extreme/(2**g);result['p_method']='exact cluster sign-flip'
    else:
        rng=np.random.default_rng(seed+1)
        for start in range(0,replicates,256):
            b=min(256,replicates-start);sign=rng.choice([-1,1],size=(b,g))
            extreme+=int((np.abs(sign@sums)>=observed-1e-12).sum())
        result['p_value']=(extreme+1)/(replicates+1);result['p_method']='Monte Carlo cluster sign-flip; plus-one correction'
    result['bootstrap_replicates']=replicates;result['seed']=seed
    return result


def holm(pvalues):
    # Missing primary comparisons stay in the planned family of two (p=1 internally).
    order=sorted(range(len(pvalues)),key=lambda i:pvalues[i] if pvalues[i] is not None else 1)
    adjusted=[None]*len(pvalues);running=0
    for rank,i in enumerate(order):
        p=pvalues[i]
        running=max(running,min(1,(len(pvalues)-rank)*(p if p is not None else 1)))
        if p is not None:adjusted[i]=running
    return adjusted


def summarize(scored,arms,comparisons=PRIMARY):
    # Never pool diagnosis and selection populations without a named separate analysis.
    result=dict(protocol=STATISTICAL_PROTOCOL,formal=False,partitions={})
    for split in sorted({r['split'] for r in scored}):
        rows=[r for r in scored if r['split']==split]
        c=[paired_cluster(rows,a,b) for a,b in comparisons if a in arms and b in arms]
        if tuple(comparisons)==PRIMARY:
            p={x['comparison']:x['p_value'] for x in c};adj=holm([p.get(a+'-'+b) for a,b in PRIMARY])
            for x in c:x['p_holm']=dict(zip([a+'-'+b for a,b in PRIMARY],adj))[x['comparison']]
        result['partitions'][split]=dict(arms={a:arm_summary([r for r in rows if r['arm_id']==a]) for a in arms},comparisons=c)
        if split=='diag' and {'diag:C','diag:Cn'}<=set(arms):
            result['partitions'][split]['primary_diagnostic']=paired_cluster(rows,'diag:Cn','diag:C')
        if split=='select':
            result['partitions'][split]['reader_protocol_64']={g:
                dict(arm_id=a,status='AVAILABLE' if a in arms else 'NOT_RUN',
                    metrics=arm_summary([r for r in rows if r['arm_id']==a]) if a in arms else None)
                for g,a in [('G0','method:A'),('G1','method:E'),('G2','method:B')]}
    return result


def power_scenarios(evaluation):
    """Actual cluster sizes; no invented measured discordance/ICC before outputs."""
    unique(evaluation,['task_id'])
    if any(r['split'] not in {'diag','select'} for r in evaluation):raise ValueError('formal test remains closed')
    out={}
    for split in sorted({r['split'] for r in evaluation}):
        sizes=list(Counter(r['family_id'] for r in evaluation if r['split']==split).values());n=sum(sizes)
        weighted=sum(m*m for m in sizes)/n
        scenarios=[]
        for q in (.1,.2,.3):
            for delta in (.03,.05):
                independent=(NormalDist().inv_cdf(1-.025/2)+NormalDist().inv_cdf(.8))**2*q/delta**2
                for icc in (0,.05,.1):
                    deff=1+(weighted-1)*icc
                    scenarios.append(dict(assumed_discordance=q,delta=delta,assumed_icc=icc,
                        design_effect=deff,effective_n=n/deff,required_n_approx=math.ceil(independent*deff)))
        out[split]=dict(tasks=n,clusters=len(sizes),cluster_sizes=sizes,measured_discordance=None,measured_icc=None,
            status='SCENARIO_ONLY_NO_MODEL_OUTCOMES',alpha_conservative_holm=.025,power=.8,scenarios=scenarios)
    return out
