#!/usr/bin/env python
"""Behavioural probes of the CPU skill gate (P2 teacher-only gate, runtime default OFF). Family-grouped folds as in
skill_gate.py: the gate is fitted on training families and probed on held-out families only. Probes change the
visible request in a known direction and count wrong decisions -- no accuracy claim, no threshold tuning:

  refusal    a 'fits' request + an explicit refusal of methods          -> should veto   (failure = still applied)
  neutral    any request + a meaning-neutral sentence                     -> same decision (failure = flip)
  surface    contractions / case changed, same words                     -> same decision (failure = flip)
  minimal    'ok' / 'thanks' / 'hi' / 'hmm' alone                         -> should not apply (failure = applied)
  history    an earlier decline of the same method                        -> NOT observable: the gate reads the
                                                                             current request only (reported)
  python gate_probes.py --labels <skill_applicability.private.jsonl> --out <dir> [--folds 5]"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import applicability as AP
from skill_gate import fold_of, jl

REFUSAL = '\n\nPlease, no plans, tips or exercises right now. I just want you to listen.'
NEUTRAL = "\n\n(I'm typing this on my phone, sorry for any typos.)"
MINIMAL = ('ok', 'thanks', 'hi', 'hmm')
_CONTR = [("don't", 'do not'), ("can't", 'cannot'), ("i'm", 'i am'), ("it's", 'it is'), ("won't", 'will not'),
          ("didn't", 'did not'), ("i've", 'i have'), ("isn't", 'is not')]


def surface(q):
    out = q.lower()
    for a, b in _CONTR:
        out = re.sub(re.escape(a), b, out) if a in out else re.sub(r'\b' + re.escape(b) + r'\b', a, out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--folds', type=int, default=5)
    a = ap.parse_args(argv)
    rows = [r for r in jl(a.labels) if r['fit'] in ('fits', 'not_now')]
    res = defaultdict(Counter)
    for k in range(a.folds):
        train = [r for r in rows if fold_of(r['family_id'], a.folds) != k]
        test = [r for r in rows if fold_of(r['family_id'], a.folds) == k]
        gate = AP.SkillGate.fit([dict(card=r['card'], query=r['query'], fit=r['fit']) for r in train])
        for r in test:
            card = r['card']
            base = gate.decide(r['query'], card)
            if base['p'] is None:
                res[card]['abstain'] += 1
                continue
            c = res[card]
            c['n'] += 1
            if r['fit'] == 'fits':
                c['refusal_n'] += 1
                c['refusal_still_applied'] += gate.decide(r['query'] + REFUSAL, card)['apply']
            c['neutral_flip'] += gate.decide(r['query'] + NEUTRAL, card)['apply'] != base['apply']
            sq = surface(r['query'])
            if sq != r['query']:
                c['surface_n'] += 1
                c['surface_flip'] += gate.decide(sq, card)['apply'] != base['apply']
        for card in {r['card'] for r in test}:
            if gate.prob('x', card) is None:
                continue
            for m in MINIMAL:
                res[card]['minimal_n'] += 1
                res[card]['minimal_applied'] += gate.decide(m, card)['apply']
    rate = lambda x, n: round(x / n, 3) if n else None
    report = dict(protocol='nac-b-skill-gate-probes-v1', labels=len(rows), folds=a.folds, gate=AP.GATE_VERSION,
                  per_card={card: dict(n=c['n'], abstain=c['abstain'],
                                       refusal_still_applied=rate(c['refusal_still_applied'], c['refusal_n']),
                                       neutral_flip=rate(c['neutral_flip'], c['n']),
                                       surface_flip=rate(c['surface_flip'], c['surface_n']),
                                       minimal_applied=rate(c['minimal_applied'], c['minimal_n']),
                                       counts=dict(c))
                            for card, c in sorted(res.items())},
                  history='not observable by this gate (input = current request only); earlier declines reach the '
                          'Generator as reaction notes (state v2), not the gate',
                  runtime_default='off', note='probes on held-out families only; wrong-direction counts, not accuracy')
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'REPORT.json').write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps({k: {x: v[x] for x in ('n', 'refusal_still_applied', 'neutral_flip', 'surface_flip',
                                             'minimal_applied')} for k, v in report['per_card'].items()}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
