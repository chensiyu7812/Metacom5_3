#!/usr/bin/env python3
"""Build one private, allowlisted task view, with source/parent/field audit.

All v0.2 objectives are recompiled; obsolete v0.2 IDs cannot survive in this
view. R2 contributes only objects independently allowlisted by A v0.1; its
remaining objects are inventoried, not silently included. No training occurs.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,verify,seal,file_sha,digest
from metacom_pm.need_aware.adaptive_v1_data.contracts import reader_rows
from metacom_pm.need_aware.adaptive_v1_data.integration_learning import (
    compile_fields,canonicalize,capability_summary,capability,source_name,VERSION)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--naa',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--additional-cases',type=Path);ap.add_argument('--scan',type=Path,required=True)
    ap.add_argument('--native-feedback-rows',type=Path)
    ap.add_argument('--native-feedback-masks',type=Path)
    ap.add_argument('--history',type=Path)
    a=ap.parse_args();n=a.naa/'20261211';A=a.naa/'20261207/nac_a_v1';B=a.naa/'20261207/nac_v1/b'
    v01=n/'nac_data_a/r2_v01';v02=n/'nac_v12_a/v02_r2'
    for p in [v01,v02,n/'nac_v12_a/for_b_v02_r2',n/'nac_mechanism_a/pilot3']:verify(p)
    source_index=readl(A/'data_m1ab_dev_support/source_index.private.jsonl')
    family_sources=defaultdict(set);sid_source={}
    for s in source_index:
        family_sources[s['family_id']].add(s['dataset']);sid_source[s['source_id']]=s['dataset']
    for s in readl(n/'nac_data_a/r0/source_index.private.jsonl'):sid_source[s['source_id']]=s['dataset']
    forbidden=set((B/'train_r2_core_rev17/forbidden_families.private.txt').read_text().splitlines())
    forbidden|={r['family_id'] for r in readl(v01/'family_split.private.jsonl') if r['split']!='fit'}
    forbidden|={r['family_id'] for r in readl(v02/'family_split.jsonl') if r['split']!='fit'}
    # A recovered original_idx link can only make admission stricter.
    old_links={r['preference_row_index']:r for r in readl(A/'recovered_sources_m1b_v3/wildfeedback_preference_links.private.jsonl')}
    src_by_idx={r['original_locator']['json_array_index']:r for r in source_index if r['dataset']=='WildFeedback'}
    originals=readl(A/'recovered_sources_m1b_v3/wildfeedback_original_source_index.private.jsonl')
    exposed={r['original_idx'] for r in originals if r['exposure'] in {'previously_exposed_development','prior_screening_contact'}}
    repaired=[];by_original=defaultdict(set)
    for l in readl(a.scan/'wildfeedback_links.private.jsonl'):
        sr=src_by_idx[l['preference_row_index']]
        for oid in l['original_idx']:by_original[oid].add(sr['family_id'])
        old=set(old_links[l['preference_row_index']]['matched_original_idx']);new=set(l['original_idx'])
        if new-old:
            repaired.append(dict(preference_row_index=l['preference_row_index'],family_id=sr['family_id'],
                new_original_ids=sorted(new-old),previously_unresolved=not old,
                prior_exposure_hit=bool(new&exposed)))
            if new&exposed:forbidden.add(sr['family_id'])
    # Transitive conservative closure for every recovered key, including collisions.
    changed=True
    while changed:
        prior=len(forbidden)
        for families in by_original.values():
            if families&forbidden:forbidden|=families
        changed=len(forbidden)!=prior
    legacy=readl(v01/'fit.private.jsonl');cases=readl(v02/'cases.private.jsonl')
    new_cases=readl(a.additional_cases) if a.additional_cases else []
    known_families={r['family_id'] for r in legacy}|{r['family_id'] for r in cases if r['split']=='fit'}
    allowed_new={r['family_id'] for r in readl(n/'nac_data_a/r0/split_manifest.private.jsonl') if r['split']=='fit'}
    allowed_new|={r['family_id'] for r in readl(A/'data_m1ab_dev_support/family_split.jsonl') if r['split']=='fit'}
    for c in new_cases:
        if c['family_id'] not in known_families|allowed_new:raise ValueError('new case lacks authoritative fit allocation')
    fields=[];rebuilt=[]
    for c in cases+new_cases:
        if c['split']=='fit':
            rr,ss=compile_fields(c);rebuilt+=rr;fields+=ss
    if a.native_feedback_rows:
        native_feedback=readl(a.native_feedback_rows)
        for r in native_feedback:
            if r['family_id'] not in allowed_new or r['split']!='fit':raise ValueError('native feedback not allocated fit')
        rebuilt+=native_feedback
    historical=readl(a.history/'fit.private.jsonl') if a.history else []
    if a.history:verify(a.history);fields+=readl(a.history/'field_masks.private.jsonl')
    if a.native_feedback_masks:fields+=readl(a.native_feedback_masks)
    retired={r['fit_id'] for r in readl(v02/'fit.private.jsonl')}
    ledger_old=readl(B/'train_r2_core_rev17/REVISION_LEDGER.private.jsonl')
    retired|={r['fit_id'] for r in ledger_old if r['op'] in {'replace','exclude','hold','derived'}}
    for r in legacy+rebuilt+historical:
        o=r['origin'];src=o.get('source_dataset') or o.get('source',{}).get('dataset') or o.get('dataset') or sid_source.get(o.get('source_id'))
        if not src:
            ss=family_sources.get(r['family_id'],set())
            if len(ss)==1:src=next(iter(ss))
        if not src:
            ss={sid_source.get(p.get('source_id')) for p in o.get('source_provenance',[])}-{None}
            if len(ss)==1:src=next(iter(ss))
        o['source_dataset']=src or 'legacy_source_link_required'
        o['capabilities']=capability(r)
    reviewed_replacements={r['fit_id'] for r in legacy if r['origin'].get('nac_data01_admission',{}).get('kind')=='A_exact_reviewed_revision'}
    rows,ledger=canonicalize(legacy+rebuilt+historical,forbidden,retired,reviewed_replacements)
    ids={r['fit_id'] for r in rows};fields=[s for s in fields if s['fit_id'] in ids]
    # Every retained objective has a physical loss-field record. Inherited native
    # full targets retain their narrow original task scope, not inferred labels.
    masked={s['fit_id'] for s in fields}
    for r in rows:
        if r['fit_id'] in masked:continue
        try:
            target=json.loads(r['chosen']);keys=list(target) if isinstance(target,dict) else ['complete_native_target']
        except (ValueError,TypeError):keys=['complete_native_target']
        fields.append(dict(fit_id=r['fit_id'],task=r['origin'].get('task',r['task_type']),
            fields={k:dict(status='annotated',loss=True) for k in keys},supervised_fields=keys,
            scope='inherited complete target under original task; no unprovided annotation implied',
            input_sha256=digest(r['messages']),target_sha256=digest(r['chosen'])))
    assert {s['fit_id'] for s in fields}==ids
    allocation=[dict(family_id=f,split='fit') for f in sorted({r['family_id'] for r in rows})]
    native=reader_rows(rows,allocation)
    old_v02=readl(v02/'fit.private.jsonl')
    task_map={'X1_state':('state.','state_attribution.'),'X1_relation':('revision.',),'X1_feedback':('feedback.',),'X2_applicability':('plan.acceptability',),'X2_dependency':('plan.dependency',)}
    replacement_ledger=[dict(old_fit_id=r['fit_id'],old_input_sha256=digest(r['messages']),
        old_target_sha256=digest(r['chosen']),case_id=r['task_id'],op='replace_objectives',
        replacement_fit_ids=[x['fit_id'] for x in rebuilt if x['task_id']==r['task_id'] and x['origin'].get('task','').startswith(task_map[r['origin']['task']])],
        retained_replacement_fit_ids=[x['fit_id'] for x in rebuilt if x['fit_id'] in ids and x['task_id']==r['task_id'] and x['origin'].get('task','').startswith(task_map[r['origin']['task']])],
        reason='field-specific requests; host-owned IDs removed; new version, no overwrite') for r in old_v02]
    r2=readl(B/'train_r2_core_rev17/fit.private.jsonl')
    admitted_parent_ids={r['fit_id'] for r in legacy}
    audit=dict(r2_candidates=len(r2),r2_present_in_prior_A_allowlist=sum(r['fit_id'] in admitted_parent_ids for r in r2),
        r2_not_promoted=sum(r['fit_id'] not in admitted_parent_ids for r in r2),
        r2_revision_operations=dict(Counter(r['op'] for r in ledger_old)),
        retired_ids_present=len(ids&retired),exact_reviewed_replacements_retained=len(ids&reviewed_replacements),legacy_operations=dict(Counter(r['op'] for r in ledger)),
        v02_old_targets_replaced=len(old_v02),recompiled_v02_objectives=sum(r['task_id'] in {c['case_id'] for c in cases} for r in rebuilt),
        new_review_and_native_objectives=sum(r['task_id'] not in {c['case_id'] for c in cases} for r in rebuilt),
        historical_qualified_objects=len(historical),
        plan_edges_retained_as_sidecar=6,plan_edges_entered_reply_ranking=0,
        newly_recovered_WF_links=len(repaired),new_WF_exposed_links=sum(r['prior_exposure_hit'] for r in repaired))
    a.out.mkdir(parents=True,exist_ok=False)
    for name,data in [('fit',rows),('reader_fit',native),('family_split',allocation),('field_masks',fields),
                      ('lineage',ledger),('objective_replacements',replacement_ledger),('wf_link_repairs',repaired)]:
        put(a.out/(name+'.private.jsonl'),data,lines=True)
    put(a.out/'groups.private.jsonl',[],lines=True)
    put(a.out/'plan_edges.private.jsonl',readl(n/'nac_v12_a/for_b_v02_r2/plan_edges.private.jsonl'),lines=True)
    summary=dict(protocol=VERSION,rows=len(rows),families=len(allocation),
        capabilities=capability_summary(rows),sources=dict(Counter(source_name(r) for r in rows)),
        task_counts=dict(Counter(r['origin'].get('task',r['task_type']) for r in rows)),
        field_status_counts=dict(Counter(v['status'] for s in fields for v in s['fields'].values())),
        supervision_units='rows and families are nonadditive across capabilities',
        ordinary_protect_scope='128 narrow native text-operation tasks plus one prior qualified protect; broad protection remains unmeasured',independent_humans=0,model_calls=0,
        status='A_QUALIFIED_AUXILIARY_VIEW_B_SEMANTIC_AND_ROLE_ACCEPTANCE_PENDING',
        training_authorized=False,online_alignment_not_inferred_from_tokenizer=True,audit=audit)
    summary['field_mask_rows']=len(fields)
    summary['long_context_qualified_not_in_main_fit']=96 if a.history else 0
    put(a.out/'SUMMARY.json',summary)
    put(a.out/'PARENTS.private.json',{str(p/'manifest.json'):file_sha(p/'manifest.json') for p in [v01,v02]})
    seal(a.out,metadata=summary,audiences={str(p.relative_to(a.out)):'B_training' for p in a.out.iterdir() if p.is_file()})
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
