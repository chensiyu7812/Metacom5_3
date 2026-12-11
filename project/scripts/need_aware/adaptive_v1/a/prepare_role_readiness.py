#!/usr/bin/env python3
"""Index existing PR128 semantics and fixed splits without compiling or copying source prefixes."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data, lines=False):
    text = ''.join(json.dumps(x, ensure_ascii=False, sort_keys=True) + '\n' for x in data) if lines else json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    path.write_text(text)
    path.chmod(0o600)


def prepare(root, out):
    roles_path = root / 'for_b_role_admitted_r1/role_tasks.private.jsonl'
    roles = read(roles_path)
    split_path = root / 'plans_r1/spec_cap/SPLIT.private.json'
    split = json.loads(split_path.read_text())
    fit, held = set(split['fit_row_ids']), set(split['heldout_row_ids'])
    assert len(roles) == 403 and len({x['row_id'] for x in roles}) == 403
    assert len(fit) == 321 and len(held) == 82 and not fit & held
    assert fit | held == {x['row_id'] for x in roles}
    assert not ({x['family_id'] for x in roles if x['row_id'] in fit} & {x['family_id'] for x in roles if x['row_id'] in held})
    for variant in ('spec_pool', 'mixed_cap'):
        assert json.loads((root / 'plans_r1' / variant / 'SPLIT.private.json').read_text()) == split
    inputs = [roles_path, split_path]
    cases_path = root / 'for_b_reviewed_sources_r2/case_objects.private.jsonl'
    admission_path = root / 'for_b_reviewed_sources_r2/admission.private.jsonl'
    cases = read(cases_path)
    case_at = {c['case_id']: (i + 1, c) for i, c in enumerate(cases)}
    admission = read(admission_path)
    inputs += [cases_path, admission_path]
    fixtures = []
    for row in admission:
        if row['status'] != 'withheld':
            continue
        line, case = case_at[row['case_id']]
        kind, index = row['object'].split(':')
        obj = case['supervision'][kind + 's'][int(index)]
        rules = ['Preserve the source meaning and all necessary evidence; no label change to accommodate an interface.']
        if row['reason'] == 'B_inferred_assertion_not_preserved':
            rules += ['Keep assertion=inferred even when a cited user turn is explicit; a need hypothesis is not a user report.']
        if row['reason'] == 'single_citation_not_independently_sufficient':
            rules += ['Retain every necessary citation; a single citation is not an equivalent target.']
        if row['reason'] == 'blocked_declarative_retraction_semantics':
            rules += ['Withdraw endorsement of the earlier claim; retain its provenance.', 'Do not infer that the opposite fact is true or that the event never occurred.']
        if row['reason'] == 'relation_subject_not_fully_bound':
            rules += ['Keep the annotated assistant subject; do not substitute the user.']
        fixtures.append(dict(case_id=case['case_id'], object=row['object'], reason=row['reason'],
                             source_file=str(cases_path), source_sha256=sha(cases_path), line=line,
                             pointer=f'/supervision/{kind}s/{index}', expected_semantics=obj,
                             acceptance=rules, source_origin=case['variant_kind']))
    semantic_coordinates = []
    for line, c in enumerate(cases, 1):
        for kind in ('states', 'relations'):
            for i, obj in enumerate(c['supervision'].get(kind, [])):
                semantic_coordinates.append(dict(case_id=c['case_id'], source_file=str(cases_path), line=line,
                    pointer=f'/supervision/{kind}/{i}', fields={k: obj[k] for k in
                    ('subject', 'event', 'time', 'scope', 'time_basis', 'old_evidence_refs', 'new_evidence_refs', 'evidence_refs') if k in obj},
                    status='SOURCE_ONLY_COORDINATES_NOT_COMPLETE_RUNTIME_SUPERVISION'))
    concrete_path = root / 'for_b_independent_dcy_r1/concrete_fit.private.jsonl'
    compiled_path = root / 'compiled_dcy_r1/role_tasks.private.jsonl'
    concrete, compiled = read(concrete_path), read(compiled_path)
    inputs += [concrete_path, compiled_path]
    by_case = {r['source']['case_id']: (i + 1, r) for i, r in enumerate(compiled)}
    policy = []
    for line, c in enumerate(concrete, 1):
        old_line, old = by_case[c['case_id']]
        plans = []
        for j, a in enumerate(c['actions'], 1):
            plan = f'P{j}'
            deps = [d for d in c['dependencies'] if d['aid'] == a['aid']]
            expected = [dict(pid=d['pid'], relation=d['relation'], C=d['independent_C'], scope=d['scope'], evidence=d['evidence']) for d in deps]
            actual = old['expect']['plans'][plan]
            carried = {old['notes_labels'][d['ref']] for d in actual['deps']}
            plans.append(dict(plan=plan, aid=a['aid'], actor=a['actor'], expected_Y=a['runtime_y'],
                y_source=a['y_source'], y_review_sha256=a['y_review_sha256'], expected_D_C=expected,
                prerequisites=a['prerequisites'], original_reason=a['reason'],
                observed_missing_pids=[d['pid'] for d in deps if d['pid'] not in carried],
                observed_Y=actual['fits'], observed_Y_masked=actual['fits'] is None))
        policy.append(dict(case_id=c['case_id'], source_file=str(concrete_path), source_sha256=sha(concrete_path),
            source_line=line, original_semantics_pointer=f'/case_id={c["case_id"]}',
            compiled_file=str(compiled_path), compiled_line=old_line, row_id=old['row_id'], plans=plans,
            failures_at=['role_tasks.py:80 DEP_A2R', 'role_tasks.py:456 unmapped dependency dropped',
                         'role_tasks.py:476 legacy Y mapping ignores runtime_y'],
            expected_all_D_edges=len(c['dependencies']), source_origin=c['variant_kind']))
    coverage = {}
    for name, ids in [('all', fit | held), ('fit', fit), ('internal_holdout', held)]:
        selected = [r for r in roles if r['row_id'] in ids]
        state_kinds, feedback, relations, fields = Counter(), Counter(), Counter(), Counter()
        for r in selected:
            fields.update(r['field_counts'])
            if r['task_key'] == 'assess.state':
                e = r['expect']
                state_kinds.update(c['kind'] for c in e['claims'])
                state_kinds.update({'goal': int(e['goal'] is not None), 'constraint': len(e['constraints']), 'unknown': len(e['gaps'])})
            elif r['task_key'] == 'assess.feedback':
                feedback.update([r['source'].get('runtime_kind') or 'target_binding_only'])
            else:
                relations.update([r['expect']['relation']])
        coverage[name] = dict(rows=len(selected), families=len({r['family_id'] for r in selected}),
            tasks=dict(Counter(r['task_key'] for r in selected)), state_kinds=dict(state_kinds),
            feedback=dict(feedback), relations=dict(relations), fields=dict(fields),
            origins=dict(Counter(r['source'].get('variant_kind') for r in selected)))
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'withheld_semantics.private.jsonl', fixtures, True)
    write(out / 'event_time_scope.private.jsonl', semantic_coordinates, True)
    write(out / 'policy20_regression.private.jsonl', policy, True)
    write(out / 'COVERAGE.json', coverage)
    summary = dict(status='EXISTING_PR128_SOURCE_ACCEPTANCE_MATERIAL_NOT_NEW_DATASET', original_rows=3248,
        role_rows=403, fit=321, internal_holdout=82, family_overlap=0,
        withheld_objects=len(fixtures), withheld_reasons=dict(Counter(x['reason'] for x in fixtures)),
        policy_cases=len(policy), policy_plans=sum(len(p['plans']) for p in policy),
        policy_edges=sum(p['expected_all_D_edges'] for p in policy),
        dropped_edges=sum(len(a['observed_missing_pids']) for p in policy for a in p['plans']),
        masked_Y=sum(a['observed_Y_masked'] for p in policy for a in p['plans']),
        event_time_scope_objects=len(semantic_coordinates), model_calls=0, compiler_invocations=0,
        independent_B_acceptance='PENDING', independent_humans=0)
    write(out / 'READINESS.json', summary)
    manifest = dict(inputs={str(p): sha(p) for p in inputs}, files={p.name: dict(bytes=p.stat().st_size, sha256=sha(p)) for p in out.iterdir()},
                    note='Private source text is referenced by file/hash/line/pointer; full prefixes and training rows are not copied.')
    write(out / 'MANIFEST.private.json', manifest)
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(prepare(a.root, a.out), indent=2))
