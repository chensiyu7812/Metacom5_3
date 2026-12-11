"""Case-level source objects and admission, never a runtime prompt builder.

The messages member is only B's existing JSON transport envelope. These rows
must be consumed by B compile_role_tasks, never trained as language-model input.
"""
from copy import deepcopy
from collections import Counter
import json
from .artifacts import digest, readl, put, seal, file_sha, verify

SCOPE = 'this conversation and current task; not persistent identity'


def reviewed_cases(pool, reviews):
    by_id = {x['review_id']: x for x in pool}
    assert len(by_id) == len(pool)
    out = []
    for review in reviews:
        r = by_id[review['review_id']]
        evidence = [dict(evidence_id=f'E{i}', role=m['role'], text=m['content'],
                         order=i, order_basis='visible_native_prefix',
                         source_id=f"{r['source_id']}:{i}") for i, m in enumerate(r['messages'])]
        out.append(dict(schema='nac-case-source-v1', case_id=review['review_id'],
            family_id=r['family_id'], split='fit', situation=r['situation'],
            variant_kind='native', origin_identity=r['origin_identity'], evidence=evidence,
            source=dict(dataset=r['source'], source_id=r['source_id'],
                        observation_sha256=r['observation_sha256'], cutoff=r['cutoff']),
            supervision={k: deepcopy(review[k]) for k in ('states','relations','feedback')},
            review={k: v for k, v in review.items() if k not in ('states','relations','feedback')},
            provenance='AI silver from complete legal prefix; no private thoughts or future reply'))
    return out


def carrier(case, task, suffix, query, target, evidence=None):
    evidence = evidence or case['evidence']
    fid = 'src:' + digest([case['case_id'], task, suffix, target])[:24]
    return dict(fit_id=fid, task_id=case['case_id'], family_id=case['family_id'],
        group_id=case['family_id'], task_type='semantic', split='fit',
        messages=[dict(role='user', content=json.dumps(dict(evidence=evidence,
            situation=case['situation'], query=query), ensure_ascii=False, sort_keys=True))],
        chosen=json.dumps(target, ensure_ascii=False, sort_keys=True), rejected=[], pair_mask=False,
        reference_evidence_ids=[e['evidence_id'] for e in evidence],
        quality_review_id=case['review'].get('review_id', case['case_id']),
        train_only_authorization='B compiler input only; this envelope is not a training prompt',
        origin=dict(task=task, case_id=case['case_id'], variant_kind=case['variant_kind'],
            source_situation=case['situation'], origin_type=case.get('origin_identity','inherited_AI_silver'),
            case_object_sha256=digest(case), payload_kind='source_objects_only'))


def carriers(cases, *, inferred_supported=False):
    rows, dispositions = [], []
    for c in cases:
        ev = c['evidence']; ids = {e['evidence_id']: i for i,e in enumerate(ev)}
        for i, original in enumerate(c['supervision'].get('states', [])):
            s = deepcopy(original); reason = None
            if s.get('annotation_status','annotated') != 'annotated': reason = 'unannotated'
            elif s['epistemic'] == 'inferred' and not inferred_supported: reason = 'B_inferred_assertion_not_preserved'
            elif len(s['proposition']) > 160: reason = 'consumer_clips_long_value'
            elif len(s.get('evidence_refs',[])) != 1 and s['kind'] not in ('unknown',): reason = 'single_citation_not_independently_sufficient'
            elif s['subject'] not in ('current user','husband','wife','friend','mother','father','partner') and s['kind'] not in ('goal','unknown'): reason = 'subject_unmapped'
            elif s['scope'] not in ('session', SCOPE): reason = 'scope_unmapped'
            if reason:
                dispositions.append(dict(case_id=c['case_id'], object=f'state:{i}', status='withheld', reason=reason));continue
            s['scope']=SCOPE; s['annotation_status']='annotated'
            rows.append(carrier(c,'X1_state',i,{},dict(states=[s])))
            dispositions.append(dict(case_id=c['case_id'], object=f'state:{i}', status='compiler_candidate',fit_id=rows[-1]['fit_id']))
        for i, f in enumerate(c['supervision'].get('feedback', [])):
            if f.get('annotation_status','annotated') != 'annotated':continue
            end=ids[f['reaction_ref']]+1
            if any(ids[t]>=end-1 or ev[ids[t]]['role']!='assistant' for t in f['target_refs']):
                raise ValueError('feedback target must precede reaction and be an assistant action')
            target=deepcopy(f); target['kind']=f.get('runtime_kind',f.get('kind'));target['label']=f.get('label',target['kind'])
            rows.append(carrier(c,'X1_feedback',i,dict(reaction_ref=f['reaction_ref'],candidate_target_refs=f['target_refs']),target,ev[:end]))
            dispositions.append(dict(case_id=c['case_id'],object=f'feedback:{i}',status='compiler_candidate',fit_id=rows[-1]['fit_id']))
        for i, r in enumerate(c['supervision'].get('relations', [])):
            reason=None
            if r.get('annotation_status','annotated')!='annotated':continue
            if r.get('runtime_admission','').startswith('blocked'):reason=r['runtime_admission']
            elif r.get('subject')!='current user':reason='relation_subject_not_fully_bound'
            elif r.get('scope') not in ('session',SCOPE):reason='relation_scope_not_fully_bound'
            elif max(len(r[k]) for k in ('old_proposition','new_proposition'))>160:reason='consumer_clips_long_value'
            elif r['label']=='addition':reason='addition_requires_semantic_subtype_review'
            if reason:
                dispositions.append(dict(case_id=c['case_id'],object=f'relation:{i}',status='withheld',reason=reason));continue
            # The label remains A's reviewed meaning. B alone renders the runtime target.
            q={k:r[k] for k in ('old_proposition','new_proposition','prior_observed')}
            q.update(subject=r['subject'],kind=r.get('kind','self_report'),old_scope=SCOPE,new_scope=SCOPE,
                     old_epistemic=r.get('old_epistemic','report'),new_epistemic=r.get('new_epistemic','report'))
            rows.append(carrier(c,'X1_relation',i,q,deepcopy(r)))
            dispositions.append(dict(case_id=c['case_id'],object=f'relation:{i}',status='compiler_candidate',fit_id=rows[-1]['fit_id']))
    return rows, dispositions


def package(out, cases, rows, dispositions, concrete=()):
    out.mkdir(parents=True,exist_ok=False)
    for name, values in [('case_objects.private.jsonl',cases),('fit.private.jsonl',rows),
                         ('concrete_fit.private.jsonl',list(concrete)),('admission.private.jsonl',dispositions)]:
        put(out/name,values,lines=True)
    report=dict(case_objects=len(cases),compiler_source_rows=len(rows),concrete_cases=len(concrete),
        families=len({c['family_id'] for c in cases}),tasks=dict(Counter(r['origin']['task'] for r in rows)),
        withheld=dict(Counter(x['reason'] for x in dispositions if x['status']=='withheld')),
        target_kinds=dict(Counter(s['kind'] for c in cases for s in c['supervision'].get('states',[]))),
        relations=dict(Counter(r['label'] for c in cases for r in c['supervision'].get('relations',[]))),
        feedback=dict(Counter(f.get('runtime_kind','open') for c in cases for f in c['supervision'].get('feedback',[]))),
        model_calls=0,independent_humans=0,runtime_prompt_owner='B only',
        status='SOURCE_OBJECTS_FOR_B_COMPILER_NOT_RUNTIME_TRAINING_ROWS')
    put(out/'SUMMARY.json',report)
    seal(out,metadata=report,audiences={p.name:'B_training' for p in out.iterdir()})
    return report
