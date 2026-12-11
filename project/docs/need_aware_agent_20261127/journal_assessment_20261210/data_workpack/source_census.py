#!/usr/bin/env python3
"""Metadata-only candidate census; never a gold compiler or fit release.
Inputs: original ThoughtTrace.jsonl / PRISM conversations.jsonl. No model calls.
Output includes pseudonymous source IDs; keep output local/private.
"""
import argparse
import collections
import hashlib
import json
import re
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def rows(path):
    with path.open(encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError(f'line {n}: expected JSON object')
                yield obj


def nonempty(xs):
    if xs is None:
        return 0
    if not isinstance(xs, list):
        raise ValueError('expected annotation list')
    return sum(isinstance(x, dict) and bool(str(x.get('content') or '').strip()) for x in xs)


def thoughttrace(row):
    cid = row['id']
    m = re.fullmatch(r'(user\d+)_task\d+_conversation\d+', cid)
    if not m:
        raise ValueError('unknown ThoughtTrace ID convention; inspect source revision')
    counts = collections.Counter()
    for msg in row['messages']:
        role = msg['type']
        if role not in ('user', 'assistant'):
            raise ValueError('unexpected message type')
        counts['messages'] += 1
        if role == 'user':
            counts['reason_annotations'] += nonempty(msg.get('reasons'))
            counts['reason_turns'] += int(nonempty(msg.get('reasons')) > 0)
        else:
            counts['reaction_annotations'] += nonempty(msg.get('reactions'))
            counts['reaction_turns'] += int(nonempty(msg.get('reactions')) > 0)
    return m.group(1), cid, counts


def prism(row):
    uid, cid = row['user_id'], row['conversation_id']
    if not isinstance(uid, str) or not uid or not isinstance(cid, str) or not cid:
        raise ValueError('missing PRISM IDs')
    counts = collections.Counter()
    turns = collections.defaultdict(lambda: {'user': [], 'model': []})
    for msg in row['conversation_history']:
        role = msg['role']
        if role not in ('user', 'model'):
            raise ValueError('unexpected PRISM role; inspect revision')
        turns[msg['turn']][role].append(msg)
    counts['turns'] = len(turns)
    counts['unguided_conversations'] = int(row.get('conversation_type') == 'unguided')
    counts['open_feedback_conversations'] = int(bool(str(row.get('open_feedback') or '').strip()))
    for turn in turns.values():
        if len(turn['user']) != 1:
            counts['ambiguous_prompt_turns'] += 1
            continue
        valid = [m for m in turn['model'] if isinstance(m.get('score'), (int, float))
                 and not isinstance(m.get('score'), bool) and bool(str(m.get('content') or '').strip())]
        counts['rated_candidates'] += len(valid)
        if len(valid) >= 2 and len({m['content'] for m in valid}) >= 2:
            counts['rated_comparison_turns'] += 1
            if len({m['score'] for m in valid}) >= 2:
                counts['unequal_score_turns'] += 1
    return uid, cid, counts


def census(source, path, exposed, seed, sample_n):
    parse = {'thoughttrace': thoughttrace, 'prism': prism}[source]
    families = collections.defaultdict(collections.Counter)
    seen = set()
    total = collections.Counter()
    for row in rows(path):
        uid, cid, c = parse(row)
        if cid in seen:
            raise ValueError(f'duplicate conversation ID: {cid}')
        seen.add(cid)
        key = f'{source}:{uid}'
        families[key].update(c)
        families[key]['conversations'] += 1
        total.update(c)
    # Exposure list is only a local input; this is not an approval/split mechanism.
    candidates = sorted((k for k in families if k not in exposed),
                        key=lambda k: (hashlib.sha256(f'{seed}:{k}'.encode()).hexdigest(), k))
    return {'source': source, 'sha256': sha256(path), 'conversations': len(seen),
            'source_families': len(families), 'counts': dict(total),
            'known_excluded_families': sum(k in exposed for k in families),
            'pilot_ids': candidates[:sample_n],
            'family_counts': {k: dict(v) for k, v in families.items()},
            'qualification': 'NOT_ASSESSED', 'cross_source_deduplication': 'NOT_ASSESSED',
            'runtime_visibility': 'NOT_ASSESSED', 'train_release': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--thoughttrace', type=Path)
    p.add_argument('--prism', type=Path)
    p.add_argument('--excluded-families', type=Path, help='JSON list of source:family IDs; include protected/exposed groups')
    p.add_argument('--seed', type=int, default=20261210)
    p.add_argument('--sample-families', type=int, default=100)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    if not a.thoughttrace and not a.prism:
        p.error('provide at least one source')
    if a.sample_families < 1:
        p.error('sample size must be positive')
    exclusion = json.loads(a.excluded_families.read_text(encoding='utf-8')) if a.excluded_families else []
    if not isinstance(exclusion, list) or not all(isinstance(x, str) for x in exclusion):
        p.error('excluded-families must be a JSON list of strings')
    # Known design exposures from public previews; incomplete, never a final exclusion ledger.
    excluded = set(exclusion) | {f'thoughttrace:user{i}' for i in range(1, 5)} | {f'prism:user{i}' for i in range(8)}
    result = {'status': 'CENSUS_ONLY', 'seed': a.seed, 'complete_exposure_reconciliation': False,
              'sample_warning': 'pilot IDs are unreviewed development candidates, not split assignments', 'sources': []}
    for source in ('thoughttrace', 'prism'):
        path = getattr(a, source)
        if path:
            result['sources'].append(census(source, path, excluded, a.seed, a.sample_families))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    # Refuse overwrite so an earlier census cannot silently change.
    with a.out.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write('\n')
    print('CENSUS_ONLY:', [(s['source'], s['source_families'], s['conversations']) for s in result['sources']])


if __name__ == '__main__':
    main()
