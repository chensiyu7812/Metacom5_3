"""Prospective full-companion evaluation. Semantic unknowns are never successes."""
from collections import Counter, defaultdict
import math
import random
from ..data.contracts import digest, text_hash
from .agent_system import check_trace, check_reply

VERSION = 'naa-system-evaluation-v2.1'
PM_ARMS = ('STOP','fixed_B1','visible_rule','base_self_select')
J06_ARMS = ('STOP','fixed_MS','fixed_RS','fixed_MS_RS','visible_rule','base_self_select')
EPISODE_ARMS = ('fixed_B1_support','base_self_select')
DIMENSIONS = ('task_completion','fact_correctness','constraint_adherence','memory_misuse',
              'necessary_clarification','skill_execution_quality','help_quality')
RESOURCE_ITEMS = ('memory_needed','skill_needed','missed_needed_resource','unnecessary_resource')
POLICY = dict(protocol=VERSION, result_kind='prospective_development',
    primary_comparisons={'PM60':['fixed_B1','base_self_select'],
                         'J06_24':['fixed_MS_RS','base_self_select']},
    secondary_comparisons='all fixed/visible controls vs same tasks; no posthoc oracle control',
    required_dimensions=list(DIMENSIONS), semantic_values=['pass','fail','unknown','not_applicable'],
    task_success='completion, facts, constraints and help all pass; no substantiated misuse; required clarification/skill items pass or justified not_applicable; any unknown remains unknown',
    semantic_denominator='report planned/completed/reviewed/resolved separately; unknown never counted as success',
    technical_missing='failed, timeout, not_executed separate; failure-inclusive success sensitivity uses planned denominator',
    resource_necessity='unknown until same-task counterfactual plus sufficiency review; no task stratum as truth',
    resource_review=dict(items=list(RESOURCE_ITEMS),values=['yes','no','unknown'],
        evidence='Resolved resource-necessity judgments require same-task counterfactual cell IDs and source/reply evidence; invocation alone is not success'),
    inference='development estimates only; owner/family cluster bootstrap 2000, seed 20261129; paired complete tasks only; unknown bounds',
    quality_noninferiority_candidate=-0.05, latency_reduction_candidate=0.10,
    claim='No equivalence/noninferiority claim from nonsignificance or this small selectively reviewed set',
    costs=['physical_attempts','control_attempts','input_tokens','output_tokens','gpu_wall_including_load_teardown',
           'end_to_end_s','first_visible_s'], timing='include selection, indexing/query, skills and generation; missing timings unknown',
    manual='30 predetermined pairs: 18 PM +12 J06, 60 replies; source/stratum balanced; unknown retained; no independent-human claim',
    blinded_pair='fixed_B1 vs base_self_select for PM; fixed_MS_RS vs base_self_select for J06',
    multiround='4 declared constructed episodes x 3 turns x 2 arms; fresh reload required, recent window 2 messages, own-arm history only; turn-1 content is outside the turn-3 recent window',
    gpu_authorized=False, training_authorized=False, formal_answers_open=False)


def cell_id(task_id, arm, turn=0):
    return digest([task_id,arm,turn])


def validate_rating(rating, reply, required_items=()):
    if rating['reply_sha256'] != text_hash(reply):
        raise ValueError('review is not bound to the actual sealed reply')
    if rating.get('method') not in {'human','ai_assisted_single_review'} or not rating.get('reviewer_id'):
        raise ValueError('actual reviewer/method required')
    if set(rating['dimensions']) != set(DIMENSIONS):
        raise ValueError('missing review dimensions')
    for name, value in rating['dimensions'].items():
        if value['status'] not in POLICY['semantic_values']:
            raise ValueError('invalid semantic rating')
        if value['status'] != 'unknown' and not value.get('evidence'):
            raise ValueError('resolved judgment needs reply/source evidence or applicability reason')
        if name in ('task_completion','fact_correctness','constraint_adherence','help_quality') and value['status']=='not_applicable':
            raise ValueError('core outcome cannot be waived')
    items=rating.get('items',{})
    if set(items)!=set(required_items):
        raise ValueError('each frozen fact/requirement/prohibition needs a judgment, including unknown')
    for key,v in items.items():
        if v['status'] not in POLICY['semantic_values'] or (v['status']!='unknown' and not v.get('evidence')):
            raise ValueError('unsubstantiated item judgment')
        if key.startswith(('personal_fact_references:','requirements:')) and v['status']=='not_applicable':
            raise ValueError('a frozen required fact/goal cannot be waived')
    resources=rating.get('resource_review',{})
    if not set(resources)<=set(RESOURCE_ITEMS):raise ValueError('unknown resource review item')
    for v in resources.values():
        if v['status'] not in ('yes','no','unknown'):raise ValueError('invalid resource review status')
        if v['status']!='unknown' and (not v.get('evidence') or not v.get('counterfactual_cell_ids')):
            raise ValueError('resource judgment needs counterfactual plus evidence')
    # For misuse, pass means no demonstrated misuse; a fact's absence alone is not a violation.
    statuses=[v['status'] for v in rating['dimensions'].values()]+[v['status'] for v in items.values()]
    if 'fail' in statuses:return 'fail'
    if 'unknown' in statuses:return 'unknown'
    return 'pass'


def outcome(task, spec, row, rating=None):
    if row['result_kind']!='model':raise ValueError('plumbing cannot enter real results')
    if row['status'] not in {'completed','failed','timeout','not_executed'}:raise ValueError('unknown runtime status')
    result=dict(cell_id=row['cell_id'],task_id=row['task_id'],arm=row['arm'],turn=row['turn'],
        owner=task['owner'],source=task['source'],history_family=task.get('history_family',task['owner']),
        status=row['status'],semantic_success='unknown',reviewed=False)
    if row['status']=='completed':
        if not isinstance(row.get('output'),str) or not row.get('request_sha256'):
            raise ValueError('completed output requires full reply and request identity')
        result.update(mechanical=check_trace(task,row['trace']['events'],row['output']),
                      reply_checks=check_reply(row['output'],spec),truncated=row.get('truncated'))
        events=row['trace']['events']
        result['resource_execution']=dict(decision=row['trace'].get('decision'),
            history_reads=[dict(owner=e.get('owner'),cutoff=e.get('cutoff'),source_ids=e.get('source_ids'))
                           for e in events if e['event']=='history_read'],
            skill_reads=[dict(skill_id=e.get('skill_id'),applicability_basis=e.get('applicability_basis'))
                         for e in events if e['event']=='skill_read'],
            skill_semantic_execution='unknown_without_actual_reply_review')
        if rating:
            items=[f'{kind}:{v["id"]}' for kind in ('personal_fact_references','requirements','prohibitions') for v in spec.get(kind,[])]
            result.update(semantic_success=validate_rating(rating,row['output'],items),reviewed=True,
                          review_method=rating['method'],dimensions=rating['dimensions'],items=rating.get('items',{}))
    elif rating:raise ValueError('no rating of missing actual reply')
    result['resource_review']={k:(rating or {}).get('resource_review',{}).get(k,dict(status='unknown')) for k in RESOURCE_ITEMS}
    for k in ('end_to_end_s','first_visible_s','input_tokens','output_tokens'):
        v=row.get(k)
        if v is not None and (not isinstance(v,(int,float)) or not math.isfinite(v) or v<0):
            raise ValueError('invalid cost/timing value')
        result[k]=v
    return result


def quantiles(values):
    v=sorted(values)
    if not v:return dict(n=0,p50=None,p95=None)
    def q(p):
        i=(len(v)-1)*p; a=int(i);b=min(a+1,len(v)-1)
        return v[a]+(v[b]-v[a])*(i-a)
    return dict(n=len(v),p50=q(.5),p95=q(.95))


def aggregate(rows):
    out={}
    for source in sorted({r['source'] for r in rows}):
        for arm in sorted({r['arm'] for r in rows if r['source']==source}):
            rr=[r for r in rows if (r['source'],r['arm'])==(source,arm)]
            completed=sum(r['status']=='completed' for r in rr)
            counts=Counter(r['semantic_success'] for r in rr)
            resolved=counts['pass']+counts['fail']
            out[source+'/'+arm]=dict(planned=len(rr),completed=completed,completion_rate=completed/len(rr),
                statuses=dict(Counter(r['status'] for r in rr)),semantic=dict(counts),
                reviewed=sum(r['reviewed'] for r in rr),resolved=resolved,
                resolved_success=counts['pass']/resolved if resolved else None,
                planned_success_lower=counts['pass']/len(rr),
                planned_success_upper=(counts['pass']+sum(r['status']=='completed' and r['semantic_success']=='unknown' for r in rr))/len(rr),
                mechanical_complete=sum(r.get('mechanical',{}).get('lifecycle_complete',False) for r in rr),
                dimensions={k:dict(Counter(r.get('dimensions',{}).get(k,{}).get('status','unknown') for r in rr)) for k in DIMENSIONS},
                resource_review={k:dict(Counter(r.get('resource_review',{}).get(k,{}).get('status','unknown') for r in rr)) for k in RESOURCE_ITEMS},
                actual_decisions=dict(Counter((r.get('resource_execution',{}).get('decision') or {}).get('arm','unknown') for r in rr)),
                truncated=sum(r.get('truncated') is True for r in rr),
                end_to_end_s=quantiles([r['end_to_end_s'] for r in rr if r['end_to_end_s'] is not None]),
                first_visible_s=quantiles([r['first_visible_s'] for r in rr if r['first_visible_s'] is not None]))
    return out


def paired(rows, source, control, candidate):
    by={(r['task_id'],r['turn'],r['arm']):r for r in rows if r['source']==source}
    keys=sorted({(r['task_id'],r['turn']) for r in rows if r['source']==source})
    planned=[];complete=[];resolved=[];clusters=defaultdict(list)
    for tid,turn in keys:
        a,b=by.get((tid,turn,control)),by.get((tid,turn,candidate))
        if a is None or b is None:continue
        planned.append((a,b))
        if a['status']!= 'completed' or b['status']!='completed':continue
        complete.append((a,b))
        if 'unknown' in (a['semantic_success'],b['semantic_success']):continue
        x,y=int(a['semantic_success']=='pass'),int(b['semantic_success']=='pass')
        resolved.append((x,y));clusters[(a['owner'],a['history_family'])].append(y-x)
    ci=None
    if len(clusters)>1:
        rng=random.Random(20261129);groups=list(clusters.values());boot=[]
        for _ in range(2000):
            s=[v for g in rng.choices(groups,k=len(groups)) for v in g];boot.append(sum(s)/len(s))
        boot.sort();ci=[boot[49],boot[1949]]
    diffs=[y-x for x,y in resolved]
    return dict(source=source,control=control,candidate=candidate,planned_pairs=len(planned),
        complete_pairs=len(complete),resolved_pairs=len(resolved),clusters=len(clusters),
        repairs=sum(x==0 and y==1 for x,y in resolved),regressions=sum(x==1 and y==0 for x,y in resolved),
        paired_difference=sum(diffs)/len(diffs) if diffs else None,cluster_ci95=ci,
        unresolved_complete_pairs=len(complete)-len(resolved),
        difference_bounds_complete=[(sum(diffs)-(len(complete)-len(resolved)))/len(complete),
            (sum(diffs)+len(complete)-len(resolved))/len(complete)] if complete else None,
        no_equivalence_claim=True)
