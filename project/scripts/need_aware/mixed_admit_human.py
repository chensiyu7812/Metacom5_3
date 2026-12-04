#!/usr/bin/env python3
"""Compile a NEW fit version only from an actual, hash-bound human review export.

The CPU preparation never invokes this with invented judgments. This tool has no
inference, training or automatic reviewer. It refuses empty/replayed/mismatched
review packets and keeps original/revision identities distinct.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path

from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl


def packet_digest(packet):
    return textsha(json.dumps(packet, ensure_ascii=False, sort_keys=True))


def checked_decisions(packet, export):
    if export.get('schema') != 'naa-mixed-human-review-v1' or export.get('packet_sha256') != packet_digest(packet):
        raise ValueError('Review packet identity mismatch')
    if not str(export.get('reviewer', '')).strip() or not export.get('exported_at'):
        raise ValueError('Actual reviewer and export time required')
    by = {r['review_id']: r for r in packet}
    decisions = export.get('decisions', [])
    if len(decisions) != len(by) or len({d['review_id'] for d in decisions}) != len(by):
        raise ValueError('Export must contain exactly one decision slot per packet item')
    accepted = []
    for d in decisions:
        r = by.get(d['review_id'])
        if r is None:
            raise ValueError('Unknown review ID')
        expected = dict(view_id=r['view_id'], kind=r.get('kind', 'original'), messages_sha256=r['normal_messages_sha256'],
                        output_sha256=r['chosen']['output_sha256'],
                        negative_output_sha256=(r.get('actual_H0_negative') or {}).get('output_sha256'))
        if any(d.get(k) != v for k, v in expected.items()):
            raise ValueError('Decision does not match the actual input/output bytes: ' + r['review_id'])
        if d.get('positive') not in ('pending', 'accept', 'reject'):
            raise ValueError('Invalid positive decision')
        allowed_negative = ('pending', 'accept', 'reject') if r.get('actual_H0_negative') else ('not_applicable',)
        if d.get('negative') not in allowed_negative:
            raise ValueError('Invalid negative decision')
        if (d['positive'] != 'pending' or d['negative'] in ('accept', 'reject')) and not d.get('edited_at'):
            raise ValueError('Judged items need an actual edit timestamp')
        if d['negative'] == 'accept' and not d.get('notes', '').strip():
            raise ValueError('A real negative requires a concrete error explanation')
        if d['positive'] == 'accept':
            if r['current_AI_recheck']['status'].startswith('hold') and not d.get('notes', '').strip():
                raise ValueError('Acceptance of a flagged/revised target requires explicit review notes')
            accepted.append((r, d))
    if not accepted:
        raise ValueError('No human-accepted natural target; pending never implies acceptance')
    counts = collections.Counter(r['view_id'] for r, _ in accepted)
    if any(n > 1 for n in counts.values()):
        raise ValueError('Select one accepted target version per view; original and revision must not be double-weighted')
    return accepted


def admit(preparation, review_file, output):
    prep, review_file, out = map(Path, (preparation, review_file, output))
    seal = json.loads((prep / 'MIXED_PREPARATION_SEAL.json').read_text())
    for name, ident in seal['files'].items():
        if sha(prep / name) != ident['sha256']:
            raise ValueError('Preparation seal mismatch: ' + name)
    export = json.loads(review_file.read_text())
    packets = [rows(prep / 'PR72_CANDIDATE_RECHECK25.private.jsonl'), rows(prep / 'REVIEW_QUEUE33.private.jsonl')]
    packet = next((p for p in packets if packet_digest(p) == export.get('packet_sha256')), None)
    if packet is None:
        raise ValueError('Review export belongs to another release or a superseded pre-review page; recheck the current packet')
    accepted = checked_decisions(packet, export)
    base = rows(prep / 'G1_AUXILIARY_FIT135.private.jsonl')
    views = {r['view_id']: r for r in rows(prep.parent / 'guidance48_v3/GUIDANCE_VIEWS.private.jsonl')}
    natural = []
    for r, d in accepted:
        assert digest(r['normal_messages']) == r['normal_messages_sha256']
        assert textsha(r['chosen']['output']) == r['chosen']['output_sha256']
        neg = r.get('actual_H0_negative')
        rejected = [neg['output']] if neg and d['negative'] == 'accept' else []
        row = dict(schema='naa-rl-train-fit-v1', example_id='mixed-natural-' + r['review_id'],
                   group_id='mixed-natural-' + r['view_id'], anchor=None, owner_id=views[r['view_id']]['owner_id'], split='fit',
                   source_type='L1', source_family=r['source_family'], source_category=r['source_category'],
                   source_ids=[x['source_id'] for x in r['full_source_records']], messages=r['normal_messages'],
                   chosen=r['chosen']['output'], rejected=rejected, pair_mask=bool(rejected), natural_target=True,
                   mode='natural', target_origin=r.get('kind', 'original_actual_model_output'),
                   verification=dict(accepted=True, human_judgement=True, reviewer=export['reviewer'],
                                     notes=d['notes'], reviewed_at=d['edited_at'], independent_human_gold=False),
                   provenance=dict(view_id=r['view_id'], review_id=r['review_id'], human_export_sha256=sha(review_file),
                                   preparation_seal_sha256=sha(prep / 'MIXED_PREPARATION_SEAL.json'),
                                   output_sha256=r['chosen']['output_sha256'], original_output_sha256=r.get('original_output_sha256'),
                                   counts_as_original_model_success=r.get('kind') != 'minimal_revision'))
        natural.append(row)
    # This command only compiles a candidate fit version. B must re-tokenize and
    # validate this exact new fit before submitting its joint run application.
    out.mkdir(parents=True, exist_ok=False)
    writejl(out / 'G1.fit.private.jsonl', base + natural)
    write(out / 'HUMAN_REVIEW_VERBATIM.private.json', export)
    write(out / 'ADMISSION_RECEIPT.json', dict(natural_rows=len(natural), auxiliary_rows=len(base),
          actual_negative_rows=sum(x['pair_mask'] for x in natural), G1='NOT_RUN', G2='NOT_RUN',
          fit_sha256=sha(out / 'G1.fit.private.jsonl'), human_export_sha256=sha(review_file),
          tokenizer_revalidation_required=True, source_isolation_revalidation_required=True,
          execution_authorized=False, original_preparation_unchanged=True))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for name in ('preparation', 'human-review', 'out'):
        p.add_argument('--' + name, required=True)
    a = p.parse_args()
    admit(a.preparation, a.human_review, a.out)
