"""Teacher-annotation packets for semantic-state + skill-applicability supervision (P1/P2, fit only).

  python semantic_packets.py --review fm=<temp_review_fm> --review fm2=<temp_review_fm2> \
      --held fm=<temp_review_fm_HELD> --held fm2=<temp_review_fm2_HELD> --skills <dir with skill txt> \
      --out <dir> --held-out <dir> [--per-batch 30]

Source = the B temporary fit review packets already built under researcher authorization e33ed262/6f34ccf4 (strict-past
history, current message, frozen FIT norm). Candidate replies are DROPPED: the annotator sees only what the runtime can
see (history records with speaker identity, current message) plus the fit norm as a relevance hint that may never be
copied as a claim. Every claim must later bind to an exact quote of a visible record (verify step, semantic.py).
Case ids are fresh and the case -> task map is held by B (HELD/CASE_MAP.private.jsonl).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

CARDS = (('A', 'draft:tip35-information-and-small-plan-v1', 'cadb8f6ed973a7613cf5ba37.txt'),
         ('B', 'draft:nhs-practical-problem-solving-v1', 'f95132645c1210d77b502953.txt'),
         ('C', 'draft:who-dwm-everyday-grounding-v2', '0d73ffc261dd2073181bb044.txt'),
         ('G', 'generic', 'generic.txt'))
HINT_FIELDS = ('necessary_facts', 'meaningful_unknowns', 'allowed_behavior_sets')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--review', action='append', required=True)
    ap.add_argument('--held', action='append', required=True)
    ap.add_argument('--skills', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--held-out', required=True)
    ap.add_argument('--per-batch', type=int, default=30)
    ap.add_argument('--seed', type=int, default=20261208)
    a = ap.parse_args()
    reviews = dict(x.split('=', 1) for x in a.review)
    helds = dict(x.split('=', 1) for x in a.held)
    out, held = Path(a.out), Path(a.held_out)
    out.mkdir(parents=True, exist_ok=False); held.mkdir(parents=True, exist_ok=False)
    rng = random.Random(a.seed)
    cases, cmap, sources = [], [], {}
    for tag, root in sorted(reviews.items()):
        rmap = {r['review_id']: r for r in jl(Path(helds[tag]) / 'REVIEW_MAP.private.jsonl')}
        for f in sorted((Path(root) / 'packets').glob('batch_*.json')):
            sources[f'{tag}:{f.name}'] = sha(f)
            for c in json.loads(f.read_text())['cases']:
                tasks = {rmap[x['review_id']]['under_task'] for x in c['candidates']
                         if rmap[x['review_id']]['role'] == 'own'}
                if len(tasks) != 1:
                    raise SystemExit('case without a unique own task: ' + c['case_id'])
                task = tasks.pop()
                cid = 'S' + hashlib.sha256(f'{a.seed}:{tag}:{task}'.encode()).hexdigest()[:11]
                hist = [dict(label=f'H{i + 1}', speaker=h['speaker'], text=h['text']) for i, h in enumerate(c['history'])]
                cmap.append(dict(case_id=cid, review=tag, task_id=task, review_case_id=c['case_id'],
                                 history_ids=[h['id'] for h in c['history']]))
                cases.append(dict(case_id=cid, history=hist, current_user_message=c['current_user_message'],
                                  norm_hint={k: c['norm'].get(k) for k in HINT_FIELDS}))
    rng.shuffle(cases)
    cards = []
    for letter, sid, fn in CARDS:
        txt = (Path(a.skills) / fn).read_text()
        body = txt.split('\n', 1)[1] if txt.startswith('A support method') else txt
        cards.append(dict(card=letter, text=body.strip(), sha256=hashlib.sha256(txt.encode()).hexdigest()))
    (out / 'packets').mkdir()
    batches = {}
    for i in range(0, len(cases), a.per_batch):
        b = f'batch_{i // a.per_batch:02d}'
        (out / 'packets' / f'{b}.json').write_text(json.dumps(dict(batch=b, cards=[dict(card=c['card'], text=c['text'])
                                                                                     for c in cards],
                                                                   cases=cases[i:i + a.per_batch]),
                                                              ensure_ascii=False, indent=1))
        batches[b] = len(cases[i:i + a.per_batch])
    (held / 'CASE_MAP.private.jsonl').write_text(''.join(json.dumps(r, sort_keys=True) + '\n' for r in cmap))
    (held / 'CARDS.private.json').write_text(json.dumps([dict(card=l, skill_id=s, file=f, sha256=c['sha256'])
                                                         for (l, s, f), c in zip(CARDS, cards)], indent=1))
    build = dict(protocol='nac-b-semantic-teacher-packets-v1', cases=len(cases), batches=batches,
                 tasks_by_review={t: sum(r['review'] == t for r in cmap) for t in reviews},
                 sources=sources, hint_fields=list(HINT_FIELDS), dropped=['candidates (replies)', 'norm.required_goals', 'norm.hard_constraints',
                                                                          'norm.soft_preferences', 'norm.scope_judgement',
                                                                          'norm.applicability', 'norm.evidence_refs'],
                 case_map_sha256=sha(held / 'CASE_MAP.private.jsonl'),
                 authority='researcher e33ed262 / 6f34ccf4 (fit norms, fit use only) + ccf673b0 (P1/P2 supervision)')
    (out / 'BUILD.json').write_text(json.dumps(build, indent=1))
    print(json.dumps(dict(cases=len(cases), batches=len(batches)), indent=1))


if __name__ == '__main__':
    main()
