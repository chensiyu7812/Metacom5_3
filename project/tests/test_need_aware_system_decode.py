"""Regression: the system run's 8-token control decode must be admitted by the real HF worker (2026-11-29 stop).

The first real launch stopped at the first control call: the worker admitted only the bound reply decode
("decode differs from binding") and the CPU plumbing stand-in did not enforce that rule. The worker now admits a
manifest-declared variant that differs from the binding ONLY by a smaller max_new_tokens; plumbing enforces the
same rule so a CPU acceptance can no longer pass where the worker would refuse.
"""
import json
import time

import pytest

from test_need_aware_system import system_fixture, run_fixture, FakeNative
from metacom_pm.need_aware.agent import system_run as SR
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime import backend as BK
from metacom_pm.need_aware.runtime import hf_worker as HW
from metacom_pm.need_aware.runtime import models as M
from metacom_pm.need_aware.runtime.backend import PlumbingBackend, declared_decodes
from metacom_pm.need_aware.runtime.ledger import Ledger
from metacom_pm.need_aware.runtime.requests import physical_identity
from metacom_pm.rl1v3.generator.limited_run import AdmissionError

B = M.QWEN35
REPLY, CONTROL = B.decode(384), B.decode(8)


def roundtrip(x):            # the worker receives every object through JSON
    return json.loads(json.dumps(x))


class Reached(Exception):
    pass


class Clock:
    def stamp(self):
        return 0


class Tok:
    def apply_chat_template(self, *a, **k):
        raise Reached('decode admission passed')


def worker_request(decode):
    msgs, ids = [{'role': 'user', 'content': 'x'}], [1, 2, 3]
    return roundtrip(dict(request_sha256=physical_identity(B.g_id, msgs, ids, decode), g_id=B.g_id,
                          messages=msgs, input_ids=ids, decode=decode))


def worker_state(declared):
    spec = roundtrip(dict(g_id=B.g_id, decode=REPLY))
    return dict(torch=None, tok=Tok(), model=None, spec=spec, decodes=roundtrip(declared), inferences=0)


def test_real_worker_admits_the_declared_control_decode_only():
    cmd = lambda d: dict(request=worker_request(d), input_cap=12000, backend_cap=16384)
    with pytest.raises(AdmissionError, match='decode differs from binding'):     # the 2026-11-29 failure
        HW._generate(worker_state([]), cmd(CONTROL), Clock())
    for d in (REPLY, CONTROL):
        with pytest.raises(Reached):
            HW._generate(worker_state([REPLY, CONTROL]), cmd(d), Clock())
    sampled = dict(CONTROL, do_sample=True)
    with pytest.raises(AdmissionError, match='decode differs from binding'):     # undeclared variant
        HW._generate(worker_state([REPLY, CONTROL]), cmd(B.decode(16)), Clock())
    with pytest.raises(AdmissionError, match='decode differs from binding'):     # declared but not a legal variant
        HW._generate(worker_state([REPLY, sampled]), cmd(sampled), Clock())


def test_variant_rule_binds_everything_but_a_smaller_token_cap():
    assert HW.decode_variant_ok(CONTROL, REPLY) and HW.decode_variant_ok(REPLY, REPLY)
    for bad in (dict(CONTROL, do_sample=True), dict(CONTROL, eos_token_id=[1]), dict(CONTROL, enable_thinking=True),
                B.decode(512), dict(CONTROL, max_new_tokens=0), {k: v for k, v in CONTROL.items() if k != 'seed'},
                dict(CONTROL, extra=1)):
        assert not HW.decode_variant_ok(bad, REPLY)
    with pytest.raises(AdmissionError, match='beyond max_new_tokens'):
        PlumbingBackend(dict(decode=REPLY), decodes=[dict(CONTROL, num_beams=4)])


def test_declared_decodes_reads_only_system_manifests():
    assert declared_decodes(dict(decode=dict(reply=REPLY, control=CONTROL))) == [CONTROL, REPLY]
    assert declared_decodes(dict(decode=REPLY)) == []            # single-decode manifests (WP2/W3/W4-0)
    assert declared_decodes({}) == []


def test_plumbing_stand_in_is_not_more_permissive_than_the_worker():
    p = PlumbingBackend(dict(decode=REPLY)); p.load(1)
    with pytest.raises(AdmissionError, match='decode differs from binding'):
        p.generate(worker_request(CONTROL), 1)
    with pytest.raises(AdmissionError, match='worker exited'):           # a refusal ends the worker, as on the GPU
        p.generate(worker_request(REPLY), 1)
    p = PlumbingBackend(dict(decode=REPLY), decodes=[REPLY, CONTROL]); p.load(1)
    assert p.generate(worker_request(CONTROL), 1)['plumbing']


def faithful(tmp_path, decodes_for_backend):
    """system_fixture with the binding decode set exactly as naa_system.py manifest writes it."""
    manifest, unit, bundle = system_fixture(tmp_path, policy='base_self_select', turns=('I like tea.', 'Hi', 'Tea?'))
    manifest['bindings']['Qwen35'] = dict(manifest['bindings']['Qwen35'], decode=manifest['decode']['reply'])
    manifest = roundtrip(manifest)
    ledger = Ledger(tmp_path / 'ledger', manifest_sha256=digest(manifest))
    factory = lambda label, **kw: PlumbingBackend(manifest['bindings'][label], decodes=decodes_for_backend(manifest))
    approval = dict(models=['Qwen35'], max_physical_calls=manifest['caps']['max_physical_calls'], max_gpu_seconds=100)
    s = SR.run(manifest, approval, ledger, factory, units=[unit], bundle=bundle, out=tmp_path / 'out',
               native=FakeNative(), result_kind='plumbing')
    return s, ledger


def test_self_select_unit_reproduces_the_stop_and_passes_with_declared_decodes(tmp_path):
    s, ledger = faithful(tmp_path / 'old', lambda m: [])
    ev = [e['event'] for e in ledger.events]
    assert s['status'] == 'STOPPED' and 'consecutive' in s['stop']['reason']          # what happened on the GPU
    assert ev.count('ATTEMPT_FAILED') == 3 and 'EXHAUSTED' in ev and s['physical_calls'] == 3
    s, ledger = faithful(tmp_path / 'new', declared_decodes)
    assert s['status'] == 'FINISHED' and s['physical_calls'] == 6 and s['units_done'] == 1
    assert not any(e['event'] in ('ATTEMPT_FAILED', 'EXHAUSTED') for e in ledger.events)


def test_hf_backend_load_command_carries_the_manifest_decodes(tmp_path, monkeypatch):
    manifest = dict(scope_sha256='s', runtime=dict(python_executable='/x/python', worker_module='w'),
                    checkpoints={'Qwen35': dict(header_sha256=['h'])}, decode=dict(reply=REPLY, control=CONTROL),
                    caps=dict(input_cap=12000, backend_cap=16384))
    spec = dict(label='Qwen35', g_id=B.g_id, decode=REPLY)
    seen = {}
    monkeypatch.setattr(BK.subprocess, 'Popen', lambda *a, **k: object())
    be = BK.NAAHFBackend(tmp_path, spec, manifest, tmp_path / 'w', time.monotonic() + 60, guard_bound_s=1,
                         device_guard=lambda **k: None)
    monkeypatch.setattr(be, '_exchange', lambda command, seconds: seen.setdefault('c', command) and dict(loading={}))
    be.load(5)
    assert seen['c']['decodes'] == [CONTROL, REPLY]
    assert all(HW.decode_variant_ok(d, spec['decode']) for d in seen['c']['decodes'])
