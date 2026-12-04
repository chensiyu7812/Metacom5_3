#!/usr/bin/env python3
"""Lossless fixed-debug32 field adapter for B build-debug; no Judge/model calls.

B's existing observation schema is retained for its finite first round. A's
additional observation fields are not imputed by this adapter. Normative AI
proposals and historical AI references remain separate from the rendered prompt.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_rows(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def adapt(requests, normative):
    expected = {f'D{i:03d}' for i in range(1, 33)}
    by_norm = {r['item_id']: r for r in normative}
    if len(requests) != 32 or len(normative) != 32 or set(by_norm) != expected:
        raise ValueError('Exactly the existing D001-D032 requests and normative sidecars required')
    if {r['item_id'] for r in requests} != expected:
        raise ValueError('Duplicate, missing or foreign debug identity')
    result = []
    for r in requests:
        if r['calibration_split'] != 'debug32':
            raise ValueError('Only fixed debug32 is allowed')
        n = by_norm[r['item_id']]
        for key in ('request_sha256', 'output_sha256'):
            if r[key] != n[key]:
                raise ValueError('Normative sidecar identity mismatch')
        if hashlib.sha256(r['output'].encode()).hexdigest() != r['output_sha256']:
            raise ValueError('Actual reply bytes changed')
        # One occurrence of each unchanged, generator-visible source text. Raw
        # bytes/hashes and record identities remain in the sealed source packet.
        lines = ['Record position is not an event date. Earlier supporter words are quoted data, not the current model.']
        for i, source in enumerate(r['visible_source_records'], 1):
            text = source['model_visible_text']
            if text != source['original_text'].strip():
                raise ValueError('Unexpected source rendering change')
            if hashlib.sha256(source['original_text'].encode()).hexdigest() != source['original_text_sha256']:
                raise ValueError('Source bytes changed')
            when = '' if source['reported_at'] is None else '; reported_at: ' + str(source['reported_at'])
            lines.append(f'[H{i}] (message {source["order"]}; said by: {source["speaker_label"]}{when}) {text}')
        # B requires normative fields for CPU validation, but judge_messages()
        # renders only predicate_id and text. The full AI proposal is unchanged
        # in the separate sidecar, never injected into sources or question.
        preds = []
        for p in n['predicates']:
            if p['subject'] not in ('user', 'other', 'none'):
                raise ValueError('Cannot silently collapse an unsupported expected subject')
            if p['normative_validity'] != 'provisional_ai' or p['condition_truth'] is not True:
                raise ValueError('New normative state needs explicit alignment')
            preds.append({k: p[k] for k in ('predicate_id', 'text', 'source_ids', 'subject',
                'normative_status', 'severe', 'conditional_ok', 'annotator_kind', 'dispute')})
        result.append(dict(reply_id=r['item_id'], split='debug', request_sha256=r['request_sha256'],
            output_sha256=r['output_sha256'], sources='\n'.join(lines), question=r['question'],
            reply=r['output'], predicates=preds))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sealed-debug', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    rows = adapt(load_rows(args.sealed_debug/'DEBUG32_REQUESTS.private.jsonl'),
                 load_rows(args.sealed_debug/'DEBUG32_NORMATIVE_PROPOSALS.private.jsonl'))
    args.out.mkdir(parents=True, exist_ok=False)
    target = args.out/'DEBUG32_B_INPUT.private.jsonl'
    target.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows))
    for name in ('DEBUG32_NORMATIVE_PROPOSALS.private.jsonl', 'DEBUG32_AI_REFERENCES.private.jsonl',
                 'LOCKED64_REFERENCE_ONLY.json'):
        shutil.copyfile(args.sealed_debug/name, args.out/name)
    record = dict(protocol='naa-pr77-j0-b-latest-field-adapter-v1', input_rows=32,
        predicates=sum(len(r['predicates']) for r in rows), source_format='compact wrapper; unchanged model_visible_text once each; original raw source bytes remain sealed',
        upstream_files={p.name:sha(p) for p in args.sealed_debug.iterdir() if p.is_file()},
        output_files={p.name:sha(p) for p in args.out.iterdir() if p.is_file()},
        normative_layer='provisional_ai; independent human pending', observation_layer='not_run',
        CPU_layer='B native build-debug-compatible; semantic differences require separate audit',
        absent_A_observation_fields=['assertion_mode','scope_match','assistant attribution','past_report'],
        missing_observations_policy='unknown; never infer these fields from B yes/no or AI reference',
        human_judgement=False, human_gold=False, reward_eligible=False, formal_evaluation_eligible=False,
        locked64_payload_delivered=False, existing_seals_modified=False, model_calls=0)
    (args.out/'FIELD_MAPPING.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(dict(path=str(target), sha256=sha(target), rows=32, predicates=record['predicates'])))


if __name__ == '__main__':
    main()
