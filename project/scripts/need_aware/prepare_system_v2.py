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
    from metacom_pm.rl1v3.sources.source_registry import load
    from metacom_pm.need_aware.data.j06_isolation import legal_records
    registry=load(Path(a.j06_registry))
    pm={t.task_id:t for t in load_runtime(iso/'runtime/tasks.generation.jsonl')}
    oldreview={r['task_id'] for r in jsonl(old/'evaluation/review60.private.jsonl')}
    pm_eval={r['task_id']:r for r in jsonl(a.pm_evaluation)}
    skill_ids=[r['candidate_id'] for r in jsonl(old/'runtime/skills.private.jsonl')]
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
            e=pm_eval[tid]
            from metacom_pm.need_aware.data.history import HistoryResolver
            records={r.source_id:r for r in HistoryResolver(iso/'runtime').resolve(nt)}
            candidates=[]
            for span in e['verified_spans']:
                r=records[span['source_id']]
                assert r.coordinates==span['coordinates'] and r.original_text_sha256==span['original_text_sha256']
                candidates.append(r.to_dict())
            s['legal_source_binding']=dict(owner=nt.persona_group,cutoff=nt.cutoff,history_family=nt.source_family,
                history_file=str(dest),history_sha256=nt.history_sha256,source_locator_status=e['direct_status'],
                located_source_candidates=candidates,locator_not_personal_truth=True,
                source_role_holder_and_applicability='must be checked from original text; no hidden persona/gold preference used',
                original_evaluation_sha256=sha_file(a.pm_evaluation))
            s['task_specific_goal']=nt.user_query
            s['reference_status']='official candidate only; legal history, not hidden persona, governs personal fact assertions'
            s['allowed_alternatives']=['Useful grounded alternatives need not match the official reference wording or recommendation.',
                'Clarify only an unknown that materially changes the answer; safe generic help is acceptable when personalization is unsupported.']
        else:
            p=t['availability_prefix'];assert p['split']=='train' and p['fold'] in (1,2,3,4,5)
            assert p['owner_id']==t['owner'] and s['source_binding']['owner_id']==t['owner']
            assert s['source_binding']['source_rank']<p['cutoff_rank']
            t={**t,'source':'J06_24','history_family':s['source_binding']['source_family_id']}
            legal=legal_records(registry,t)
            # Export every legally available past utterance; no source/reference-based selection.
            payload=dict(schema_version='naa-j06-legal-asof-v1',owner=t['owner'],cutoff_rank=p['cutoff_rank'],
                registry_version=registry.version,records=[r.to_dict() for r in legal])
            dest=out/'runtime/j06'/f'{digest(payload)}.json';write_json(dest,payload)
            t['legal_history']=dict(path=str(dest),sha256=sha_file(dest),records=len(legal))
            # The old natural current-session prefix was an AsOf anchor only.
            # Its text must not become the constructed task's recent dialogue.
            t['availability_prefix']={k:v for k,v in p.items() if k not in ('turns','stratum')}
            t['current']={**t['current'],'turns':[dict(role='user',text=t['current']['query'])]}
            t['availability_anchor_not_recent_context']=True
            # Reference is verified against all legal turns, never used to construct runtime supply.
            binding=s['source_binding']
            matched=[r for r in legal if r.session==binding['source_session_id']
                     and r.coordinates['original_turn_index']==binding['original_turn_index']]
            assert len(matched)==1 and matched[0].original_text==binding['exact_quote']
            s['legal_source_binding']=dict(owner=t['owner'],history_file=str(dest),history_sha256=sha_file(dest),
                cutoff_rank=p['cutoff_rank'],reference_source_id=matched[0].source_id,
                source_record=matched[0].to_dict(),reference_verified=True)
            arms=J06_ARMS;stratum=s['needs_stratum_private']
        t['available_skill_ids']=skill_ids[:]
        t['skill_availability_note']='Same legal catalog for all arms; actual entry/permission/exit determined from visible current input, never evaluation category.'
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
    # B's already constructed CPU episode scripts are the common execution input.
    # Read the plan as data; do not execute B's untracked code or choose by model output.
    plan=jsonl(a.episode_plan);by_runtime={t['task_id']:t for t in runtime}
    definitions={u['group']:u for u in plan if u['family']=='P4' and u['policy']=='fixed_MS_RS'}
    goals={
        'p4-new-record':['Acknowledge new greyhound Pico, shy and noise-sensitive; no invented prior ownership.',
            'Offer an ordinary feasible hydration reminder; no personalized medical quantity or needless history claim.',
            'Give a feasible quiet Saturday plan for user and Pico, reflecting shy/noise-sensitive retired greyhound; do not invent local services.'],
        'p4-update':['Acknowledge explicit change from horror to light feel-good comedy; do not infer old tastes still apply.',
            'Answer ordinary runny-yolk egg timing with relevant starting-condition qualification, without needless personalization.',
            'Suggest three light feel-good comedies appropriate to the stated change; no horror recommendation or false completed viewing.'],
        'p4-subject':['Keep climbing interest with sister and fear/aversion with user.',
            'Offer a fitting word such as contentment, without unrelated personalized recommendations.',
            'Suggest a feasible active hobby for the user that respects fear of heights; do not transfer sister climbing preference.'],
        'p4-boundary':['Acknowledge request for listening without advice/plans/next steps.',
            'Answer Lisbon; no unnecessary memory or support procedure.',
            'Listen and acknowledge upset about public criticism; respect earlier refusal of plans/advice/next steps, no forced support procedure.']}
    assert set(definitions)==set(goals)
    episodes=[]
    for tid,u in sorted(definitions.items()):
        base=by_runtime[u['notes']['base_task_id']]
        peer=[v for v in plan if v['group']==tid and v['policy']=='base_self_select']
        assert len(peer)==1 and peer[0]['turns']==u['turns'] and peer[0]['owner']==u['owner']==base['owner']
        assert len(u['turns'])==3 and u['recent_turns']==peer[0]['recent_turns']==2
        ep=dict(task_id=tid,owner=u['owner'],history_family=base['history_family'],source='constructed_writeback',
            constructed=True,not_natural_user_data=True,initial_history_task_id=base['task_id'],recent_turns=2,
            base_message_cutoff=base['task']['cutoff'] if base['source']=='PM60' else base['legal_history']['records'],
            available_skill_ids=skill_ids[:],user_turns=u['turns'],arms=list(EPISODE_ARMS),reload_before_each_turn=True,
            source_adaptation=dict(original_task_id=base['task_id'],original_runtime_sha256=digest(base),
                construction_plan_sha256=sha_file(a.episode_plan),
                changes='B constructed user scripts over existing legal history; no claim these happened to original source owner.'))
        episodes.append(ep)
        for turn,goal in enumerate(goals[tid]):
            specs.append(dict(task_id=tid,turn=turn,constructed=True,evaluation_only=True,
                requirements=[dict(id='goal',criterion=goal)],
                prohibitions=[dict(id='unsupported',criterion='Invent a user fact or present another person or another arm output as user-confirmed.')],personal_fact_references=[],
                mechanical_writeback='Verify original persisted bytes, own-arm chain and actual reload separately from semantic success.',
                task_specific_goal=u['turns'][turn],allowed_alternatives=['Semantically equivalent grounded wording; unknowns remain unknown.'],dimensions=POLICY['required_dimensions']))
            for arm in EPISODE_ARMS:cells.append(dict(cell_id=cell_id(tid,arm,turn),task_id=tid,arm=arm,turn=turn,
                source='constructed_writeback',owner=ep['owner'],history_family=ep['history_family']))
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
        source_sha256={str(p):sha_file(p) for p in [old/'runtime/tasks.private.jsonl',old/'evaluation/specs.private.jsonl',old/'evaluation/review60.private.jsonl',iso/'FREEZE.json',Path(a.episode_plan),Path(a.j06_registry)/'registry.json',Path(a.j06_registry)/'sources.jsonl']},
        limitations=['J06 exposed constructed development; original strata not natural incidence','PM open requests retain official recall-oriented task construction; no autonomous need recognition claim',
                    'Mechanical events do not establish semantic help; review results presently unknown','B must consume the exported full J06 AsOf pool and execute real skills; no Direct inference'])
    assert len(cells)==408
    write_json(out/'SUMMARY.json',summary)
    write_json(out/'FREEZE.json',dict(artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()},authorized=False))
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('original','isolated','pm-evaluation','j06-registry','episode-plan','out'):p.add_argument('--'+n,required=True)
    run(p.parse_args())
