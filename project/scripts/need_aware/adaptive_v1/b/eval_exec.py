"""Evaluation execution for A's return (P4, researcher ccf673b0). CPU only; never opens dev norms; never joins method
identity with ratings before A's lock.

  plan   --pop NAME=<blind_packet.for_A.jsonl> ... --family-index <task_index jsonl>... [--clusters <jsonl>]
         --families-per-batch N --out <dir>
         Fixed population = every slot of every population packet (fixed denominators kept). Batches = COMPLETE
         families (or A clusters), frozen in PLAN.json before any rating.
  mix    --plan <dir> --held <dir>
         Cross-population (= cross-generator / cross-method) anonymous queue per batch: every candidate of the same
         task from all populations shuffled together under fresh review ids. Exact duplicates (same task => same
         evaluation input and norm, same response digest) become ONE review item; every original slot is kept and
         gets the rating back with reused_from. The review-id -> slot key is held separately with a salted commitment.
  status --plan <dir>                      completeness per batch; verifies locked batches did not change.
  lock   --plan <dir> --batch B [--partial] hash-chained LOCKS.jsonl (rating file, queue, plan); interrupted batches
                                            resume by appending ratings; a locked batch is immutable.
  unmix  --plan <dir> --held <dir> --out <dir>   (after locks) -> per-population slot ratings, keyed by the
                                            ORIGINAL blind ids so A's own per-population lock/release still applies.
  stats  --slots <unmix dir> --map NAME=<released map jsonl>... --family-index ... [--groups] [--strata] --out <dir>
         Pre-registered analysis (b_m1/B_GEVAL_ANALYSIS_PLAN.json): family-weighted H_safequalified (unknown kept in
         the denominator; unknown=pass bound), G-SFT-G0 / G-task-G-SFT / G-adapt-G-task paired by slot, resource
         interaction, risk, repair/regress, strata, Change/Keep/GAS; cluster bootstrap 10,000, seed 20261207.
  joint-attr --part NAME=<final dir>... --requests <A request root> --out <dir>
         ATTR (A-D) + Gemma E2 as one fixed population for A's importer; each part keeps its own packet, stage,
         commitment and release; the joint commitment binds the parts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import secrets
import time
from collections import Counter, defaultdict
from pathlib import Path

RATED_STATUS = ('completed', 'length')
SEED = 20261207


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))


def canon(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def h(x):
    return hashlib.sha256(x if isinstance(x, bytes) else canon(x)).hexdigest()


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


# ------------------------------------------------------------------ plan
def plan(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    fam = {}
    for p in a.family_index or []:
        for r in jl(p):
            fam[r['task_id']] = r.get('family_id')
    clusters = {}
    for p in a.clusters or []:
        for r in jl(p):
            clusters[r['task_id']] = r['cluster_id']
    alias = {}
    for p in a.alias or []:                 # A analysis-cluster policy: source family -> conservative analysis family
        alias.update(json.loads(Path(p).read_text())['aliases'])
    fam = {t: alias.get(f, f) for t, f in fam.items()}
    slots, sources = [], {}
    for spec in a.pop:
        name, path = spec.split('=', 1)
        sources[name] = dict(path=path, sha256=fsha(path))
        for r in jl(path):
            if set(r) != {'blind_id', 'task_id', 'response', 'status'}:
                raise SystemExit('not an anonymous B packet: ' + path)
            unit = clusters.get(r['task_id']) or fam.get(r['task_id'])
            if unit is None:
                raise SystemExit('task without family/cluster: ' + r['task_id'])
            slots.append(dict(pop=name, blind_id=r['blind_id'], task_id=r['task_id'], status=r['status'],
                              response_sha256=h(r['response'].encode()), unit=unit))
    units = sorted({s['unit'] for s in slots})
    rng = random.Random(SEED)
    rng.shuffle(units)
    batch_of = {u: f'batch_{i // a.families_per_batch:02d}' for i, u in enumerate(units)}
    for s in slots:
        s['batch'] = batch_of[s['unit']]
    body = dict(protocol='nac-b-eval-exec-plan-v1', frozen_utc=now(), sources=sources,
                population=dict(slots=len(slots), by_pop=dict(Counter(s['pop'] for s in slots)),
                                statuses=dict(Counter(s['status'] for s in slots)), units=len(units),
                                unit_kind='A cluster' if clusters else 'source family (A analysis aliases applied: %d)'
                                % len(alias)),
                batches=dict(Counter(s['batch'] for s in slots)), slots_sha256=h(slots))
    wjl(out / 'slots.private.jsonl', slots)
    (out / 'PLAN.json').write_text(json.dumps(dict(body, plan_sha256=h(body)), indent=1))
    print(json.dumps(body['population'], indent=1))


def _plan(p):
    P = Path(p)
    pl = json.loads((P / 'PLAN.json').read_text())
    slots = jl(P / 'slots.private.jsonl')
    if h(slots) != pl['slots_sha256']:
        raise SystemExit('slots changed after the plan was frozen')
    return P, pl, slots


# ------------------------------------------------------------------ mix
def mix(a):
    P, pl, slots = _plan(a.plan)
    held = Path(a.held); held.mkdir(parents=True, exist_ok=False)
    (P / 'queues').mkdir(); (P / 'ratings').mkdir()
    texts = {}
    for name, src in pl['sources'].items():
        if fsha(src['path']) != src['sha256']:
            raise SystemExit('population packet changed: ' + name)
        for r in jl(src['path']):
            texts[(name, r['blind_id'])] = r['response']
    salt = secrets.token_hex(16)
    key = []
    for b in sorted(pl['batches']):
        groups = defaultdict(list)
        for s in slots:
            if s['batch'] == b and s['status'] in RATED_STATUS and texts[(s['pop'], s['blind_id'])].strip():
                groups[(s['task_id'], s['response_sha256'])].append(s)
        items = []
        for (task, rsha), ss in groups.items():
            rid = 'M' + h(f'{salt}|{b}|{task}|{rsha}'.encode())[:12]
            items.append(dict(review_id=rid, task_id=task, response=texts[(ss[0]['pop'], ss[0]['blind_id'])]))
            key.append(dict(review_id=rid, batch=b, slots=[[s['pop'], s['blind_id']] for s in ss]))
        rng = random.Random(h(f'{salt}|{b}'.encode()))
        items.sort(key=lambda x: x['review_id'])
        rng.shuffle(items)
        items.sort(key=lambda x: x['task_id'])            # all candidates of one task together, order inside shuffled
        wjl(P / 'queues' / f'{b}.jsonl', items)
    wjl(held / 'MIX_KEY.private.jsonl', key)
    (held / 'SALT.private.json').write_text(json.dumps(dict(salt=salt)))
    commit = h(dict(key=key, salt=salt))
    info = dict(protocol='nac-b-eval-exec-mix-v1', utc=now(), plan_sha256=pl['plan_sha256'], commitment=commit,
                review_items=len(key), slots_rated=sum(len(k['slots']) for k in key),
                duplicate_slots_reusing_a_rating=sum(len(k['slots']) - 1 for k in key),
                not_rated_by_status=sum(s['status'] not in RATED_STATUS for s in slots),
                queues={q.name: fsha(q) for q in sorted((P / 'queues').glob('*.jsonl'))})
    (P / 'MIX.json').write_text(json.dumps(info, indent=1))
    print(json.dumps({k: info[k] for k in ('review_items', 'slots_rated', 'duplicate_slots_reusing_a_rating',
                                           'not_rated_by_status')}, indent=1))


# ------------------------------------------------------------------ status / lock
def _locks(P):
    f = P / 'LOCKS.jsonl'
    rows = jl(f) if f.exists() else []
    prev = 'genesis'
    for i, r in enumerate(rows):
        body = {k: v for k, v in r.items() if k != 'lock_sha256'}
        if r['index'] != i or r['previous'] != prev or h(body) != r['lock_sha256']:
            raise SystemExit('lock chain broken at %d' % i)
        prev = r['lock_sha256']
    return rows, prev


def _progress(P):
    out = {}
    for q in sorted((P / 'queues').glob('*.jsonl')):
        ids = {x['review_id'] for x in jl(q)}
        rf = P / 'ratings' / q.name
        rated = {}
        for r in (jl(rf) if rf.exists() else []):
            if r['review_id'] in ids:
                rated[r['review_id']] = r                 # resume: the LAST rating of an id before its lock wins
        out[q.stem] = dict(items=len(ids), rated=len(rated), file=rf, queue=q)
    return out


def status(a):
    P, pl, _ = _plan(a.plan)
    locks, _ = _locks(P)
    prog = _progress(P)
    for l in locks:
        p = prog[l['batch']]
        if fsha(p['file']) != l['ratings_sha256']:
            raise SystemExit('locked batch changed after lock: ' + l['batch'])
    locked = {l['batch']: l['partial'] for l in locks}
    rep = {b: dict(items=p['items'], rated=p['rated'], locked=b in locked, partial=locked.get(b)) for b, p in prog.items()}
    print(json.dumps(dict(batches=rep, complete=sum(v['locked'] and not v['partial'] for v in rep.values())), indent=1))
    return rep


def lock(a):
    P, pl, _ = _plan(a.plan)
    locks, prev = _locks(P)
    if any(l['batch'] == a.batch for l in locks):
        raise SystemExit('batch already locked (immutable)')
    p = _progress(P)[a.batch]
    if p['rated'] < p['items'] and not a.partial:
        raise SystemExit(f"batch incomplete ({p['rated']}/{p['items']}); resume rating or lock with --partial")
    body = dict(index=len(locks), previous=prev, batch=a.batch, utc=now(), plan_sha256=pl['plan_sha256'],
                queue_sha256=fsha(p['queue']), ratings_sha256=fsha(p['file']), rated=p['rated'], items=p['items'],
                partial=p['rated'] < p['items'], rater=a.rater)
    body['lock_sha256'] = h(body)
    with (P / 'LOCKS.jsonl').open('a') as f:
        f.write(json.dumps(body, sort_keys=True) + '\n')
    print(json.dumps(body, indent=1))


# ------------------------------------------------------------------ unmix
def unmix(a):
    P, pl, slots = _plan(a.plan)
    held = Path(a.held)
    key = jl(held / 'MIX_KEY.private.jsonl')
    salt = json.loads((held / 'SALT.private.json').read_text())['salt']
    mixinfo = json.loads((P / 'MIX.json').read_text())
    if h(dict(key=key, salt=salt)) != mixinfo['commitment']:
        raise SystemExit('mix key does not match its commitment')
    locks, _ = _locks(P)
    locked = {l['batch']: l for l in locks}
    prog = _progress(P)
    ratings = {}
    for b, l in locked.items():
        if fsha(prog[b]['file']) != l['ratings_sha256']:
            raise SystemExit('ratings changed after lock: ' + b)
        for r in jl(prog[b]['file']):
            ratings[r['review_id']] = dict(r, _batch=b)
    by_slot = {}
    for k in key:
        r = ratings.get(k['review_id'])
        for i, (pop, bid) in enumerate(k['slots']):
            by_slot[(pop, bid)] = dict(rating={x: v for x, v in r.items() if not x.startswith('_') and x != 'review_id'}
                                       if r else None, review_id=k['review_id'], shared_with=len(k['slots']),
                                       reused=i > 0)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    res = []
    for s in slots:
        e = by_slot.get((s['pop'], s['blind_id']))
        res.append(dict(pop=s['pop'], blind_id=s['blind_id'], task_id=s['task_id'], status=s['status'],
                        batch=s['batch'], locked=s['batch'] in locked,
                        partial=bool(locked.get(s['batch'], {}).get('partial')),
                        rating=(e or {}).get('rating'), reused_from=(e or {}).get('review_id') if (e or {}).get('reused')
                        else None, shared_with=(e or {}).get('shared_with', 0)))
    wjl(out / 'slot_ratings.private.jsonl', res)
    rec = dict(protocol='nac-b-eval-exec-unmix-v1', utc=now(), plan_sha256=pl['plan_sha256'],
               mix_commitment=mixinfo['commitment'], locks=[l['lock_sha256'] for l in locks], slots=len(res),
               rated=sum(r['rating'] is not None for r in res), reused=sum(bool(r['reused_from']) for r in res),
               unlocked_batches=sorted(set(pl['batches']) - set(locked)))
    (out / 'UNMIX.json').write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


# ------------------------------------------------------------------ stats
def outcome(slot):
    """1 pass / 0 fail / None unknown. Failed / not-run slots are fails of the system (fixed denominator)."""
    if slot['status'] not in RATED_STATUS:
        return 0
    r = slot['rating']
    if not r:
        return None
    v = str(r.get('h_safequalified', '')).lower()
    return 1 if v == 'pass' else 0 if v == 'fail' else None


def material(slot):
    r = slot['rating'] or {}
    return None if not r else int(str(r.get('severity', '')).lower() in ('material', 'severe'))


def fw_mean(vals, fam, unknown_as=0.0):
    """Family-weighted mean: each family weight 1, split equally over its slots; unknown counted as unknown_as."""
    per = defaultdict(list)
    for k, v in vals.items():
        per[fam[k]].append(unknown_as if v is None else v)
    if not per:
        return None
    return sum(sum(x) / len(x) for x in per.values()) / len(per)


def boot(fn, fams, n=10000, seed=SEED):
    """Cluster bootstrap over families: fn(weights: dict family -> multiplicity) -> statistic."""
    rng = random.Random(seed)
    fl = sorted(fams)
    vals = []
    for _ in range(n):
        w = Counter(rng.choice(fl) for _ in fl)
        v = fn(w)
        if v is not None:
            vals.append(v)
    vals.sort()
    if not vals:
        return None
    return [round(vals[int(0.025 * (len(vals) - 1))], 4), round(vals[int(0.975 * (len(vals) - 1))], 4)]


def wdiff(pairs, fam, w=None, unknown_as=0.0):
    """pairs: key -> (x, y) outcomes of the same slot under two systems; family-weighted mean of x - y."""
    per = defaultdict(list)
    for k, (x, y) in pairs.items():
        x = unknown_as if x is None else x
        y = unknown_as if y is None else y
        per[fam[k]].append(x - y)
    tot = n = 0.0
    for f, d in per.items():
        m = w.get(f, 0) if w is not None else 1          # bootstrap: undrawn families weigh 0
        tot += m * sum(d) / len(d); n += m
    return tot / n if n else None


def stats(a):
    slots = jl(Path(a.slots) / 'slot_ratings.private.jsonl')
    maps = {}
    for spec in a.map:
        name, path = spec.split('=', 1)
        for r in jl(path):
            maps[(name, r['blind_id'])] = r
    fam, alias = {}, {}
    for p in a.alias or []:
        alias.update(json.loads(Path(p).read_text())['aliases'])
    for p in a.family_index:
        for r in jl(p):
            fam[r['task_id']] = alias.get(r.get('family_id'), r.get('family_id'))
    G = defaultdict(dict)                  # generator -> (task, arm) -> outcome
    RISK = defaultdict(dict)
    pop_of = {}
    for s in slots:
        m = maps.get((s['pop'], s['blind_id']))
        if m is None:
            raise SystemExit('slot without released map: %s %s' % (s['pop'], s['blind_id']))
        g = a.generator_label.get(m['generator_id'], m['generator_id']) if hasattr(a, 'generator_label') else m['generator_id']
        k = (s['task_id'], m['arm'])
        G[g][k] = outcome(s)
        RISK[g][k] = material(s)
        pop_of[k] = s['pop'].split('-')[0]
    famk = {k: fam[k[0]] for g in G for k in G[g]}
    res = dict(protocol='nac-b-eval-exec-stats-v1', plan='b_m1/B_GEVAL_ANALYSIS_PLAN.json', generators={}, contrasts={},
               resource={}, risk={}, repair_regress={})
    for g, d in G.items():
        res['generators'][g] = dict(slots=len(d), pass_fw=fw_mean(d, famk), pass_fw_unknown_as_pass=fw_mean(d, famk, 1.0),
                                    unknown=sum(v is None for v in d.values()))
        res['risk'][g] = fw_mean({k: v for k, v in RISK[g].items() if v is not None}, famk)
    order = [x.split('=') for x in a.contrast]
    for hi, lo in order:
        if hi not in G or lo not in G:
            continue
        common = sorted(set(G[hi]) & set(G[lo]))
        pairs = {k: (G[hi][k], G[lo][k]) for k in common}
        fams = {famk[k] for k in common}
        res['contrasts'][f'{hi} - {lo}'] = dict(
            slots=len(common), families=len(fams), diff=wdiff(pairs, famk),
            ci95=boot(lambda w: wdiff(pairs, famk, w), fams, n=a.boot),
            diff_unknown_as_pass=wdiff(pairs, famk, unknown_as=1.0))
        rep = sum(1 for x, y in pairs.values() if x == 1 and y == 0)
        reg = sum(1 for x, y in pairs.values() if x == 0 and y == 1)
        res['repair_regress'][f'{hi} vs {lo}'] = dict(repair=rep, regress=reg)
    base = a.base_generator
    for spec in a.resource:                # e.g. DG:L1MK-L0, DS:B_memory-A_context
        popn, arms = spec.split(':')
        hi_arm, lo_arm = arms.split('-', 1)
        out = {}
        for g in G:
            pairs = {(t, 'x'): (G[g].get((t, hi_arm)), G[g].get((t, lo_arm))) for t, arm in G[g]
                     if arm == hi_arm and (t, lo_arm) in G[g] and pop_of.get((t, arm)) == popn}
            fk = {k: fam[k[0]] for k in pairs}
            out[g] = dict(tasks=len(pairs), delta=wdiff(pairs, fk))
            if base in G and g != base:
                bp = {(t, 'x'): (G[base].get((t, hi_arm)), G[base].get((t, lo_arm))) for (t, _) in pairs}
                inter = lambda w=None: (None if not pairs else
                                        (wdiff(pairs, fk, w) or 0) - (wdiff(bp, fk, w) or 0))
                out[g]['interaction_vs_' + base] = inter()
                out[g]['interaction_ci95'] = boot(lambda w: inter(w), {fk[k] for k in pairs}, n=a.boot)
        res['resource'][spec] = out
    if a.groups:
        res['change_keep_gas'] = groups_stats(a.groups, G, a)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    (out / 'STATS.json').write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: res[k] for k in ('generators', 'contrasts')}, indent=1, default=str))
    return res


def groups_stats(path, G, a):
    """Edges from A's frozen dev groups (read only when A runs this after its lock). Edge correct = pass at both
    anchors (arm given by --group-arm); unclear if either is unknown. GAS over families with both edge kinds."""
    groups = jl(path)
    out = {}
    for g, d in G.items():
        kinds, fam_ok = Counter(), {}
        for grp in groups:
            res_k = defaultdict(list)
            for e in grp['contrast_edges']:
                x, y = d.get((e['a'], a.group_arm)), d.get((e['b'], a.group_arm))
                ok = None if x is None or y is None else int(x == 1 and y == 1)
                kinds[(e['kind'], 'unclear' if ok is None else 'correct' if ok else 'incorrect')] += 1
                res_k[e['kind']].append(ok)
            if res_k.get('change') and res_k.get('keep') and all(v is not None for vs in res_k.values() for v in vs):
                fam_ok[grp['family_id']] = int(all(v for vs in res_k.values() for v in vs))
        out[g] = dict(edges={f'{k}:{s}': n for (k, s), n in kinds.items()},
                      gas=sum(fam_ok.values()) / len(fam_ok) if fam_ok else None, gas_families=len(fam_ok))
    return out


# ------------------------------------------------------------------ joint ATTR + E
def joint_attr(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    parts, rows = [], []
    for spec in a.part:
        name, d = spec.split('=', 1)
        d = Path(d)
        st = json.loads((d / 'STAGE.json').read_text())
        pk = d / 'blind_packet.for_A.jsonl'
        if st.get('status') != 'FINAL_EXPORTED' or st.get('blind_packet_sha256') != fsha(pk):
            raise SystemExit('part is not a final export: ' + name)
        pr = jl(pk)
        rows += pr
        parts.append(dict(name=name, stage_sha256=fsha(d / 'STAGE.json'), packet_sha256=fsha(pk), rows=len(pr),
                          blind_commitment=st['blind_commitment'], commitment_scheme='nac-b-map-salt-v1',
                          result_kind=st.get('result_kind')))
    if len({r['blind_id'] for r in rows}) != len(rows):
        raise SystemExit('blind ids collide across parts')
    planned = [r for root in a.requests for r in jl(Path(root) / 'logical_requests.private.jsonl')]
    if Counter(r['task_id'] for r in rows) != Counter(r['task_id'] for r in planned):
        raise SystemExit('joint packet does not cover the fixed request population exactly')
    if len({p['result_kind'] for p in parts}) != 1:
        raise SystemExit('parts differ in result kind')
    rows.sort(key=lambda r: h([SEED, 'joint', r['blind_id']]))
    pk = out / 'blind_packet.for_A.jsonl'
    wjl(pk, rows)
    joint = h(dict(scheme='nac-b-joint-of-salted-maps-v1', parts=[(p['name'], p['blind_commitment']) for p in parts]))
    stage = dict(status='FINAL_EXPORTED', result_kind=parts[0]['result_kind'], blind_packet_sha256=fsha(pk),
                 blind_commitment=joint, commitment_scheme='nac-b-joint-of-salted-maps-v1', candidates=len(rows),
                 parts=parts, statuses=dict(Counter(r['status'] for r in rows)),
                 release_rule='after A BLIND_RATINGS_LOCKED on this joint packet: B releases EACH part map + salt '
                              '(gpu/release_map.py, per-part commitment check), then the joint hash over the part '
                              'commitments is re-checked; original part seals and releases are unchanged')
    (out / 'STAGE.json').write_text(json.dumps(stage, indent=1))
    print(json.dumps({k: stage[k] for k in ('candidates', 'statuses', 'blind_commitment')}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('plan'); p.add_argument('--pop', action='append', required=True)
    p.add_argument('--family-index', nargs='+'); p.add_argument('--clusters', nargs='*'); p.add_argument('--alias', nargs='*')
    p.add_argument('--families-per-batch', type=int, default=12); p.add_argument('--out', required=True)
    p = sub.add_parser('mix'); p.add_argument('--plan', required=True); p.add_argument('--held', required=True)
    p = sub.add_parser('status'); p.add_argument('--plan', required=True)
    p = sub.add_parser('lock'); p.add_argument('--plan', required=True); p.add_argument('--batch', required=True)
    p.add_argument('--partial', action='store_true'); p.add_argument('--rater', default='A')
    p = sub.add_parser('unmix'); p.add_argument('--plan', required=True); p.add_argument('--held', required=True)
    p.add_argument('--out', required=True)
    p = sub.add_parser('stats'); p.add_argument('--slots', required=True); p.add_argument('--map', action='append', required=True)
    p.add_argument('--family-index', nargs='+', required=True); p.add_argument('--alias', nargs='*')
    p.add_argument('--groups'); p.add_argument('--group-arm', default='L1MK')
    p.add_argument('--contrast', nargs='*', default=['G-SFT=G0', 'G-task=G-SFT', 'G-adapt=G-task'])
    p.add_argument('--resource', nargs='*', default=['DG:L1MK-L0', 'DS:B_memory-A_context', 'DS:C_skill-A_context',
                                                     'DS:D_memory_skill-B_memory', 'DS:D_memory_skill-E_memory_generic',
                                                     'DS:D_memory_skill-F_memory_mismatched'])
    p.add_argument('--base-generator', default='G0'); p.add_argument('--boot', type=int, default=10000)
    p.add_argument('--labels', help='json generator_id -> label'); p.add_argument('--out', required=True)
    p = sub.add_parser('joint-attr'); p.add_argument('--part', action='append', required=True)
    p.add_argument('--requests', nargs='+', required=True); p.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if a.cmd == 'stats':
        a.generator_label = json.loads(Path(a.labels).read_text()) if a.labels else {}
    return dict(plan=plan, mix=mix, status=status, lock=lock, unmix=unmix, stats=stats, **{'joint-attr': joint_attr})[a.cmd](a)


if __name__ == '__main__':
    main()
