#!/usr/bin/env python3
"""CPU handoff for the frozen 60: verify A's pre-model seal; blind new R targets.

No model judge, semantic heuristic, new sampling, or training admission. This
reader consumes B's existing merge/targets schema and preserves missing records.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def unique(items, key):
    result = {}
    for row in items:
        if row[key] in result:
            raise ValueError(f'duplicate {key}: {row[key]}')
        result[row[key]] = row
    return result


def write_json(path, obj):
    with Path(path).open('x') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write('\n')


def write_rows(path, items):
    with Path(path).open('x') as f:
        for row in items:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')


def sealed(root):
    root = Path(root)
    seal = json.loads((root / 'MANIFEST.json').read_text())
    if not seal['stage1_model_conclusions_not_read_before_seal'] or not seal['original_target_only']:
        raise ValueError('not an original-target pre-model seal')
    for name, expected in seal['files'].items():
        if sha(root / name) != expected:
            raise ValueError(f'sealed file changed: {name}')
    reviews = unique(rows(root / 'ORIGINAL_REVIEW.private.jsonl'), 'blind_id')
    if len(reviews) != 60:
        raise ValueError('fixed 60 changed')
    return reviews


def prepare_repairs(review_root, key_file, targets, out):
    reviews = sealed(review_root)
    key = unique(rows(key_file), 'blind_id')
    forms = unique(rows(Path(review_root) / 'BLIND_INPUT.jsonl'), 'blind_id')
    revised = unique(rows(targets), 'example_id')
    ordered = sorted(reviews, key=lambda bid: hashlib.sha256(('repair-blind-v1:' + bid).encode()).hexdigest())
    public, private = [], []
    for bid in ordered:
        task = key[bid]['task_id']
        if task not in revised:
            continue  # failed/absent R remains in the attempt denominator, not a fictitious target
        target = revised[task]['target']
        if not isinstance(target, str) or not target.strip() or target == forms[bid]['original_response']:
            raise ValueError(f'not an actual changed repair: {task}')
        rid = f'repair-{len(public)+1:03d}'
        public.append(dict(blind_id=rid, current_request=forms[bid]['current_request'],
            proposed_response=target, inputs=forms[bid]['inputs'], reviewer_identity=None,
            prior_original_review_exposure=True, independent_human_gold=False,
            assessment_by_input={s: None for s in forms[bid]['inputs']},
            same_target_valid_under_both=None, task_completion=None,
            grounded_personalization_preserved=None, serious_errors=None, unknowns=None))
        private.append(dict(blind_id=rid, original_blind_id=bid, task_id=task,
            target_sha256=hashlib.sha256(target.encode()).hexdigest()))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    write_rows(out / 'REPAIR_BLIND.private.jsonl', public)
    write_rows(out / 'REPAIR_KEY.private.jsonl', private)
    write_json(out / 'MANIFEST.json', dict(original_seal_sha256=sha(Path(review_root) / 'MANIFEST.json'),
        targets_sha256=sha(targets), forms=len(public), tasks_not_having_revised_text=60-len(public),
        original_scores_copied=False, pipeline_verdicts_in_forms=False, repair_successes=None,
        repair_denominator='All distinct R-started tasks in B ledgers, including failed/unknown/missing output; not number of forms',
        files={p.name: sha(p) for p in out.iterdir()}))
    return dict(forms=len(public), actual_repair_successes='PENDING_NEW_BLIND_REVIEW')


def original_comparison(review_root, key_file, merged, out):
    reviews = sealed(review_root)
    key = unique(rows(key_file), 'blind_id')
    results = unique(rows(merged), 'example_id')
    detail, table = [], Counter()
    for bid, review in reviews.items():
        task = key[bid]['task_id']
        result = results.get(task)
        if result and (result.get('revised') is not False or result['target_sha256'] != review['target_sha256']):
            raise ValueError(f'original target identity mismatch: {task}')
        disposition = result['disposition'] if result else 'missing'
        accepted = disposition in ('keep', 'restore')
        verdict = review['pair_original_validity']
        table[(verdict, disposition)] += 1
        detail.append(dict(blind_id=bid, task_id=task, review=verdict, model_disposition=disposition,
            correct_original_retention=verdict == 'valid' and accepted,
            original_false_acceptance=verdict == 'invalid' and accepted,
            accepted_but_unjudged=verdict == 'unknown' and accepted,
            serious_error_accepted=accepted and any(e.get('confirmed') and e.get('severity') == 'serious'
                                                  for e in review['confirmed_errors'])))
    denominator = sum(x['review'] == 'valid' for x in detail)
    numerator = sum(x['correct_original_retention'] for x in detail)
    report = dict(fixed_tasks=60, reviewer='Codex A AI; not independent human gold',
        original_seal_sha256=sha(Path(review_root) / 'MANIFEST.json'), merged_sha256=sha(merged),
        matrix=[dict(review=a, disposition=b, n=n) for (a,b),n in sorted(table.items())],
        original_retention=dict(numerator=numerator, denominator=denominator,
            not_judgable=sum(x['review'] == 'unknown' for x in detail),
            rate=numerator/denominator if denominator else None,
            target=0.8, meets_target=bool(denominator and numerator/denominator >= 0.8)),
        original_false_acceptances=sum(x['original_false_acceptance'] for x in detail),
        accepted_originals_with_confirmed_serious_error=sum(x['serious_error_accepted'] for x in detail),
        accepted_originals_unjudged=sum(x['accepted_but_unjudged'] for x in detail),
        valid_originals_not_kept=sum(x['review'] == 'valid' and not x['correct_original_retention'] for x in detail),
        missing_model_records=sum(x['model_disposition'] == 'missing' for x in detail),
        stage2_ready=False, outstanding=['new blind repair review including every R attempt',
            'semantic claim-coverage alignment; never lexical matching', 'per-kind final parse/truncation denominators',
            'all accepted-target quality, category coverage and measured remaining-budget evaluation'])
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    write_rows(out / 'ORIGINAL_COMPARISON.private.jsonl', detail)
    write_json(out / 'SUMMARY.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare-repairs', 'compare-originals'):
        p = sub.add_parser(name)
        p.add_argument('--review-root', required=True)
        p.add_argument('--key-file', required=True)
        p.add_argument('--out', required=True)
        p.add_argument('--targets' if name == 'prepare-repairs' else '--merged', required=True)
    args = vars(parser.parse_args())
    command = args.pop('command')
    result = (prepare_repairs if command == 'prepare-repairs' else original_comparison)(**args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
