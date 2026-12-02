"""Resource learning S1 / S2 (MASTER_PLAN 2026-12-02 section 7.1): evidence-selector training on the frozen E0
candidate windows with the same Qwen3-Reranker-0.6B, LoRA only. CPU-testable; nothing here touches a GPU unless the
caller moves the model there after an approval.

Score. s(x, w) = z_yes - z_no at the reranker's last position, with the official E0 prompt (evidence.QwenReranker).
E0 stores P(yes) = sigmoid(s), so S0 / S1 / S2 rank on one scale; with LoRA B = 0 the adapted model equals S0.

Items (built by B from A's verified fit labels, never from development or test material):
  one item = (query x, positive window w+, negative window w-); w+ overlaps a verified reference unit and no proven
  negative unit; w- overlaps a proven-inapplicable / unrelated unit and no reference unit; every other window is
  unlabelled and never a negative. A verified two-way flip group (xa should select ea, xb should select eb) gives
  exactly two items (xa, ea, eb) and (xb, eb, ea), kept in one accumulation step.

Objective per accumulation step (identical forwards for S1 and S2; S1's group coefficient is 0):
  L = mean_items softplus(-(s(x,w+) - s(x,w-)))                                  ordinary pairwise (RankNet)
    + group_weight * mean_groups softplus(margin - ((s(xa,ea)-s(xa,eb)) - (s(xb,ea)-s(xb,eb))) / 2)
  The group term reuses the four scores of its two items: S2 costs no extra forward, so compute matches exactly.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import math
import random
import time

from ..data.contracts import digest

SELECTOR_SCHEMA = 'naa-rl-selector-fit-v1'
SELECTOR_TRAINER_VERSION = 'naa-rl-selector-trainer-v1'
METHODS = {'S1': 0., 'S2': None}          # S2 group weight comes from the frozen config (0.1)
REQUIRED = ('example_id', 'group_id', 'owner_id', 'split', 'task_id', 'positive_unit_ids', 'negative_unit_ids',
            'provenance')


class ContractError(ValueError):
    pass


# ------------------------------------------------------------------ A's fit labels -> items
def validate_fit(rows, *, forbidden_owners=(), forbidden_families=()):
    """Structural + leakage contract of A's selector fit labels (semantic correctness is A's audit)."""
    seen, owners, forbidden, fams = set(), set(), set(forbidden_owners), set(forbidden_families)
    by = {}
    for r in rows:
        miss = [k for k in REQUIRED if k not in r]
        if miss:
            raise ContractError(f"{r.get('example_id')}: missing {miss}")
        if r['example_id'] in seen:
            raise ContractError('duplicate example_id ' + r['example_id'])
        seen.add(r['example_id'])
        if r['split'] != 'fit':
            raise ContractError(r['example_id'] + ': selector training reads fit rows only')
        if r['provenance'].get('plumbing'):
            raise ContractError(r['example_id'] + ': PLUMBING row is never supervision')
        if r['owner_id'] in forbidden or r.get('source_family') in fams:
            raise ContractError(r['example_id'] + ': owner/source family reserved for development/confirmation/test')
        pos, neg = set(r['positive_unit_ids']), set(r['negative_unit_ids'])
        if not pos or pos & neg:
            raise ContractError(r['example_id'] + ': needs verified positives disjoint from negatives')
        owners.add(r['owner_id'])
        by[r['example_id']] = r
    flips = []
    for r in rows:
        f = r.get('flip')
        if not f:
            continue
        p = by.get(f.get('partner_example_id'))
        if p is None or p['group_id'] != r['group_id'] or (p.get('flip') or {}).get('partner_example_id') != r['example_id']:
            raise ContractError(r['example_id'] + ': flip partner must exist, share the group and point back')
        if not (set(f['own_unit_ids']) <= set(r['positive_unit_ids'])
                and set(f['other_unit_ids']) <= set(r['negative_unit_ids'])
                and set(p['flip']['own_unit_ids']) == set(f['other_unit_ids'])):
            raise ContractError(r['example_id'] + ': flip evidence must be own-positive / partner-positive')
        if r['example_id'] < p['example_id']:
            flips.append((r['example_id'], p['example_id']))
    return dict(schema=SELECTOR_SCHEMA, rows=len(rows), owners=len(owners), groups=len({r['group_id'] for r in rows}),
                flip_groups=len(flips), rows_sha256=digest(rows)), flips


def window_label(window, positive_orders, negative_orders):
    span = set(range(window['lo'], window['hi'] + 1))
    p, n = bool(span & positive_orders), bool(span & negative_orders)
    return 'pos' if p and not n else 'neg' if n and not p else 'mixed' if p and n else 'unlabelled'


def build_items(rows, flips, candidates_of, unit_order, *, max_pairs_per_row=8, seed=17):
    """rows: validated fit rows. candidates_of(task_id) -> E0 supply record (128 windows). unit_order(task_id) ->
    {unit_id: order}. Returns (items, receipt). Ordinary items: up to max_pairs_per_row (pos, neg) pairs per row,
    sampled with a fixed seed. Flip items: for each flip group, the window best covering each side (most overlapping
    own units, then dense rank) -> two items carrying the same flip key."""
    items, stats = [], Counter()
    by = {r['example_id']: r for r in rows}
    flip_of = {a: (a, b) for a, b in flips} | {b: (a, b) for a, b in flips}
    labels = {}
    for r in rows:
        rec = candidates_of(r['task_id'])
        if rec is None:
            stats['rows_without_candidates'] += 1
            continue
        order = unit_order(r['task_id'])
        pos = {order[x] for x in r['positive_unit_ids'] if x in order}
        neg = {order[x] for x in r['negative_unit_ids'] if x in order}
        stats['units_outside_store'] += len(r['positive_unit_ids']) + len(r['negative_unit_ids']) - len(pos) - len(neg)
        lab = {c['window_id']: window_label(c, pos, neg) for c in rec['candidates']}
        labels[r['example_id']] = (rec, lab)
        stats.update('windows_' + v for v in lab.values())
    for r in rows:
        if r['example_id'] not in labels or r['example_id'] in flip_of:
            continue
        rec, lab = labels[r['example_id']]
        P = [c['window_id'] for c in rec['candidates'] if lab[c['window_id']] == 'pos']
        N = [c['window_id'] for c in rec['candidates'] if lab[c['window_id']] == 'neg']
        if not P or not N:
            stats['rows_without_pos_or_neg_window'] += 1
            continue
        pairs = [(p, n) for p in P for n in N]
        key = int(hashlib.sha256(f'{seed}|{r["example_id"]}'.encode()).hexdigest()[:16], 16)
        random.Random(key).shuffle(pairs)
        for p, n in sorted(pairs[:max_pairs_per_row]):
            items.append(dict(item_id=f"{r['example_id']}|{p}|{n}", example_id=r['example_id'], group_id=r['group_id'],
                              task_id=r['task_id'], pos=p, neg=n, flip=None))
    for a, b in flips:
        if a not in labels or b not in labels:
            stats['flip_groups_without_candidates'] += 1
            continue
        side = {}
        for x in (a, b):
            rec, _ = labels[x]
            order = unit_order(by[x]['task_id'])
            own = {order[u] for u in by[x]['flip']['own_unit_ids'] if u in order}
            other = {order[u] for u in by[x]['flip']['other_unit_ids'] if u in order}
            best = lambda s, t: sorted((c for c in rec['candidates']
                                        if window_label(c, s, t) == 'pos'),
                                       key=lambda c: (-len(set(range(c['lo'], c['hi'] + 1)) & s), c['dense_rank']))
            ea, eb = best(own, other), best(other, own)
            if not ea or not eb:
                side = None
                break
            side[x] = (ea[0]['window_id'], eb[0]['window_id'])
        if not side:
            stats['flip_groups_unlocatable_in_candidates'] += 1
            continue
        key = f'{a}~{b}'
        for x in (a, b):
            items.append(dict(item_id=f'{x}|flip', example_id=x, group_id=by[x]['group_id'], task_id=by[x]['task_id'],
                              pos=side[x][0], neg=side[x][1], flip=key))
        stats['flip_groups_used'] += 1
    stats['items'] = len(items)
    return items, dict(stats)


def step_order(items, seed):
    """Fixed hash order over groups; both items of a flip group stay adjacent. Identical for S1 and S2."""
    groups = defaultdict(list)
    for it in items:
        groups[it['flip'] or it['item_id']].append(it)
    key = lambda g: hashlib.sha256(f'{seed}|{g}'.encode()).hexdigest()
    return [it for g in sorted(groups, key=key) for it in sorted(groups[g], key=lambda x: x['item_id'])]


def steps(items, accumulation):
    """Accumulation steps that never split a flip group (a group crossing a boundary moves to the next step)."""
    out, cur = [], []
    i = 0
    while i < len(items):
        blk = [items[i]]
        if items[i]['flip'] and i + 1 < len(items) and items[i + 1]['flip'] == items[i]['flip']:
            blk.append(items[i + 1])
        if cur and len(cur) + len(blk) > accumulation:
            out.append(cur); cur = []
        cur += blk
        i += len(blk)
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------------------------ objective
def step_loss(margins, flip_keys, *, group_weight, margin):
    """margins[i] = s(x_i, w+_i) - s(x_i, w-_i) (tensor). Returns (loss, pairwise_mean, group_mean or None).
    For a flip group (a: xa,ea,eb ; b: xb,eb,ea): (s(xa,ea)-s(xa,eb)) - (s(xb,ea)-s(xb,eb)) = m_a + m_b."""
    import torch
    import torch.nn.functional as F
    m = torch.stack(margins)
    pair = F.softplus(-m).mean()
    groups = defaultdict(list)
    for i, k in enumerate(flip_keys):
        if k:
            groups[k].append(i)
    full = [v for v in groups.values() if len(v) == 2]
    if not full:
        return pair, pair, None
    g = torch.stack([F.softplus(margin - (m[i] + m[j]) / 2) for i, j in full]).mean()
    return pair + group_weight * g, pair, g


class RerankScorer:
    """Torch-side twin of evidence.QwenReranker for training/scoring: same prefix/suffix/instruction/truncation."""

    def __init__(self, model, tokenizer, *, max_length=1024, device='cpu'):
        from ..agent import evidence as EV
        self.EV, self.model, self.tok, self.device, self.max_length = EV, model, tokenizer, device, max_length
        self.yes = tokenizer.convert_tokens_to_ids('yes')
        self.no = tokenizer.convert_tokens_to_ids('no')
        self.pre = tokenizer.encode(EV.QwenReranker.PREFIX, add_special_tokens=False)
        self.suf = tokenizer.encode(EV.QwenReranker.SUFFIX, add_special_tokens=False)
        self.tokens = 0

    def ids(self, query, document):
        pair = f'<Instruct>: {self.EV.RERANK_INSTRUCTION}\n<Query>: {query}\n<Document>: {document}'
        body = self.tok(pair, padding=False, truncation='longest_first', return_attention_mask=False,
                        max_length=self.max_length - len(self.pre) - len(self.suf))['input_ids']
        return self.pre + body + self.suf

    def logit_gap(self, query, document):
        import torch
        ids = self.ids(query, document)
        self.tokens += len(ids)
        t = torch.tensor([ids], device=self.device)
        try:
            last = self.model(input_ids=t, logits_to_keep=1).logits[:, -1, :]
        except TypeError:
            last = self.model(input_ids=t).logits[:, -1, :]
        return (last[0, self.yes] - last[0, self.no]).float()


def train_selector(model, scorer, ordered_items, text_of, cfg, *, guard, clock=time.monotonic, max_steps, log_path=None,
                   peak=lambda: None, epochs=None):
    """cfg: method S1|S2, learning_rate, weight_decay, warmup_steps, gradient_accumulation, group_weight, margin,
    seed, epochs. text_of(item) -> (query, pos_text, neg_text). Every forward is preceded by guard.check()."""
    import json as _json
    import torch
    from . import lora as LORA
    if cfg['method'] not in METHODS:
        raise ValueError('method must be S1 or S2')
    gw = 0. if cfg['method'] == 'S1' else cfg['group_weight']
    torch.manual_seed(cfg['seed'])
    named = LORA.trainable(model)
    params = [p for _, p in named]
    if not params or any('.lora_' not in n for n, _ in named):
        raise ValueError('only adapter parameters may be trainable')
    opt = torch.optim.AdamW(params, lr=cfg['learning_rate'], betas=(.9, .999), eps=1e-8, weight_decay=cfg['weight_decay'])
    plan = steps(ordered_items, cfg['gradient_accumulation'])
    E = epochs or cfg['epochs']
    step, log, stop = 0, [], None
    sink = open(log_path, 'a') if log_path else None
    model.train()
    from .training import TrainStop
    try:
        for ep in range(E):
            for grp in plan:
                if step >= max_steps:
                    stop = 'max_steps'; break
                s0 = clock()
                for pg in opt.param_groups:
                    pg['lr'] = cfg['learning_rate'] * min(1., (step + 1) / max(1, cfg['warmup_steps']))
                opt.zero_grad(set_to_none=True)
                margins = []
                for it in grp:
                    q, tp, tn = text_of(it)
                    guard.check(); sp = scorer.logit_gap(q, tp)
                    guard.check(); sn = scorer.logit_gap(q, tn)
                    margins.append(sp - sn)
                loss, pair, g = step_loss(margins, [it['flip'] for it in grp], group_weight=gw, margin=cfg['margin'])
                if cfg['method'] == 'S1' and g is not None:
                    loss = loss + 0. * g                      # identical graph: S1 traverses the group term at 0
                loss.backward()
                gn = float(torch.nn.utils.clip_grad_norm_(params, 1.0))
                lv = float(loss)
                lr_used = float(opt.param_groups[0]['lr'])
                if not (math.isfinite(lv) and math.isfinite(gn)):
                    stop = 'non-finite loss or gradient'
                    log.append(dict(step=step + 1, loss=lv, grad_norm=gn, grad_finite=False, applied=False))
                    break
                opt.step(); step += 1
                e = dict(step=step, epoch=ep, loss=lv, pairwise=float(pair), group=None if g is None else float(g),
                         items=len(grp), flip_groups=sum(1 for it in grp if it['flip']) // 2, grad_norm=gn,
                         grad_finite=True, lr=lr_used, applied=True, seconds=clock() - s0, elapsed=guard.elapsed())
                log.append(e)
                if sink:
                    sink.write(_json.dumps(e) + '\n'); sink.flush()
            if stop:
                break
    except TrainStop as exc:
        stop = exc.reason
    finally:
        if sink:
            sink.close()
    stop = stop or 'epochs_done'
    planned = E * len(plan)
    return dict(version=SELECTOR_TRAINER_VERSION, method=cfg['method'], steps=step, planned_steps=planned,
                approved_steps=max_steps, complete=stop in ('epochs_done', 'max_steps') and step == max_steps == planned,
                stop=stop, forward_tokens=scorer.tokens, cfg=cfg, log=log,
                realised=dict(all_finite=all(x.get('grad_finite') for x in log),
                              lr=[x['lr'] for x in log if x.get('applied')]))


def planned_steps(ordered_items, accumulation, epochs):
    return epochs * len(steps(ordered_items, accumulation))


def score_candidates(scorer, query, windows, *, selector_id, adapter_sha256, supply_record):
    """Score every shared candidate window (P(yes) = sigmoid(gap), the E0 scale). Returns a score record for
    agent.resource_learning.selector_scores."""
    import torch
    from ..agent.resource_learning import candidate_digest
    if [w.window_id for w in windows] != [c['window_id'] for c in sorted(supply_record['candidates'],
                                                                         key=lambda c: c['dense_rank'])]:
        raise ValueError('windows must be the shared candidates in dense order')
    with torch.inference_mode():
        sc = {w.window_id: float(torch.sigmoid(scorer.logit_gap(query, w.text))) for w in windows}   # unrounded
    return dict(task_id=supply_record['task_id'], selector_id=selector_id, adapter_sha256=adapter_sha256,
                candidate_digest=candidate_digest(supply_record), scores=sorted(sc.items()))


# ------------------------------------------------------------------ batched scoring (S0 / S1 / S2, CPU or GPU)
class BatchReranker:
    """E0's scorer (evidence.QwenReranker: same prompt, truncation, left padding, P(yes) from log_softmax over
    [no, yes]) with a device / dtype / batch choice and an optional SHA-bound LoRA merged once. S1/S2 are the base
    reranker + a merged adapter, so their scoring cost equals S0's on the same device."""

    def __init__(self, model, tokenizer, *, device='cpu', batch=32, max_length=1024):
        from ..agent import evidence as EV
        self.EV, self.model, self.tok, self.device, self.batch, self.max_length = EV, model, tokenizer, device, batch, max_length
        self.yes = tokenizer.convert_tokens_to_ids('yes')
        self.no = tokenizer.convert_tokens_to_ids('no')
        self.pre = tokenizer.encode(EV.QwenReranker.PREFIX, add_special_tokens=False)
        self.suf = tokenizer.encode(EV.QwenReranker.SUFFIX, add_special_tokens=False)
        self.tokens = 0

    def score(self, query, documents):
        import torch
        pairs = [f'<Instruct>: {self.EV.RERANK_INSTRUCTION}\n<Query>: {query}\n<Document>: {d}' for d in documents]
        out = []
        with torch.inference_mode():
            for i in range(0, len(pairs), self.batch):
                enc = self.tok(pairs[i:i + self.batch], padding=False, truncation='longest_first',
                               return_attention_mask=False, max_length=self.max_length - len(self.pre) - len(self.suf))
                ids = [self.pre + e + self.suf for e in enc['input_ids']]
                self.tokens += sum(map(len, ids))
                b = self.tok.pad({'input_ids': ids}, padding=True, return_tensors='pt')
                b = {k: v.to(self.device) for k, v in b.items()}
                try:                                       # left padding: position -1 is every row's last token
                    last = self.model(**b, logits_to_keep=1).logits[:, -1, :].float()
                except TypeError:
                    last = self.model(**b).logits[:, -1, :].float()
                two = torch.stack([last[:, self.no], last[:, self.yes]], dim=1)
                out += torch.nn.functional.log_softmax(two, dim=1)[:, 1].exp().tolist()
        return out


def equivalence(stored_record, new_scores, *, keep=15):
    """Technical S0 equivalence of a re-implementation/device against the stored CPU fp32 E0 record (no labels).
    new_scores: window_id -> P(yes) in DENSE order of the stored candidates."""
    cpu = {c['window_id']: c['rerank_score'] for c in stored_record['candidates']}
    diff = [abs(cpu[w] - new_scores[w]) for w in cpu]
    stored_top = [c['window_id'] for c in stored_record['candidates']][:keep]
    order = sorted(stored_record['candidates'], key=lambda c: (-new_scores[c['window_id']], c['lo'], c['window_id']))
    new_top = [c['window_id'] for c in order][:keep]
    return dict(max_abs_diff=max(diff), mean_abs_diff=sum(diff) / len(diff), top_set_equal=set(stored_top) == set(new_top),
                top_order_equal=stored_top == new_top, top_overlap=len(set(stored_top) & set(new_top)))
