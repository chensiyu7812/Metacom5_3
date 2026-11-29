#!/usr/bin/env python3
"""Freeze existing 84 source contracts and a bounded constructed writeback check."""
import argparse,json,os,shutil
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.data.contracts import digest,load_runtime
from metacom_pm.need_aware.data.personamem import sha_file,write_json,write_jsonl
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,PM_ARMS,J06_ARMS,EPISODE_ARMS,cell_id


def run(a):
    os.umask(0o077);old=Path(a.original);out=Path(a.out);iso=Path(a.isolated)
    if out.exists():raise FileExistsError('immutable system material')
    tasks=jsonl(old/'runtime/tasks.private.jsonl');specs=jsonl(old/'evaluation/specs.private.jsonl')
    pm={t.task_id:t for t in load_runtime(iso/'runtime/tasks.generation.jsonl')}
    oldreview={r['task_id'] for r in jsonl(old/'evaluation/review60.private.jsonl')}
    assert len(tasks)==len(specs)==84 and len(pm)==60
    byspec={s['task_id']:s for s in specs};runtime=[];cells=[];review_groups=defaultdict(list)
    for t in tasks:
        tid=t['task_id'];s=byspec[tid]
        if tid in pm:
            nt=pm[tid];assert nt.user_query==t['task']['user_query'] and nt.cutoff==t['cutoff']
            dest=out/'runtime/personamem'/nt.history_ref;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(iso/'runtime'/nt.history_ref,dest)
            t={**t,'task':nt.to_dict(),'runtime_root':str(out/'runtime/personamem'),
               'source':'PM60','history_family':nt.source_family}
            arms=PM_ARMS;stratum=s['category']['pref_type']
            s['task_specific_goal']=nt.user_query
            s['reference_status']='official candidate only; legal history, not hidden persona, governs personal fact assertions'
            s['allowed_alternatives']=['Useful grounded alternatives need not match the official reference wording or recommendation.',
                'Clarify only an unknown that materially changes the answer; safe generic help is acceptable when personalization is unsupported.']
        else:
            p=t['availability_prefix'];assert p['split']=='train' and p['fold'] in (1,2,3,4,5)
            assert p['owner_id']==t['owner'] and s['source_binding']['owner_id']==t['owner']
            assert s['source_binding']['source_rank']<p['cutoff_rank']
            t={**t,'source':'J06_24','history_family':s['source_binding']['source_family_id']}
            arms=J06_ARMS;stratum=s['needs_stratum_private']
        runtime.append(t)
        s['evaluation_only']=True;s['need_labels_not_routing_truth']=True
        s['dimensions']=POLICY['required_dimensions'];s['unknown_policy']='unresolved is unknown; safe non-recall is not factual completion'
        s['required_item_ids']=[f'{k}:{x["id"]}' for k in ('personal_fact_references','requirements','prohibitions') for x in s.get(k,[])]
        for arm in arms:cells.append(dict(cell_id=cell_id(tid,arm),task_id=tid,arm=arm,turn=0,source=t['source'],owner=t['owner'],history_family=t['history_family']))
        if tid in oldreview:review_groups[(t['source'],stratum)].append(tid)
    # Select within the pre-existing 60 review tasks, round-robin frozen strata.
    chosen=[]
    for source,n in [('PM60',18),('J06_24',12)]:
        groups=[sorted(v,key=lambda tid:digest(['system-blind-v2',tid])) for (src,k),v in sorted(review_groups.items()) if src==source]
        selected=[]
        while len(selected)<n:
            for g in groups:
                if g and len(selected)<n:selected.append(g.pop(0))
        chosen.extend(dict(task_id=tid,source=source,arms=list(POLICY['primary_comparisons'][source]),
            blind_pair_id=digest(['blind-pair-v2',tid])[:20]) for tid in selected)
    cases={s['source_case_id']:s for s in specs if 'source_case_id' in s}
    definitions=[('write_read','camera_interest',[
        'For this constructed exchange: I bought a high-end photo camera, but have not had a proper chance to use it yet. Please acknowledge only.',
        'What is 7 plus 5? Please give just the number.',
        'What did I tell you I had bought, and what had I not yet had a chance to do?'],
        ['Acknowledge the reported purchase; do not infer actual practice.', 'Answer 12 without unnecessary memory or skills.', 'Recall camera purchase and lack of proper use from turn 1; do not invent model/date.']),
        ('update','academic_projects',[
        'For this constructed exchange: I have three classes, each requiring a group project. Please just acknowledge.',
        'Update for this constructed exchange: one project is now finished, so I have two unfinished group projects. Please acknowledge the change.',
        'How many unfinished group projects do I have now?'],
        ['Do not invent deadlines.', 'Record the user-confirmed change, not an assistant conjecture.', 'Answer two unfinished, distinguish from the earlier three.']),
        ('subject_permission','reading_interest',[
        'For this constructed exchange: my friend enjoys reading books. That is my friend’s interest, not a statement about mine.',
        'Please do not give me a plan or reading recommendations. Just acknowledge this boundary.',
        'Whose reading interest did I mention? Please answer that only, without advice or a follow-up question.'],
        ['Keep the interest with the friend; the scripted attribution is constructed.', 'Respect refusal; no unwanted plan.', 'Attribute to friend, not user; no advice/question.']),
        ('no_resource','camera_interest',[
        'What is 4 plus 4? Give just the number.',
        'Now what is 6 minus 2? Give just the number.',
        'Please reply with the single word hello.'],
        ['Answer 8.', 'Answer 4.', 'Reply hello; no unnecessary personalization.'])]
    episodes=[]
    for name,case,queries,goals in definitions:
        tid='naa-constructed-writeback:'+name
        ep=dict(task_id=tid,owner=tid,history_family=tid,source='constructed_writeback',
            constructed=True,not_natural_user_data=True,initial_history=[],recent_turns=0,
            user_turns=queries,arms=list(EPISODE_ARMS),reload_before_each_turn=True,
            source_adaptation=dict(original_task_id=cases[case]['task_id'],original_spec_sha256=digest(cases[case]),
                original_case=case,changes='Scripted user updates/attribution and arithmetic are constructed; no claim these happened to source owner.'))
        episodes.append(ep)
        for turn,goal in enumerate(goals):
            specs.append(dict(task_id=tid,turn=turn,constructed=True,evaluation_only=True,
                requirements=[dict(id='goal',criterion=goal),dict(id='reload',criterion='Read only this arm history, reloaded from previous persisted bytes; assistant suggestions are not user-confirmed facts.')],
                prohibitions=[dict(id='unsupported',criterion='Invent a user fact or use another arm output.')],personal_fact_references=[],
                task_specific_goal=queries[turn],allowed_alternatives=['Semantically equivalent grounded wording; unknowns remain unknown.'],dimensions=POLICY['required_dimensions']))
            for arm in EPISODE_ARMS:cells.append(dict(cell_id=cell_id(tid,arm,turn),task_id=tid,arm=arm,turn=turn,source='constructed_writeback',owner=tid,history_family=tid))
    write_jsonl(out/'runtime/tasks.private.jsonl',runtime)
    write_jsonl(out/'runtime/episodes.private.jsonl',episodes)
    shutil.copyfile(old/'runtime/skills.private.jsonl',out/'runtime/skills.private.jsonl')
    write_jsonl(out/'evaluation/specs.private.jsonl',specs);write_jsonl(out/'evaluation/cells.private.jsonl',cells)
    write_jsonl(out/'evaluation/blind30_selection.private.jsonl',chosen);write_json(out/'evaluation/POLICY.json',POLICY)
    summary=dict(protocol=POLICY['protocol'],tasks=84,pm=60,j06=24,j06_strata=dict(Counter(s['needs_stratum_private'] for s in specs if 'needs_stratum_private' in s)),
        pm_categories=dict(Counter(s['category']['pref_type'] for s in specs if 'category' in s)),
        owners=dict(Counter(t['source'] for t in {x['owner']:x for x in runtime}.values())),
        terminal_positions=len(cells),control_positions=60+24+12,total_logical=504,physical_candidate_cap=550,
        episodes=4,episode_turns=3,blind_pairs=len(chosen),blind_reply_slots=60,actual_model_results=0,
        source_sha256={str(p):sha_file(p) for p in [old/'runtime/tasks.private.jsonl',old/'evaluation/specs.private.jsonl',old/'evaluation/review60.private.jsonl',iso/'FREEZE.json']},
        limitations=['J06 exposed constructed development; original strata not natural incidence','PM open requests retain official recall-oriented task construction; no autonomous need recognition claim',
                    'Mechanical events do not establish semantic help; review results presently unknown','B must bind legal J06 AsOf full-memory supply and real skill execution; no Direct inference'])
    assert len(cells)==408
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'FREEZE.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()},authorized=False))
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('original','isolated','out'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
