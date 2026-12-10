#!/usr/bin/env python3
"""Verify the qualified subset, reuse bound reviews, and report denominators."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.statistics import wilson
from metacom_pm.need_aware.adaptive_v1_data.near_duplicates import near_links


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['a','b','new','out']:p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();release=a.new/'r2_v01';verify(release)
    fit=readl(release/'fit.private.jsonl');val=readl(release/'val.private.jsonl')
    allrows=fit+val
    fids={r['fit_id'] for r in allrows}
    if len(fids)!=len(allrows):raise ValueError('duplicate ID')
    if {r['family_id'] for r in fit}&{r['family_id'] for r in val}:raise ValueError('fit validation overlap')
    observed={digest([r['messages'],r['chosen']]) for r in fit}&{digest([r['messages'],r['chosen']]) for r in val}
    if observed:raise ValueError('exact input target crosses validation')
    split={r['family_id']:r['split'] for r in readl(a.new/'r0/split_manifest.private.jsonl')}
    newrows=[r for r in fit if r['origin']['nac_data01_admission']['kind']=='new_current_goal_silver']
    if any(split[r['family_id']]!='fit' for r in newrows):raise ValueError('new reserve leak')
    source=a.a/'data_m1ab_dev_support'
    candidates={r['candidate_id']:r for name in ['native_candidates','wildfeedback_candidates']
                for r in readl(source/(name+'.private.jsonl'))}
    reused=[]
    for r in readl(a.a/'train_m1ac/reviews.private.jsonl'):
        c=candidates[r['candidate_id']]
        if r['messages_sha256']!=digest(c['messages']) or r['response_sha256']!=digest(c['response']):
            raise ValueError('historical source review input/target binding changed')
        reused.append(dict(review_sha256=digest(r),candidate_id=r['candidate_id'],family_id=c['family_id'],
            source_id=c['source_id'],source='ESConv' if c['source_id'].startswith('esconv_') else 'WildFeedback',
            verdict=r['verdict'],messages_sha256=r['messages_sha256'],response_sha256=r['response_sha256'],
            selection=r['selection'],reviewer_kind=r['reviewer_kind'],independent_humans=0,
            evidence_refs=r['evidence_refs'],rationale=r['rationale']))
    historical={}
    for src in ['ESConv','WildFeedback']:
        rs=[r for r in reused if r['source']==src];counts=Counter(r['verdict'] for r in rs)
        historical[src]=dict(reviewed_candidates=len(rs),source_families=len({r['family_id'] for r in rs}),
            counts=dict(counts),descriptive_admission_rate=counts['qualified']/len(rs),
            selection='Inherited convenience and purposive audits; reuse without rescoring',
            whole_source_rate=None,CI=None,reason='Not a random sample of the whole source; family clustering and historical selection prevent binomial corpus extrapolation')
    deps=readl(a.a/'a_priority_20261210/fm_pairs13/positive_dependencies.private.jsonl')
    base={r['fit_id']:r for r in readl(a.b/'train_r2_core/fit.private.jsonl')+readl(a.b/'train_r2_core/val.private.jsonl')}
    blocked={d['fit_id'] for d in deps if d['action'] in ['exclude_unchanged_positive','hold_positive_pending_repair']}
    changed=True
    while changed:
        extra={fid for fid,r in base.items() if r['origin'].get('base_fit_id') in blocked}-blocked
        changed=bool(extra);blocked|=extra
    if fids&blocked:raise ValueError('unqualified positive descendant admitted')
    forbidden_pairs={(digest(base[f]['messages']),digest(base[f]['chosen'])) for f in blocked}
    if any((digest(r['messages']),digest(r['chosen'])) in forbidden_pairs for r in allrows):
        raise ValueError('unqualified positive copied under another ID')
    ledger=readl(a.b/'train_r2_core_rev17/REVISION_LEDGER.private.jsonl')
    revised={r['fit_id']:r for r in readl(a.b/'train_r2_core_rev17/fit.private.jsonl')+readl(a.b/'train_r2_core_rev17/val.private.jsonl')}
    if blocked & set(revised):raise ValueError('B revision retained excluded descendant')
    write_tasks={r['task_id'] for r in readl(a.a/'a_priority_20261210/feedback_review8/write_replacements.private.jsonl')}
    if any(r['task_id'] in write_tasks and r['origin'].get('r2_core_source')=='sem:notes_conditioned' for r in revised.values()):
        raise ValueError('B revision retained stale rendered notes')
    # This checks long visible conversation overlap in the released subset.
    # Source-level hidden tests remain unread. It does not certify all reserves.
    dedup={}
    for part,rows in [('fit',fit),('validation',val)]:
        for r in rows:
            msgs=[m for m in r['messages'] if m['role']!='system']
            key=(part,r['family_id'],digest(msgs))
            dedup.setdefault(key,dict(source_id=digest(key),messages=msgs,known_component=r['family_id'],split=part))
    near,near_receipt=near_links(list(dedup.values()))
    byid={r['source_id']:r for r in dedup.values()}
    cross=[l for l in near if byid[l['a']]['split']!=byid[l['b']]['split']]
    if cross:raise ValueError('near-duplicate visible inputs cross validation')
    plan=json.loads((a.new/'r2_v01_B_native_PLAN.json').read_text())
    if plan['fit_sha256']!=file_sha(release/'fit.private.jsonl') or plan['native']['over_cap']:
        raise ValueError('native reader plan does not bind this release')
    distribution={}
    for part,rows in [('fit',fit),('validation',val)]:
        distribution[part]=dict(rows=len(rows),families=len({r['family_id'] for r in rows}),
            task_types=dict(Counter(r['task_type'] for r in rows)),
            target_origins=dict(Counter(r['origin'].get('target_origin','not_specified') for r in rows)),
            source_variants=dict(Counter(r['origin'].get('variant_kind','not_applicable') for r in rows)),
            rows_per_family=dict(Counter(Counter(r['family_id'] for r in rows).values())))
    audit=dict(status='PASS_FOR_DECLARED_QUALIFIED_SUBSET',released_rows=len(allrows),
        fit_validation_family_overlap=0,fit_validation_input_target_overlap=0,
        negative_pair_rows=sum(r['pair_mask'] for r in fit),group_edges=0,
        source_review_bindings_verified=len(reused),historical_reviews=historical,
        old_error_dependency_closure=dict(excluded_or_held_parent_and_descendant_ids=len(blocked),
            retained_in_new_release=0,retained_in_B_rev17=0,stale_write_notes_retained=0,
            B_revision_operations=dict(Counter(r['op'] for r in ledger)),
            scope='Known reviewed error roots only; no claim all historical semantic annotations were audited'),
        near_duplicate_check=near_receipt,near_cross_validation=len(cross),
        native_reader=dict(code_head=plan['code_head'],status=plan['status'],**plan['native']),
        scheduled_token_accounting=plan['accounting'],token_scope='Native plan accounting is TWO epochs; not measured training or per-unique-row totals',
        formal_test_unseen_certified=False,qualification='AI silver and inherited native labels; actual humans zero',
        limitations=['TT/PRISM 100-family reviews cover first-request current goal only',
            'MSC50 is a structural/rights screen of root IDs, not 50 semantic family reviews',
            'No source-complete semantic equivalence or original-person isolation certificate',
            'No newly quality-audited PRISM or ThoughtTrace model responses',
            'Support norms are reviewer objectives, not observable psychological truth'])
    pilot={src:dict(random_fit_families=100,admitted_current_goal_rows=100,rate=1.0,
        wilson95_current_goal_in_sampled_frame=wilson(100,100),
        sampling_frame='Frozen fit user-family components; PRISM restricted to unguided conversations; one hash-selected root per family',
        full_conversation_qualification_rate=None,response_qualification_rate=None,
        reviewer='same Codex A authored/reviewed silver; no independent human validation') for src in ['thoughttrace','prism']}
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'quality_audit.json',audit);put(a.out/'task_distribution.json',distribution)
    put(a.out/'pilot_review.json',dict(new_source_review=pilot,historical_reused_reviews=historical))
    put(a.out/'historical_review_bindings.private.jsonl',reused,lines=True)
    put(a.out/'near_duplicate_links.private.jsonl',near,lines=True)
    with (a.out/'supply_matrix.csv').open('x',newline='') as f:
        w=csv.writer(f);w.writerow(['supervision','fit_rows','validation_rows','fit_families','basis','gap'])
        for kind in sorted({r['origin']['nac_data01_admission']['kind'] for r in allrows}):
            fr=[r for r in fit if r['origin']['nac_data01_admission']['kind']==kind]
            vr=[r for r in val if r['origin']['nac_data01_admission']['kind']==kind]
            w.writerow([kind,len(fr),len(vr),len({r['family_id'] for r in fr}),'exact-hash-bound admission',
                'does not qualify all other task fields'])
        w.writerow(['change_keep_edges',0,0,0,'none newly independently admitted','150-250 initial group target remains unmet'])
    seal(a.out,metadata=dict(status=audit['status'],release_manifest_sha256=file_sha(release/'manifest.json')))
    print(json.dumps(dict(status=audit['status'],historical_reviews=historical,native=plan['native'],dependency_closure=len(blocked))))


if __name__=='__main__':main()
