"""External-asset candidates for NAC (f0bd400b items 1-3, 5): ESConv+ESCA, ESConv feedback, ESCoT -> four capability pools.

  python -I ext_candidates.py --esconv-esca DIR --escot train.json val.json test.json --esconv ESConv.json \
      --fit-rows fit.private.jsonl --sem-annotations DIR --sem-packets DIR --forbidden txt --out DIR

Stdlib only. Candidates are NOT training rows: each carries the learning object, the exact visible-input span, the target,
where the label comes from (crowd / llm / heuristic / teacher) and the use policy. Nothing here is added to any training
package (second training is not approved).

Capabilities
  semantic              ESCA seeker state as RETROSPECTIVE (write-time) state of a history unit; input must cover the
                        conservative visible span (prefix audit: annotation window unknown -> never a request-time target)
  evidence_relation     (a) ESConv rated supporter block -> seeker reaction (crowd score + heuristic cue kept apart);
                        (b) verified history FEEDBACK lines from our own 627 teacher annotations (H# source);
                        (c) ESCoT inferred stimulus/appraisal -> best supporting seeker utterance (lexical binding score)
  conditional_util      single-strategy ESConv blocks: pre-state (LLM) x strategy -> dialogue-relative crowd outcome;
                        ESCoT: does the strategy reason actually use the state (overlap with emotion/stimulus/appraisal)
  skill_execution       ESCoT state -> strategy -> reason -> response, card-mapped (A info, B practical, C-related imagery,
                        else generic); ESConv: pointers only (supporter text is never a target)
Overlap with train_candidate_r2 / semantic packets is measured on content (utterance hits), because NAC fit families are
opaque 'nacf-*' ids built partly from public dialogues.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics as stt
from collections import Counter, defaultdict
from pathlib import Path

CARD_ESCONV = {'Providing Suggestions': 'B', 'Information': 'A'}
CARD_ESCOT = {'Providing Suggestions': 'B', 'Information': 'A', 'Homework Assignments': 'B', 'Imagery': 'C_related'}
STOP = set('the a an and or but to of in on for with at by from is are was were be been being it its this that these those '
           'i you he she they we me my your his her their our them us as so if then than too very can could would should '
           'will just not no do does did have has had about into over more most some any all what which who whom how why '
           'when where there here also feel feels feeling seeker supporter'.split())
LINK_MIN = 1          # distinct non-template >=40-char exact utterances; conservative (a missed link can leak)
FB_FROM_CUE = [('correct', 'correct'), ('reject', 'reject'), ('result', 'report_result'), ('accept', 'accept'),
               ('plan', 'accept')]


def norm(s):
    return re.sub(r'\s+', '', str(s)).lower()


def toks(s):
    return {w for w in re.findall(r"[a-z']+", str(s).lower()) if w not in STOP and len(w) > 2}


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def jl(p):
    with open(p) as f:
        return [json.loads(l) for l in f if l.strip()]


def wjl(p, rows):
    with open(p, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')


LICENSES = {
    'esconv': dict(license='CC BY-NC 4.0 (official repo LICENSE; README: academic research)', sft='allowed for '
                   'non-commercial research with attribution; already the source of A fit packages'),
    'esca': dict(license='repo code MIT; annotations derive from ESConv (CC BY-NC 4.0) + LLM labels', sft='research '
                 'training allowed under the ESConv terms (non-commercial, attribution); ESCA knowledge base not used'),
    'escot': dict(license='NONE FOUND (repo at the pinned commit has no LICENSE; README/paper state no data licence)',
                  sft='BLOCKED: analysis / reference only, never a training target, until a licence is confirmed'),
}


class Groups:
    """Union-find over source nodes (fit:<family>, esconv:<dialog>). One conversation reused by several NAC families
    (or one family built from several dialogues) ends up in ONE group; splits, family CV and independent evaluation
    use the group, never the first linked family."""

    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)

    def members(self):
        out = defaultdict(set)
        for x in list(self.p):
            out[self.find(x)].add(x)
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--esconv-esca', required=True)
    ap.add_argument('--escot', nargs=3, required=True, metavar=('TRAIN', 'VAL', 'TEST'))
    ap.add_argument('--esconv', required=True)
    ap.add_argument('--fit-rows', nargs='+', required=True)
    ap.add_argument('--sem-annotations', required=True)
    ap.add_argument('--sem-packets', required=True)
    ap.add_argument('--sem-held', required=True, help='semantic_v1_HELD (CASE_MAP: case_id -> family_id)')
    ap.add_argument('--forbidden', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--gate-weak-esconv', help='skill_esconv_v1 applicability rows to re-key by source group')
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    src = Path(a.esconv_esca)
    dialogs = {d['family_id']: d for d in jl(src / 'dialogs.private.jsonl')}
    segs = jl(src / 'feedback_segments.private.jsonl')
    forbidden = set(Path(a.forbidden).read_text().split())
    S = {'protocol': 'nac-b-ext-candidates-v2'}

    # ---------- overlap: ESConv dialogues reused inside NAC fit material (content, not ids) ----------
    es = json.loads(Path(a.esconv).read_text())
    uidx = defaultdict(set)
    for i, d in enumerate(es):
        for u in d['dialog']:
            k = norm(u['content'])
            if len(k) >= 40:
                uidx[k].add(i)
    template = {k for k, v in uidx.items() if len(v) > 2}   # greetings etc. shared by >2 dialogues identify nothing
    def keys(text):
        out = set()
        for line in re.split(r'\n+', text):
            # strip simple speaker prefixes used by renderers
            line = re.sub(r'^\s*(\[?[A-Za-z#0-9 _-]{1,20}\]?\s*[:：])\s*', '', line)
            k = norm(line)
            if k in uidx and k not in template:
                out.add(k)
        return out
    def hits(text):
        h = Counter()
        for k in keys(text):
            for i in uidx[k]:
                h[i] += 1
        return h
    fam_keys = defaultdict(set)                           # nacf family -> DISTINCT identifying utterances
    fit_fams = set()
    for p in a.fit_rows:
        for r in jl(p):
            fit_fams.add(r['family_id'])
            fam_keys[r['family_id']] |= keys('\n'.join(m.get('content', '') for m in r.get('messages', [])))
    fit_link = defaultdict(Counter)                       # nacf family -> esconv idx -> distinct utterance hits
    for f, ks in fam_keys.items():
        for k in ks:
            for i in uidx[k]:
                fit_link[f][i] += 1
    case_fam = {r['case_id']: r.get('family_id') or r['history_ids'][0].split(':')[0]
                for r in jl(Path(a.sem_held) / 'CASE_MAP.private.jsonl')}
    pk_keys = defaultdict(set)
    for p in sorted(Path(a.sem_packets).glob('batch_*.json')):
        pk = json.loads(p.read_text())
        for c in pk['cases']:
            txt = '\n'.join(str(r.get('text', '')) for r in c.get('history', []))
            txt += '\n' + str(c.get('current_user_message', ''))
            pk_keys[case_fam[c['case_id']]] |= keys(txt)
    pk_link = defaultdict(Counter)
    for f, ks in pk_keys.items():
        for k in ks:
            for i in uidx[k]:
                pk_link[f][i] += 1
    linked = {f: {i for i, n in c.items() if n >= LINK_MIN} for f, c in fit_link.items()}
    esconv_in_fit = {i for v in linked.values() for i in v}
    pk_esconv = {i for c in pk_link.values() for i, n in c.items() if n >= LINK_MIN}
    S['overlap'] = dict(
        fit_families=len(fit_fams),
        fit_families_with_esconv_content=sum(1 for v in linked.values() if v),
        esconv_dialogs_in_fit_rows=len(esconv_in_fit),
        esconv_dialogs_in_fit_rows_forbidden=sum(1 for i in esconv_in_fit if f'esconv_{i:04d}' in forbidden),
        esconv_dialogs_in_semantic_packets=len(pk_esconv),
        template_utterances_ignored=len(template),
        rule='an ESConv dialogue with >=LINK_MIN (1) DISTINCT exact utterance (>=40 chars, not a template shared by >2 dialogues) '
             'in a fit family is linked to it; groups = connected components (v2: v1 counted repeated rows)')
    esconv_to_fit = defaultdict(set)
    for f, v in linked.items():
        for i in v:
            esconv_to_fit[i].add(f)
    for i in pk_esconv:
        for f, c in pk_link.items():
            if c.get(i, 0) >= LINK_MIN:
                esconv_to_fit[i].add(f)
    def fam_key(fid):
        i = int(fid.split('_')[1])
        return sorted(esconv_to_fit[i]) if i in esconv_to_fit else None
    G = Groups()
    for f in fit_fams | set(pk_link):
        G.find('fit:' + f)
    for i in range(len(es)):
        G.find(f'esconv:{i:04d}')
    for i, fs in esconv_to_fit.items():
        for f in fs:
            G.union(f'esconv:{i:04d}', 'fit:' + f)
    comps = G.members()
    gid = {}
    for root, mem in comps.items():
        g = 'grp-' + sha('|'.join(sorted(mem)))[:12] if len(mem) > 1 else sorted(mem)[0].split(':', 1)[1]
        for m_ in mem:
            gid[m_] = g
    ext_id = lambda node: ('esconv_' + node.split(':', 1)[1]) if node.startswith('esconv:') else node.split(':', 1)[1]
    forb_groups = {gid[m_] for m_ in gid if ext_id(m_) in forbidden}
    def group_of(fid):                                    # fid: esconv_XXXX or a NAC family id
        node = f'esconv:{int(fid.split("_")[1]):04d}' if fid.startswith('esconv_') else 'fit:' + fid
        return gid.get(node, fid)
    multi = [m_ for m_ in comps.values() if len(m_) > 1]
    S['source_groups'] = dict(
        nodes=len(gid), groups=len(comps), multi_member_groups=len(multi),
        size_hist=dict(Counter(len(m_) for m_ in multi)),
        groups_with_two_or_more_fit_families=sum(1 for m_ in multi if sum(x.startswith('fit:') for x in m_) >= 2),
        groups_with_two_or_more_esconv=sum(1 for m_ in multi if sum(x.startswith('esconv:') for x in m_) >= 2),
        forbidden_groups=len(forb_groups),
        rule='connected components over every fit-family <-> ESConv-dialogue content link; a group containing any '
             'forbidden member is forbidden as a whole')

    cands = defaultdict(list)

    # ---------- semantic: ESCA retrospective state ----------
    for fid, d in dialogs.items():
        for r in d['turns']:
            if r['speaker'] != 'seeker' or not r.get('state_llm'):
                continue
            vis = max(e['visible_through_t'] for e in r['exposure'].values())
            cands['semantic'].append(dict(
                cand_id=sha(f'sem|{fid}|{r["t"]}')[:16], capability='semantic', source='esca_llm_state',
                family_id=fid, linked_fit_families=fam_key(fid), unit_t=r['t'], input_through_t=vis,
                target={k: r['state_llm'].get(k) for k in ('stage_of_change', 'behavior', 'emotion_intensity')},
                label_source='llm_3vote', use_policy='write_time_only (retrospective unit state; input must reach '
                'input_through_t; never a request-time target)', uncertainty='window schedule unrecoverable'))

    # ---------- evidence relation (a): ESConv block -> reaction ----------
    for s in segs:
        if s['reaction']['t'] is None:
            continue
        cue = s['reaction']['cues']
        prov = next((fb for c, fb in FB_FROM_CUE if c in cue), 'unknown')
        cands['evidence_relation'].append(dict(
            cand_id=sha(f'er|{s["seg_id"]}')[:16], capability='evidence_relation', source='esconv_feedback_block',
            family_id=s['family_id'], linked_fit_families=fam_key(s['family_id']),
            rated_supporter_utts=s['rated_supporter_utts'], reaction_t=s['reaction']['t'],
            target=dict(feedback_kind_provisional=prov, crowd_score=s['score'], cues=cue,
                        later_cues=(s['later'] or {}).get('cues')),
            label_source='crowd_score + heuristic_cue (separate)', binding=s['binding'],
            use_policy='kind needs teacher verification before training; score is never a strategy label'))
    # ---------- evidence relation (b): verified history FEEDBACK from our 627 ----------
    nb = 0
    for p in sorted(Path(a.sem_annotations).glob('batch_*.jsonl')):
        for r in jl(p):
            for ln in r['lines']:
                m = re.match(r'FEEDBACK:\s*(\w+)\s*\|\s*(H\d+)\s*"(.+)"\s*$', ln)
                if not m:
                    continue
                nb += 1
                cands['evidence_relation'].append(dict(
                    cand_id=sha(f'erh|{r["case_id"]}|{ln}')[:16], capability='evidence_relation',
                    source='nac_teacher_history_feedback', family_id=case_fam.get(r['case_id']), case_id=r['case_id'],
                    target=dict(feedback_kind=m.group(1), source_unit=m.group(2), quote=m.group(3)),
                    label_source='teacher (quote-verified at annotation)',
                    use_policy='fit family; history-unit reaction for write-time state; runtime FEEDBACK stays NOW-only'))

    # ---------- conditional utilization: single-strategy ESConv blocks ----------
    by = defaultdict(list)
    for s in segs:
        if s['score'] is not None:
            by[s['family_id']].append(s['score'])
    mu = {f: stt.mean(v) for f, v in by.items()}
    const = {f for f, v in by.items() if len(set(v)) == 1}
    weak_rel = []
    for s in segs:
        if len(s['distinct_strategies']) != 1 or s['score'] is None:
            continue
        st_ = s['distinct_strategies'][0]
        rel = round(s['score'] - mu[s['family_id']], 3)
        cands['conditional_util'].append(dict(
            cand_id=sha(f'cu|{s["seg_id"]}')[:16], capability='conditional_util', source='esconv_single_strategy_block',
            family_id=s['family_id'], linked_fit_families=fam_key(s['family_id']), strategy=st_,
            card=CARD_ESCONV.get(st_), pre_state_llm=s['state_before_llm'], pre_state_t=s['state_before_t'],
            outcome=dict(score=s['score'], dialogue_relative=rel, dialogue_constant=s['family_id'] in const,
                         reaction_cues=s['reaction']['cues']),
            label_source='crowd (relative to the same rater) + llm pre-state',
            use_policy='condition->outcome statistics and gate weak labels; not a single-strategy credit for a block '
                       'with several strategies'))
        # weak gate rows, dialogue-relative (rater leniency removed), cards A/B only
        card = CARD_ESCONV.get(st_)
        if card and s['family_id'] not in const and abs(rel) >= 0.5:
            d = dialogs[s['family_id']]
            q = ' '.join(r['text'] for r in d['turns'] if r['speaker'] == 'seeker' and
                         r['t'] < (s['state_before_t'] if s['state_before_t'] is not None else -1) + 1)[-600:]
            prev_seek = [r for r in d['turns'] if r['speaker'] == 'seeker' and s['state_before_t'] is not None
                         and r['t'] == s['state_before_t']]
            if prev_seek:
                weak_rel.append(dict(source='esconv_relative_feedback', family_id=group_of(s['family_id']),
                                     esconv_family=s['family_id'], card=card,
                                     query=prev_seek[0]['text'], fit='fits' if rel > 0 else 'not_now',
                                     feedback=s['score'], rel=rel, row_id=sha(f'wr|{s["seg_id"]}|{card}')[:16]))

    # ---------- ESCoT ----------
    escot = []
    for split, p in zip(('train', 'val', 'test'), a.escot):
        for x in json.loads(Path(p).read_text()):
            x['_split'] = split; escot.append(x)
    # family = connected items sharing the first three utterances
    def fkey(x):
        return sha('|'.join(norm(t['content']) for t in x['original_data']['dialog'][:3]))[:12]
    fam_split = defaultdict(set)
    for x in escot:
        fam_split[fkey(x)].add(x['_split'])
    protected = [dict(escot_id=x['id'], split=x['_split']) for x in escot if x['_split'] != 'train']
    escot = [x for x in escot if x['_split'] == 'train']      # official val/test protected (never a candidate)
    S['escot_protected'] = dict(items=len(protected), splits=dict(Counter(r['split'] for r in protected)))
    S['escot'] = dict(items=len(escot), families=len(fam_split),
                      families_across_splits=sum(1 for v in fam_split.values() if len(v) > 1),
                      strategies=dict(Counter(x['original_data']['strategy'] for x in escot)))
    bind_scores, reason_use = [], []
    for x in escot:
        od, cot = x['original_data'], x['cot_data']
        fid = 'escot_' + fkey(x)
        seeker = [(n, t['content']) for n, t in enumerate(od['dialog']) if t['speaker'] == 'seeker']
        last_seek = max((n for n, _ in seeker), default=-1)
        for field, kind in (('emotion_stimuli', 'event_or_situation'), ('individual_appraisal', 'appraisal'),
                            ('emotion', 'feeling')):
            ft = toks(cot[field])
            best, bs = None, 0.0
            for n, txt in seeker:
                sc = len(ft & toks(txt)) / max(1, len(ft))
                if sc > bs:
                    best, bs = n, sc
            bind_scores.append((field, bs))
            cands['evidence_relation' if field != 'emotion' else 'semantic'].append(dict(
                cand_id=sha(f'ec|{x["id"]}|{field}')[:16],
                capability='evidence_relation' if field != 'emotion' else 'semantic',
                source='escot_inferred_state', family_id=fid, escot_id=x['id'], escot_split=x['_split'],
                target=dict(kind=kind, text=cot[field], best_support_turn=best, support_overlap=round(bs, 3),
                            support_is_current=(best == last_seek)),
                label_source='llm (ESCoT CoT)', synthetic_dialogue=True,
                use_policy='status=inferred; bound only if support_overlap>=0.5 else an UNKNOWN-style example '
                           '(do not assert an unsupported mental state)'))
        st_ = od['strategy']
        rt = toks(cot['strategy_reason'])
        use = {f: round(len(rt & toks(cot[f])) / max(1, len(toks(cot[f]))), 3)
               for f in ('emotion', 'emotion_stimuli', 'individual_appraisal')}
        reason_use.append(max(use.values()))
        cands['conditional_util'].append(dict(
            cand_id=sha(f'ecu|{x["id"]}')[:16], capability='conditional_util', source='escot_strategy_reason',
            family_id=fid, escot_id=x['id'], escot_split=x['_split'], strategy=st_, card=CARD_ESCOT.get(st_, 'G'),
            target=dict(reason=cot['strategy_reason'], reason_uses_state=use),
            label_source='llm (ESCoT CoT)', synthetic_dialogue=True,
            use_policy='auxiliary rationale (never rendered at runtime); one valid strategy, not the only one'))
        cands['skill_execution'].append(dict(
            cand_id=sha(f'ese|{x["id"]}')[:16], capability='skill_execution', source='escot_cot_response',
            family_id=fid, escot_id=x['id'], escot_split=x['_split'], strategy=st_, card=CARD_ESCOT.get(st_, 'G'),
            target=dict(state=dict(emotion=cot['emotion'], stimuli=cot['emotion_stimuli'],
                                   appraisal=cot['individual_appraisal']),
                        reason=cot['strategy_reason'], response=od['response']),
            input_turns=len(od['dialog']), label_source='llm (synthetic dialogue + CoT + response)',
            synthetic_dialogue=True,
            use_policy='execution exemplar for card-mapped strategies; LLM style -> low weight, never sole positive'))

    # ---------- source groups + licence gate on every candidate ----------
    dropped_forbidden = Counter()
    for k in list(cands):
        keep = []
        for r in cands[k]:
            f = r.get('family_id') or ''
            r['group_id'] = f if f.startswith('escot_') else group_of(f) if f else None
            if r['group_id'] in forb_groups:
                dropped_forbidden[k] += 1; continue
            lic = 'escot' if f.startswith('escot_') else 'esca' if r['source'].startswith('esca') else 'esconv'
            r['licence'] = lic
            r['sft_allowed'] = lic != 'escot'
            keep.append(r)
        cands[k] = keep
    S['dropped_forbidden_group'] = dict(dropped_forbidden)
    S['licences'] = LICENSES
    weak_rel = [r for r in weak_rel if r['family_id'] not in forb_groups]
    # ---------- write ----------
    files = {}
    p = out / 'SOURCE_GROUPS.private.json'
    p.write_text(json.dumps(dict(sorted(gid.items())), indent=0))
    files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    p = out / 'ESCOT_PROTECTED.private.json'
    p.write_text(json.dumps(protected, indent=0))
    files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    if a.gate_weak_esconv:
        rk = []
        for r in jl(a.gate_weak_esconv):
            g = group_of(r['family_id'])
            if g in forb_groups:
                continue
            rk.append(dict(r, esconv_family=r['family_id'], family_id=g))
        p = out / 'gate_weak_esconv_v1_grouped.private.jsonl'; wjl(p, rk)
        files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
        S['gate_weak_esconv_grouped'] = len(rk)
    for k, rows in cands.items():
        p = out / f'{k}.private.jsonl'; wjl(p, rows); files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    p = out / 'gate_weak_esconv_relative.private.jsonl'; wjl(p, weak_rel)
    files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    S['counts'] = {k: dict(rows=len(v), by_source=dict(Counter(r['source'] for r in v)),
                           families=len({r['family_id'] for r in v})) for k, v in cands.items()}
    S['history_feedback_lines'] = nb
    S['gate_weak_relative'] = dict(rows=len(weak_rel), labels=dict(Counter(f"{r['card']}:{r['fit']}" for r in weak_rel)),
                                   families=len({r['family_id'] for r in weak_rel}))
    bs = defaultdict(list)
    for f, s in bind_scores:
        bs[f].append(s)
    S['escot_binding'] = {f: dict(n=len(v), share_ge_0_5=round(sum(1 for s in v if s >= 0.5) / len(v), 3),
                                  median=round(stt.median(v), 3)) for f, v in bs.items()}
    S['escot_reason_uses_state'] = dict(median_max_overlap=round(stt.median(reason_use), 3),
                                        share_ge_0_3=round(sum(1 for v in reason_use if v >= 0.3) / len(reason_use), 3))
    cu = [r for r in cands['conditional_util'] if r['source'] == 'esconv_single_strategy_block']
    tab = defaultdict(list)
    for r in cu:
        if r['pre_state_llm'] and not r['outcome']['dialogue_constant']:
            tab[(r['strategy'], r['pre_state_llm'].get('stage_of_change'))].append(r['outcome']['dialogue_relative'])
    S['conditional_esconv_relative'] = {f'{k[0]}|{k[1]}': dict(n=len(v), mean_rel=round(stt.mean(v), 3))
                                        for k, v in sorted(tab.items()) if len(v) >= 25}
    p = out / 'ESCONV_TO_FIT.private.json'
    p.write_text(json.dumps({f'esconv_{i:04d}': sorted(v) for i, v in sorted(esconv_to_fit.items())}, indent=0))
    files[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    S['files'] = files
    (out / 'SUMMARY.json').write_text(json.dumps(S, indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in S.items() if k != 'files'}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
