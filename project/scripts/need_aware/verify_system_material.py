#!/usr/bin/env python3
"""CPU validation of frozen real source contracts, with no generated model results."""
import argparse,json
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.data.contracts import RuntimeTask,EvidenceRecord,digest
from metacom_pm.need_aware.data.history import HistoryResolver
from metacom_pm.need_aware.data.personamem import sha_file,write_json
from metacom_pm.need_aware.data.response_data import jsonl
from metacom_pm.need_aware.evaluation.system_v2 import POLICY,PM_ARMS,J06_ARMS,EPISODE_ARMS,cell_id


def run(a):
    root=Path(a.material);output=Path(a.out)
    if output.exists():raise FileExistsError('verification receipt exists')
    frozen=json.loads((root/'FREEZE.json').read_text())
    for name,h in frozen['artifacts'].items():
        if sha_file(root/name)!=h:raise ValueError('frozen material changed')
    if json.loads((root/'evaluation/POLICY.json').read_text())!=POLICY:raise ValueError('policy changed')
    tasks=jsonl(root/'runtime/tasks.private.jsonl');episodes=jsonl(root/'runtime/episodes.private.jsonl')
    cells=jsonl(root/'evaluation/cells.private.jsonl');specs=jsonl(root/'evaluation/specs.private.jsonl')
    blind=jsonl(root/'evaluation/blind30_selection.private.jsonl')
    if len(tasks)!=84 or len({t['task_id'] for t in tasks})!=84:raise ValueError('wrong original task set')
    skills={r['candidate_id'] for r in jsonl(root/'runtime/skills.private.jsonl')};counts=Counter();hist={};expected=set()
    for t in tasks:
        if set(t['available_skill_ids'])!=skills:raise ValueError('unequal skill catalog')
        if any(k in t for k in ('category','who','correct_answer','needs_stratum_private')):raise ValueError('evaluation fields in task')
        if t['source']=='PM60':
            rt=RuntimeTask.from_dict(t['task']);rr=HistoryResolver(t['runtime_root']).resolve(rt)
            arms=PM_ARMS;h=rt.history_sha256
        elif t['source']=='J06_24':
            path=Path(t['legal_history']['path']);h=sha_file(path)
            if h!=t['legal_history']['sha256']:raise ValueError('J06 history hash changed')
            rr=[EvidenceRecord(**r) for r in json.loads(path.read_text())['records']]
            if any(r.owner_id!=t['owner'] or r.coordinates['source_rank']>=t['cutoff'] for r in rr):raise ValueError('J06 owner/future violation')
            if 'turns' in t['availability_prefix']:raise ValueError('AsOf anchor leaked as recent context')
            arms=J06_ARMS
        else:raise ValueError('unknown source')
        if any(r.speaker not in ('user','assistant') for r in rr):raise ValueError('non-dialogue source')
        hist[h]=(t['source'],len(rr));counts[t['source']]+=1
        expected|={cell_id(t['task_id'],arm) for arm in arms}
    if counts!={'PM60':60,'J06_24':24} or len(episodes)!=4:raise ValueError('source counts changed')
    for e in episodes:
        if len(e['user_turns'])!=3 or e['recent_turns']!=2 or set(e['available_skill_ids'])!=skills:raise ValueError('episode scope changed')
        expected|={cell_id(e['task_id'],arm,k) for arm in EPISODE_ARMS for k in range(3)}
    if len(cells)!=408 or {c['cell_id'] for c in cells}!=expected:raise ValueError('cell scope mismatch')
    if len(specs)!=96 or len({(s['task_id'],s.get('turn',0)) for s in specs})!=96:raise ValueError('missing task/turn spec')
    if Counter(r['source'] for r in blind)!={'PM60':18,'J06_24':12} or len({r['task_id'] for r in blind})!=30:raise ValueError('blind selection mismatch')
    report=dict(protocol='naa-system-real-material-CPU-check-v1',material_freeze_sha256=sha_file(root/'FREEZE.json'),policy_sha256=digest(POLICY),
        tasks=dict(counts),specs=len(specs),terminal_positions=len(cells),control_positions=96,
        legal_history_files=dict(Counter(v[0] for v in hist.values())),
        legal_messages={source:sum(n for src,n in hist.values() if src==source) for source in counts},
        blind_pairs=30,episodes=4,all_runtime_roles_user_or_assistant=True,common_legal_skill_catalog=len(skills),
        original_coordinates_preserved=True,model_results=0,semantic_success=None,independent_human_reviews=0,
        scope='CPU source/contract verification only; no claim of helpfulness, skill efficacy, model execution or OS sandbox isolation')
    write_json(output,report);print(json.dumps(report))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--material',required=True);p.add_argument('--out',required=True);run(p.parse_args())
