#!/usr/bin/env python3
"""RC-WP0 CPU preparation (B). Never creates an approval, never loads a model, never opens evaluation material.

  release-audit  A's original check: release structure, legal procedures (+ optional source-document verification)
  legacy-audit   the historical RS records (NAA jrs-procedure + journal TIP35 candidates) against the new release
                 fields and their local source files: structure, hashes and span location only (no qualification)
  compile-wp1    A's position material + release -> every WP1 logical request once (messages, hashes, native tokens)
                 and the planned / strict-worst GPU estimate from measured rates. Writes a private requests file.
                 Admission is never bypassed: the frozen release digest, the documents manifest, the experiment id and
                 the admitted statuses are required arguments (RC-A8).
  confirm-use    turn draft skills into exploratory_candidate ONLY from a verbatim recorded researcher instruction that
                 names each skill_id + version + experiment; writes a new release (new digest); nothing is inferred
  preview        review-pack renders (S1/S2 exactly as G would see them + native tokens) for ANY status; marked
                 preview_only; the compiler never uses this path.
Documents manifest = A's naa-rc-source-documents-manifest-v1: documents[{document_sha256, raw_path,
extracted_text_path, extracted_text_sha256, extraction}] (RC-A4/A7: original bytes and extracted text kept apart).
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.requirement_centric import diagnostics as D
from metacom_pm.need_aware.requirement_centric.contracts import LegalScope
from metacom_pm.need_aware.requirement_centric.providers import NORMALISATION, SKILL_FIELDS, SkillProvider, normalise

STATUS = dict(authorized=False, model_calls=0, training_steps=0, formal_tests_opened=0, network=False)
# Measured on this A6000 (supply-1 run, 2026-12-01, Qwen3.5-9B, same runner/worker); G0e has no open-reply measurement.
QWEN35_RATES = dict(source='naa supply-1 RESOURCE (13 calls, 2026-12-01)', prefill_tok_s=4850.1, decode_tok_s=21.209,
                    per_call_overhead_s=0.257, load_s=38.66, teardown_s=1.42, first_call_warmup_s=33.06,
                    new_length_warmup_s=8.27)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jl(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


# ------------------------------------------------------------------ documents / release audit
def load_documents(manifest_path):
    """{document_sha256: {'raw': bytes, 'text': str}} from A's manifest; every hash is re-checked here."""
    m = json.loads(Path(manifest_path).read_text())
    if m.get('protocol') != 'naa-rc-source-documents-manifest-v1':
        raise SystemExit('not a source documents manifest')
    docs, problems = {}, []
    for d in m['documents']:
        raw = Path(d['raw_path']).read_bytes()
        text = Path(d['extracted_text_path']).read_text(encoding='utf-8')
        if hashlib.sha256(raw).hexdigest() != d['document_sha256']:
            problems.append(d['document_sha256'][:12] + ': raw bytes differ')
        if hashlib.sha256(text.encode()).hexdigest() != d['extracted_text_sha256']:
            problems.append(d['document_sha256'][:12] + ': extracted text differs')
        docs[d['document_sha256']] = dict(raw=raw, text=text)
    if problems:
        raise SystemExit('documents manifest does not match the files: ' + '; '.join(problems))
    return docs, sha(manifest_path)


def provider_from(a):
    release = json.loads(a.release.read_text())
    docs, manifest_sha = load_documents(a.documents_manifest)
    try:
        return SkillProvider(release, expected_sha256=a.expected_release_sha256, documents=docs), manifest_sha
    except ValueError as exc:
        raise SystemExit('release refused: ' + str(exc))


def cmd_release_audit(a):
    release = json.loads(a.release.read_text())
    docs, manifest_sha = load_documents(a.documents_manifest) if a.documents_manifest else (None, None)
    provider = SkillProvider(release, expected_sha256=a.expected_release_sha256, documents=docs)
    scope = LegalScope('cpu-audit', 0, frozenset(), admit_statuses=frozenset(a.admit), experiment=a.experiment or '',
                       permitted_skill_sources=frozenset(a.permitted_source))
    statuses = {}
    for s in release['skills']:
        statuses[s['status']] = statuses.get(s['status'], 0) + 1
    out = dict(protocol='naa-rc-cpu-audit-v2', release_protocol=provider.protocol, release_status=release['status'],
               release_sha256=provider.release_sha256, expected_release_sha256=a.expected_release_sha256,
               skill_statuses=statuses, admitted=provider.admitted, documents_manifest_sha256=manifest_sha,
               documents=provider.document_check, legal_procedures=len(provider.catalog(scope)),
               experiment=a.experiment, admit_statuses=sorted(a.admit), status='CPU_ONLY_NOT_A_RUN_REQUEST', **STATUS)
    print(json.dumps(out, sort_keys=True))


RECORD_KIND = 'verbatim researcher instruction recorded by B (not a signature)'


def cmd_confirm_use(a):
    """The record holds the researcher's verbatim text plus B's transcription `confirmed: [{skill_id, version,
    experiment}]`; every transcribed item must name an existing draft skill. All other exploratory requirements are
    re-checked by SkillProvider on the written release (a missing fidelity cross-check or rights still refuse)."""
    record = json.loads(a.record.read_text())
    if record.get('kind') != RECORD_KIND or not record.get('instruction_text') or not record.get('researcher'):
        raise SystemExit('not a verbatim recorded researcher instruction')
    release = json.loads(a.release.read_text())
    if release.get('protocol') != 'naa-rc-skill-release-v2':
        raise SystemExit('use confirmations are recorded on a v2 release only')
    skills = {(s['skill_id'], s['version']): s for s in release['skills']}
    items = record.get('confirmed') or []
    if not items or any((c.get('skill_id'), c.get('version')) not in skills or not c.get('experiment') for c in items):
        raise SystemExit('every confirmation must name an existing skill_id + version and the experiment')
    from metacom_pm.need_aware.requirement_centric.providers import method_digest
    evidence = f'researcher-record:{sha(a.record)}:{a.record.resolve()}'
    for c in items:
        s = skills[(c['skill_id'], c['version'])]
        if s['status'] != 'draft':
            raise SystemExit('only a draft skill is upgraded by a use confirmation: ' + c['skill_id'])
        s['reviews'].append(dict(reviewer_id=record['researcher'], kind='human', role='researcher_use_confirmation',
                                 decision='accept', evidence_ref=evidence, scope=c['experiment']))
        s['status'] = 'exploratory_candidate'
        s['method_sha256'] = method_digest(s)
    release['release_id'] = a.release_id
    release['status'] = 'released'
    try:
        provider = SkillProvider(release)          # structure + every exploratory requirement re-checked
    except ValueError as exc:
        raise SystemExit('confirmation recorded but the skill is not an exploratory candidate: ' + str(exc))
    if a.out.exists():
        raise SystemExit('output exists')
    a.out.write_text(json.dumps(release, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(dict(protocol='naa-b-rc-use-confirmation-v1', out=str(a.out), release_sha256=provider.release_sha256,
                          upgraded=[f"{c['skill_id']}@{c['version']}" for c in items], record_sha256=sha(a.record),
                          **STATUS), sort_keys=True))


def cmd_preview(a):
    release = json.loads(a.release.read_text())
    provider = SkillProvider(release)
    count = lambda t: len(t.split())
    label = 'WHITESPACE_TOY_NOT_NATIVE'
    if a.native:
        from metacom_pm.need_aware.runtime import models as M
        count, label = M.NativeTokenizer(M.MODELS[a.native]).count, 'native:' + a.native
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for s in release['skills']:
        for mode in ('S2', 'S1'):
            p = provider.preview(s['skill_id'], s['version'], mode=mode, count_tokens=count)
            name = f"{s['skill_id'].replace(':', '_')}.{mode}.PREVIEW.txt"
            (a.out / name).write_text('PREVIEW ONLY - not a runtime delivery; status=' + p['status'] + '\n\n'
                                      + p['text'] + '\n')
            rows.append({k: p[k] for k in ('skill_id', 'version', 'status', 'mode', 'tokens', 'step_provenance')}
                        | dict(file=name, text_sha256=hashlib.sha256(p['text'].encode()).hexdigest()))
    (a.out / 'PREVIEW_INDEX.json').write_text(json.dumps(dict(protocol='naa-b-rc-skill-preview-v1', counter=label,
                                                             release_sha256=provider.release_sha256, rows=rows,
                                                             preview_only=True, **STATUS), indent=1) + '\n')
    print(json.dumps(dict(out=str(a.out), rows=len(rows), counter=label), sort_keys=True))


# ------------------------------------------------------------------ legacy audit
NEW_FIELD_SOURCES = {          # new release field -> legacy keys holding a candidate (presence only; A maps meaning)
    'purpose': ('objective', 'source_title'), 'entry_conditions': ('applicability', 'required_observable_conditions'),
    'required_inputs': (), 'steps': ('procedure', 'conditional_steps'), 'exclusions': ('exclusions',),
    'stop_conditions': ('stop_conditions',), 'execution_checks': (), 'allowed_adaptations': ('allowed_moves',),
    'family_id': (), 'reviews': ('professional_approval', 'professional_approved', 'review_status'),
}
OFFLINE_ONLY = ('positive_case_ids', 'negative_case_ids', 'illustrative_case_ids', 'case_examples')


def legacy_row(rec, origin, origin_sha, docs):
    sid = rec.get('candidate_id') or rec.get('skill_id')
    spans = []
    for s in rec['source_refs']:
        p = s['exact_paragraph']
        doc = docs.get(s['file'])
        loc = ('document_missing' if doc is None else 'document_hash_mismatch' if sha(doc) != s['file_sha256']
               else 'verbatim' if p in Path(doc).read_text(encoding='utf-8')
               else 'normalised' if normalise(p) in normalise(Path(doc).read_text(encoding='utf-8')) else 'absent')
        spans.append(dict(section=s.get('section'), url=s.get('url'), file=s['file'], file_sha256=s['file_sha256'],
                          paragraph_sha256=s['paragraph_sha256'],
                          paragraph_hash_ok=hashlib.sha256(p.encode()).hexdigest() == s['paragraph_sha256'],
                          chars=len(p), location=loc))
    steps = rec.get('procedure') or rec.get('conditional_steps') or []
    return dict(legacy_id=sid, origin=origin, origin_file_sha256=origin_sha, record_sha256=digest(rec),
                version=rec.get('version'), license_note=rec.get('license'), usage_scope=rec.get('usage_scope'),
                review=dict(professional_approval=rec.get('professional_approval', rec.get('professional_approved')),
                            review_status=rec.get('review_status')),
                legacy_keys=sorted(rec), new_fields_with_legacy_candidate=sorted(k for k, v in NEW_FIELD_SOURCES.items()
                                                                                 if any(x in rec for x in v)),
                new_fields_without_candidate=sorted(k for k, v in NEW_FIELD_SOURCES.items() if not any(x in rec for x in v)),
                step_count=len(steps), offline_only_fields_present=[k for k in OFFLINE_ONLY if rec.get(k)],
                spans=spans, release_status='draft_for_A_review (never qualified by this audit)')


def cmd_legacy_audit(a):
    docs = {Path(p).name: p for p in a.source_file}
    rows = []
    for origin in a.records:
        for rec in jl(origin):
            rows.append(legacy_row(rec, str(origin), sha(origin), docs))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(''.join(json.dumps(r, sort_keys=True) + '\n' for r in rows))
    spans = [s for r in rows for s in r['spans']]
    summary = dict(protocol='naa-b-rc-legacy-rs-audit-v1', records=len(rows), origins=sorted({r['origin'] for r in rows}),
                   spans=len(spans), file_hash_ok=sum(s['location'] != 'document_hash_mismatch' for s in spans),
                   paragraph_hash_ok=sum(s['paragraph_hash_ok'] for s in spans),
                   location={k: sum(s['location'] == k for s in spans) for k in
                             ('verbatim', 'normalised', 'absent', 'document_missing', 'document_hash_mismatch')},
                   professional_approval_true=sum(bool(r['review']['professional_approval']) for r in rows),
                   records_with_offline_only_case_ids=sum(bool(r['offline_only_fields_present']) for r in rows),
                   release_fields=list(SKILL_FIELDS), out=str(a.out), out_sha256=sha(a.out), **STATUS)
    print(json.dumps(summary, sort_keys=True, ensure_ascii=False))


# ------------------------------------------------------------------ WP1 compile + estimate
def estimate(rows, rates, *, plan_output, request_seconds=90, teardown_reserve=10):
    """Per model: planned and strict-worst GPU wall seconds with the supply-1 formula, per-row output caps."""
    r = rates
    call = lambda n_in, n_out: r['per_call_overhead_s'] + n_in / r['prefill_tok_s'] + n_out / r['decode_tok_s']
    warm = r['first_call_warmup_s'] + 2 * r['new_length_warmup_s']
    plan_calls = sum(call(x['input_tokens'], plan_output[x['phase']]) for x in rows)
    worst_calls = sum(call(x['input_tokens'], x['max_new_tokens']) for x in rows)
    biggest = max(x['input_tokens'] for x in rows)
    fail = 2 * request_seconds + teardown_reserve + r['load_s'] + r['first_call_warmup_s'] + call(biggest, 384)
    base = r['load_s'] + warm + worst_calls + teardown_reserve
    return dict(rates=r, calls=len(rows), input_tokens_total=sum(x['input_tokens'] for x in rows), input_tokens_max=biggest,
                plan_output_tokens=plan_output, planned_gpu_s=round(r['load_s'] + warm + plan_calls + r['teardown_s'], 1),
                worst_without_failure_gpu_s=round(base, 1), failure_allowance_gpu_s=round(fail, 1),
                worst_gpu_s=round(base + fail, 1))


def cmd_compile_wp1(a):
    provider, manifest_sha = provider_from(a)
    if not provider.admitted:
        raise SystemExit('release not admitted (digest or source documents); nothing compiled: '
                         + json.dumps(provider.document_check))
    if a.native:
        from metacom_pm.need_aware.runtime import models as M
        native = M.NativeTokenizer(M.MODELS[a.native])
        count, chat = native.count, lambda ms: len(native.chat_ids(ms))
    else:
        count, chat = (lambda t: len(t.split())), (lambda ms: sum(len(m['content'].split()) for m in ms))
    positions = [D.PositionMaterial.parse(r) for r in jl(a.material)]
    if len({p.position_id for p in positions}) != len(positions):
        raise SystemExit('duplicate position_id')
    rows = [r for p in positions for r in D.compile_position(p, skill_provider=provider, count_tokens=count,
                                                             chat_count_tokens=chat, input_cap=a.input_cap,
                                                             experiment=a.experiment, admit_statuses=a.admit,
                                                             permitted_skill_sources=a.permit_skill_source)]
    for r in rows:
        r['input_tokens'] = r['trace']['input_tokens']
    slots = D.wp1_slots([p.position_id for p in positions], [p.position_id for p in positions if p.block == 'joint'],
                        model_labels=('one',), d3_ineligible=[p.position_id for p in positions if not p.supply.explanation],
                        d2_ineligible=[p.position_id for p in positions if not p.supply.d2n])
    if len(slots) != len(rows):
        raise SystemExit('compiled rows differ from the slot schedule')
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(''.join(json.dumps(r, sort_keys=True, ensure_ascii=False) + '\n' for r in rows))
    est = estimate(rows, QWEN35_RATES, plan_output=dict(Know=a.plan_know, Act=a.plan_act)) if a.native == 'Qwen35' else None
    print(json.dumps(dict(protocol='naa-b-rc-wp1-compile-v1', positions=len(positions), logical_rows_per_model=len(rows),
                          by_phase={ph: sum(r['phase'] == ph for r in rows) for ph in ('Know', 'Act')},
                          counter=('native:' + a.native) if a.native else 'WHITESPACE_TOY_NOT_NATIVE',
                          release_sha256=provider.release_sha256, documents_manifest_sha256=manifest_sha,
                          normalisation=NORMALISATION, experiment=a.experiment, admit_statuses=sorted(a.admit),
                          skill_statuses_delivered=sorted({r['trace']['skill_trace']['skill_status'] for r in rows
                                                           if r['trace']['skill_trace']}),
                          material_sha256=sha(a.material),
                          out=str(a.out), out_sha256=sha(a.out), qwen35_estimate=est, **STATUS), sort_keys=True))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    statuses = ('exploratory_candidate', 'reviewed_research_skill')
    p = sub.add_parser('release-audit')
    p.add_argument('--release', type=Path, required=True)
    p.add_argument('--permitted-source', action='append', default=[])
    p.add_argument('--documents-manifest', type=Path)
    p.add_argument('--expected-release-sha256')
    p.add_argument('--experiment')
    p.add_argument('--admit', action='append', choices=statuses, default=[])
    p.set_defaults(func=cmd_release_audit)
    p = sub.add_parser('confirm-use')
    p.add_argument('--release', type=Path, required=True)
    p.add_argument('--record', type=Path, required=True)
    p.add_argument('--release-id', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(func=cmd_confirm_use)
    p = sub.add_parser('preview')
    p.add_argument('--release', type=Path, required=True)
    p.add_argument('--native', choices=('Qwen35', 'G0e'))
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(func=cmd_preview)
    p = sub.add_parser('legacy-audit')
    p.add_argument('--records', type=Path, nargs='+', required=True)
    p.add_argument('--source-file', nargs='+', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(func=cmd_legacy_audit)
    p = sub.add_parser('compile-wp1')
    p.add_argument('--material', type=Path, required=True)
    p.add_argument('--release', type=Path, required=True)
    p.add_argument('--documents-manifest', type=Path, required=True)
    p.add_argument('--expected-release-sha256', required=True)
    p.add_argument('--experiment', required=True)
    p.add_argument('--admit', action='append', choices=statuses, required=True)
    p.add_argument('--permit-skill-source', action='append', required=True)
    p.add_argument('--native', choices=('Qwen35', 'G0e'))
    p.add_argument('--input-cap', type=int, default=12000)
    p.add_argument('--plan-know', type=int, default=48)
    p.add_argument('--plan-act', type=int, default=169)
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(func=cmd_compile_wp1)
    a = ap.parse_args(argv)
    a.func(a)


if __name__ == '__main__':
    sys.exit(main())
