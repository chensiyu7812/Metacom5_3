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
