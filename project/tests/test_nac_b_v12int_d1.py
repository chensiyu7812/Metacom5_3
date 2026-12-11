"""B9-D1 preparation rules on synthetic items (CPU; no model, no private data): the preregistered first-20 format stop,
no re-issue, upstream blocking of dynamic items, A's dev confirmation binding, and the gold-state -> runtime map."""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))

import d1_diag as D  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import policy as PO  # noqa: E402


class StubItems:
    def __init__(self, n_static=25, n_dyn=25, bad=()):
        self.items, self.bad = [], set(bad)
        for i in range(n_static):
            self.items.append(dict(id=f'X2P.assess|c{i}', task='X2P.assess', order=i, dynamic=False, upstream=None))
        for i in range(n_dyn):
            self.items.append(dict(id=f'X2P.policy|c{i}', task='X2P.policy', order=i, dynamic=True,
                                   upstream=f'X2P.assess|c{i}'))
        self.by_id = {it['id']: it for it in self.items}
        self.by_task = defaultdict(list)
        for it in self.items:
            self.by_task[it['task']].append(it)

    def format_ok(self, it, out, dyn=None):
        return it['id'] not in self.bad

    def build_dynamic(self, it, up):
        return [], {}


def _done(ids, fail=()):
    issued = {D.lid(i): {} for i in ids}
    status = {D.lid(i): ('failed' if i in fail else 'completed') for i in ids}
    outs = {D.lid(i): dict(text='x') for i in ids if i not in fail}
    return issued, status, outs


def test_first_20_probe_then_rest_and_dynamic_waits_for_its_upstream():
    it = StubItems()
    st, el = D.task_states(it, {}, {}, {}, dev_ok=True)
    assert [e['id'] for e in el if e['task'] == 'X2P.assess'] == [f'X2P.assess|c{i}' for i in range(20)]
    assert not [e for e in el if e['task'] == 'X2P.policy']             # no upstream output yet: nothing pre-forged
    issued, status, outs = _done([f'X2P.assess|c{i}' for i in range(20)])
    st, el = D.task_states(it, issued, status, outs, dev_ok=True)
    assert st['X2P.assess']['state'] == 'passed_probe'
    assert sorted(e['id'] for e in el if e['task'] == 'X2P.assess') == sorted(f'X2P.assess|c{i}' for i in range(20, 25))
    assert len([e for e in el if e['task'] == 'X2P.policy']) == 20


def test_format_failure_over_half_of_the_probe_stops_the_task_and_blocks_its_dependants():
    bad = {f'X2P.assess|c{i}' for i in range(11)}                        # 11 / 20 > 50%
    it = StubItems(bad=bad)
    issued, status, outs = _done([f'X2P.assess|c{i}' for i in range(20)])
    st, el = D.task_states(it, issued, status, outs, dev_ok=True)
    assert st['X2P.assess']['state'] == 'stopped_format' and st['X2P.assess']['rate'] == 0.55
    assert not [e for e in el if e['task'] == 'X2P.assess']
    assert st['X2P.policy']['blocked_upstream'] == 5                     # c20..c24 never get an upstream
    it = StubItems(bad={f'X2P.assess|c{i}' for i in range(10)})          # exactly 50% is not > 50%
    st, _ = D.task_states(it, issued, status, outs, dev_ok=True)
    assert st['X2P.assess']['state'] == 'passed_probe'


def test_failed_calls_are_never_reissued_and_count_in_the_error_rate():
    it = StubItems()
    ids = [f'X2P.assess|c{i}' for i in range(20)]
    issued, status, outs = _done(ids, fail={'X2P.assess|c3', 'X2P.assess|c4', 'X2P.assess|c5'})
    st, el = D.task_states(it, issued, status, outs, dev_ok=True)
    assert not {'X2P.assess|c3', 'X2P.policy|c3'} & {e['id'] for e in el}
    assert st['X2P.policy']['blocked_upstream'] == 3
    rate, att = D.error_rate(issued, status)
    assert att == 20 and rate == 0.15 and rate > D.ERROR_STOP


def test_dev_items_wait_for_a_confirmation_bound_to_the_dev_manifest(tmp_path):
    it = StubItems()
    st, el = D.task_states(it, {}, {}, {}, dev_ok=False)
    assert st['X2P.assess']['state'] == 'awaiting_A_confirmation' and not el
    p = tmp_path / 'c.json'
    assert D.a_confirmation(p, 'abc')[0] is False
    p.write_text(json.dumps(dict(dev_manifest_sha256='abc', source_isolation_confirmed=True, purpose_confirmed=True)))
    assert D.a_confirmation(p, 'abc') == (False, 'A confirmation lacks: real_identity_confirmed')
    p.write_text(json.dumps(dict(dev_manifest_sha256='other', source_isolation_confirmed=True, purpose_confirmed=True,
                                 real_identity_confirmed=True)))
    assert D.a_confirmation(p, 'abc')[0] is False
    p.write_text(json.dumps(dict(dev_manifest_sha256='abc', source_isolation_confirmed=True, purpose_confirmed=True,
                                 real_identity_confirmed=True)))
    assert D.a_confirmation(p, 'abc')[0] is True


def test_gold_state_goes_through_the_same_runtime_structures_as_a3_output():
    case = dict(case_id='T1', evidence=[dict(evidence_id='E0', role='user', text='I cannot drive at night.'),
                                        dict(evidence_id='E1', role='assistant', text='Noted.'),
                                        dict(evidence_id='E2', role='user', text='Any evening plan ideas?')],
                gold_state=[dict(kind='goal', proposition='find an evening plan', subject='current user',
                                 epistemic='explicit', evidence_refs=['E2'], scope='', event='', time=''),
                            dict(kind='constraint', proposition='cannot drive at night', subject='current user',
                                 epistemic='explicit', evidence_refs=['E0'], event='night driving', time='now',
                                 scope='this conversation and current task; not persistent identity'),
                            dict(kind='unknown', proposition='budget not stated', subject='unobserved task prerequisites',
                                 epistemic='unknown', evidence_refs=[], scope='', event='', time='')])
    k = D._case_ctx(case, 't')
    claims, fast, dropped = D.gold_state(case, k)
    assert fast['goal'] == 'find an evening plan' and fast['gaps'] == ['budget not stated']
    assert len(claims) == 1 and claims[0]['kind'] == 'constraint' and PO.hard_constraint(claims[0])
    assert dropped['event (no runtime field)'] == 1 and dropped['time (no runtime field)'] == 1
    msgs, notes = D.policy_request(k, claims, fast, [('assistant', 'Suggest a late drive')])
    assert notes[2] == {'S1'}                                            # the constraint is a reliable hard note
    assert 'budget not stated' not in msgs[-1]['content']               # gaps never reach the runtime Policy (5.2)


def test_settlement_lenient_reader_is_diagnostic_only_and_condition_summary_rule():
    import d1_settle as ST
    case = dict(case_id='T2', evidence=[dict(evidence_id='E0', role='user', text='I cannot drive at night.'),
                                        dict(evidence_id='E1', role='assistant', text='Noted.'),
                                        dict(evidence_id='E2', role='user', text='Any evening plan ideas?')])
    k = D._case_ctx(case, 't')
    lab = k['obs'].all_refs[k['unit']['E0']]
    text = ('GOAL: evening plan\n'
            f'CLAIM: user | constraint: driving | cannot drive at night | <explicit> | <turn: {lab}> | <active> | '
            f'"I cannot drive at night."\n'
            f'CLAIM: user | constraint: driving | cannot drive at night | report | {lab} | "I cannot drive at night."')
    env = D.A3.parse(text, k['obs'])
    assert env.state['claims'] == [] and env.state['parser_status'] == 'partial'     # the D1 failure: 0 runtime claims
    sv = ST._salvage(D.A3, D.S, text, k['obs'])
    assert sv['nf'] == {7: 1, 6: 1} and [c['unit'] for c in sv['claims']] == [k['unit']['E0']] * 2
    assert sv['claims'][1]['assertion'] == 'report' and sv['claims'][0]['kind'] == 'constraint'
    need = lambda *st: dict(needs=[dict(relation='needs' if i % 2 else 'limits', status=s) for i, s in enumerate(st)])
    assert ST._cond(need('satisfied', 'violated')) == 'not_met' and ST._cond(need('satisfied')) == 'met'
    assert ST._cond(need('satisfied', 'unknown')) == 'unknown' and ST._cond(dict(needs=[])) is None
