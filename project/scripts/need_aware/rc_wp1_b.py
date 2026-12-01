#!/usr/bin/env python3
"""B RC-WP1 run package (MASTER_PLAN 3d5652e3 section 7 + researcher adjustments 2026-12-01): ONE run of the frozen
D0/D1/D2n/D2h/D3 (+ M/K on joint positions) Know/Act matrix on G0 = Qwen35, then Gref = G0e, through the unchanged
runtime.runner + NAAHFBackend + hf_worker path (the supply-1 path).

RC-A5: the worker sandbox no longer sees any Git data. `attest` runs on the host: HEAD == the named commit, executor
clean, then `git archive` of project/src + project/scripts/need_aware into an export tree whose every file is checked
against the commit's blob ids. The sandbox mounts only that export tree (no checkout, no git common dir); inside, the
export is re-hashed against the attestation instead of asking git.

  attest         host: HEAD + clean + export tree + EXPORT_ATTESTATION.json
  manifest       host CPU: A freeze + positions + admitted skill release -> every logical request once per model,
                 native input ids, per-model decode variants (Act 384 / Know 128), caps from measured rates
  run            --plumbing (CPU stand-in) or the real models (approval + sandbox + export check required)
  export/verify  technical export and verification (never semantic)
  seal           ALWAYS written (handoff B_RC_WP1_SEALED_FOR_A.json for a model run)
  sandbox-check  canary: forbidden roots, A's private roots, the repository checkout and its git objects are invisible
  approval/job   one approval composed from a verbatim recorded researcher instruction + A receipt; RUN.sh/JOB.sh
B never opens A's evaluation files; nothing here judges a reply.
"""
from __future__ import annotations

import argparse
from collections import Counter
import fcntl
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naa_agent as NA  # noqa: E402
import naa_system as NS  # noqa: E402
import rc_prepare as RP  # noqa: E402
import supply_diagnostic_b as SD  # noqa: E402
from metacom_pm.need_aware.agent import companion as C  # noqa: E402
from metacom_pm.need_aware.data.contracts import digest, text_hash  # noqa: E402
from metacom_pm.need_aware.requirement_centric import diagnostics as D  # noqa: E402
from metacom_pm.need_aware.requirement_centric.providers import NORMALISATION, SkillProvider, content_digest  # noqa: E402
from metacom_pm.need_aware.runtime import models as M  # noqa: E402
from metacom_pm.need_aware.runtime import requests as Q  # noqa: E402
from metacom_pm.need_aware.runtime.ledger import Ledger  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PY = SD.PY
HANDOFF_DIR = SD.HANDOFF_DIR
SEAL_PATH = HANDOFF_DIR / 'B_RC_WP1_SEALED_FOR_A.json'
EXPORT_PATHS = ('project/src', 'project/scripts/need_aware')
MODEL_ORDER = ('Qwen35', 'G0e')
ATTEST_PROTOCOL = 'naa-rc-exec-export-attestation-v1'
MANIFEST_PROTOCOL = 'naa-rc-wp1-manifest-v1'
PROPOSAL_PROTOCOL = 'naa-rc-wp1-proposal-v1'     # RC-A10: complete, non-executable request proposal
APPROVAL_PROTOCOL = 'naa-rc-wp1-approval-v1'
A_RECEIPT_PROTOCOL = 'naa-a-rc-wp1-receipt-v1'
EXPORT_PROTOCOL = 'naa-b-rc-wp1-export-v1'
SEAL_PROTOCOL = 'naa-b-rc-wp1-sealed-v1'
LOGICAL_VERSION = 'naa-rc-logical-request-v1'
# A's private roots (task drafts, evaluation, review) and every older private / evaluation root: invisible in the run.
FORBIDDEN = tuple(NS.FORBIDDEN) + ('/opt/tokkio-data0/naa/20261201',)
STATUSES = SD.STATUSES
OUTPUT_CAP = D.OUTPUT_CAP
# G0e has no measured open-reply decode rate (W3 was MCQ). Conservative stated assumptions, replaced by nothing until a
# real run measures them; the smoke window (first 16 calls per model) is technical only.
G0E_ASSUMED_RATES = dict(source='ASSUMPTION (no G0e open-reply measurement; W3 load 59.4 s)', prefill_tok_s=3000.0,
                         decode_tok_s=12.0, per_call_overhead_s=0.3, load_s=59.4, teardown_s=2.0,
                         first_call_warmup_s=40.0, new_length_warmup_s=10.0)
CAPS_FIXED = dict(max_attempts_per_request=2, max_model_loads_per_model=2, load_seconds=300, request_seconds=90,
                  teardown_seconds=10, consecutive_failure_stop=2, smoke_calls=16, smoke_max_length_stops=8,
                  input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
STOP_POLICY = (
    'GlobalStop (nothing else runs): global GPU wall cap with a 10 s teardown reserve, physical attempt cap, a request '
    'outside the manifest, device/storage guard. ModelStop (the next model still runs): that model\'s GPU share, a load '
    'beyond 2, 2 consecutive technical failures, or a failed technical smoke window (first 16 attempts: transport / '
    'decoding validity and <8 length stops; never answer content). RequestSkip: 2 attempts per request; technical retries '
    'capped in total. Empty outputs and length stops are model outputs: recorded, never retried. No retry or stop ever '
    'depends on reply content. A stopped run is never resumed or relaunched without a new researcher approval.')


def now():
    return SD.now()


sha, ref, jl, jdump, jsonl = SD.sha, SD.ref, SD.jl, SD.jdump, SD.jsonl


# ------------------------------------------------------------------ RC-A5: host attestation + export tree
def git(*args, cwd=None, text=False):
    return subprocess.check_output(['git', *args], cwd=cwd or ROOT, text=text)


def blob_id(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def export_tree(repo, commit, dest, paths=EXPORT_PATHS):
    """git archive of `paths` at `commit` -> dest; every regular file checked against the commit's blob id."""
    expected = {}
    for line in git('ls-tree', '-r', '-z', commit, '--', *paths, cwd=repo).split(b'\0'):
        if not line:
            continue
        meta, path = line.split(b'\t', 1)
        mode, kind, obj = meta.decode().split()
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise SystemExit(f'export refuses {kind} {mode} {path.decode()} (only regular files)')
        expected[path.decode()] = obj
    data = git('archive', '--format=tar', commit, '--', *paths, cwd=repo)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t.getmembers():
            parts = Path(m.name).parts
            if m.name.startswith('/') or '..' in parts:
                raise SystemExit('unsafe archive member: ' + m.name)
            if m.isdir() or m.name == 'pax_global_header':
                continue
            if not m.isfile():
                raise SystemExit('non-regular archive member: ' + m.name)
            content = t.extractfile(m).read()
            out = Path(dest) / m.name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(content)
            os.chmod(out, 0o444)
            files[m.name] = dict(sha256=hashlib.sha256(content).hexdigest(), blob=blob_id(content))
    if {k: v['blob'] for k, v in files.items()} != expected:
        raise SystemExit('export differs from the commit tree')
    return {k: v['sha256'] for k, v in sorted(files.items())}


def tree_files(root):
    root = Path(root)
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def verify_export(export_root, attestation):
    """In-sandbox: the mounted export holds exactly the attested files (no git needed)."""
    got = tree_files(export_root)
    return dict(ok=digest(got) == attestation['tree_sha256'] and len(got) == attestation['files'],
                files=len(got), tree_sha256=digest(got))


def code_unchanged_since(commit):
    """The attested commit is HEAD or an ancestor of it AND no exported path changed since (later commits may only
    touch documents). The code identity of a package is the attested commit + its export tree hash."""
    anc = subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'HEAD'], cwd=ROOT).returncode == 0
    same = subprocess.run(['git', 'diff', '--quiet', commit, 'HEAD', '--', *EXPORT_PATHS], cwd=ROOT).returncode == 0
    return anc and same


def cmd_attest(a):
    out = Path(a.out)
    if out.exists():
        raise SystemExit('attestation dir exists (one export per package)')
    head = git('rev-parse', 'HEAD', text=True).strip()
    if head != a.exec_sha:
        raise SystemExit(f'HEAD {head} is not the named commit {a.exec_sha}')
    clean = NS.executor_clean(ROOT)
    if not clean['clean']:
        raise SystemExit('executor checkout not clean: ' + json.dumps(clean))
    export = out / 'exec'
    export.mkdir(parents=True)
    files = export_tree(ROOT, head, export)
    att = dict(protocol=ATTEST_PROTOCOL, utc=now(), exec_sha=head, paths=list(EXPORT_PATHS), export_root=str(export.resolve()),
               files=len(files), tree_sha256=digest(files), host_checks=dict(head_equals_named_commit=True, clean=True),
               note='host-side identity; the worker sandbox mounts only this export, never the checkout or git objects')
    jdump(out / 'EXPORT_FILES.json', files, 0o444)
    jdump(out / 'EXPORT_ATTESTATION.json', att, 0o444)
    print(json.dumps({k: att[k] for k in ('exec_sha', 'files', 'tree_sha256', 'export_root')}, indent=1))


# ------------------------------------------------------------------ manifest
def token_files_ok(binding):
    names = [n for n in binding.files_sha256 if 'token' in n or n in ('chat_template.jinja', 'vocab.json', 'merges.txt')]
    for n in names:
        if sha(Path(binding.path) / n) != binding.files_sha256[n]:
            raise SystemExit('tokenizer/template file differs from the model inventory: ' + binding.label + '/' + n)
    return {n: binding.files_sha256[n] for n in sorted(names)}


def logical_sha(freeze_sha256, row):
    core = {k: row[k] for k in ('logical_id', 'position_id', 'phase', 'condition', 'max_new_tokens', 'messages_sha256')}
    return 'naarc:' + digest(dict(version=LOGICAL_VERSION, a_freeze_sha256=freeze_sha256, row=core))


def ceil100(x):
    return float(math.ceil(x / 100.0) * 100)


def cmd_manifest(a):
    t0 = time.monotonic()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('manifest dir exists (one sole package; never overwritten)')
    att = json.loads(Path(a.attestation).read_text())
    head = git('rev-parse', 'HEAD', text=True).strip()
    if att.get('protocol') != ATTEST_PROTOCOL or not code_unchanged_since(att['exec_sha']) or not NS.executor_clean(ROOT)['clean']:
        raise SystemExit('manifest must be built from a clean checkout whose code equals the attested commit')
    if verify_export(att['export_root'], att) != dict(ok=True, files=att['files'], tree_sha256=att['tree_sha256']):
        raise SystemExit('export tree differs from its attestation')
    # ---- A freeze: runtime files only (evaluation files are never opened by B)
    freeze_p = Path(a.freeze)
    if sha(freeze_p) != a.freeze_sha256:
        raise SystemExit('A FREEZE differs from the instructed SHA')
    freeze = json.loads(freeze_p.read_text())
    if not freeze.get('evaluation_policy_sha256'):
        raise SystemExit('A FREEZE must bind its evaluation policy by hash (B never opens it)')
    rt = {Path(k).name: v for k, v in freeze['runtime_files'].items()}
    frozen_release = a.release if a.proposal else a.base_release
    if not a.proposal and not (a.base_release and a.confirmation_record):
        raise SystemExit('a run manifest needs --base-release (A-frozen) and --confirmation-record (verbatim researcher record)')
    for p in (a.positions, frozen_release, a.documents_manifest):
        if rt.get(Path(p).name) != sha(p):
            raise SystemExit('runtime file not bound by the A FREEZE: ' + str(p))
    confirmation = None if a.proposal else check_confirmed_release(a.base_release, a.release, a.confirmation_record)
    # ---- skills: admission never bypassed
    docs, docs_sha = RP.load_documents(a.documents_manifest)
    release = json.loads(Path(a.release).read_text())
    provider = SkillProvider(release, expected_sha256=a.expected_release_sha256, documents=docs)
    if not provider.admitted:
        raise SystemExit('release not admitted: ' + json.dumps(provider.document_check))
    if a.proposal and a.from_proposal:
        raise SystemExit('--proposal and --from-proposal are exclusive')
    renderer = _ProposalRenderer(provider) if a.proposal else provider
    if not a.proposal and not a.from_proposal:
        raise SystemExit('a run manifest is built only from a proposal the researcher has seen (--from-proposal)')
    positions = [D.PositionMaterial.parse(r) for r in jl(a.positions)]
    applicability = check_applicability(a, freeze, positions)
    if len({p.position_id for p in positions}) != len(positions):
        raise SystemExit('duplicate position_id')
    # ---- models
    bindings, natives, tok_files, decodes = {}, {}, {}, {}
    for label in MODEL_ORDER:
        b = M.bind_inventory(M.MODELS[label], a.inventory)
        tok_files[label] = token_files_ok(b)
        bindings[label], natives[label] = b, M.NativeTokenizer(b)
        decodes[label] = {'act': json.loads(json.dumps(b.decode(OUTPUT_CAP['Act']))),
                          'know': json.loads(json.dumps(b.decode(OUTPUT_CAP['Know'])))}
    q, g = natives['Qwen35'], natives['G0e']
    logical = []
    for p in positions:
        logical += D.compile_position(p, skill_provider=renderer, count_tokens=q.count,
                                      chat_count_tokens=lambda ms: len(q.chat_ids(ms)), input_cap=CAPS_FIXED['input_cap'],
                                      experiment=a.experiment, admit_statuses=a.admit,
                                      permitted_skill_sources=a.permit_skill_source)
        if p.supply.d2n:
            p.supply.validate(p.scope, g.count)            # D2n/D2h length / position rule on the second tokenizer too
    compiled = {}
    for r in logical:
        compiled.setdefault(r['position_id'], set()).add(f"{r['condition']}.{r['phase']}")
    if applicability is not None and compiled != applicability:
        raise SystemExit('compiled conditions differ from A condition applicability: '
                         + json.dumps(sorted(k for k in set(compiled) | set(applicability) if compiled.get(k) != applicability.get(k))))
    slots = D.wp1_slots([p.position_id for p in positions], [p.position_id for p in positions if p.block == 'joint'],
                        model_labels=('one',), d3_ineligible=[p.position_id for p in positions if not p.supply.explanation],
                        d2_ineligible=[p.position_id for p in positions if not p.supply.d2n])
    if len(slots) != len(logical):
        raise SystemExit('compiled rows differ from the slot schedule')
    rows = []
    for label in MODEL_ORDER:
        b = bindings[label]
        for r in logical:
            ids = natives[label].chat_ids(r['messages'])
            dec = decodes[label]['know' if r['phase'] == 'Know' else 'act']
            cap = M.capacity(ids, dec)
            if not cap['fits']:
                raise SystemExit('whole prompt exceeds the input cap (no truncation): ' + r['logical_id'] + '|' + label)
            lid = f"{r['logical_id']}|{label}"
            req = Q.physical_identity(b.g_id, r['messages'], ids, dec)
            rows.append(dict(logical_id=lid, material_position_id=lid, task_id=r['position_id'], position_id=r['position_id'],
                             case_group=r['case_group'], block=r['block'], phase=r['phase'], condition=r['condition'],
                             arm=f"{r['phase']}:{r['condition']}", diagnostic_only=False, task_mode='generation',
                             persona_group=None, model_label=label, model_id=b.model_id, g_id=b.g_id, decode=dec,
                             max_new_tokens=dec['max_new_tokens'],
                             messages=r['messages'], messages_sha256=r['messages_sha256'], input_ids=ids,
                             input_tokens=len(ids), capacity=cap, status='ready', request_sha256=req,
                             model_input_sha256=req, a_row_sha256=digest({k: v for k, v in r.items() if k != 'trace'}),
                             logical_request_sha256=logical_sha(a.freeze_sha256, r), skill_trace=r['trace']['skill_trace'],
                             evidence_ids=r['trace']['evidence_ids'], exec_order=len(rows)))
    dedupe = Q.deduplicate(rows)
    if dedupe['exact_duplicates']:
        raise SystemExit('exact duplicate physical requests: ' + json.dumps(dedupe))
    # ---- budget and caps
    rates = dict(Qwen35=dict(SD.measured_rates(a.qwen_rates_ledger), source=str(a.qwen_rates_ledger)), G0e=G0E_ASSUMED_RATES)
    plan_out = dict(Know=a.plan_know, Act=a.plan_act)
    budget = {label: RP.estimate([r for r in rows if r['model_label'] == label], rates[label], plan_output=plan_out)
              for label in MODEL_ORDER}
    per_model = {label: ceil100(budget[label]['worst_gpu_s']) for label in MODEL_ORDER}
    retries = max(4, math.ceil(0.02 * len(rows)))
    caps = dict(CAPS_FIXED, max_physical_calls=len(rows) + retries, max_retries_total=retries,
                max_gpu_seconds=sum(per_model.values()), per_model_gpu_seconds=dict(per_model))
    budget_all = dict(per_model=budget, per_model_cap_s=per_model, planned_gpu_s=round(sum(b['planned_gpu_s'] for b in budget.values()), 1),
                      worst_gpu_s=round(sum(b['worst_gpu_s'] for b in budget.values()), 1),
                      cap_rule='each model has its OWN share = its strict worst case (incl. one reload + technical retry) '
                               'rounded up to 100 s (runtime.budget per-model table); global cap = sum of the shares')
    out.mkdir(parents=True)
    shutil.copyfile(a.attestation, out / 'EXPORT_ATTESTATION.json')     # the sandbox reads this copy only
    jsonl(out / 'requests.private.jsonl', rows)
    counts = dict(positions=len(positions), logical_per_model=len(logical), total_calls=len(rows),
                  by_model=dict(Counter(r['model_label'] for r in rows)),
                  by_arm=dict(Counter(r['arm'] for r in rows if r['model_label'] == 'Qwen35')),
                  joint_positions=sum(p.block == 'joint' for p in positions),
                  d3_positions=sum(bool(p.supply.explanation) for p in positions),
                  d2_positions=sum(bool(p.supply.d2n) for p in positions), **dedupe)
    skills_used = {}
    for r in rows:
        t = r['skill_trace']
        if t:
            skills_used[f"{t['skill_id']}@{t['version']}"] = dict(content_sha256=t['content_sha256'], status=t['skill_status'],
                                                                  rendered_sha256=t['rendered_sha256'], tokens_qwen_counter=t['tokens'],
                                                                  missing_before_runtime=t.get('missing_before_runtime', []))
    m = dict(protocol=PROPOSAL_PROTOCOL if a.proposal else MANIFEST_PROTOCOL, authorized=False, research_qualified=False,
             executable=not a.proposal, utc=now(),
             scope=('RC-WP1 exploratory capability diagnostic (MASTER_PLAN section 7): Know D1/D2n/D2h, Act D0/D1/D2n/D2h/D3, '
                    '+ Act M/K on joint positions; G0 then G0e; no Writer / Controller / state / training'),
             experiment=a.experiment, admit_statuses=sorted(a.admit), permitted_skill_sources=sorted(a.permit_skill_source),
             a_material=dict(freeze=dict(path=str(freeze_p.resolve()), sha256=a.freeze_sha256),
                             positions=dict(path=str(Path(a.positions).resolve()), sha256=sha(a.positions)),
                             evaluation_policy_sha256=freeze['evaluation_policy_sha256'], evaluation_files_opened_by_B=False),
             skills=dict(release=dict(path=str(Path(a.release).resolve()), sha256=sha(a.release),
                                      canonical_sha256=provider.release_sha256, protocol=provider.protocol),
                         documents_manifest=dict(path=str(Path(a.documents_manifest).resolve()), sha256=docs_sha),
                         normalisation=NORMALISATION, document_check=provider.document_check,
                         delivered_statuses=sorted({r['skill_trace']['skill_status'] for r in rows if r['skill_trace']}),
                         skills=skills_used),
             confirmation=confirmation,
             condition_applicability=dict(path=freeze.get('condition_applicability', {}).get('path'),
                                          sha256=freeze.get('condition_applicability', {}).get('sha256'),
                                          checked_per_position=applicability is not None),
             executor_checkout_head=att['exec_sha'], built_at_head=head, export=dict(attestation=ref(out / 'EXPORT_ATTESTATION.json'),
                                                      export_root=att['export_root'],
                                                      files=att['files'], tree_sha256=att['tree_sha256']),
             model_order=list(MODEL_ORDER),
             bindings={label: {**json.loads(json.dumps(bindings[label].__dict__)), 'g_id': bindings[label].g_id,
                               'decode': decodes[label]['act']} for label in MODEL_ORDER},
             decode_variants=decodes, checkpoints={label: NA.checkpoint_headers(bindings[label]) for label in MODEL_ORDER},
             tokenizer_files_sha256=tok_files, runtime=NS.runtime_identity(), caps=caps, stop_policy=STOP_POLICY,
             counts=counts, order_rule=('Qwen35 rows first, then G0e; within a model by position, and within a position '
                                        'Know D1/D2n/D2h then Act D0/D1/D2n/D2h/D3/M/K (arms interleave by position; a '
                                        'truncated run keeps complete positions). Inputs are frozen: order changes no input.'),
             requests_file='requests.private.jsonl', requests_sha256=sha(out / 'requests.private.jsonl'),
             requests=[{k: r[k] for k in ('logical_id', 'request_sha256', 'model_label', 'arm', 'phase', 'condition',
                                          'position_id', 'input_tokens')} for r in rows],
             budget=budget_all, forbidden_roots=list(FORBIDDEN),
             wire='worker receives only request_sha256, g_id, messages, input_ids, decode', cpu_seconds=None)
    if a.from_proposal:
        m['proposal'] = match_proposal(a.from_proposal, m, rows)
    m['scope_sha256'] = digest({k: m[k] for k in ('requests_sha256', 'model_order', 'caps', 'decode_variants')})
    m['cpu_seconds'] = round(time.monotonic() - t0, 2)
    jdump(out / 'MANIFEST.json', m, 0o444)
    summary = dict(manifest_file_sha256=sha(out / 'MANIFEST.json'), manifest_canonical_sha256=digest(m),
                   requests_sha256=m['requests_sha256'], executor_checkout_head=head, export_tree_sha256=att['tree_sha256'],
                   counts=counts, budget=budget_all, caps=caps, cpu_seconds=m['cpu_seconds'])
    if a.proposal:
        summary['a_receipt_binds'] = dict(
            protocol=A_RECEIPT_PROTOCOL, side='A', accepted=True, gpu_authorized=False,
            execution_head=att['exec_sha'], export_tree_sha256=att['tree_sha256'],
            proposal_manifest_file_sha256=summary['manifest_file_sha256'], proposal_requests_sha256=m['requests_sha256'],
            a_freeze_sha256=a.freeze_sha256, frozen_release_file_sha256=sha(a.release),
            evaluation_policy_sha256=freeze['evaluation_policy_sha256'])
        summary.update(executable=False, skills=skills_used,
                       note='NON-EXECUTABLE PROPOSAL: run/approval/job refuse it; after genuine confirmation the run manifest '
                            'must reproduce every request identity here exactly (--from-proposal)')
        write_skill_texts(out, rows)
    jdump(out / 'MANIFEST_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('manifest_file_sha256', 'manifest_canonical_sha256', 'requests_sha256',
                                              'counts')}, indent=1))
    print(json.dumps({k: budget_all[k] for k in ('planned_gpu_s', 'worst_gpu_s', 'per_model_cap_s')}, indent=1))


def check_confirmed_release(base_path, release_path, record_path):
    """The run release may differ from the A-frozen release ONLY by genuine use confirmations: added human
    researcher_use_confirmation reviews that cite this verbatim record, the status they unlock, and release_id/status.
    Sources and every skill's content digest are identical."""
    base, rel = json.loads(Path(base_path).read_text()), json.loads(Path(release_path).read_text())
    record = json.loads(Path(record_path).read_text())
    if record.get('kind') != RP.RECORD_KIND or not record.get('instruction_text'):
        raise SystemExit('confirmation record is not a verbatim recorded researcher instruction')
    cite = f'researcher-record:{sha(record_path)}:'
    if base['sources'] != rel['sources'] or base['protocol'] != rel['protocol']:
        raise SystemExit('confirmed release changed sources / protocol')
    bs = {(x['skill_id'], x['version']): x for x in base['skills']}
    if set(bs) != {(x['skill_id'], x['version']) for x in rel['skills']}:
        raise SystemExit('confirmed release changed the skill set')
    confirmed = []
    for x in rel['skills']:
        b = bs[(x['skill_id'], x['version'])]
        added = [r for r in x['reviews'] if r not in b['reviews']]
        if (content_digest(x) != content_digest(b) or any(r not in x['reviews'] for r in b['reviews'])
                or any(r['role'] != 'researcher_use_confirmation' or r['kind'] != 'human' or not r['evidence_ref'].startswith(cite)
                       for r in added)):
            raise SystemExit('confirmed release differs beyond genuine use confirmations: ' + x['skill_id'])
        if added:
            confirmed.append(dict(skill=f"{x['skill_id']}@{x['version']}", experiments=sorted({r['scope'] for r in added}),
                                  status=x['status']))
        elif x['status'] != b['status']:
            raise SystemExit('status changed without a confirmation: ' + x['skill_id'])
    return dict(base_release=ref(base_path), record=ref(record_path), researcher=record.get('researcher'),
                instruction_sha256=text_hash(record['instruction_text']), confirmed=confirmed)


class _ProposalRenderer:
    """compile_position() calls .render(); for a proposal that is the provider's proposal_render (same render core,
    every check except the genuine use confirmation). No review record is created anywhere."""
    def __init__(self, provider):
        self.render = provider.proposal_render


def check_applicability(a, freeze, positions):
    """A's per-position condition table (bound by the FREEZE): compiled conditions must equal it exactly."""
    ca = freeze.get('condition_applicability')
    if not ca:
        return None
    if sha(ca['path']) != ca['sha256']:
        raise SystemExit('condition applicability file differs from the A FREEZE')
    table = {r['position_id']: set(r['allowed_after_freeze']) for r in jl(ca['path'])}
    if set(table) != {p.position_id for p in positions}:
        raise SystemExit('condition applicability names other positions')
    return table


PROPOSAL_MATCH = ('logical_id', 'request_sha256', 'input_tokens', 'model_label', 'phase', 'condition', 'max_new_tokens')


def match_proposal(proposal_dir, m, rows):
    """The run manifest may differ from the researcher-seen proposal ONLY by the skills' status/review records and the
    release digest: same export tree, same A positions / documents / applicability, same content digest and rendered
    text for every skill, and the same request identities, token counts and caps."""
    pm = json.loads((Path(proposal_dir) / 'MANIFEST.json').read_text())
    if pm.get('protocol') != PROPOSAL_PROTOCOL or sha(Path(proposal_dir) / pm['requests_file']) != pm['requests_sha256']:
        raise SystemExit('not an intact RC-WP1 proposal')
    prows = jl(Path(proposal_dir) / pm['requests_file'])
    bad = []
    for k in ('executor_checkout_head', 'experiment', 'admit_statuses', 'permitted_skill_sources', 'caps', 'decode_variants',
              'model_order'):
        if pm[k] != m[k]:
            bad.append(k)
    if pm['export']['tree_sha256'] != m['export']['tree_sha256']:
        bad.append('export tree')
    for k in ('positions',):
        if pm['a_material'][k]['sha256'] != m['a_material'][k]['sha256']:
            bad.append('A ' + k)
    if pm['skills']['documents_manifest']['sha256'] != m['skills']['documents_manifest']['sha256']:
        bad.append('documents manifest')
    if pm['a_material']['evaluation_policy_sha256'] != m['a_material']['evaluation_policy_sha256']:
        bad.append('evaluation policy hash')
    for key, s in m['skills']['skills'].items():
        ps = pm['skills']['skills'].get(key)
        if not ps or ps['content_sha256'] != s['content_sha256'] or ps['rendered_sha256'] != s['rendered_sha256']:
            bad.append('skill content ' + key)
    if set(pm['skills']['skills']) != set(m['skills']['skills']):
        bad.append('skill set')
    pick = lambda rs: [{k: r[k] for k in PROPOSAL_MATCH} for r in rs]
    if pick(prows) != pick(rows):
        bad.append('request identities / order / token counts')
    if bad:
        raise SystemExit('run manifest differs from the proposal the researcher saw: ' + json.dumps(bad))
    return dict(path=str((Path(proposal_dir) / 'MANIFEST.json').resolve()), sha256=sha(Path(proposal_dir) / 'MANIFEST.json'),
                canonical_sha256=digest(pm), requests_sha256=pm['requests_sha256'], matched=list(PROPOSAL_MATCH))


def write_skill_texts(out, rows):
    """The exact English skill block G receives (one per skill), for the researcher's review pack."""
    d = out / 'skill_texts'; d.mkdir()
    seen = {}
    for r in rows:
        t = r['skill_trace']
        if not t or t['skill_id'] in seen:
            continue
        user = r['messages'][-1]['content']
        start = user.index(C.SKILL_HEADER)
        end = user.rindex(D.CURRENT)
        block = user[start:end].rstrip()
        name = t['skill_id'].replace(':', '_') + '@' + t['version'] + '.txt'
        (d / name).write_text(block + '\n')
        seen[t['skill_id']] = dict(file=name, sha256=text_hash(block), rendered_sha256=t['rendered_sha256'])
    jdump(d / 'INDEX.json', seen)


def load_manifest(d, *, allow_proposal=False):
    d = Path(d)
    m = json.loads((d / 'MANIFEST.json').read_text())
    ok = {MANIFEST_PROTOCOL, PROPOSAL_PROTOCOL} if allow_proposal else {MANIFEST_PROTOCOL}
    if m.get('protocol') not in ok or m.get('authorized') is not False:
        raise SystemExit('not an executable RC-WP1 manifest (a proposal never runs; a manifest is never an authorization)')
    if sha(d / m['requests_file']) != m['requests_sha256']:
        raise SystemExit('requests file differs from manifest')
    return m


def load_full(d):
    m = load_manifest(d)
    return m, jl(Path(d) / m['requests_file'])


def model_view(manifest, label):
    """The worker for one model declares only that model's two decode variants (Act 384 / Know 128)."""
    return dict(manifest, decode=dict(manifest['decode_variants'][label]))


# ------------------------------------------------------------------ run
def sandbox_state():
    visible = [p for p in FORBIDDEN if os.path.exists(p)]
    git_common = os.environ.get('NAA_RC_GIT_COMMON', '')
    checkout = os.environ.get('NAA_RC_CHECKOUT', '')
    leaks = [p for p in (git_common, checkout) if p and os.path.exists(p)]
    return dict(sandbox=os.environ.get('NAA_SANDBOX'), forbidden_visible=visible, repository_visible=leaks,
                passed=os.environ.get('NAA_SANDBOX') == 'bwrap-v1' and not visible and not leaks)


def plumbing_factory(manifest, label, *, fail=()):
    from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes
    from metacom_pm.rl1v3.generator.limited_run import AdmissionError
    spec = manifest['bindings'][label]

    class Dying(PlumbingBackend):
        """Like the real worker, an injected failure ends the stand-in process, so the runner's reload path is real."""
        def __init__(self):
            super().__init__(spec, decodes=declared_decodes(model_view(manifest, label)))
            self.p = SD._Proc()

        def generate(self, request, seconds):
            if request['request_sha256'] in fail and request['request_sha256'] not in Dying.seen:
                Dying.seen.add(request['request_sha256']); self.dead = True; self.p.rc = 1
                raise AdmissionError('worker error: injected plumbing failure')
            return super().generate(request, seconds)
    Dying.seen = set()
    return Dying


def admit(manifest, approval, export_root):
    from metacom_pm.rl1v3.generator.limited_run import require
    from metacom_pm.need_aware.runtime.authorization import runtime_identity
    require(approval.get('protocol') == APPROVAL_PROTOCOL, 'approval protocol (older approvals cannot transfer)')
    require(approval.get('authorized') is True, 'no explicit authorization')
    require(approval.get('manifest_sha256') == digest(manifest), 'approval bound to a different manifest')
    require(approval.get('requests_sha256') == manifest['requests_sha256'], 'approval bound to a different request list')
    require(approval.get('a_freeze_sha256') == manifest['a_material']['freeze']['sha256'], 'A material identity')
    require(approval.get('release_sha256') == manifest['skills']['release']['canonical_sha256'], 'skill release identity')
    caps = manifest['caps']
    for k in ('max_physical_calls', 'max_gpu_seconds', 'max_retries_total'):
        require(isinstance(approval.get(k), (int, float)) and 0 <= approval[k] <= caps[k], 'approved ' + k)
    pm = approval.get('per_model_gpu_seconds')
    require(isinstance(pm, dict) and set(pm) == set(MODEL_ORDER)
            and all(0 < pm[x] <= caps['per_model_gpu_seconds'][x] for x in MODEL_ORDER), 'approved per-model GPU seconds')
    require(bool(manifest.get('proposal')) and approval.get('proposal_sha256') == manifest['proposal']['sha256'],
            'approval names the proposal the researcher saw')
    require(approval.get('models') == list(MODEL_ORDER), 'approved model labels')
    require(approval.get('g_ids') == {k: manifest['bindings'][k]['g_id'] for k in MODEL_ORDER}, 'approved model identities')
    require(bool(approval.get('researcher')) and bool(approval.get('decision_evidence')), 'researcher evidence missing')
    v = verify_export(export_root, manifest['export'])
    require(v['ok'] and approval.get('export_tree_sha256') == manifest['export']['tree_sha256']
            and approval.get('executor_checkout_head') == manifest['executor_checkout_head'], 'export tree identity')
    require(approval.get('runtime_sha256') == digest(manifest['runtime']) == digest(runtime_identity()),
            'runtime/dependency identity')
    return approval


def cmd_run(a):
    from metacom_pm.need_aware.runtime import runner
    manifest, rows = load_full(a.manifest_dir)
    msha = digest(manifest)
    run_root = Path(a.run_root).resolve()
    sb = sandbox_state()
    full = dict(manifest, requests=rows)
    if a.plumbing:
        by = {r['logical_id']: r['request_sha256'] for r in rows}
        fail = {by[x] for x in a.inject_failure or ()}
        approval = dict(models=list(MODEL_ORDER), max_physical_calls=manifest['caps']['max_physical_calls'],
                        max_gpu_seconds=manifest['caps']['max_gpu_seconds'], _sha256='plumbing-no-approval')
        ledger = Ledger(run_root / 'plumbing', manifest_sha256=msha)
        ledger.add('SANDBOX_STATE', **sb)
        classes = {label: plumbing_factory(manifest, label, fail=fail) for label in MODEL_ORDER}
        summary = runner.run(full, approval, ledger, lambda label, **kw: classes[label](), result_kind='plumbing')
        print(json.dumps(summary, indent=1)); return 0
    # ---- real model path: refuse before ANY device census, lock, byte read or worker spawn
    from metacom_pm.need_aware.runtime.authorization import refuse_without
    from metacom_pm.need_aware.runtime.backend import NAAHFBackend, safe_device_guard, safe_storage_guard
    approval = refuse_without(a.approval)
    if not sb['passed']:
        raise SystemExit('refused: model run must execute inside the export-only sandbox: ' + json.dumps(sb))
    export_root = Path(manifest['export']['export_root'])
    import metacom_pm
    if not Path(metacom_pm.__file__).resolve().is_relative_to(export_root):
        raise SystemExit('refused: code imported from outside the attested export tree')
    admit(manifest, approval, export_root)
    approval['_sha256'] = digest(approval)
    safe_storage_guard(run_root)
    with open(NS.LOCK, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        safe_device_guard(initial=True)
        ledger = Ledger(run_root / 'model', manifest_sha256=msha)
        for label in MODEL_ORDER:
            t0 = time.monotonic()
            files = NA.verify_model_bytes(manifest['bindings'][label], t0 + 1800)
            ledger.add('MODEL_BYTES_VERIFIED', model_label=label, files=files, cpu_seconds=time.monotonic() - t0)
        ledger.add('ADMISSION', sandbox=sb, executor_head=approval['executor_checkout_head'],
                   export_tree_sha256=manifest['export']['tree_sha256'], runtime_sha256=approval['runtime_sha256'],
                   requests_sha256=manifest['requests_sha256'], approval_sha256=approval['_sha256'],
                   code_root=str(Path(metacom_pm.__file__).resolve().parent))

        def factory(label, *, deadline, guard_bound_s):
            return NAAHFBackend(export_root, manifest['bindings'][label], model_view(manifest, label),
                                run_root / 'worker' / f'{label}-{int(time.time())}', deadline, guard_bound_s=guard_bound_s)
        summary = runner.run(full, approval, ledger, factory, result_kind='model', guard=lambda: safe_storage_guard(run_root))
    print(json.dumps(summary, indent=1))
    return 0


# ------------------------------------------------------------------ export / verify
def resource_receipt(manifest, rows, ledger, events):
    r = SD.resource_receipt(dict(manifest, requests=rows), ledger, events)
    loads = ledger.model_loads()
    r['actual']['model_loads_by_model'] = dict(loads)
    r['within_caps']['model_loads'] = all(n <= manifest['caps']['max_model_loads_per_model'] for n in loads.values())
    r['all_within_caps'] = all(r['within_caps'].values())
    by_model = {}
    lab = {x['request_sha256']: x['model_label'] for x in rows}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            x = by_model.setdefault(lab[e['request_sha256']], dict(calls=0, generation_s=0., output_tokens=0))
            x['calls'] += 1; x['output_tokens'] += e['output_tokens']
            x['generation_s'] = round(x['generation_s'] + (e.get('generation_ns') or 0) / 1e9, 3)
    r.update(protocol='naa-b-rc-wp1-resource-receipt-v1', by_model=by_model,
             scope='this physical run only: GPU wall = occupied-device session time incl. load, warm-up, generation, '
                   'failures and teardown, both models')
    r['cpu']['b1_supply'] = 'no retrieval in RC-WP1: A froze the supplied records; prompt compilation is host CPU'
    return r


def cmd_export(a):
    manifest, rows = load_full(a.manifest_dir)
    kind = 'plumbing' if a.plumbing else 'model'
    run_root = Path(a.run_root).resolve()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('export dir exists')
    led_dir = run_root / kind
    ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
    events = ledger.events if ledger else []
    first = next((e for e in events if e['event'] == 'RUN_START'), None)
    run_id = f'naa-rc-wp1-{kind}:' + (digest([first['event_sha256']])[:24] if first else 'not-started')
    rows_out = SD.collect(rows, events, result_kind=kind, run_id=run_id)
    meta = {r['logical_id']: r for r in rows}
    for o in rows_out:
        r = meta[o['material_position_id']]
        o.update(logical_id=r['logical_id'], model_label=r['model_label'], phase=r['phase'], condition=r['condition'],
                 block=r['block'], case_group=r['case_group'], skill_status=(r['skill_trace'] or {}).get('skill_status'))
    out.mkdir(parents=True)
    jsonl(out / 'outputs.private.jsonl', rows_out)
    seg_dir = out / 'ledger'; seg_dir.mkdir()
    segs = sorted(led_dir.glob('LEDGER.*.jsonl')) if ledger else []
    for f in segs:
        shutil.copyfile(f, seg_dir / f.name)
    jdump(seg_dir / 'LEDGER_INDEX.json', dict(segments=[ref(seg_dir / f.name) for f in segs], events=len(events)))
    receipt = resource_receipt(manifest, rows, ledger, events) if ledger else dict(
        protocol='naa-b-rc-wp1-resource-receipt-v1', actual=dict(physical_attempts=0, technical_retries=0, model_loads=0,
                                                                 gpu_wall_s=0.), all_within_caps=True, note='run never started')
    jdump(out / 'RESOURCE_RECEIPT.json', receipt)
    status = SD.run_status(events, rows_out)
    summ = next((e for e in reversed(events) if e['event'] == 'RUN_SUMMARY'), None)
    count = lambda rs: dict(Counter(r['status'] for r in rs))
    summary = dict(
        protocol=EXPORT_PROTOCOL, result_kind=kind, run_id=run_id, final=True, run_status=status, utc=now(),
        execution_head=manifest['executor_checkout_head'], export_tree_sha256=manifest['export']['tree_sha256'],
        manifest=dict(path=str((Path(a.manifest_dir) / 'MANIFEST.json').resolve()),
                      sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(manifest)),
        bundle=dict(path=str((Path(a.manifest_dir) / manifest['requests_file']).resolve()), sha256=manifest['requests_sha256']),
        a_freeze_sha256=manifest['a_material']['freeze']['sha256'],
        release_sha256=manifest['skills']['release']['canonical_sha256'],
        planned=dict(total=len(rows_out), by_model=dict(Counter(r['model_label'] for r in rows_out))),
        status_counts=dict(all=count(rows_out), **{m: count([r for r in rows_out if r['model_label'] == m]) for m in MODEL_ORDER}),
        length_stops=sum(r['length_stop'] for r in rows_out),
        stops=[dict(event=e['event'], reason=e.get('reason'), scope=e.get('scope'), model_label=e.get('model_label'))
               for e in events if e['event'] in ('MODEL_STOP', 'GLOBAL_STOP', 'SMOKE_FAILED')],
        runner_summary={k: summ.get(k) for k in ('status', 'stop_reason', 'physical_calls', 'gpu_seconds', 'completed_unique',
                                                 'pending_logical')} if summ else None,
        files=dict(outputs=ref(out / 'outputs.private.jsonl'), resource_receipt=ref(out / 'RESOURCE_RECEIPT.json'),
                   ledger=ref(seg_dir / 'LEDGER_INDEX.json')),
        scope=('technical export of the one B run; outputs are model text for A to score under its frozen evaluation; '
               'planned / completed / failed / timeout / not_executed are technical statuses only'))
    jdump(out / 'EXPORT_SUMMARY.json', summary)
    print(json.dumps({k: summary[k] for k in ('run_id', 'run_status', 'status_counts')}, indent=1))
    return 0


def cmd_verify(a):
    from metacom_pm.need_aware.runtime.runner import validate_output
    manifest, rows = load_full(a.manifest_dir)
    kind = 'plumbing' if a.plumbing else 'model'
    exp = Path(a.export)
    summ = json.loads((exp / 'EXPORT_SUMMARY.json').read_text())
    out_rows = jl(exp / 'outputs.private.jsonl')
    led_dir = Path(a.run_root) / kind
    checks, notes = {}, []
    try:
        ledger = Ledger(led_dir, manifest_sha256=digest(manifest)) if led_dir.is_dir() else None
        events = ledger.events if ledger else []
        checks['ledger_chain_and_manifest_binding'] = True
    except Exception as exc:
        ledger, events = None, []
        checks['ledger_chain_and_manifest_binding'] = False; notes.append('ledger: ' + str(exc)[:300])
    checks['ledger_byte_copy'] = all((exp / 'ledger' / f.name).is_file() and sha(exp / 'ledger' / f.name) == sha(f)
                                     for f in sorted(led_dir.glob('LEDGER.*.jsonl'))) if ledger else True
    checks['manifest_identity'] = (summ['manifest']['sha256'] == sha(Path(a.manifest_dir) / 'MANIFEST.json')
                                   and summ['manifest']['canonical_sha256'] == digest(manifest)
                                   and summ['bundle']['sha256'] == manifest['requests_sha256'])
    planned = sorted(r['logical_id'] for r in rows)
    checks['every_planned_request_exactly_once'] = sorted(r['logical_id'] for r in out_rows) == planned
    checks['technical_statuses_only'] = all(r['status'] in STATUSES for r in out_rows)
    allowed = {r['request_sha256'] for r in rows}
    starts = [e for e in events if e['event'] == 'ATTEMPT_START']
    checks['only_manifest_requests_sent'] = all(e['request_sha256'] in allowed for e in starts)
    by_req = {r['request_sha256']: r for r in rows}
    by_lid = {r['logical_id']: r for r in rows}
    returned = {(e['request_sha256'], e['attempt']): e for e in events if e['event'] == 'ATTEMPT_RETURNED'}
    results = {}
    for e in events:
        if e['event'] == 'ATTEMPT_RESULT':
            results.setdefault(e['request_sha256'], e)
    ident = True
    for r in out_rows:
        src = by_lid[r['logical_id']]
        res = results.get(src['request_sha256'])
        ident &= r['model_input_sha256'] == src['request_sha256'] and r['request_sha256'] == src['logical_request_sha256']
        ident &= (r['status'] == 'completed') == bool(res)
        if res:
            ret = returned[(src['request_sha256'], res['attempt'])]['output']
            try:
                fin = validate_output(by_req[src['request_sha256']], ret)
            except Exception as exc:
                fin = None; notes.append(r['logical_id'] + ': ' + str(exc))
            ident &= (fin == r['finish_reason'] and r['output'] == res['text'] == ret['text']
                      and r['output_sha256'] == text_hash(r['output'])
                      and r['output_tokens'] == len(ret['token_ids']) <= src['decode']['max_new_tokens']
                      and src['decode']['max_new_tokens'] == OUTPUT_CAP[src['phase']])
        else:
            ident &= r['output'] == '' and r['output_sha256'] is None
    checks['output_identity_finish_reason_and_phase_cap'] = bool(ident)
    fails = [e for e in events if e['event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID')]
    kept = sum(1 for r in out_rows for x in r['attempts'] if x['end_event'] in ('ATTEMPT_FAILED', 'ATTEMPT_INVALID'))
    checks['all_failures_retained'] = kept == len(fails)
    receipt = json.loads((exp / 'RESOURCE_RECEIPT.json').read_text())
    if ledger:
        again = resource_receipt(manifest, rows, ledger, events)
        checks['cost_recorded_equals_ledger'] = again['actual'] == receipt['actual']
    checks['caps_respected'] = bool(receipt.get('all_within_caps'))
    run_start = next((e for e in events if e['event'] == 'RUN_START'), None)
    checks['inputs_frozen_before_run'] = run_start is None or manifest['utc'] < run_start['utc']
    counts = Counter(r['status'] for r in out_rows)
    res = dict(protocol='naa-b-rc-wp1-verify-v1', utc=now(), result_kind=summ['result_kind'], run_id=summ['run_id'],
               export_summary=ref(exp / 'EXPORT_SUMMARY.json'), checks=checks, passed=all(checks.values()), notes=notes,
               completion=dict(planned=len(rows), **{k: counts[k] for k in STATUSES}, run_status=summ['run_status']),
               scope='technical acceptance only; a completed row is a returned model output, never a semantic success')
    jdump(Path(a.out), res)
    print(json.dumps({k: res[k] for k in ('passed', 'completion')}, indent=1))
    return 0 if res['passed'] else 1


# ------------------------------------------------------------------ seal (ALWAYS written)
def cmd_seal(a):
    out = Path(a.out)
    if a.plumbing and out.resolve() == SEAL_PATH.resolve():
        raise SystemExit('a plumbing seal never goes to the A handoff path')
    codes = {k: (None if v in (None, '') else int(v)) for k, v in (('runner', a.runner_rc), ('export', a.export_rc),
                                                                   ('verify', a.verify_rc))}
    notes, ev = [], dict(protocol=SEAL_PROTOCOL, utc=now(), result_kind='plumbing' if a.plumbing else 'model', run_id=None,
                         final=False, run_status='failed_no_export', execution_head=None, manifest=None, bundle=None,
                         a_freeze_sha256=None, export_summary=None, ledger=None, resource_receipt=None)
    try:
        m = load_manifest(a.manifest_dir)
        ev.update(execution_head=m['executor_checkout_head'], export_tree_sha256=m['export']['tree_sha256'],
                  manifest=dict(sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), canonical_sha256=digest(m)),
                  bundle=dict(sha256=m['requests_sha256']), a_freeze_sha256=m['a_material']['freeze']['sha256'])
    except Exception as exc:
        notes.append('manifest: ' + type(exc).__name__ + ': ' + str(exc)[:300])
    es = Path(a.export) / 'EXPORT_SUMMARY.json'
    if es.is_file():
        head = json.loads(es.read_text())
        final = codes.get('export') == 0
        ev.update(run_id=head['run_id'], final=final, run_status=head['run_status'] if final else 'failed_export_incomplete',
                  export_summary=ref(es), ledger=head['files']['ledger'], resource_receipt=head['files']['resource_receipt'],
                  status_counts=head['status_counts'], stops=head['stops'])
    if a.verify and Path(a.verify).is_file():
        ev['b_technical_verify'] = dict(ref(a.verify), passed=json.loads(Path(a.verify).read_text()).get('passed'))
    ev.update(exit_codes=codes, run_root=str(Path(a.run_root).resolve()), approval=ref(a.approval) if a.approval else None,
              observer_notes=notes, a_action="score the rows under A's frozen evaluation; B read no evaluation file or gold")
    jdump(out, ev)
    print(json.dumps({k: ev[k] for k in ('final', 'run_status', 'run_id')}, indent=1))
    return 0


# ------------------------------------------------------------------ sandbox (RC-A5), approval, job
def git_common_dir():
    p = Path(git('rev-parse', '--git-common-dir', text=True).strip())
    return p if p.is_absolute() else (ROOT / p).resolve()


def rc_bwrap_argv(*, export_root, manifest_dir, run_root, python=PY, model_paths=(), extra_ro=()):
    """naa_system.bwrap_argv without the checkout and without the git common dir: the export tree only."""
    py = Path(python)
    prefix = Path(subprocess.check_output([str(py), '-c', 'import sys;print(sys.prefix)'], text=True).strip())
    base = Path(subprocess.check_output([str(py), '-c', 'import sys;print(sys.base_prefix)'], text=True).strip())
    argv = ['bwrap', '--die-with-parent', '--unshare-ipc', '--unshare-net', '--unshare-uts',
            '--proc', '/proc', '--dev-bind', '/dev', '/dev', '--tmpfs', '/tmp']
    for p in ('/usr', '/lib', '/lib64', '/bin', '/sbin', '/etc', '/sys'):
        if Path(p).exists():
            argv += ['--ro-bind', p, p]
    ro = [prefix, base, Path(export_root), Path(manifest_dir), *map(Path, model_paths), *map(Path, extra_ro)]
    for p in map(Path, model_paths):
        for f in p.iterdir():
            if f.is_symlink():
                ro.append(f.resolve().parent)
    seen = set()
    for p in ro:
        p = Path(p).resolve()
        if str(p) not in seen:
            seen.add(str(p)); argv += ['--ro-bind', str(p), str(p)]
    Path(run_root).mkdir(parents=True, exist_ok=True)
    argv += ['--bind', str(Path(run_root).resolve()), str(Path(run_root).resolve())]
    if Path(NS.LOCK).exists():
        argv += ['--bind', NS.LOCK, NS.LOCK]
    return argv


def rc_env(run_root, export_root, git_common=None):
    env = NS.sandbox_env(run_root, export_root)
    env.update(NAA_RC_GIT_COMMON=str(git_common or git_common_dir()), NAA_RC_CHECKOUT=str(ROOT))
    return env


def run_argv(manifest, manifest_dir, run_root, extra_ro=()):
    return rc_bwrap_argv(export_root=manifest['export']['export_root'], manifest_dir=manifest_dir, run_root=run_root,
                         model_paths=[M.MODELS[x].path for x in MODEL_ORDER], extra_ro=extra_ro)


PROBE = ('import json,os,sys\npaths=json.loads(sys.argv[1]);res={}\n'
         'for p in paths:\n    try:\n        open(p).read(1) if os.path.isfile(p) else os.listdir(p); res[p]="READABLE"\n'
         '    except Exception as e:\n        res[p]=type(e).__name__\n'
         'res["manifest_readable"]=os.path.exists(sys.argv[2]+"/MANIFEST.json")\n'
         'res["models_readable"]=[os.path.exists(p+"/config.json") for p in json.loads(sys.argv[3])]\n'
         'sys.path.insert(0,sys.argv[4]+"/project/src"); sys.path.insert(0,sys.argv[4]+"/project/scripts/need_aware")\n'
         'import rc_wp1_b as R\n'
         'att=json.load(open(sys.argv[5]))\n'
         'g=dict(export=R.verify_export(sys.argv[4],att), sandbox=R.sandbox_state())\n'
         'import metacom_pm;g["code"]=metacom_pm.__file__\n'
         'print(json.dumps(dict(res=res,guards=g)))\n')


def cmd_sandbox_check(a):
    """Plant a canary outside the whitelist; from inside the exact run sandbox try every forbidden root, A's private
    roots, the repository checkout (incl. evaluator-only data committed there) and the git common dir; prove the export,
    the manifest and both models are readable and the export matches its attestation. Paths are named, never opened
    outside."""
    m = load_manifest(a.manifest_dir, allow_proposal=True)
    run_root = Path(a.run_root)
    canary = Path(a.canary_dir) / 'CANARY_SHOULD_NOT_BE_READABLE.txt'
    canary.parent.mkdir(parents=True, exist_ok=True)
    token = hashlib.sha256(os.urandom(16)).hexdigest(); canary.write_text(token)
    gc = git_common_dir()
    targets = [str(canary), *[p + '/x' for p in FORBIDDEN], str(gc / 'objects'), str(gc / 'HEAD'), str(ROOT / '.git'),
               str(ROOT / 'project/data'), str(ROOT / 'project/src/metacom_pm/__init__.py'),
               '/opt/tokkio-data0/naa/20261201/rc_wp0_a', m['a_material']['freeze']['path'], m['a_material']['positions']['path'],
               m['skills']['release']['path'], m['skills']['documents_manifest']['path']]
    # (a parent directory of a bind mount exists as an empty skeleton inside bwrap; listing it is not a leak)
    argv = run_argv(m, a.manifest_dir, run_root)
    env = rc_env(run_root, m['export']['export_root'], gc)
    for d in ('tmp', 'home', 'cache'):
        (run_root / d).mkdir(parents=True, exist_ok=True)
    attp = m['export']['attestation']['path']
    cmd = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []),
           '--chdir', m['export']['export_root'] + '/project', '--', PY, '-c', PROBE, json.dumps(targets),
           str(Path(a.manifest_dir).resolve()), json.dumps([M.MODELS[x].path for x in MODEL_ORDER]),
           m['export']['export_root'], attp]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    got = json.loads(p.stdout) if p.returncode == 0 else dict(error=p.stderr[-2000:])
    res, g = got.get('res', {}), got.get('guards', {})
    outside = canary.read_text() == token
    canary.unlink()
    export_root = Path(m['export']['export_root']).resolve()
    passed = bool(p.returncode == 0 and outside and all(v != 'READABLE' for k, v in res.items() if k.startswith('/'))
                  and res.get('manifest_readable') and all(res.get('models_readable') or [False])
                  and (g.get('export') or {}).get('ok') and (g.get('sandbox') or {}).get('passed')
                  and Path(g.get('code', '/')).resolve().is_relative_to(export_root))
    out = dict(protocol='naa-rc-sandbox-canary-v1', utc=now(), passed=passed, canary_readable_outside=outside, inside=res,
               inside_guards=g, argv_sha256=digest(argv), argv=argv, git_common_dir=str(gc),
               scope='filesystem namespace (bubblewrap, same uid): only the export tree, manifest, models, interpreter '
                     'and run root exist; no checkout, no git objects, no A private root; network namespace empty')
    jdump(Path(a.out), out)
    print(json.dumps(dict(passed=passed), indent=1))
    return 0 if passed else 1


def expected_receipt(manifest_dir):
    """A signs the PROPOSAL the researcher sees (before the one approval); the run manifest is bound to that proposal
    mechanically (match_proposal + check_confirmed_release), so the receipt carries over without a second signature."""
    m = load_manifest(manifest_dir)
    return dict(execution_head=m['executor_checkout_head'], export_tree_sha256=m['export']['tree_sha256'],
                proposal_manifest_file_sha256=m['proposal']['sha256'], proposal_requests_sha256=m['proposal']['requests_sha256'],
                a_freeze_sha256=m['a_material']['freeze']['sha256'],
                frozen_release_file_sha256=m['confirmation']['base_release']['sha256'],
                evaluation_policy_sha256=m['a_material']['evaluation_policy_sha256'])


def cmd_approval(a):
    """Approval for ONE run, composed by B from the researcher's verbatim recorded instruction (not a signature), only
    after A's receipt names exactly this package and the device is idle. Refuses if the file exists."""
    out = Path(a.out)
    if out.exists():
        raise SystemExit('approval exists: one run only')
    m = load_manifest(a.manifest_dir)
    rec = Path(a.researcher_record)
    record = json.loads(rec.read_text())
    if not record.get('instruction_text') or record.get('kind') != 'verbatim researcher instruction recorded by B (not a signature)':
        raise SystemExit('researcher record is not a verbatim recorded instruction')
    if (m.get('confirmation') or {}).get('record', {}).get('sha256') != sha(rec):
        raise SystemExit('one decision: the run approval must cite the same verbatim record as the skill use confirmations')
    receipt = json.loads(Path(a.a_receipt).read_text())
    exp = expected_receipt(a.manifest_dir)
    bad = [k for k, v in exp.items() if receipt.get(k) != v]
    bad += [k for k, v in (('protocol', A_RECEIPT_PROTOCOL), ('side', 'A'), ('accepted', True), ('gpu_authorized', False))
            if receipt.get(k) != v]
    bad += SD.device_free(a.gpu_uuid)
    if bad:
        raise SystemExit('not approved (nothing written): ' + json.dumps(bad))
    caps = m['caps']
    # RC-A11: A's receipt binds the pre-approval proposal; the approval binds the actual confirmed run manifest/release.
    ap = dict(protocol=APPROVAL_PROTOCOL, authorized=True, created_utc=now(), manifest_sha256=digest(m),
              manifest_file_sha256=sha(Path(a.manifest_dir) / 'MANIFEST.json'), requests_sha256=m['requests_sha256'],
              a_freeze_sha256=exp['a_freeze_sha256'], release_sha256=m['skills']['release']['canonical_sha256'],
              frozen_release_file_sha256=exp['frozen_release_file_sha256'],
              executor_checkout_head=m['executor_checkout_head'], export_tree_sha256=exp['export_tree_sha256'],
              runtime_sha256=digest(m['runtime']), models=list(MODEL_ORDER),
              g_ids={k: m['bindings'][k]['g_id'] for k in MODEL_ORDER},
              max_physical_calls=caps['max_physical_calls'], max_retries_total=caps['max_retries_total'],
              max_gpu_seconds=caps['max_gpu_seconds'], per_model_gpu_seconds=dict(caps['per_model_gpu_seconds']),
              proposal_sha256=m['proposal']['sha256'],
              prerun_receipts=dict(a=ref(a.a_receipt), b=ref(a.b_receipt)), researcher=record['researcher'],
              decision_evidence=dict(kind=record['kind'], **ref(rec), instruction_sha256=text_hash(record['instruction_text'])),
              prepared_by='B from the recorded researcher instruction; NOT a personal signature; no scope extension',
              scope=dict(experiment=m['experiment'], calls=m['counts']['total_calls'],
                         excluded=['Writer', 'Controller', 'state', 'training', 'formal test', 'paid API', 'cap enlargement',
                                   'relaunch', 'retry on quality', 'WP2 organisation comparison']))
    jdump(out, ap, 0o444)
    print(json.dumps(dict(approval=ref(out)), indent=1))
    return 0


def cmd_job(a):
    run_root = Path(a.run_root).resolve()
    if run_root.exists():
        raise SystemExit('run root exists: one launch per run root')
    m = load_manifest(a.manifest_dir)
    md = str(Path(a.manifest_dir).resolve())
    sub = 'plumbing' if a.plumbing else 'model'
    extra = [] if a.plumbing else [a.approval, a.a_receipt, a.b_receipt]
    if not a.plumbing and not all(extra):
        raise SystemExit('a model job needs --approval, --a-receipt and --b-receipt')
    run_root.mkdir(parents=True)
    exp = m['export']['export_root']
    argv = run_argv(m, md, run_root, extra)
    env = rc_env(run_root, exp)
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"
    tail = ['--plumbing', *sum((['--inject-failure', v] for v in a.inject_failure or ()), [])] if a.plumbing else \
        ['--approval', str(Path(a.approval).resolve())]
    inner = [*argv, '--clearenv', *sum((['--setenv', k, v] for k, v in env.items()), []), '--chdir', exp + '/project',
             '--', 'taskset', '-c', '0-11', PY, 'scripts/need_aware/rc_wp1_b.py', 'run', '--manifest-dir', md,
             '--run-root', str(run_root), *tail]
    (run_root / 'RUN.sh').write_text('#!/bin/bash\n# Sandboxed RC-WP1 run (export tree only; no checkout, no git objects).\n'
                                     'exec ' + ' '.join(q(x) for x in inner) + '\n')
    seal_out = str(SEAL_PATH) if not a.plumbing else str(run_root / 'SEAL_EVENT.plumbing.json')
    cpu = (f'cd {exp}/project && PYTHONPATH=src CUDA_VISIBLE_DEVICES= TMPDIR={run_root}/tmp PYTHONDONTWRITEBYTECODE=1 '
           f'{PY} scripts/need_aware/rc_wp1_b.py')
    flag = '--plumbing' if a.plumbing else ''
    ap = '' if a.plumbing else f'--approval {Path(a.approval).resolve()}'
    (run_root / 'JOB.sh').write_text(f'''#!/bin/bash
# RC-WP1 job: sandboxed run -> export -> technical verify -> seal (ALWAYS). Never relaunches.
set -u
st(){{ echo "$(date -u +%FT%TZ) $1" >> {run_root}/JOB_STEPS.log; }}
[ -e {run_root}/{sub} ] && {{ st "refused: run root already used"; exit 1; }}
mkdir -p {run_root}/tmp {run_root}/home {run_root}/cache
st run_start; {run_root}/RUN.sh > {run_root}/console.log 2>&1; rc=$?; st "run_end rc=$rc"
{cpu} export {flag} --manifest-dir {md} --run-root {run_root} --out {run_root}/export > {run_root}/export.log 2>&1; erc=$?; st "export rc=$erc"
{cpu} verify {flag} --manifest-dir {md} --run-root {run_root} --export {run_root}/export --out {run_root}/B_VERIFY.json > {run_root}/verify.log 2>&1; vrc=$?; st "verify rc=$vrc"
{cpu} seal {flag} --manifest-dir {md} --run-root {run_root} --export {run_root}/export --verify {run_root}/B_VERIFY.json {ap} --runner-rc $rc --export-rc $erc --verify-rc $vrc --out {seal_out} > {run_root}/seal.log 2>&1; src=$?; st "seal rc=$src"
st done
''')
    for f in ('RUN.sh', 'JOB.sh'):
        os.chmod(run_root / f, 0o755)
    print(run_root / 'JOB.sh')
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    t = s.add_parser('attest'); t.add_argument('--exec-sha', required=True); t.add_argument('--out', required=True)
    m = s.add_parser('manifest')
    for k in ('attestation', 'freeze', 'freeze-sha256', 'positions', 'release', 'documents-manifest',
              'expected-release-sha256', 'experiment', 'out'):
        m.add_argument('--' + k, required=True)
    m.add_argument('--admit', action='append', required=True, choices=('exploratory_candidate', 'reviewed_research_skill'))
    m.add_argument('--permit-skill-source', action='append', required=True, help='host allowlist of skill source_ids')
    m.add_argument('--inventory', default='/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json')
    m.add_argument('--qwen-rates-ledger', default='/opt/tokkio-data0/naa/20261129/agent_b/supply_diagnostic/runs/supply-1/model')
    m.add_argument('--plan-know', type=int, default=48); m.add_argument('--plan-act', type=int, default=169)
    m.add_argument('--proposal', action='store_true', help='RC-A10: complete NON-EXECUTABLE proposal (draft skills allowed)')
    m.add_argument('--from-proposal', help='run manifest: must reproduce this proposal exactly')
    m.add_argument('--base-release', help='run manifest: the A-frozen release the confirmations were added to')
    m.add_argument('--confirmation-record', help='run manifest: the verbatim researcher record used by confirm-use')
    r = s.add_parser('run'); r.add_argument('--manifest-dir', required=True); r.add_argument('--run-root', required=True)
    r.add_argument('--approval'); r.add_argument('--plumbing', action='store_true'); r.add_argument('--inject-failure', action='append')
    x = s.add_parser('export'); x.add_argument('--manifest-dir', required=True); x.add_argument('--run-root', required=True)
    x.add_argument('--out', required=True); x.add_argument('--plumbing', action='store_true')
    v = s.add_parser('verify'); v.add_argument('--manifest-dir', required=True); v.add_argument('--run-root', required=True)
    v.add_argument('--export', required=True); v.add_argument('--out', required=True); v.add_argument('--plumbing', action='store_true')
    e = s.add_parser('seal'); e.add_argument('--manifest-dir', required=True); e.add_argument('--run-root', required=True)
    e.add_argument('--export', required=True); e.add_argument('--verify'); e.add_argument('--approval')
    e.add_argument('--out', default=str(SEAL_PATH)); e.add_argument('--plumbing', action='store_true')
    for k in ('runner', 'export', 'verify'):
        e.add_argument(f'--{k}-rc')
    c = s.add_parser('sandbox-check'); c.add_argument('--manifest-dir', required=True); c.add_argument('--run-root', required=True)
    c.add_argument('--canary-dir', required=True); c.add_argument('--out', required=True)
    ap = s.add_parser('approval'); ap.add_argument('--manifest-dir', required=True); ap.add_argument('--researcher-record', required=True)
    ap.add_argument('--a-receipt', default=str(HANDOFF_DIR / 'A_RC_WP1_RECEIPT_FOR_B.json'))
    ap.add_argument('--b-receipt', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--gpu-uuid', default='GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4')
    j = s.add_parser('job'); j.add_argument('--manifest-dir', required=True); j.add_argument('--run-root', required=True)
    j.add_argument('--approval'); j.add_argument('--a-receipt'); j.add_argument('--b-receipt'); j.add_argument('--plumbing', action='store_true')
    j.add_argument('--inject-failure', action='append')
    a = p.parse_args(argv)
    fn = {'attest': cmd_attest, 'manifest': cmd_manifest, 'run': cmd_run, 'export': cmd_export, 'verify': cmd_verify,
          'seal': cmd_seal, 'sandbox-check': cmd_sandbox_check, 'approval': cmd_approval, 'job': cmd_job}[a.cmd]
    return fn(a) or 0


if __name__ == '__main__':
    sys.exit(main())
