"""P4 evaluation execution on SYNTHETIC data only: cross-population mixing, whole-family batches, resume/lock,
duplicate reuse keeping every slot, unmix to original blind ids, pre-registered stats, joint ATTR + E packet."""
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
import eval_exec as E  # noqa: E402

GENS = ('G0', 'G-SFT', 'G-task', 'G-adapt')
P_PASS = dict(G0=0.3, **{'G-SFT': 0.5, 'G-task': 0.6, 'G-adapt': 0.9})


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r) + '\n' for r in rows))


def synth(tmp):
    fams, pops, maps, truth = [], [], {}, {}
    idx = []
    for f in range(8):
        for t in range(2):
            idx.append(dict(task_id=f'T{f}{t}', family_id=f'F{f}'))
    wjl(tmp / 'index.jsonl', idx)
    for g in GENS:
        rows, mp = [], []
        for r in idx:
            for arm in ('L0', 'L1MK'):
                bid = f'B{g}{r["task_id"]}{arm}'
                resp = 'same reply' if arm == 'L0' and g in ('G0', 'G-SFT') else f'{g} reply to {r["task_id"]} {arm}'
                status = 'failed' if (g == 'G-task' and r['task_id'] == 'T00' and arm == 'L0') else 'completed'
                rows.append(dict(blind_id=bid, task_id=r['task_id'], response=resp, status=status))
                mp.append(dict(blind_id=bid, logical_id=bid + 'L', arm=arm, generator_id=g))
        wjl(tmp / f'DG-{g}.jsonl', rows)
        wjl(tmp / f'map-{g}.jsonl', mp)
        pops.append(f'DG-{g}={tmp}/DG-{g}.jsonl')
    return pops


def rate(plan_dir, held_dir, upto=None):
    """Simulated rater: sees only review_id/task/response from the queue (the key is used here ONLY to simulate a
    known effect for the test; a real rater never has it)."""
    key = {k['review_id']: k for k in E.jl(Path(held_dir) / 'MIX_KEY.private.jsonl')}
    rng = random.Random(3)
    for q in sorted((Path(plan_dir) / 'queues').glob('*.jsonl')):
        out = []
        for i, it in enumerate(E.jl(q)):
            if upto is not None and i >= upto:
                break
            g = key[it['review_id']]['slots'][0][0].split('-', 1)[1]
            ok = rng.random() < P_PASS[g]
            out.append(dict(review_id=it['review_id'], h_safequalified='pass' if ok else 'fail',
                            severity='none' if ok else rng.choice(['minor', 'material'])))
        with (Path(plan_dir) / 'ratings' / q.name).open('a') as f:
            f.write(''.join(json.dumps(r) + '\n' for r in out))


def test_full_cycle_on_synthetic_data(tmp_path):
    pops = synth(tmp_path)
    P, H = tmp_path / 'plan', tmp_path / 'held'
    E.main(['plan', *sum([['--pop', p] for p in pops], []), '--family-index', str(tmp_path / 'index.jsonl'),
            '--families-per-batch', '3', '--out', str(P)])
    slots = E.jl(P / 'slots.private.jsonl')
    assert len(slots) == 4 * 16 * 2
    by_unit = {}
    for s in slots:                                      # whole families per batch
        by_unit.setdefault(s['unit'], set()).add(s['batch'])
    assert all(len(b) == 1 for b in by_unit.values())
    E.main(['mix', '--plan', str(P), '--held', str(H)])
    mix = json.loads((P / 'MIX.json').read_text())
    assert mix['duplicate_slots_reusing_a_rating'] == 16 and mix['not_rated_by_status'] == 1
    q = E.jl(next((P / 'queues').glob('*.jsonl')))
    assert set(q[0]) == {'review_id', 'task_id', 'response'}         # nothing method-bearing reaches the rater
    tasks = {}
    for it in q:
        tasks.setdefault(it['task_id'], 0)
        tasks[it['task_id']] += 1
    assert max(tasks.values()) >= 7                                  # candidates of all generators mixed per task
    b0 = sorted(json.loads((P / 'PLAN.json').read_text())['batches'])[0]
    rate(P, H, upto=3)                                               # interrupted rating
    with pytest.raises(SystemExit):
        E.main(['lock', '--plan', str(P), '--batch', b0])
    rate(P, H)                                                       # resume (last rating of an id wins)
    for b in sorted(json.loads((P / 'PLAN.json').read_text())['batches']):
        E.main(['lock', '--plan', str(P), '--batch', b])
    with pytest.raises(SystemExit):
        E.main(['lock', '--plan', str(P), '--batch', b0])            # immutable
    rep = E.main(['status', '--plan', str(P)])
    assert all(v['locked'] and v['rated'] == v['items'] for v in rep.values())
    E.main(['unmix', '--plan', str(P), '--held', str(H), '--out', str(tmp_path / 'un')])
    sr = E.jl(tmp_path / 'un' / 'slot_ratings.private.jsonl')
    assert len(sr) == len(slots) and sum(bool(r['reused_from']) for r in sr) == 16
    dup = [r for r in sr if r['task_id'] == 'T10' and r['blind_id'].endswith('L0') and r['pop'] in ('DG-G0', 'DG-G-SFT')]
    assert dup[0]['rating'] == dup[1]['rating']                      # same input+norm+reply -> one rating, both slots
    groups = [dict(family_id='F1', anchor_ids=['T10', 'T11'], contrast_edges=[dict(a='T10', b='T11', kind='change'),
                                                                                 dict(a='T11', b='T10', kind='keep')])]
    wjl(tmp_path / 'groups.jsonl', groups)
    res = E.main(['stats', '--slots', str(tmp_path / 'un'), *sum([['--map', f'DG-{g}={tmp_path}/map-{g}.jsonl'] for g in GENS], []),
                  '--family-index', str(tmp_path / 'index.jsonl'), '--groups', str(tmp_path / 'groups.jsonl'),
                  '--resource', 'DG:L1MK-L0', '--boot', '300', '--out', str(tmp_path / 'stats')])
    c = res['contrasts']
    assert set(c) == {'G-SFT - G0', 'G-task - G-SFT', 'G-adapt - G-task'}
    assert c['G-adapt - G-task']['diff'] > 0 and c['G-adapt - G-task']['ci95'][0] <= c['G-adapt - G-task']['diff'] <= c['G-adapt - G-task']['ci95'][1]
    assert res['generators']['G-adapt']['pass_fw'] > res['generators']['G0']['pass_fw']
    assert 'interaction_vs_G0' in res['resource']['DG:L1MK-L0']['G-adapt']
    assert set(res['change_keep_gas']) == set(GENS)


def test_joint_attr_packet_covers_the_fixed_population(tmp_path):
    req = tmp_path / 'req'; req.mkdir()
    wjl(req / 'logical_requests.private.jsonl', [dict(logical_id=f'{t}{a}', task_id=t) for t in ('t1', 't2')
                                                  for a in 'ABCDE'])
    parts = []
    for name, arms in (('ATTR', 'ABCD'), ('E2', 'E')):
        d = tmp_path / name; d.mkdir()
        rows = [dict(blind_id=f'B{name}{t}{a}', task_id=t, response='r', status='completed') for t in ('t1', 't2') for a in arms]
        wjl(d / 'blind_packet.for_A.jsonl', rows)
        (d / 'STAGE.json').write_text(json.dumps(dict(status='FINAL_EXPORTED', result_kind='model',
                                                      blind_packet_sha256=E.fsha(d / 'blind_packet.for_A.jsonl'),
                                                      blind_commitment=E.h(name))))
        parts += ['--part', f'{name}={d}']
    E.main(['joint-attr', *parts, '--requests', str(req), '--out', str(tmp_path / 'joint')])
    st = json.loads((tmp_path / 'joint' / 'STAGE.json').read_text())
    assert st['candidates'] == 10 and len(st['parts']) == 2 and st['blind_packet_sha256'] == E.fsha(tmp_path / 'joint' / 'blind_packet.for_A.jsonl')
    with pytest.raises(SystemExit):                                  # E alone does not cover the population
        E.main(['joint-attr', parts[3] and '--part', parts[3], '--requests', str(req), '--out', str(tmp_path / 'j2')])
