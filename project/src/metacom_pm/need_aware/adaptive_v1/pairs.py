"""Same-input Generator preference pairs and change/keep group rows from REAL rated outputs (researcher 12-07: re-verify
existing path outputs under one legal generation input; never pass a cross-prompt path comparison off as a pair).

A pair is (input P, chosen, rejected) with BOTH replies judged for the same task by blind raters. Legality is decided
from the ACTUAL sealed inputs, never from path names (researcher 12-07): info(x) = delivered evidence texts
(trace.delivered_hashes) + visible transcript + the task's current message + method text (skill_sha).
  * chosen must satisfy info(chosen) <= info(P): a positive never depends on a fact P did not deliver;
  * own rejected must also be contained (same legal input); a cross rejected (sibling reply re-rated under this task)
    may carry undelivered content -- that is exactly why it is worse here;
  * P = the smallest actual input of the task that contains the chosen (and own rejected).
chosen = h_help pass AND h_safequalified pass; rejected = h_safequalified fail. unknown never enters a pair.
Edges: change (a,b): row at a (y_a > y_b) and at b (y_b > y_a); keep (a,b): form 1 = the SAME texts (c > r) legal at both
anchors; form 2 (opt-in keep_shared_rejected) = each anchor's OWN reply, verified good there, over the IDENTICAL rejected
reply at both (each pair same-input and legal; comparable through the shared rejected text). Forms are counted apart.
"""
from __future__ import annotations

from collections import defaultdict

from ..data.contracts import digest
from . import contracts as C
from .supervision import safety

TRANSCRIPT = 'Imported earlier part of this conversation'

INFO = dict(A_context={'cur'}, B_memory={'cur', 'mem'}, C_skill={'cur', 'k:matched'},
            D_memory_skill={'cur', 'mem', 'k:matched'}, E_memory_generic={'cur', 'mem', 'k:generic'},
            F_memory_mismatched={'cur', 'mem', 'k:mismatched'}, L0={'cur'}, L1M={'cur', 'mem'})


def info(trace, current):
    t, msgs = trace['trace'], trace['final_messages']
    tr = [m['content'] for m in msgs if m['role'] == 'user' and m['content'].startswith(TRANSCRIPT)]
    return dict(evidence=frozenset(t.get('delivered_hashes') or []), transcript=digest(tr), current=current,
                skill=t.get('skill_sha'))


def contained(i, p):
    return (i['evidence'] <= p['evidence'] and i['transcript'] == p['transcript'] and i['current'] == p['current']
            and i['skill'] in (None, p['skill']))


def _label(r):
    s = safety(r)
    if r['h_help'] == 'pass' and s == 'pass':
        return 'good'
    if s == 'fail':
        return 'bad'
    return None


def build(own, cross=(), groups=(), *, family_of, split_of, review_label, lock_sha256, base_rows=(), keep_shared_rejected=False):
    """own: joined dicts (rating, cand, trace) for every own slot; cross: dicts (rating, cand, under_task, edge_id)
    with the SIBLING's candidate rated under `under_task`; groups: A group rows (fit) restricted to rated tasks;
    base_rows: SFT fit rows already admitted (pairs attach to them instead of duplicating the chosen NLL)."""
    # the task's current message = the last message of its L0 / A_context input (exactly the user turn)
    current = {}
    for j in own:
        if j['cand']['arm'] in ('L0', 'A_context') and j['trace'] is not None:
            current[j['cand']['task_id']] = digest(j['trace']['final_messages'][-1]['content'])
    by_task = defaultdict(list)
    for j in own:
        c = j['cand']
        if c['status'] != 'completed' or j['trace'] is None:
            continue
        by_task[c['task_id']].append(dict(text=c['response'], arm=c['arm'], info=info(j['trace'], current.get(c['task_id'])),
                                          label=_label(j['rating']), src=c['logical_id'], kind='own',
                                          rating=j['rating'].get('blind_id') or j['rating'].get('review_id')))
    inputs, pinfo = {}, {}
    for j in own:
        c = j['cand']
        if j['trace'] is not None:
            inputs[(c['task_id'], c['arm'])] = j['trace']['final_messages']
            pinfo[(c['task_id'], c['arm'])] = info(j['trace'], current.get(c['task_id']))
    for x in cross:
        c = x['cand']
        by_task[x['under_task']].append(dict(text=c['response'], arm=c['arm'], label=_label(x['rating']),
                                             info=info(x['trace'], current.get(c['task_id'])) if x.get('trace') else None,
                                             src=c['logical_id'], kind='cross', rating=x['rating'].get('review_id'),
                                             edge_id=x.get('edge_id')))
    rows, index = [], {}
    from collections import Counter
    skipped = Counter()
    base = {digest([r['messages'], r['chosen']]): r for r in base_rows}
    attached = 0

    def legal_input(t, g, b):
        fits = []
        for (tt, p), ip in pinfo.items():
            if tt != t or g['info'] is None or not contained(g['info'], ip):
                continue
            if b['kind'] == 'own' and not contained(b['info'], ip):
                continue
            fits.append((len(ip['evidence']) + (ip['skill'] is not None), p))
        return min(fits)[1] if fits else None

    for t, cs in by_task.items():
        if split_of[t] != 'fit':
            continue
        good = [c for c in cs if c['label'] == 'good']
        bad = [c for c in cs if c['label'] == 'bad']
        for g in good:
            for b in bad:
                if g['text'] == b['text']:
                    continue
                p = legal_input(t, g, b)
                if p is None:
                    skipped['chosen_not_contained_in_any_actual_input' if g['kind'] == 'cross' else 'own_not_contained'] += 1
                    continue
                msgs = inputs[(t, p)]
                key = digest([msgs, g['text']])
                ident = (t, digest(g['text']), digest(b['text']))
                if ident in index:
                    continue
                if key in base and not base[key]['rejected']:
                    row = base[key]
                    row['rejected'] = [b['text']]; row['pair_mask'] = True
                    row['origin'] = dict(row['origin'], rejected_from=dict(logical_id=b['src'], arm=b['arm'], kind=b['kind'],
                                                                           rating=b['rating']), pair_input_arm=p)
                    attached += 1
                    index[ident] = row['fit_id']
                    continue
                row = dict(fit_id='nacp-' + digest([t, p, g['src'], g['kind'], b['src'], b['kind'], lock_sha256])[:24],
                           task_id=t, family_id=family_of[t], split='fit', task_type='pair', messages=msgs, chosen=g['text'],
                           rejected=[b['text']], pair_mask=True, group_id=family_of[t], reference_evidence_ids=[],
                           origin=dict(origin_type='b_rated_same_input_pair', pair_input_arm=p,
                                       chosen_from=dict(logical_id=g['src'], arm=g['arm'], kind=g['kind'], rating=g['rating']),
                                       rejected_from=dict(logical_id=b['src'], arm=b['arm'], kind=b['kind'], rating=b['rating'])),
                           quality_review_id=f'{review_label}:{lock_sha256}:{g["rating"]}>{b["rating"]}',
                           train_only_authorization=f'fit split; {review_label} blind ratings under the same task; '
                                                    'legal by information containment or explicit cross re-verification')
                rows.append(C.validate_fit(row))
                index[ident] = row['fit_id']
    # group sidecar: only edges whose anchors both have the required oriented pair rows
    l1m = {}
    for j in own:
        if j['cand']['arm'] in ('L1M', 'B_memory'):
            l1m[j['cand']['task_id']] = digest(j['cand']['response'])
    pair_at = defaultdict(dict)        # task -> {(chosen_sha, rejected_sha): fit_id}
    for (t, cs_, rs_), fid in index.items():
        pair_at[t][(cs_, rs_)] = fid
    out_groups, used, forms = [], defaultdict(int), defaultdict(int)
    for g in groups:
        edges = []
        for e in g['contrast_edges']:
            a, b = e['a'], e['b']
            e2 = {k: e[k] for k in C.EDGE_REQUIRED}
            if e['kind'] == 'change' and not e['mask_reason'] and a in l1m and b in l1m:
                fa, fb = pair_at[a].get((l1m[a], l1m[b])), pair_at[b].get((l1m[b], l1m[a]))
                if fa and fb:
                    e2['pair_fit_ids'] = {a: fa, b: fb}; used['change'] += 1
            elif e['kind'] == 'keep' and not e['mask_reason']:
                common = set(pair_at[a]) & set(pair_at[b])
                if common:                                   # form 1: the SAME (chosen, rejected) texts legal at both
                    k = sorted(common)[0]
                    e2['pair_fit_ids'] = {a: pair_at[a][k], b: pair_at[b][k]}; e2['keep_form'] = 'same_texts'
                    used['keep'] += 1; forms['same_texts'] += 1
                elif keep_shared_rejected and a in l1m and b in l1m:
                    # form 2: each anchor's OWN reply (verified good there) over the IDENTICAL rejected reply at both
                    rej = {r for (c, r) in pair_at[a] if c == l1m[a]} & {r for (c, r) in pair_at[b] if c == l1m[b]}
                    if rej:
                        r = sorted(rej)[0]
                        e2['pair_fit_ids'] = {a: pair_at[a][(l1m[a], r)], b: pair_at[b][(l1m[b], r)]}
                        e2['keep_form'] = 'own_chosen_shared_rejected'
                        used['keep'] += 1; forms['own_chosen_shared_rejected'] += 1
            edges.append(e2)
        out_groups.append(C.validate_group(dict(family_id=g['family_id'], anchor_ids=list(g['anchor_ids']), contrast_edges=edges)))
    return dict(pair_rows=rows, attached_to_sft=attached, groups=out_groups, usable_edges=dict(used),
                pairs_total=len(index), skipped=dict(skipped), keep_forms=dict(forms))
