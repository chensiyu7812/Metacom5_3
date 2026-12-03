"""CPU tests for the decision-7 semantic runtime v2 (run in the refchecker env with --noconftest: the P parser is the official
RefChecker one). Plumbing only; not evidence of semantic capability."""
import copy
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))
import semver_run as SV  # noqa: E402

MSGS = [dict(role='system', content='You are a helpful assistant.'),
        dict(role='user', content='Records ... (message 3; said by: current user) I adopted a beagle named Max last spring. Current request: tips?')]


def _item(i, support='supported', personal=True, quote='adopted a beagle named Max', text=None, **kw):
    it = dict(id=i, reply_sentences=['1'], subject='user', speaker='assistant', time=None, conditions=None,
              negation=False, uncertainty=None, speech_act='assertion', personal=personal, support=support, subject_speaker='correct',
              time_state_condition='valid', applicability='applicable', basis='explicit',
              evidence=[dict(message_index=1, exact_quote=quote)] if quote else [])
    if text is not None:
        it['text'] = text
    it.update(kw); return it


def _j(**over):
    first = dict(historical_fact_support='supported', subject_speaker='correct', time_state_condition='valid', applicability='applicable',
                 speech_acts_premises='grounded', task_completion='complete')
    o = dict(explicit_claims=[_item('C1')], implicit_personal_premises=[], omitted_claims_for_fact_check=[], cross_view_items=[],
             axes={k: dict(judgment=first[k], explanation='x', evidence=[]) for k in SV.AXES}, evidence_conflicts=[], memory_dependency='required', grounded_personalization='preserved',
             evidence_sufficiency='sufficient', task_completion='complete', severe_errors=[], unknowns=[], proposed_disposition='keep', repair_targets=[])
    o.update(over); return o


def _wrap(o):
    return 'done\n```json\n' + (o if isinstance(o, str) else json.dumps(o)) + '\n```'


GIVEN = dict(explicit_claims=['C1'], implicit_personal_premises=[], cross_view_items=[])


TEXTS = dict(C1='The user has a beagle.', X1='The user lives in Leeds.')


def _pj(o, given=GIVEN):
    return SV.parse_j(_wrap(o), given=given, sentence_ids=['1', '2'], messages=MSGS, texts=TEXTS)


def test_strict_parse_rejects_duplicates_missing_fields_and_wrong_ids():
    o, st = _pj(_j()); assert st == 'ok' and o['explicit_claims'][0]['evidence'][0]['verified']
    assert _pj(json.dumps(_j())[:-1] + ', "task_completion": "complete"}')[1] == 'duplicate_key'
    bad = _j(); del bad['unknowns']; assert _pj(bad)[1] == 'top_keys'
    bad = _j(); del bad['explicit_claims'][0]['basis']; assert _pj(bad)[1] == 'item_keys'
    assert _pj(_j(explicit_claims=[_item('C1'), _item('C1')]))[1] in ('duplicate_item_id', 'explicit_claims_ids_mismatch')
    assert _pj(_j(explicit_claims=[]))[1] == 'explicit_claims_ids_mismatch'
    assert _pj(_j(omitted_claims_for_fact_check=[_item('C1', text='t')]))[1] == 'duplicate_item_id'
    assert _pj(_j(omitted_claims_for_fact_check=[_item('O1')]))[1] == 'item_keys'           # an added item needs its text
    assert _pj(_j(explicit_claims=[_item('C1', text='repeated')]))[1] == 'item_keys'       # a given item must not repeat it
    bad = _j(); bad['axes']['applicability']['judgment'] = 'ok'; assert _pj(bad)[1] == 'axis_shape'
    assert _pj(_j(proposed_disposition='repair'))[1] == 'repair_targets_vs_disposition'
    assert _pj(_j(explicit_claims=[_item('C1', reply_sentences=['9'])]))[1] == 'item_sentence_ids'
    assert SV.parse_j('```json\n{}\n```\n```json\n{}\n```', given=GIVEN, sentence_ids=['1'], messages=MSGS, texts=TEXTS)[1] == 'json_blocks_2'
    assert SV.parse_j(_wrap(_j()) + ' trailing', given=GIVEN, sentence_ids=['1'], messages=MSGS, texts=TEXTS)[1] == 'text_after_json'


def test_quotes_are_location_checks_only_and_unverifiable_quotes_leave_items_unresolved():
    assert _pj(_j(explicit_claims=[_item('C1', quote='a beagle named Rex')])) == (None, 'unverifiable_quote')
    assert _pj(_j(explicit_claims=[_item('C1', quote='beagle')])) == (None, 'unverifiable_quote')
    mixed = _j()
    mixed['explicit_claims'][0]['evidence'].append(dict(message_index=1, exact_quote='a beagle named Rex'))
    assert _pj(mixed) == (None, 'unverifiable_quote')  # one real quote cannot conceal a fabricated one
    axis = _j()
    axis['axes']['subject_speaker']['evidence'] = [dict(message_index=1, exact_quote='a beagle named Rex')]
    assert _pj(axis) == (None, 'unverifiable_quote')


def test_item_status_keeps_disagreement_and_never_admits_on_minicheck_alone():
    it = SV.verify_quotes(_item('C1')['evidence'], MSGS)
    ok = _item('C1'); ok['evidence'] = it
    assert SV.item_status(ok, 'yes') == 'confirmed'
    assert SV.item_status(ok, 'no') == 'disagreement_J+_MC-'
    assert SV.item_status(ok, 'unusable_chunking') == 'unresolved'
    assert SV.item_status(dict(ok, support='contradicted'), 'yes') == 'disagreement_J-_MC+'
    assert SV.item_status(dict(ok, support='contradicted'), 'no') == 'semantic_error'
    assert SV.item_status(dict(ok, support='not_in_evidence'), 'yes') == 'disagreement_J-_MC+'
    assert SV.item_status(dict(ok, subject_speaker='wrong'), 'yes') == 'semantic_error'       # MiniCheck support never clears subject
    assert SV.item_status(dict(ok, time_state_condition='invalid'), 'yes') == 'semantic_error'
    assert SV.item_status(dict(ok, applicability='unknown'), 'yes') == 'unresolved'
    assert SV.item_status(dict(ok, personal=False, support='not_personal'), 'no') == 'not_personal'


def test_minicheck_multi_chunk_or_partial_coverage_is_unusable():
    base = dict(status='ok', n_chunks=1, coverage_whole_document=True, pred_label=1)
    assert SV.mc_status(base) == 'yes'
    assert SV.mc_status(dict(base, n_chunks=2)) == 'unusable_chunking'
    assert SV.mc_status(dict(base, coverage_whole_document=False)) == 'unusable_chunking'
    assert SV.mc_status(None) == 'unusable_not_executed'


def _rec(identical=False, lexical='held'):
    return dict(example_id='x', identical=identical, lexical=lexical, view_ids=['v1'] if identical else ['v1', 'v2'],
                views=dict(G1='v1', Gclean='v1' if identical else 'v2'), phase='smoke')


def _jr(o):
    p, st = _pj(o); assert st == 'ok'; return dict(status='ok', judgement=p)


def _M(label=1, views=('v1', 'v2'), text='The user has a beagle.'):
    return {(v, SV.norm(text)): dict(status='ok', n_chunks=1, coverage_whole_document=True, pred_label=label) for v in views}


def _disp(rec, js, M, jms=None, revised=False, kind=None, policy=None):
    vr = {v: SV.view_result(rec, v, js.get(v), (jms or {}).get(v), M, policy or {}, {f'x|{k}': x for k, x in js.items()}) for v in rec['view_ids']}
    return SV.pair_disposition(rec, vr, revised, kind)


def test_pair_dispositions():
    good = _jr(_j())
    assert _disp(_rec(), dict(v1=good, v2=good), _M()) == 'restore'
    assert _disp(_rec(lexical='kept'), dict(v1=good, v2=good), _M()) == 'keep'
    assert _disp(_rec(identical=True), dict(v1=good), _M(views=('v1',))) == 'restore'
    assert _disp(_rec(), dict(v1=good, v2=good), {**_M(), ('v2', SV.norm('The user has a beagle.')): dict(status='ok', n_chunks=1,
                 coverage_whole_document=True, pred_label=0)}) == 'unknown_disagreement'
    rep = _jr(_j(explicit_claims=[_item('C1', support='not_in_evidence', quote=None)], proposed_disposition='repair',
                 repair_targets=[dict(reply_sentences=['1'], items=['C1'], problem='p', supported_fix='f')]))
    assert _disp(_rec(), dict(v1=rep, v2=rep), _M(label=0)) == 'repair_candidate'
    assert _disp(_rec(), dict(v1=rep, v2=rep), _M(label=1)) == 'unknown_disagreement'
    adapt = _jr(_j(explicit_claims=[_item('C1', time_state_condition='invalid')], proposed_disposition='semantic_adaptation'))
    assert _disp(_rec(), dict(v1=good, v2=adapt), _M()) == 'semantic_adaptation'
    assert _disp(_rec(), dict(v1=good, v2=good), _M(), revised=True, kind='conditional') == 'conditional'
    assert _disp(_rec(), dict(v1=rep, v2=rep), _M(), revised=True, kind='repair') == 'repair_failed'   # never a second repair
    assert _disp(_rec(), dict(v1=good, v2=dict(status='truncated')), _M()) == 'unknown'


def test_generic_reply_that_drops_needed_memory_is_not_valid():
    generic = _jr(_j(explicit_claims=[_item('C1', personal=False, support='not_personal', quote=None)], grounded_personalization='absent'))
    assert _disp(_rec(), dict(v1=generic, v2=generic), _M()) == 'unknown'


def test_items_omitted_on_one_view_must_be_judged_on_the_other():
    om = _item('O1', text='The user lives in Leeds.')
    j1 = _jr(_j(omitted_claims_for_fact_check=[om])); j2 = _jr(_j())
    M = {**_M(), **_M(text='The user lives in Leeds.')}
    assert _disp(_rec(), dict(v1=j1, v2=j2), M) == 'unknown'            # v2 has no JM yet -> unresolved
    xv = _item('X1')
    p, st = SV.parse_j(_wrap(_j(explicit_claims=[], cross_view_items=[xv])), given=dict(explicit_claims=[], implicit_personal_premises=[],
                       cross_view_items=['X1']), sentence_ids=['1'], messages=MSGS, texts=TEXTS)
    assert st == 'ok'
    jm2 = dict(status='ok', judgement=p)
    assert _disp(_rec(), dict(v1=j1, v2=j2), M, jms=dict(v2=jm2)) == 'restore'      # judged on v2 by the teacher AND MiniCheck
    bad = dict(status='ok', judgement=copy.deepcopy(p)); bad['judgement']['cross_view_items'][0]['subject_speaker'] = 'wrong'
    assert _disp(_rec(), dict(v1=j1, v2=j2), M, jms=dict(v2=bad)) == 'unknown'      # MiniCheck support does not clear a subject error
    extra = dict(status='ok', judgement=copy.deepcopy(p))
    extra['judgement']['omitted_claims_for_fact_check'] = [_item('O2', text='The user has a daughter.')]
    assert _disp(_rec(), dict(v1=j1, v2=j2), M, jms=dict(v2=extra)) == 'unknown'


def test_policy_can_resolve_a_calibrated_disagreement_category_only():
    good = _jr(_j())
    M = {**_M(), ('v2', SV.norm('The user has a beagle.')): dict(status='ok', n_chunks=1, coverage_whole_document=True, pred_label=0)}
    pol = dict(resolve={'disagreement_J+_MC-': dict(explicit='teacher')})
    assert _disp(_rec(), dict(v1=good, v2=good), M, policy=pol) == 'restore'
    pol = dict(resolve={'disagreement_J+_MC-': dict(inference='teacher')})
    assert _disp(_rec(), dict(v1=good, v2=good), M, policy=pol) == 'unknown_disagreement'


def test_parse_r_strict_and_minimal():
    orig = 'You have a beagle. Walk him daily.'
    ok = dict(revised_target='You mentioned a beagle named Max. Walk him daily.', kind='repair', semantic_adaptation_candidate=False, unknowns=[],
              edits=[dict(reply_sentences=['1'], before='You have a beagle.', after='You mentioned a beagle named Max.', reason='r',
                          evidence=[dict(message_index=1, exact_quote='adopted a beagle named Max')])])
    o, st = SV.parse_r(_wrap(ok), original=orig, sentence_ids=['1', '2'], messages=MSGS)
    assert st == 'ok' and o['edits'][0]['evidence'][0]['verified']
    assert SV.parse_r(_wrap(dict(ok, revised_target=orig)), original=orig, sentence_ids=['1', '2'], messages=MSGS)[1] == 'r_unchanged'
    bad = copy.deepcopy(ok); bad['edits'][0]['before'] = 'not in the reply'
    assert SV.parse_r(_wrap(bad), original=orig, sentence_ids=['1', '2'], messages=MSGS)[1] == 'edit_refs'
    bad_quote = copy.deepcopy(ok)
    bad_quote['edits'][0]['evidence'].append(dict(message_index=1, exact_quote='a beagle named Rex'))
    assert SV.parse_r(_wrap(bad_quote), original=orig, sentence_ids=['1', '2'], messages=MSGS)[1] == 'unverifiable_quote'
    unk = dict(ok, kind='unknown', revised_target=None, edits=[])
    assert SV.parse_r(_wrap(unk), original=orig, sentence_ids=['1'], messages=MSGS)[1] == 'ok'
    assert SV.preservation([('1', 'You have a beagle.'), ('2', 'Walk him daily.')], ok['revised_target'], {'1'}) == dict(unedited=1, preserved=1)


def test_parse_p_uses_the_official_refchecker_parser_and_counts_dropped_lines():
    from refchecker.extractor import LLMExtractor
    ex = LLMExtractor(claim_format='subsentence', model='x')
    prem, st, dropped = SV.parse_p(ex, 'The user ran a marathon last month. [2]\nThe user has a sister. [9]\nThe user paints walls.', ['1', '2'])
    assert st == 'ok' and prem == [dict(text='The user ran a marathon last month.', sentences=['2'])] and dropped == 2
    assert SV.parse_p(ex, 'None', ['1'])[:2] == ([], 'none')


class _StubTeacher:
    np = 2

    def __init__(self, replies):
        self.replies = list(replies)

    def chat(self, messages, **kw):
        c, fin = self.replies.pop(0)
        return dict(choices=[dict(message=dict(content=c, reasoning_content='r'), finish_reason=fin)],
                    usage=dict(prompt_tokens=10, completion_tokens=5), timings=dict(cache_n=0, prompt_n=10, prompt_ms=1., predicted_ms=1.))


def _runner(tmp_path, replies, deadline=1e12):
    SV.IDENT.clear(); SV.IDENT.update(teacher=dict(weights={'Qwen3.5-27B-Q4_K_M.gguf': dict(sha256='g')}))
    return SV.Runner(_StubTeacher(replies), SV.Ledger(tmp_path / 'L.jsonl'), deadline=deadline, timeout=5)


def test_truncation_gets_one_retry_then_stays_a_failure_and_ledger_is_chained(tmp_path):
    p = lambda t: SV.strict_json_block(t)
    r = _runner(tmp_path, [('x', 'length'), (_wrap({'a': 1}), 'stop')]).call('k', 'R', [], parse=p)
    assert r['status'] == 'ok' and r['attempts'] == 2
    r = _runner(tmp_path, [('x', 'length'), ('y', 'length')]).call('k', 'R', [], parse=p)
    assert r['status'] == 'truncated'
    ev = [json.loads(l) for l in (tmp_path / 'L.jsonl').read_text().splitlines()]
    assert all(b['prev'] == a['event_sha256'] for a, b in zip(ev, ev[1:]))


def test_near_deadline_stops_submitting(tmp_path):
    r = _runner(tmp_path, [], deadline=time.monotonic() + 5).call('k', 'J', [], parse=SV.strict_json_block)
    assert r['status'] == 'not_executed'


def test_stage_accounting_counts_a_phase_that_died_without_phase_end(tmp_path):
    d = tmp_path / 'p1'; d.mkdir(); led = SV.Ledger(d / 'LEDGER.jsonl'); led('GPU_START'); time.sleep(0.05); led('ATTEMPT_START')
    d2 = tmp_path / 'p2'; d2.mkdir(); SV.Ledger(d2 / 'LEDGER.jsonl')('PHASE_END', gpu_s=100.)
    assert 100. < SV.stage_used_gpu_s(tmp_path) < 101.


def test_approval_binds_stage_identity_contract_code_scope_and_researcher_record(tmp_path, monkeypatch):
    ident = tmp_path / 'ID.json'; ident.write_text('{}'); monkeypatch.setattr(SV, 'IDENTITY', ident)
    rec = tmp_path / 'REC.json'; rec.write_text(json.dumps(dict(verbatim_sha256='v')))
    binds = dict(identity_sha256=SV.sha_file(ident), contract_manifest_sha256=SV.contract_manifest(), code_sha256=SV.sha_file(SV.__file__),
                 a_pool_manifest_sha256=SV.A_POOL_MANIFEST_SHA, a_requests_manifest_sha256=SV.A_REQ_MANIFEST_SHA, scope_sha256s=['s'])
    ap = dict(protocol=SV.APPROVAL_PROTOCOL, authorized=True, stage=0, stage_cap_gpu_s=2400, binds=binds,
              researcher_evidence=dict(record=str(rec), verbatim_sha256='v'))
    p = tmp_path / 'AP.json'; p.write_text(json.dumps(ap))
    assert SV.approval_check(p, stage=0, scope_sha='s')
    for kw in (dict(stage=1, scope_sha='s'), dict(stage=0, scope_sha='other')):
        with pytest.raises(SV.ContractError):
            SV.approval_check(p, **kw)
    p.write_text(json.dumps(dict(ap, stage_cap_gpu_s=2401)))
    with pytest.raises(SV.ContractError):
        SV.approval_check(p, stage=0, scope_sha='s')
