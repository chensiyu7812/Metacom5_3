"""CPU source isolation using exact Jaccard after a complete prefix filter."""
from collections import Counter, defaultdict
from math import ceil

from .families import normalized


def text_shingles(messages):
    words = normalized(" ".join(m["content"] for m in messages)).split()
    return {tuple(words[i:i + 5]) for i in range(len(words) - 4)}


def near_links(rows, *, threshold=.85, min_shingles=100):
    """Return conservative isolation links, not same-user or semantic judgments.

    A size-ascending pass queries the rarest |A|-ceil(t|A|)+1 shingles of A
    against complete prior sets. Any B with Jaccard >= t must share at least
    ceil(t|A|) elements with A, hence must intersect this prefix. The candidate
    filter therefore does not sample or approximate the final Jaccard test.
    """
    if not 0 < threshold <= 1 or min_shingles < 1:
        raise ValueError("invalid duplicate isolation parameters")
    if len({r['source_id'] for r in rows}) != len(rows):
        raise ValueError("duplicate source ID")
    compact = {}; frequency = Counter(); originals = {}; vocabulary = {}
    for row in sorted(rows, key=lambda r:r['source_id']):
        grams = text_shingles(row['messages'])
        if len(grams) < min_shingles:
            continue
        # Collision-free integer interning, not a sampled/hash approximation.
        keys = {vocabulary.setdefault(g, len(vocabulary)) for g in sorted(grams)}
        compact[row['source_id']] = keys
        originals[row['source_id']] = row
        frequency.update(keys)
    del vocabulary
    inverted = defaultdict(list); links = []; comparisons = 0
    order = sorted(compact, key=lambda sid: (len(compact[sid]), sid))
    for sid in order:
        current = compact[sid]; lower = ceil(threshold * len(current))
        prefix = sorted(current, key=lambda g: (frequency[g], g))[:len(current) - lower + 1]
        candidates = {other for g in prefix for other in inverted[g]
                      if len(compact[other]) >= lower}
        for other in sorted(candidates):
            if originals[sid].get('known_component') is not None and (
                    originals[sid]['known_component'] == originals[other].get('known_component')):
                continue
            comparisons += 1
            previous = compact[other]
            shared = len(current & previous)
            score = shared / (len(current) + len(previous) - shared)
            if score >= threshold:
                links.append(dict(a=other, b=sid, jaccard=score, shared_5grams=shared,
                    purpose='conservative source isolation; not semantic equivalence or same-person proof'))
        for gram in current:
            inverted[gram].append(sid)
    return links, dict(algorithm='rare-prefix candidate filter with exact token-5gram Jaccard',
        threshold=threshold, minimum_shingles=min_shingles, input_rows=len(rows),
        eligible_rows=len(compact), candidate_comparisons=comparisons, links=len(links),
        limitation='short inputs below minimum and semantic/paraphrase overlap are not cleared by this check')
