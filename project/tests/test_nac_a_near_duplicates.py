from itertools import combinations
import random
import pytest

from metacom_pm.need_aware.adaptive_v1_data.near_duplicates import near_links, text_shingles


def row(sid, words, **extra):
    return dict(source_id=sid, messages=[dict(role='user', content=' '.join(words))], **extra)


def test_prefix_filter_matches_bruteforce_with_unequal_sizes_and_changes():
    rng = random.Random(7); base = [f'fixture{i}' for i in range(160)]
    rows = []
    for n in range(18):
        words = base[:rng.randrange(120, 161)]
        for j in rng.sample(range(len(words)), n % 5):
            words[j] = f'changed{n}-{j}'
        rows.append(row(str(n), words))
    rows.append(row('unrelated', ['distinct' + str(i) for i in range(140)]))
    expected = set()
    for a,b in combinations(rows,2):
        x,y = text_shingles(a['messages']), text_shingles(b['messages'])
        if len(x & y) / len(x | y) >= .85:
            expected.add(frozenset((a['source_id'], b['source_id'])))
    result, receipt = near_links(rows, min_shingles=100)
    assert {frozenset((r['a'],r['b'])) for r in result} == expected
    assert near_links(list(reversed(rows)), min_shingles=100) == (result, receipt)


def test_known_component_skipped_but_cross_source_copy_linked():
    words=[f'word{i}' for i in range(120)]
    rows=[row('a',words,known_component='one'),row('b',words,known_component='one'),
          row('c',words,known_component='two'),row('short',['hello'])]
    links,receipt=near_links(rows)
    assert {frozenset((r['a'],r['b'])) for r in links} == {frozenset(('a','c')),frozenset(('b','c'))}
    assert receipt['eligible_rows']==3


def test_duplicate_ids_and_invalid_threshold_rejected():
    with pytest.raises(ValueError):near_links([row('a',['a']),row('a',['b'])])
    with pytest.raises(ValueError):near_links([],threshold=0)
