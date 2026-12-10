#!/usr/bin/env python3
"""Compose an admission allowlist; never promote the whole R2 candidate pool.

Uses existing A source-only norms, M1ac admissions, exact-parent A revisions,
and the new source-bound request pilot. Existing B validation families stay out
of fit. Old packages are immutable. No semantic label is invented here.
"""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal, verify
from metacom_pm.need_aware.adaptive_v1_data.contracts import reader_rows, resolve
from metacom_pm.need_aware.adaptive_v1_data.norms import validate_norm

SYSTEM = ('Prepare a bounded support plan from the visible conversation. Return JSON with '
          'reported_context, support_objectives, response_constraints, preferences, unknowns, '
          'and acceptable_action_sets. Context is user-reported, not independently verified. '
          'Objectives and constraints are reviewer-endorsed support options, not hidden user '
          'needs or literal user quotations. Each action set is an alternative, not a list '
          'of mandatory actions. Do not answer the user or write these plans into memory.')
FIELDS = dict(reported_context='necessary_facts', support_objectives='required_goals',
              response_constraints='hard_constraints', preferences='soft_preferences',
              unknowns='meaningful_unknowns', acceptable_action_sets='allowed_behavior_sets')


def check_seal(root):
    data = json.loads((root/'SEAL.json').read_text())
    for name, entry in data.get('files', data).items():
        expected = entry['sha256'] if isinstance(entry, dict) else entry
        if file_sha(root/name) != expected:
            raise ValueError('seal mismatch: '+name)


def visible_messages(task, family, root):
    records = resolve(task, family, root)
    history = [dict(role=r.speaker, content=r.original_text) for r in records]
    current = task['current_messages']
    # The runtime repeats a short history suffix for the current context.
    overlap = max((k for k in range(min(len(history), len(current)-1)+1)
                   if not k or history[-k:] == current[:k]), default=0)
    return history + current[overlap:]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['a','b','requests','out']:
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(); old=a.a/'for_b_train_m1ac'; source=a.a/'data_m1ab_dev_support'
    priority=a.a/'a_priority_20261210'; revised=a.b/'train_r2_core_rev17'
    for root in [old, source, a.requests]: verify(root)
    for root in [priority/'supervision_integration17', priority/'fm_pairs13', priority/'feedback_review8', revised]: check_seal(root)
    b_rows={}; partition={}; source_groups={}
    for split,name in [('fit','fit'),('validation','val')]:
        for r in readl(revised/(name+'.private.jsonl')):
            if r['family_id'] in partition and partition[r['family_id']]!=split:
                raise ValueError('B family crosses split')
            partition[r['family_id']]=split; b_rows[r['fit_id']]=r
            source_groups[r['family_id']]=r['origin'].get('source_group',r['family_id'])
    forbidden=set((revised/'forbidden_families.private.txt').read_text().splitlines())
    affected={r['family_id'] for r in readl(priority/'fm_pairs13/reviews.private.jsonl')}
    affected|={r['family_id'] for r in readl(priority/'feedback_review8/reviews.private.jsonl')}
    reviews={digest(r):r for r in readl(a.a/'train_m1ac/reviews.private.jsonl')}
    selected=[]; ledger=[]

    def add(row, kind, parent_path, parent_row):
        r=deepcopy(row); family=r['family_id']
        if family in forbidden or r['origin'].get('owner_id') in forbidden:
            raise ValueError('protected family')
        split=partition.get(family,'fit')
        r['origin'].setdefault('owner_id',family)
        r['origin']['nac_data01_admission']=dict(kind=kind,parent_file_sha256=file_sha(parent_path),
            parent_row_sha256=digest(parent_row),human_reviewers=0)
        selected.append((split,r))
        ledger.append(dict(fit_id=r['fit_id'],family_id=family,task_id=r['task_id'],
            decision='admitted',split=split,kind=kind,input_sha256=digest(r['messages']),
            target_sha256=digest(r['chosen']),parent_row_sha256=digest(parent_row),
            reviewer_kind='AI_or_native_label',independent_humans=0))

    for r in readl(old/'fit.private.jsonl'):
        if r['fit_id'] not in b_rows: raise ValueError('old admission absent from B revised view')
        br=b_rows[r['fit_id']]
        if any(r[k]!=br[k] for k in ['messages','chosen','rejected','family_id','pair_mask']):
            raise ValueError('legacy admission changed')
        if r['task_type']=='response':
            review=reviews[r['quality_review_id']]
            if (review['verdict']!='qualified' or review['messages_sha256']!=digest(r['messages'])
                    or review['response_sha256']!=digest(r['chosen'])):
                raise ValueError('response review binding failed')
        elif not r['quality_review_id'].startswith('native-label-integrity:'):
            raise ValueError('unsupported legacy task')
        add(r,'inherited_'+r['task_type'],old/'fit.private.jsonl',r)

    for r in readl(priority/'supervision_integration17/fit.private.jsonl'):
        br=b_rows.get(r['fit_id'])
        if not br or any(r[k]!=br[k] for k in ['messages','chosen','rejected','family_id','pair_mask']):
            raise ValueError('A revision absent/different in B accepted view')
        add(r,'A_exact_reviewed_revision',priority/'supervision_integration17/fit.private.jsonl',r)

    tasks={r['task_id']:r for r in readl(source/'runtime.private.jsonl')}
    index={r['task_id']:r for r in readl(source/'task_index.host.private.jsonl')}
    norm_decisions=[]
    for norm in readl(source/'norm.private.jsonl'):
        if index[norm['task_id']]['split']!='fit': continue
        reason=('norm_not_verified' if norm['status']!='verified' else
                'affected_family_quarantine' if norm['family_id'] in affected else None)
        if reason:
            norm_decisions.append(dict(task_id=norm['task_id'],family_id=norm['family_id'],decision=reason))
            continue
        task=tasks[norm['task_id']];validate_norm(norm,task,norm['family_id'])
        messages=[dict(role='system',content=SYSTEM)]+visible_messages(task,norm['family_id'],source)
        target=json.dumps({k:norm[v] for k,v in FIELDS.items()},ensure_ascii=False,sort_keys=True)
        row=dict(fit_id='nac-plan-'+digest([task['task_id'],target])[:24],task_id=task['task_id'],
            family_id=norm['family_id'],split='fit',task_type='semantic',messages=messages,
            chosen=target,rejected=[],pair_mask=False,group_id=norm['family_id'],
            quality_review_id='inherited-source-norm:'+digest(norm),reference_evidence_ids=norm['evidence_refs'],
            train_only_authorization='User NAC-Data build 2026-12-11; source-only reviewed fit norm reuse',
            origin=dict(owner_id=task['owner_id'],target_origin='AI_source_only_reviewed_support_plan',
                annotation_kind=norm['annotation_kind'],reviewer_ids=norm['reviewer_ids'],
                source_runtime_sha256=digest(task),source_norm_sha256=digest(norm),
                source_provenance=norm['provenance'],variant_kind=norm['variant_kind'],
                origin_type=norm['origin_type'],input_sha256=digest(messages),
                no_hidden_user_need_assertion=True,no_memory_write_supervision=True,
                no_independent_response_quality_implied=True))
        add(row,'reviewed_source_support_plan',source/'norm.private.jsonl',norm)
        norm_decisions.append(dict(task_id=norm['task_id'],family_id=norm['family_id'],
            decision='admitted',fit_id=row['fit_id'],variant_kind=norm['variant_kind'],
            split=partition.get(norm['family_id'],'fit'),norm_sha256=digest(norm)))

    for r in readl(a.requests/'fit.private.jsonl'):
        if r['family_id'] in partition: raise ValueError('new family collides with legacy ID')
        add(r,'new_current_goal_silver',a.requests/'fit.private.jsonl',r)
    ids=[r['fit_id'] for _,r in selected]
    if len(ids)!=len(set(ids)): raise ValueError('duplicate admitted fit ID')
    fit=[r for s,r in selected if s=='fit'];val=[r for s,r in selected if s=='validation']
    fam_fit={r['family_id'] for r in fit};fam_val={r['family_id'] for r in val}
    if fam_fit&fam_val:raise ValueError('validation leak')
    if {source_groups.get(f,f) for f in fam_fit}&{source_groups.get(f,f) for f in fam_val}:
        raise ValueError('source component crosses split')
    allocation=[dict(family_id=f,split=s,source_group=source_groups.get(f,f),
                     reason='inherited B split; new families use frozen Data-R0 fit')
                for s,fs in [('fit',fam_fit),('validation',fam_val)] for f in sorted(fs)]
    native=reader_rows(fit,allocation)
    # Validate schema of held validation rows without releasing them as fit.
    native_val=reader_rows(val,[dict(family_id=f,split='fit') for f in fam_val])
    for row in native_val: row['split']='validation'
    a.out.mkdir(parents=True,exist_ok=False)
    for name,rows in [('fit',fit),('val',val),('reader_fit',native),('reader_val',native_val),
                      ('family_split',allocation),('admission_ledger',ledger),('norm_reuse_review',norm_decisions)]:
        put(a.out/(name+'.private.jsonl'),rows,lines=True)
    put(a.out/'groups.private.jsonl',[],lines=True)
    summary=dict(version='NAC-Data-v0.1',stage='Data-R2',status='A_QUALIFIED_SUBSET_SEALED_B_ACCEPTANCE_PENDING',
        rows={'fit':len(fit),'validation':len(val)},families={'fit':len(fam_fit),'validation':len(fam_val)},
        task_types={s:dict(Counter(r['task_type'] for z,r in selected if z==s)) for s in ['fit','validation']},
        admission_types={s:dict(Counter(r['origin']['nac_data01_admission']['kind'] for z,r in selected if z==s)) for s in ['fit','validation']},
        norm_decisions=dict(Counter(r['decision'] for r in norm_decisions)),
        pairs=sum(r['pair_mask'] for r in fit),edges=0,human_reviewers=0,model_calls=0,
        raw_data_public=False,source_model_reply_quality_not_automatic=True,
        native_memory_labels='Inherited label-integrity checked; synthetic, not natural response gold',
        new_plan_scope='Source-reviewed support plans; not independently reannotated psychological truth',
        whole_R2_Core_admitted=False,actual_training='NOT_RUN',
        parents={str(p):file_sha(p) for p in [old/'manifest.json',source/'manifest.json',
            a.requests/'manifest.json',revised/'SEAL.json',priority/'supervision_integration17/SEAL.json']})
    put(a.out/'receipt.json',summary)
    seal(a.out,metadata=summary,audiences={k:'B_training' for k in ['fit.private.jsonl','reader_fit.private.jsonl','groups.private.jsonl']})
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':main()
