"""CPU tests for the decision-7 semantic runtime (run in the refchecker env: the P parser is the official RefChecker one).
These check plumbing only; they are not evidence of semantic capability."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))
import semver_run as SV  # noqa: E402


def _j(items, disposition='keep', errors=None, missed=None, task='complete', need='applicable'):
    o = dict(items=items, missed=missed or [], need=need, task=task, disposition=disposition, errors=errors or [])
    return 'thinking done\n```json\n' + json.dumps(o) + '\n```'


def test_parse_j_requires_every_item_valid_values_and_located_errors():
    ok = _j([dict(id='C1', support='supported', flags=[], evidence=['x'])])
    assert SV.parse_j(ok, ['C1'], ['1', '2'])[1] == 'ok'
    assert SV.parse_j(ok, ['C1', 'P1'], ['1'])[1] == 'item_ids_mismatch'
    assert SV.parse_j(_j([dict(id='C1', support='maybe', flags=[])]), ['C1'], ['1'])[1] == 'item_values'
    assert SV.parse_j(_j([dict(id='C1', support='supported', flags=[])], disposition='repairable'), ['C1'], ['1'])[1] == 'disposition_without_errors'
    bad = _j([dict(id='C1', support='contradicted', flags=['time_state'])], 'repairable', errors=[dict(sentences=[7], items=['C1'], fix='f')])
    assert SV.parse_j(bad, ['C1'], ['1', '2'])[1] == 'error_sentence_ids'
    assert SV.parse_j('no block', ['C1'], ['1'])[1] == 'no_json_block'


def test_parse_r_revised_or_unrepairable_only():
    assert SV.parse_r('...<revised>New reply.</revised>')[0] == dict(revised='New reply.')
    assert SV.parse_r('<unrepairable reason="no supported version"/>')[0] == dict(unrepairable='no supported version')
    assert SV.parse_r('<revised>  </revised>')[1] == 'no_revised_block'


def test_parse_p_uses_the_official_refchecker_parser_and_counts_dropped_lines():
    from refchecker.extractor import LLMExtractor
    ex = LLMExtractor(claim_format='subsentence', model='x')
    prem, st, dropped = SV.parse_p(ex, 'The user ran a marathon last month. [2]\nThe user has a sister. [9]\nThe user paints walls.', ['1', '2'])
    assert st == 'ok' and prem == [dict(text='The user ran a marathon last month.', sentences=['2'])] and dropped == 2
    assert SV.parse_p(ex, 'None', ['1'])[:2] == ([], 'none')


def _unit(identical=False, lexical='held', original=True, repair_from=None):
    sides = {s: dict(doc=f'doc-{s}' if not identical else 'doc', doc_sha256=f'h-{s}' if not identical else 'h') for s in ('G1', 'Gclean')}
    return dict(example_id='x', sides=sides, identical=identical, lexical=lexical, original=original, target_sha256='t', repair_from=repair_from)


def _merge(tmp_path, unit, e, p, js, m):
    for n, rows in (('u', [unit]), ('e', [e]), ('p', [p]), ('j', js), ('m', m)):
        (tmp_path / f'{n}.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    SV.cmd_merge(type('A', (), dict(units=tmp_path / 'u.jsonl', e_in=tmp_path / 'e.jsonl', p_in=tmp_path / 'p.jsonl', j_in=tmp_path / 'j.jsonl',
                                    m_in=tmp_path / 'm.jsonl', out=tmp_path / 'out.jsonl', repair_ids_out=None)))
    return json.loads((tmp_path / 'out.jsonl').read_text())['disposition']


def _jrow(side, support='supported', flags=(), disposition='keep', errors=None, missed=None):
    return dict(key=f'x|{side}', example_id='x', side=side, status='ok',
                judgement=dict(items=[dict(id='C1', support=support, flags=list(flags))], missed=missed or [], need='applicable',
                               task='complete', disposition=disposition, errors=errors or []))


E = dict(key='x', status='ok', claims=[dict(text='The user likes tea.', sentences=['1'])])
P = dict(key='x', status='none', premises=[])


def test_merge_needs_both_signals_and_lets_the_teacher_decide_conflicts(tmp_path):
    m_ok = [dict(doc_sha256=f'h-{s}', claim='The user likes tea.', p_yes=.9, status='ok') for s in ('G1', 'Gclean')]
    assert _merge(tmp_path, _unit(), E, P, [_jrow('G1'), _jrow('Gclean')], m_ok) == 'restore'
    assert _merge(tmp_path, _unit(lexical='kept'), E, P, [_jrow('G1'), _jrow('Gclean')], m_ok) == 'keep'
    m_low = [dict(m_ok[0]), dict(m_ok[1], p_yes=.2)]
    assert _merge(tmp_path, _unit(), E, P, [_jrow('G1'), _jrow('Gclean')], m_low) == 'unknown_disagreement'
    err = [dict(sentences=['1'], items=['C1'], fix='tea -> coffee')]
    js = [_jrow('G1', 'contradicted', disposition='repairable', errors=err), _jrow('Gclean', 'contradicted', disposition='repairable', errors=err)]
    assert _merge(tmp_path, _unit(), E, P, js, m_ok) == 'repair_candidate'
    js = [_jrow('G1', 'supported', flags=['time_state'], disposition='repairable', errors=err), _jrow('Gclean')]
    assert _merge(tmp_path, _unit(), E, P, js, m_ok) == 'state_divergent'
    assert _merge(tmp_path, _unit(original=False, repair_from='conditional_candidate'), E, P, [_jrow('G1'), _jrow('Gclean')], m_ok) == 'conditional'
    # a repaired target that still fails on both sides is never repaired again
    js_bad = [_jrow(s, 'contradicted', disposition='repairable', errors=err) for s in ('G1', 'Gclean')]
    assert _merge(tmp_path, _unit(original=False, repair_from='repair_candidate'), E, P, js_bad, m_ok) == 'unknown'


def test_identical_inputs_are_judged_once_and_reused(tmp_path):
    m = [dict(doc_sha256='h', claim='The user likes tea.', p_yes=.9, status='ok')]
    assert _merge(tmp_path, _unit(identical=True), E, P, [_jrow('G1')], m) == 'restore'


def test_missed_personal_fact_must_be_supported_by_minicheck(tmp_path):
    m = [dict(doc_sha256=f'h-{s}', claim='The user likes tea.', p_yes=.9, status='ok') for s in ('G1', 'Gclean')]
    js = [_jrow(s, missed=[dict(text='The user has a dog.', sentences=['1'])]) for s in ('G1', 'Gclean')]
    assert _merge(tmp_path, _unit(), E, P, js, m) == 'unknown'


class _StubTeacher:
    np = 2

    def __init__(self, replies):
        self.replies = list(replies)

    def chat(self, messages, **kw):
        c, fin = self.replies.pop(0)
        return dict(choices=[dict(message=dict(content=c, reasoning_content='r'), finish_reason=fin)],
                    usage=dict(prompt_tokens=10, completion_tokens=5), timings=dict(cache_n=0, prompt_ms=1., predicted_ms=1.))


def _runner(tmp_path, replies, deadline=1e12):
    SV.IDENT.clear(); SV.IDENT.update(teacher=dict(weights={'Qwen3.5-27B-Q4_K_M.gguf': dict(sha256='g')}))
    return SV.Runner(_StubTeacher(replies), SV.Ledger(tmp_path / 'L.jsonl'), deadline=deadline, drain_s=0., timeout=5)


def test_truncation_gets_one_retry_then_stays_a_failure(tmp_path):
    r = _runner(tmp_path, [('x', 'length'), ('<revised>a</revised>', 'stop')]).call('k', 'R', [], thinking=True, parse=SV.parse_r)
    assert r['status'] == 'ok' and r['parsed'] == dict(revised='a')
    r = _runner(tmp_path, [('x', 'length'), ('y', 'length')]).call('k', 'R', [], thinking=True, parse=SV.parse_r)
    assert r['status'] == 'truncated'
    ev = [json.loads(l) for l in (tmp_path / 'L.jsonl').read_text().splitlines()]
    assert all(b['prev'] == a['event_sha256'] for a, b in zip(ev, ev[1:]))


def test_stage_cap_drain_stops_submitting(tmp_path):
    r = _runner(tmp_path, [], deadline=time.monotonic() - 1).call('k', 'J', [], thinking=True, parse=SV.parse_r)
    assert r['status'] == 'not_executed'


def test_approval_binds_stage_identity_prompts_scope_and_pool(tmp_path, monkeypatch):
    ident = tmp_path / 'ID.json'; ident.write_text('{}'); monkeypatch.setattr(SV, 'IDENTITY', ident)
    rec = tmp_path / 'REC.json'; rec.write_text(json.dumps(dict(verbatim_sha256='v')))
    binds = dict(identity_sha256=SV.sha_file(ident), prompts_manifest_sha256=SV.prompts_manifest(), scope_sha256='s',
                 pool_G1_sha256='a', pool_Gclean_sha256='b')
    ap = dict(protocol=SV.APPROVAL_PROTOCOL, authorized=True, stage=1, stage_cap_gpu_s=8000, gpu_index=1, binds=binds,
              researcher_evidence=dict(record=str(rec), verbatim_sha256='v'))
    p = tmp_path / 'AP.json'; p.write_text(json.dumps(ap))
    assert SV.approval_check(p, stage=1, scope_sha='s', pool=dict(G1='a', Gclean='b'), gpu=1)
    with pytest.raises(SV.ContractError):
        SV.approval_check(p, stage=2, scope_sha='s', pool=dict(G1='a', Gclean='b'), gpu=1)
    with pytest.raises(SV.ContractError):
        SV.approval_check(p, stage=1, scope_sha='other', pool=dict(G1='a', Gclean='b'), gpu=1)
