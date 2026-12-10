"""Adapter for A's sealed packages (adaptive_v1_data.artifacts.seal, nac-manifest-v1).

B verifies ONLY files whose audience is for B (B_runtime / B_prepare_only / B_host_only / B_training / B_train_host)
or public_sanitized; A_only files (norms, reviews, ratings) are listed but never opened or hashed. Logical requests
keep A's logical_id so every B output joins A's population without a re-keying step. A request whose runtime_sha256
differs from the canonical digest of the runtime row it names is refused (no silent rebinding).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import contracts as C
from . import skills as K

B_AUDIENCES = ('B_runtime', 'B_prepare_only', 'B_host_only', 'B_training', 'B_train_host', 'public_sanitized',
               'B_diagnostic_intervention_only')

# A's arm names (adaptive_v1_data.requests.ARMS) -> B path level + forced host resources.
SKILL6 = {'A_context': ('L0', None), 'B_memory': ('L1M', None), 'C_skill': ('L1K', 'matched'),
          'D_memory_skill': ('L1MK', 'matched'), 'E_memory_generic': ('L1MK', 'generic'),
          'F_memory_mismatched': ('L1MK', 'mismatched')}
GENERIC_ID = 'control:nac-generic-v1'
LEVEL_ARMS = ('L0', 'L1M', 'L1K', 'L1MK', 'L2')


def verify(root):
    """-> (manifest, {rel: absolute path} of B-readable files, [A_only rels never opened])."""
    root = Path(root).resolve()
    man = json.loads((root / 'manifest.json').read_text())
    if man.get('schema_version') != 'nac-manifest-v1' or man.get('no_run') is not True:
        raise C.ContractError('not an A nac-manifest-v1 no_run package: ' + str(root))
    readable, a_only = {}, []
    for rel, ident in man['files'].items():
        if ident.get('audience') not in B_AUDIENCES:
            a_only.append(rel); continue
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or (root / rel).is_symlink():
            raise C.ContractError('unsafe package path ' + rel)
        if p.stat().st_size != ident['bytes'] or C.file_sha(p) != ident['sha256']:
            raise C.ContractError('A package file differs from its seal: ' + rel)
        if ident.get('rows') is not None:
            n = sum(1 for x in p.read_text().split('\n') if x.strip())
            if n != ident['rows']:
                raise C.ContractError('A package row count differs: ' + rel)
        readable[rel] = p
    return man, readable, a_only


def rows(path):
    return [json.loads(x) for x in Path(path).read_text().split('\n') if x.strip()]


def source_identity(root):
    """A's host-only source identity supplement (M1w): rows keyed by (runtime package manifest SHA, task_id)."""
    man, files, _ = verify(root)
    name = next(k for k in files if k.endswith('.jsonl'))
    out = {}
    for r in rows(files[name]):
        key = (r['runtime_package_manifest_sha256'], r['task_id'])
        if key in out:
            raise C.ContractError('duplicate source identity row')
        out[key] = r
    return dict(manifest_sha256=C.file_sha(Path(root) / 'manifest.json'), rows=out)


def runtime(root, identity=None):
    """identity: source_identity() result. Every task must have a row bound to THIS package manifest, its runtime
    digest and its history SHA; a missing row refuses the package (no default source framing)."""
    man, files, _ = verify(root)
    tasks = {}
    for t in (C.parse_runtime(r) for r in rows(files['runtime.private.jsonl'])):
        if t.task_id in tasks:
            raise C.ContractError('duplicate runtime task ' + t.task_id)
        tasks[t.task_id] = t
    msha = C.file_sha(Path(root) / 'manifest.json')
    ident = {}
    if identity is not None:
        for tid, t in tasks.items():
            r = identity['rows'].get((msha, tid))
            if r is None:
                raise C.ContractError('no host source identity for ' + tid + ' in package ' + msha[:12])
            if r['runtime_sha256'] != t.digest or r['history_sha256'] != t.history_sha256:
                raise C.ContractError('source identity row not bound to this runtime/history: ' + tid)
            ident[tid] = r
    return dict(root=Path(root), manifest_sha256=msha, tasks=tasks, files=files, identity=ident,
                identity_manifest_sha256=identity['manifest_sha256'] if identity else None)


def requests(root):
    man, files, _ = verify(root)
    rs = rows(files['logical_requests.private.jsonl'])
    if len({r['logical_id'] for r in rs}) != len(rs):
        raise C.ContractError('duplicate logical_id')
    return dict(root=Path(root), manifest_sha256=C.file_sha(Path(root) / 'manifest.json'), rows=rs,
                parent=man['metadata'].get('parent_manifest_sha256'))


def skill6_cases(root, identity=None):
    """Runtime + per-case arm resources + the text library (matched / generic / mismatched)."""
    pkg = runtime(root, identity)
    files = pkg['files']
    controls = {c['skill_id']: c for c in rows(files['controls.host.private.jsonl'])}
    cases = {c['task_id']: c for c in rows(files['skill6_cases.host.private.jsonl'])}
    entries = {}
    for sid, c in controls.items():
        entries[sid] = dict(ref=c['matched_ref'], file_sha256=c['matched_sha256'],
                            text=files[c['matched_ref']].read_text(encoding='utf-8'), control=None)
        g = c['generic_ref']
        entries[GENERIC_ID] = dict(ref=g, file_sha256=c['generic_sha256'], text=files[g].read_text(encoding='utf-8'),
                                   control='generic')
    lib = K.TextLibrary(entries)
    for tid, case in cases.items():
        t = pkg['tasks'][tid]
        if case['runtime_sha256'] != t.digest:
            raise C.ContractError('skill6 case does not bind its runtime row: ' + tid)
        want = {'matched': controls[case['matched_skill_id']]['matched_ref'], 'generic': controls[case['matched_skill_id']]['generic_ref'],
                'mismatched': controls[case['mismatched_skill_id']]['matched_ref']}
        for arm, (_, kind) in SKILL6.items():
            refs = case['arm_resources'][arm]
            if (kind is None and refs) or (kind is not None and refs != [want[kind]]):
                raise C.ContractError(f'skill6 arm resources differ from controls: {tid} {arm}')
    pkg.update(cases=cases, controls=controls, library=lib)
    return pkg


def arm_specs(req_pkg, rt_pkg, *, generator='G0', strong_generator=False):
    """A logical rows -> B arm specs (level + forced resources), runtime binding checked row by row."""
    out = []
    for r in req_pkg['rows']:
        t = rt_pkg['tasks'].get(r['task_id'])
        if t is None:
            raise C.ContractError('request names a task absent from the runtime package: ' + r['task_id'])
        if r['runtime_sha256'] != t.digest:
            raise C.ContractError('request runtime_sha256 differs from the runtime row: ' + r['logical_id'])
        if r['status'] != 'NOT_RUN':
            raise C.ContractError('A request is not NOT_RUN: ' + r['logical_id'])
        arm = r['arm']
        if arm in SKILL6:
            level, kind = SKILL6[arm]
            forced = {}
            if kind is not None:
                case = rt_pkg['cases'][t.task_id]
                forced['skill_id'] = (case['matched_skill_id'] if kind == 'matched' else GENERIC_ID if kind == 'generic'
                                      else case['mismatched_skill_id'])
        elif arm in LEVEL_ARMS:
            level, forced = arm, {}
        elif arm == 'adaptive':        # replay m1q: the full autonomous NAC turn (L2 plan decides use of memory/method);
            level, forced = 'L2', {}   # no router thresholds -- those wait for independently rated dev outputs
        elif arm in ATTRIBUTION:
            if arm == 'E_strong_G' and not strong_generator:
                raise C.ContractError('E_strong_G needs a separately authorized strong generator binding (exclude it)')
            level, comps = ATTRIBUTION[arm]
            forced = attribution_forced(rt_pkg, t.task_id, comps)
        else:
            raise C.ContractError('arm not yet wired in this adapter: ' + arm)
        out.append(dict(task_id=t.task_id, arm=arm, level=level, generator=generator, logical_id=r['logical_id'],
                        forced=forced))
    return out


# ------------------------------------------------------------------ attribution payloads (A M1s) -> NAC forced resources
ATTRIBUTION = {'A_autonomous_nac': ('L2', ()), 'B_legal_evidence': ('L2', ('evidence',)),
               'C_verified_state': ('L2', ('evidence', 'state')), 'D_verified_plan': ('L2', ('evidence', 'state', 'plan')),
               'E_strong_G': ('L2', ('evidence', 'state', 'plan'))}


def adapt_state(payload, task_id, delivered_ids):
    """A's reviewed state -> nac-state-v1 (meaning kept, mappings recorded): out-of-enum scope -> 'unknown' with the
    original kept in relations; 'current:<id>' sources -> a current_request relation."""
    claims = []
    for i, c in enumerate(payload['claims']):
        rel = list(c.get('relations') or [])
        src = [x for x in c['source_ids'] if not str(x).startswith('current:')]
        if len(src) != len(c['source_ids']):
            rel.append(dict(kind='current_request'))
        scope = c['scope'] if c['scope'] in C.SCOPES else 'unknown'
        if scope != c['scope']:
            rel.append(dict(kind='a_scope', value=c['scope']))
        bad = set(src) - set(delivered_ids)
        if bad:
            raise C.ContractError('verified state cites records outside the forced evidence: ' + ','.join(sorted(bad)))
        claims.append(dict(claim_id=f'a{i + 1}', subject=c['subject'], attribute=c['attribute'], value=c['value'],
                           assertion_kind=c['assertion_kind'], source_ids=src, report_order=None, scope=scope,
                           validity=c['validity'], relations=rel))
    row = dict(schema_version=C.STATE_SCHEMA, task_id=task_id, observation_sha='', fast=dict(
        goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[], gaps=[],
        unknowns=[]), slow_refs=[], claims=claims, source_status=dict(bound=sum(bool(c['source_ids']) for c in claims)),
        parser_status='a_verified', model_id='A_reviewed', version='a-attribution-state->nac-state-v1')
    return C.validate_state(row, delivered_ids=delivered_ids)


def adapt_plan(payload):
    """A's reviewed plan -> the B plan dict rendered by behavior.render_plan (moves outside the enum are dropped and
    recorded; conditions / avoid / uncertain kept verbatim)."""
    moves = [m for m in payload.get('behavior_moves', []) if m in C.MOVES]
    return dict(goal=None, use=list(payload.get('action_conditions', [])), ignore=[], do=[(m, '') for m in moves],
                avoid=list(payload.get('avoid', [])), unknown=list(payload.get('uncertain', [])), more=None,
                dropped_moves=[m for m in payload.get('behavior_moves', []) if m not in C.MOVES])


def attribution_cases(root, identity=None):
    """A M1s attribution package: runtime + per-case intervention payloads (B_diagnostic_intervention_only) + the
    named skill texts. Payloads are host-forced diagnostic resources, never model-visible labels."""
    pkg = runtime(root, identity)
    files = pkg['files']
    cases = {c['task_id']: c for c in rows(files['attribution_cases.host.private.jsonl'])}
    entries = {}
    for tid, c in cases.items():
        if c['runtime_sha256'] != pkg['tasks'][tid].digest:
            raise C.ContractError('attribution case does not bind its runtime row: ' + tid)
        for sid, ref in c['skill_resources'].items():
            entries[sid] = dict(ref=ref, file_sha256=C.file_sha(files[ref]), text=files[ref].read_text(encoding='utf-8'),
                                control=None)
    pkg.update(cases=cases, library=K.TextLibrary(entries) if entries else None)
    return pkg


def attribution_forced(pkg, task_id, comps):
    c = pkg['cases'][task_id]
    files = pkg['files']
    pay = {}
    for ref in sorted({r for refs in c['arm_resources'].values() for r in refs}):
        pay[Path(ref).stem] = json.loads(files[ref].read_text())
    forced = {}
    if 'evidence' in comps:
        forced['evidence_ids'] = [e['source_id'] for e in pay['evidence']]
    if 'state' in comps:
        forced['state'] = adapt_state(pay['state'], task_id, forced['evidence_ids'])
    if 'plan' in comps:
        plan = adapt_plan(pay['plan'])
        forced['plan'] = {k: v for k, v in plan.items() if k != 'dropped_moves'}
        if pay['plan'].get('skill_ids'):
            forced['skill_id'] = pay['plan']['skill_ids'][0]
    return forced
