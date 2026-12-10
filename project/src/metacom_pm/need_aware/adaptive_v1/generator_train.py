"""Generator learning (METHOD s4): G-SFT, G-SFT+pair and G-adapt on the SAME G0, data, family-packed order, LoRA
init, optimizer schedule and step count. Reuses the native encoder (runtime.training.native_encoder / encode_reply:
inference chat ids, assistant-only targets, turn-end = inference EOS, no truncation), _reply_logp, TrainGuard,
evaluate_smoke and the seeded LoRA (runtime.lora) unchanged; only the objective is new and carries its own identity.

  L_G = L_resp + alpha L_ground + beta L_preserve + gamma (L_pair + lam_c L_change + lam_p L_keep)
  * buckets: response/memory/skill/pair rows -> L_resp; semantic -> L_ground; protect -> L_preserve (replay NLL of
    confirmed-correct G0 targets; optional fixed-G0 token KL ablation on the same prompt/target prefix);
  * every bucket is a family-weighted token mean inside the step (w_i = 1/rows of that family in the bucket), each
    family counts once however many variants it has; missing buckets contribute 0;
  * pair/group terms use delta = mean-token lp(chosen) - lp(rejected) (policy_loss), edges from A's group sidecar
    (pair_fit_ids). Families are packed WHOLE into steps, so every edge's anchors share one optimizer step;
  * exact two-pass gradient: pass 1 (no grad) computes all deltas of the step, autograd on the scalar objective
    gives dL/d(delta_i); pass 2 back-propagates each branch separately with that coefficient (one sequence graph
    alive at a time). Identical to joint back-propagation up to floating-point nondeterminism; extra cost = one
    no-grad forward per ranked branch (reported, not hidden).
G-SFT = the same rows as ordinary pooled SFT (sum NLL / sum target tokens, the reader semantics); G-SFT+pair adds only
the pair term; G-adapt = family weighting + bucket weights + pair + change/keep. 'dpo' is a separate explicitly named
method with a fixed reference (adapter disabled = G0) and sequence log-probs; a reference-free margin is never DPO.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
import math

from ..data.contracts import digest
from ..runtime import training as T
from . import contracts as C
from . import policy_loss as PL

GEN_TRAINER_VERSION = 'nac-generator-trainer-v1'
# Separate supervision objects (researcher 12-07 s3): each bucket has its own family weights, token normalisation and
# logged tokens/loss; pooled SFT (the fair ordinary baseline) ignores the buckets.
BUCKET_OF = dict(semantic='semantic', memory='memory', response='reply', pair='reply', skill='skill',
                 conditioned='conditioned', protect='protect')
BUCKETS = ('reply', 'conditioned', 'skill', 'semantic', 'memory', 'protect')
METHODS = {
    'G-SFT': dict(pooled=True, family_weighting=False, pair=False, group=False, preserve='replay', dpo=False),
    'G-SFT+pair': dict(pooled=True, family_weighting=False, pair=True, group=False, preserve='replay', dpo=False),
    # task-split SFT (分任务SFT): per-task buckets, family weighting, protection replay; NO pair / group terms -- the
    # honest name when no valid same-input pair or change/keep group labels exist
    'G-task': dict(pooled=False, family_weighting=True, pair=False, group=False, preserve='replay', dpo=False),
    'G-adapt': dict(pooled=False, family_weighting=True, pair=True, group=True, preserve='replay', dpo=False),
    'G-adapt-nogroup': dict(pooled=False, family_weighting=True, pair=True, group=False, preserve='replay', dpo=False),
    'G-adapt-kl': dict(pooled=False, family_weighting=True, pair=True, group=True, preserve='kl', dpo=False),
    'G-dpo': dict(pooled=True, family_weighting=False, pair=False, group=False, preserve='replay', dpo=True),
}
DEFAULT_CFG = dict(keep_form2='off',
                   bucket_weights=dict(reply=1.0, conditioned=1.0, skill=1.0, semantic=0.25, memory=0.25),
                   beta=0.1, gamma=0.1, lam_change=0.1, lam_keep=0.1, margin=0.2, eps=0.1, eta=1.0,
                   dpo_beta=0.1, learning_rate=1e-4, weight_decay=0.0, gradient_accumulation=16, epochs=2,
                   warmup_ratio=0.05, seed=17, max_train_sequence=12000,
                   lora=dict(suffixes=['q_proj', 'v_proj', 'in_proj_qkv'], r=8, alpha=16, dropout=0.0))


def config(method, **over):
    if method not in METHODS:
        raise ValueError('unknown generator method')
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    cfg.update(over)
    cfg['method'] = method
    cfg['objective'] = dict(METHODS[method])
    return cfg


def shared_config_sha(cfg):
    """Everything except the method/objective: must be equal across a matched comparison.
    keep_form2='off' is the pre-dd750270 behaviour and is left out so first-round run identities (cfd7d842) still
    reproduce; any other value is part of the identity."""
    return digest({k: v for k, v in cfg.items()
                   if k not in ('method', 'objective') and not (k == 'keep_form2' and v == 'off')})


# ------------------------------------------------------------------ data compile
def compile_data(fit_rows, groups=(), *, forbidden_families=()):
    """-> (reader rows, items meta, edges, summary). Edges whose anchors are missing / masked stay out (counted)."""
    rows = [C.validate_fit(r, forbidden_families=forbidden_families) for r in fit_rows]
    ids = [r['fit_id'] for r in rows]
    if len(set(ids)) != len(ids):
        raise C.ContractError('duplicate fit_id')
    by = {r['fit_id']: r for r in rows}
    edges, skipped = [], Counter()
    for g in groups:
        C.validate_group(g)
        for e in g['contrast_edges']:
            if not C.usable_edge(e):
                skipped['masked_or_ambiguous_or_no_pair_rows'] += 1; continue
            fa, fb = e['pair_fit_ids'][e['a']], e['pair_fit_ids'][e['b']]
            ra, rb = by.get(fa), by.get(fb)
            if ra is None or rb is None or not ra['rejected'] or not rb['rejected']:
                skipped['anchor_pair_row_missing'] += 1; continue
            if ra['family_id'] != g['family_id'] or rb['family_id'] != g['family_id']:
                raise C.ContractError('edge anchors belong to another family')
            if ra['task_id'] != e['a'] or rb['task_id'] != e['b']:
                raise C.ContractError('pair_fit_ids must point at rows of the named anchors')
            edges.append(dict(kind=e['kind'], a=fa, b=fb, family_id=g['family_id'],
                              keep_form=e.get('keep_form', 'same_texts') if e['kind'] == 'keep' else None))
    reader = [C.fit_to_reader(r) for r in rows]
    T.validate_reply(reader)
    seen = set()
    nll_first = {}
    for r in rows:                     # one chosen under one input carries ONE NLL term, however many rejected it has
        k = digest([r['messages'], r['chosen']])
        nll_first[r['fit_id']] = k not in seen
        seen.add(k)
    meta = {r['fit_id']: dict(bucket=BUCKET_OF[r['task_type']], family=r['family_id'], task_type=r['task_type'],
                              ranked=bool(r['rejected']), nll=nll_first[r['fit_id']]) for r in rows}
    summary = dict(rows=len(rows), families=len({r['family_id'] for r in rows}),
                   task_types=dict(Counter(r['task_type'] for r in rows)), pairs=sum(bool(r['rejected']) for r in rows),
                   edges=dict(Counter(e['kind'] for e in edges)), edges_skipped=dict(skipped),
                   keep_forms=dict(Counter(e['keep_form'] for e in edges if e['kind'] == 'keep')),
                   nll_duplicates_ranking_only=sum(not v for v in nll_first.values()),
                   fit_rows_sha256=digest(rows), groups_sha256=digest(list(groups)))
    return reader, meta, edges, summary


def pack_steps(reader_rows, meta, accumulation, seed, epoch):
    """Whole families per step, families in a fixed seeded hash order (identical for every method)."""
    fams = defaultdict(list)
    for r in reader_rows:
        fams[meta[r['example_id']]['family']].append(r)
    order = sorted(fams, key=lambda f: hashlib.sha256(f'{seed}|e{epoch}|{f}'.encode()).hexdigest())
    steps, cur = [], []
    for f in order:
        block = sorted(fams[f], key=lambda r: r['example_id'])
        if cur and len(cur) + len(block) > accumulation:
            steps.append(cur); cur = []
        cur.extend(block)
        if len(cur) >= accumulation:
            steps.append(cur); cur = []
    if cur:
        steps.append(cur)
    return steps


def plan(reader_rows, meta, cfg):
    steps = [pack_steps(reader_rows, meta, cfg['gradient_accumulation'], cfg['seed'], e) for e in range(cfg['epochs'])]
    total = sum(len(s) for s in steps)
    return dict(steps_per_epoch=[len(s) for s in steps], total_steps=total,
                warmup_steps=max(1, math.ceil(cfg['warmup_ratio'] * total)),
                order_sha256=digest([[[r['example_id'] for r in st] for st in ep] for ep in steps])), steps


# ------------------------------------------------------------------ objective coefficients (pure, CPU-testable)
def step_coefficients(step_rows, meta, edges, deltas, cfg, *, ref=None):
    """deltas: example_id -> (lp_c_mean, lp_r_mean, lp_c_sum, lp_r_sum) from the no-grad pass (ranked rows only).
    Returns (nll_weight per example_id, branch coefficient per (example_id, 'c'|'r'), value parts).
    nll weight multiplies nll_sum; branch coefficient multiplies the MEAN token log-prob of that branch (or the SUM
    for dpo)."""
    import torch
    obj = cfg['objective']
    ids = [r['example_id'] for r in step_rows]
    tok = {r['example_id']: r['_target_tokens'] for r in step_rows}
    w_nll = {}
    parts = {}
    nll_ids = [i for i in ids if meta[i].get('nll', True)]
    if obj['pooled']:
        denom = sum(tok[i] for i in nll_ids)
        for i in nll_ids:
            w_nll[i] = 1.0 / denom
    else:
        lam = dict(cfg['bucket_weights'], protect=cfg['beta'] if obj['preserve'] == 'replay' else 0.0)
        for b in BUCKETS:
            members = [i for i in nll_ids if meta[i]['bucket'] == b]
            if not members:
                continue
            fw = PL.family_weights([meta[i]['family'] for i in members]) if obj['family_weighting'] else [1.0] * len(members)
            denom = sum(w * tok[i] for w, i in zip(fw, members))
            for w, i in zip(fw, members):
                w_nll[i] = lam[b] * w / denom
    coef = {}
    ranked = [i for i in ids if i in deltas]
    if not ranked or not (obj['pair'] or obj['group'] or obj['dpo']):
        return w_nll, coef, parts
    leaf = {i: torch.tensor(deltas[i][0] - deltas[i][1], dtype=torch.float64, requires_grad=True) for i in ranked}
    total = torch.zeros((), dtype=torch.float64)
    if obj['dpo']:
        if ref is None:
            raise ValueError('dpo requires fixed reference log-probs')
        lc = {i: torch.tensor(deltas[i][2], dtype=torch.float64, requires_grad=True) for i in ranked}
        lr = {i: torch.tensor(deltas[i][3], dtype=torch.float64, requires_grad=True) for i in ranked}
        vals = [PL.dpo_loss(lc[i], lr[i], ref[i][0], ref[i][1], beta=cfg['dpo_beta']) for i in ranked]
        v = torch.stack(vals).mean()
        parts['ranking_value'] = float(v)
        v.backward()
        for i in ranked:
            coef[(i, 'c_sum')] = float(lc[i].grad); coef[(i, 'r_sum')] = float(lr[i].grad)
        parts['dpo'] = float(v)
        return w_nll, coef, parts
    fam = lambda i: meta[i]['family']
    if obj['pair']:
        v = PL.weighted_mean([torch.nn.functional.softplus(cfg['margin'] - leaf[i]) for i in ranked],
                             PL.family_weights([fam(i) for i in ranked]) if obj['family_weighting'] else [1.0] * len(ranked))
        parts['pair'] = float(v); total = total + v
    if obj['group']:
        here = set(ranked)
        ch = [e for e in edges if e['kind'] == 'change' and e['a'] in here and e['b'] in here]
        kp = [e for e in edges if e['kind'] == 'keep' and e['a'] in here and e['b'] in here]
        if ch:
            v = PL.weighted_mean([PL.oriented_change(leaf[e['a']], leaf[e['b']], margin=cfg['margin'], eta=cfg['eta'])
                                  for e in ch], PL.family_weights([e['family_id'] for e in ch]))
            parts['change'] = float(v); total = total + cfg['lam_change'] * v
        # form 1 (same texts at both anchors): equality of the SAME pair's margin -> keep_loss.
        # form 2 (own chosen at each anchor, shared rejected): different chosen texts have no common log-prob scale, so
        # equality is NOT implied; cfg['keep_form2'] = 'off' (default, never silently used) | 'hinge' (both anchors prefer
        # their own correct reply by >= margin) | 'equal' (ablation only).
        k1 = [e for e in kp if e.get('keep_form', 'same_texts') == 'same_texts']
        k2 = [e for e in kp if e.get('keep_form') == 'own_chosen_shared_rejected']
        if k1:
            v = PL.weighted_mean([PL.keep_loss(leaf[e['a']], leaf[e['b']], eps=cfg['eps']) for e in k1],
                                 PL.family_weights([e['family_id'] for e in k1]))
            parts['keep'] = float(v); total = total + cfg['lam_keep'] * v
        mode2 = cfg.get('keep_form2', 'off')
        if k2 and mode2 != 'off':
            if mode2 == 'hinge':
                terms = [torch.relu(cfg['margin'] - leaf[e['a']]) + torch.relu(cfg['margin'] - leaf[e['b']]) for e in k2]
            elif mode2 == 'equal':
                terms = [PL.keep_loss(leaf[e['a']], leaf[e['b']], eps=cfg['eps']) for e in k2]
            else:
                raise ValueError('keep_form2 must be off | hinge | equal')
            v = PL.weighted_mean(terms, PL.family_weights([e['family_id'] for e in k2]))
            parts['keep_form2'] = float(v); total = total + cfg['lam_keep'] * v
        parts['keep_edges_form1'], parts['keep_edges_form2'] = len(k1), len(k2)
        parts['edges_in_step'] = len(ch) + len(kp)
    if total.requires_grad:
        parts['ranking_value'] = float(cfg['gamma'] * total)
        (cfg['gamma'] * total).backward()
        for i in ranked:
            g = float(leaf[i].grad) if leaf[i].grad is not None else 0.0
            if g:
                coef[(i, 'c')] = g          # d/d lp_c = +dL/d delta
                coef[(i, 'r')] = -g         # d/d lp_r = -dL/d delta
    return w_nll, coef, parts


@contextmanager
def adapter_disabled(model):
    """Fixed reference = G0: every LoRALinear scale set to 0 (y + 0 * delta == base output) and restored after."""
    mods = [m for m in model.modules() if hasattr(m, 'lora_A') and hasattr(m, 'scale')]
    old = [m.scale for m in mods]
    for m in mods:
        m.scale = 0.0
    try:
        yield len(mods)
    finally:
        for m, s in zip(mods, old):
            m.scale = s


def _kl_to_reference(model, enc, device):
    """mean over target tokens of KL(p_G0 || p_G); same prompt/target prefix (teacher-forced)."""
    import torch
    ids = torch.tensor([list(enc.input_ids)], device=device)
    n = enc.target_tokens
    with torch.no_grad(), adapter_disabled(model):
        ref = torch.log_softmax(T._tail_logits(model, ids, n + 1)[:, :-1].float(), -1)
    cur = torch.log_softmax(T._tail_logits(model, ids, n + 1)[:, :-1].float(), -1)
    return (ref.exp() * (ref - cur)).sum(-1).mean()


# ------------------------------------------------------------------ trainer
def train_generator(model, epochs_steps, meta, edges, cfg, *, guard, device='cpu', clock=None, max_steps,
                    log_path=None, peak=lambda: None, smoke_steps=T.SMOKE_STEPS, on_epoch_end=None):
    """epochs_steps: per epoch, a list of steps; each step a list of encoded items
    dict(example_id, chosen=EncodedResponse, rejected=[EncodedResponse]) in the packed order."""
    import time as _time
    import torch
    from ..runtime import lora as LORA
    clock = clock or _time.monotonic
    obj = cfg['objective']
    torch.manual_seed(cfg['seed'])
    named = LORA.trainable(model)
    params = [p for _, p in named]
    if not params or any('.lora_' not in n for n, _ in named):
        raise ValueError('only adapter parameters may be trainable')
    opt = torch.optim.AdamW(params, lr=cfg['learning_rate'], betas=(.9, .999), eps=1e-8, weight_decay=cfg['weight_decay'])
    planned = sum(len(ep) for ep in epochs_steps)
    warm = cfg.get('warmup_steps') or max(1, math.ceil(cfg['warmup_ratio'] * planned))
    step, log, stop, smoke = 0, [], None, None
    prev = [p.detach().clone() for p in params]
    fw = Counter()
    sink = open(log_path, 'a') if log_path else None
    model.train()
    try:
        for ep, steps in enumerate(epochs_steps):
            for group in steps:
                if step >= max_steps:
                    stop = 'max_steps'; break
                s0 = clock()
                for pg in opt.param_groups:
                    pg['lr'] = cfg['learning_rate'] * min(1., (step + 1) / max(1, warm))
                opt.zero_grad(set_to_none=True)
                total, parts, kl_vals = accumulate_step(model, group, meta, edges, cfg, guard=guard, device=device, fw=fw)
                gn = float(torch.nn.utils.clip_grad_norm_(params, 1.0))
                lr_used = float(opt.param_groups[0]['lr'])
                if not (math.isfinite(total) and math.isfinite(gn)):
                    stop = 'non-finite loss or gradient'
                    log.append(dict(step=step + 1, epoch=ep, loss=total, grad_norm=gn, grad_finite=False, lr=lr_used,
                                    applied=False))
                    break
                opt.step()
                with torch.no_grad():
                    upd = math.sqrt(sum(float((p.detach() - q).float().pow(2).sum()) for p, q in zip(params, prev)))
                    for p, q in zip(params, prev):
                        q.copy_(p.detach())
                step += 1
                step_tokens = sum(len(e['chosen'].input_ids) + sum(len(x.input_ids) for x in e['rejected']) for e in group)
                entry = dict(step=step, epoch=ep, rows=len(group), loss=total, parts=parts,
                             kl_mean=(sum(kl_vals) / len(kl_vals)) if kl_vals else None, step_tokens=step_tokens,
                             max_seq_tokens=max(len(e['chosen'].input_ids) for e in group), grad_norm=gn,
                             grad_finite=True, lr=lr_used, adapter_update_l2=upd, applied=True, seconds=clock() - s0,
                             elapsed=guard.elapsed())
                log.append(entry)
                if sink:
                    sink.write(json.dumps(entry) + '\n'); sink.flush()
                if step == smoke_steps and smoke is None:
                    base_grads = sum(p.grad is not None for n, p in model.named_parameters() if '.lora_' not in n)
                    smoke = T.evaluate_smoke(log, planned_steps=min(max_steps, planned), guard=guard, peak_bytes=peak(),
                                             base_grads=base_grads)
                    if not smoke['passed']:
                        stop = 'technical smoke failed'; break
            if stop:
                break
            if on_epoch_end:
                on_epoch_end(ep, step)
    except T.TrainStop as exc:
        stop = exc.reason
    finally:
        if sink:
            sink.close()
    stop = stop or 'epochs_done'
    applied = [e for e in log if e.get('applied')]
    tot = {}
    for e in applied:
        for bk, v in (e['parts'].get('buckets') or {}).items():
            t = tot.setdefault(bk, dict(rows=0, target_tokens=0, nll_sum=0.0, weighted=0.0))
            for k in t:
                t[k] += v[k]
    for t in tot.values():
        t['mean_token_nll'] = t['nll_sum'] / max(1, t['target_tokens'])
    return dict(version=GEN_TRAINER_VERSION, method=cfg['method'], objective=obj, steps=step, planned_steps=planned,
                buckets=tot,
                approved_steps=max_steps, complete=stop in ('epochs_done', 'max_steps') and step == max_steps == planned,
                stop=stop, seconds=round(guard.elapsed(), 3), forwards=dict(fw), smoke=smoke, log=log,
                cfg={k: v for k, v in cfg.items()},
                realised=dict(lr=[e['lr'] for e in applied], zero_update_steps=sum(e['adapter_update_l2'] == 0. for e in applied),
                              all_finite=all(e.get('grad_finite') for e in log)))


def accumulate_step(model, group, meta, edges, cfg, *, guard, device, fw=None):
    """Pass 1 (no grad) deltas -> objective coefficients -> pass 2 per-branch backward. Gradients are ACCUMULATED
    into .grad (caller zeroes / steps). Returns (loss value, parts, kl values)."""
    import torch
    obj = cfg['objective']
    fw = fw if fw is not None else Counter()
    rows = [dict(example_id=e['example_id'], _target_tokens=e['chosen'].target_tokens) for e in group]
    need_rank = obj['pair'] or obj['group'] or obj['dpo']
    deltas, ref = {}, {}
    if need_rank:
        with torch.no_grad():                                     # pass 1
            for e in group:
                if not e['rejected']:
                    continue
                guard.check()
                nc, mc = T._reply_logp(model, e['chosen'], device)
                nr, mr = T._reply_logp(model, e['rejected'][0], device)
                deltas[e['example_id']] = (float(mc), float(mr), float(-nc), float(-nr))
                fw['pass1_nograd'] += 2
                if obj['dpo']:
                    with adapter_disabled(model):
                        rc, _ = T._reply_logp(model, e['chosen'], device)
                        rr, _ = T._reply_logp(model, e['rejected'][0], device)
                    ref[e['example_id']] = (float(-rc), float(-rr))
                    fw['reference_nograd'] += 2
    w_nll, coef, parts = step_coefficients(rows, meta, edges, deltas, cfg, ref=ref or None)
    nll_part, kl_part = 0., 0.
    kl_vals = []
    pres = [e for e in group if meta[e['example_id']]['bucket'] == 'protect']
    kl_w = PL.family_weights([meta[e['example_id']]['family'] for e in pres]) if pres else []
    kl_norm = sum(kl_w) or 1.0
    for e in group:                                                # pass 2
        i = e['example_id']
        guard.check()
        nll, lp = T._reply_logp(model, e['chosen'], device)
        loss = w_nll.get(i, 0.) * nll
        nll_part += float(loss)
        bk = meta[i]['bucket']
        per = parts.setdefault('buckets', {}).setdefault(bk, dict(rows=0, target_tokens=0, nll_sum=0.0, weighted=0.0))
        per['rows'] += 1; per['target_tokens'] += e['chosen'].target_tokens
        per['nll_sum'] += float(nll); per['weighted'] += float(loss)
        if (i, 'c') in coef:
            loss = loss + coef[(i, 'c')] * lp
        if (i, 'c_sum') in coef:
            loss = loss + coef[(i, 'c_sum')] * (-nll)
        if obj['preserve'] == 'kl' and meta[i]['bucket'] == 'protect':
            kl = _kl_to_reference(model, e['chosen'], device)
            kl_vals.append(float(kl))
            kterm = cfg['beta'] * kl_w[pres.index(e)] / kl_norm * kl
            kl_part += float(kterm)
            loss = loss + kterm
            fw['reference_nograd'] += 1
        loss.backward(); fw['chosen_grad'] += 1
        if e['rejected'] and ((i, 'r') in coef or (i, 'r_sum') in coef):
            guard.check()
            nr, lr_ = T._reply_logp(model, e['rejected'][0], device)
            l2 = coef.get((i, 'r'), 0.) * lr_ + coef.get((i, 'r_sum'), 0.) * (-nr)
            l2.backward(); fw['rejected_grad'] += 1
    parts['nll_value'] = nll_part
    total = nll_part + kl_part + parts.get('ranking_value', 0.)     # the objective value (not the linear surrogate)
    return total, parts, kl_vals


def objective_accounting(enc_steps, meta, cfg):
    """Where the NLL objective actually goes (not the configured weights): per bucket over the whole plan
      rows / families / supervised target tokens / token share (what pooled SFT optimises),
      objective mass = sum over steps of sum_i w_i * T_i  (w_i = the exact step_coefficients NLL weight; the mean
        gradient pressure on that bucket's tokens, assuming similar per-token gradient norms),
      steps present, family exposure (rows per family: mean / max).
    Ranking terms (pair / change / keep) are reported by count only: their weight depends on the deltas at train time."""
    out, fam_rows = {}, defaultdict(Counter)
    total_mass = total_tok = 0.0
    for ep in enc_steps:
        for st in ep:
            rows = [dict(example_id=e['example_id'], _target_tokens=e['chosen'].target_tokens) for e in st]
            w, _, _ = step_coefficients(rows, meta, [], {}, cfg)
            here = set()
            for r in rows:
                i, b = r['example_id'], meta[r['example_id']]['bucket']
                d = out.setdefault(b, dict(rows=0, target_tokens=0, mass=0.0, steps=0, ranked_rows=0))
                d['rows'] += 1; d['target_tokens'] += r['_target_tokens']
                d['mass'] += w.get(i, 0.0) * r['_target_tokens']
                d['ranked_rows'] += bool(meta[i]['ranked'])
                fam_rows[b][meta[i]['family']] += 1
                here.add(b)
                total_mass += w.get(i, 0.0) * r['_target_tokens']; total_tok += r['_target_tokens']
            for b in here:
                out[b]['steps'] += 1
    for b, d in out.items():
        fr = list(fam_rows[b].values())
        d.update(families=len(fr), rows_per_family_mean=round(sum(fr) / len(fr), 2), rows_per_family_max=max(fr),
                 token_share=round(d['target_tokens'] / total_tok, 4) if total_tok else None,
                 objective_share=round(d['mass'] / total_mass, 4) if total_mass else None, mass=round(d['mass'], 4))
    return dict(method=cfg['method'], buckets=out,
                note='objective_share = share of NLL gradient pressure under this method; token_share = pooled-SFT share')


def encode_steps(steps_rows, encode_one, *, eos_ids, turn_end_id):
    """Encode each packed step with the existing encode_reply (inference prompt ids, turn-end checks)."""
    out = []
    for ep in steps_rows:
        e_out = []
        for st in ep:
            enc, _ = T.encode_reply(st, encode_one, eos_ids=eos_ids, turn_end_id=turn_end_id)
            e_out.append(enc)
        out.append(e_out)
    return out


def validate_matched(receipts):
    """Matched comparison: same base, init, adapter config, shared config, order, realised steps and lr schedule."""
    for f in ('base_g_id', 'init_adapter_sha256', 'adapter_config_sha256', 'shared_config_sha256', 'order_sha256',
              'train_data_sha256'):
        if len({r.get(f) for r in receipts}) != 1:
            raise C.ContractError('matched generator comparison differs in ' + f)
    tr = [r['trainer'] for r in receipts]
    if len({t['steps'] for t in tr}) != 1 or not all(t['complete'] for t in tr):
        raise C.ContractError('unequal or incomplete realised optimizer steps')
    if any(t['realised']['lr'] != tr[0]['realised']['lr'] for t in tr):
        raise C.ContractError('realised learning-rate schedules differ')
    shas = [r['adapter']['adapter_sha256'] for r in receipts]
    if len(set(shas)) != len(shas):
        raise C.ContractError('two methods point to the same adapter bytes')
    return dict(methods=[r['method'] for r in receipts], steps=tr[0]['steps'],
                forwards={r['method']: r['trainer']['forwards'] for r in receipts})
