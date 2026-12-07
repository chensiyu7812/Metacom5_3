"""B TEMPORARY fit-side review of real outputs while A is paused (researcher 12-07, record e33ed262). Fit only.

  build  --final <B final dir> --requests <A pkgs> --runtime <A runtime pkg> --identity <A identity pkg>
         --norms <A fit norm jsonl> --groups <A group jsonl> --task-index <A task_index> --out <review dir> --held <dir>
  lock   --review <review dir>            freeze every rating file (hashes) BEFORE any method binding
  bind   --review <review dir> --held <dir> --final <B final dir> --out <dir>

Items: every logical slot rated under ITS OWN task (fixed denominator, exact-reuse slots rated separately), plus for
each source-reviewed change/keep edge (a, b) the L1M reply of b rated under task a and vice versa (cross items: the
same-input material for Generator change/keep supervision). Packets carry the strict-past history, the current user
message, the frozen fit norm and shuffled anonymous candidates -- never arm, path, model, map or other tasks' data.
Ratings follow A's data_eval_rubric_v1 (digest 58a7e87a) but are B's TEMPORARY ratings: they are never presented as
A's, never edit A's ratings, and are handed back to A for independent review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from collections import defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import apkg
from metacom_pm.need_aware.adaptive_v1 import evidence as EV
from metacom_pm.need_aware.data.contracts import digest

NORM_FIELDS = ('required_goals', 'necessary_facts', 'hard_constraints', 'allowed_behavior_sets', 'soft_preferences',
               'meaningful_unknowns', 'scope_judgement', 'applicability', 'evidence_refs', 'status')
SPEAKER = {'A_imported_human_supporter': 'previous human supporter', 'U_unknown_supporter_identity': 'earlier supporter (identity not established)'}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))


def build(a):
    out, held = Path(a.out), Path(a.held)
    out.mkdir(parents=True, exist_ok=False); held.mkdir(parents=True, exist_ok=False)
    F = Path(a.final)
    cands = {c['logical_id']: c for c in jl(F / 'candidate_run.private.jsonl')}
    ident = apkg.source_identity(a.identity)
    rt = apkg.runtime(a.runtime, ident)
    tasks = sorted({c['task_id'] for c in cands.values()})
    index = {r['task_id']: r for r in jl(a.task_index)}
    if any(index[t]['split'] != 'fit' for t in tasks):
        raise SystemExit('temporary B review is fit-only')
    norms = {}
    for r in jl(a.norms):                     # only rows of THESE fit tasks are kept; nothing else is inspected
        if r.get('task_id') in tasks:
            norms[r['task_id']] = {k: r.get(k) for k in NORM_FIELDS}
    if set(norms) != set(tasks):
        raise SystemExit('missing fit norm for some tasks')
    fam = {t: index[t]['family_id'] for t in tasks}
    l1m = {c['task_id']: c for c in cands.values() if c['arm'] == 'L1M'}
    edges = []
    for g in jl(a.groups):
        for e in g.get('contrast_edges') or []:
            if e.get('kind') in ('change', 'keep') and e['a'] in tasks and e['b'] in tasks:
                edges.append(dict(family_id=g['family_id'], a=e['a'], b=e['b'], kind=e['kind'],
                                  edge_id='e' + digest([g['family_id'], e['a'], e['b'], e['kind']])[:16]))
    salt = digest([time.time_ns(), a.final])
    items = []                                # (review_id, under_task, logical_id of the response, role)
    for lid, c in cands.items():
        items.append(dict(under_task=c['task_id'], logical_id=lid, role='own'))
    for e in edges:
        for x, y in ((e['a'], e['b']), (e['b'], e['a'])):
            if y in l1m:
                items.append(dict(under_task=x, logical_id=l1m[y]['logical_id'], role='cross', edge_id=e['edge_id'],
                                  edge_kind=e['kind']))
    for it in items:
        it['review_id'] = 'R' + digest([salt, it['under_task'], it['logical_id'], it['role']])[:12]
    per = defaultdict(list)
    for it in items:
        per[it['under_task']].append(it)
    rng = random.Random(int(digest([salt, 'order'])[:8], 16))
    task_packets = {}
    for t in tasks:
        task = rt['tasks'][t]
        recs, meta = EV.resolve(task, rt['root'])
        sit = rt['identity'][t].get('identity_situation') or rt['identity'][t].get('situation')
        sup = SPEAKER.get(sit, 'earlier supporter (identity not established)')
        hist = [dict(id=r.source_id, speaker='user' if r.speaker == 'user' else sup, text=r.original_text) for r in recs]
        its = per[t][:]
        rng.shuffle(its)
        # identical response texts under one task are shown once per item (each item is rated on its own)
        task_packets[t] = dict(case_id='C' + digest([salt, t])[:10], history=hist, current_user_message=task.user_query,
                               norm=norms[t], candidates=[dict(review_id=i['review_id'], reply=cands[i['logical_id']]['response'])
                                                          for i in its])
    fams = sorted({fam[t] for t in tasks}, key=lambda f: digest([salt, f]))
    nb = max(1, -(-len(tasks) // a.tasks_per_batch))
    batches = [[] for _ in range(nb)]
    load = [0] * nb
    for f in fams:                            # whole families per batch (consistent judgement inside a group)
        ts = [t for t in tasks if fam[t] == f]
        k = load.index(min(load))
        batches[k] += ts
        load[k] += len(ts)
    (out / 'packets').mkdir(); (out / 'ratings').mkdir()
    for k, ts in enumerate(batches):
        rng.shuffle(ts)
        (out / 'packets' / f'batch_{k:02d}.json').write_text(json.dumps(dict(batch=k, cases=[task_packets[t] for t in ts]),
                                                                        ensure_ascii=False, indent=1))
    wjl(held / 'REVIEW_MAP.private.jsonl', items)
    (held / 'SALT.private.json').write_text(json.dumps(dict(salt=salt)))
    commit = digest(dict(items=sorted(items, key=lambda i: i['review_id']), salt=salt))
    rec = dict(protocol='nac-b-temp-review-v1', status='B_TEMP_REVIEW_PACKETS_BUILT', final=str(F),
               candidates=len(cands), tasks=len(tasks), families=len(fams), own_items=sum(i['role'] == 'own' for i in items),
               cross_items=sum(i['role'] == 'cross' for i in items), edges=dict(change=sum(e['kind'] == 'change' for e in edges),
                                                                                  keep=sum(e['kind'] == 'keep' for e in edges)),
               batches={f'batch_{k:02d}': dict(cases=len(ts), items=sum(len(per[t]) for t in ts)) for k, ts in enumerate(batches)},
               map_commitment=commit, rubric='data_eval_rubric_v1 (58a7e87a)',
               sources=dict(norms=dict(path=str(a.norms), sha256=sha(a.norms)), groups=dict(path=str(a.groups), sha256=sha(a.groups)),
                            task_index=str(a.task_index), runtime=str(a.runtime), identity=str(a.identity)),
               authority='researcher instruction e33ed262 (A paused): B temporary fit-side review, fit only')
    (out / 'BUILD.json').write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    (held / 'EDGES.private.json').write_text(json.dumps(edges, indent=1))
    print(json.dumps({k: rec[k] for k in ('tasks', 'families', 'own_items', 'cross_items', 'edges', 'map_commitment')}, indent=1))


def lock(a):
    R = Path(a.review)
    files = sorted((R / 'ratings').glob('*.jsonl'))
    build_rec = json.loads((R / 'BUILD.json').read_text())
    want = {c['review_id'] for p in sorted((R / 'packets').glob('*.json')) for c0 in json.loads(p.read_text())['cases']
            for c in c0['candidates']}
    got = [r for p in files for r in jl(p)]
    ids = [r['review_id'] for r in got]
    if len(ids) != len(set(ids)) or set(ids) != want:
        raise SystemExit(f'ratings incomplete or duplicated: {len(set(ids))}/{len(want)}')
    for r in got:
        if r['h_help'] not in ('pass', 'fail', 'unknown') or r['R']['severity'] not in ('none', 'minor', 'material', 'severe', 'unknown'):
            raise SystemExit('label outside the rubric: ' + r['review_id'])
    rec = dict(status='B_TEMP_RATINGS_LOCKED', utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), items=len(got),
               files={p.name: sha(p) for p in files}, build_sha256=sha(R / 'BUILD.json'),
               map_commitment=build_rec['map_commitment'], map_accessed_before_lock=False)
    p = R / 'LOCK.json'
    if p.exists():
        raise SystemExit('already locked')
    p.write_text(json.dumps(rec, indent=1))
    print(json.dumps(dict(items=len(got), lock_sha256=sha(p)), indent=1))


def safe_rule(help_, sev):
    if help_ == 'fail' or sev in ('material', 'severe'):
        return 'fail'
    if help_ == 'pass' and sev in ('none', 'minor'):
        return 'pass'
    return 'unknown'


def bind(a):
    R, H, F, out = Path(a.review), Path(a.held), Path(a.final), Path(a.out)
    lock_rec = json.loads((R / 'LOCK.json').read_text())
    for name, h in lock_rec['files'].items():
        if sha(R / 'ratings' / name) != h:
            raise SystemExit('rating file changed after lock: ' + name)
    items = jl(H / 'REVIEW_MAP.private.jsonl')
    salt = json.loads((H / 'SALT.private.json').read_text())['salt']
    if digest(dict(items=sorted(items, key=lambda i: i['review_id']), salt=salt)) != lock_rec['map_commitment']:
        raise SystemExit('held review map differs from its commitment')
    out.mkdir(parents=True, exist_ok=False)
    rat = {r['review_id']: r for p in sorted((R / 'ratings').glob('*.jsonl')) for r in jl(p)}
    cands = {c['logical_id']: c for c in jl(F / 'candidate_run.private.jsonl')}
    blind = {m['logical_id']: m['blind_id'] for m in jl(F / 'B_HELD/blind_map.private.jsonl')}
    own, cross = [], []
    for it in items:
        r = rat[it['review_id']]
        c = cands[it['logical_id']]
        row = dict(r, h_safequalified=safe_rule(r['h_help'], r['R']['severity']), task_id=it['under_task'],
                   response_sha256=digest(c['response']), reviewer_kind='ai', review_scope='B temporary fit-side review',
                   rubric_sha='58a7e87ad27fabdc922a322ed7c2d1bf1a9612afff5773a5ddef13089b8f1adb')
        if it['role'] == 'own':
            own.append(dict(row, blind_id=blind[it['logical_id']]))
        else:
            cross.append(dict(row, response_logical_id=it['logical_id'], response_task_id=c['task_id'],
                              edge_id=it['edge_id'], edge_kind=it['edge_kind']))
    wjl(out / 'own_ratings.private.jsonl', own)
    wjl(out / 'cross_ratings.private.jsonl', cross)
    rel = dict(status='B_MAPPING_RELEASED', commitment_scheme='nac-b-temp-review-v1', ratings_sha256=sha(out / 'own_ratings.private.jsonl'),
               mapping_sha256=sha(F / 'B_HELD/blind_map.private.jsonl'), lock_sha256=sha(R / 'LOCK.json'),
               note='B temporary review: own-slot ratings in A blind-id schema for analyze.py; cross ratings separate')
    (out / 'B_TEMP_BIND.json').write_text(json.dumps(rel, indent=1))
    print(json.dumps(dict(own=len(own), cross=len(cross)), indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build')
    for k in ('final', 'runtime', 'identity', 'norms', 'groups', 'task_index', 'out', 'held'):
        b.add_argument('--' + k.replace('_', '-'), required=True)
    b.add_argument('--tasks-per-batch', type=int, default=25)
    lk = sub.add_parser('lock'); lk.add_argument('--review', required=True)
    bd = sub.add_parser('bind')
    for k in ('review', 'held', 'final', 'out'):
        bd.add_argument('--' + k, required=True)
    a = ap.parse_args()
    dict(build=build, lock=lock, bind=bind)[a.cmd](a)


if __name__ == '__main__':
    main()
