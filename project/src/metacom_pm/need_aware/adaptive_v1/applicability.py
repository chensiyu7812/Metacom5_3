"""Current applicability of retrieved evidence (METHOD s2, last paragraph).

Host-side, deterministic, conservative: labels follow validity/scope recorded in the state, never a semantic
verdict. direct = an active bound user statement among the delivered records; background = reported / historical /
superseded (a past fact may still be useful context); ignore = revoked (must not be used or repeated); uncertain =
unresolved / inferred / not covered by any claim. A model plan (L2) may refine USE/IGNORE in natural language; the
host never turns a plan sentence into a fact. Constraints become concrete AVOID items for the Generator.
"""
from __future__ import annotations

LABELS = ('direct', 'background', 'ignore', 'uncertain')


def label_units(units, state):
    claims = (state or {}).get('claims', [])
    by_unit = {}
    for c in claims:
        for s in c['source_ids']:
            by_unit.setdefault(s, []).append(c)
    out = {}
    for u in units:
        cs = by_unit.get(u.unit_id, [])
        if any(c['validity'] == 'revoked' for c in cs):
            out[u.unit_id] = 'ignore'
        elif any(c['validity'] == 'active' and c['assertion_kind'] == 'explicit' and c['subject'] == 'user' for c in cs):
            out[u.unit_id] = 'direct'
        elif any(c['validity'] in ('historical', 'superseded') or c['assertion_kind'] == 'report' for c in cs):
            out[u.unit_id] = 'background'
        else:
            out[u.unit_id] = 'uncertain'
    return out


def revoked_units(units, state):
    """Records the user asked not to use (forget link) -> withheld from delivery; the request itself stays visible."""
    targets = {r['target'] for c in (state or {}).get('claims', []) for r in c['relations']
               if r.get('kind') == 'revokes' and r.get('target')}
    return [u for u in units if u.unit_id in targets]


def avoid_items(state):
    out = []
    for c in (state or {}).get('claims', []):
        if c['validity'] == 'superseded':
            out.append(f"Do not treat the earlier '{c['attribute']}: {c['value']}' as current.")
        if c['subject'] != 'user' and c['assertion_kind'] in ('explicit', 'report'):
            out.append(f"'{c['attribute']}: {c['value']}' is about {c['subject']}, not the user.")
    for g in (state or {}).get('fast', {}).get('constraints', []):
        out.append('Do not suggest anything that conflicts with: ' + g)
    return list(dict.fromkeys(out))[:6]


# ------------------------------------------------------------------ CPU skill-applicability gate (P2, ccf673b0)
import hashlib as _hl
import json as _json
import math as _m
import re as _re

GATE_VERSION = 'nac-skill-gate-v1'
_TOK = _re.compile(r"[a-z][a-z']+")


def _feats(text, dim):
    w = _TOK.findall((text or '').lower())
    grams = w + [a + '_' + b for a, b in zip(w, w[1:])]
    out = {}
    for g in grams:
        i = int(_hl.sha256(g.encode()).hexdigest()[:8], 16) % dim
        out[i] = out.get(i, 0.0) + 1.0
    n = _m.sqrt(sum(v * v for v in out.values())) or 1.0
    return {i: v / n for i, v in out.items()}


class SkillGate:
    """Per-card logistic gate over VISIBLE text only (current request [+ visible turns]); labels = host-verified
    fits / not_now judgments. Ranking score is still never applicability: the gate can only VETO the retrieved card
    (-> NONE, a legal fallback); it never adds a card. Cards with too few labels -> the gate abstains (apply=True)."""

    def __init__(self, weights, *, dim, threshold, min_rows, counts):
        self.w, self.dim, self.threshold, self.min_rows, self.counts = weights, dim, threshold, min_rows, counts

    @classmethod
    def fit(cls, rows, *, dim=4096, l2=1e-3, lr=0.5, epochs=200, threshold=0.5, min_rows=10, min_class=5, seed=17):
        import random
        by = {}
        for r in rows:
            if r['fit'] in ('fits', 'not_now'):
                by.setdefault(r['card'], []).append((_feats(r['query'], dim), 1.0 if r['fit'] == 'fits' else 0.0))
        weights, counts = {}, {}
        for card, data in sorted(by.items()):
            pos = int(sum(y for _, y in data))
            counts[card] = dict(n=len(data), fits=pos)
            if len(data) < min_rows or min(pos, len(data) - pos) < min_class:
                continue                    # one-sided / too few labels -> abstain (never an always-veto card)
            rnd = random.Random(seed)
            w, b = {}, 0.0
            for _ in range(epochs):
                rnd.shuffle(data)
                for x, y in data:
                    z = b + sum(w.get(i, 0.0) * v for i, v in x.items())
                    p = 1 / (1 + _m.exp(-max(-30.0, min(30.0, z))))
                    g = p - y
                    b -= lr * g
                    for i, v in x.items():
                        w[i] = w.get(i, 0.0) - lr * (g * v + l2 * w.get(i, 0.0))
            weights[card] = dict(b=b, w={str(i): v for i, v in w.items() if abs(v) > 1e-9})
        return cls(weights, dim=dim, threshold=threshold, min_rows=min_rows, counts=counts)

    def prob(self, text, card):
        m = self.w.get(card)
        if m is None:
            return None
        z = m['b'] + sum(m['w'].get(str(i), 0.0) * v for i, v in _feats(text, self.dim).items())
        return 1 / (1 + _m.exp(-max(-30.0, min(30.0, z))))

    def decide(self, text, card):
        p = self.prob(text, card)
        if p is None:
            return dict(apply=True, p=None, reason='card_not_in_gate')
        return dict(apply=p >= self.threshold, p=round(p, 4), reason='gate')

    def to_dict(self):
        body = dict(version=GATE_VERSION, dim=self.dim, threshold=self.threshold, min_rows=self.min_rows,
                    counts=self.counts, weights=self.w)
        return dict(body, sha256=_hl.sha256(_json.dumps(body, sort_keys=True).encode()).hexdigest())

    @classmethod
    def from_dict(cls, d):
        body = {k: v for k, v in d.items() if k != 'sha256'}
        if d.get('version') != GATE_VERSION or _hl.sha256(_json.dumps(body, sort_keys=True).encode()).hexdigest() != d['sha256']:
            raise ValueError('skill gate version/hash')
        return cls(d['weights'], dim=d['dim'], threshold=d['threshold'], min_rows=d['min_rows'], counts=d['counts'])

    def identity(self):
        return self.to_dict()['sha256']
