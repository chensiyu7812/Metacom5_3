"""State v2 wire (B, 2026-11-30): one field contract, host-filled deterministic fields, unchanged lifecycle."""
import json
import random
import re

import pytest

from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.data import state_ops_v2 as S2
from metacom_pm.need_aware.data import valid_state as VS
from metacom_pm.need_aware.data.contracts import text_hash

OWNER = 'owner-x'
count = lambda s: len(s.split())


def rec(order, text, owner=OWNER):
    return dict(source_id=f'{owner}:m{order}', owner_id=owner, speaker='user', order=order, original_text=text,
                original_text_sha256=text_hash(text))


MSGS = [rec(1, 'I am terrified of heights, so no climbing for me ever.'),
        rec(3, 'My sister Mia loves rock climbing and keeps asking me to join.'),
        rec(5, 'Please translate this sentence into French: the cat sleeps.')]


def step(prev, raw, delivered=MSGS, cutoff=None, **kw):
    cutoff = cutoff if cutoff is not None else max(r['order'] for r in delivered) + 1
    delta, info = S2.decode(raw, prev, cutoff, 'req-' + text_hash(raw)[:8], delivered, count_tokens=count, **kw)
    return VS.apply_delta(prev, delta, {r['source_id']: r for r in delivered}), info


def empty():
    return VS.empty_state(OWNER, 'fam')


def ops(*o):
    return json.dumps(dict(ops=list(o)))


ADD_SELF = dict(op='add', about='self', kind='constraint', slot='heights', value='afraid of heights; will not climb', src=[1])
ADD_SISTER = dict(op='add', about='sister', kind='preference', slot='climbing', value='loves rock climbing', src=3)


def test_active_needs_no_reason_and_host_fills_every_deterministic_field():
    st, _ = step(empty(), ops(ADD_SELF, ADD_SISTER))
    e1, e2 = st['entries']
    assert (e1['entry_id'], e2['entry_id']) == ('E1', 'E2')
    assert e1['status'] == 'active' and e1['unknown_reason'] == '' and e1['valid_until'] is None and e1['supersedes'] == []
    assert e1['subject'] == dict(type='self', entity=OWNER) and e1['assertion_scope'] == 'explicit_user_statement'
    assert e2['subject'] == dict(type='other', entity='sister') and e2['assertion_scope'] == 'reported_third_party'
    ev = e1['evidence'][0]
    assert ev['source_sha256'] == MSGS[0]['original_text_sha256'] and (ev['char_start'], ev['char_end']) == (0, len(MSGS[0]['original_text']))
    assert e1['valid_from'] == 1 and e2['valid_from'] == 3


def test_unsure_draft_inferred_and_unknown_subject_are_never_active():
    st, _ = step(empty(), ops(dict(ADD_SELF, unsure='may be temporary'),
                              dict(op='add', about='self', kind='fact', slot='cat', value='has a cat', src=[5], basis='draft'),
                              dict(op='add', about='unknown', kind='fact', slot='x', value='someone climbs', src=[3])))
    assert [e['status'] for e in st['entries']] == ['unknown'] * 3
    assert st['entries'][0]['unknown_reason'] == 'may be temporary'
    assert 'draft' in st['entries'][1]['unknown_reason'] and 'unclear' in st['entries'][2]['unknown_reason']
    with pytest.raises(S2.ModelOperationError):
        step(empty(), ops(dict(ADD_SELF, unsure='')))            # an unknown still needs a real reason


def test_none_operation_is_a_valid_empty_delta():
    st, info = step(empty(), '{"ops":[]}')
    assert st['entries'] == [] and len(st['writer_requests']) == 1 and info['operations'] == 0


@pytest.mark.parametrize('raw,ok', [
    ('```json\n{"ops":[]}\n```', True), ('```\n{"ops":[]}\n```\n', True), ('  ```JSON\n{"ops":[]}```', True),
    ('Here you go:\n```json\n{"ops":[]}\n```', False), ('```json\n{"ops":[]}\n```\n```json\n{"ops":[]}\n```', False),
    ('```json\n{"ops":[', False), ('{"ops":[{"op":"add"', False), ('', False)])
def test_only_one_complete_fence_is_normalized_nothing_is_repaired(raw, ok):
    if ok:
        assert step(empty(), raw)[1]['normalization'] == 'single_fence_removed'
    else:
        with pytest.raises((S2.ModelParseError, S2.ModelOperationError)):
            step(empty(), raw)


def test_quotes_are_exact_unique_and_never_fuzzy():
    st, _ = step(empty(), ops(dict(ADD_SELF, quote='terrified of heights')))
    ev = st['entries'][0]['evidence'][0]
    assert MSGS[0]['original_text'][ev['char_start']:ev['char_end']] == 'terrified of heights'
    for q in ('Terrified of heights', 'terrified of heights…', '“no climbing”', 'me'):   # case / ellipsis / curly / ambiguous
        with pytest.raises(S2.ModelOperationError):
            step(empty(), ops(dict(ADD_SELF, src=[1, 3], quote=q)))
    with pytest.raises(S2.ModelOperationError):
        step(empty(), ops(dict(ADD_SELF, src=[7])))                     # undelivered message


def test_update_links_supersession_and_rejects_bad_targets():
    s1, _ = step(empty(), ops(ADD_SELF, ADD_SISTER))
    later = [rec(9, 'Actually I tried an indoor wall and liked it a bit.')]
    s2, _ = step(s1, ops(dict(op='update', target='E1', value='afraid of heights but liked an indoor wall once', src=[9])), later)
    new = s2['entries'][-1]
    assert new['entry_id'] == 'E3' and new['supersedes'] == ['E1'] and new['slot'] == 'heights'
    assert next(e for e in s2['entries'] if e['entry_id'] == 'E1')['status'] == 'superseded'
    for bad in (dict(op='update', target='E9', value='x', src=[9]),                         # not a kept id
                dict(op='update', target='E1', value='x', src=[9], slot='other')):          # slot is host-inherited
        with pytest.raises(S2.ModelOperationError):
            step(s1, ops(bad), later)
    with pytest.raises(S2.ModelOperationError):                                            # same target twice
        step(s1, ops(dict(op='update', target='E1', value='a', src=[9]), dict(op='retract', target='E1', src=[9])), later)


def test_retraction_gets_a_fresh_host_tombstone_and_its_value_is_never_rendered():
    s1, _ = step(empty(), ops(ADD_SELF, ADD_SISTER))
    forget = [rec(11, 'Please forget what I said about my sister.')]
    s2, _ = step(s1, ops(dict(op='retract', target='E2', src=[11])), forget)
    tomb = s2['entries'][-1]
    assert tomb['entry_id'] == 'E3' and tomb['status'] == 'withdrawn' and tomb['value'] == '' and tomb['supersedes'] == ['E2']
    assert next(e for e in s2['entries'] if e['entry_id'] == 'E2')['status'] == 'withdrawn'
    text = S2.render(s2, count_tokens=count)
    assert 'loves rock climbing' not in text and 'WITHDRAWN topic climbing' in text
    view = S2.writer_messages(s2, [rec(13, 'ok')])[1]['content']
    assert 'loves rock climbing' not in view
    with pytest.raises(S2.ModelOperationError):                     # no silent reactivation of a withdrawn slot
        step(s2, ops(dict(ADD_SISTER, src=[13])), [rec(13, 'She still climbs a lot.')])
    with pytest.raises(S2.ModelOperationError):                     # a withdrawn item cannot be updated
        step(s2, ops(dict(op='update', target='E2', value='x', src=[13])), [rec(13, 'x')])
    s3, _ = step(empty(), ops(dict(op='retract', about='self', slot='diet', src=[1])))   # protective tombstone, no target
    assert s3['entries'][0]['status'] == 'withdrawn' and s3['entries'][0]['supersedes'] == []


def test_add_then_retract_of_the_same_content_in_one_package_is_rejected_whole():
    """Dependency between operations is kept: the withdrawn content is not stored first (atomic, nothing trimmed)."""
    with pytest.raises(S2.ModelOperationError):
        step(empty(), ops(ADD_SISTER, dict(op='retract', about='sister', slot='climbing', src=[3])))


def test_field_contract_limits_and_type_errors_are_model_errors():
    bad = [dict(ADD_SELF, status='active'), {k: v for k, v in ADD_SELF.items() if k != 'slot'}, dict(ADD_SELF, value=3),
           dict(ADD_SELF, kind='reported_fact'), dict(ADD_SELF, src=[1, 1]), dict(ADD_SELF, src=[]), dict(ADD_SELF, basis='said'),
           dict(op='archive', target='E1'), dict(op='retract', target='E1', about='self', slot='x', src=[1]), 'add', None]
    for b in bad:
        with pytest.raises(S2.ModelOperationError):
            step(empty(), json.dumps(dict(ops=[b])))
    many = [dict(ADD_SELF, slot=f's{i}') for i in range(S2.MAX_OPS + 1)]
    with pytest.raises(S2.ModelOperationError, match='more than'):
        step(empty(), ops(*many))
    for env in ('{"operations":[]}', '[]', '{"ops":{}}', '{"ops":[],"x":1}'):
        with pytest.raises(S2.ModelOperationError):
            step(empty(), env)


def test_capacity_is_enforced_not_trimmed():
    st = empty()
    for k in range(3):
        msgs = [rec(20 + k, f'fact number {k} about me')]
        st, _ = step(st, ops(*[dict(op='add', about='self', kind='fact', slot=f'k{k}-{i}', value=f'v{i}', src=[20 + k])
                               for i in range(4)]), msgs)
    assert sum(e['status'] == 'active' for e in st['entries']) == 12
    with pytest.raises(S2.ModelOperationError, match='capacity'):
        step(st, ops(dict(op='add', about='self', kind='fact', slot='z', value='v', src=[30])), [rec(30, 'one more')])
    st2, _ = step(st, ops(dict(op='archive', target='E1'), dict(op='add', about='self', kind='fact', slot='z', value='v', src=[30])),
                  [rec(30, 'one more')])
    assert next(e for e in st2['entries'] if e['entry_id'] == 'E1')['status'] == 'archived'


def test_trusted_integrity_errors_are_not_model_failures():
    s = empty()
    tampered = dict(s, cutoff=5)
    with pytest.raises(RuntimeError):
        S2.decode('{"ops":[]}', tampered, 9, 'r', MSGS, count_tokens=count)
    broken = [dict(MSGS[0], original_text='changed')]
    with pytest.raises(RuntimeError):
        S2.decode('{"ops":[]}', s, 9, 'r', broken, count_tokens=count)
    with pytest.raises(RuntimeError):
        S2.decode('{"ops":[]}', s, 9, 'r', [rec(1, 'x', owner='someone-else')], count_tokens=count)
    with pytest.raises(KeyError):                                   # classify never turns a host error into a model failure
        S2.classify(KeyError('host bug'))


def test_malformed_model_json_never_escapes_as_a_crash():
    rnd = random.Random(7)
    atoms = [None, True, 0, 1.5, 'x', 'E1', [], {}, [1], {'op': 'add'}, 'self', -1]
    keys = ['op', 'about', 'kind', 'slot', 'value', 'src', 'quote', 'target', 'unsure', 'basis', 'z']

    def rand(d=0):
        r = rnd.random()
        if d > 3 or r < 0.3:
            return rnd.choice(atoms)
        if r < 0.6:
            return [rand(d + 1) for _ in range(rnd.randint(0, 3))]
        return {rnd.choice(keys): rand(d + 1) for _ in range(rnd.randint(0, 6))}
    for _ in range(2000):
        body = rand()
        raw = json.dumps(dict(ops=body if isinstance(body, list) else [body]) if rnd.random() < 0.8 else body)
        try:
            step(empty(), raw)
        except (S2.ModelParseError, S2.ModelOperationError):
            pass
    with pytest.raises(S2.ModelParseError):
        step(empty(), '[' * 100000)


def test_prompt_and_parser_share_one_field_contract():
    """Every key printed in the writer prompt is a key the parser accepts, and vice versa (E01 contract mismatch)."""
    printed = set(re.findall(r'"([a-z_]+)":', S2.WRITER_PROMPT)) - {'ops'}
    accepted = set().union(*(a | b for a, b in S2.OP_KEYS.values()))
    assert printed == accepted
    assert '"kind":"goal | preference | constraint | fact"' in S2.WRITER_PROMPT and set(S2.KIND_MAP) == {'goal', 'preference', 'constraint', 'fact'}
    assert '"basis":"draft | inferred"' in S2.WRITER_PROMPT and set(S2.BASES) == {'draft', 'inferred'}
    assert str(S2.MAX_OPS) in S2.WRITER_PROMPT
    user = S2.writer_messages(empty(), MSGS)[1]['content']
    assert 'sha' not in user.lower() and OWNER not in user and '[message 3]' in user


def test_render_shows_unsure_topics_and_gaps_but_never_unsure_values():
    from metacom_pm.need_aware.data.state_failure import failure_snapshot
    s1, _ = step(empty(), ops(ADD_SELF, dict(ADD_SISTER, unsure='she may have stopped')))
    text = S2.render(s1, count_tokens=count)
    assert 'afraid of heights' in text and 'loves rock climbing' not in text and 'UNSURE preference/climbing' in text
    g = failure_snapshot(s1, [rec(15, 'something')], 16, 'req', 'model_parse_error')
    t2 = S2.render(g, count_tokens=count)
    assert 'afraid of heights' not in t2 and 'not processed: messages 15-15' in t2
    with pytest.raises(ValueError):
        S2.render(s1, count_tokens=lambda s: 10 ** 6)


def test_legacy_reader_resolves_id_collisions_but_keeps_the_lifecycle():
    """CPU regression path for saved v1 outputs: model IDs only resolve references; tombstones get host IDs."""
    up = dict(op='upsert', entry=dict(entry_id='S1', subject=dict(type='self', entity='self'), kind='constraint', slot='heights',
                                       value='afraid of heights', assertion_scope='explicit_user_statement', status='active',
                                       supersedes=[], evidence=[dict(source_order=1)]))
    st, _ = step(empty(), json.dumps(dict(operations=[up])), legacy=True)              # active, no unknown_reason key
    assert st['entries'][0]['entry_id'] == 'E1' and st['entries'][0]['status'] == 'active'
    rt = dict(op='retract', entry_id='S1', subject=dict(type='other', entity='sister'), slot='climbing',
              evidence=[dict(source_order=3, text='My sister Mia loves rock climbing')])  # reused model ID, text alias
    st2, _ = step(empty(), json.dumps(dict(operations=[up, rt])), legacy=True)
    assert [e['entry_id'] for e in st2['entries']] == ['E1', 'E2']
    with pytest.raises(S2.ModelOperationError):            # the v1 wire is NOT accepted by the runtime decoder
        step(empty(), json.dumps(dict(operations=[up])))


def test_one_common_generator_template_for_every_method():
    sit = 'same_agent'
    try:
        v2 = C.system_prompt(C.I.SAME_AGENT, 'v2')
    except AttributeError:
        v2 = C.system_prompt(sit, 'v2')
    assert C.GENERATOR_GUIDANCE_V2 in v2 and C.GENERATOR_GUIDANCE_V2 not in C.system_prompt(C.I.SAME_AGENT)
    m_oa = C.compose('q', None, None, situation=C.I.SAME_AGENT, template='v2')
    m_sa = C.compose('q', None, None, situation=C.I.SAME_AGENT, template='v2', state_text='- (no key items kept yet)')
    assert m_oa[0] == m_sa[0]                                       # identical system prompt with and without state
    assert C.STATE_HEADER_V2 in m_sa[-1]['content'] and C.STATE_HEADER not in m_sa[-1]['content']
    with pytest.raises(ValueError):
        C.system_prompt(C.I.SAME_AGENT, 'v3')
