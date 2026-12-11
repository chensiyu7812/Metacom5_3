"""E1 mechanism accounting (CPU). Regression: D0 final and D3 draft share one request_sha256; their texts must be
compared per segment, not through one merged dict (which compared a text with itself and always said 'same')."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
import e1_mechanism as M  # noqa: E402


def _w(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(''.join(json.dumps(r) + '\n' for r in rows))


def _runs(tmp, d3_draft_text, d3_final):
    req = 'naareq:shared'
    call = lambda kind, rs=req: dict(kind=kind, request_sha256=rs, input_tokens=10, output_tokens=5, generation_ns=1e9,
                                     finish_reason='eos')
    segs = {
        'D0': ([('D0_direct', [call('final')], 'answer A?')], [dict(request_sha256=req, text='answer A?')]),
        'D12': ([('D1_assess', [call('assess', 'r1'), call('final', 'r2')], 'd1'), ('D2_verified', [call('final', 'r3')], 'd2')],
                [dict(request_sha256='r1', text='{}'), dict(request_sha256='r2', text='d1'), dict(request_sha256='r3', text='d2')]),
        'D3': ([('D3_selfcheck', [call('draft'), call('final', 'r4')], d3_final)],
               [dict(request_sha256=req, text=d3_draft_text), dict(request_sha256='r4', text=d3_final)]),
    }
    for seg, (arms, outs) in segs.items():
        f = tmp / f'e1_{seg}-E1-final/final'
        _w(f / 'traces.private.jsonl', [dict(arm=a, task_id='t1', trace=dict(calls=c), final_messages=[]) for a, c, _ in arms])
        _w(f / 'candidate_run.private.jsonl', [dict(arm=a, task_id='t1', status='completed', finish_reason='eos', response=r,
                                                    cost={}) for a, _, r in arms])
        (f / 'STAGE.json').write_text(json.dumps(dict(status='FINAL_EXPORTED')))
        _w(tmp / f'e1_{seg}-E1-s0/stage/stage_outputs.private.jsonl', outs)
    return tmp


def test_d3_draft_text_is_compared_with_d0_per_segment(tmp_path):
    pub, _ = M.summarise(_runs(tmp_path / 'a', d3_draft_text='a different draft', d3_final='revised'))
    assert pub['d3_vs_d0']['same_request'] == 1 and pub['d3_vs_d0']['same_text'] == 0
    pub, _ = M.summarise(_runs(tmp_path / 'b', d3_draft_text='answer A?', d3_final='answer A?'))
    assert pub['d3_vs_d0']['same_text'] == 1 and pub['d3_vs_d0']['d3_final_unchanged_from_draft'] == 1


def test_reply_features_count_questions_and_revision_talk(tmp_path):
    pub, _ = M.summarise(_runs(tmp_path, d3_draft_text='answer A?', d3_final='Here is the revised version: B.'))
    f = pub['reply_features']
    assert f['D0_direct']['ends_with_question'] == 1 and f['D0_direct']['identical_to_D0'] == 1
    assert f['D3_selfcheck']['meta_revision_talk'] == 1 and f['D3_selfcheck']['identical_to_D0'] == 0
    assert pub['model_calls'] == 0


def test_arm_linked_reply_surface_is_held_out_of_the_public_summary(tmp_path):
    pub, _ = M.summarise(_runs(tmp_path, d3_draft_text='answer A?', d3_final='revised'))
    pub, held = M.split_held(pub)
    assert 'reply_features' not in pub and not any('response_chars_p50' in v for v in pub['arms'].values())
    assert 'd3_final_' not in json.dumps(pub['d3_vs_d0'])  # only the held key NAMES stay public, never the values
    assert held['reply_features']['D3_selfcheck'] and held['d3_vs_d0_finals']['d3_final_differs_from_d0'] == 1
    assert pub['d3_vs_d0']['same_request'] == 1 and set(pub['held_until_A_lock']) == set(held)
