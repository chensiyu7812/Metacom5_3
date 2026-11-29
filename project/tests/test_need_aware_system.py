"""Base full-Agent system (2026-11-29 decision section 3) and audit F1/F2 repairs. CPU only; fixtures are never
model results (plumbing / toy tensors)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import torch

from test_need_aware_agent import runtime
from test_need_aware_wp4_backend import tiny_model
from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.agent import system_material as SM
from metacom_pm.need_aware.agent import system_run as SR
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.memory.writer import MemoryWriter, write_for_task
from metacom_pm.need_aware.runtime import authorization as AU
from metacom_pm.need_aware.runtime import lora as LORA
from metacom_pm.need_aware.runtime import models as M
from metacom_pm.need_aware.runtime import requests as Q
from metacom_pm.need_aware.runtime import training as T
from metacom_pm.need_aware.runtime.backend import PlumbingBackend
from metacom_pm.need_aware.runtime.budget import GlobalStop
from metacom_pm.need_aware.runtime.ledger import Ledger
from metacom_pm.rl1v3.generator.limited_run import AdmissionError

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware'
sys.path.insert(0, str(SCRIPTS))
SKILL = dict(candidate_id='jrs:1', legally_available_independent_of_applicability=True, professional_approval=False,
             reading_text='Carry practical help to one step\nEnter only when: The user explicitly asks for practical help.\n'
                          'Procedure:\n1. Do one thing.\nStop or change approach when: the user declines help.')
count = lambda s: len(s.split())


def base_store(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    task, resolver = runtime(tmp_path, task_mode='generation', options=[])
    return task, write_for_task(resolver, MemoryWriter(), task)


class Spy(C.Memory):
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.reads = 0

    def read(self, store, query):
        self.reads += 1
        return super().read(store, query)


def gen_recorder(seen, text='PLUMBING reply'):
    def gen(msgs):
        seen.append(msgs)
        return dict(text=f'{text} {len(seen)}', g_id='plumbing')
    return gen


# ------------------------------------------------------------------ companion v3
def test_u0_is_the_default_view_and_rule_layers_are_optional(tmp_path):
    task, store = base_store(tmp_path)
    for view, has_policy in (('U0', False), ('U1', True), ('U1+', True)):
        seen = []
        ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder(seen), C.Memory(count, 500),
                              policy='fixed_MS', view=view)
        ag.step(task.user_query)
        text = seen[0][-1]['content']
        assert ('Memory-use policy' in text) is has_policy and ('Lexical person cue' in text) is (view == 'U1+')
        assert C.RESOURCE_NOTES.strip() in seen[0][0]['content']          # shared resource note, every view
    assert C.CompanionAgent(C.History('u'), None, None).view == 'U0'


def test_stop_never_builds_a_store_or_embeds(tmp_path):
    task, store = base_store(tmp_path)
    h = C.History(task.persona_group, base=store)
    called = []
    class Enc:
        def encode(self, texts):
            called.append(texts); return [[0.] * 4 for _ in texts]
    mem = Spy(count, 500, vectors={}, encoder=Enc())
    ag = C.CompanionAgent(h, gen_recorder([]), mem, policy='fixed_STOP')
    r = ag.step('Hello there!')
    assert mem.reads == 0 and not called and h._stores == {} and r['trace']['memory_stats'] is None


def test_self_select_is_strict_and_falls_back_to_memory_not_stop(tmp_path):
    task, store = base_store(tmp_path)
    skills = C.SupportSkills([SKILL])
    def run(control):
        seen = []
        ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder(seen), C.Memory(count, 500),
                              skills=skills, available_skill_ids=['jrs:1'], policy='base_self_select', control=control)
        return ag.step(task.user_query, task_id='t')['trace']
    assert run(lambda m: dict(text='RS'))['decision']['arm'] == 'RS'
    assert run(lambda m: dict(text=' MS_RS. '))['decision']['arm'] == 'MS_RS'
    for bad, why in (('I think MS', 'unparseable'), ('ms', 'unparseable'), ('', 'unparseable')):
        d = run(lambda m, bad=bad: dict(text=bad))['decision']
        assert d['parse_failure'] == why and d['fallback_used'] and d['arm'] == 'MS'
    def boom(m):
        raise RuntimeError('worker died')
    d = run(boom)['decision']
    assert d['parse_failure'] == 'control_call_failed' and d['arm'] == 'MS' and 'worker died' in d['control_error']
    def stop(m):
        raise GlobalStop('global GPU seconds cap')
    with pytest.raises(GlobalStop):                                   # budget stops are never swallowed
        run(stop)
    # no skill available: RS is not a legal action; asking for it falls back and is recorded
    ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder([]), C.Memory(count, 500),
                          skills=skills, available_skill_ids=[], policy='base_self_select',
                          control=lambda m: dict(text='RS'))
    d = ag.step(task.user_query)['trace']['decision']
    assert d['parse_failure'] == 'unavailable_action:RS' and d['legal_actions'] == ['STOP', 'MS'] and d['arm'] == 'MS'
    msgs = d['control_messages']
    assert 'jrs' not in json.dumps(msgs) and task.user_query in msgs[-1]['content']    # gold-free catalog


def test_skill_is_offered_by_availability_not_keyword_overlap(tmp_path):
    task, store = base_store(tmp_path)
    skills = C.SupportSkills([SKILL])
    seen = []
    ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder(seen), C.Memory(count, 500),
                          skills=skills, available_skill_ids=['jrs:1'], policy='fixed_RS')
    tr = ag.step('Zebra quantum xylophone.', task_id='t')['trace']        # no lexical overlap at all
    assert tr['skill_id'] == 'jrs:1' and 'Stop or change approach when' in seen[0][-1]['content']
    assert 'keyword overlap' in tr['skill']['applicability_basis']
    ag = C.CompanionAgent(C.History(task.persona_group, base=store), gen_recorder([]), C.Memory(count, 500),
                          skills=skills, available_skill_ids=[], policy='fixed_MS_RS')
    tr = ag.step('Help me plan.')['trace']
    assert tr['decision']['arm'] == 'MS' and tr['decision']['dropped'] == ['RS:unavailable'] and tr['skill_id'] is None


def test_visible_rule_is_kept_unchanged():
    from metacom_pm.rl1v3.journal.joint_policies import visible_rule
    for q in ('What did I tell you earlier about dinner?', 'Can you help me plan a small next step?', 'Hi there.'):
        assert C.need_decision('visible_rule', q)['requested'] == visible_rule(q)


def test_persistence_reload_and_next_turn_reads_the_written_record(tmp_path):
    task, store = base_store(tmp_path)
    path = tmp_path / 'h.jsonl'
    seen = []
    ag = C.CompanionAgent(C.History(task.persona_group, path=path, base=store), gen_recorder(seen),
                          C.Memory(count, 10 ** 6), policy='fixed_MS', recent_turns=2)
    log = C.run_episode(ag, ['I adopted a greyhound called Pico.', 'What is 2 plus 2?', 'Plan a morning with my dog.'],
                        task_ids=['e:t0', 'e:t1', 'e:t2'])
    t2 = log[2]['trace']
    assert f'{task.persona_group}:live:0' in t2['memory_ids']                # turn 0 read back from memory at turn 2
    assert 'Pico' in seen[2][-1]['content'] and seen[2][1]['content'] == 'What is 2 plus 2?'   # window = turn 1
    kinds = [e['event'] for e in t2['events']]
    assert kinds.index('history_reloaded') < kinds.index('followup_ready')
    assert t2['reload']['turns'] == 6 and t2['reload']['head'] == json.loads(path.read_text().splitlines()[-1])['turn_sha256']
    fresh = C.History(task.persona_group, path=path, base=store)               # a real reload in a new object
    assert [t['text'] for t in fresh.turns][0] == 'I adopted a greyhound called Pico.'
    lines = path.read_text().splitlines()
    lines[0] = lines[0].replace('Pico', 'Rex')
    path.write_text('\n'.join(lines) + '\n')
    with pytest.raises(ValueError, match='chain'):
        C.History(task.persona_group, path=path, base=store)
    assert fresh.store().units[-1].speaker_label == 'you (this AI companion, earlier)'   # live replies: SAME_AGENT


# ------------------------------------------------------------------ plan + driver
def test_plan_matches_the_decision_counts():
    pm = [dict(task_id=f'pm{i}', owner=f'o{i}', store_ref='s', query='q', available_skill_ids=[], cutoff_coordinate=3)
          for i in range(60)]
    j6 = [dict(task_id=f'j{i}', owner='p', store_ref='s', query='q', available_skill_ids=['k'], cutoff_coordinate=1)
          for i in range(24)]
    ep = [dict(episode_id=f'e{i}', owner='o', store_ref='s', turns=['a', 'b', 'c'], available_skill_ids=[],
               cutoff_coordinate=3, covers='x', base_task_id='pm0') for i in range(4)]
    units, counts = SM.build_plan(pm, j6, ep)
    assert (counts['terminals'], counts['control_calls'], counts['logical_positions']) == (408, 96, 504)
    assert len({p for u in units for p in u.positions()}) == 504
    groups = [u.group for u in units]
    assert all(groups.index(g) + groups.count(g) - 1 == len(groups) - 1 - groups[::-1].index(g) for g in set(groups))


class FakeNative:
    def chat_ids(self, messages):
        return [1 + (len(m['content']) % 50) for m in messages] + [7]

    def count(self, text):
        return len(text.split())


class FakeBundle:
    def __init__(self, store, skills=()):
        self.s, self.sk = store, list(skills)

    def store(self, ref):
        return self.s

    def vectors(self, ref):
        return None

    def query_vectors(self):
        return {}

    def skills(self):
        return self.sk


def system_fixture(tmp_path, *, policy='fixed_MS', turns=('Hello?',), mode=None, tamper=False):
    task, store = base_store(tmp_path)
    unit = SM.Unit(unit_id='t|' + policy, family='J06', group='t', policy=policy, owner=task.persona_group,
                   store_ref='s', turns=list(turns), task_ids=[f't:{k}' for k in range(len(turns))],
                   available_skill_ids=['jrs:1'], cutoff_coordinate=7)
    b = M.QWEN35
    binding = {**b.__dict__, 'g_id': b.g_id}
    decodes = dict(reply=b.decode(16), control=b.decode(4))
    positions = []
    for pid in unit.positions():
        positions.append(dict(position=pid, mode=mode or 'dynamic', model_input_sha256=None, candidates=None))
    caps = dict(max_physical_calls=len(positions) + 2, max_gpu_seconds=100, per_model_gpu_seconds=100,
                max_attempts_per_request=2, max_retries_total=2, max_model_loads_per_model=2, load_seconds=10,
                request_seconds=10, consecutive_failure_stop=3, smoke_calls=0, smoke_max_length_stops=16,
                teardown_seconds=1, input_cap=12000, backend_cap=16384)
    manifest = dict(caps=caps, positions=positions, counts=dict(logical_positions=len(positions)),
                    model_order=['Qwen35'], bindings={'Qwen35': binding}, decode=decodes)
    return manifest, unit, FakeBundle(store, [SKILL])


def run_fixture(tmp_path, manifest, unit, bundle, fail_on=()):
    ledger = Ledger(tmp_path / 'ledger', manifest_sha256=digest(manifest))
    factory = lambda label, **kw: PlumbingBackend(manifest['bindings'][label], fail_on=fail_on)
    approval = dict(models=['Qwen35'], max_physical_calls=manifest['caps']['max_physical_calls'], max_gpu_seconds=100)
    s = SR.run(manifest, approval, ledger, factory, units=[unit], bundle=bundle, out=tmp_path / 'out',
               native=FakeNative(), result_kind='plumbing')
    return s, ledger


def test_driver_runs_episodes_with_real_write_back_and_reload(tmp_path):
    manifest, unit, bundle = system_fixture(tmp_path, policy='base_self_select', turns=('I like tea.', 'Hi', 'Tea?'))
    s, ledger = run_fixture(tmp_path, manifest, unit, bundle)
    assert s['status'] == 'FINISHED' and s['physical_calls'] == 6 and s['loads'] == {'Qwen35': 1}
    eps = [json.loads(x) for x in (tmp_path / 'out/episodes.private.jsonl').read_text().splitlines()]
    assert [e['turn'] for e in eps] == [0, 1, 2] and len({e['request_sha256'] for e in eps}) == 3
    assert eps[2]['trace']['reload']['turns'] == 6
    assert all(e['trace']['decision']['parse_failure'] == 'unparseable' for e in eps)     # plumbing text -> fallback MS
    assert {e['event'] for e in ledger.events} >= {'UNIT_START', 'UNIT_DONE', 'TURN_DONE', 'MODEL_SESSION_END'}


def test_driver_refuses_out_of_scope_or_changed_static_requests(tmp_path):
    manifest, unit, bundle = system_fixture(tmp_path, mode='static')        # static hash None != actual input
    s, ledger = run_fixture(tmp_path, manifest, unit, bundle)
    assert s['status'] == 'STOPPED' and 'scope integrity' in s['stop']['reason'] and s['physical_calls'] == 0
    manifest, unit, bundle = system_fixture(tmp_path / 'b')
    manifest['positions'] = [dict(p, position=p['position'] + 'x') for p in manifest['positions']]
    s, _ = run_fixture(tmp_path / 'b', manifest, unit, bundle)
    assert 'not in approved manifest scope' in s['stop']['reason']


def test_driver_records_exhausted_reply_as_failed_turn(tmp_path):
    manifest, unit, bundle = system_fixture(tmp_path, turns=('a', 'b'))
    task_store = bundle.store('s')
    # first reply's physical model input: recompute exactly as the driver does
    seen = []
    ag = C.CompanionAgent(C.History(unit.owner, base=task_store), gen_recorder(seen), C.Memory(count, C.B1_BUDGET),
                          skills=C.SupportSkills([SKILL]), available_skill_ids=['jrs:1'], policy='fixed_MS',
                          cutoff_coordinate=7)
    ag.step('a')
    b = M.QWEN35
    mi = Q.physical_identity(b.g_id, seen[0], FakeNative().chat_ids(seen[0]), manifest['decode']['reply'])
    s, ledger = run_fixture(tmp_path, manifest, unit, bundle, fail_on={mi})
    ev = [e['event'] for e in ledger.events]
    assert ev.count('ATTEMPT_FAILED') == 2 and 'EXHAUSTED' in ev and 'TURN_FAILED' in ev and 'UNIT_FAILED' in ev
    failed = next(e for e in ledger.events if e['event'] == 'TURN_FAILED')
    assert failed['not_executed_turns'] == [1] and s['units_failed'] == 1


# ------------------------------------------------------------------ audit F1: adapter config + weights
def test_adapter_merge_verifies_actual_config_and_weights(tmp_path):
    model = tiny_model(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=1)
    with torch.no_grad():
        for _, p in LORA.trainable(model):
            p.add_(0.01)
    meta = LORA.save(tmp_path / 'ad', model, dict(suffixes=['q_proj', 'v_proj'], r=4, alpha=8))
    cfg_sha = LORA.config_digest(meta['config'])
    info = LORA.merge(tiny_model(), tmp_path / 'ad', expected_sha256=meta['adapter_sha256'], expected_config_sha256=cfg_sha)
    assert info['adapter_config_sha256'] == cfg_sha and info['scale'] == 2.
    bad = json.loads((tmp_path / 'ad/adapter.json').read_text()); bad['config']['alpha'] = 64   # same weights, new scale
    (tmp_path / 'ad/adapter.json').write_text(json.dumps(bad))
    with pytest.raises(ValueError, match='config differs'):
        LORA.merge(tiny_model(), tmp_path / 'ad', expected_sha256=meta['adapter_sha256'], expected_config_sha256=cfg_sha)
    with pytest.raises(ValueError, match='config differs'):
        LORA.merge(tiny_model(), tmp_path / 'ad', expected_sha256=meta['adapter_sha256'], expected_config_sha256=None)
    (tmp_path / 'ad/adapter.safetensors').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='bytes differ'):
        LORA.merge(tiny_model(), tmp_path / 'ad', expected_sha256=meta['adapter_sha256'], expected_config_sha256=cfg_sha)


def test_backend_requires_the_actual_merged_config():
    from metacom_pm.need_aware.runtime.backend import check_adapter_load
    from test_need_aware_w4_revision import ident
    spec = M.adapted_binding(M.QWEN35, ident('U2'), M.QWEN35.decode(64))
    cfg = spec['adapter']['adapter_config_sha256']
    ok = dict(loading=dict(adapter=dict(adapter_sha256='a' * 64, adapter_config_sha256=cfg, merged_modules=40)))
    check_adapter_load(spec, dict(path='p', sha256='a' * 64, config_sha256=cfg), ok)
    with pytest.raises(AdmissionError, match='config'):
        check_adapter_load(spec, dict(path='p', sha256='a' * 64, config_sha256='x'), ok)
    with pytest.raises(AdmissionError, match='actual config'):
        check_adapter_load(spec, dict(path='p', sha256='a' * 64, config_sha256=cfg),
                           dict(loading=dict(adapter=dict(adapter_sha256='a' * 64, adapter_config_sha256='y',
                                                          merged_modules=40))))


# ------------------------------------------------------------------ audit F2: admission, realised updates, comparator
def test_reply_training_admission_binds_steps_config_runtime_and_base():
    import naa_train as NT
    cand = dict(train_sha256='d', max_optimizer_steps=30)
    kw = dict(method='U2', head='h', clean=True, candidate_sha='c', train_sha='d', runtime_sha='r', inventory_sha='i',
              planned_steps=30, config_sha='cfg')
    ap = dict(protocol=NT.REPLY_APPROVAL_PROTOCOL, authorized=True, executor_checkout_head='h', method='U2',
              candidate_sha256='c', train_sha256='d', approved_steps=30, train_config_sha256='cfg', runtime_sha256='r',
              base_inventory_sha256='i', max_gpu_seconds=10, researcher='r', decision_evidence='e',
              lora=dict(LORA.WP4_LORA, suffixes=list(LORA.WP4_LORA['suffixes'])))
    assert all(NT.reply_admission(ap, cand, **kw).values())
    for change, key in ((dict(approved_steps=29), 'steps'), (dict(train_config_sha256='lr2'), 'config'),
                        (dict(runtime_sha256='other-env'), 'runtime'), (dict(base_inventory_sha256='x'), 'base_model'),
                        (dict(lora=dict(LORA.WP4_LORA, r=16)), 'lora')):
        assert NT.reply_admission({**ap, **change}, cand, **kw)[key] is False
    assert NT.reply_admission(ap, cand, **dict(kw, clean=False))['clean'] is False
    c1 = NT.train_config_sha(NT.train_config(dict(learning_rate=1e-4, weight_decay=0, warmup_steps=5,
                             gradient_accumulation=8, rank_weight=.1, rank_margin=.5, seed=1), 'U2'), 30)
    c2 = NT.train_config_sha(NT.train_config(dict(learning_rate=2e-4, weight_decay=0, warmup_steps=5,
                             gradient_accumulation=8, rank_weight=.1, rank_margin=.5, seed=1), 'U2'), 30)
    assert c1 != c2 and c1 == NT.train_config_sha(NT.train_config(dict(learning_rate=1e-4, weight_decay=0, warmup_steps=5,
                             gradient_accumulation=8, rank_weight=.1, rank_margin=.5, seed=1), 'U3'), 30)


def test_executor_clean_rejects_untracked_and_ignored_executables(tmp_path):
    g = lambda *a: subprocess.run(['git', *a], cwd=tmp_path, check=True, capture_output=True)
    g('init', '-q'); g('config', 'user.email', 'x@y'); g('config', 'user.name', 'x')
    (tmp_path / 'project').mkdir(); (tmp_path / 'project/a.py').write_text('x=1\n')
    (tmp_path / '.gitignore').write_text('*.pth\n')
    g('add', '.'); g('commit', '-qm', 'init')
    assert AU.executor_clean(tmp_path)['clean']
    (tmp_path / 'project/evil.py').write_text('import os\n')
    assert not AU.executor_clean(tmp_path)['clean']
    (tmp_path / 'project/evil.py').unlink(); (tmp_path / 'project/site.pth').write_text('/elsewhere\n')
    r = AU.executor_clean(tmp_path)
    assert not r['clean'] and r['ignored_executable'] == ['project/site.pth']


def test_trainer_records_realised_lr_updates_and_exact_steps():
    from test_need_aware_w4_revision import encoded, CFG, Clock
    enc, _ = encoded()
    model = tiny_model(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=3)
    guard = T.TrainGuard(started=0., max_seconds=1e6, save_reserve=10, close_reserve=10, clock=Clock(.01), watchdog=False)
    r = T.train_reply(model, enc * 3, dict(CFG, method='U2'), guard=guard, clock=Clock(.01), max_steps=24)
    assert r['complete'] and r['steps'] == r['approved_steps'] == 24 and r['realised']['all_finite']
    assert all(e['adapter_update_l2'] > 0 and e['grad_finite'] for e in r['log'])
    assert r['realised']['lr'][0] == pytest.approx(CFG['learning_rate'] / CFG['warmup_steps'])
    model = tiny_model(); LORA.apply(model, suffixes=('q_proj', 'v_proj'), r=4, alpha=8, seed=3)
    guard = T.TrainGuard(started=0., max_seconds=1e6, save_reserve=10, close_reserve=10, clock=Clock(.01), watchdog=False)
    short = T.train_reply(model, enc, dict(CFG, method='U2'), guard=guard, clock=Clock(.01), max_steps=24)
    assert short['steps'] == 8 and not short['complete']                  # epoch ended before the approved steps


def test_comparator_rejects_early_stop_same_adapter_and_lr_drift():
    log = [dict(step=1, lr=1e-4, applied=True, grad_finite=True)]
    tr = dict(steps=25, approved_steps=25, complete=True, stop='epoch_done', cfg=dict(seed=7), log=log,
              realised=dict(all_finite=True, lr=[1e-4]))
    r = dict(candidate_sha256='c', train_data_sha256='d', base_g_id='g', init_adapter_sha256='i',
             adapter_config_sha256='l', trainer=tr)
    a = json.loads(json.dumps(dict(r, method='U2', adapter=dict(adapter_sha256='a'))))
    b = json.loads(json.dumps(dict(r, method='U3', adapter=dict(adapter_sha256='b'))))
    assert T.validate_reply_comparison([a, b])['matched_steps'] == 25
    for mutate, why in ((lambda x: x['trainer'].update(complete=False), 'approved'),
                        (lambda x: x['adapter'].update(adapter_sha256='a'), 'same adapter'),
                        (lambda x: x['trainer']['log'][0].update(lr=2e-4), 'learning-rate')):
        y = json.loads(json.dumps(b)); mutate(y)
        with pytest.raises(T.ContractError, match=why):
            T.validate_reply_comparison([a, y])


def test_toy_scorer_reaches_100_and_0_percent(tmp_path):
    """Scorer sanity (audit request): an all-correct cell scores 100 %, an all-wrong cell 0 %, nothing is capped."""
    from metacom_pm.need_aware.data.short_protocol import PROTOCOL
    from metacom_pm.need_aware.evaluation.contracts import EvalTask
    from metacom_pm.need_aware.evaluation.wp4_mcq import score, summarize
    task, _ = runtime(tmp_path)
    dec = M.QWEN35.decode(64)
    req = Q.make(task, 'U0', M.QWEN35, [dict(role='user', content='fixture')], [1, 2], dec, {}, dict(fits=True), {})
    req.update(task_sha256=digest(task.to_dict()), scoring_protocol=PROTOCOL)
    ev = EvalTask(task.task_id, 'B', task.options[1]['text'], '', [], {}, [], 'not_used', PROTOCOL)
    for answer, want in (('Final Answer: B', 1.), ('Final Answer: A', 0.)):
        pred = dict(task_id=task.task_id, logical_id=req['logical_id'], arm='U0', model_label='Qwen35',
                    model_id=req['model_id'], request_sha256=req['request_sha256'], result_kind='plumbing',
                    run_id='fixture', status='completed', output=answer, attempt_count=1, finish_reason='eos',
                    failure_kind=None)
        rows = score([task], {task.task_id: ev}, [req], [pred], model='Qwen35', arm='U0', kind='plumbing')
        assert summarize(rows)['owner_macro_accuracy'] == want


@pytest.mark.skipif(shutil.which('bwrap') is None, reason='bubblewrap not installed')
def test_sandbox_hides_everything_outside_the_whitelist(tmp_path):
    import naa_system as N
    (tmp_path / 'bundle').mkdir(); (tmp_path / 'bundle/BUNDLE.json').write_text('{}')
    (tmp_path / 'manifest').mkdir()
    secret = tmp_path / 'outside' / 'gold.txt'; secret.parent.mkdir(); secret.write_text('GOLD')
    argv = N.bwrap_argv(exec_root=N.ROOT, bundle=tmp_path / 'bundle', manifest_dir=tmp_path / 'manifest',
                        run_root=tmp_path / 'run')
    code = ('import os,sys;print(os.path.exists(sys.argv[1]), os.path.exists(sys.argv[2]), '
            'os.path.exists("/home"), os.path.exists("/opt/tokkio-data0/naa/20261128/a_response"))')
    p = subprocess.run([*argv, '--clearenv', '--setenv', 'PATH', '/usr/bin:/bin', '--', sys.executable, '-c', code,
                        str(secret), str(tmp_path / 'bundle/BUNDLE.json')], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert p.stdout.split() == ['False', 'True', 'False', 'False']
    assert N.in_sandbox_checks()['passed'] is False                      # this test process itself is not sandboxed
