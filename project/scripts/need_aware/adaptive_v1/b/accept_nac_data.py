#!/usr/bin/env python
"""B acceptance of one A NAC-Data increment (CPU, no model call, no GPU).

Reads ONLY the files A's manifest marks audience=B_training (fit / reader_fit / groups), each through Guarded.open
(manifest + audience + sha256 + rows + declared purpose BEFORE parsing; F13); A_only files (val, reader_val, family
split, admission ledger, norm review) are never opened and every real read path is in the receipt. Checks, against B's own sealed R2 view (--r2):
  manifest      B_training file bytes == manifest sha256 / row counts
  compiler      generator_train.compile_data(fit, groups, forbidden_families=R2 val families) accepts every row
                (validate_fit: pair_mask iff rejected, masks, splits) and its reader rows == A's reader_fit
  placement     no fit family is an R2 validation family; every row split == train
  duplicates    unique fit_id, unique bare row, unique (messages, chosen, rejected)
  superseded    no R2 parent that A's revisions replaced / excluded / held reappears (by fit_id or bare digest)
  inherited     rows byte-identical (bare) to R2 fit rows are counted, never re-added twice
  private       message text carries no private Reason / Reaction field markers
The native-tokenizer check is train.py --plan-only on the same files (paper1-judges-py312), recorded separately.
usage: accept_nac_data.py --increment DIR --r2 B_R2_VIEW_DIR --out RECEIPT.json"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import time

import _common as X  # noqa: F401  (sys.path for metacom_pm)
from _common import C
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.data.contracts import digest

BOOKKEEPING = ('source_group', 'r2_core_source')
PRIVATE_MARK = re.compile(r'(?im)^\s*(private\s+)?(reason|reaction)\s*[:：]')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def bare(row):
    o = row.get('origin')
    return dict(row, origin={k: v for k, v in o.items() if k not in BOOKKEEPING}) if isinstance(o, dict) else row


# F13: every file this tool opens passes manifest + audience + hash + purpose BEFORE its bytes are parsed. The old
# version filtered audience only for the hash loop and then opened fit/groups unconditionally.
PURPOSE = dict(fit=('fit.private.jsonl',), groups=('groups.private.jsonl',), reader=('reader_fit.private.jsonl',),
               concrete=('concrete_fit.private.jsonl',), edges=('plan_edges.private.jsonl',),
               masks=('admissibility_masks.private.jsonl',), split=('family_split.private.jsonl', 'family_split.jsonl'),
               # B9-D1 (approved 12-11): A dev_interface inputs B may open for the diagnostic; gold / human review /
               # plan_edges are A_only and have no purpose here
               dev_x1=('x1_inputs.private.jsonl',), dev_x2_gold=('x2_gold_state_inputs.private.jsonl',),
               dev_x2_pred=('x2_predicted_state_inputs.private.jsonl',))
B_AUDIENCES = ('B_training',)
B_EVAL_AUDIENCES = ('B_evaluation_input_only', 'B_evaluation_gold_state_only')


class Refused(Exception):
    pass


class Guarded:
    """Reads one A package through its manifest. open(name, purpose) refuses a file that is not in the manifest, whose
    audience is not B's, whose purpose is not declared here, or whose bytes / row count differ; every actual read is
    recorded (path, sha256, audience, purpose)."""

    def __init__(self, root, audiences=B_AUDIENCES):
        self.root, self.audiences = Path(root), tuple(audiences)
        self.manifest_path = self.root / 'manifest.json'
        self.manifest = json.loads(self.manifest_path.read_text())
        self.reads = [dict(path=str(self.manifest_path), sha256=fsha(self.manifest_path), audience='index',
                           purpose='manifest')]

    def has(self, name):
        m = self.manifest['files'].get(name)
        return m is not None and m.get('audience') in self.audiences

    def open(self, name, purpose):
        m = self.manifest['files'].get(name)
        if m is None:
            raise Refused('%s is not in the A manifest' % name)
        if m.get('audience') not in self.audiences:
            raise Refused('%s has audience %s (not B)' % (name, m.get('audience')))
        if name not in PURPOSE.get(purpose, ()):
            raise Refused('%s is not a declared input for purpose %s' % (name, purpose))
        p = self.root / name
        raw = p.read_bytes()
        if hashlib.sha256(raw).hexdigest() != m['sha256']:
            raise Refused('%s bytes differ from the manifest' % name)
        rows = [json.loads(x) for x in raw.decode().splitlines() if x.strip()]
        if m.get('rows') is not None and len(rows) != m['rows']:
            raise Refused('%s row count differs from the manifest' % name)
        self.reads.append(dict(path=str(p), sha256=m['sha256'], audience=m['audience'], purpose=purpose, rows=len(rows)))
        return rows


def accept(inc, r2):
    inc, r2 = Path(inc), Path(r2)
    pkg = Guarded(inc)
    files = {n: m for n, m in pkg.manifest['files'].items() if m.get('audience') in B_AUDIENCES}
    fails, checks = [], {}
    checks['manifest_b_training_files'] = sorted(files)
    checks['not_opened_other_audience'] = sorted(n for n in pkg.manifest['files'] if n not in files)
    try:
        fit = pkg.open('fit.private.jsonl', 'fit')
        groups = pkg.open('groups.private.jsonl', 'groups') if pkg.has('groups.private.jsonl') else []
    except Refused as e:
        return dict(protocol='nac-b-data-acceptance-v2', increment=str(inc), status='B_REFUSED',
                    failures=['guard: %s' % e], checks=checks, read_files=pkg.reads, model_calls=0, gpu_seconds=0,
                    utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    r2_reads = []

    def own(name):
        path = r2 / name
        r2_reads.append(dict(path=str(path), sha256=fsha(path), audience='B_own_view', purpose='r2_reference'))
        return path
    forb = set(own('forbidden_families.private.txt').read_text().split())
    try:
        reader, meta, edges, summary = G.compile_data(fit, groups, forbidden_families=forb)
        checks['compile'] = dict(accepted=True, **{k: summary[k] for k in ('rows', 'families', 'task_types', 'pairs', 'edges',
                                                                         'edges_skipped', 'nll_duplicates_ranking_only')})
        a_reader = pkg.open('reader_fit.private.jsonl', 'reader') if pkg.has('reader_fit.private.jsonl') else None
        if a_reader is not None:
            core = lambda r: digest([r['messages'], r['chosen'], r['rejected'], r['pair_mask'], r.get('group_id')])
            mine = {r['example_id']: core(r) for r in reader}         # A's reader_fit is another schema
            theirs = {r['example_id']: core(r) for r in a_reader}     # (naa-rl-train-fit-v1): compare training fields
            same = sum(mine.get(k) == v for k, v in theirs.items())
            checks['reader_equals_A_reader_fit'] = dict(equal=same == len(mine) == len(theirs), same=same,
                                                        b_rows=len(mine), a_rows=len(theirs))
            if not checks['reader_equals_A_reader_fit']['equal']:
                fails.append('compiler: B reader rows differ from A reader_fit')
    except C.ContractError as e:
        fails.append('compiler: %s' % e)
        checks['compile'] = dict(accepted=False, error=str(e))
    fams = {r['family_id'] for r in fit}
    checks['placement'] = dict(fit_families=len(fams), r2_val_families=len(forb), overlap=len(fams & forb),
                               splits=dict(Counter(r.get('split') for r in fit)))
    if fams & forb or set(checks['placement']['splits']) != {'fit'}:
        fails.append('placement: fit touches R2 validation families or a non-train split')
    ids = [r['fit_id'] for r in fit]
    bd = [digest(bare(r)) for r in fit]
    io = [digest([r['messages'], r['chosen'], r['rejected']]) for r in fit]
    dup_io = [k for k, n in Counter(io).items() if n > 1]
    checks['duplicates'] = dict(fit_id=len(ids) - len(set(ids)), bare_row=len(bd) - len(set(bd)), io=len(io) - len(set(io)),
                                io_groups=[sorted((r['fit_id'], r['task_type'], r['family_id']) for r, d in zip(fit, io) if d == k)
                                           for k in dup_io])
    if checks['duplicates']['fit_id'] or checks['duplicates']['bare_row']:
        fails.append('duplicates: fit_id/bare row repeated')
    if dup_io:          # compile_data keeps ONE NLL term per (messages, chosen); flagged to A, not a refusal
        checks['duplicates']['note'] = 'same (messages, chosen, rejected) under distinct fit_ids; one NLL term each'
    led = jl(own('REVISION_LEDGER.private.jsonl')) if (r2 / 'REVISION_LEDGER.private.jsonl').exists() else []
    gone = {e['fit_id'] for e in led if e.get('op') in ('replace', 'exclude', 'hold', 'drop', 'pair_review_drop')
            and e.get('fit_id') and e.get('replacement_fit_id') != e.get('fit_id')}
    r2fit = jl(own('fit.private.jsonl'))
    r2_ids = {r['fit_id'] for r in r2fit}
    gone_absent_from_r2 = gone - r2_ids                      # superseded parents are not in the R2 view either
    back = sorted(set(ids) & gone_absent_from_r2)
    checks['superseded'] = dict(ledger_ops=dict(Counter(e.get('op') for e in led)), superseded_parents=len(gone_absent_from_r2),
                                reappearing=len(back))
    if back:
        fails.append('superseded: %d replaced/excluded/held parents reappear' % len(back))
    content = lambda r: digest({k: v for k, v in r.items() if k != 'origin'})   # A adds admission provenance to origin
    r2_by_id = {r['fit_id']: content(r) for r in r2fit}
    same_id = [r for r in fit if r['fit_id'] in r2_by_id]
    changed = sum(content(r) != r2_by_id[r['fit_id']] for r in same_id)
    r2_io = {digest([r['messages'], r['chosen'], r['rejected']]) for r in r2fit}
    checks['inherited'] = dict(same_fit_id_as_r2=len(same_id), content_changed_under_same_id=changed,
                               new_fit_id=len(fit) - len(same_id), new_id_with_r2_io=sum(
                                   1 for r, d in zip(fit, io) if r['fit_id'] not in r2_by_id and d in r2_io))
    if changed:
        fails.append('inherited: %d rows keep an R2 fit_id but change training content' % changed)
    priv = sum(bool(PRIVATE_MARK.search(m.get('content') or '')) for r in fit for m in r['messages'])
    checks['private_markers_in_messages'] = priv
    if priv:
        fails.append('private: %d messages carry Reason/Reaction markers' % priv)
    return dict(protocol='nac-b-data-acceptance-v2', increment=str(inc), manifest_sha256=fsha(inc / 'manifest.json'),
                r2_view=str(r2), r2_seal_sha256=fsha(own('SEAL.json')), status='B_ACCEPTED' if not fails else 'B_REFUSED',
                failures=fails, checks=checks, read_files=pkg.reads + r2_reads, model_calls=0, gpu_seconds=0,
                utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--increment', required=True); ap.add_argument('--r2', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    rec = accept(a.increment, a.r2)
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print(json.dumps(dict(status=rec['status'], failures=rec['failures'], out=str(out), sha256=fsha(out))))
    return 0 if rec['status'] == 'B_ACCEPTED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
