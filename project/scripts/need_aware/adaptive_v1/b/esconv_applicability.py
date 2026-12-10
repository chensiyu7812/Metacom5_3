"""Weak skill-applicability labels from ESConv supporter strategies + seeker feedback (P2 auxiliary, ccf673b0).

  python esconv_applicability.py --esconv <ESConv.json> --forbidden <txt> --out <dir>

Original supervision of ESConv = crowd supporter strategy per turn + seeker feedback (1-5) every few turns; license
'academic research use only' (project SOURCE_REGISTRY, train_only_demonstration_candidate). We do NOT use any supporter
text as a target. A row says: right after THIS visible seeker message, a suggestion (-> card B) or information (-> card
A) move was rated high (>=4: fits) or low (<=2: not_now) by the seeker; 3 is skipped. This is a weak proxy, kept as a
separate source for the CPU gate (ablation), never mixed with host-verified teacher labels. Family = ESConv dialogue
id; every id on the forbidden (dev/locked/exposure) list is dropped.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from collections import Counter
from pathlib import Path

CARD_OF = {'Providing Suggestions': 'B', 'Information': 'A'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--esconv', required=True)
    ap.add_argument('--forbidden', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    forbidden = set(Path(a.forbidden).read_text().split())
    data = json.loads(Path(a.esconv).read_text())
    rows, st = [], Counter()
    for i, conv in enumerate(data):
        fam = f'esconv_{i:04d}'
        if fam in forbidden:
            st['forbidden_dialogue'] += 1; continue
        turns = conv['dialog']
        for j, t in enumerate(turns):
            ann = t.get('annotation') or {}
            if isinstance(ann, str):
                ann = ast.literal_eval(ann)
            if t['speaker'] != 'seeker' or not ann.get('feedback'):
                continue
            f = int(ann['feedback'])
            k = j - 1                                    # supporter block rated by this feedback
            block = []
            while k >= 0 and turns[k]['speaker'] == 'supporter':
                sa = turns[k].get('annotation') or {}
                sa = ast.literal_eval(sa) if isinstance(sa, str) else sa
                block.append(sa.get('strategy')); k -= 1
            q = k
            while q >= 0 and turns[q]['speaker'] == 'seeker' and k - q < 3:
                q -= 1
            seeker_msg = ' '.join(turns[x]['content'] for x in range(q + 1, k + 1))
            cards = {CARD_OF[s] for s in block if s in CARD_OF}
            if not cards or not seeker_msg.strip() or f == 3:
                st['skipped_no_move_or_neutral'] += 1; continue
            for c in sorted(cards):
                rows.append(dict(source='esconv_strategy_feedback', family_id=fam, card=c, query=seeker_msg,
                                 fit='fits' if f >= 4 else 'not_now', feedback=f,
                                 row_id=hashlib.sha256(f'{fam}:{j}:{c}'.encode()).hexdigest()[:16]))
    p = out / 'esconv_applicability.private.jsonl'
    p.write_text(''.join(json.dumps(r, sort_keys=True) + '\n' for r in rows))
    summary = dict(protocol='nac-b-esconv-applicability-v1', rows=len(rows), families=len({r['family_id'] for r in rows}),
                   labels=dict(Counter(f"{r['card']}:{r['fit']}" for r in rows)), stats=dict(st),
                   esconv_sha256=hashlib.sha256(Path(a.esconv).read_bytes()).hexdigest(),
                   file_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                   license='ESConv: academic research use only (SOURCE_REGISTRY); no supporter text used as target',
                   caveat='weak proxy (crowd strategy x seeker feedback), heavily imbalanced; not card-applicability gold')
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
