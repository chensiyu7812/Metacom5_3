"""Train / evaluate the CPU skill-applicability gate (P2, ccf673b0). Labels: host-verified teacher fits/not_now
judgments per (fit task, card) [+ optional weak ESConv source as a separate ablation; weak rows whose family (re-keyed to
the fit family when the same conversation) is in the test fold are dropped from that fold's training]. Features: the current request
text only (what the runtime gate sees). Evaluation: family-grouped K-fold (no family in both train and test), per card;
compared with the no-gate runtime (always apply the retrieved card) and the majority label. No threshold is tuned on
dev; the gate stays OFF in the runtime unless a later approval enables it.

  python skill_gate.py --labels <skill_applicability.private.jsonl> [--weak <esconv_applicability.private.jsonl>]
      --out <dir> [--folds 5]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import applicability as AP


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def fold_of(fam, k):
    return int(hashlib.sha256(f'gate|{fam}'.encode()).hexdigest()[:8], 16) % k


def evaluate(rows, weak, k):
    res = {}
    for card in sorted({r['card'] for r in rows}):
        rs = [r for r in rows if r['card'] == card and r['fit'] in ('fits', 'not_now')]
        if len(rs) < 20:
            res[card] = dict(n=len(rs), note='too few labels'); continue
        tp = fp = tn = fn = 0
        for f in range(k):
            tr = [r for r in rs if fold_of(r['family_id'], k) != f] + [w for w in weak if w['card'] == card
                                                                      and fold_of(w['family_id'], k) != f]
            te = [r for r in rs if fold_of(r['family_id'], k) == f]
            if not te or len({r['fit'] for r in tr}) < 2:
                continue
            g = AP.SkillGate.fit(tr)
            for r in te:
                apply_ = g.decide(r['query'], card)['apply']
                pos = r['fit'] == 'fits'
                tp += apply_ and pos; fp += apply_ and not pos; tn += (not apply_) and not pos; fn += (not apply_) and pos
        n = tp + fp + tn + fn
        base = Counter(r['fit'] for r in rs)
        res[card] = dict(n=n, labels=dict(base), accuracy=(tp + tn) / n if n else None,
                         always_apply_accuracy=base['fits'] / len(rs), majority_accuracy=max(base.values()) / len(rs),
                         veto_precision=tn / (tn + fn) if tn + fn else None, veto_recall=tn / (tn + fp) if tn + fp else None,
                         wrongly_vetoed_fits=fn)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--labels', required=True)
    ap.add_argument('--weak')
    ap.add_argument('--out', required=True)
    ap.add_argument('--folds', type=int, default=5)
    a = ap.parse_args()
    rows = [r for r in jl(a.labels) if r['card'] != 'G']
    weak = jl(a.weak) if a.weak else []
    out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
    ev = dict(teacher_only=evaluate(rows, [], a.folds))
    if weak:
        ev['teacher_plus_esconv_weak'] = evaluate(rows, weak, a.folds)
    gate = AP.SkillGate.fit([r for r in rows if r['fit'] in ('fits', 'not_now')])
    # runtime keys are skill ids
    card_ids = {r['card']: r['skill_id'] for r in rows}
    gd = gate.to_dict()
    gd = AP.SkillGate({card_ids[c]: w for c, w in gd['weights'].items()}, dim=gd['dim'], threshold=gd['threshold'],
                      min_rows=gd['min_rows'], counts={card_ids[c]: v for c, v in gd['counts'].items()}).to_dict()
    (out / 'SKILL_GATE.json').write_text(json.dumps(gd))
    rep = dict(protocol='nac-b-skill-gate-v1', labels=len(rows), families=len({r['family_id'] for r in rows}),
               weak_rows=len(weak), folds=a.folds, cv=ev, gate_sha256=gd['sha256'], runtime_default='off',
               note='family-grouped CV on fit labels only; threshold 0.5 fixed a priori; not calibrated on dev')
    (out / 'REPORT.json').write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
