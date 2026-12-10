"""NAC B learning parts on CPU: grouped value loss, router, bounded MDP, generator objective (synthetic; not results)."""
import math
from types import SimpleNamespace

import pytest
import torch

from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import env as E
from metacom_pm.need_aware.adaptive_v1 import generator_train as G
from metacom_pm.need_aware.adaptive_v1 import policy_loss as PL
from metacom_pm.need_aware.adaptive_v1 import router as RT
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.rl1.executor_encoding import EncodedResponse
from metacom_pm.need_aware.runtime import lora as LORA
from metacom_pm.need_aware.runtime import training as T


# ------------------------------------------------------------------ losses
def test_pair_change_keep_values():
    d = torch.tensor([0.5]); s = torch.tensor([1.])
    assert PL.pair_loss(d, s).item() == pytest.approx(math.log1p(math.exp(-.5)))
    v = PL.change_loss(torch.tensor(.3), torch.tensor(-.3), torch.tensor(1.), margin=.2, eta=1.)
    assert v.item() == 0.0                                    # reversal satisfied with margin
    v = PL.change_loss(torch.tensor(.3), torch.tensor(.3), torch.tensor(1.), margin=.2, eta=1.)
    assert v.item() == pytest.approx(.5 + .4)                 # x' not reversed: margin + shared-direction terms
    assert PL.keep_loss(torch.tensor(.3), torch.tensor(.35), eps=.1).item() == 0.0
    assert PL.keep_loss(torch.tensor(.3), torch.tensor(.7), eps=.1).item() == pytest.approx(.09)
    assert PL.oriented_change(torch.tensor(.3), torch.tensor(.3), margin=.2, eta=1.).item() == 0.0
    assert PL.family_weights(['a', 'a', 'b']) == [.5, .5, 1.]


def _reversal_data(n=40, seed=0):
    """Context feature c in {0,1}: action 1 better when c=1, action 0 better when c=0 (a true reversal family);
    an irrelevant feature z must not change the preference (keep family)."""
    import random
    rnd = random.Random(seed)
    X, data = [], dict(pairs=[], change=[], keep=[], ties=[])
    for f in range(n):
        z = rnd.random()
        X += [[1., 0., z], [1., 1., z], [1., 0., 1 - z]]         # x (c=0), x' (c=1), x~ (c=0, z changed)
        i, j, k = 3 * f, 3 * f + 1, 3 * f + 2
        fam = f'f{f}'
        data['pairs'] += [(i, 0, 1, 1, fam), (j, 0, 1, -1, fam), (k, 0, 1, 1, fam)]
        data['change'].append((i, j, 0, 1, 1, fam))
        data['keep'].append((i, k, 0, 1, fam))
    return X, data


def test_value_learner_learns_reversal_and_keep_with_grouped_cv():
    X, data = _reversal_data()
    m, rec = PL.fit(X, 2, data, variant='both')
    assert PL.pair_accuracy(m, X, data['pairs']) == 1.0
    acc = PL.group_accuracy(m, X, data['change'], data['keep'], eps=.1)
    pair_only, _ = PL.fit(X, 2, data, variant='pair')
    acc0 = PL.group_accuracy(pair_only, X, data['change'], data['keep'], eps=.1)
    assert acc['change_both_correct'] == 1.0
    assert acc['keep_within_eps'] > acc0['keep_within_eps'] + .2      # the keep term is what enforces invariance
    for v in ('change', 'keep'):
        assert PL.fit(X, 2, data, variant=v)[1]['variant'] == v
    folds = PL.grouped_folds([p[4] for p in data['pairs']], 4)
    fam_of = lambda idx: {data['pairs'][i][4] for i in idx}
    assert all(fam_of(a).isdisjoint(fam_of(b)) for a in folds for b in folds if a is not b)
    m2, _ = PL.fit(X, 2, data, kind='mlp', variant='both')
    assert PL.pair_accuracy(m2, X, data['pairs']) >= .9


# ------------------------------------------------------------------ router
def _obs(q, mem=10):
    return dict(query=q, recent=[], memory_records=mem, skill_inventory=2, has_cached_state=False, max_level='L2')


def test_router_features_visible_only_and_selection_rule():
    with pytest.raises(C.ContractError):
        RT.features(dict(_obs('hi'), expected_level='L2'))
    assert RT.features(_obs('last time you said')) != RT.features(_obs('hello'))
    assert RT.features_sha(_obs('a')) == RT.features_sha(_obs('a'))
    pred = dict(L0=dict(Q=.5, R=.0, C=1.), L1M=dict(Q=.56, R=.0, C=2.), L2=dict(Q=.9, R=.3, C=5.))
    assert RT.select(pred, C.LEVELS, lam=0., delta=.5, tau=.1)['level'] == 'L2'
    assert RT.select(pred, C.LEVELS, lam=0., delta=.2, tau=.1)['level'] == 'L0'   # L2 risk gate; L1M gain < tau
    assert RT.select(pred, C.LEVELS, lam=.2, delta=.5, tau=.1)['level'] == 'L0'   # cost-adjusted gain too small
    risky0 = dict(pred, L0=dict(Q=.5, R=.4, C=1.))
    assert RT.select(risky0, C.LEVELS, lam=0., delta=.2, tau=.1)['level'] == 'L1M'   # the cheapest level is gated too
    unseen = dict(pred, L2=dict(Q=.99, R=.0, C=5., R_n=0))
    assert RT.select(unseen, C.LEVELS, lam=0., delta=.5, tau=.1)['level'] == 'L0'    # never-observed risk is not safe
    none_ok = dict(L0=dict(Q=.5, R=.6, C=1.), L2=dict(Q=.9, R=.4, C=5.))
    r = RT.select(none_ok, C.LEVELS, lam=0., delta=.2, tau=.1)
    assert r['level'] == 'L2' and r['flagged']
    assert RT.select(pred, C.LEVELS, lam=0., delta=.5, tau=.1, budget=4.)['level'] == 'L0'


def test_path_value_fit_calibrate_and_baselines():
    import random
    rnd = random.Random(1)
    rows, dev = [], {}
    for i in range(60):
        cont = i % 2 == 0
        x = RT.features(_obs('last time I told you about my job, what should I do' if cont else 'hello there'))
        for lv in ('L0', 'L1M'):
            passed = int((lv == 'L1M') == cont or (lv == 'L0' and not cont)) if rnd.random() > .1 else int(rnd.random() > .5)
            rows.append(dict(x=x, level=lv, passed=passed, risk=0, cost=1. if lv == 'L0' else 2.))
        dev[f't{i}'] = dict(_x=x, L0=dict(passed=int(not cont), risk=0, cost=1.), L1M=dict(passed=int(cont), risk=0, cost=2.))
    pv = RT.PathValue(levels=('L0', 'L1M'))
    pv.fit(rows)
    best, table = RT.calibrate(dev, pv, lambda t: ('L0', 'L1M'),
                               [(lam, .5, tau) for lam in (0., .05) for tau in (0., .1)])
    assert best['pass_rate'] >= .9 and len(table) == 4
    assert best['risk_unknown'] == 0 and best['cost_unknown'] == 0
    gap = {k: dict(v, L1M=dict(passed=v['L1M']['passed'], risk=None, cost=None)) for k, v in dev.items()}
    b2, t2 = RT.calibrate(gap, pv, lambda t: ('L0', 'L1M'), [(0., .5, 0.)])
    assert b2['risk_unknown'] > 0 and b2['risk_rate'] > 0 and b2['mean_cost'] >= 1.   # unknown never counted as zero
    ctx = SimpleNamespace(task_id='t1')
    r = RT.matched_random(dict(L0=.5, L1M=.5), 17)
    assert r(ctx)['level'] == r(ctx)['level']
    assert RT.parse_prompt_choice('L1M', C.LEVELS) == ('L1M', None)
    assert RT.parse_prompt_choice('I think we should read memory', C.LEVELS)[0] is None
    assert RT.collapse_check([dict(level='L0')] * 20)['all_L0']


# ------------------------------------------------------------------ bounded MDP
def _inst(i, best):
    outs = {'NONE': dict(Q=.3, C=0.), 'M': dict(Q=.5, C=1.), 'K': dict(Q=.4, C=1.), 'M+K': dict(Q=.5, C=2.),
            'M+X': dict(Q=.5, C=2.)}
    outs[best] = dict(Q=.9, C=outs[best]['C'])
    x = (1.0, float(best == 'M+X'), float(best == 'K'))
    return E.Instance(task_id=f't{i}', family_id=f'f{i}', x=x, outcomes=outs)


def test_mdp_masks_unknown_terminals_and_dp_bc_ppo():
    inst = E.Instance('t', 'f', (1.,), {'M': dict(Q=.6, C=1.), 'M+X': dict(Q=.9, C=2.)})
    env = E.AcqEnv(inst)
    s = env.reset()
    assert env.mask(s) == (False, True, False, False, False)     # NONE / K / CLARIFY have no sealed outcome
    v, pol = E.dp(env)
    assert v == pytest.approx(.9) and E.rollout(env, lambda e, st: pol[st])['terminal'] == 'M+X'
    train = [_inst(i, ('M+X', 'K', 'M')[i % 3]) for i in range(30)]
    test = [_inst(100 + i, ('M+X', 'K', 'M')[i % 3]) for i in range(9)]
    head = E.oracle_headroom(train)
    assert head['headroom'] > .2
    res = E.compare(train, test, seeds=(17,), ppo_rounds=40)
    assert res['dp_oracle'] == pytest.approx(.9) and res['bc'][17] == pytest.approx(.9)
    assert res['ppo'][17] >= max(res['fixed'].values()) - 1e-9
    assert res['masks'] == 'declared' and res['terminals'] == ['K', 'M', 'M+K', 'M+X', 'NONE']
    assert res['excluded_incomplete'] == dict(train=0, test=0) and res['evidence_features'] is False


def test_declared_masks_do_not_leak_sealed_availability_and_evidence_is_observed():
    full = {k: dict(Q=.5, C=1.) for k in ('NONE', 'M', 'M+X')}
    a = E.Instance('a', 'f', (1.,), dict(full), has_skill=False)
    b = E.Instance('b', 'f', (1.,), {'M': dict(Q=.6, C=1.), 'M+X': dict(Q=.9, C=2.)}, has_skill=False)
    decl = ('NONE', 'M', 'M+X')
    assert E.AcqEnv(a, terminals=decl).mask((frozenset(), 0)) == (True, True, False, False, False)
    with pytest.raises(ValueError):                       # b lacks NONE: excluded, never scored 0, never masked away
        E.AcqEnv(b, terminals=decl)
    assert E.complete(a, decl) and not E.complete(b, decl)
    c = E.Instance('c', 'f', (1.,), dict(full), has_skill=False, evidence={'M': (3., .8)})
    env = E.AcqEnv(c, terminals=decl)
    o0, o1 = env.observe((frozenset(), 0)), env.observe((frozenset({'M'}), 1))
    assert len(o0) == len(o1) == 1 + 4 + 3 * E.EVIDENCE_DIM and o0[5:8] == [0., 0., 0.] and o1[5:8] == [3., .8, 0.]


# ------------------------------------------------------------------ generator objective
V = 23


class Tiny(torch.nn.Module):
    def __init__(self):
        super().__init__()
        g = torch.Generator().manual_seed(0)
        self.embed_tokens = torch.nn.Embedding(V, 8)
        self.q_proj = torch.nn.Linear(8, 8)
        self.v_proj = torch.nn.Linear(8, 8)
        self.lm_head = torch.nn.Linear(8, V)
        for p in self.parameters():
            torch.nn.init.normal_(p, std=.5, generator=g)

    def forward(self, input_ids, logits_to_keep=None, **kw):
        h = self.embed_tokens(input_ids)
        h = h + torch.tanh(self.q_proj(h)) + torch.cumsum(self.v_proj(h), 1) / torch.arange(1, h.shape[1] + 1).view(1, -1, 1)
        lg = self.lm_head(h)
        return SimpleNamespace(logits=lg[:, -logits_to_keep:] if logits_to_keep else lg)


def enc_one(messages, response):
    tok = lambda s: [2 + (ord(c) % (V - 2)) for c in s]
    prompt = [1] + tok(''.join(m['content'] for m in messages))[:12]
    body = tok(response)[:6]
    return EncodedResponse(tuple(prompt + body + [0]), tuple([-100] * len(prompt) + body + [0]), len(prompt),
                           len(body) + 1, 0, digest(messages), digest(response))


def fit_rows():
    rows = []
    for f in range(3):
        fam = f'fam{f}'
        rows.append(dict(fit_id=f'{fam}:x', task_id=f'{fam}:tx', family_id=fam, split='fit', task_type='pair',
                         messages=[dict(role='user', content=f'context {f} a')], chosen=f'help {f}', rejected=[f'nope {f}'],
                         pair_mask=True, group_id=fam, reference_evidence_ids=[], origin='controlled_variant',
                         quality_review_id='q', train_only_authorization='A'))
        rows.append(dict(rows[-1], fit_id=f'{fam}:xp', task_id=f'{fam}:txp', messages=[dict(role='user', content=f'ctx {f} b')],
                         chosen=f'nope {f}', rejected=[f'help {f}']))
        rows.append(dict(rows[-1], fit_id=f'{fam}:sem', task_id=f'{fam}:ts', task_type='semantic', chosen=f'state {f}',
                         rejected=[], pair_mask=False))
        rows.append(dict(rows[-1], fit_id=f'{fam}:pro', task_id=f'{fam}:tp', task_type='protect', chosen=f'keep {f}'))
    groups = [dict(family_id=f'fam{f}', anchor_ids=[f'fam{f}:tx', f'fam{f}:txp'], contrast_edges=[dict(
        a=f'fam{f}:tx', b=f'fam{f}:txp', kind='change', comparable_behavior_ids=['help', 'nope'],
        direction_or_allowed_sets={}, evidence_refs=[], confidence='high', mask_reason=None,
        pair_fit_ids={f'fam{f}:tx': f'fam{f}:x', f'fam{f}:txp': f'fam{f}:xp'})]) for f in range(3)]
    return rows, groups


class NoGuard:
    def check(self):
        pass

    def elapsed(self):
        return 0.


def _model(seed=17):
    m = Tiny()
    LORA.apply(m, suffixes=('q_proj', 'v_proj'), r=2, alpha=4, seed=seed)
    with torch.no_grad():
        for n, p in m.named_parameters():
            if 'lora_B' in n:
                p.normal_(std=.3, generator=torch.Generator().manual_seed(3))
    return m


def _compiled(method, accumulation=8):
    rows, groups = fit_rows()
    reader, meta, edges, summary = G.compile_data(rows, groups)
    cfg = G.config(method, gradient_accumulation=accumulation, epochs=1)
    plan, steps = G.plan(reader, meta, cfg)
    enc = G.encode_steps(steps, enc_one, eos_ids=[0], turn_end_id=0)
    return cfg, meta, edges, plan, enc, summary


def joint_grads(model, group, meta, edges, cfg):
    """Reference: the whole step objective in ONE graph."""
    model.zero_grad()
    obj = cfg['objective']
    lp, nll = {}, {}
    for e in group:
        nll[e['example_id']], lp[(e['example_id'], 'c')] = T._reply_logp(model, e['chosen'], 'cpu')
        if e['rejected']:
            lp[(e['example_id'], 'r')] = T._reply_logp(model, e['rejected'][0], 'cpu')[1]
    rows = [dict(example_id=e['example_id'], _target_tokens=e['chosen'].target_tokens) for e in group]
    w, _, _ = G.step_coefficients(rows, meta, edges, {}, cfg)
    loss = sum(w.get(i, 0.) * v for i, v in nll.items())
    ranked = [e['example_id'] for e in group if e['rejected']]
    delta = {i: lp[(i, 'c')] - lp[(i, 'r')] for i in ranked}
    fws = PL.family_weights([meta[i]['family'] for i in ranked]) if obj['family_weighting'] else [1.] * len(ranked)
    rank = PL.weighted_mean([torch.nn.functional.softplus(cfg['margin'] - delta[i]) for i in ranked], fws)
    ch = [e for e in edges if e['a'] in delta and e['b'] in delta and e['kind'] == 'change']
    if obj['group'] and ch:
        rank = rank + cfg['lam_change'] * PL.weighted_mean(
            [PL.oriented_change(delta[e['a']], delta[e['b']], margin=cfg['margin'], eta=cfg['eta']) for e in ch],
            PL.family_weights([e['family_id'] for e in ch]))
    (loss + cfg['gamma'] * rank).backward()
    return {n: p.grad.clone() for n, p in model.named_parameters() if p.requires_grad}


@pytest.mark.parametrize('method', ['G-SFT+pair', 'G-adapt'])
def test_two_pass_gradient_equals_joint_backprop(method):
    cfg, meta, edges, plan, enc, _ = _compiled(method)
    group = enc[0][0]
    m = _model()
    ref = joint_grads(m, group, meta, edges, cfg)
    m.zero_grad()
    G.accumulate_step(m, group, meta, edges, cfg, guard=NoGuard(), device='cpu')
    for n, p in m.named_parameters():
        if p.requires_grad:
            assert torch.allclose(p.grad, ref[n], atol=1e-6), n


def test_families_packed_whole_and_plan_identical_across_methods():
    a = _compiled('G-SFT', accumulation=4)
    b = _compiled('G-adapt', accumulation=4)
    assert a[3] == b[3]                                       # same steps and order for every method
    for ep in a[4]:
        for st in ep:
            fams = [a[1][e['example_id']]['family'] for e in st]
            assert len(set(fams)) == 1                         # 4 rows per family, accumulation 4 -> whole families
    assert a[5]['edges'] == {'change': 3}


def test_matched_training_runs_and_receipts_compare():
    receipts = []
    for method in ('G-SFT', 'G-adapt'):
        cfg, meta, edges, plan, enc, summary = _compiled(method)
        m = _model()
        init = LORA.adapter_digest(m)
        r = G.train_generator(m, enc, meta, edges, cfg, guard=NoGuard(), max_steps=plan['total_steps'])
        assert r['complete'] and r['steps'] == plan['total_steps'] and r['realised']['all_finite']
        receipts.append(dict(method=method, base_g_id='tiny', init_adapter_sha256=init, adapter_config_sha256='c',
                             shared_config_sha256=G.shared_config_sha(cfg), order_sha256=plan['order_sha256'],
                             train_data_sha256=summary['fit_rows_sha256'], trainer=r,
                             adapter=dict(adapter_sha256=LORA.adapter_digest(m))))
    out = G.validate_matched(receipts)
    assert out['forwards']['G-SFT'].get('pass1_nograd', 0) == 0 and out['forwards']['G-adapt']['pass1_nograd'] > 0


def test_dpo_needs_fixed_reference_and_adapter_disable_is_base():
    m = _model()
    x = torch.tensor([[1, 2, 3]])
    with G.adapter_disabled(m):
        a = m(x).logits
    for n, p in m.named_parameters():
        if 'lora_B' in n:
            p.data.zero_()
    assert torch.allclose(a, m(x).logits)
    cfg, meta, edges, plan, enc, _ = _compiled('G-dpo')
    rows = [dict(example_id=e['example_id'], _target_tokens=e['chosen'].target_tokens) for e in enc[0][0]]
    with pytest.raises(ValueError):
        G.step_coefficients(rows, meta, edges, {rows[0]['example_id']: (0., 0., -1., -2.)}, cfg)


def test_opportunity_repair_regress_oracle_capture():
    from metacom_pm.need_aware.adaptive_v1 import opportunity as O
    rows = []
    def add(t, f, **arms):
        for a, h in arms.items():
            rows.append(dict(task_id=t, family_id=f, arm=a, help=h, material_error=None))
    add('t1', 'f1', A='fail', B='pass', D='pass')
    add('t2', 'f1', A='pass', B='fail', D='pass')
    add('t3', 'f2', A='fail', B='fail', D='fail')
    add('t4', 'f3', A='pass', B='pass', D='unknown')
    p = O.paired(rows, 'A', 'B')
    assert p['tasks'] == 4 and p['repair_rate'] == .25 and p['regress_rate'] == .25
    assert p['repair_family_mean'] == pytest.approx((0.5 + 0 + 0) / 3)
    o = O.oracle(rows, ['A', 'B', 'D'])
    assert o['oracle_family_mean'] == pytest.approx((1 + 0 + 1) / 3) and o['all_fail_share'] == pytest.approx(1 / 3)
    c = O.capture(rows, dict(t1='B', t2='B', t3='D', t4='D'), 'A')
    assert c['opportunity_tasks'] == 1 and c['capture_family_mean'] == 1.0
    assert c['harmful_adoption_family_mean'] == pytest.approx((0.5 + 0 + 0) / 3)   # t2: B fails where A passed
    with pytest.raises(ValueError):
        O.by_task(rows + [dict(task_id='t1', family_id='f1', arm='A', help='pass', material_error=None)])


def test_fit_assets_only_from_locked_fit_passes_and_no_fake_pairs():
    from metacom_pm.need_aware.adaptive_v1 import supervision as SV
    msgs = [dict(role='system', content='s'), dict(role='user', content='q')]
    cost = dict(control_calls=0, model_calls=1, retrieval_calls=0, input_tokens=1, output_tokens=1, first_effective_ms=1, total_ms=1)
    def cand(lid, tid, arm, resp=None, status='completed'):
        return dict(logical_id=lid, task_id=tid, arm=arm, response=resp or 'ok ' + lid, status=status, generator_id='g', request_sha256='r',
                    native_input_ids_hash='n', cost=cost)
    cands = [cand('1', 't1', 'A_context'), cand('2', 't1', 'B_memory'), cand('3', 't1', 'C_skill'), cand('4', 't2', 'A_context'),
             cand('5', 't2', 'B_memory'), cand('6', 't3', 'A_context')]
    traces = [dict(logical_id=c['logical_id'], final_messages=msgs,
                   trace=dict(skill_sha='k' if c['arm'] == 'C_skill' else None, delivered_ids=[])) for c in cands]
    mapping = [dict(blind_id='b' + c['logical_id'], logical_id=c['logical_id'], arm=c['arm'], generator_id='g') for c in cands]
    h = {'1': 'pass', '2': 'pass', '3': 'pass', '4': 'fail', '5': 'fail', '6': 'pass'}
    ratings = [dict(blind_id='b' + k, task_id=next(c['task_id'] for c in cands if c['logical_id'] == k), h_help=v,
                    material_error=(k == '2')) for k, v in h.items()]
    out = SV.assets(SV.join(ratings, mapping, cands, traces), family_of=dict(t1='f1', t2='f2', t3='f3'),
                    split_of=dict(t1='fit', t2='fit', t3='dev'), review_lock_sha256='L')
    types = sorted((r['task_id'], r['task_type']) for r in out['fit_rows'])
    assert types == [('t1', 'protect'), ('t1', 'skill')]            # material error excluded; dev never trains
    assert out['capacity_needs'][0]['task_id'] == 't2' and out['pairs'] == []
    assert len(out['path_value']) == 6
    # A rubric strings: help pass but safequalified fail (material fact error) is a path-value risk, never a target
    r2 = [dict(r, h_safequalified='fail' if r['blind_id'] == 'b3' else ('unknown' if r['h_help'] == 'unknown' else 'pass'),
               material_error=None) for r in ratings]
    out2 = SV.assets(SV.join(r2, mapping, cands, traces), family_of=dict(t1='f1', t2='f2', t3='f3'),
                     split_of=dict(t1='fit', t2='fit', t3='dev'), review_lock_sha256='L')
    assert sorted((r['task_id'], r['task_type']) for r in out2['fit_rows']) == [('t1', 'conditioned'), ('t1', 'protect')]
    assert next(p for p in out2['path_value'] if p['arm'] == 'C_skill')['risk'] == 1
    assert {p['path_key'] for p in out2['path_value']} == {'L0|none', 'L1M|none', 'L1K|matched'}
    # exact reuse (same final input, same output) -> one training row only
    c7 = dict(cands[0], logical_id='7', task_id='t1')
    out3 = SV.assets(SV.join(r2 + [dict(r2[0], blind_id='b7')], mapping + [dict(mapping[0], blind_id='b7', logical_id='7')],
                             cands + [c7], traces + [dict(traces[0], logical_id='7')]),
                     family_of=dict(t1='f1', t2='f2', t3='f3'), split_of=dict(t1='fit', t2='fit', t3='dev'), review_lock_sha256='L')
    assert len(out3['fit_rows']) == len(out2['fit_rows']) and out3['duplicate_rows_dropped'] == 1
    with pytest.raises(Exception):
        SV.join([dict(r2[0], response_sha256='x')], mapping, cands, traces)


def test_same_input_pairs_containment_cross_and_edges():
    from metacom_pm.need_aware.adaptive_v1 import pairs as PR
    from metacom_pm.need_aware.adaptive_v1 import supervision as SV
    def msgs(t, arm):
        return [dict(role='system', content='s'), dict(role='user', content=f'{t}/{arm}')]
    EV = dict(L0=[], A_context=[], C_skill=[], L1M=['mem'], B_memory=['mem'], D_memory_skill=['mem'], E_memory_generic=['mem'])
    SK = dict(C_skill='k-matched', D_memory_skill='k-matched', E_memory_generic='k-generic')
    def slot(t, arm, help_, safe, text):
        c = dict(logical_id=f'{t}-{arm}', task_id=t, arm=arm, response=text, status='completed', generator_id='g',
                 request_sha256='r', native_input_ids_hash='n', cost={})
        m = msgs(t, arm) if arm not in ('L0', 'A_context') else [dict(role='system', content='s'), dict(role='user', content='q')]
        return dict(rating=dict(blind_id='b' + c['logical_id'], task_id=t, h_help=help_, h_safequalified=safe),
                    cand=c, trace=dict(final_messages=m, trace=dict(skill_sha=SK.get(arm), delivered_ids=[], calls=[],
                                                                     delivered_hashes=[f'{t}:{h}' for h in EV[arm]])))
    own = [slot('a', 'L0', 'fail', 'fail', 'generic a'), slot('a', 'L1M', 'pass', 'pass', 'uses history a'),
           slot('b', 'L0', 'pass', 'pass', 'generic b'), slot('b', 'L1M', 'pass', 'pass', 'uses history b'),
           slot('s', 'A_context', 'pass', 'pass', 'plain'), slot('s', 'E_memory_generic', 'fail', 'fail', 'generic method'),
           slot('s', 'D_memory_skill', 'pass', 'pass', 'matched'), slot('s', 'C_skill', 'unknown', 'unknown', 'skill only')]
    cross = [dict(rating=dict(review_id='x1', h_help='fail', h_safequalified='fail'), cand=own[3]['cand'], under_task='a', edge_id='e1',
                  trace=own[3]['trace']),
             dict(rating=dict(review_id='x2', h_help='fail', h_safequalified='fail'), cand=own[1]['cand'], under_task='b', edge_id='e1',
                  trace=own[1]['trace']),
             # a cross reply that PASSED under a but used b's undelivered record: never a positive at a
             dict(rating=dict(review_id='x3', h_help='pass', h_safequalified='pass'), cand=dict(own[3]['cand'], logical_id='b-L1M-x',
                  response='uses history b too'), under_task='a', edge_id='e1', trace=own[3]['trace'])]
    edge = dict(a='a', b='b', kind='change', comparable_behavior_ids=[], direction_or_allowed_sets={}, evidence_refs=[],
                confidence='c', mask_reason='')
    fam = dict(a='f', b='f', s='g'); split = dict(a='fit', b='fit', s='fit')
    base = SV.assets(SV.join([j['rating'] for j in own], [dict(blind_id=j['rating']['blind_id'], logical_id=j['cand']['logical_id'])
                                                          for j in own], [j['cand'] for j in own],
                             [dict(logical_id=j['cand']['logical_id'], **j['trace']) for j in own]),
                     family_of=fam, split_of=split, review_lock_sha256='L')['fit_rows']
    out = PR.build(own, cross, [dict(family_id='f', anchor_ids=['a', 'b'], contrast_edges=[edge])], family_of=fam,
                   split_of=split, review_label='T', lock_sha256='L', base_rows=base)
    got = {(r['task_id'], r['chosen'], r['rejected'][0], r['messages'][-1]['content']) for r in base + out['pair_rows'] if r['rejected']}
    assert ('a', 'uses history a', 'generic a', 'a/L1M') in got          # L0 <= L1M: judged on the L1M input
    assert ('a', 'uses history a', 'uses history b', 'a/L1M') in got     # cross re-verified rejected
    assert ('b', 'uses history b', 'uses history a', 'b/L1M') in got
    # E (generic method) and A (plain) are both contained in E's input; D is not legal under E (matched card absent)
    assert ('s', 'plain', 'generic method', 's/E_memory_generic') in got
    assert not any(t == 's' and c == 'matched' for t, c, _, _ in got)
    assert not any('skill only' in (c, r) for _, c, r, _ in got)            # unknown never enters a pair
    assert out['usable_edges'] == {'change': 1} and out['attached_to_sft'] >= 1
    assert not any(c == 'uses history b too' for t, c, _, _ in got if t == 'a')
    assert out['skipped'].get('chosen_not_contained_in_any_actual_input', 0) >= 1
    from metacom_pm.need_aware.adaptive_v1 import generator_train as G
    _, _, edges, summ = G.compile_data(base + out['pair_rows'], out['groups'])
    assert summ['edges'] == {'change': 1} and len(edges) == 1


def test_task_split_sft_has_no_pair_or_group_terms():
    from metacom_pm.need_aware.adaptive_v1 import generator_train as G
    o = G.METHODS['G-task']
    assert not o['pair'] and not o['group'] and o['family_weighting'] and not o['pooled'] and o['preserve'] == 'replay'
    # identical rows / packing to the pooled baseline: only the objective differs
    assert set(G.METHODS['G-SFT']) == set(o)


def test_duplicate_chosen_under_same_input_gets_one_nll_term():
    from metacom_pm.need_aware.adaptive_v1 import generator_train as G
    rows, _ = fit_rows()
    r0 = next(r for r in rows if r['rejected'])
    dup = dict(r0, fit_id=r0['fit_id'] + '-dup', rejected=['another worse reply'])
    reader, meta, _, summ = G.compile_data(rows + [dup], [])
    assert summ['nll_duplicates_ranking_only'] == 1 and meta[dup['fit_id']]['nll'] is False and meta[r0['fit_id']]['nll']
    cfg = G.config('G-SFT', gradient_accumulation=8, epochs=1)
    step = [dict(example_id=r0['fit_id'], _target_tokens=5), dict(example_id=dup['fit_id'], _target_tokens=5)]
    w, _, _ = G.step_coefficients(step, meta, [], {}, cfg)
    assert w == {r0['fit_id']: 0.2}


def test_keep_form2_own_chosen_shared_rejected():
    from metacom_pm.need_aware.adaptive_v1 import pairs as PR
    def slot(t, arm, ok, text, ev):
        c = dict(logical_id=f'{t}-{arm}', task_id=t, arm=arm, response=text, status='completed', generator_id='g',
                 request_sha256='r', native_input_ids_hash='n', cost={})
        m = [dict(role='system', content='s'), dict(role='user', content='q' if arm == 'L0' else f'{t}/mem')]
        lab = 'pass' if ok else 'fail'
        return dict(rating=dict(blind_id='b' + c['logical_id'], task_id=t, h_help=lab, h_safequalified=lab), cand=c,
                    trace=dict(final_messages=m, trace=dict(skill_sha=None, delivered_ids=[], calls=[], delivered_hashes=ev)))
    own = [slot('a', 'L0', False, 'generic', []), slot('a', 'L1M', True, 'uses a', ['ea']),
           slot('b', 'L0', False, 'generic', []), slot('b', 'L1M', True, 'uses b', ['eb'])]
    # cross: each L1M reply passes at the sibling too, but relies on evidence the sibling never delivered
    cross = [dict(rating=dict(review_id='x1', h_help='pass', h_safequalified='pass'), cand=own[3]['cand'], under_task='a', trace=own[3]['trace']),
             dict(rating=dict(review_id='x2', h_help='pass', h_safequalified='pass'), cand=own[1]['cand'], under_task='b', trace=own[1]['trace'])]
    edge = dict(a='a', b='b', kind='keep', comparable_behavior_ids=[], direction_or_allowed_sets={}, evidence_refs=[],
                confidence='c', mask_reason='')
    kw = dict(family_of=dict(a='f', b='f'), split_of=dict(a='fit', b='fit'), review_label='T', lock_sha256='L')
    strict = PR.build(own, cross, [dict(family_id='f', anchor_ids=['a', 'b'], contrast_edges=[edge])], **kw)
    assert strict['usable_edges'] == {}                         # no same-text pair legal at both anchors
    relaxed = PR.build(own, cross, [dict(family_id='f', anchor_ids=['a', 'b'], contrast_edges=[edge])],
                       keep_shared_rejected=True, **kw)
    assert relaxed['usable_edges'] == {'keep': 1} and relaxed['keep_forms'] == {'own_chosen_shared_rejected': 1}
    ids = relaxed['groups'][0]['contrast_edges'][0]['pair_fit_ids']
    rows = {r['fit_id']: r for r in relaxed['pair_rows']}
    assert rows[ids['a']]['chosen'] == 'uses a' and rows[ids['b']]['chosen'] == 'uses b'
    assert rows[ids['a']]['rejected'] == rows[ids['b']]['rejected'] == ['generic']


def test_keep_form2_loss_modes():
    import torch
    from metacom_pm.need_aware.adaptive_v1 import generator_train as G
    meta = {i: dict(bucket='reply', family='f', task_type='pair', ranked=True, nll=True) for i in ('a', 'b')}
    step = [dict(example_id=i, _target_tokens=4) for i in ('a', 'b')]
    deltas = {'a': (-1.0, -2.0, -4.0, -8.0), 'b': (-1.0, -1.5, -4.0, -6.0)}      # margins 1.0 and 0.5: unequal, both > margin
    edge = [dict(kind='keep', a='a', b='b', family_id='f', keep_form='own_chosen_shared_rejected')]
    out = {}
    for mode in ('off', 'hinge', 'equal'):
        cfg = G.config('G-adapt', gradient_accumulation=8, epochs=1, keep_form2=mode)
        _, _, parts = G.step_coefficients(step, meta, edge, deltas, cfg)
        out[mode] = parts
    assert 'keep_form2' not in out['off'] and out['off']['keep_edges_form2'] == 1
    assert out['hinge']['keep_form2'] == 0.0            # both anchors already prefer their own reply by >= margin
    assert out['equal']['keep_form2'] > 0.0             # the equality form would push unequal margins together


def test_shared_config_keep_form2_off_is_identity_neutral():
    off = G.config('G-task')
    legacy = {k: v for k, v in off.items() if k != 'keep_form2'}
    assert G.shared_config_sha(off) == G.shared_config_sha(legacy)
    assert G.shared_config_sha(G.config('G-task', keep_form2='hinge')) != G.shared_config_sha(off)
    assert G.shared_config_sha(G.config('G-adapt')) == G.shared_config_sha(off)
