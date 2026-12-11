#!/usr/bin/env python3
"""Check saved B Policy targets against independent A source labels, without compiling or loading models."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def read(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def audit(source, compiled, parse):
    rows = read(compiled)
    cases = read(source)
    assert len({r['source']['case_id'] for r in rows}) == len(rows), 'duplicate compiled case'
    by_case = {r['source']['case_id']: r for r in rows}
    assert set(by_case) == {c['case_id'] for c in cases}, 'case population changed'
    checks = []
    for c in cases:
        r = by_case[c['case_id']]
        plans, _, receipt = parse(r['target'], r['notes_labels'], r['candidates'])
        errors = []
        if receipt.get('issues') or receipt.get('dropped'):
            errors.append(dict(kind='format_error', receipt=receipt))
        assert r['candidates'] == [[a['actor'], a['content']] for a in c['actions']], 'candidate identity changed'
        fits_spans = [s for s in r['spans'] if s['field'] == 'fits.label']
        for j, a in enumerate(c['actions'], 1):
            plan = f'P{j}'
            actual = plans.get(plan, {})
            if actual.get('fits') != a['runtime_y']:
                errors.append(dict(kind='Y_changed', plan=plan, expected=a['runtime_y'], actual=actual.get('fits')))
            if len(fits_spans) != len(c['actions']) or not fits_spans[j-1]['supervised']:
                errors.append(dict(kind='Y_masked', plan=plan))
            edges = {r['notes_labels'].get(d['ref']): d for d in actual.get('needs', [])}
            expected = [d for d in c['dependencies'] if d['aid'] == a['aid']]
            for d in expected:
                got = edges.get(d['pid'])
                if not got:
                    errors.append(dict(kind='D_edge_dropped', plan=plan, pid=d['pid'], expected=d['relation']))
                    continue
                if got['relation'] != d['relation']:
                    errors.append(dict(kind='D_changed', plan=plan, pid=d['pid']))
                prefix = f"DEP {plan}: {got['ref']} | "
                line_at = r['target'].find(prefix)
                relation_at = line_at + len(prefix)
                if line_at < 0 or not any(s['supervised'] and s['field'] == 'dep.relation' and s['start'] <= relation_at and s['end'] >= relation_at + len(got['relation']) for s in r['spans']):
                    errors.append(dict(kind='D_masked', plan=plan, pid=d['pid']))
                if d['relation'] in ('needs', 'limits') and got['status'] != d['independent_C']:
                    errors.append(dict(kind='C_changed', plan=plan, pid=d['pid']))
                # The saved training mask must supervise independent C, not merely print a filler.
                if d['relation'] in ('needs', 'limits'):
                    prefix = f"DEP {plan}: {got['ref']} | {got['relation']} | "
                    start = r['target'].find(prefix)
                    pos = start + len(prefix)
                    if start < 0 or not any(s['supervised'] and s['field'] == 'dep.status' and s['start'] <= pos and s['end'] >= pos + len(got['status']) for s in r['spans']):
                        errors.append(dict(kind='C_masked', plan=plan, pid=d['pid']))
            if set(edges) != {d['pid'] for d in expected}:
                if set(edges) - {d['pid'] for d in expected}:
                    errors.append(dict(kind='D_extra_edge', plan=plan))
        checks.append(dict(case_id=c['case_id'], row_id=r['row_id'], errors=errors, passed=not errors))
    return checks


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--compiled', type=Path, required=True)
    p.add_argument('--b-tree', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.b_tree / 'project/src'))
    from metacom_pm.need_aware.adaptive_v1.policy import parse
    records = audit(a.source, a.compiled, parse)
    a.out.mkdir(parents=True, exist_ok=False)
    private = a.out / 'failures.private.jsonl'
    private.write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in records))
    private.chmod(0o600)
    report = dict(cases=len(records), passed=sum(r['passed'] for r in records),
        errors=dict(Counter(e['kind'] for r in records for e in r['errors'])),
        source_sha256=hashlib.sha256(a.source.read_bytes()).hexdigest(),
        compiled_sha256=hashlib.sha256(a.compiled.read_bytes()).hexdigest(),
        B_commit=subprocess.check_output(['git', '-C', str(a.b_tree), 'rev-parse', 'HEAD'], text=True).strip(),
        compiler_invocations=0, model_calls=0,
        scope='Saved target/parser/mask regression only; not host gate, final reply or B independent acceptance.')
    (a.out / 'POLICY_REGRESSION.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    sys.exit(0 if all(r['passed'] for r in records) else 1)
