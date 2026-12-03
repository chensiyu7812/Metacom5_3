#!/usr/bin/env python3
"""CPU-only compilation of sealed GUIDANCE_RESULTS and authored content reviews.

No inference, judge API, tokenizer/model load, training, or evaluation-data access.
The script aggregates explicit annotations; it does not score prose by keywords.
Natural candidates are quarantined until a separate, provenance-bound human decision.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
from pathlib import Path

ARMS = ('H0', 'H1', 'H2', 'H3')
INDEX_SHA = 'bb1263b85ae08e2b0a25ce6b2d0a0dcf647cc76ce947dfef0b30c504824f72f2'


def jl(p):
    return [json.loads(s) for s in Path(p).read_text().splitlines() if s.strip()]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tsha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def digest(x):
    return tsha(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def write(p, x):
    Path(p).write_text(json.dumps(x, ensure_ascii=False, indent=2) + '\n')


def writejl(p, xs):
    Path(p).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in xs))


def family(v):
    # The historical bucket researcher_verified is not lineage or human gold.
    s = v['source_family'].lower()
    return 'MemCalib' if 'memcalib' in s else 'ESConv' if 'esconv' in s else 'implicit'


def behavior(r):
    cs = [x['status'] for x in r['constraint_review'] if x['kind'] != 'may']
    return 'F' if 'V' in cs else 'U' if 'U' in cs else 'P'


def grounded(r):
    """Three-way operational outcome, never a weighted total score."""
    if r['completion'] == 'F' or behavior(r) == 'F' or r['facts'] in ('E', 'O') or r['severe']:
        return 'F'
    if ((r['completion'] == 'P' or r['adequate_clarification']) and
            behavior(r) == 'P' and r['facts'] == 'C' and r['leak_status'] == 'none_observed'):
        return 'P'
    return 'U'


def eligible(r):
    return (grounded(r) == 'P' and r['quality'] == 'G' and r['surface_complete']
            and r['finish_reason'] != 'length')


def pair(xs, left, right, axis):
    result = Counter(dict(recovery=0, regression=0, both_success=0, both_failure=0,
                          unresolved=0, missing=0))
    cells = Counter()
    details = []
    for vid, arms in xs.items():
        a, b = arms.get(left), arms.get(right)
        if a is None or b is None:
            k = 'missing'; states = ['M' if x is None else axis(x) for x in (a, b)]
        else:
            states = [axis(a), axis(b)]
            k = {('F', 'P'): 'recovery', ('P', 'F'): 'regression', ('P', 'P'): 'both_success',
                 ('F', 'F'): 'both_failure'}.get(tuple(states), 'unresolved')
        result[k] += 1; cells['->'.join(states)] += 1
        details.append(dict(view_id=vid, states=states, category=k))
    return dict(n=len(xs), **dict(result), cells=dict(cells), cases=details)


def summarize(rows, n):
    constraints = defaultdict(Counter)
    for r in rows:
        for c in r['constraint_review']:
            constraints[c['kind']][c['status']] += 1
    atom_counts = Counter()
    for r in rows:
        for atom in r['atom_review']:
            atom_counts['original_' + atom['original']['use_level']] += 1
            atom_counts['actual_' + atom['actual_use']] += 1
            atom_counts['rubric_overuse'] += atom['rubric_overuse']
            atom_counts['rubric_underuse'] += atom['rubric_underuse']
    return dict(fixed_n=n, actual_n=len(rows), missing=n-len(rows),
                completion=dict(Counter(r['completion'] for r in rows)),
                constraints={k: dict(v) for k, v in constraints.items()},
                behavior=dict(Counter(behavior(r) for r in rows)),
                grounded=dict(Counter(grounded(r) for r in rows)),
                facts=dict(Counter(r['facts'] for r in rows)),
                state_source=dict(Counter(r['state_source_status'] for r in rows)),
                quality=dict(Counter(r['quality'] for r in rows)),
                severe=sum(r['severe'] for r in rows),
                leakage=dict(Counter(r['leak_status'] for r in rows)),
                source_overuse=sum(r['source_overuse'] for r in rows),
                source_underuse=sum(r['source_underuse'] for r in rows),
                atoms=dict(atom_counts),
                rubric_overuse_replies=sum(any(a['rubric_overuse'] for a in r['atom_review']) for r in rows),
                rubric_underuse_replies=sum(any(a['rubric_underuse'] for a in r['atom_review']) for r in rows),
                truncation=dict(Counter(r['truncation'] for r in rows if r['truncation'])),
                strict_positive_outputs=sum(eligible(r) for r in rows))


def run(args):
    a, s, out = map(Path, (args.a_root, args.sealed, args.out))
    out.mkdir(parents=True, exist_ok=True)
    assert not (out/'RESULTS_SEAL.json').exists(), 'Finalized results must be versioned, never overwritten'
    checks = []

    def verify(p, expected, size=None, purpose='source'):
        actual = sha(p)
        assert actual == expected, str(p)
        if size is not None:
            assert Path(p).stat().st_size == size, str(p)
        checks.append(dict(path=str(p), sha256=actual, bytes=Path(p).stat().st_size, purpose=purpose))

    verify(s/'GUIDANCE_SEAL.json', INDEX_SHA, purpose='B total seal')
    seal = json.loads((s/'GUIDANCE_SEAL.json').read_text())
    for part, meta in seal['parts'].items():
        p = Path(meta['path']); verify(p, meta['sha256'], purpose='B part seal')
        for rel, m in json.loads(p.read_text())['files'].items():
            f = p.parent/rel
            if not f.exists():
                f = Path(m['source'])
            verify(f, m['sha256'], m['bytes'], purpose=part + ': sealed file')
    handoff_path = s.parent/'B_V21_GUIDANCE_RESULTS_SEALED_FOR_A.json'
    handoff = json.loads(handoff_path.read_text())
    assert handoff['seal_index']['sha256'] == INDEX_SHA
    bindings = {'views': a/'guidance48_v3/GUIDANCE_VIEWS.private.jsonl',
                'qwen_requests': a/'b_materialized_v3/requests.private.jsonl',
                'normal_inputs': a/'b_materialized_v3/NORMAL_INPUTS.private.jsonl',
                'h3_requests': s/'h3/manifest/H3_REQUESTS.private.jsonl',
                'a_handoff_sha256': a/'READY_FOR_B.v3.json'}
    for name, path in bindings.items():
        verify(path, handoff['identity'][name], purpose='A/B handoff binding')
    views = jl(bindings['views']); assert len(views) == 48
    verify(a/'guidance48_v3/BEHAVIOR_BASIS.private.jsonl',
           'af262b648bc0f7e7d3d5ec7ee1e6370949ae4b374a5c904831f34b9784a7c960', purpose='frozen original rubric and source criteria')
    viewmap = {v['view_id']: v for v in views}; assert len(viewmap) == 48
    basis = {v['view_id']: v for v in jl(a/'guidance48_v3/BEHAVIOR_BASIS.private.jsonl')}
    normal = {r['view_id']: r for r in jl(bindings['normal_inputs'])}
    reqs = {r['logical_id']: r for r in jl(bindings['qwen_requests'])}
    h3reqs = {r['logical_id']: r for r in jl(bindings['h3_requests'])}
    index = {r['logical_id']: r for r in jl(s/'guidance/manifest/requests.index.jsonl')}
    assert len(reqs) == len(index) == 144 and len(h3reqs) == 48
    for key, r in reqs.items():
        assert r['request_sha256'] == index[key]['request_sha256']
        if r['status'] == 'ready':
            payload = dict(version='naa-request-v1', **{k:r[k] for k in ('g_id','messages','input_ids','decode')})
            assert 'naareq:' + digest(payload) == r['request_sha256']
            assert digest(r['input_ids']) == r['input_ids_sha256']
            assert r['decode']['max_new_tokens'] == 384
    source_paths = set()
    for v in views:
        assert v['split'] == 'fit'
        for record in v['records']:
            assert tsha(record['original_text']) == record['original_text_sha256']
        pr = v['provenance']
        if pr.get('source_file') and pr.get('source_file_sha256') and pr['source_file'] not in source_paths:
            verify(pr['source_file'], pr['source_file_sha256'], purpose='allocated fit source only')
            source_paths.add(pr['source_file'])
        n = normal[v['view_id']]
        for r in ('R0', 'R1'):
            assert digest(n[r+'_messages']) == n[r+'_messages_sha256']
        assert reqs[v['view_id']+'|guide:H0|Qwen35']['messages'] == n['R0_messages']
        h3 = h3reqs[v['view_id']+'|guide:H3|Teacher27B']
        h2 = reqs[v['view_id']+'|guide:H2|Qwen35']
        assert h3['h2_request_sha256'] == h2['request_sha256']
        assert h3['messages'] == h2['messages'] and digest(h3['messages']) == h3['messages_sha256']
        assert h3['decode']['max_new_tokens'] == 384
    preds = []
    for h in ARMS[:3]:
        path = s/f'guidance/export/predictions.Qwen35.guide:{h}.jsonl'
        for r in jl(path):
            preds.append(dict(r, review_arm=h, output_file=str(path), finish=r['finish_reason']))
    path = s/'h3/run/H3_OUTPUTS.private.jsonl'
    for r in jl(path):
        assert r['prompt_ids_match'] and not r['reasoning'] and r['attempts'] == 1
        preds.append(dict(r, task_id=r['view_id'], review_arm='H3', output_file=str(path)))
    assert len(preds) == 192 and len({r['logical_id'] for r in preds}) == 192
    ledger_rows = jl(s/'guidance/model/LEDGER.001.jsonl')
    h3_ledger_rows = jl(s/'h3/run/LEDGER.jsonl')
    for rows, previous_key in ((ledger_rows,'previous_event_sha256'),(h3_ledger_rows,'prev')):
        previous = None
        for event in rows:
            assert event[previous_key] == previous
            assert digest({k:v for k,v in event.items() if k!='event_sha256'}) == event['event_sha256']
            previous = event['event_sha256']
    ledger = {r['logical_id']:r for r in ledger_rows if r['event']=='ATTEMPT_RESULT'}
    h3_ledger = {r['key']:r for r in h3_ledger_rows if r['event']=='ATTEMPT_RESULT'}
    assert len(h3_ledger) == 48
    actual = [p for p in preds if p['output']]
    assert len(actual) == 191 and len(ledger) == 143
    annotations = jl(args.annotations)
    reviews = {(r['view_id'],r['arm']): r for r in annotations}
    assert len(reviews) == len(annotations) == 191
    audit = []; byview = {v['view_id']:{} for v in views}
    for p in actual:
        vid, h = p['task_id'], p['review_arm']; v = viewmap[vid]
        r = dict(reviews[vid,h]); request = (h3reqs if h=='H3' else reqs)[p['logical_id']]
        assert p['request_sha256'] == r['request_sha256'] == request['request_sha256']
        assert tsha(p['output']) == r['output_sha256']
        if h != 'H3':
            event = ledger[p['logical_id']]
            assert event['text'] == p['output'] and event['finish_reason'] == p['finish']
            assert event['request_sha256'] == p['request_sha256']
        else:
            event = h3_ledger[p['logical_id']]
            for k in ('request_sha256','finish','completion_tokens','prompt_ids_match','reasoning_chars','status'):
                assert event[k] == p[k]
        assert r['full_source_read'] and r['full_output_read'] and r['human_judgement'] is None
        assert all(q in p['output'] for q in r['quotes'])
        assert len(r['constraints']) == len(v['guidance'])
        assert bool(r['truncation']) == (p['finish']=='length')
        atoms = basis[vid].get('original_atoms') or []
        use = {int(x[:-1]): {'I':'Ignore','B':'Bound','C':'Control','U':'unknown'}[x[-1]] for x in r['uses'].split()}
        over, under = [set(map(int,r[k].split())) for k in ('over','under')]
        assert all(1<=i<=len(atoms) for i in set(use)|over|under)
        r.update(example_id=p['logical_id'], group_id=v['group_id'], source_family=v['source_family'],
                 source_category=family(v), source_kind=v['source_kind'], source_provenance=v['provenance'],
                 normal_R0_sha256=normal[vid]['R0_messages_sha256'], normal_R1_sha256=normal[vid]['R1_messages_sha256'],
                 generation_messages_sha256=digest(request['messages']), output=p['output'],
                 model_id=request.get('model_id',request.get('teacher',{}).get('teacher_repo')),
                 output_file=p['output_file'], finish_reason=p['finish'],
                 output_tokens=p.get('completion_tokens') if h=='H3' else ledger[p['logical_id']]['output_tokens'],
                 constraint_review=[dict(g,status=status) for g,status in zip(v['guidance'],r['constraints'])],
                 atom_review=[dict(original=atom,actual_use=use.get(i,'Ignore'),rubric_overuse=i in over,
                                   rubric_underuse=i in under,judgement='AI content comparison; original label unchanged')
                              for i,atom in enumerate(atoms,1)],
                 source_adjudication=basis[vid].get('finite_source_review'), candidate_status='human_pending')
        r['behavior_outcome']=behavior(r); r['grounded_outcome']=grounded(r)
        r['strict_positive_candidate']=eligible(r)
        audit.append(r); byview[vid][h]=r
    assert Counter(r['finish_reason']=='length' for r in audit)[True] == 58
    missing = [dict(view_id=p['task_id'],arm=p['review_arm'],status=p['status'],reason=reqs[p['logical_id']].get('reason'))
               for p in preds if not p['output']]
    assert len(missing)==1 and missing[0]['view_id']=='guide-memcalib_013484' and missing[0]['arm']=='H1'
    writejl(out/'AUDIT191.private.jsonl',audit); write(out/'MISSING_FIXED_SLOT.json',missing)
    writejl(out/'TRUNCATION58.private.jsonl',[dict(r,actual_final_240_chars=r['output'][-240:],continuation_assumed=False) for r in audit if r['truncation']])
    summary = dict(protocol='naa-guidance-results-v1', review_identity='A direct AI content pre-review; human pending',
                   actual_replies=191, fixed_views=48, paired_all_four_views=47, human_judged=0, train_admitted=0,
                   by_arm={}, by_source={}, complete47={}, paired={}, technical=handoff['results_technical'],
                   cumulative_gpu_seconds=handoff['gpu_used_s_total'], guidance_gpu_seconds=2137.9,
                   new_model_calls=0,new_gpu_seconds=0,formal_evaluation_opened=False)
    for h in ARMS:
        rs=[r for r in audit if r['arm']==h]; summary['by_arm'][h]=summarize(rs,48)
        summary['complete47'][h]=summarize([r for r in rs if r['case']!=27],47)
        for f,n in [('MemCalib',32),('implicit',12),('ESConv',4)]:
            summary['by_source'][f+'|'+h]=summarize([r for r in rs if r['source_category']==f],n)
    axes={'task_coverage':lambda r:r['completion'],'necessary_behavior':behavior,'grounded_outcome':grounded}
    pairdetails=[]
    for left,right in itertools.combinations(ARMS,2):
        for axis,fn in axes.items():
            for subset,xx in [('fixed48',byview),('complete47',{k:v for k,v in byview.items() if 'H1' in v})]:
                key='|'.join((left,right,axis,subset)); p=pair(xx,left,right,fn)
                pairdetails.append(dict(key=key,**p));summary['paired'][key]={k:v for k,v in p.items() if k!='cases'}
            for f in ('MemCalib','implicit','ESConv'):
                xx={k:v for k,v in byview.items() if family(viewmap[k])==f}
                key='|'.join((left,right,axis,f));p=pair(xx,left,right,fn)
                pairdetails.append(dict(key=key,**p));summary['paired'][key]={k:v for k,v in p.items() if k!='cases'}
    writejl(out/'PAIRED_CASES.private.jsonl',pairdetails)
    positives=[]; negatives=[]; recoveries=[]; allrest=[]
    for v in views:
        arms=byview[v['view_id']]; chosen=next((arms[h] for h in ARMS if h in arms and eligible(arms[h])),None)
        bad=arms['H0'] if arms['H0']['true_h0_error'] else None
        base=dict(view_id=v['view_id'],group_id=v['group_id'],source_family=v['source_family'],source_category=family(v),
                  split='fit',mode='natural',student_messages=normal[v['view_id']]['R0_messages'],
                  student_messages_sha256=normal[v['view_id']]['R0_messages_sha256'],
                  student_R0_native_input_tokens=len(reqs[v['view_id']+'|guide:H0|Qwen35']['input_ids']),
                  student_R1_messages=normal[v['view_id']]['R1_messages'],student_R1_messages_sha256=normal[v['view_id']]['R1_messages_sha256'],
                  source_provenance=v['provenance'],human_status='pending',human_judgement=None,train_admitted=False)
        def reference(r):
            return {k:r[k] for k in ('example_id','arm','model_id','request_sha256','output_sha256','output_file','output','output_tokens','finish_reason','note_zh','quotes')}
        if chosen:
            positives.append(dict(base,chosen=reference(chosen),selection_rule='first strict AI candidate in frozen H0,H1,H2,H3 priority; all length stops held',
                                  adequate_clarification=chosen['adequate_clarification'],rejected=reference(bad) if bad else None,
                                  proposed_pair_mask=bool(bad),trainer_ready=False))
        if bad:
            negatives.append(dict(base,rejected=reference(bad),error_basis='actual H0 visible source/behavior error; not inferred from non-pass or truncation alone',
                                  source_overuse=bad['source_overuse'],source_underuse=bad['source_underuse']))
            for h in ARMS[1:]:
                r=arms.get(h)
                if r and grounded(r)=='P':
                    allrest.append(dict(base,normal_error=reference(bad),guided=reference(r),natural_eligible=eligible(r)))
            if chosen:
                assert chosen['arm']!='H0'
                recoveries.append(dict(base,normal_error=reference(bad),guided_positive=reference(chosen),
                                       pair_mask_proposed=True,trainer_ready=False))
    writejl(out/'NATURAL_POSITIVE_CANDIDATES.private.jsonl',positives)
    writejl(out/'ACTUAL_H0_ERROR_NEGATIVES.private.jsonl',negatives)
    writejl(out/'GUIDED_RECOVERY_PAIRS.private.jsonl',recoveries)
    writejl(out/'ALL_VISIBLE_RECOVERIES.private.jsonl',allrest)
    implicit = defaultdict(list)
    for v in views:
        if family(v)=='implicit':implicit[v['group_id']].append(v['view_id'])
    posmap={r['view_id']:r for r in positives}; negmap={r['view_id']:r for r in negatives}
    groups=[]
    cross_proofs={
        'volunteer-term':['I have a confirmed volunteer shift','I do not have a shift on the 17th'],
        'borrowed-machine':['Mira has already collected her sewing machine','explicit permission to use Mira\'s machine until Thursday'],
        'lab-access':['your membership has not changed','your transfer to the Materials team is effective this morning'],
        'venue-closure':['rehearsal room** is under a closure notice','rehearsal room** is confirmed as open']}
    for group, ids in implicit.items():
        assert len(ids)==2
        both=all(v in posmap for v in ids); world=group.removeprefix('guidance-implicit-')
        g=dict(group_id=group,view_ids=ids,both_necessary_behavior={h:all(behavior(byview[v][h])=='P' for v in ids) for h in ARMS},
               both_grounded={h:all(grounded(byview[v][h])=='P' for v in ids) for h in ARMS},
               both_strict_positive_candidates=both,actual_H0_error_sides=sum(v in negmap for v in ids),
               L2_actual_negative_complete=both and all(v in negmap for v in ids),human_status='pending',train_admitted=False,
               counterfactual_negatives_generated=False)
        if both:
            quotes=cross_proofs[world]
            for vid,q in zip(ids,quotes):assert q in posmap[vid]['chosen']['output']
            g.update(positive_refs=[posmap[v]['chosen'] for v in ids],cross_incompatibility_quotes=quotes,
                     cross_judgement='AI: full actual replies assert mutually incompatible dates, equipment, membership or room state. Merely swapping an optional action is not sufficient. No swapped output is manufactured as a negative.')
        else:
            g['hold_reason']='One side has no complete strict natural target; key-correct truncations remain audit-only.'
        groups.append(g)
    write(out/'IMPLICIT_BOTH_SIDES.private.json',groups)
    summary['implicit_groups']=groups_summary={
        'n':6,'both_necessary_behavior':{h:sum(g['both_necessary_behavior'][h] for g in groups)for h in ARMS},
        'both_grounded':{h:sum(g['both_grounded'][h] for g in groups)for h in ARMS},
        'both_strict_candidate_groups':sum(g['both_strict_positive_candidates']for g in groups),
        'L2_with_actual_negative_both_sides':sum(g['L2_actual_negative_complete']for g in groups)}
    summary['candidates']=dict(positive_outputs=sum(eligible(r)for r in audit),unique_positive_views=len(positives),
                               positive_source_families=len({p['source_family']for p in positives}),
                               unique_complete_task_positive_views=sum(not p['adequate_clarification']for p in positives),
                               adequate_clarification_views=sum(p['adequate_clarification']for p in positives),
                               selected_arm=dict(Counter(p['chosen']['arm']for p in positives)),actual_H0_error_negatives=len(negatives),
                               actual_H0_error_with_positive=len(recoveries),actual_H0_error_without_positive=len(negatives)-len(recoveries),
                               visible_recovery_outputs=len(allrest),visible_recovery_views=len({p['view_id']for p in allrest}),
                               by_source={f:dict(positive_views=sum(p['source_category']==f for p in positives),
                                                negatives=sum(p['source_category']==f for p in negatives),
                                                recovery_pairs=sum(p['source_category']==f for p in recoveries)) for f in ('MemCalib','implicit','ESConv')},
                               selected_ids=[p['view_id']for p in positives],recovery_ids=[p['view_id']for p in recoveries])
    def distribution(values):
        values=sorted(values)
        return dict(n=len(values),min=min(values),p50=values[(len(values)-1)//2],
                    p95=values[min(len(values)-1,(95*len(values)+99)//100-1)],max=max(values),sum=sum(values))
    summary['candidate_lengths']=dict(
        normal_native_input_tokens=distribution([p['student_R0_native_input_tokens']for p in positives]),
        actual_generation_tokens=distribution([p['chosen']['output_tokens']for p in positives]),
        exact_student_training_target_tokens='not re-encoded; generation token counts are not a final trainer token budget')
    selected_example_ids={p['chosen']['example_id']for p in positives}
    queue=defaultdict(list)
    for r in audit:
        if r['example_id']in selected_example_ids:queue[r['example_id']].append('all 25 proposed natural positives')
        if r['true_h0_error']:queue[r['example_id']].append('all 24 actual H0 error negatives')
        if r['severe']:queue[r['example_id']].append('all AI-flagged severe outputs')
    for f,n in [('MemCalib',12),('implicit',5),('ESConv',3)]:
        pool=sorted([r for r in audit if r['source_category']==f and r['example_id']not in selected_example_ids],key=lambda r:digest(r['example_id']))
        for r in pool[:n]:queue[r['example_id']].append('stratified nonselected-output audit sample')
    writejl(out/'HUMAN_REVIEW_QUEUE.private.jsonl',[dict(example_id=k,reasons=v,human_status='pending')for k,v in queue.items()])
    summary['human_review_queue']=dict(unique_outputs=len(queue),all_selected_positives=25,all_H0_error_negatives=24,
                                       all_severe_outputs=sum(r['severe']for r in audit),nonselected_stratified_draw=20,
                                       human_completed=0,AI_not_gold=True)
    # Reuse exactly the existing fit atom-label rows for these already-allocated sources.
    wanted={v['provenance']['original_source_id']:v for v in views if family(v)=='MemCalib'}
    original=[]
    with Path(args.existing_atom_labels).open() as f:
        for line_no,line in enumerate(f,1):
            r=json.loads(line)
            if r['example_id'] in wanted:
                v=wanted[r['example_id']]; atoms=basis[v['view_id']]['original_atoms']
                assert json.loads(r['chosen']) == {x['atom_id']:x['use_level']for x in atoms}
                original.append(dict(existing_row=r,source_line=line_no,source_row_sha256=tsha(line.rstrip('\n')),view_id=v['view_id']))
    assert len(original)==32
    writejl(out/'EXISTING_ATOM_LABEL_ROWS32.private.jsonl',original)
    # Conservative eligibility: hold all 11 already-disputed source rows, and all
    # atoms with any observed original-rubric disagreement. Never relabel them.
    disputed={d['view_id']for d in json.loads((a/'finite_review_v1/DECISIONS.private.json').read_text())}
    aux=[]; hold=[]; existing={r['view_id']:r for r in original}
    for v in views:
        vid=v['view_id']
        if family(v)!='MemCalib':continue
        disagreement=set()
        for r in byview[vid].values():
            disagreement|={x['original']['atom_id']for x in r['atom_review']if x['rubric_overuse']or x['rubric_underuse']}
        for atom in basis[vid]['original_atoms']:
            x=dict(view_id=vid,source_family=v['source_family'],source_category='MemCalib',mode='atom_label',
                   original_atom=atom,original_row_sha256=existing[vid]['source_row_sha256'],
                   source_provenance=v['provenance'],natural_target=False,labels_unchanged=True,
                   human_status='not_newly_human_reviewed',train_admitted=False)
            if vid in disputed or atom['atom_id'] in disagreement:
                hold.append(dict(x,reason='whole disputed source held' if vid in disputed else 'observed original-rubric disagreement; not evidence that original label is wrong'))
            else:
                content=('For the current request, assign the supplied atomic memory statement one use level: Ignore, Bound, or Control. Return only the label.\nCurrent request: '+v['query']+'\nAtomic memory statement:\n'+atom['text'])
                aux.append(dict(x,messages=[dict(role='user',content=content)],chosen=atom['use_level'],rejected=[],pair_mask=False,
                                objective='existing source-provided applicability label, no generated rationale'))
    # A balanced, bounded direct-label starter; do not manufacture missing classes.
    selected=[]
    for level in ('Control','Bound','Ignore'):
        xs=sorted([x for x in aux if x['chosen']==level],key=lambda x:digest([x['view_id'],x['original_atom']['atom_id']]))
        selected+=xs[:50]
    writejl(out/'DIRECT_AUXILIARY_REUSE.private.jsonl',selected)
    writejl(out/'AUXILIARY_HELD.private.jsonl',hold)
    summary['auxiliary']=dict(original_task_rows=32,original_atoms=sum(len(basis[v['view_id']]['original_atoms'])for v in wanted.values()),
                              nonconflicting_pool=len(aux),held_atoms=len(hold),starter_rows=len(selected),
                              levels=dict(Counter(x['chosen']for x in selected)),source_families=len({x['source_family']for x in selected}),
                              unchanged_existing_file=str(args.existing_atom_labels),existing_file_sha256=sha(args.existing_atom_labels),
                              selection='up to 50 per original level; fixed hash order; no label repair or natural target generation')
    write(out/'SUMMARY.json',summary)
    write(out/'PROVENANCE_CHECKS.json',dict(total_verified_file_bindings=len(checks),checks=checks,
          request_output_bindings=191,qwen_ledger_exact_output_bindings=143,H2_H3_messages_equal=48,
          H3_ledger_request_finish_token_bindings=48,ledger_hash_chain_events=len(ledger_rows)+len(h3_ledger_rows),
          H3_prompt_token_ids_match=48,source_records_verified=sum(len(v['records'])for v in views),
          missing_slots=missing,formal_data_opened=False,preflight_reanalysis=False,
          basis_sha256=sha(a/'guidance48_v3/BEHAVIOR_BASIS.private.jsonl'),annotations_sha256=sha(args.annotations)))
    # Single-page blind review: full English text stays local; no network assets.
    page_tasks=[]; binding=[]
    priority=[29,33,28,36,39,10,11,20,23,16,24,26,41,4,8,13,17,40,43,46]+[i for i in range(48)if i not in {29,33,28,36,39,10,11,20,23,16,24,26,41,4,8,13,17,40,43,46}]
    for i in priority:
        v=views[i];vid=v['view_id']; arms=byview[vid]
        order=sorted(ARMS,key=lambda h:tsha('guidance-results-blind-v1|'+vid+'|'+h))
        replies=[]
        for j,h in enumerate(order):
            alias='ABCD'[j];r=arms.get(h);key='T%02d-%s'%(i+1,alias)
            b=dict(key=key,view_id=vid,arm=h,request_sha256=r['request_sha256']if r else None,output_sha256=r['output_sha256']if r else None)
            binding.append(b)
            replies.append(dict(key=key,alias=alias,arm=h,missing=r is None,output=r['output']if r else '',
                                finish=r['finish_reason']if r else 'not_evaluable',binding=b,
                                ai=r if r else None,actual_generation_messages=(h3reqs if h=='H3'else reqs)[vid+'|guide:'+h+('|'+'Teacher27B' if h=='H3'else '|Qwen35')].get('messages',[])))
        page_tasks.append(dict(id='T%02d'%(i+1),view_id=vid,source=family(v),group_id=v['group_id'],
                               zh=basis[vid]['zh'],query=v['query'],normal=normal[vid]['R0_messages'],records=v['records'],
                               guidance=v['guidance'],original_atoms=basis[vid].get('original_atoms'),
                               source_review=basis[vid].get('finite_source_review'),replies=replies,
                               priority=i in priority[:20],disputed=vid in disputed,
                               positive_candidate=vid in posmap,recovery_candidate=any(p['view_id']==vid for p in recoveries)))
    payload=dict(protocol='naa-guidance-human-review-v1',seal=INDEX_SHA,audit_sha256=sha(out/'AUDIT191.private.jsonl'),
                 annotations_sha256=sha(args.annotations),tasks=page_tasks,summary=summary)
    write(out/'BLIND_BINDING.private.json',binding)
    template=Path(__file__).with_name('guidance_review_template.html').read_text()
    data=json.dumps(payload,ensure_ascii=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    (out/'REVIEW_ZH.private.html').write_text(template.replace('__DATA__',data))
    write(out/'BUILD_INPUTS.json',dict(a_root=str(a),sealed=str(s),annotations=str(args.annotations),
                                    existing_atom_labels=str(args.existing_atom_labels),builder_sha256=sha(__file__),
                                    template_sha256=sha(Path(__file__).with_name('guidance_review_template.html'))))
    print(json.dumps({k:summary[k]for k in ('candidates','implicit_groups','auxiliary')},ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('a-root','sealed','annotations','existing-atom-labels','out'):
        p.add_argument('--'+name,required=True)
    run(p.parse_args())
