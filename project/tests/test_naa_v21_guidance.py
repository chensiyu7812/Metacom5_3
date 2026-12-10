"""NAA v2.1 behaviour revision (PR #69 s4.2) thin wiring: H0/H1/H2 conditions over one natural request, offline guidance
never displaces evidence and never reaches training, H3 refuses without its own approval. Plumbing tests; no capability."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/need_aware'))

from metacom_pm.need_aware.agent import guidance as GD  # noqa: E402
from metacom_pm.need_aware.memory import reader as R  # noqa: E402


def _rec(i, text, reported_at=None, speaker='user'):
    return dict(source_id=f'g:e:{i}', order=i, speaker=speaker, reported_at=reported_at, original_text=text,
                original_text_sha256=hashlib.sha256(text.encode()).hexdigest(), coordinates=dict(message_index=i))


def _view(**kw):
    v = dict(protocol=GD.VIEWS_PROTOCOL, view_id='v1', group_id='g1', source_kind='implicit_state', source_family='fam',
             owner_id='o1', split='fit', system='You are a helpful assistant.', current_messages=[],
             query='Can you suggest how I get to work tomorrow?',
             records=[_rec(0, 'I cycle to work every day.', '2031-06-01'), _rec(1, 'We moved across the river last week.', '2031-06-09')],
             state_notes=[dict(units=['g:e:1'], status='conditional', text='The move may change the commute; whether cycling still works is not stated.')],
             guidance=[dict(kind='must', units=['g:e:1'], text='Treat the commute as possibly changed; do not assert the old route.'),
                       dict(kind='may', units=['g:e:0'], text='Mention cycling as an option if still practical.'),
                       dict(kind='unknown', units=[], text='The new distance is not stated.')],
             provenance=dict(test=True))
    v.update(kw)
    return v


def test_h0_h1_h2_nested_only_in_the_evidence_turn():
    v = _view()
    m = {c: GD.condition_messages(v, c) for c in ('H0', 'H1', 'H2')}
    GD.assert_nested(v, m)
    assert m['H0'] == GD.normal_messages(v, 'meta')
    assert m['H0'][-1] == m['H1'][-1] == m['H2'][-1] == dict(role='user', content=v['query'])
    assert m['H0'][0] == m['H2'][0]
    assert R.RSTAR_HEADER in m['H1'][-2]['content'] and R.GUIDANCE_HEADER not in m['H1'][-2]['content']
    ev = m['H2'][-2]['content']
    assert ev.startswith(m['H1'][-2]['content']) and ev.index(R.RSTAR_HEADER) < ev.index(R.GUIDANCE_HEADER)
    assert '- must [H2]: Treat the commute' in ev and '- unknown: The new distance' in ev
    assert GD.condition_messages(v, 'H3') == m['H2']
    assert not any(h in x['content'] for x in m['H0'] for h in R.OFFLINE_HEADERS)


def test_h1_not_applicable_without_notes_and_h2_builds_on_h0():
    v = _view(state_notes=[])
    with pytest.raises(GD.NotApplicable):
        GD.condition_messages(v, 'H1')
    h0, h2 = GD.condition_messages(v, 'H0'), GD.condition_messages(v, 'H2')
    GD.assert_nested(v, dict(H0=h0, H2=h2))
    assert R.RSTAR_HEADER not in h2[-2]['content'] and R.GUIDANCE_HEADER in h2[-2]['content']


def test_r1_equals_r0_without_real_metadata():
    v = _view(records=[_rec(0, 'I like tea.', speaker='system')], state_notes=[],
              guidance=[dict(kind='must_not', units=[], text='Do not assume a drink preference beyond the record.')])
    s = GD.segments(v)
    assert s['r1_equals_r0'] and GD.normal_messages(v, 'raw') == GD.normal_messages(v, 'meta')
    assert GD.PR68_OTHER in s['raw']


@pytest.mark.parametrize('bad', [
    dict(state_notes=[dict(units=['g:e:1'], status='current', text='This record is Control for the task.')]),
    dict(guidance=[dict(kind='may', units=[], text='Optional.')]),
    dict(guidance=[dict(kind='must', units=['g:e:9'], text='Cite a missing record.')]),
    dict(guidance=[dict(kind='must', units=[], text='The correct answer is to take the bus.')]),
    dict(split='Open-dev'),
    dict(query='x ' + R.GUIDANCE_HEADER),
])
def test_invalid_views_refused(bad):
    with pytest.raises(ValueError):
        GD.condition_messages(_view(**bad), 'H2')


def test_record_text_must_match_its_sha():
    recs = [_rec(0, 'a')]; recs[0]['original_text'] = 'b'
    with pytest.raises(ValueError):
        GD.units_of(recs)


def test_training_refuses_offline_guidance_rows():
    import resource_learning_run as RLR
    v = _view()
    RLR.refuse_rstar([dict(example_id='ok', messages=GD.condition_messages(v, 'H0'))])
    for c in ('H1', 'H2'):
        with pytest.raises(Exception, match='offline guidance'):
            RLR.refuse_rstar([dict(example_id='x', messages=GD.condition_messages(v, c))])


def test_h3_refuses_before_any_gpu_step_without_its_approval(tmp_path):
    import semver_run as SV
    req = tmp_path / 'H3.jsonl'; req.write_text('')
    ap = tmp_path / 'ap.json'; ap.write_text(json.dumps(dict(protocol='naa-semver-approval-v1', authorized=True)))
    out = tmp_path / 'out'
    for path in (ap,):
        with pytest.raises(SV.ContractError):
            SV.cmd_natural(SV.argparse.Namespace(approval=str(path), requests=str(req), out=str(out), np=1, max_model_len=4096, timeout=1))
    assert not out.exists()
    ap.write_text(json.dumps(dict(protocol=SV.H3_APPROVAL_PROTOCOL, authorized=True, binds=dict(requests_sha256='0'))))
    with pytest.raises(SV.ContractError, match='binds requests_sha256'):
        SV.h3_approval_check(str(ap), str(req))
