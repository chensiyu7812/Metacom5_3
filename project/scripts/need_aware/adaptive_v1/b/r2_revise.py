"""Apply A's exact-parent supervision revisions to a sealed R2 view -> a NEW R2 view (CPU only; old views unchanged).

  python r2_revise.py --base <train_r2_core> --a-integration <supervision_integration17> --a-fm <fm_pairs13> \
      --a-feedback <feedback_review8> [--no-semantic] --out <train_r2_core_rev17>

Operations (every one bound to A's sealed parent/replacement row hashes; any mismatch refuses the whole build):
  replace      exact parent (fit_id + row sha without the R2 bookkeeping origin keys) -> A replacement row, same split.
  exclude      positive dependency with chosen_admission rejected (exclude_unchanged_positive).
  hold         positive dependency with chosen_admission unknown (hold_positive_pending_repair): out of this view.
  pair_review  confirmed positive whose own pair is not reviewed: ranking use removed; the row is dropped when its
               (messages, chosen) NLL is already carried by a kept row (same chosen NLL counted once).
  derived      every row derived from a replaced/excluded/held parent: notes/protect rows with base_fit_id of an
               excluded/held positive are dropped; derived rows of a replaced FM parent follow its new pair_mask;
               notes rows of a replaced write target's task are dropped (their notes were rendered from the wrong
               claims; re-rendering from the corrected target is a separate, recorded follow-up).
  add          new skill rows (dedupe by fit_id and by messages+chosen+rejected).
  group        exact old group sha -> A replacement group (edge masks), train/val placement unchanged.
The trainer's own compile (validate_fit, edges, reader contract) must accept the result. Not a training approval."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import _common as X  # noqa: F401  (sys.path for metacom_pm)
from _common import C
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.data.contracts import digest

BOOKKEEPING = ('source_group', 'r2_core_source')
SEM_SOURCES = ('sem:semantic_request', 'sem:semantic_write', 'sem:notes_conditioned')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify_seal(root):
    root = Path(root)
    seal = json.loads((root / 'SEAL.json').read_text())
    files = seal['files'] if 'files' in seal else seal          # both A seal layouts: {files: {name: {sha256}}} | {name: sha}
    for name, meta in files.items():
        if fsha(root / name) != (meta['sha256'] if isinstance(meta, dict) else meta):
            raise SystemExit('A package changed after its seal: %s/%s' % (root, name))
    return fsha(root / 'SEAL.json')


def bare(row):
    """The row as A hashed it: R2 bookkeeping keys removed from origin."""
    return dict(row, origin={k: v for k, v in row['origin'].items() if k not in BOOKKEEPING})


def io_key(r):
    return digest([r['messages'], r['chosen'], r['rejected']])


def build(base, integ, fm, fb, *, no_semantic=False):
    base = Path(base)
    seals = {str(p): verify_seal(p) for p in (integ, fm, fb)}
    split_of, rows = {}, []
    for split, f in (('train', 'fit'), ('val', 'val')):
        for r in jl(base / f'{f}.private.jsonl'):
            split_of[r['fit_id']] = split
            rows.append(r)
    by_id = {r['fit_id']: r for r in rows}
    new_rows = {r['fit_id']: r for r in jl(Path(integ) / 'fit.private.jsonl')}
    ledger, drop, edit = [], {}, {}

    def log(op, fid, why, old=None, new=None, **kw):
        ledger.append(dict(op=op, fit_id=fid, reason=why, task_id=(old or new or {}).get('task_id'),
                           family_id=(old or new or {}).get('family_id'), split=split_of.get(fid),
                           input_sha256=digest((old or new)['messages']) if (old or new) else None,
                           old_target_sha256=digest([old['chosen'], old['rejected'], old['pair_mask']]) if old else None,
                           new_target_sha256=digest([new['chosen'], new['rejected'], new['pair_mask']]) if new else None,
                           **kw))

    # ---- exact-parent replacements (FM + semantic write)
    links = [dict(l, kind='fm') for l in jl(Path(fm) / 'replacement_links.private.jsonl')] + \
            [dict(l, kind='write') for l in jl(Path(fb) / 'replacement_links.private.jsonl')]
    replaced, write_tasks, fm_pairmask = {}, set(), {}
    for l in links:
        old = by_id.get(l['parent_fit_id'])
        new = new_rows.get(l['replacement_fit_id'])
        if old is None or new is None:
            raise SystemExit('replacement link names a row that is not present: ' + l['parent_fit_id'])
        if digest(bare(old)) != l['parent_row_sha256'] or digest(new) != l['replacement_row_sha256']:
            raise SystemExit('replacement link hash mismatch: ' + l['parent_fit_id'])
        if old['task_id'] != new['task_id'] or old['family_id'] != new['family_id'] or old['messages'] != new['messages']:
            raise SystemExit('replacement does not keep the parent input: ' + l['parent_fit_id'])
        rep = dict(new, origin=dict(new['origin'], **{k: old['origin'][k] for k in BOOKKEEPING if k in old['origin']},
                                    r2_revision='replaces ' + old['fit_id']))
        replaced[old['fit_id']] = rep
        split_of[rep['fit_id']] = split_of[old['fit_id']]
        log('replace', old['fit_id'], 'A exact-parent %s replacement (%s)' % (l['kind'], l.get('relation_id') or
            new.get('quality_review_id')), old=old, new=rep, replacement_fit_id=rep['fit_id'])
        if l['kind'] == 'write':
            write_tasks.add(old['task_id'])
        else:
            fm_pairmask[old['fit_id']] = rep['pair_mask']
    # ---- positive dependencies
    deps = jl(Path(fm) / 'positive_dependencies.private.jsonl')
    excluded, review_only = set(), set()
    for d in deps:
        r = by_id.get(d['fit_id'])
        if r is None or digest(bare(r)) != d['row_sha256']:
            raise SystemExit('positive dependency hash mismatch: ' + d['fit_id'])
        if d['fit_id'] in replaced:
            continue
        if d['action'] == 'exclude_unchanged_positive':
            excluded.add(d['fit_id']); drop[d['fit_id']] = ('exclude', 'chosen rejected by A review ' + d['review_id'])
        elif d['action'] == 'hold_positive_pending_repair':
            excluded.add(d['fit_id']); drop[d['fit_id']] = ('hold', 'chosen unknown in A review %s; held pending repair'
                                                              % d['review_id'])
        elif d['action'] == 'positive_confirmed_pair_requires_its_own_review':
            review_only.add(d['fit_id'])
        else:
            raise SystemExit('unknown dependency action: ' + d['action'])
    # ---- derived rows
    for r in rows:
        b = r['origin'].get('base_fit_id')
        if b in excluded and r['fit_id'] not in drop:
            drop[r['fit_id']] = ('derived', 'derived from %s positive %s' % (drop[b][0], b))
        elif b in fm_pairmask and r['pair_mask'] and not fm_pairmask[b]:
            edit[r['fit_id']] = dict(pair_mask=False, rejected=[])
            log('derived_pair_mask', r['fit_id'], 'base %s replacement is SFT-only (pair not admitted)' % b, old=r,
                new=dict(r, pair_mask=False, rejected=[]))
        if r['task_id'] in write_tasks and r['origin'].get('r2_core_source') == 'sem:notes_conditioned' \
                and r['fit_id'] not in drop:
            drop[r['fit_id']] = ('derived', 'notes rendered from a replaced write target of task %s (re-render pending)'
                                 % r['task_id'])
    # ---- assemble
    out_rows, kept_nll = [], set()
    for r in rows:
        fid = r['fit_id']
        if fid in drop:
            log(drop[fid][0], fid, drop[fid][1], old=r); continue
        r = replaced.get(fid) or dict(r, **edit.get(fid, {}))
        out_rows.append(r)
    for r in out_rows:
        if r['fit_id'] not in review_only:
            kept_nll.add(digest([r['messages'], r['chosen']]))
    final = []
    for r in out_rows:
        if r['fit_id'] in review_only:
            old = r
            if digest([r['messages'], r['chosen']]) in kept_nll:
                log('pair_review', r['fit_id'], 'confirmed positive; pair needs its own review; NLL already carried',
                    old=old); continue
            r = dict(r, pair_mask=False, rejected=[])
            kept_nll.add(digest([r['messages'], r['chosen']]))
            log('pair_review', r['fit_id'], 'confirmed positive kept as SFT; pair needs its own review', old=old, new=r)
        final.append(r)
    # ---- new skill rows
    seen_id, seen_io = {r['fit_id'] for r in final}, {io_key(r) for r in final}
    rep_ids = {r['fit_id'] for r in replaced.values()}
    for r in new_rows.values():
        if r['fit_id'] in rep_ids:
            continue
        if r['task_type'] != 'skill':
            raise SystemExit('A row is neither a linked replacement nor a skill addition: ' + r['fit_id'])
        if r['fit_id'] in seen_id or io_key(r) in seen_io:
            log('add_duplicate_skipped', r['fit_id'], 'already present', new=r); continue
        split = {split_of.get(x['fit_id']) for x in final if x['family_id'] == r['family_id']} - {None}
        if len(split) > 1:
            raise SystemExit('family on both sides: ' + r['family_id'])
        split_of[r['fit_id']] = split.pop() if split else 'train'
        r = dict(r, origin=dict(r['origin'], r2_core_source='a:skill_execution5',
                                source_group=next((x['origin'].get('source_group') for x in final
                                                   if x['family_id'] == r['family_id']), r['family_id'])))
        final.append(r); seen_id.add(r['fit_id']); seen_io.add(io_key(r))
        log('add', r['fit_id'], 'A skill execution demonstration (AI teacher, independently reviewed)', new=r)
    if no_semantic:
        final = [r for r in final if r['origin'].get('r2_core_source') not in SEM_SOURCES]
    # ---- groups
    glinks = jl(Path(integ) / 'group_replacement_links.private.jsonl')
    gnew = {digest(g): g for g in jl(Path(integ) / 'group_replacements.private.jsonl')}
    groups = {}
    for name in ('groups', 'groups_val'):
        groups[name] = jl(base / f'{name}.private.jsonl')
    gops = []
    for l in glinks:
        hit = [(n, i) for n, gs in groups.items() for i, g in enumerate(gs) if digest(g) == l['old_group_sha256']]
        if len(hit) != 1 or l['new_group_sha256'] not in gnew:
            raise SystemExit('group replacement does not bind exactly one old group: ' + l['family_id'])
        n, i = hit[0]
        groups[n][i] = gnew[l['new_group_sha256']]
        gops.append(dict(op='group_replace', family_id=l['family_id'], split=n, old_group_sha256=l['old_group_sha256'],
                         new_group_sha256=l['new_group_sha256'], masked_edges=l['masked_edges']))
    train = [r for r in final if split_of[r['fit_id']] == 'train']
    val = [r for r in final if split_of[r['fit_id']] == 'val']
    fams_train = {r['family_id'] for r in train}
    if fams_train & {r['family_id'] for r in val}:
        raise SystemExit('a family reached both splits')
    return dict(train=train, val=val, groups=groups['groups'], groups_val=groups['groups_val'], ledger=ledger + gops,
                seals=seals, write_tasks=sorted(write_tasks))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base', required=True)
    ap.add_argument('--a-integration', required=True)
    ap.add_argument('--a-fm', required=True)
    ap.add_argument('--a-feedback', required=True)
    ap.add_argument('--no-semantic', action='store_true', help='matched control view (drops request/write/notes rows)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('output exists; views are immutable')
    base = Path(a.base)
    res = build(base, a.a_integration, a.a_fm, a.a_feedback, no_semantic=a.no_semantic)
    out.mkdir(parents=True)
    forbidden = set((base / 'forbidden_families.private.txt').read_text().split())
    for r in res['train'] + res['val']:
        C.validate_fit(r, forbidden_families=forbidden)
    _, _, edges, summ = G.compile_data(res['train'], res['groups'], forbidden_families=forbidden)
    wjl(out / 'fit.private.jsonl', res['train']); wjl(out / 'val.private.jsonl', res['val'])
    wjl(out / 'groups.private.jsonl', res['groups']); wjl(out / 'groups_val.private.jsonl', res['groups_val'])
    wjl(out / 'REVISION_LEDGER.private.jsonl', res['ledger'])
    (out / 'forbidden_families.private.txt').write_text((base / 'forbidden_families.private.txt').read_text())
    base_pkg = json.loads((base / 'TRAIN_PACKAGE.json').read_text())
    comp = {s: dict(Counter(r['task_type'] for r in rs)) for s, rs in (('train', res['train']), ('val', res['val']))}
    pkg = dict(protocol=base_pkg['protocol'] + '+a-rev17', status='CANDIDATE_NOT_APPROVED (training needs its own '
               'approval bound to a run plan)', base=dict(path=str(base), seal_sha256=fsha(base / 'SEAL.json'),
                                                         fit_sha256=fsha(base / 'fit.private.jsonl')),
               a_packages=res['seals'], operations=dict(Counter(x['op'] for x in res['ledger'])),
               rows=dict(train=len(res['train']), val=len(res['val']), base_train=base_pkg['rows']['train'],
                         base_val=base_pkg['rows']['val']),
               families=dict(train=len({r['family_id'] for r in res['train']}),
                             val=len({r['family_id'] for r in res['val']})),
               composition=comp, trainer_compile=summ, edges=dict(Counter(e['kind'] for e in edges)),
               notes_rerender_pending=dict(tasks=res['write_tasks'],
                                           why='notes of a replaced write target are dropped, not re-rendered'),
               no_semantic=a.no_semantic,
               files={p.name: fsha(p) for p in sorted(out.glob('*.private.*'))})
    (out / 'TRAIN_PACKAGE.json').write_text(json.dumps(pkg, indent=1, sort_keys=True))
    print(json.dumps({k: pkg[k] for k in ('operations', 'rows', 'families', 'edges')}, indent=1))


if __name__ == '__main__':
    main()
