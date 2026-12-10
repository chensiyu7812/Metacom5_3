"""ESConv/ESCA prefix-exposure arithmetic, character-stream alignment and reaction cues (synthetic data only)."""
import importlib.util
from pathlib import Path

_P = Path(__file__).resolve().parents[1] / 'scripts/need_aware/adaptive_v1/b/esconv_esca.py'
_spec = importlib.util.spec_from_file_location('esconv_esca', _P)
EE = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(EE)


def test_window_end_matches_kept_label_schedule():
    # w4/s2: window0 keeps seeker 0..3; later windows [2j, 2j+3] keep their last 2 labels
    n = 9
    assert [EE.window_end(k, n, 4, 2) for k in range(n)] == [3, 3, 3, 3, 5, 5, 7, 7, 8]
    assert [EE.window_end(k, n, 4, 2) - k for k in range(n)] == [3, 2, 1, 0, 1, 0, 1, 0, 0]
    # short dialogue: single window
    assert [EE.window_end(k, 3, 6, 4) for k in range(3)] == [2, 2, 2]
    # w6/s4 kept tails: [0..5], [6..9], [10..13]
    assert EE.window_end(6, 20, 6, 4) == 9 and EE.window_end(10, 20, 6, 4) == 13
    assert EE.chunk_id(5, 6, 4) == 0 and EE.chunk_id(6, 6, 4) == 1 and EE.chunk_id(10, 6, 4) == 2


def test_alignment_handles_merged_turns():
    utts = [dict(speaker='seeker', content='Hi\n'), dict(speaker='seeker', content='I lost my job'),
            dict(speaker='supporter', content='That sounds hard.')]
    turns = [dict(speaker='seeker', text='HiI lost my job'), dict(speaker='supporter', text='That sounds hard.')]
    assert EE.align(utts, turns) == [[0, 1], [2]]


def test_cues_are_separate_from_score():
    assert EE.cues('Thanks, that is a good idea, I will try it') == ['accept', 'gratitude', 'plan']
    assert EE.cues('Actually I already tried that') == ['correct', 'reject']
    assert EE.cues('ok') == []
