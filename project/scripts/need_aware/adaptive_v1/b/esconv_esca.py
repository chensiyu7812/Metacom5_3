"""ESConv <-> ESCA source mapping, prefix/exposure audit and FADO-style feedback segments (f0bd400b, item 1-2).

  python -I esconv_esca.py --esconv ESConv.json --esca annotated_esconv_with_states.json --forbidden forbidden.txt --out DIR

Stdlib only (run with -I: inputs are downloaded data). Family = ESConv dialogue (esconv_{i:04d}); ESCA adds labels to the
same dialogues, so it never adds families. Forbidden (dev/locked/exposure) dialogues stay in the id map (ids only) but
contribute no text, rows or statistics.

What is real vs inferred (kept in separate fields):
  crowd      ESConv supporter strategy (per utterance), seeker feedback 1-5 (per few turns), survey (per dialogue)
  llm        ESCA seeker state: emotion_intensity, behavior, stage_of_change, reliability, response_competence,
             perceived_understandability, trust (3 LLM annotators, majority vote, 4th LLM on 3-way ties)
  heuristic  reaction cues from seeker text (accept/reject/correct/plan/result/gratitude/elaboration)

Prefix audit. ESCA's Annotation_full_file.split_conversation annotates seeker utterances in sliding windows over seeker
turns (kept labels: all of window 0, the last `step` of every later window) and extends each window forward over the
following supporter turns, so a label for seeker turn k may have seen up to (window_end - k) later seeker turns plus the
supporter turns after them. The schedule actually used is not recorded (code default w4/s2, file names say win6, retries
shrink the window). We (a) give per-label exposure under each candidate schedule, (b) test empirically which schedule left
label discontinuities at chunk boundaries (labels from different LLM calls change more often across a boundary).
The 4th-annotator context (vot_for_integration.get_context) is prefix-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics as stt
from collections import Counter, defaultdict
from pathlib import Path

STATE = ('emotion_intensity', 'behavior', 'stage_of_change', 'reliability', 'response_competence',
         'perceived_understandability', 'trust')
SCHEDULES = {'w4s2': (4, 2), 'w6s4': (6, 4), 'w6s3': (6, 3), 'w8s4': (8, 4)}
STAGES = ('precontemplation', 'contemplation', 'preparation', 'action', 'maintenance')
CUES = {
    'accept': r"\b(good idea|great idea|nice idea|that helps|that'?s helpful|that is helpful|sounds good|sounds like a good|"
              r"makes sense|you'?re right|you are right|i agree|that'?s true|that is true|good point|good advice|"
              r"great advice|good suggestion|i like that)\b",
    'reject': r"\b(i don'?t think (so|that)|that won'?t|wouldn'?t work|won'?t work|doesn'?t help|not really|i can'?t do|"
              r"already tried|tried that|i already|no way|not helpful|that'?s not going to)\b",
    'correct': r"(^|\b)(actually|that'?s not what|not what i (said|meant)|i didn'?t say|i meant|no, i|that is not (it|true))\b",
    'plan': r"\b(i will|i'?ll|i am going to|i'?m going to|i plan to|i could try|i can try|i might try|i should try|"
            r"i think i (will|can|should))\b",
    'result': r"\b(i tried|i have tried|i'?ve tried|i did (it|that|try)|i talked to|i spoke to|i'?ve started|i started|"
              r"i applied|i called|it worked|it helped|didn'?t work)\b",
    'gratitude': r"\b(thank|thanks|appreciate|grateful)\b",
}
CUE_RE = {k: re.compile(v, re.I) for k, v in CUES.items()}


def norm(s):
    return re.sub(r'\s+', '', str(s)).lower()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def as_int(x):
    try:
        return int(float(str(x).strip().strip("'\"")))
    except (TypeError, ValueError):
        return None


def clean(x):
    return None if x is None else str(x).strip().strip("'\"").strip().lower()


def window_end(k, n, w, s):
    """Last seeker index visible when the kept label for seeker turn k was produced (schedule w/s)."""
    if k < w:
        return min(w - 1, n - 1)
    j = (k - w) // s + 1                     # first later window whose kept tail [start+w-s, start+w) holds k
    start = j * s
    while not (start + w - s <= k < start + w):
        j += 1; start = j * s
    return min(start + w - 1, n - 1)


def chunk_id(k, w, s):
    if k < w:
        return 0
    return (k - w) // s + 1


def cues(text):
    return sorted(k for k, r in CUE_RE.items() if r.search(text or ''))


def align(es_utts, ca_turns):
    """Map each ESCA turn to the ESConv utterance indices it covers via the whitespace-free character stream."""
    pos, spans = 0, []
    for u in es_utts:
        L = len(norm(u['content'])); spans.append((pos, pos + L)); pos += L
    out, p = [], 0
    for t in ca_turns:
        L = len(norm(t['text']))
        cov = [i for i, (a, b) in enumerate(spans) if a < p + L and b > p] if L else []
        out.append(cov); p += L
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--esconv', required=True)
    ap.add_argument('--esca', required=True)
    ap.add_argument('--forbidden', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    es_b, ca_b = Path(a.esconv).read_bytes(), Path(a.esca).read_bytes()
    es, ca = json.loads(es_b), json.loads(ca_b)
    forbidden = set(Path(a.forbidden).read_text().split())

    # ---------------- 1. dialogue map (exact whitespace-free full-text key) ----------------
    ekey = defaultdict(list)
    for i, d in enumerate(es):
        ekey[sha(norm(''.join(u['content'] for u in d['dialog'])).encode())].append(i)
    mapping, unmatched = {}, []
    for j, d in enumerate(ca):
        k = sha(norm(''.join(t['text'] for t in d['dialog'])).encode())
        cand = [i for i in ekey.get(k, []) if i not in mapping.values()]
        if cand:
            mapping[j] = cand[0]
        else:
            unmatched.append(j)
    # fallback: situation + longest common prefix of the character stream
    if unmatched:
        free = sorted(set(range(len(es))) - set(mapping.values()))
        for j in list(unmatched):
            cs = norm(''.join(t['text'] for t in ca[j]['dialog']))
            best, bl = None, 0
            for i in free:
                s2 = norm(''.join(u['content'] for u in es[i]['dialog']))
                n = 0
                while n < min(len(cs), len(s2)) and cs[n] == s2[n]:
                    n += 1
                if n > bl:
                    best, bl = i, n
            if best is not None and bl >= 0.9 * len(cs):
                mapping[j] = best; free.remove(best); unmatched.remove(j)
    dup_key = sum(1 for v in ekey.values() if len(v) > 1)
    bij = len(mapping) == len(set(mapping.values()))
    id_map = [dict(esca_index=ca[j]['index'], esca_pos=j, esconv_index=i, family_id=f'esconv_{i:04d}',
                   forbidden=f'esconv_{i:04d}' in forbidden,
                   same_position=(i == j)) for j, i in sorted(mapping.items(), key=lambda x: x[1])]

    # ---------------- 2. turn alignment + state + exposure ----------------
    st = Counter()
    dialogs, segs = [], []
    boundary = {s: Counter() for s in SCHEDULES}           # (boundary?, changed?) counts per schedule
    for j, i in sorted(mapping.items(), key=lambda x: x[1]):
        fam = f'esconv_{i:04d}'
        if fam in forbidden:
            st['forbidden_dialogue'] += 1; continue
        d_es, d_ca = es[i], ca[j]
        utts = d_es['dialog']
        cov = align(utts, d_ca['dialog'])
        for t, c in zip(d_ca['dialog'], cov):
            sp = {utts[x]['speaker'] for x in c}
            st['turn_speaker_ok' if sp == {t['speaker']} else 'turn_speaker_mismatch'] += 1
        seeker_pos = [n for n, t in enumerate(d_ca['dialog']) if t['speaker'] == 'seeker']
        ns = len(seeker_pos)
        turns = []
        for n, (t, c) in enumerate(zip(d_ca['dialog'], cov)):
            rec = dict(t=n, speaker=t['speaker'], esconv_utts=c, text=t['text'])
            if t['speaker'] == 'supporter':
                rec['strategy_esconv'] = [(utts[x].get('annotation') or {}).get('strategy') for x in c]
                rec['strategy_esca'] = t.get('strategy')
            else:
                k = seeker_pos.index(n)
                rec['k'] = k
                rec['feedback'] = [as_int((utts[x].get('annotation') or {}).get('feedback')) for x in c
                                   if (utts[x].get('annotation') or {}).get('feedback')]
                rec['state_llm'] = {f: (as_int(t.get(f)) if f not in ('behavior', 'stage_of_change') else clean(t.get(f)))
                                    if f != 'trust' else t.get('trust') for f in STATE if f in t}
                rec['exposure'] = {s: dict(future_seeker_turns=window_end(k, ns, w, sc) - k,
                                           visible_through_t=seeker_pos[window_end(k, ns, w, sc)])
                                   for s, (w, sc) in SCHEDULES.items()}
                for s, (w, sc) in SCHEDULES.items():
                    rec['exposure'][s]['visible_through_t'] = _vis_end(d_ca['dialog'], rec['exposure'][s]['visible_through_t'])
                rec['cues'] = cues(t['text'])
            turns.append(rec)
        # empirical schedule test: does the label change more often across a chunk boundary?
        lab = [turns[p]['state_llm'] for p in seeker_pos]
        for k in range(1, ns):
            for s, (w, sc) in SCHEDULES.items():
                b = chunk_id(k, w, sc) != chunk_id(k - 1, w, sc)
                for f in ('emotion_intensity', 'behavior', 'stage_of_change', 'reliability'):
                    if f in lab[k] and f in lab[k - 1]:
                        boundary[s][(f, b, lab[k][f] != lab[k - 1][f])] += 1
        sv = d_es.get('survey_score') or {}
        dialogs.append(dict(family_id=fam, esconv_index=i, esca_index=d_ca['index'],
                            emotion_type=d_es.get('emotion_type'), problem_type=d_es.get('problem_type'),
                            experience_type=d_es.get('experience_type'), situation=d_es.get('situation'),
                            survey=dict(seeker={k: as_int(v) for k, v in (sv.get('seeker') or {}).items()},
                                        supporter={k: as_int(v) for k, v in (sv.get('supporter') or {}).items()}),
                            turns=turns))
        segs += feedback_segments(fam, utts, turns, d_es)
    st['dialogs_used'] = len(dialogs)

    # ---------------- 3. write ----------------
    with open(out / 'ID_MAP.json', 'w') as f:
        json.dump(dict(protocol='nac-b-esconv-esca-map-v1', esconv_sha256=sha(es_b), esca_sha256=sha(ca_b),
                       pairs=len(mapping), bijective=bij, unmatched_esca=[ca[j]['index'] for j in unmatched],
                       duplicate_text_keys=dup_key, same_position=sum(1 for r in id_map if r['same_position']),
                       forbidden_in_map=sum(1 for r in id_map if r['forbidden']), map=id_map), f, indent=0)
    write_jsonl(out / 'dialogs.private.jsonl', dialogs)
    write_jsonl(out / 'feedback_segments.private.jsonl', segs)
    summ = summarize(dialogs, segs, boundary, st, mapping, unmatched, bij)
    summ['files'] = {p.name: sha(p.read_bytes()) for p in sorted(out.glob('*.json*')) if p.name != 'SUMMARY.json'}
    (out / 'SUMMARY.json').write_text(json.dumps(summ, indent=1, ensure_ascii=False))
    print(json.dumps({k: summ[k] for k in ('map', 'scale', 'prefix_audit')}, indent=1, ensure_ascii=False))


def _vis_end(turns, t_seeker):
    n = t_seeker
    while n + 1 < len(turns) and turns[n + 1]['speaker'] == 'supporter':
        n += 1
    return n


def feedback_segments(fam, utts, turns, d_es):
    """One record per seeker feedback point. The rated block = every supporter utterance since the previous feedback
    point (ESConv asked for feedback every two supporter turns). Strategies are kept as a sequence; nothing binds the
    score to one strategy. Reaction = the seeker turn carrying the score; later = the next seeker turn."""
    out, prev = [], -1
    u2t = {}
    for r in turns:
        for x in r['esconv_utts']:
            u2t[x] = r['t']
    for x, u in enumerate(utts):
        fb = (u.get('annotation') or {}).get('feedback')
        if u['speaker'] != 'seeker' or not fb:
            continue
        block = [y for y in range(prev + 1, x) if utts[y]['speaker'] == 'supporter']
        strat = [(utts[y].get('annotation') or {}).get('strategy') for y in block]
        t_react = u2t.get(x)
        r_turn = turns[t_react] if t_react is not None else None
        before = [r for r in turns if r['speaker'] == 'seeker' and block and r['t'] < u2t.get(block[0], -1)]
        later = [r for r in turns if r['speaker'] == 'seeker' and t_react is not None and r['t'] > t_react]
        s_before = before[-1]['state_llm'] if before else None
        s_after = r_turn['state_llm'] if r_turn else None
        out.append(dict(
            family_id=fam, seg_id=f'{fam}:u{x}', feedback_utt=x, rated_supporter_utts=block,
            score=as_int(fb), strategies=strat, distinct_strategies=sorted({s for s in strat if s}),
            binding='segment_multiset_only',
            reaction=dict(t=t_react, cues=r_turn['cues'] if r_turn else [], behavior_llm=(s_after or {}).get('behavior')),
            later=dict(t=later[0]['t'], cues=later[0]['cues'], behavior_llm=later[0]['state_llm'].get('behavior'))
            if later else None,
            state_before_llm=s_before, state_after_llm=s_after,
            state_before_t=before[-1]['t'] if before else None,
            exposure_after=r_turn['exposure'] if r_turn else None))
        prev = x
    return out


def write_jsonl(p, rows):
    with open(p, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')


def _rate(c, f, b):
    n = c[(f, b, True)] + c[(f, b, False)]
    return (c[(f, b, True)] / n if n else None), n


def summarize(dialogs, segs, boundary, st, mapping, unmatched, bij):
    S = {}
    S['map'] = dict(esca=len(mapping) + len(unmatched), matched=len(mapping), bijective=bij, unmatched=len(unmatched),
                    families_added=0, note='ESCA = ESConv dialogues re-labelled; family stays esconv_XXXX')
    nt = sum(len(d['turns']) for d in dialogs)
    seek = [r for d in dialogs for r in d['turns'] if r['speaker'] == 'seeker']
    S['scale'] = dict(dialogs=len(dialogs), turns=nt, seeker_turns=len(seek),
                      seeker_turns_with_state=sum(1 for r in seek if r['state_llm']),
                      feedback_points=len(segs), stats=dict(st))
    # field distributions
    fd = {f: Counter() for f in STATE}
    for r in seek:
        for f, v in r['state_llm'].items():
            fd[f][str(v)] += 1
    S['fields'] = {f: dict(c.most_common(10)) for f, c in fd.items()}
    # prefix audit
    pa = {}
    for s in SCHEDULES:
        fut = Counter(r['exposure'][s]['future_seeker_turns'] for r in seek)
        rates = {}
        for f in ('emotion_intensity', 'behavior', 'stage_of_change', 'reliability'):
            rb, nb = _rate(boundary[s], f, True); rw, nw = _rate(boundary[s], f, False)
            rates[f] = dict(change_at_boundary=round(rb, 4) if rb is not None else None, n_boundary=nb,
                            change_within=round(rw, 4) if rw is not None else None, n_within=nw,
                            ratio=round(rb / rw, 3) if rb and rw else None)
        pa[s] = dict(future_seeker_turns=dict(sorted(fut.items())),
                     share_zero_future=round(fut[0] / max(1, len(seek)), 4), label_change=rates)
    byk = defaultdict(lambda: [0, 0])
    for d in dialogs:
        lab = [r['state_llm'] for r in d['turns'] if r['speaker'] == 'seeker']
        for k in range(1, len(lab)):
            if 'stage_of_change' in lab[k] and 'stage_of_change' in lab[k - 1]:
                byk[k][0] += lab[k]['stage_of_change'] != lab[k - 1]['stage_of_change']; byk[k][1] += 1
    pa['stage_change_by_k'] = {k: round(a / b, 3) for k, (a, b) in sorted(byk.items()) if b >= 100}
    pa['schedule_identifiable'] = False
    pa['finding'] = ('boundary-vs-within ratios are confounded by position (boundary status is a function of k); the '
                     'per-k change curve rises smoothly with no periodic spike for any schedule, so the window actually '
                     'used is not recoverable. Policy: ESCA labels are retrospective (write-time) state only; never a '
                     'request-time target at turn k; legal when the input covers the w8s4 upper-bound visible span.')
    S['prefix_audit'] = pa
    # feedback
    sc = Counter(s['score'] for s in segs)
    tot = sum(sc.values())
    S['feedback'] = dict(points=tot, dist=dict(sorted(sc.items())),
                         share_4_5=round((sc[4] + sc[5]) / tot, 4) if tot else None,
                         multi_strategy_segments=round(sum(1 for s in segs if len(s['distinct_strategies']) > 1) / max(1, tot), 4),
                         single_strategy_segments=sum(1 for s in segs if len(s['distinct_strategies']) == 1),
                         empty_block=sum(1 for s in segs if not s['rated_supporter_utts']))
    # rater leniency: between-dialog vs within-dialog variance of the score
    by = defaultdict(list)
    for s in segs:
        if s['score'] is not None:
            by[s['family_id']].append(s['score'])
    allv = [v for vs in by.values() for v in vs]
    within = [v - stt.mean(vs) for vs in by.values() if len(vs) > 1 for v in vs]
    S['feedback']['variance_total'] = round(stt.pvariance(allv), 4) if allv else None
    S['feedback']['variance_within_dialog'] = round(stt.pvariance(within), 4) if within else None
    S['feedback']['dialogs_constant_score'] = sum(1 for vs in by.values() if len(set(vs)) == 1)
    S['feedback']['dialogs'] = len(by)
    # cues vs score (politeness != success; negative != wrong)
    cv = {}
    for c in CUES:
        xs = [s['score'] for s in segs if c in s['reaction']['cues'] and s['score'] is not None]
        cv[c] = dict(n=len(xs), mean=round(stt.mean(xs), 3) if xs else None,
                     share_le3=round(sum(1 for x in xs if x <= 3) / len(xs), 3) if xs else None)
    xs = [s['score'] for s in segs if not s['reaction']['cues'] and s['score'] is not None]
    cv['none'] = dict(n=len(xs), mean=round(stt.mean(xs), 3) if xs else None,
                      share_le3=round(sum(1 for x in xs if x <= 3) / len(xs), 3) if xs else None)
    S['cues_vs_score'] = cv
    # score vs LLM state change (emotion intensity drop) and survey
    pairs = [(s['score'], s['state_before_llm']['emotion_intensity'] - s['state_after_llm']['emotion_intensity'])
             for s in segs if s['state_before_llm'] and s['state_after_llm'] and s['score'] is not None
             and isinstance(s['state_before_llm'].get('emotion_intensity'), int)
             and isinstance(s['state_after_llm'].get('emotion_intensity'), int)]
    S['score_vs_llm_intensity_drop'] = dict(n=len(pairs), spearman=spearman(pairs))
    conv = []
    for d in dialogs:
        sv = d['survey']['seeker']
        sc_ = [s['score'] for s in segs if s['family_id'] == d['family_id'] and s['score'] is not None]
        if sc_ and sv.get('initial_emotion_intensity') and sv.get('final_emotion_intensity'):
            conv.append((stt.mean(sc_), sv['initial_emotion_intensity'] - sv['final_emotion_intensity']))
    S['conversation_level'] = dict(n=len(conv), spearman_mean_turn_score_vs_self_reported_drop=spearman(conv))
    # stage transitions after a rated block (conditional-utilization view; single-strategy blocks only)
    tr = defaultdict(lambda: Counter())
    for s in segs:
        if len(s['distinct_strategies']) == 1 and s['state_before_llm'] and s['score'] is not None:
            stg = s['state_before_llm'].get('stage_of_change')
            tr[(s['distinct_strategies'][0], stg)][s['score']] += 1
    S['single_strategy_by_stage'] = {f'{k[0]}|{k[1]}': dict(n=sum(c.values()),
                                     mean=round(sum(a * b for a, b in c.items()) / sum(c.values()), 3))
                                     for k, c in sorted(tr.items()) if sum(c.values()) >= 30}
    return S


def spearman(pairs):
    if len(pairs) < 3:
        return None
    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i]); r = [0.0] * len(v); i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for q in range(i, j + 1):
                r[o[q]] = (i + j) / 2
            i = j + 1
        return r
    x, y = rank([p[0] for p in pairs]), rank([p[1] for p in pairs])
    mx, my = stt.mean(x), stt.mean(y)
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    den = (sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)) ** 0.5
    return round(num / den, 4) if den else None


if __name__ == '__main__':
    main()
