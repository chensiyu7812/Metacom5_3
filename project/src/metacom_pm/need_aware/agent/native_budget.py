"""Full-render native evidence guard for the 2026-12-02 finite amendment.

Historical WP3 packers remain proposal algorithms with their original identities.
This version checks the complete rendered block, including labels and header, for
every new budgeted arm. It never crops source text or silently removes references.
"""
from dataclasses import replace

from ..data.contracts import digest
from ..memory import reader as R

POLICY = 'naa-full-render-native-budget-v1'


def enforce(packed, count_tokens, budget=8192, *, protected=(), trim=True):
    units=list(packed.units);protected=set(protected)
    if not protected <= {u.unit_id for u in units}:
        raise ValueError('required reference missing before native budget check')
    before=count_tokens(R.render(units,'raw'));removed=[]
    while count_tokens(R.render(units,'raw'))>budget:
        if not trim:raise ValueError('complete rendered evidence exceeds native budget')
        blocks=[]
        for u in units:
            if u.speaker=='user' or not blocks:blocks.append([u])
            else:blocks[-1].append(u)
        allowed=[b for b in blocks if not protected.intersection(u.unit_id for u in b)]
        if not allowed:raise ValueError('reference evidence exceeds full-render native budget')
        drop={u.unit_id for u in allowed[-1]};removed.extend(u.unit_id for u in allowed[-1])
        units=[u for u in units if u.unit_id not in drop]
    block=R.render(units,'raw');used=count_tokens(block)
    receipt=dict(policy=POLICY,budget=budget,proposal_tokens=packed.tokens,
        before_full_render_tokens=before,full_render_tokens=used,removed_background_ids=removed,
        full_render_sha256=digest(block),protected_ids=sorted(protected))
    return replace(packed,units=tuple(units),tokens=used),receipt
