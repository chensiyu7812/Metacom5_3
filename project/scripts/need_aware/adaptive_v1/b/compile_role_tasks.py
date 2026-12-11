#!/usr/bin/env python
"""Compile one A B_training package into runtime role-task rows (nac-role-task-v1) and round-trip every row through
the runtime parser + consumer (CPU, no model call, no GPU). F07 bridge; contract = role_tasks.ROLE_TASK_CONTRACT.

Reads only B_training files through accept_nac_data.Guarded (manifest + audience + sha256 + rows + purpose, F13):
fit.private.jsonl (X1_state / X1_feedback / X1_relation rows) and concrete_fit.private.jsonl (case-level X2). X2 pair
rows of fit.private.jsonl are NOT compiled one by one: the runtime Policy judges all candidates of a case at once, so
they are compiled from concrete_fit and the script accounts which X2 pair labels each compiled row carries.

Writes (new directory; never overwritten):
  role_tasks.private.jsonl      compiled rows (A private text; stays local)
  roundtrip.private.jsonl       per-row parser/consumer result
  feedback_label_map.private.json  every A feedback label -> runtime kind or masked
  COMPILE_RECEIPT.json          aggregate counts only (no text); read_files; contract digest
  NATIVE.json                   with --native: token masks on the Qwen35 native template/tokenizer (paper1-judges-py312)
usage: compile_role_tasks.py --package A_DIR --out NEW_DIR [--native] [--cap 12000]"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import time

import _common as X  # noqa: F401  (sys.path for metacom_pm)
from accept_nac_data import Guarded, Refused as GuardRefused, fsha
from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT

COMPILERS = dict(X1_state=RT.compile_state, X1_feedback=RT.compile_feedback, X1_relation=RT.compile_relation)


def _q(r):
    return json.loads(r['messages'][-1]['content'])['query']


def compile_package(root):
    pkg = Guarded(root)
    try:
        fit = pkg.open('fit.private.jsonl', 'fit')
        cf = pkg.open('concrete_fit.private.jsonl', 'concrete') if pkg.has('concrete_fit.private.jsonl') else []
    except GuardRefused as e:
        return None, dict(status='B_REFUSED', failures=['guard: %s' % e], read_files=pkg.reads)
    rows, obs_of, refused = [], {}, Counter()
    a_tasks = Counter(r['origin'].get('task') for r in fit)
    for r in fit:
        fn = COMPILERS.get(r['origin'].get('task'))
        if fn is None:
            continue
        try:
            row, (_, obs) = fn(r)
        except RT.Refused as e:
            refused['%s: %s' % (r['origin']['task'], e)] += 1
            continue
        rows.append(row)
        obs_of[row['row_id']] = obs
    cf_by_case = {}
    for c in cf:
        try:
            row, (_, obs) = RT.compile_policy(c)
        except RT.Refused as e:
            refused['concrete_fit: %s' % e] += 1
            continue
        rows.append(row)
        obs_of[row['row_id']] = obs
        cf_by_case[c['case_id']] = (c, row)
    # X2 pair rows -> which compiled policy row carries their label
    acc = Counter()
    for r in fit:
        t = r['origin'].get('task')
        if t not in ('X2_applicability', 'X2_dependency'):
            continue
        hit = cf_by_case.get(r['origin'].get('case_id'))
        if hit is None:
            acc[t + ':case_not_compiled'] += 1
            continue
        c, row = hit
        plans = {x['aid']: x for x in row['expect']['plans'].values()}
        if t == 'X2_applicability':
            x = plans.get(_q(r).get('plan_id'))
            acc[t + (':carried' if x is not None and x['fits'] is not None else ':masked' if x else ':plan_absent')] += 1
        else:
            ch = json.loads(r['chosen'])
            x = plans.get(ch.get('plan_id'))
            # A gives the state as TEXT; 27 cases hold two propositions with the same text (a relation endpoint and
            # its state twin), so a pair row is carried when ANY same-text proposition is the compiled dependency
            st = RT._clean(_q(r).get('state'), 200)
            pids = {p['pid'] for p in c['propositions'] if RT._clean(p.get('value') or p.get('text'), 200) == st}
            refs = {row['notes_labels'][d['ref']] for d in (x or {}).get('deps', []) if d['ref'] in row['notes_labels']}
            acc[t + (':carried' if pids & refs else ':state_unmatched' if not pids else ':not_carried')] += 1
    return dict(rows=rows, obs_of=obs_of, refused=refused, a_tasks=a_tasks, x2=acc, pkg=pkg, fit=fit, cf=cf), None


def summarize(res):
    rows, obs_of = res['rows'], res['obs_of']
    by = defaultdict(list)
    rts = []
    for row in rows:
        rt = RT.roundtrip(row, obs_of[row['row_id']])
        rts.append(dict(row_id=row['row_id'], task_key=row['task_key'], **rt))
        by[row['task_key']].append((row, rt))
    tasks = {}
    for k, pairs in sorted(by.items()):
        fc = Counter()
        for row, _ in pairs:
            fc.update(row['field_counts'])
        d = dict(rows=len(pairs), families=len({r['family_id'] for r, _ in pairs}),
                 roundtrip_ok=sum(rt['ok'] for _, rt in pairs), coverage=dict(Counter(r['coverage'] for r, _ in pairs)),
                 terminal_supervised=sum(r['terminal_supervised'] for r, _ in pairs), field_parts=dict(sorted(fc.items())),
                 situation_basis=dict(Counter(r['situation_basis'] for r, _ in pairs)),
                 mismatches=dict(Counter(m.split(':')[0] for _, rt in pairs for m in rt['mismatches'])))
        if k == 'assess.feedback':
            d['runtime_kind'] = dict(Counter(r['source']['runtime_kind'] or 'masked' for r, _ in pairs))
            d['targets_per_row'] = dict(Counter(len(r['expect']['feedback']) for r, _ in pairs))
            d['reactions'] = dict(Counter(x['target_status'] for _, rt in pairs for x in rt['consumer']['reactions']))
            d['a_candidate_target_refs_dropped'] = sum(r['source']['a_candidate_target_refs_dropped'] for r, _ in pairs)
        if k == 'assess.relation':
            d['relation'] = dict(Counter(r['expect']['relation'] for r, _ in pairs))
            d['revise_r2'] = dict(Counter('%s->%s%s' % (x['judged'], x['op'], ' [%s]' % x['guard'].split(' ')[0] if x['guard'] else '')
                                          for _, rt in pairs for x in rt['consumer']['log']))
        if k == 'assess.state':
            d['lines'] = dict(Counter(f.split(':')[0] for r, _ in pairs for f in r['field_counts'] if f.startswith('keyword')))
            d['claims'] = sum(len(r['expect']['claims']) for r, _ in pairs)
            d['claim_kind'] = dict(Counter(c['kind'] for r, _ in pairs for c in r['expect']['claims']))
            d['claim_assertion'] = dict(Counter(c['assertion'] for r, _ in pairs for c in r['expect']['claims']))
        if k == 'policy.judge':
            plans = [x for r, _ in pairs for x in r['expect']['plans'].values()]
            d['plans'] = len(plans)
            d['fits'] = dict(Counter(x['fits'] or 'masked' for x in plans))
            d['deps'] = dict(Counter('%s/%s' % (dp['relation'], dp['status'] or 'masked') for x in plans for dp in x['deps']))
            d['prerequisite_annotations'] = sum(r['source']['prerequisite_annotations'] for r, _ in pairs)
            d['dropped'] = dict(sum((Counter(r['source']['dropped']) for r, _ in pairs), Counter()))
            d['gate_mode'] = dict(Counter(rt['consumer']['mode'] for _, rt in pairs))
            d['gate_h1_refusals'] = sum(len(rt['consumer']['h1']) for _, rt in pairs)
            d['gate_refused'] = sum(len(rt['consumer']['refused']) for _, rt in pairs)
            d['y0_plans'] = sum(x['y'] == 0 for x in plans)
            d['hard_notes'] = sum(len(r['expect']['hard']) for r, _ in pairs)
        tasks[k] = d
    return tasks, rts


def native(rows, cap):
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import training as T
    b = M.bind_inventory(M.MODELS['Qwen35'], X.INV)
    nt = M.NativeTokenizer(b)
    te = T.TURN_END['Qwen35']
    eos = list(b.decode()['eos_token_id'])
    by = defaultdict(list)
    fails = Counter()
    for row in rows:
        try:
            e = RT.encode_task(nt, row, te, cap)
        except Exception as ex:      # noqa: BLE001 -- counted per reason, never silently dropped
            fails['%s: %s' % (row['task_key'], str(ex).split(': ', 1)[-1])] += 1
            continue
        by[row['task_key']].append(e)
    out = {}
    for k, es in sorted(by.items()):
        q = lambda xs: dict(p50=sorted(xs)[len(xs) // 2], max=max(xs), total=sum(xs))
        sf, mf = Counter(), Counter()
        for e in es:
            sf.update(e['supervised_by_field'])
            mf.update(e['masked_by_field'])
        out[k] = dict(rows=len(es), prompt_tokens=q([e['prompt_tokens'] for e in es]),
                      body_tokens=q([e['body_tokens'] for e in es]), supervised_tokens=q([e['supervised_tokens'] for e in es]),
                      straddled_tokens=sum(e['straddled_tokens'] for e in es),
                      supervised_by_field=dict(sorted(sf.items(), key=lambda kv: str(kv[0]))),
                      masked_by_field=dict(sorted(mf.items(), key=lambda kv: str(kv[0]))))
    return dict(model='Qwen35', model_dir_sha=b.files_sha256 and sorted(b.files_sha256.items())[0], turn_end_id=te,
                turn_end_in_eos=te in eos, cap=cap, chat_template='apply_chat_template(add_generation_prompt=True, '
                'enable_thinking=False) == runtime NativeTokenizer.chat_ids', tasks=out, failures=dict(fails))


def code_state():
    import subprocess
    here = Path(__file__).resolve().parent
    git = lambda *a: subprocess.run(['git', *a], cwd=here, capture_output=True, text=True).stdout.strip()
    return dict(commit=git('rev-parse', 'HEAD'), dirty=bool(git('status', '--porcelain', '--', '../../../../src', '.')))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--package', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--native', action='store_true')
    ap.add_argument('--cap', type=int, default=12000)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    res, err = compile_package(a.package)
    out.mkdir(parents=True)
    if err:
        (out / 'COMPILE_RECEIPT.json').write_text(json.dumps(dict(err, model_calls=0, gpu_seconds=0), indent=1))
        return 2
    tasks, rts = summarize(res)

    def wpriv(name, text):
        p = out / name
        p.write_text(text)
        os.chmod(p, 0o600)
        return dict(path=str(p), sha256=fsha(p))
    written = [wpriv('role_tasks.private.jsonl', ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in res['rows'])),
               wpriv('roundtrip.private.jsonl', ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rts))]
    fb = Counter((json.loads(r['chosen']).get('label'), RT.feedback_kind(json.loads(r['chosen']).get('label')) or 'masked')
                 for r in res['fit'] if r['origin'].get('task') == 'X1_feedback')
    written.append(wpriv('feedback_label_map.private.json', json.dumps(
        [dict(a_label=k, runtime_kind=v, rows=n) for (k, v), n in sorted(fb.items())], ensure_ascii=False, indent=1)))
    rec = dict(protocol='nac-b-role-task-compile-v1', contract_version=RT.CONTRACT_VERSION, row_schema=RT.ROLE_TASK_VERSION,
               contract_digest=RT.contract_digest(), code=code_state(), package=str(a.package),
               manifest_sha256=fsha(Path(a.package) / 'manifest.json'), a_task_rows=dict(res['a_tasks']),
               compiled_rows=len(res['rows']), refused=dict(res['refused']), x2_pair_rows_carried=dict(res['x2']),
               roundtrip_ok=sum(r['ok'] for r in rts), roundtrip_rows=len(rts), tasks=tasks,
               feedback_labels=dict(distinct=len({k for k, _ in fb}), mapped=sum(n for (k, v), n in fb.items() if v != 'masked'),
                                    masked=sum(n for (k, v), n in fb.items() if v == 'masked')),
               status='COMPILED' if all(r['ok'] for r in rts) else 'COMPILED_WITH_ROUNDTRIP_MISMATCHES',
               read_files=res['pkg'].reads, written=written, model_calls=0, gpu_seconds=0,
               not_evidence='round trip = format/consumer alignment only; never semantic capability',
               utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    if a.native:
        rec['native'] = native(res['rows'], a.cap)
        (out / 'NATIVE.json').write_text(json.dumps(rec['native'], indent=1))
    (out / 'COMPILE_RECEIPT.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print(json.dumps(dict(status=rec['status'], compiled=rec['compiled_rows'], roundtrip_ok=rec['roundtrip_ok'],
                          refused=rec['refused'], out=str(out)), ensure_ascii=False))
    return 0 if rec['status'] == 'COMPILED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
