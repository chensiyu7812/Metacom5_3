#!/usr/bin/env python
"""Support-Skill execution positives (B3, prepared 12-10; CPU, never runs a model).

  spec  A's sealed card texts -> operation spec per card: applicability ('Use only when' / 'Do not use when'),
        prerequisites ('Needs to know'), operations (numbered steps), stop / autonomy ('Stop or change approach when'
        + step sentences about ending, permission, asking, optional parts), 'Done well when', 'Allowed changes' and
        'do not' constraints. Verbatim sentences only; it is a review rubric, not a
        category label, and it is never shown to the Generator (the card itself is).
  arms  teacher 'fits + method needed' judgments on FIT tasks -> B-side arms for prepare_run.py --b-arms --skills-dir:
        one L1MK arm per (task, fitting card) with that card forced. Cards judged not_now get no arm (their legal
        behaviour is NONE, already covered by ordinary / listening rows). Grounding (C) has no 'fits' task here.
Positives come only from replies that a later review (A-locked or approved B review) finds to EXECUTE the method
(right steps for this case, stop rules respected, no invented facts) -- generation and review each need approval."""
import argparse
from collections import Counter
import json
import re
import sys
from pathlib import Path

from _common import C
from semantic_rows import CARD_FILES, CARD_IDS

STOP = re.compile(r'\b(ends?|stop|without a plan|do not (?:repeat|ask)|ask only|optional|only if|only when|'
                  r'not required|pause|skip|respect a preference|permission)\b', re.I)
DONT = re.compile(r'\b(?:do not|don\'t|never|no required|without)\b[^.;]*', re.I)


def parse_card(text):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    spec = dict(summary=lines[1] if len(lines) > 1 else '', applicability=[], prerequisites=[], operations=[],
                stop_and_autonomy=[], do_not=[], not_applicable=[], stop_or_change=[], done_well=[], allowed_changes=[])
    sections = {'do not use when:': 'not_applicable', 'stop or change approach when:': 'stop_or_change',
                'done well when:': 'done_well', 'allowed changes:': 'allowed_changes'}
    for x in lines:
        head = next((h for h in sections if x.lower().startswith(h)), None)
        if head:
            body = x.split(':', 1)[1].strip()
            parts = [s.strip() for s in re.split(r';\s*', body) if s.strip()] if head != 'allowed changes:' else [body]
            spec[sections[head]] = parts
        elif x.lower().startswith('use only when:'):
            spec['applicability'] = [s.strip() for s in x.split(':', 1)[1].split(';') if s.strip()]
        elif x.lower().startswith('needs to know:'):
            spec['prerequisites'] = [s.strip().rstrip('.') for s in x.split(':', 1)[1].split(';') if s.strip()]
        elif re.match(r'^\d+\.\s', x):
            n, body = x.split('.', 1)
            spec['operations'].append(dict(step=int(n), text=body.strip()))
            for sent in re.split(r'(?<=[.;])\s+', body.strip()):
                if STOP.search(sent):
                    spec['stop_and_autonomy'].append(dict(step=int(n), text=sent))
                spec['do_not'] += [dict(step=int(n), text=m.group(0).strip()) for m in DONT.finditer(sent)]
    return spec


def cmd_spec(a):
    out = {}
    for k, f in CARD_FILES.items():
        t = (Path(a.skills) / f).read_text()
        out[CARD_IDS[k]] = dict(card=k, file=f, **parse_card(t))
    Path(a.out).write_text(json.dumps(dict(protocol='nac-b-skill-operation-spec-v1', cards=out), indent=1,
                                      ensure_ascii=False) + '\n')
    print(json.dumps({v['card']: {x: len(v[x]) for x in ('applicability', 'not_applicable', 'prerequisites', 'operations',
                                                        'stop_and_autonomy', 'stop_or_change', 'done_well', 'do_not')}
                      for v in out.values()}))
    return 0


def cmd_arms(a):
    runtime = {json.loads(x)['task_id'] for x in Path(a.runtime).read_text().splitlines() if x.strip()}
    split = {}
    for p in a.task_index:
        for x in Path(p).read_text().splitlines():
            if x.strip():
                r = json.loads(x)
                split[r['task_id']] = r.get('split')
    rows, skipped = [], Counter()
    seen = set()
    for x in Path(a.labels).read_text().splitlines():
        r = json.loads(x)
        if r['fit'] != 'fits' or r['method'] != 'needed' or r['card'] not in ('A', 'B', 'C'):
            continue
        if r['task_id'] not in runtime:
            skipped['not_in_runtime'] += 1; continue
        if split.get(r['task_id']) != 'fit':
            skipped['not_fit_split'] += 1; continue
        key = (r['task_id'], r['card'])
        if key in seen:
            continue
        seen.add(key)
        rows.append(dict(task_id=r['task_id'], arm=f"K_exec_{r['card']}", level='L1MK', generator='G',
                         forced=dict(skill_id=CARD_IDS[r['card']])))
    C.write_jsonl(a.out, rows)
    print(json.dumps(dict(arms=len(rows), tasks=len({r['task_id'] for r in rows}), by_arm=dict(Counter(r['arm'] for r in rows)),
                          skipped=dict(skipped), sha256=C.file_sha(a.out))))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('spec'); s.add_argument('--skills', required=True); s.add_argument('--out', required=True)
    s = sub.add_parser('arms'); s.add_argument('--labels', required=True); s.add_argument('--runtime', required=True)
    s.add_argument('--task-index', nargs='+', required=True); s.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    return dict(spec=cmd_spec, arms=cmd_arms)[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
