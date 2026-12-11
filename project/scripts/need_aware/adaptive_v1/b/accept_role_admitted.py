#!/usr/bin/env python
"""B independent acceptance of A's admitted role supervision (PR129 readiness; CPU only, no model, aggregate output).

  rows      A for_b_role_admitted_r1/role_tasks.private.jsonl (403 rows, compiled by A with B @1502f540, contract v2):
            every row is RE-DERIVED by the compiler on --src from its own A source row (reviewed_sources_r2 /
            parent_sources fit rows) and compared field by field (messages, target text, spans/mask, expect). Run with
            --src = a v2 tree to test that A ran B's compiler faithfully; with --src = the v3 tree to list exactly which
            admitted rows the v3 semantic fixes change (and why).
  split     fixed 321 / 82 split: ids, family disjointness, overlap with B's D1 held-out families.
  native    (--native) every delivered row through role_tasks.encode_task on the Qwen35 native tokenizer: body ==
            plain tokenization, no control token, cap, supervised tokens per field.
  withheld  A's 51 withheld objects (semantic_acceptance/withheld_semantics): each object is compiled as a one-object
            source row by the compiler on --src and checked against A's expected semantics (inferred kept; all
            evidence kept; own-statement withdrawal = endorsement withdrawn, provenance kept, no negation; assistant
            subject kept). An object the runtime interface cannot express stays withheld (counted, never forced).
Policy-20 regression is A's own checker (audit_saved_policy_semantics.py) on a fresh B compile; see the receipt doc.
usage: accept_role_admitted.py --src TREE/project/src --out NEW_DIR [--native]"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import time

A = Path('/opt/tokkio-data0/naa/20261211/nac_role_closure_a')
ROWS = A / 'for_b_role_admitted_r1/role_tasks.private.jsonl'
ROWS_SHA = '24e6421022ad13dcf1cdcf6afa9bc9d46248b73689b1ae7a956f048f4f9f06e3'
SPLIT = A / 'plans_r1/spec_cap/SPLIT.private.json'
SPLIT_SHA = '9a527ec43e25e10bf7b859af26b98a88a97031985a96b196ece307f5b3692ce0'
SOURCES = (A / 'for_b_reviewed_sources_r2', A / 'parent_recovery_r1/for_b_parent_sources')
CASES = A / 'for_b_reviewed_sources_r2/case_objects.private.jsonl'
WITHHELD = Path('/opt/tokkio-data0/naa/20261211/nac_capacity_readiness_a/semantic_acceptance/withheld_semantics.private.jsonl')
WITHHELD_SHA = 'a3dd71555ff01aa064f13838ff26bafb92ab912aa8a4684cef6495daa600afcd'
B_D1_SPLIT = Path('/opt/tokkio-data0/naa/20261207/nac_v1/b/v12int/learn_plans_r1/spec_cap/SPLIT.private.json')
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def guarded_fit(root, reads):
    m = json.loads((root / 'manifest.json').read_text())
    e = m['files']['fit.private.jsonl']
    if e.get('audience') != 'B_training' or sha(root / 'fit.private.jsonl') != e['sha256']:
        raise SystemExit('source package refused: %s' % root)
    rows = jl(root / 'fit.private.jsonl')
    if e.get('rows') is not None and len(rows) != e['rows']:
        raise SystemExit('row count differs: %s' % root)
    reads.append(dict(path=str(root / 'fit.private.jsonl'), sha256=e['sha256'], audience='B_training', rows=len(rows)))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--src', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--native', action='store_true'); ap.add_argument('--cap', type=int, default=12000)
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(a.src).resolve()))
    from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT
    from metacom_pm.need_aware.adaptive_v1 import revision as REV
    from metacom_pm.need_aware.data.contracts import digest
    out = Path(a.out)
    if out.exists():
        raise SystemExit('output exists; receipts are immutable')
    reads = []
    if sha(ROWS) != ROWS_SHA or sha(SPLIT) != SPLIT_SHA or sha(WITHHELD) != WITHHELD_SHA:
        raise SystemExit('A delivery bytes differ from the readiness manifest')
    rows = jl(ROWS)
    reads += [dict(path=str(ROWS), sha256=ROWS_SHA, purpose='admitted_role_rows', rows=len(rows)),
              dict(path=str(SPLIT), sha256=SPLIT_SHA, purpose='split'),
              dict(path=str(WITHHELD), sha256=WITHHELD_SHA, purpose='withheld_expectations')]
    src = {}
    for root in SOURCES:
        for r in guarded_fit(root, reads):
            src.setdefault(r['fit_id'], r)
    comp = dict(X1_state=RT.compile_state, X1_feedback=RT.compile_feedback, X1_relation=RT.compile_relation)
    per, rec_rows = Counter(), []
    for r in rows:
        s = src.get(r['source']['a_fit_id'])
        if s is None:
            per[(r['task_key'], 'source_missing')] += 1; rec_rows.append(dict(row_id=r['row_id'], status='source_missing'))
            continue
        try:
            b, _ = comp[s['origin']['task']](s)
        except RT.Refused as e:
            per[(r['task_key'], 'refused_now')] += 1
            rec_rows.append(dict(row_id=r['row_id'], status='refused_now', reason=str(e))); continue
        diff = [k for k, same in (('messages', digest(b['messages']) == digest(r['messages'])),
                                  ('target', b['target'] == r['target']),
                                  ('spans', b['spans'] == r['spans']), ('expect', b['expect'] == r['expect']),
                                  ('situation', b['situation'] == r['situation'])) if not same]
        st = 'equal' if not diff else 'differs:' + '+'.join(diff)
        per[(r['task_key'], st)] += 1
        rec_rows.append(dict(row_id=r['row_id'], status=st, b_contract=RT.CONTRACT_VERSION))
    # split
    sp = json.loads(SPLIT.read_text())
    ids = {r['row_id']: r for r in rows}
    fam = lambda xs: {ids[i]['family_id'] for i in xs if i in ids}
    bsp = json.loads(B_D1_SPLIT.read_text())
    split = dict(fit=len(sp['fit_row_ids']), heldout=len(sp['heldout_row_ids']),
                 ids_in_rows=all(i in ids for i in sp['fit_row_ids'] + sp['heldout_row_ids']),
                 covers_all_rows=set(sp['fit_row_ids']) | set(sp['heldout_row_ids']) == set(ids),
                 fit_families=len(fam(sp['fit_row_ids'])), heldout_families=len(fam(sp['heldout_row_ids'])),
                 family_overlap=len(fam(sp['fit_row_ids']) & fam(sp['heldout_row_ids'])),
                 overlap_with_b_d1_heldout_families=len((fam(sp['fit_row_ids']) | fam(sp['heldout_row_ids']))
                                                        & set(bsp['heldout_families'])),
                 heldout_by_task=dict(Counter(ids[i]['task_key'] for i in sp['heldout_row_ids'])),
                 fit_by_task=dict(Counter(ids[i]['task_key'] for i in sp['fit_row_ids'])))
    # withheld objects
    cases = {c['case_id']: c for c in jl(CASES)}
    reads.append(dict(path=str(CASES), sha256=sha(CASES), purpose='case_objects_for_withheld'))
    wres, wpriv = Counter(), []
    for w in jl(WITHHELD):
        c, e = cases.get(w['case_id']), w['expected_semantics']
        verdict = _withheld(RT, REV, w, c, e)
        wres[(w['reason'], verdict[0])] += 1
        wpriv.append(dict(case_id=w['case_id'], object=w['object'], reason=w['reason'], verdict=verdict[0],
                          detail=verdict[1]))
    nat = _native(RT, rows, a.cap) if a.native else None
    out.mkdir(parents=True)
    (out / 'rows.private.jsonl').write_text(''.join(json.dumps(x) + '\n' for x in rec_rows))
    (out / 'withheld.private.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in wpriv))
    rec = dict(protocol='nac-b-role-admitted-acceptance-v1', compiler_src=str(Path(a.src).resolve()),
               contract=RT.CONTRACT_VERSION, contract_digest=RT.contract_digest(), revision=REV.REVISION_VERSION_R2,
               rows=len(rows), rederive={'%s|%s' % k: n for k, n in sorted(per.items())}, split=split,
               withheld={'%s|%s' % k: n for k, n in sorted(wres.items())}, native=nat, read_files=reads,
               model_calls=0, gpu_seconds=0, utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
               not_evidence='re-derivation / mask / reader checks are interface facts, never semantic capability')
    (out / 'ACCEPT.json').write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    print(json.dumps({k: rec[k] for k in ('contract', 'rederive', 'split', 'withheld')}, indent=1, ensure_ascii=False))


def _fit_row(c, task, chosen, query=None):
    u = dict(evidence=c['evidence'], query=query or {}, situation=c.get('situation'))
    return dict(fit_id='withheld:%s:%s' % (c['case_id'], task), family_id=c['family_id'],
                messages=[dict(role='user', content=json.dumps(u, ensure_ascii=False))],
                chosen=json.dumps(chosen, ensure_ascii=False),
                origin=dict(case_id=c['case_id'], task=task, source_situation=c.get('situation')))


def _withheld(RT, REV, w, c, e):
    if c is None:
        return 'case_missing', None
    try:
        if w['object'].startswith('state'):
            row, _ = RT.compile_state(_fit_row(c, 'X1_state', dict(states=[dict(e, annotation_status='annotated')])))
        else:
            q = dict(kind=e.get('kind'), subject=e.get('subject'), old_proposition=e['old_proposition'],
                     new_proposition=e['new_proposition'], old_scope=e.get('scope'), new_scope=e.get('scope'))
            row, _ = RT.compile_relation(_fit_row(c, 'X1_relation', e, q))
    except RT.Refused as ex:
        return 'refused', str(ex)
    reason = w['reason']
    if reason == 'B_inferred_assertion_not_preserved':
        claims = row['expect'].get('claims') or []
        ok = any(x['assertion'] == 'inferred' for x in claims) and row['expect'].get('goal') is None
        return ('pass' if ok else 'fail'), dict(assertions=[x['assertion'] for x in claims])
    if reason == 'single_citation_not_independently_sufficient':
        refs = [r for r in e.get('evidence_refs') or [] if r]
        cited = sum(t.count(' | ') and 1 for t in [row['target']])
        labels = row['labels']['evidence']
        shown = [labels[r] for r in refs if r in labels and labels[r] in row['target']]
        return ('pass' if len(shown) == len(refs) else 'interface_gap_single_citation'), dict(refs=len(refs),
                                                                                              cited=len(shown))
    if reason == 'relation_subject_not_fully_bound':
        cl = row['claims'] if 'claims' in row else row.get('extra', {}).get('claims')
        subs = sorted({x['subject'] for side in (cl or {}).values() for x in side})
        return ('pass' if subs == ['assistant'] else 'fail'), dict(subjects=subs)
    if reason == 'blocked_declarative_retraction_semantics':
        cl = row['claims'] if 'claims' in row else row.get('extra', {}).get('claims')
        old, new = dict(cl['old'][0]), dict(cl['new'][0])
        rel = row['expect']['relation']
        m, lg = REV.revise_r2([old], [new], [dict(new=0, old=old['claim_id'], relation=rel)])
        o = next(x for x in m if x['claim_id'] == old['claim_id'])
        ok = (rel == 'retract' and lg[0]['op'] == 'retract' and o['validity'] == 'withdrawn'
              and o['source_ids'] == old['source_ids'] and o['value'] == old['value'])
        return ('pass' if ok else 'fail'), dict(relation=rel, op=lg[0]['op'], validity=o['validity'],
                                                why=lg[0].get('downgraded'))
    return 'unchecked', None


def _native(RT, rows, cap):
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import training as T
    inv = '/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json'
    b = M.bind_inventory(M.MODELS['Qwen35'], inv)
    nt, te = M.NativeTokenizer(b), T.TURN_END['Qwen35']
    fails, by = Counter(), defaultdict(Counter)
    tok = Counter()
    for r in rows:
        try:
            x = RT.encode_task(nt, r, te, cap)
        except Exception as ex:  # noqa: BLE001 -- counted per reason
            fails['%s: %s' % (r['task_key'], str(ex).split(': ', 1)[-1])] += 1
            continue
        by[r['task_key']].update(x['supervised_by_field'])
        tok[r['task_key']] += x['supervised_tokens']
    return dict(failures=dict(fails), supervised_tokens=dict(tok),
                supervised_by_field={k: dict(v) for k, v in by.items()}, turn_end_in_eos=te in b.decode()['eos_token_id'])


if __name__ == '__main__':
    sys.exit(main())
