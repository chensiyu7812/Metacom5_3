"""Capability-mixed objective (NAC v1.2 integration B5; F09, F10). Old G-* methods (generator_train) are unchanged and
stay replayable; this is a new, separately versioned objective.

Target objective (the instruction's form):
    L = sum_k lambda_k  E_{f ~ U(families of task k)}  E_{v ~ U(views of f in k)} [ loss_k(v) ]

F09 -- what the G-task coefficients actually optimised (generator_train.step_coefficients):
  w_i = lambda_b * fw_i / sum_{j in bucket b, in THIS step} fw_j T_j   (weight on row i's token SUM)
  (1) target-token length weighting: inside a bucket a row's weight on its mean loss is proportional to its token
      count T_i -> a 120-token policy row outweighs a 13-token relation row ~9x when both are task_type 'semantic';
  (2) cross-step normalisation: the denominator is the bucket's tokens in the step the row happened to land in, so
      the same row gets a different weight in another packing, and a bucket that is present in a step always gets
      lambda_b there however few of its rows are present -> total weight ~ number of steps it appears in, not rows;
  (3) double balancing: whole-family packing + per-step family weights + per-step bucket normalisation all balance.
Fix: one constant coefficient per row for the whole run, computed from the full data,
    c_i = lambda_k / (Lambda * F_k * n_{k,f(i)})          (C-cap; sum_i c_i = 1, sum_{i in k} c_i = lambda_k / Lambda)
    c_i = T_i / sum_j T_j                                  (C-pool = ordinary pooled SFT, the standard baseline)
and step loss = S * sum_{i in step} c_i * loss_i (S = steps per epoch): the mean of the step losses over an epoch IS
L / Lambda, independent of packing. The sampler only guarantees every row once per epoch (whole families, seeded hash
order, generator_train.pack_steps); all balancing is in c_i (no second balancing).
loss_i = mean NLL over row i's SUPERVISED tokens (role-task masks; token_mean) or, as a declared ablation, an equal
mix of the decision / content / form field-group means (field_group) -- not the default (B7: no extra loss shape
without a shown failure of the ordinary one).

F10 -- plan-level change / keep edges are NOT a separate loss here: both endpoints are ordinary policy.judge targets
(FITS of the same concrete plan before and after the evidence edit); edge_metrics() scores both-ends-correct. The
group loss stays off (6 edges)."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
import json
import math

from ..data.contracts import digest
from ..runtime import training as T
from . import generator_train as G

CAP_VERSION = 'nac-capability-objective-v1'
METHODS = ('C-pool', 'C-cap')
DECISION = ('keyword', 'claim.who', 'claim.kind', 'claim.assertion', 'claim.scope', 'claim.validity', 'claim.cite',
            'constraint.cite', 'feedback.kind', 'feedback.target', 'feedback.reaction', 'rel.pair', 'rel.relation',
            'dep.ref', 'dep.relation', 'dep.status', 'fits.label', 'keyword.fits')
CONTENT = ('goal.text', 'claim.value', 'claim.topic', 'constraint.text', 'unknown.text', 'fits.reason', 'reply')
FORM = ('syntax', 'sep', 'terminal', None)
DEFAULT_LAMBDAS = {'assess.state': 1.0, 'assess.feedback': 1.0, 'assess.relation': 1.0, 'policy.judge': 1.0,
                   'reply': 1.0, 'conditioned': 1.0, 'skill': 1.0, 'semantic': 0.25, 'memory': 0.25, 'protect': 0.1}
CAP_CFG = dict(row_loss='token_mean', group_weights=dict(decision=1.0, content=1.0, form=1.0), lambdas=DEFAULT_LAMBDAS,
               sampler='every row once per epoch; whole families; seeded hash order (generator_train.pack_steps)',
               learning_rate=1e-4, weight_decay=0.0, gradient_accumulation=16, epochs=2, warmup_ratio=0.05, seed=17,
               max_train_sequence=12000, task_grad_diagnostics=True,
               lora=dict(suffixes=['q_proj', 'v_proj', 'in_proj_qkv'], r=8, alpha=16, dropout=0.0))


def field_group(f):
    if f in DECISION:
        return 'decision'
    if f in CONTENT:
        return 'content'
    return 'form'


def config(method, **over):
    if method not in METHODS:
        raise ValueError('unknown capability method')
    cfg = json.loads(json.dumps(CAP_CFG))
    cfg.update(over)
    cfg['method'] = method
    cfg['version'] = CAP_VERSION
    return cfg


def shared_config_sha(cfg):
    """Everything but the method: equal across a matched C-pool / C-cap comparison."""
    return digest({k: v for k, v in cfg.items() if k != 'method'})


# ------------------------------------------------------------------ items, coefficients, packing (pure, CPU)
def item(item_id, task, family, supervised_tokens, field_tokens=None, label_units=None):
    """One training row as the objective sees it. field_tokens: supervised tokens per field; label_units: annotated
    label units per field (from role_tasks field_counts '<field>:supervised')."""
    if supervised_tokens <= 0:
        raise ValueError(item_id + ': a row without supervised tokens is not a training row')
    return dict(item_id=item_id, task=task, family=family, supervised_tokens=int(supervised_tokens),
                field_tokens=dict(field_tokens or {}), label_units=dict(label_units or {}))


def coefficients(items, method, lambdas=None):
    """-> {item_id: c_i}; sum c_i = 1. C-cap: lambda_k / (Lambda F_k n_kf); C-pool: T_i / sum T."""
    if method == 'C-pool':
        tot = sum(it['supervised_tokens'] for it in items)
        return {it['item_id']: it['supervised_tokens'] / tot for it in items}
    if method != 'C-cap':
        raise ValueError('unknown capability method')
    lambdas = lambdas or DEFAULT_LAMBDAS
    fams = defaultdict(Counter)
    for it in items:
        fams[it['task']][it['family']] += 1
    missing = sorted(k for k in fams if k not in lambdas)
    if missing:
        raise ValueError('no lambda for task ' + ','.join(missing))
    lam_total = sum(lambdas[k] for k in fams)
    return {it['item_id']: lambdas[it['task']] / (lam_total * len(fams[it['task']]) * fams[it['task']][it['family']])
            for it in items}


def pack(items, accumulation, seed, epochs):
    """Every row exactly once per epoch (whole families, the same seeded order as the G-* methods)."""
    rows = [dict(example_id=it['item_id']) for it in items]
    meta = {it['item_id']: dict(family=it['family']) for it in items}
    out = [G.pack_steps(rows, meta, accumulation, seed, e) for e in range(epochs)]
    for ep in out:
        ids = [r['example_id'] for st in ep for r in st]
        if sorted(ids) != sorted(meta):
            raise ValueError('sampler must cover every row exactly once per epoch')
    return [[[r['example_id'] for r in st] for st in ep] for ep in out]


def accounting(items, steps, coef, method):
    """Per task, where the objective goes under these coefficients (exact; no training needed)."""
    by = defaultdict(list)
    for it in items:
        by[it['task']].append(it)
    tok_total = sum(it['supervised_tokens'] for it in items)
    present = Counter()
    for ep in steps[:1]:
        for st in ep:
            for k in {next(it['task'] for it in items if it['item_id'] == i) for i in st}:
                present[k] += 1
    out = {}
    for k, its in sorted(by.items()):
        fr = Counter(it['family'] for it in its)
        groups, labels = Counter(), Counter()
        for it in its:
            for f, n in it['field_tokens'].items():
                groups[field_group(f)] += n
            labels.update(it['label_units'])
        out[k] = dict(rows=len(its), families=len(fr), rows_per_family_mean=round(len(its) / len(fr), 2),
                      rows_per_family_max=max(fr.values()), supervised_tokens=sum(it['supervised_tokens'] for it in its),
                      token_share=round(sum(it['supervised_tokens'] for it in its) / tok_total, 4),
                      objective_share=round(sum(coef[it['item_id']] for it in its), 4),
                      steps_present_epoch0=present[k], token_groups=dict(groups),
                      effective_label_units=dict(sorted(labels.items())))
    return dict(method=method, tasks=out, steps_per_epoch=[len(ep) for ep in steps], rows=len(items))


def legacy_g_task_weights(items, steps, *, bucket_of=None, bucket_weights=None):
    """F09 measurement: the effective weight of each row's MEAN loss under generator_train G-task coefficients for
    the same rows and packing (role tasks are task_type 'semantic' -> one bucket). -> per task share, length
    correlation and per-row dispersion of the same row across epochs (packing dependence)."""
    bucket_of = bucket_of or (lambda it: 'semantic' if it['task'].startswith(('assess.', 'policy.')) else it['task'])
    cfg = G.config('G-task', **({'bucket_weights': bucket_weights} if bucket_weights else {}))
    by_id = {it['item_id']: it for it in items}
    meta = {i: dict(bucket=bucket_of(it), family=it['family'], nll=True) for i, it in by_id.items()}
    w_by_epoch = defaultdict(list)
    for ep in steps:
        for st in ep:
            rows = [dict(example_id=i, _target_tokens=by_id[i]['supervised_tokens']) for i in st]
            w, _, _ = G.step_coefficients(rows, meta, [], {}, cfg)
            for i in st:
                w_by_epoch[i].append(w.get(i, 0.0) * by_id[i]['supervised_tokens'])   # weight on the mean loss
    mean_w = {i: sum(v) / len(v) for i, v in w_by_epoch.items()}
    tot = sum(mean_w.values())
    share = Counter()
    for i, w in mean_w.items():
        share[by_id[i]['task']] += w / tot
    disp = [max(v) / min(v) for v in w_by_epoch.values() if len(v) > 1 and min(v) > 0]
    xs = [by_id[i]['supervised_tokens'] for i in mean_w]
    ys = [mean_w[i] for i in mean_w]
    return dict(task_share={k: round(v, 4) for k, v in sorted(share.items())},
                same_row_weight_ratio_across_epochs=dict(p50=_q(disp, .5), p90=_q(disp, .9), max=max(disp) if disp else None),
                corr_weight_vs_tokens=round(_corr(xs, ys), 3) if len(xs) > 2 else None,
                note='G-task weight on each row mean loss, averaged over epochs; C-cap gives every row of a (task, family) '
                     'one constant weight')


def _q(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(p * len(s)))], 3)


def _corr(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else 0.0


# ------------------------------------------------------------------ loss on masked rows (torch)
def from_reply(example_id, task, family, enc):
    """An existing EncodedResponse (every body token supervised) -> the masked-row form."""
    n = enc.target_tokens
    return dict(row_id=example_id, task_key=task, family_id=family, input_ids=list(enc.input_ids),
                labels=list(enc.labels), prompt_tokens=enc.prompt_tokens, body_fields=['reply'] * (n - 1) + ['terminal'])


def masked_token_nll(model, e, device):
    """-> (per-token NLL of the SUPERVISED body positions, their fields). Logits for the body positions only."""
    import torch
    ids = torch.tensor([e['input_ids']], device=device)
    n = len(e['input_ids']) - e['prompt_tokens']
    lg = T._tail_logits(model, ids, n + 1)[:, :-1].float()
    tgt = torch.tensor([e['labels'][-n:]], device=device)
    keep = tgt != -100
    if not bool(keep.any()):
        raise ValueError(e['row_id'] + ': no supervised token')
    nll = torch.nn.functional.cross_entropy(lg.reshape(-1, lg.shape[-1]), tgt.clamp(min=0).reshape(-1),
                                            reduction='none').reshape(tgt.shape)
    k = keep[0].tolist()
    return nll[keep], [f for f, m in zip(e['body_fields'], k) if m]


def row_loss(nll, fields, mode='token_mean', group_weights=None):
    if mode == 'token_mean':
        return nll.mean()
    if mode != 'field_group':
        raise ValueError('row_loss must be token_mean | field_group')
    gw = group_weights or CAP_CFG['group_weights']
    groups = [field_group(f) for f in fields]
    num, den = 0., 0.
    for g in sorted(set(groups)):
        idx = [i for i, x in enumerate(groups) if x == g]
        num = num + gw[g] * nll[idx].mean()
        den += gw[g]
    return num / den


def accumulate_cap_step(model, group, coef, cfg, *, scale, params, guard, device, fw=None):
    """sum_{i in step} scale * c_i * loss_i, backward per row (gradients ACCUMULATE). Rows are processed task by task;
    with cfg['task_grad_diagnostics'] each task's gradient is recovered as the difference of the accumulated adapter
    gradient before / after it (exact, no extra backward) -> per-task norm and pairwise cosine."""
    import torch
    fw = fw if fw is not None else Counter()
    by_task = defaultdict(list)
    for e in group:
        by_task[e['task_key']].append(e)
    diag = cfg.get('task_grad_diagnostics', True)
    prev = [torch.zeros_like(p) for p in params] if diag else None
    per, vecs, total = {}, {}, 0.0
    for k in sorted(by_task):
        d = per.setdefault(k, dict(rows=0, supervised_tokens=0, loss_sum=0.0, weighted=0.0, coef_sum=0.0))
        for e in by_task[k]:
            guard.check()
            nll, fields = masked_token_nll(model, e, device)
            li = row_loss(nll, fields, cfg['row_loss'], cfg['group_weights'])
            w = scale * coef[e['row_id']]
            (w * li).backward()
            fw['grad'] += 1
            d['rows'] += 1; d['supervised_tokens'] += int(nll.numel())
            d['loss_sum'] += float(li); d['weighted'] += float(w * li); d['coef_sum'] += w
            total += float(w * li)
        if diag:
            cur = [p.grad.detach().clone() if p.grad is not None else torch.zeros_like(p) for p in params]
            vecs[k] = torch.cat([(c - q).flatten().float() for c, q in zip(cur, prev)])
            d['grad_norm'] = float(vecs[k].norm())
            prev = cur
    cos = {f'{a}|{b}': round(float(torch.nn.functional.cosine_similarity(vecs[a], vecs[b], dim=0)), 4)
           for a, b in combinations(sorted(vecs), 2)} if diag else {}
    return total, dict(tasks=per, task_grad_cosine=cos)


def train_capability(model, epochs_steps, coef, cfg, *, guard, device='cpu', clock=None, max_steps, log_path=None,
                     peak=lambda: None, smoke_steps=T.SMOKE_STEPS):
    """epochs_steps: per epoch, a list of steps; each step a list of masked rows (role_tasks.encode_task output or
    from_reply). Same optimiser / warmup / guard / smoke contract as generator_train.train_generator."""
    import time as _time
    import torch
    from ..runtime import lora as LORA
    clock = clock or _time.monotonic
    torch.manual_seed(cfg['seed'])
    named = LORA.trainable(model)
    params = [p for _, p in named]
    if not params or any('.lora_' not in n for n, _ in named):
        raise ValueError('only adapter parameters may be trainable')
    opt = torch.optim.AdamW(params, lr=cfg['learning_rate'], betas=(.9, .999), eps=1e-8, weight_decay=cfg['weight_decay'])
    planned = sum(len(ep) for ep in epochs_steps)
    scale = len(epochs_steps[0]) if epochs_steps else 1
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
                total, parts = accumulate_cap_step(model, group, coef, cfg, scale=scale, params=params, guard=guard,
                                                   device=device, fw=fw)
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
                entry = dict(step=step, epoch=ep, rows=len(group), loss=total, parts=parts, grad_norm=gn, grad_finite=True,
                             lr=lr_used, adapter_update_l2=upd, applied=True, seconds=clock() - s0, elapsed=guard.elapsed(),
                             step_tokens=sum(len(e['input_ids']) for e in group))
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
    except T.TrainStop as exc:
        stop = exc.reason
    finally:
        if sink:
            sink.close()
    stop = stop or 'epochs_done'
    applied = [e for e in log if e.get('applied')]
    tasks = {}
    for e in applied:
        for k, v in e['parts']['tasks'].items():
            t = tasks.setdefault(k, dict(rows=0, supervised_tokens=0, loss_sum=0.0, weighted=0.0, coef_sum=0.0))
            for f in t:
                t[f] += v[f]
    for t in tasks.values():
        t['mean_row_loss'] = t['loss_sum'] / max(1, t['rows'])
    return dict(version=CAP_VERSION, method=cfg['method'], steps=step, planned_steps=planned, scale=scale, tasks=tasks,
                approved_steps=max_steps, complete=stop in ('epochs_done', 'max_steps') and step == max_steps == planned,
                stop=stop, seconds=round(guard.elapsed(), 3), forwards=dict(fw), smoke=smoke, log=log, cfg=dict(cfg),
                realised=dict(lr=[e['lr'] for e in applied], all_finite=all(e.get('grad_finite') for e in log),
                              zero_update_steps=sum(e['adapter_update_l2'] == 0. for e in applied)))


# ------------------------------------------------------------------ F10: plan-level edges as ordinary endpoints
def edge_targets(plan_edges, fit_rows, policy_rows):
    """plan_edges (A sidecar) -> per edge the two policy.judge targets carrying it: (row_id, P<n>, fits).
    Endpoints are X2_applicability fit rows; their (case_id, plan_id) locate the candidate in the compiled row."""
    fit = {r['fit_id']: r for r in fit_rows}
    by_case = {r['source']['case_id']: r for r in policy_rows}
    out = []
    for e in plan_edges:
        ends = []
        for side in ('before', 'after'):
            r = fit.get(e[side + '_fit_id'])
            if r is None:
                ends.append(None); continue
            aid = json.loads(r['messages'][-1]['content'])['query'].get('plan_id')
            row = by_case.get(r['origin'].get('case_id'))
            hit = [(pid, x) for pid, x in (row or {}).get('expect', {}).get('plans', {}).items() if x['aid'] == aid]
            ends.append(dict(row_id=row['row_id'], plan=hit[0][0], fits=hit[0][1]['fits']) if row and hit else None)
        out.append(dict(edge_id=e['edge_id'], kind='change' if e['before_y'] != e['after_y'] else 'keep',
                        effect=e.get('effect'), before=ends[0], after=ends[1], carried=all(ends)))
    return out


def edge_metrics(edges, predicted):
    """predicted: {(row_id, P<n>): fits}. Both-ends-correct per edge kind (a change is learned only if BOTH sides
    are right; one-sided accuracy is reported separately)."""
    res = defaultdict(lambda: dict(edges=0, both=0, before=0, after=0, missing=0))
    for e in edges:
        d = res[e['kind']]
        d['edges'] += 1
        if not e['carried']:
            d['missing'] += 1; continue
        b = predicted.get((e['before']['row_id'], e['before']['plan'])) == e['before']['fits']
        a = predicted.get((e['after']['row_id'], e['after']['plan'])) == e['after']['fits']
        d['before'] += b; d['after'] += a; d['both'] += a and b
    return {k: dict(v, both_rate=round(v['both'] / v['edges'], 3) if v['edges'] else None) for k, v in res.items()}
