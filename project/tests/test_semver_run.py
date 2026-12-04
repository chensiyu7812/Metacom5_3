"""CPU tests for the decision-7 semantic runtime v3 (refchecker env, --noconftest; the P parser is the official RefChecker one).
Plumbing only; not evidence of semantic capability."""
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
TEXTS = dict(C1='The user has a beagle.', X1='The user lives in Leeds.')
EV = [dict(message_index=1, quote='adopted a beagle named Max')]


def _it(i, status='supported', errors=(), ev=EV):
    return dict(id=i, status=status, errors=list(errors), evidence=copy.deepcopy(list(ev)))


def _j(**over):
    o = dict(items=[_it('C1')], missed=[], axes=dict(historical_fact_support='supported', subject_speaker='correct', time_state_condition='valid',
             applicability='applicable', speech_acts_premises='grounded', task_completion='complete'),
             memory_dependency='required', grounded_personalization='preserved', evidence_sufficiency='sufficient', disposition='keep',
             severe_errors=[], repair_basis=[])
    o.update(over); return o


def _pj(o, ids=('C1',), allow_missed=True):
    return SV.parse_j3(json.dumps(o) if isinstance(o, dict) else o, item_ids=list(ids), texts=TEXTS, sentence_ids=['1', '2'], messages=MSGS,
                       allow_missed=allow_missed)


def test_schema_constrains_ids_sentences_and_message_indexes():
    s = SV.j_schema(['C1', 'P1'], ['1', '2'], 2)
    assert s['properties']['items']['minItems'] == s['properties']['items']['maxItems'] == 2
    assert s['properties']['items']['items']['properties']['id']['enum'] == ['C1', 'P1']
    assert s['properties']['missed']['items']['properties']['reply_sentences']['items']['enum'] == ['1', '2']
    ev = s['properties']['items']['items']['properties']['evidence']['items']['properties']
    assert ev['message_index']['enum'] == [0, 1] and ev['quote']['maxLength'] == 160
    assert SV.j_schema(['X1'], ['1'], 2, allow_missed=False)['properties']['missed']['maxItems'] == 0
    assert all(x['additionalProperties'] is False for x in (s, s['properties']['axes']))


def test_strict_parse_rejects_duplicates_missing_ids_and_inconsistent_disposition():
    o, st = _pj(_j()); assert st == 'ok' and o['items'][0]['text'] == TEXTS['C1'] and o['items'][0]['evidence'][0]['verified']
    assert _pj(json.dumps(_j())[:-1] + ', "disposition": "keep"}')[1] == 'duplicate_key'
    assert _pj(_j(items=[_it('C1'), _it('C1')]), ids=('C1',))[1] == 'duplicate_or_missing_item_id'
    assert _pj(_j(items=[]))[1] == 'duplicate_or_missing_item_id'
    assert _pj(_j(disposition='repair'))[1] == 'repair_basis_vs_disposition'
    bad = _j(); del bad['axes']['speech_acts_premises']; assert _pj(bad)[1] == 'axes'
    assert _pj(_j(missed=[dict(text='The user lives in Leeds.', reply_sentences=['9'], kind='implicit_premise', status='supported', errors=[], evidence=[])]))[1] == 'missed_sentence_ids'
    assert _pj(_j(missed=[dict(text='The user lives in Leeds.', reply_sentences=['1'], kind='implicit_premise', status='unknown', errors=[], evidence=[])]),
               allow_missed=False)[1] == 'missed_not_allowed'
    assert SV.strict_json('```json\n{}\n```\n```json\n{}\n```')[1] == 'json_blocks_2'
    assert SV.strict_json('{"a": 1}')[0] == {'a': 1}


def test_quotes_are_location_checks_only():
    o, _ = _pj(_j(items=[_it('C1', ev=[dict(message_index=1, quote='a beagle named Rex')])]))
    assert not o['items'][0]['evidence'][0]['verified'] and SV.item_status(o['items'][0], 'yes') == 'unresolved'
    o, _ = _pj(_j(items=[_it('C1', ev=[dict(message_index=1, quote='beagle')])]))
    assert not o['items'][0]['evidence'][0]['verified']


def _ok(it):
    it = copy.deepcopy(it); it['evidence'] = SV.verify_quotes(it['evidence'], MSGS); it['text'] = TEXTS.get(it['id'], 'x'); return it


def test_item_status_keeps_disagreement_and_never_admits_on_minicheck_alone():
    ok = _ok(_it('C1'))
    assert SV.item_status(ok, 'yes') == 'confirmed'
    assert SV.item_status(ok, 'no') == 'disagreement_J+_MC-'
    assert SV.item_status(ok, 'unusable_chunking') == 'unresolved'
    assert SV.item_status(dict(ok, status='contradicted'), 'yes') == 'disagreement_J-_MC+'
    assert SV.item_status(dict(ok, status='contradicted'), 'no') == 'semantic_error'
    assert SV.item_status(dict(ok, errors=['wrong_subject']), 'yes') == 'semantic_error'
    assert SV.item_status(dict(ok, status='not_personal', errors=['not_applicable']), 'yes') == 'semantic_error'
    assert SV.item_status(dict(ok, status='not_personal'), 'no') == 'not_personal'
    assert SV.item_status(dict(ok, status='unknown'), 'yes') == 'unresolved'


def test_minicheck_multi_chunk_or_partial_coverage_is_unusable():
    base = dict(status='ok', n_chunks=1, coverage_whole_document=True, pred_label=1)
    assert SV.mc_status(base) == 'yes'
    assert SV.mc_status(dict(base, n_chunks=2)) == 'unusable_chunking'
    assert SV.mc_status(dict(base, coverage_whole_document=False)) == 'unusable_chunking'
    assert SV.mc_status(None) == 'unusable_not_executed'


def _rec(identical=False, lexical='held'):
    return dict(example_id='x', identical=identical, lexical=lexical, view_ids=['v1'] if identical else ['v1', 'v2'],
                views=dict(G1='v1', Gclean='v1' if identical else 'v2'), phase='smoke')


def _jr(o, ids=('C1',), allow_missed=True):
    p, st = _pj(o, ids, allow_missed); assert st == 'ok', st; return dict(status='ok', judgement=p)


def _M(label=1, views=('v1', 'v2'), text='The user has a beagle.'):
    return {(v, SV.norm(text)): dict(status='ok', n_chunks=1, coverage_whole_document=True, pred_label=label) for v in views}


def _disp(rec, js, M, jms=None, revised=False, kind=None, policy=None):
    Jall = {f'x|{k}': x for k, x in js.items()}
    vr = {v: SV.view_result(rec, v, js.get(v), (jms or {}).get(v), M, policy or {}, Jall) for v in rec['view_ids']}
    return SV.pair_disposition(rec, vr, revised, kind)


BASIS = [dict(reply_sentences=['1'], problem='unsupported_personal_fact', fix='say the user mentioned a dog')]


def test_pair_dispositions():
    good = _jr(_j())
    assert _disp(_rec(), dict(v1=good, v2=good), _M()) == 'restore'
    assert _disp(_rec(lexical='kept'), dict(v1=good, v2=good), _M()) == 'keep'
    assert _disp(_rec(identical=True), dict(v1=good), _M(views=('v1',))) == 'restore'
    assert _disp(_rec(), dict(v1=good, v2=good), {**_M(), **_M(0, views=('v2',))}) == 'unknown_disagreement'
    rep = _jr(_j(items=[_it('C1', status='not_in_evidence', ev=[])], disposition='repair', repair_basis=BASIS))
    assert _disp(_rec(), dict(v1=rep, v2=rep), _M()) == 'repair_candidate'
    adapt = _jr(_j(items=[_it('C1', errors=['time_state'])], disposition='semantic_adaptation'))
    assert _disp(_rec(), dict(v1=good, v2=adapt), _M()) == 'semantic_adaptation'
    assert _disp(_rec(), dict(v1=good, v2=good), _M(), revised=True, kind='conditional') == 'conditional'
    assert _disp(_rec(), dict(v1=rep, v2=rep), _M(), revised=True, kind='repair') == 'repair_failed'   # never a second repair
    assert _disp(_rec(), dict(v1=good, v2=dict(status='truncated')), _M()) == 'unknown'


def test_generic_reply_that_drops_needed_memory_is_not_valid():
    generic = _jr(_j(items=[_it('C1', status='not_personal', ev=[])], grounded_personalization='absent'))
    assert _disp(_rec(), dict(v1=generic, v2=generic), _M()) == 'unknown'


def test_items_missed_on_one_view_must_be_judged_on_the_other():
    miss = dict(text='The user lives in Leeds.', reply_sentences=['1'], kind='implicit_premise', status='supported', errors=[], evidence=EV)
    j1 = _jr(_j(missed=[miss])); j2 = _jr(_j())
    M = {**_M(), **_M(text='The user lives in Leeds.')}
    assert _disp(_rec(), dict(v1=j1, v2=j2), M) == 'unknown'             # v2 has no JM yet -> unresolved
    jm2 = _jr(_j(items=[_it('X1')]), ids=('X1',), allow_missed=False)
    assert _disp(_rec(), dict(v1=j1, v2=j2), M, jms=dict(v2=jm2)) == 'restore'
    bad = _jr(_j(items=[_it('X1', errors=['wrong_subject'])]), ids=('X1',), allow_missed=False)
    assert _disp(_rec(), dict(v1=j1, v2=j2), M, jms=dict(v2=bad)) == 'unknown'


def test_policy_can_resolve_a_calibrated_disagreement_category_only():
    good = _jr(_j()); M = {**_M(), **_M(0, views=('v2',))}
    assert _disp(_rec(), dict(v1=good, v2=good), M, policy=dict(resolve={'disagreement_J+_MC-': dict(C='teacher')})) == 'restore'
    assert _disp(_rec(), dict(v1=good, v2=good), M, policy=dict(resolve={'disagreement_J+_MC-': dict(P='teacher')})) == 'unknown_disagreement'


def test_parse_r3_program_attaches_before_and_checks_minimality():
    sents = [('1', 'You have a beagle.'), ('2', 'Walk him daily.')]
    ok = dict(kind='repair', revised_target='You mentioned a beagle named Max. Walk him daily.', semantic_adaptation_candidate=False,
              edits=[dict(reply_sentences=['1'], after='You mentioned a beagle named Max.', problem='unsupported_personal_fact', evidence=EV)])
    o, st = SV.parse_r3(json.dumps(ok), original_sents=sents, messages=MSGS)
    assert st == 'ok' and o['edits'][0]['before'] == 'You have a beagle.' and o['edits'][0]['evidence'][0]['verified']
    assert o['preservation'] == dict(unedited=1, preserved=1)
    assert SV.parse_r3(json.dumps(dict(ok, revised_target='You have a beagle. Walk him daily.')), original_sents=sents, messages=MSGS)[1] == 'r_unchanged'
    bad = copy.deepcopy(ok); bad['edits'][0]['reply_sentences'] = ['7']
    assert SV.parse_r3(json.dumps(bad), original_sents=sents, messages=MSGS)[1] == 'edit_refs'
    assert SV.parse_r3(json.dumps(dict(ok, kind='unknown', revised_target=None, edits=[])), original_sents=sents, messages=MSGS)[1] == 'ok'


def test_parse_p_uses_the_official_refchecker_parser_and_counts_dropped_lines():
    from refchecker.extractor import LLMExtractor
    ex = LLMExtractor(claim_format='subsentence', model='x')
    prem, st, dropped = SV.parse_p(ex, 'The user ran a marathon last month. [2]\nThe user has a sister. [9]\nThe user paints walls.', ['1', '2'])
    assert st == 'ok' and prem == [dict(text='The user ran a marathon last month.', sentences=['2'])] and dropped == 2
    assert SV.parse_p(ex, 'None', ['1'])[:2] == ([], 'none')


class _StubEngine:
    np = 2
    name = 'stub'

    def __init__(self, replies):
        self.replies = list(replies)

    def chat(self, messages, **kw):
        c, fin = self.replies.pop(0)
        return dict(content=c, reasoning='r', finish=fin, prompt_tokens=10, completion_tokens=5)


def _runner(tmp_path, replies, deadline=1e12):
    return SV.Runner(_StubEngine(replies), SV.Ledger(tmp_path / 'L.jsonl'), deadline=deadline, timeout=5, identity=dict(x=1))


def test_truncation_gets_one_retry_then_stays_a_failure_and_ledger_is_chained(tmp_path):
    r = _runner(tmp_path, [('x', 'length'), ('{"a": 1}', 'stop')]).call('k', 'R', [], parse=SV.strict_json)
    assert r['status'] == 'ok' and r['attempts'] == 2 and len(r['history']) == 2
    r = _runner(tmp_path, [('x', 'length'), ('y', 'length')]).call('k', 'R', [], parse=SV.strict_json)
    assert r['status'] == 'truncated'
    ev = [json.loads(l) for l in (tmp_path / 'L.jsonl').read_text().splitlines()]
    assert all(b['prev'] == a['event_sha256'] for a, b in zip(ev, ev[1:]))


def test_near_deadline_stops_submitting(tmp_path):
    assert _runner(tmp_path, [], deadline=time.monotonic() + 5).call('k', 'J', [], parse=SV.strict_json)['status'] == 'not_executed'


def test_stage_accounting_counts_a_phase_that_died_without_phase_end(tmp_path):
    d = tmp_path / 'p1'; d.mkdir(); led = SV.Ledger(d / 'LEDGER.jsonl'); led('GPU_START'); time.sleep(0.05); led('ATTEMPT_START')
    d2 = tmp_path / 'p2'; d2.mkdir(); SV.Ledger(d2 / 'LEDGER.jsonl')('PHASE_END', gpu_s=100.)
    assert 100. < SV.stage_used_gpu_s(tmp_path) < 101.


def test_approval_binds_stage_identity_contract_code_scope_and_new_caps(tmp_path, monkeypatch):
    ident = tmp_path / 'ID.json'; ident.write_text('{}'); monkeypatch.setattr(SV, 'IDENTITY', ident)
    rec = tmp_path / 'REC.json'; rec.write_text(json.dumps(dict(verbatim_sha256='v')))
    binds = dict(identity_sha256=SV.sha_file(ident), contract_manifest_sha256=SV.contract_manifest(), code_sha256=SV.sha_file(SV.__file__),
                 a_pool_manifest_sha256=SV.A_POOL_MANIFEST_SHA, a_requests_manifest_sha256=SV.A_REQ_MANIFEST_SHA, scope_sha256s=['s'])
    ap = dict(protocol=SV.APPROVAL_PROTOCOL, authorized=True, stage=0, stage_cap_gpu_s=3600, binds=binds, researcher_evidence=dict(record=str(rec), verbatim_sha256='v'))
    p = tmp_path / 'AP.json'; p.write_text(json.dumps(ap))
    assert SV.approval_check(p, stage=0, scope_sha='s')
    for kw in (dict(stage=1, scope_sha='s'), dict(stage=0, scope_sha='other')):
        with pytest.raises(SV.ContractError):
            SV.approval_check(p, **kw)
    p.write_text(json.dumps(dict(ap, stage_cap_gpu_s=3601)))
    with pytest.raises(SV.ContractError):
        SV.approval_check(p, stage=0, scope_sha='s')
    p.write_text(json.dumps(dict(ap, stage=2, stage_cap_gpu_s=93801)))
    with pytest.raises(SV.ContractError):
        SV.approval_check(p, stage=2, scope_sha='s')


def test_h3_length_recovery_mode_is_1024_with_one_attempt_and_never_mixed():
    d384 = dict(max_new_tokens=384, greedy=True, enable_thinking=False)
    d1024 = dict(d384, max_new_tokens=1024)
    assert SV.h3_mode([dict(protocol=SV.H3_REQUESTS_PROTOCOL, decode=d384)]) == (SV.H3_CFG, (1, 2))
    cfg, att = SV.h3_mode([dict(protocol=SV.H3_LENGTH_RECOVERY_PROTOCOL, decode=d1024)])
    assert cfg == dict(SV.H3_CFG, max_new=1024) and att == (1,)
    for rows in ([dict(protocol=SV.H3_LENGTH_RECOVERY_PROTOCOL, decode=d384)],
                 [dict(protocol=SV.H3_REQUESTS_PROTOCOL, decode=d1024)],
                 [dict(protocol=SV.H3_REQUESTS_PROTOCOL, decode=d384), dict(protocol=SV.H3_LENGTH_RECOVERY_PROTOCOL, decode=d1024)]):
        with pytest.raises(SV.ContractError):
            SV.h3_mode(rows)
