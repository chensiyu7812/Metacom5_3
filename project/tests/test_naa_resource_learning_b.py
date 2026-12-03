"""Resource learning (PR #55) B layer on CPU: source bundles reuse WP3/W4 byte-for-byte, method arms never see
Direct/explicit material, S0/S1/S2 share one candidate list, selector and reader objectives are compute-matched.
Plumbing only: no test here says anything about method quality."""
import hashlib

import pytest

torch = pytest.importorskip('torch')
transformers = pytest.importorskip('transformers')

from metacom_pm.need_aware.agent import arms_wp3 as W3
from metacom_pm.need_aware.agent import behavior as B
from metacom_pm.need_aware.agent import evidence as EV
from metacom_pm.need_aware.agent import resource_learning as RL
from metacom_pm.need_aware.agent.retrieval import OwnerIndex, RetrievalSpec, query_text
from metacom_pm.need_aware.data import short_protocol as SP
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.memory.writer import MemoryWriter, write_for_task
from metacom_pm.need_aware.runtime import lora as LORA
from metacom_pm.need_aware.runtime import models as M
from metacom_pm.need_aware.runtime import selector_training as S
from metacom_pm.need_aware.runtime import training as T

from test_need_aware_agent import runtime
from test_need_aware_wp4_backend import ChatTok, FakeNative, tiny_model


def count(text):
    return len(text.split())


@pytest.fixture
def setup(tmp_path):
    task, resolver = runtime(tmp_path)
    return task, write_for_task(resolver, MemoryWriter(), task)


def test_s0_keeps_stored_order_when_rounded_scores_tie(setup):
    task, store = setup
    rec = supply(task, store)
    for c in rec['candidates']:
        c['rerank_score'] = 0.5                                   # every stored score ties after rounding
    rec['candidates'] = rec['candidates'][::-1]                   # stored (unrounded) order: later windows first
    for rule in RL.PACK_RULES:
        b = RL.provide('method', 'A', task, store, count_tokens=count, supply_record=rec, pack_rule=rule)
        assert b.packed.priority_ids == tuple(c['window_id'] for c in rec['candidates'])[:EV.RERANK_KEEP]


def supply(task, store, scores=None):
    orders = sorted(u.order for u in store.units)
    cands = []
    for i, lo in enumerate(orders):
        hi = min(lo + 1, orders[-1])
        cands.append(dict(window_id=f'w{lo}', lo=lo, hi=hi, dense_rank=i,
                          rerank_score=(scores or {}).get(lo, round(1 / (1 + i), 6))))
    return dict(task_id=task.task_id, store_id=store.store_id, window_spec='spec', candidates=cands)


# ------------------------------------------------------------------ bundles and rendering
def test_e0_and_method_a_reuse_wp3_bytes_and_one_candidate_list(setup):
    task, store = setup
    rec = supply(task, store)
    e0 = RL.provide('diag', 'E0', task, store, count_tokens=count, supply_record=rec, pack_rule='wp3_estimator')
    a = RL.provide('method', 'A', task, store, count_tokens=count, supply_record=rec, pack_rule='wp3_estimator')
    ranked = [EV.Window(c['window_id'], c['lo'], c['hi'], '') for c in rec['candidates']][:EV.RERANK_KEEP]   # stored order
    w3, _ = W3.select('E0', task, store, e0_ranked=ranked, count_tokens=count)
    assert e0.packed == a.packed == w3 and e0.candidate_digest == a.candidate_digest
    assert RL.render(task, store, a, RL.MCQ) == W3.build('E0', task, store, w3)[0]
    assert a.arm_id == 'method:A' and e0.arm_id == 'diag:E0' and a.identity() != e0.identity()


def test_n_o_and_natural_protocol_are_the_frozen_layouts(setup):
    task, store = setup
    n = RL.provide('diag', 'N', task, store, count_tokens=count)
    o = RL.provide('diag', 'O', task, store, count_tokens=count)
    assert RL.render(task, store, n, RL.MCQ) == B.mcq_messages('NoMem', task, store, None)[0]
    assert RL.render(task, store, o, RL.MCQ) == B.mcq_messages('OptOnly', task, store, None)[0]
    e0 = RL.provide('method', 'A', task, store, count_tokens=count, supply_record=supply(task, store))
    mcq, nat = RL.render(task, store, e0, RL.MCQ), RL.render(task, store, e0, RL.NATURAL)
    assert mcq[:-1] == nat[:-1]
    assert mcq[-1]['content'] == nat[-1]['content'] + '\n\n' + SP.instruction(task.options)   # only the instruction differs
    assert 'Final Answer' not in nat[-1]['content']
    with pytest.raises(ValueError):
        RL.render(task, store, o, RL.NATURAL)


def test_method_arms_refuse_direct_and_explicit_and_namespaces_do_not_mix(setup):
    task, store = setup
    direct = [u.unit_id for u in store.units if u.order == 3]
    with pytest.raises(ValueError, match='never receive'):
        RL.provide('method', 'C', task, store, count_tokens=count, supply_record=supply(task, store), direct_ids=direct)
    c = RL.provide('diag', 'C', task, store, count_tokens=count, direct_ids=direct, pack_rule='wp3_estimator')
    cn = RL.provide('diag', 'Cn', task, store, count_tokens=count, direct_ids=direct)
    assert c.packed == W3.select('C', task, store, direct_ids=direct, count_tokens=count)[0]
    assert set(direct) <= set(cn.delivered_ids()) and not RL.deployable(c) and not RL.deployable(cn)
    with pytest.raises(RL.NotEvaluable):
        RL.provide('method', 'C', task, store, count_tokens=count, supply_record=supply(task, store))   # S2 scores missing
    with pytest.raises(ValueError):
        RL.arm_id('method', 'Cn')


def test_explicit_material_is_legal_same_store_and_bounded(setup):
    task, store = setup
    ids = [u.unit_id for u in sorted(store.units, key=lambda u: -u.order)][:3]
    m = dict(material_id='m1', task_id=task.task_id, source_ids=ids)
    b = RL.provide('diag', 'X:neutral', task, store, count_tokens=count, explicit=m)
    assert [u.order for u in b.packed.units] == sorted(u.order for u in b.packed.units)      # chronological default
    g = RL.provide('diag', 'X:neutral', task, store, count_tokens=count, explicit=dict(m, order='given'))
    assert g.delivered_ids() == ids
    with pytest.raises(ValueError, match='outside the legal store'):
        RL.provide('diag', 'X:t', task, store, count_tokens=count, explicit=dict(m, source_ids=ids + ['other:m1']))
    with pytest.raises(RL.NotEvaluable):
        RL.explicit_pack(m, task, store, count, budget=3)
    pos = RL.reference_positions(g, [ids[-1]])
    assert pos['indices'] == [2] and pos['relative'] == [1.0]


def test_selector_scores_must_cover_the_same_candidates(setup):
    task, store = setup
    rec = supply(task, store)
    good = dict(task_id=task.task_id, selector_id='S2', adapter_sha256='a' * 64, candidate_digest=RL.candidate_digest(rec),
                scores=[(c['window_id'], 1 - c['rerank_score']) for c in rec['candidates']])
    d = RL.provide('method', 'D', task, store, count_tokens=count, supply_record=rec, score_record=good)
    assert d.selector_id.startswith('S2:') and d.candidate_digest == RL.candidate_digest(rec)
    other = dict(rec, candidates=rec['candidates'][:-1])
    with pytest.raises(ValueError, match='different candidate list'):
        RL.selector_scores(other, 'S2', good)
    with pytest.raises(ValueError, match='another selector'):
        RL.selector_scores(rec, 'S1', good)
    assert query_text(task) == task.user_query                      # options never reach any selector


# ------------------------------------------------------------------ selector S1 / S2
class RerankTok:
    """Word tokenizer with the HF surface used by RerankScorer (yes=5, no=6)."""
    def __init__(self):
        self.special = {'yes': 5, 'no': 6}

    def convert_tokens_to_ids(self, t):
        return self.special[t]

    def _w(self, text):
        return [10 + int(hashlib.sha256(w.encode()).hexdigest(), 16) % 54 for w in text.split()]

    def encode(self, text, add_special_tokens=False):
        return self._w(text)

    def __call__(self, text, padding=False, truncation=None, return_attention_mask=False, max_length=None):
        ids = self._w(text)
        return {'input_ids': ids[:max_length] if max_length else ids}


def fit_rows():
    base = dict(split='fit', provenance=dict(source='unit-test'), owner_id='pm2:9')
    return [dict(base, example_id='a', group_id='g', task_id='t-a', positive_unit_ids=['u1'], negative_unit_ids=['u5'],
                 flip=dict(partner_example_id='b', own_unit_ids=['u1'], other_unit_ids=['u5'])),
            dict(base, example_id='b', group_id='g', task_id='t-b', positive_unit_ids=['u5'], negative_unit_ids=['u1'],
                 flip=dict(partner_example_id='a', own_unit_ids=['u5'], other_unit_ids=['u1'])),
            dict(base, example_id='c', group_id='h', task_id='t-c', positive_unit_ids=['u2'], negative_unit_ids=['u7'])]


def cand(task_id):
    ws = [dict(window_id=f'w{i}', lo=i, hi=i, dense_rank=i, rerank_score=.5) for i in range(1, 9)]
    return dict(task_id=task_id, store_id='s', window_spec='x', candidates=ws)


def test_selector_contract_items_and_steps_keep_flip_groups():
    rows = fit_rows()
    summary, flips = S.validate_fit(rows)
    assert summary['flip_groups'] == 1 and flips == [('a', 'b')]
    with pytest.raises(S.ContractError):
        S.validate_fit(rows, forbidden_owners={'pm2:9'})
    with pytest.raises(S.ContractError):
        S.validate_fit([dict(rows[2], split='tune')])
    order = {f'u{i}': i for i in range(1, 9)}
    items, rec = S.build_items(rows, flips, cand, lambda t: order)
    assert rec['flip_groups_used'] == 1 and rec['windows_unlabelled'] > 0
    flip = [i for i in items if i['flip']]
    assert {(i['pos'], i['neg']) for i in flip} == {('w1', 'w5'), ('w5', 'w1')}
    plain = [i for i in items if not i['flip']]
    assert plain and all((i['pos'], i['neg']) == ('w2', 'w7') for i in plain)       # unlabelled never negative
    st = S.steps(S.step_order(items, 17), accumulation=2)
    assert all(len({i['flip'] for i in s if i['flip']}) <= 1 for s in st)
    assert all(sum(1 for i in s if i['flip']) in (0, 2) for s in st)


def test_group_term_is_the_mean_flip_margin_and_costs_no_extra_forward():
    ma, mb, mc = torch.tensor(.3), torch.tensor(-.1), torch.tensor(.7)
    loss, pair, g = S.step_loss([ma, mb, mc], ['k', 'k', None], group_weight=.1, margin=.5)
    want_pair = torch.nn.functional.softplus(-torch.stack([ma, mb, mc])).mean()
    want_g = torch.nn.functional.softplus(.5 - (ma + mb) / 2)
    assert torch.allclose(pair, want_pair) and torch.allclose(g, want_g) and torch.allclose(loss, want_pair + .1 * want_g)


def tiny_reranker():
    cfg = transformers.Qwen3Config(vocab_size=64, hidden_size=32, intermediate_size=64, num_hidden_layers=2,
                                   num_attention_heads=4, num_key_value_heads=2, head_dim=8,
                                   max_position_embeddings=512, tie_word_embeddings=True)
    torch.manual_seed(0)
    return transformers.Qwen3ForCausalLM(cfg).eval()


class NoGuard:
    def check(self):
        pass

    def elapsed(self):
        return 0.


def test_s1_s2_same_forwards_steps_and_lora_starts_at_s0():
    rows = fit_rows()
    _, flips = S.validate_fit(rows)
    order = {f'u{i}': i for i in range(1, 9)}
    items = S.step_order(S.build_items(rows, flips, cand, lambda t: order)[0], 17)
    text = {f'w{i}': f'record {i} about topic {i % 3}' for i in range(1, 9)}
    text_of = lambda it: ('dinner for me' if it['task_id'] != 't-b' else 'dinner for my sister', text[it['pos']],
                          text[it['neg']])
    tok = RerankTok()
    base = tiny_reranker()
    before = float(S.RerankScorer(base, tok).logit_gap('q', 'doc'))
    LORA.apply(base, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=17)
    assert abs(float(S.RerankScorer(base, tok).logit_gap('q', 'doc')) - before) < 1e-6     # B = 0: identical to S0
    cfg = dict(learning_rate=5e-2, weight_decay=0., warmup_steps=1, gradient_accumulation=2, group_weight=.1,
               margin=.5, seed=17, epochs=3)
    planned = S.planned_steps(items, 2, 3)
    out = {}
    for m in ('S1', 'S2'):
        model = tiny_reranker(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=17)
        sc = S.RerankScorer(model, tok)
        out[m] = S.train_selector(model, sc, items, text_of, dict(cfg, method=m), guard=NoGuard(), max_steps=planned)
    assert out['S1']['steps'] == out['S2']['steps'] == planned and out['S1']['complete'] and out['S2']['complete']
    assert out['S1']['forward_tokens'] == out['S2']['forward_tokens'] and out['S1']['realised']['lr'] == out['S2']['realised']['lr']
    assert out['S1']['log'][0]['loss'] == pytest.approx(out['S1']['log'][0]['pairwise'])     # S1 group weight 0
    assert any(x['group'] is not None for x in out['S2']['log'])


# ------------------------------------------------------------------ reader G1 / G2
def reader_rows():
    sysm = dict(role='system', content='assistant')
    mk = lambda eid, gid, q, ch, rj, st: dict(example_id=eid, group_id=gid, owner_id='pm2:9', split='fit',
                                              messages=[sysm, dict(role='user', content=q)], chosen=ch,
                                              rejected=[rj] if rj else [], pair_mask=bool(rj), source_ids=['u1'],
                                              source_type=st, provenance=dict(source='unit-test'),
                                              verification=dict(machine=True))
    return [mk('a', 'g', 'records: I avoid climbing . request: weekend idea for me', 'try a pottery class',
               'go rock climbing', 'L2'),
            mk('b', 'g', 'records: I avoid climbing . sister loves climbing . request: weekend idea for my sister',
               'take her rock climbing', 'try a pottery class', 'L2'),
            mk('c', 'h', 'records: user likes ramen . request: dinner idea', 'ramen with garlic', None, 'L1'),
            mk('d', 'i', 'request: I feel low today', 'that sounds hard ; want to talk about it', None, 'L3')]


def test_fit_contract_pair_mask_and_two_anchor_groups():
    rows = reader_rows()
    s = T.validate_fit_rows(rows)
    assert s['valid_pairs'] == 2 and s['l2_groups'] == 1 and s['l2_two_way_pair_groups'] == 1
    with pytest.raises(T.ContractError, match='iff pair_mask'):
        T.validate_fit_rows([dict(rows[2], pair_mask=True)])
    with pytest.raises(T.ContractError, match='two L2 anchors'):
        T.validate_fit_rows(rows[:1] + rows[2:])
    with pytest.raises(T.ContractError, match='PLUMBING'):
        T.validate_fit_rows([dict(rows[2], provenance=dict(plumbing=True))])
    with pytest.raises(T.ContractError):
        T.validate_fit_rows([dict(rows[2], split='tune')])
    p = T.reader_plan(3000, 16, 2, .05)
    assert p == dict(steps_per_epoch=188, total_steps=376, warmup_steps=19)


def test_g1_g2_matched_compute_and_valid_pair_normalisation():
    rows = reader_rows()
    nat = FakeNative()
    enc_one = T.native_encoder(nat, turn_end_id=ChatTok.EOT, context_limit=256)
    epochs = []
    for ep_rows in T.reader_epochs(rows, 17, 3):
        enc, _ = T.encode_reply(ep_rows, enc_one, eos_ids=[ChatTok.EOT], turn_end_id=ChatTok.EOT)
        epochs.append(enc)
    cfg = dict(learning_rate=5e-2, weight_decay=0., warmup_steps=1, gradient_accumulation=4, pair_weight=1.,
               margin=2., seed=17)
    out, models = {}, {}
    for m in ('G1', 'G2'):
        model = tiny_model(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=17)
        out[m] = T.train_reader(model, epochs, dict(cfg, method=m), guard=NoGuard(), max_steps=3)
        models[m] = model
    g1, g2 = out['G1'], out['G2']
    assert g1['steps'] == g2['steps'] == 3 and g1['complete'] and g2['complete']
    assert g1['tokens'] == g2['tokens'] and g1['tokens']['rejected_forwards'] == 6
    assert g1['realised']['lr'] == g2['realised']['lr']
    assert g1['log'][0]['loss'] != g2['log'][0]['loss']                       # only the pair coefficient differs
    # one step's objective equals SFT/denominator + w * mean over VALID pairs
    nll, lp_c, lp_r = torch.tensor(6.), torch.tensor(-1.), torch.tensor(-1.5)
    a = T.reader_step_loss(nll, 12., lp_c, lp_r, method='G2', weight=.1, margin=.5, n_valid=2)
    assert torch.allclose(a, nll / 12 + .1 * torch.nn.functional.softplus(torch.tensor(.5 - .5)) / 2)
    assert torch.allclose(T.reader_step_loss(nll, 12., lp_c, None, method='G2', weight=.1, margin=.5, n_valid=2), nll / 12)


# ------------------------------------------------------------------ researcher 12-02 supplement (items 2, 4, 5)
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))


class PadTok(RerankTok):
    """RerankTok + batch calls + left padding (HF surface used by BatchReranker)."""
    def __call__(self, text, **kw):
        if isinstance(text, list):
            return {'input_ids': [super(PadTok, self).__call__(t, **kw)['input_ids'] for t in text]}
        return super().__call__(text, **kw)

    def pad(self, enc, padding=True, return_tensors='pt'):
        ids = enc['input_ids']; n = max(map(len, ids))
        return {'input_ids': torch.tensor([[0] * (n - len(x)) + x for x in ids]),
                'attention_mask': torch.tensor([[0] * (n - len(x)) + [1] * len(x) for x in ids])}


def test_batch_reranker_matches_single_scoring_and_bench_reports_equivalence(setup):
    import resource_learning_run as RLR
    from test_need_aware_wp3_supply import WordTok
    task, store = setup
    model, tok, wt = tiny_reranker(), PadTok(), WordTok()
    wins = EV.windows(store.units, wt)                             # the frozen window size (shared_windows rebuilds it)
    br = S.BatchReranker(model, tok, batch=3)
    sc = br.score(query_text(task), [w.text for w in wins])
    one = S.RerankScorer(model, tok)
    assert all(abs(x - float(torch.sigmoid(one.logit_gap(query_text(task), w.text)))) < 1e-5 for x, w in zip(sc, wins))
    order = sorted(range(len(wins)), key=lambda i: (-sc[i], wins[i].lo, wins[i].window_id))
    rec = dict(task_id=task.task_id, store_id=store.store_id, window_spec='x',
               candidates=[dict(window_id=wins[i].window_id, lo=wins[i].lo, hi=wins[i].hi, dense_rank=i,
                                rerank_score=round(sc[i], 6)) for i in order])
    r = RLR.bench_task(br, task, store, rec, RLR.shared_windows(store, rec, wt), count)
    assert r['max_abs_diff'] < 1e-5 and r['top_set_equal'] and r['pack_equal'] and r['windows'] == len(wins)


def test_format_report_is_strict_and_gold_free():
    import resource_learning_run as RLR
    rows = [dict(model_label='Qwen35', reader_id='G1', arm='method:E', text='Final Answer: B', finish_reason='eos', output_tokens=5),
            dict(model_label='Qwen35', reader_id='G1', arm='method:E', text='The answer is B because ...', finish_reason='length',
                 output_tokens=64),
            dict(model_label='Qwen35', reader_id='G0', arm='method:A', text=' Final Answer: C\n', finish_reason='eos', output_tokens=6)]
    out = RLR.format_report(rows)
    e, a0 = out['Qwen35|G1|method:E'], out['Qwen35|G0|method:A']
    assert e['format_failure'] == 1 and e['length_stop'] == 1 and e['format_failure_rate'] == .5
    assert a0['format_failure'] == 0 and a0['length_stop'] == 0


def test_training_approval_scopes_smoke_and_full():
    import resource_learning_run as RLR
    base = dict(protocol=RLR.TRAIN_APPROVAL_PROTOCOL, authorized=True, kind='reader', methods=['G1'], executor_checkout_head='h',
                fit_sha256='f', train_config_sha256='c', runtime_sha256='r', base_sha256='b', max_gpu_seconds=900,
                researcher='x', decision_evidence='y')
    kw = dict(kind='reader', method='G1', head='h', clean=True, fit_sha='f', config_sha='c', planned_steps=376,
              runtime_sha='r', base_sha='b')
    assert all(RLR.train_admission(dict(base, scope='smoke', approved_steps=20), **kw).values())
    assert not RLR.train_admission(dict(base, scope='smoke', approved_steps=376), **kw)['steps']
    assert all(RLR.train_admission(dict(base, scope='full', approved_steps=376), **kw).values())
    assert not RLR.train_admission(dict(base, approved_steps=376), **kw)['scope']
    assert not RLR.train_admission(dict(base, scope='full', approved_steps=376), **dict(kw, method='G2'))['method']
    assert RLR.MAX_TRAIN_SEQUENCE >= 12000 > 8192                    # deployment-length packs, never 4096 by default
    assert RLR.DEPLOY_COUNTER_LABELS == ('Qwen35', 'G0e')           # one evidence counter, whatever models a file targets
    import inspect
    src = inspect.getsource(RLR)
    assert src.count('SymmetricCounter(') == 1                       # only deploy_counter() builds a counter


def test_reader_log_reports_step_tokens_for_throughput():
    rows = reader_rows()
    nat = FakeNative()
    enc_one = T.native_encoder(nat, turn_end_id=ChatTok.EOT, context_limit=256)
    epochs = [T.encode_reply(e, enc_one, eos_ids=[ChatTok.EOT], turn_end_id=ChatTok.EOT)[0] for e in T.reader_epochs(rows, 17, 1)]
    model = tiny_model(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=17)
    out = T.train_reader(model, epochs, dict(learning_rate=1e-2, weight_decay=0., warmup_steps=1, gradient_accumulation=2,
                                             pair_weight=.1, margin=.5, seed=17, method='G2'), guard=NoGuard(), max_steps=2)
    assert all(x['step_tokens'] > 0 and x['max_seq_tokens'] > 0 for x in out['log'])


# ------------------------------------------------------------------ MemAdapter bridge (official code, pinned private checkout)
MA_ROOT = Path('/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/external/MemAdapter-6b517dc9')


@pytest.mark.skipif(not MA_ROOT.exists(), reason='pinned MemAdapter checkout not present')
def test_memadapter_bridge_uses_official_prompts_and_validators(setup):
    import json as _json
    from metacom_pm.need_aware.agent import memadapter_bridge as MB
    task, store = setup
    ma = MB.load(MA_ROOT)
    units = sorted(store.units, key=lambda u: u.order)[:3]
    mems = MB.memories(units)
    assert [m['memory_id'] for m in mems] == ['H1', 'H2', 'H3']
    assert mems[0]['memory_text'] == R.record_line('H1', units[0]).split('] ', 1)[1]
    s1 = MB.stage1(ma, mems)
    assert s1[0]['role'] == 'system' and units[0].original_text.split()[0] in s1[1]['content']
    q = MB.current_query(task)
    assert q.endswith(SP.SHORT_SUFFIX) and task.user_query in q
    card = lambda i: dict(memory_id=i, task_types=[dict(task_type_id='t1', description='d')],
                          counterfactual_settings=[dict(setting_id='h1', task_type_id='t1', hypothetical_request='r',
                                                        evidence_configuration='e')],
                          setting_use_assessments=[dict(setting_id='h1')], conditional_use_rules=['use if asked'],
                          boundary_summary='s')
    good = _json.dumps(dict(memory_boundary_cards=[card(m['memory_id']) for m in mems]))
    s2 = MB.stage2(ma, q, mems, good)
    assert 'H2' in s2[1]['content'] and task.user_query in s2[1]['content']
    with pytest.raises(MB.StageFailure):
        MB.stage2(ma, q, mems, _json.dumps(dict(memory_boundary_cards=[card('H1')])))       # dropped memories
    with pytest.raises(MB.StageFailure):
        MB.stage2(ma, q, mems, 'not json')
    inst = _json.dumps(dict(memory_use_instructions=[dict(memory_id=m['memory_id'], use_instruction='u', rationale='r')
                                                     for m in mems]))
    s3 = MB.stage3(ma, q, mems, inst)
    assert SP.SHORT_SUFFIX in s3[1]['content']
    bad = dict(MB.PINNED_FILES); bad[next(iter(bad))] = '0' * 64
    with pytest.raises(ValueError, match='pinned'):
        MB.load(MA_ROOT, expected=bad)


def test_topk_units_follow_stored_s0_order_then_chronological(setup):
    from metacom_pm.need_aware.agent import memadapter_bridge as MB
    task, store = setup
    rec = supply(task, store)
    rec['candidates'] = rec['candidates'][::-1]                      # stored S0 order: latest windows first
    got = MB.topk_units(rec, store, 2)
    last = sorted(u.order for u in store.units)[-2:]
    assert [u.order for u in got] == last



# ------------------------------------------------------------------ researcher 12-02 decision 一.4: native-render pack rule
def test_native_rule_admits_on_the_complete_rendering_for_every_arm(setup):
    task, store = setup
    units = sorted(store.units, key=lambda u: u.order)
    # a budget that the WP3 estimator would accept for all units but the complete rendering (header included) exceeds
    est_all = sum(EV.unit_cost(count, u) for u in units)
    native_all = RL.native_tokens(units, count)
    assert native_all != est_all
    budget = min(est_all, native_all) + (abs(native_all - est_all) // 2)
    packed, _ = RL.pack_units_native(units, count, budget)
    assert RL.native_tokens(packed.units, count) == packed.tokens <= budget
    assert packed.skipped_over_budget                                   # whole units skipped, never cropped
    wp3 = R.pack(units, count, budget)
    assert set(u.unit_id for u in packed.units) != set(u.unit_id for u in wp3.units) or native_all <= budget
    rec = supply(task, store)
    for arm in ('E0',):
        b = RL.provide('diag', arm, task, store, count_tokens=count, supply_record=rec)
        assert b.packed.tokens == RL.native_tokens(b.packed.units, count) and b.extra['pack_rule'] == 'native_render'
    direct = [u.unit_id for u in units if u.order == 3]
    cn = RL.provide('diag', 'Cn', task, store, count_tokens=count, direct_ids=direct)
    assert set(direct) <= set(cn.delivered_ids()) and cn.packed.tokens == RL.native_tokens(cn.packed.units, count)
    with pytest.raises(RL.NotEvaluable):
        RL.direct_native(task, store, direct, count, budget=3)
    with pytest.raises(ValueError):
        RL.provide('diag', 'E0', task, store, count_tokens=count, supply_record=rec, pack_rule='other')


def test_gclean_pairing_and_matched_comparison():
    rows = reader_rows()
    clean = [dict(r, source_ids=[]) if r['source_type'] in ('L1', 'L2') else dict(r) for r in rows]
    out = T.validate_clean_pairing(rows, clean)
    assert out['evidence_changed'] == 3 and out['identical'] == 1
    with pytest.raises(T.ContractError, match='chosen'):
        T.validate_clean_pairing(rows, [dict(clean[0], chosen='other')] + clean[1:])
    with pytest.raises(T.ContractError, match='subset'):
        T.validate_clean_pairing(rows, [dict(clean[0], source_ids=['u9'])] + clean[1:])
    nll, lp_c, lp_r = torch.tensor(6.), torch.tensor(-1.), torch.tensor(-1.5)
    a = T.reader_step_loss(nll, 12., lp_c, lp_r, method='Gclean', weight=.1, margin=.5, n_valid=1)
    assert torch.allclose(a, nll / 12)                                  # Gclean = plain SFT, like G1


def test_screen_namespace_is_n_and_direct_only(setup):
    task, store = setup
    direct = [u.unit_id for u in store.units if u.order == 3]
    n = RL.provide('screen', 'N', task, store, count_tokens=count)
    c = RL.provide('screen', 'C', task, store, count_tokens=count, direct_ids=direct)
    assert n.arm_id == 'screen:N' and c.delivered_ids() == direct
    assert RL.render(task, store, n, RL.MCQ) == B.mcq_messages('NoMem', task, store, None)[0]
    with pytest.raises(ValueError):
        RL.arm_id('screen', 'E0')


class _AddTok:
    """Additive toy tokenizer: words + one token per newline (like the real tokenizers' newline pre-splitting)."""
    def __init__(self, extra=0):
        self.extra = extra

    def count(self, text):
        return len(text.split()) + text.count('\n') + (self.extra if '\n' in text and len(text) > 400 else 0)


class _AddCounter:
    def __init__(self, toks):
        self.toks = toks

    def __call__(self, text):
        return max(t.count(text) for t in self.toks)


def test_fast_exact_mode_equals_slow_mode_and_falls_back_on_mismatch(setup):
    task, store = setup
    units = sorted(store.units, key=lambda u: u.order)
    for counter in (_AddCounter([_AddTok()]), _AddCounter([_AddTok(), _AddTok(extra=3)])):   # 2nd is non-additive
        full = RL.native_tokens(units, counter)
        for budget in (full, full - 5, full // 2):
            fast, _ = RL.pack_units_native(units[::-1], counter, budget)
            slow, _ = RL._pack_units_native(units[::-1], counter, budget, True)
            assert fast == slow and fast.tokens <= budget


def test_training_budget_uses_the_real_smoke_throughput_and_flags_longer_rows():
    import resource_learning_run as RLR
    receipt = dict(load_s=26., peak_reserved_bytes=24 * 2 ** 30,
                   trainer=dict(method='G1', smoke=dict(throughput=dict(tokens=3000, seconds=3., tokens_per_s=1000., max_seq_tokens=8000))))
    steps = [dict(step_tokens=1000, seconds=3.), dict(step_tokens=1000, seconds=1.), dict(step_tokens=2000, seconds=2.)]
    b = RLR.smoke_budget(10000, 7000, receipt, steps, margin=1.5, reserve_s=100., save_s=4.)
    assert b['steady_tokens_per_s'] == 1000. and b['planned_s'] == round(26 + 10 + 2 + 4)
    assert b['worst_s'] == round(1.5 * 42 + 100) and b['memory_within_smoke'] and b['memory_note'] is None
    longer = RLR.smoke_budget(10000, 9000, receipt, steps)
    assert not longer['memory_within_smoke'] and longer['memory_note'] == RLR.SMOKE_MEMORY_SEQ_NOTE


def test_matched_plan_requires_same_order_plan_and_only_evidence_changes():
    import resource_learning_run as RLR
    rows = reader_rows()
    clean = [dict(r, source_ids=[]) if r['source_type'] in ('L1', 'L2') else dict(r) for r in rows]
    m = RLR.matched_plan(rows, clean, seed=17, epochs=2, accumulation=2, warmup_ratio=.05)
    assert m['pairing']['evidence_changed'] == 3 and m['plan']['total_steps'] == 4
    with pytest.raises(T.ContractError):
        RLR.matched_plan(rows, clean[:-1], seed=17, epochs=2, accumulation=2, warmup_ratio=.05)


def _reader_receipt(method, scope='full', complete=True, adapter='a'):
    tr = dict(version=T.READER_TRAINER_VERSION, method=method, steps=4, complete=complete, realised=dict(lr=[1e-5, 1e-4]),
              tokens=dict(rejected_forwards=0))
    return dict(kind='reader', method=method, scope=scope, trainer=tr, adapter=dict(adapter_sha256=adapter * 64),
                adapter_config_sha256='c' * 64, init_adapter_sha256='d' * 64, base_g_id=M.QWEN35.g_id,
                train_data_sha256=('e' if method == 'G1' else 'f') * 64, train_config_sha256='9' * 64)


def test_only_complete_full_adapters_get_an_identity_and_enter_the_adapted_manifest(tmp_path):
    import resource_learning_run as RLR
    (tmp_path / 'TRAIN_RECEIPT.json').write_text('{}')
    with pytest.raises(T.ContractError):
        RLR.adapter_identity(_reader_receipt('G1', scope='smoke'), tmp_path)
    with pytest.raises(T.ContractError):
        RLR.adapter_identity(_reader_receipt('G1', complete=False), tmp_path)
    recs = [_reader_receipt('G1', adapter='a'), _reader_receipt('Gclean', adapter='b')]
    idents = [RLR.adapter_identity(r, tmp_path) for r in recs]
    spec, decode = M.QWEN35, M.QWEN35.decode(64)
    base = [dict(task_id='t1', arm='diag:N', model_label='Qwen35', status='ready', messages=[dict(role='user', content='q')],
                 input_ids=[1, 2], request_sha256='naareq:base1', trace=dict(generator_id=spec.g_id)),
            dict(task_id='t1', arm='diag:C', model_label='Qwen35', status='not_evaluable', request_sha256=None)]
    bindings, rows, _ = RLR.adapted_requests(base, spec, decode, idents, recs)
    assert sorted(bindings) == ['Qwen35+G1', 'Qwen35+Gclean'] and len(rows) == 4
    ready = [r for r in rows if r['status'] == 'ready']
    assert len({r['request_sha256'] for r in ready}) == 2 and all(r['input_from'] == 'naareq:base1' for r in ready)
    assert all(r['messages'] == base[0]['messages'] and r['input_ids'] == [1, 2] for r in ready)
    with pytest.raises(T.ContractError):
        RLR.adapted_requests(base, spec, decode, idents, [recs[0], _reader_receipt('Gclean', scope='smoke', adapter='b')])
    with pytest.raises(T.ContractError):                      # unequal realised steps / LR -> not a matched comparison
        bad = dict(recs[1], trainer=dict(recs[1]['trainer'], realised=dict(lr=[1e-5, 5e-5])))
        RLR.adapted_requests(base, spec, decode, idents, [recs[0], bad])
