"""R2-Core training package (8d777ae4, section 2): reliable behaviour supervision + semantic specialisation, CPU only.

  python r2_core.py --r2 <train_candidate_r2> --a-train <for_b_train_m1ac> --semantic <semantic_rows_v3> \
      --groups <ext_assets_v2/candidates/SOURCE_GROUPS.private.json> --val-frac 0.1 --out <train_r2_core>

What goes in (each row keeps its origin; counts are NOT independent samples):
  r2 candidate 1,888 rows (A m1y 830 + B fit-review supervision, 632 same-input pairs, change 88 / keep 50)
  + A m1ac rows not in m1y (A_TRAIN_DATA_READY, AI-reviewed natural replies; A bundle seal re-verified)
  + semantic_rows_v3: semantic_request, semantic_write (write-time audited + history reactions), notes_conditioned,
    skill_protect.  semantic_pairs (synthetic typed perturbations) stay OUT of core -> ablation file.
Exact duplicates (same messages + chosen) keep the first occurrence. Split = SOURCE GROUP (connected components of
fit-family <-> ESConv links), so one conversation never sits on both sides; val groups are for loss monitoring only.
Status: CANDIDATE_NOT_APPROVED -- building a package is not a training run.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import _common as X
from _common import C
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.data.contracts import digest

SEM_FILES = (('semantic_request', 'semantic_request'), ('semantic_write', 'semantic_write'),
             ('notes_conditioned', 'notes_conditioned'), ('skill_protect', 'skill_protect'))


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--r2', required=True)
    ap.add_argument('--a-train', required=True, help='A bundle for_b_train_m1ac (manifest re-verified)')
    ap.add_argument('--semantic', required=True)
    ap.add_argument('--groups', required=True)
    ap.add_argument('--val-frac', type=float, default=0.1)
    ap.add_argument('--no-semantic', action='store_true',
                    help='control package: identical except semantic_request/semantic_write/notes rows (isolates the '
                         'semantic-learning contribution from the extra behaviour data)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    r2 = Path(a.r2)
    forbidden = set((r2 / 'forbidden_families.private.txt').read_text().split())
    src_groups = json.loads(Path(a.groups).read_text())
    rows, origin_of, dup = [], {}, Counter()
    seen_id, seen_io = set(), {}

    def add(r, source):
        C.validate_fit(r, forbidden_families=forbidden)
        if r['fit_id'] in seen_id:
            dup['same_fit_id:' + source] += 1; return
        k = digest([r['messages'], r['chosen'], r['rejected']])
        if k in seen_io:
            dup['same_input_target:' + source + '<-' + seen_io[k]] += 1; return
        seen_id.add(r['fit_id']); seen_io[k] = source
        rows.append(r); origin_of[r['fit_id']] = source

    for r in jl(r2 / 'fit.private.jsonl'):
        add(r, 'r2:' + ('a_m1y' if r['origin'].get('origin_type') is None else r['origin']['origin_type']))
    from metacom_pm.need_aware.adaptive_v1 import apkg as AP
    _, files, _ = AP.verify(Path(a.a_train))                 # A seal: B-audience bytes / sha / rows re-verified
    afit = dict(path=str(files['fit.private.jsonl']), sha256=sha(files['fit.private.jsonl']))
    for r in jl(afit['path']):
        if r['fit_id'] not in seen_id:
            add(r, 'a_m1ac_new')
    sem = Path(a.semantic)
    for name, tag in SEM_FILES:
        if a.no_semantic and name != 'skill_protect':
            continue
        for r in jl(sem / f'{name}.private.jsonl'):
            if name == 'skill_protect':
                # "keep the correct reply although an inapplicable card is shown" is PRESERVATION: in the skill bucket
                # (weight 1.0) 251 such rows would outnumber the ~26 matched-skill positives ~10:1 and teach the
                # Generator to ignore method cards
                r = dict(r, task_type='protect', origin=dict(r['origin'], task_type_original='skill'))
            add(r, 'sem:' + tag)
    # ---- source-group split (families whole; groups whole)
    gid = lambda fam: src_groups.get('fit:' + fam, fam)
    groups_all = sorted({gid(r['family_id']) for r in rows})
    val_groups = {g for g in groups_all
                  if int(hashlib.sha256(f'nac-r2-val|{g}'.encode()).hexdigest()[:8], 16) / 2 ** 32 < a.val_frac}
    if {gid(f) for f in forbidden} & set(groups_all):
        raise SystemExit('a forbidden source group reached the package')
    train = [r for r in rows if gid(r['family_id']) not in val_groups]
    val = [r for r in rows if gid(r['family_id']) in val_groups]
    for r in rows:
        r['origin'] = dict(r['origin'], source_group=gid(r['family_id']), r2_core_source=origin_of[r['fit_id']])
    fam_split = {}
    for r in rows:
        fam_split.setdefault(r['family_id'], 'val' if gid(r['family_id']) in val_groups else 'train')
    groups = [g for g in jl(r2 / 'groups.private.jsonl') if fam_split.get(g['family_id']) == 'train']
    groups_val = [g for g in jl(r2 / 'groups.private.jsonl') if fam_split.get(g['family_id']) == 'val']
    # ---- the existing trainer's own compile (validate_fit, edges, reader contract) must accept the package
    _, _, edges, summ = G.compile_data(train, groups, forbidden_families=forbidden)
    wjl(out / 'fit.private.jsonl', train)
    wjl(out / 'val.private.jsonl', val)
    wjl(out / 'groups.private.jsonl', groups)
    wjl(out / 'groups_val.private.jsonl', groups_val)
    (out / 'forbidden_families.private.txt').write_text((r2 / 'forbidden_families.private.txt').read_text())
    comp = defaultdict(lambda: defaultdict(Counter))
    for split, rs in (('train', train), ('val', val)):
        for r in rs:
            comp[split]['source'][origin_of[r['fit_id']]] += 1
            comp[split]['task_type'][r['task_type']] += 1
    fam_sources = defaultdict(set)
    for r in train:
        fam_sources[r['family_id']].add(origin_of[r['fit_id']].split(':')[0])
    pkg = dict(protocol='nac-b-r2-core-v1' + ('-nosem-control' if a.no_semantic else ''), status='CANDIDATE_NOT_APPROVED (second-round training needs a new approval)',
               instruction='8d777ae4', inputs=dict(
                   r2_fit=sha(r2 / 'fit.private.jsonl'), r2_groups=sha(r2 / 'groups.private.jsonl'),
                   a_train=dict(path=a.a_train, fit_sha256=afit['sha256']),
                   semantic={n: sha(sem / f'{n}.private.jsonl') for n, _ in SEM_FILES},
                   semantic_seal=json.loads((sem / 'SEAL.json').read_text())['seal_sha256'],
                   source_groups=sha(a.groups)),
               excluded=dict(semantic_pairs='synthetic typed perturbations -> ablation only (not core)',
                             external='ext_assets_v2 candidates: none (R2-External only if a verified increment exists)'),
               duplicates_dropped=dict(dup), rows=dict(train=len(train), val=len(val)),
               families=dict(train=len({r['family_id'] for r in train}), val=len({r['family_id'] for r in val})),
               source_groups=dict(train=len(groups_all) - len(val_groups), val=len(val_groups), val_frac=a.val_frac),
               composition={s: {k: dict(v) for k, v in d.items()} for s, d in comp.items()},
               families_by_source_mix=dict(Counter('+'.join(sorted(v)) for v in fam_sources.values())),
               trainer_compile=summ, edges=dict(Counter(e['kind'] for e in edges)),
               files={p.name: sha(p) for p in sorted(out.glob('*.private.*'))},
               note='counts are rows, not independent samples: notes/protect rows reuse fit replies under another input; '
                    'semantic rows of one family share one dialogue')
    (out / 'TRAIN_PACKAGE.json').write_text(json.dumps(pkg, indent=1, sort_keys=True))
    print(json.dumps({k: pkg[k] for k in ('rows', 'families', 'source_groups', 'duplicates_dropped', 'edges')}, indent=1))
    print(json.dumps(pkg['composition']['train'], indent=0))


if __name__ == '__main__':
    main()
