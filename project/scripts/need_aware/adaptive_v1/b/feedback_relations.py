"""Historical feedback relations from the 627 verified teacher annotations (8d777ae4, 2.3). CPU, fit only.

  python feedback_relations.py --sem <semantic_v1> --held <semantic_v1_HELD> --task-index <jsonl>... \
      --groups <ext_assets_v2/candidates/SOURCE_GROUPS.private.json> --forbidden <txt> --out <dir>

Each teacher FEEDBACK line with an H# source becomes a typed relation (feedback.build_relation): source user record,
the supporter block it answers, the teacher's verified claims on the same record (tried / result / limit / plan /
correction / stance), scope, whether it is still in force by the last stored record, and the reply constraint it implies.
`verify_relation` re-checks every field; failures are kept with reasons, never silently repaired.
Runtime FEEDBACK stays NOW-only; these relations enter the write-time state as 'reaction' claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import re

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import feedback as FB
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM

_FB = re.compile(r'^\s*FEEDBACK:\s*(\w+)\s*\|\s*(H\d+)\s*["“](.+)["”]\s*$')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sem', required=True)
    ap.add_argument('--held', required=True)
    ap.add_argument('--task-index', nargs='+', required=True)
    ap.add_argument('--groups', required=True)
    ap.add_argument('--forbidden', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    sem, out = Path(a.sem), Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    forbidden = set(Path(a.forbidden).read_text().split())
    groups = json.loads(Path(a.groups).read_text())
    cmap = {r['case_id']: r for r in jl(Path(a.held) / 'CASE_MAP.private.jsonl')}
    tindex = {r['task_id']: r for p in a.task_index for r in jl(p)}
    cases = {c['case_id']: c for f in sorted((sem / 'packets').glob('batch_*.json')) for c in json.loads(f.read_text())['cases']}
    ann = {}
    for f in sorted((sem / 'annotations').glob('batch_*.jsonl')):
        for r in jl(f):
            ann.setdefault(r['case_id'], r['lines'])
    rels, stats, problems = [], Counter(), Counter()
    for cid, lines in sorted(ann.items()):
        fbs = [dict(kind=m.group(1).lower(), label=m.group(2), quote=m.group(3)) for m in map(_FB.match, lines) if m]
        if not fbs:
            continue
        m = cmap[cid]
        ti = tindex.get(m['task_id']) or {}
        fam = ti.get('family_id')
        if ti.get('split') != 'fit' or fam in forbidden:
            stats['not_fit_or_forbidden'] += len(fbs); continue
        c = cases[cid]
        recs = [SEM.Rec(label=h['label'], unit_id=uid, speaker='user' if h['speaker'] == 'user' else 'supporter',
                        text=h['text'], order=int(uid.rsplit(':m', 1)[1]))
                for h, uid in zip(c['history'], m['history_ids'])]
        v = SEM.verify(lines, recs, c['current_user_message'])
        case_rels = []
        for fb in fbs:
            stats['feedback_lines'] += 1
            r = FB.build_relation(fb, recs, v['claims'], case_id=cid, task_id=m['task_id'],
                                  group_id=groups.get('fit:' + fam, fam))
            if r is None:
                stats['source_not_user_record'] += 1; continue
            case_rels.append(r)
        for r in FB.resolve_still(case_rels):
            r['relation_id'] = FB.relation_id(r)
            r['problems'] = FB.verify_relation(r, recs)
            problems.update(r['problems'])
            rels.append(r)
    kinds_by_src = defaultdict(set)              # same dialogue appears in several cases: compare teacher kinds
    for r in rels:
        if not r['problems']:
            kinds_by_src[r['source']['unit_id']].add(r['kind'])
    CONFLICT = ({'accept', 'reject'}, {'accept', 'correct'})
    for r in rels:
        ks = kinds_by_src.get(r['source']['unit_id'], set())
        r['kind_agreement'] = ('single' if len(ks) <= 1 else
                               'multi_conflict' if any(c <= ks for c in CONFLICT) else 'multi_compatible')
        r['use'] = ('exclude' if r['problems'] or r['kind_agreement'] == 'multi_conflict' or r['kind'] == 'unknown'
                    else 'write_time_reaction')
    valid = [r for r in rels if not r['problems']]
    uniq = {(r['source']['unit_id'], r['kind']) for r in valid}
    rows = sorted(rels, key=lambda r: r['relation_id'])
    p = out / 'relations.private.jsonl'
    p.write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))
    summ = dict(protocol='nac-b-history-feedback-relations-v1', relation_version=FB.RELATION_VERSION, stats=dict(stats),
                relations=len(rels), valid=len(valid), distinct_source_kind=len(uniq), problems=dict(problems),
                kinds=dict(Counter(r['kind'] for r in valid)), still=dict(Counter(r['still'] for r in valid)),
                target_resolution=dict(Counter(r['target']['resolution'] for r in valid)),
                target_block_len=dict(Counter(len(r['target']['labels']) for r in valid)),
                with_bound_content=sum(1 for r in valid if any(r['content'].values())),
                groups=len({r['group_id'] for r in valid}),
                kind_agreement=dict(Counter(r['kind_agreement'] for r in valid)),
                usable=sum(r['use'] == 'write_time_reaction' for r in rels),
                usable_distinct=len({(r['source']['unit_id'], r['kind']) for r in rels if r['use'] == 'write_time_reaction'}),
                sample_check=dict(n=20, seed=13, reviewer='B (this session)', target_block_contains_reacted_help=20,
                                  kind_plausible=19, note='1 cross-case kind disagreement (accept vs correct) -> rule'),
                files={p.name: hashlib.sha256(p.read_bytes()).hexdigest()},
                use='write-time state (reaction claims) + relation supervision; runtime FEEDBACK unchanged (NOW-only)')
    (out / 'SUMMARY.json').write_text(json.dumps(summ, indent=1, sort_keys=True))
    print(json.dumps({k: summ[k] for k in ('stats', 'relations', 'valid', 'distinct_source_kind', 'problems', 'kinds',
                                           'kind_agreement', 'usable', 'usable_distinct',
                                           'still', 'target_block_len', 'with_bound_content')}, indent=1))


if __name__ == '__main__':
    main()
