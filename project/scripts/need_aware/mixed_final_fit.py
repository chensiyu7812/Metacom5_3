#!/usr/bin/env python3
"""Compile one final G1 fit from actual, explicitly reviewed natural targets.

Uses the existing review export and B reader, not a new trainer. G1 positives
never depend on negative review. Negative evidence remains in its original
archive; this compiler adds no rejected branch. G2 stays NOT_RUN.
"""
import argparse
import collections
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys

from mixed_admit_human import checked_decisions, packet_digest
from mixed_final_interface import assert_isolated, verify_preparation
from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl


def positive_decisions(packet, export):
    # Ignore the *judgement* on the negative for G1 admission, while the existing
    # packet/output identity checks still bind the original evidence. Keep the
    # real export verbatim in the final release, never save this projection.
    projected = copy.deepcopy(export)
    for d in projected.get('decisions', []):
        d['negative'] = 'pending' if d.get('negative_output_sha256') else 'not_applicable'
    return checked_decisions(packet, projected)


def unique_views(accepted):
    counts = collections.Counter(r['view_id'] for r, _, _ in accepted)
    if any(n > 1 for n in counts.values()):
        raise ValueError('One target version per view across all packets, including original/revision')


def sealed_files(path):
    path = Path(path); seal = json.loads(path.read_text()); verified = {}
    if not seal.get('files'):
        raise ValueError('B part seal with file inventory required')
    for name, ident in seal['files'].items():
        p = path.parent / name
        if not p.is_file():
            p = Path(ident['source'])  # B hashes large request files in place
        if sha(p) != ident['sha256']:
            raise ValueError('B seal mismatch: ' + name)
        verified[name] = p
    return verified


def check_expansion(seal_path, sync):
    files = sealed_files(seal_path)
    request_file = files.get('manifest/requests.private.jsonl')
    if request_file is None:
        raise ValueError('Sealed expansion requests missing')
    expected = rows(Path(sync) / 'candidate96_cpu/requests.private.jsonl')
    actual = rows(request_file)
    # Runner manifest generation may add budget identity, but may not change
    # physical requests, inputs, decode or their frozen request identities.
    if {r['request_sha256'] for r in actual} != {r['request_sha256'] for r in expected} or len(actual) != 96:
        raise ValueError('Expansion differs from the frozen 96 H0/H2 requests')
    by_sha = {r['request_sha256']: r for r in expected}
    for r in actual:
        if r != by_sha[r['request_sha256']]:
            raise ValueError('Changed frozen expansion request')
    events = [r for name, p in files.items() if 'LEDGER.' in name for r in rows(p)]
    starts = [r for r in events if r.get('event') == 'ATTEMPT_START']
    summaries = [r for r in events if r.get('event') == 'RUN_SUMMARY']
    if not summaries or summaries[-1]['status'] != 'FINISHED' or summaries[-1].get('pending_logical'):
        raise ValueError('Expansion must be sealed complete before the single final fit')
    attempts = collections.Counter(r['request_sha256'] for r in starts)
    if not starts or len(starts) > 96 or any(n != 1 for n in attempts.values()) or not set(attempts) <= set(by_sha):
        raise ValueError('Extra calls, retries or nonfrozen requests in expansion ledger')
    outputs = {}
    for name, p in files.items():
        if name.startswith('export/predictions.'):
            for r in rows(p):
                if r['request_sha256'] not in by_sha:
                    raise ValueError('Unregistered expansion output')
                if r['status'] == 'completed':
                    if r['request_sha256'] in outputs or r['request_sha256'] not in attempts:
                        raise ValueError('Duplicate output or output without actual attempt')
                    outputs[r['request_sha256']] = r
    results = {r['request_sha256']: r for r in events if r.get('event') == 'ATTEMPT_RESULT'}
    for key, r in outputs.items():
        event = results.get(key)
        if event is None or event.get('text') != r['output'] or event.get('finish_reason') != r['finish_reason']:
            raise ValueError('Export differs from actual ledger output')
    return outputs, dict(seal_path=str(seal_path), seal_sha256=sha(Path(seal_path)), physical_calls=len(starts),
                         completed_outputs=len(outputs), fixed_denominator=48, fixed_requests=96, retries=0)


def validate_candidate(r, prep_packet, new_outputs, views, normals):
    if digest(r['normal_messages']) != r['normal_messages_sha256'] or textsha(r['chosen']['output']) != r['chosen']['output_sha256']:
        raise ValueError('Candidate bytes do not match their identities')
    old = prep_packet.get(r['review_id'])
    if old is not None:
        if r != old:
            raise ValueError('PR73 original/revision candidate changed')
        return
    v = views.get(r['view_id'])
    if v is None or r.get('kind', 'original') != 'original':
        raise ValueError('Only actual fixed expansion originals may extend the sealed eight revisions')
    if r['source_family'] != v['source_family'] or r['normal_messages'] != normals[r['view_id']]['R1_messages']:
        raise ValueError('Expansion source or normal student input mismatch')
    got = new_outputs.get(r['chosen']['request_sha256'])
    if got is None or got['task_id'] != r['view_id'] or got['output'] != r['chosen']['output']:
        raise ValueError('Candidate is not the actual sealed output of this view')
    if got['finish_reason'] == 'length':
        raise ValueError('An incomplete expansion output is not automatically a natural target')
    if r['full_source_records'] != v['records']:
        raise ValueError('Review packet must preserve complete actual source records')


def compile_final(preparation, sync, expansion_seal, reviews, b_runtime, out):
    prep, sync, out, b_runtime = map(Path, (preparation, sync, out, b_runtime))
    verify_preparation(prep)
    interface = json.loads((sync / 'INTERFACE.json').read_text())
    for name, ident in interface['files'].items():
        if sha(sync / name) != ident['sha256']:
            raise ValueError('Sync input changed: ' + name)
    outputs, expansion = check_expansion(expansion_seal, sync)
    original = {r['review_id']: r for r in rows(prep / 'REVIEW_QUEUE33.private.jsonl')}
    views = {r['view_id']: r for r in rows(sync / 'NEW_CANDIDATE_VIEWS48.private.jsonl')}
    # Released owner and source-family are different keys in the implicit views.
    # Preserve both identities from the exact frozen view, never substitute one.
    fit_views = {r['view_id']: r for r in rows(prep.parent / 'guidance48_v3/GUIDANCE_VIEWS.private.jsonl')}
    fit_views.update(views)
    normals = {r['view_id']: r for r in rows(sync / 'candidate96_cpu/NORMAL_INPUTS.private.jsonl')}
    accepted, exports = [], []
    for packet_path, export_path in reviews:
        packet, export = rows(packet_path), json.loads(Path(export_path).read_text())
        # Identity-check each submitted packet even if all of its choices remain pending.
        if packet_digest(packet) != export.get('packet_sha256'):
            raise ValueError('Human review packet identity mismatch')
        for r in packet:
            validate_candidate(r, original, outputs, views, normals)
        if any(d.get('positive') == 'accept' for d in export.get('decisions', [])):
            accepted.extend((r, d, export_path) for r, d in positive_decisions(packet, export))
        exports.append((packet_path, export_path))
    if not accepted:
        raise ValueError('G1 requires actual human-accepted natural supervision; auxiliary/support alone is not mixed learning')
    unique_views(accepted)
    aux = rows(prep / 'G1_AUXILIARY_FIT135.private.jsonl')
    natural = []
    for r, d, export_path in accepted:
        export = json.loads(Path(export_path).read_text())
        natural.append(dict(schema='naa-rl-train-fit-v1', example_id='final-natural-'+r['review_id'],
            group_id='final-natural-'+r['view_id'], owner_id=fit_views[r['view_id']]['owner_id'], split='fit', source_type='L1',
            source_family=r['source_family'], source_category=r['source_category'],
            source_ids=[x['source_id'] for x in r['full_source_records']], messages=r['normal_messages'],
            chosen=r['chosen']['output'], rejected=[], pair_mask=False, mode='natural', natural_target=True,
            target_origin=r.get('kind','original_actual_model_output'),
            verification=dict(accepted=True, human_judgement=True, reviewer=export['reviewer'],
                              reviewed_at=d['edited_at'], notes=d.get('notes',''), independent_human_gold=False),
            provenance=dict(view_id=r['view_id'], review_id=r['review_id'], human_export_sha256=sha(Path(export_path)),
                            output_sha256=r['chosen']['output_sha256'], original_output_sha256=r.get('original_output_sha256'),
                            chosen_arm=r['chosen'].get('arm'), chosen_request_sha256=r['chosen'].get('request_sha256'),
                            counts_as_original_model_success=r.get('kind') != 'minimal_revision',
                            negative_review='separate archived evidence; not a G1 positive admission prerequisite')))
    support = []
    for source in rows(sync / 'SUPPORT_REUSE7.private.jsonl'):
        r = copy.deepcopy(source)
        r.update(mode='support', natural_target=True, source_category='ESConv')
        r['provenance'].update(reused_source_row_sha256=digest(source), reuse_review_sha256=sha(sync/'SUPPORT_REUSE_REVIEW7.private.jsonl'))
        support.append(r)
    fit = aux + natural + support
    assert_isolated(fit, rows(sync / 'DEV104.runtime.private.jsonl'))
    if len(support)/len(fit) > .2:
        raise ValueError('Support protection exceeds the existing 20% cap')
    # Import the existing B CPU functions; no GPU entry or trainer mutation.
    sys.path.insert(0, str(b_runtime / 'project/src'))
    spec = importlib.util.spec_from_file_location('existing_b_run', b_runtime / 'project/scripts/need_aware/resource_learning_run.py')
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    B.refuse_rstar(fit)
    contract = B.T.validate_fit_rows(fit, forbidden_owners=set((sync/'FORBIDDEN_OWNERS_DEV104.txt').read_text().split()),
                                   forbidden_families=set((sync/'FORBIDDEN_FAMILIES_FIT.txt').read_text().split()))
    cfg = B.reader_cfg('G1','v21'); binding = B.M.bind_inventory(B.M.MODELS['Qwen35'], B.INV)
    native = B.M.NativeTokenizer(binding)
    enc, align = B.T.encode_reply(fit, B.T.native_encoder(native, B.T.TURN_END['Qwen35'], cfg['max_train_sequence']),
                                 eos_ids=binding.decode()['eos_token_id'], turn_end_id=B.T.TURN_END['Qwen35'])
    enc_by = {e['example_id']: e for e in enc}; plan, steps = B.fit_composition(fit, enc_by, cfg)
    accounts = [dict(example_id=r['example_id'], mode=r['mode'], source=r['source_category'],
                     prompt_tokens=enc_by[r['example_id']]['chosen'].prompt_tokens,
                     target_tokens=enc_by[r['example_id']]['chosen'].target_tokens) for r in fit]
    totals = collections.defaultdict(collections.Counter)
    for r, a in zip(fit, accounts):
        kind = 'support_natural' if r['mode']=='support' else ('human_admitted_natural' if r['mode']=='natural' else 'auxiliary')
        totals[kind].update(rows=1, target_tokens=a['target_tokens'], prompt_tokens=a['prompt_tokens'])
    out.mkdir(parents=True, exist_ok=False)
    writejl(out/'G1.fit.private.jsonl',fit); writejl(out/'TOKEN_ACCOUNT.private.jsonl',accounts)
    writejl(out/'STEP_COMPOSITION.jsonl', steps)
    for i,(packet, export) in enumerate(exports):
        shutil.copyfile(packet, out/f'REVIEW_PACKET.{i}.private.jsonl')
        shutil.copyfile(export, out/f'HUMAN_REVIEW_VERBATIM.{i}.private.json')
    write(out/'FINAL_FIT_RECEIPT.json',dict(schema='naa-v21-final-mixed-fit-v1', fit_sha256=sha(out/'G1.fit.private.jsonl'),
          auxiliary_rows=135, atom_rows=103, state_behavior_rows=32, human_admitted_natural_rows=len(natural),
          support_reuse_rows=len(support), target_counts={k:dict(v) for k,v in totals.items()}, contract=contract, native=align, plan=plan,
          by_source=dict(collections.Counter(r['source_category'] for r in fit)),
          expansion=expansion, actual_negative_fit_rows=0, negative_review_independent=True,
          original_errors24_and_pairs9_preserved=True, G1='NOT_RUN_READY_FOR_B_CPU_VALIDATION', G2='NOT_RUN',
          execution_authorized=False))
    write(out/'FINAL_FIT_SEAL.json',dict(files={p.name:dict(sha256=sha(p)) for p in sorted(out.iterdir())}))


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    for key in ('preparation','sync','expansion-seal','b-runtime','out'):
        p.add_argument('--'+key,required=True)
    p.add_argument('--admission',choices=('human','ai'),default='human')
    p.add_argument('--review',nargs=2,action='append',metavar=('PACKET','HUMAN_EXPORT'))
    p.add_argument('--ready')
    p.add_argument('--b-binding')
    p.add_argument('--ai-release',action='append')
    p.add_argument('--recovery-seal',action='append')
    p.add_argument('--recovery-comparison')
    p.add_argument('--selection')
    a=vars(p.parse_args()); mode=a.pop('admission')
    if mode=='ai':
        from mixed_ai_final import compile_ai
        if a.pop('review'):
            p.error('Keep actual human exports separate; do not relabel them as AI review')
        for name in ('ready','b_binding','ai_release','recovery_seal','recovery_comparison','selection'):
            if not a[name]:p.error('--admission ai requires --'+name.replace('_','-'))
        a['ai_releases']=a.pop('ai_release');a['recovery_seals']=a.pop('recovery_seal')
        compile_ai(**a)
    else:
        a['reviews']=a.pop('review')
        if not a['reviews']:p.error('Human mode requires actual --review PACKET HUMAN_EXPORT')
        for name in ('ready','b_binding','ai_release','recovery_seal','recovery_comparison','selection'):
            if a.pop(name):p.error('AI-only options require --admission ai')
        compile_final(**a)
