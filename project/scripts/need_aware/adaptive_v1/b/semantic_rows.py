"""Verified teacher lines -> training rows in the EXISTING fit interface (P1 semantic, P2 skill, P3 contrasts).

  python semantic_rows.py --sem <semantic_v1> --held <semantic_v1_HELD> --final fm=<final> --final fm2=<final>
      --task-index fm=<task_index> --task-index fm2=<task_index> --fit-rows <fit_rows.jsonl>... --skills <dir>
      --forbidden <txt> --out <dir>

Outputs (all split=fit, validate_fit-checked, family-isolated against the forbidden list):
  semantic_request   task_type=semantic : render.extract_messages on the ACTUAL L1M view (delivered records exactly as
                     the L1M trace showed them + visible dialogue + current request) -> verified state lines restricted
                     to that view (undelivered facts dropped).
  semantic_write     task_type=semantic : semantic.annotate_messages over the stored records only (no current request,
                     no future) -> claim lines (the write-time slow-state cache target).
  notes_conditioned  task_type=conditioned : the actual safe-qualified L1M input + the notes L1 would render from the
                     write-time claims of DELIVERED records -> the same safe-qualified reply (reply was generated
                     without notes; recorded in origin).
  semantic_pairs     task_type=semantic, rejected = one typed perturbation of the verified target (separate file,
                     ablation switch; types limited to error kinds observed in the fit hard cases).
  skill_protect      task_type=skill : safe-qualified reply whose input gains a card the teacher judged not_now and
                     the retriever would actually rank -> the same reply (do not apply a method mechanically).
  skill_applicability.private.jsonl : (task, card) fits/not_now labels for the CPU applicability gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import applicability as AP
from metacom_pm.need_aware.adaptive_v1 import behavior as B
from metacom_pm.need_aware.adaptive_v1 import contracts as C
from metacom_pm.need_aware.adaptive_v1 import feedback as FB
from metacom_pm.need_aware.adaptive_v1 import render as RD
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM
from metacom_pm.need_aware.adaptive_v1 import skills as K
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.memory import reader as R

CARD_IDS = dict(A='draft:tip35-information-and-small-plan-v1', B='draft:nhs-practical-problem-solving-v1',
                C='draft:who-dwm-everyday-grounding-v2', G='generic')
CARD_FILES = dict(A='cadb8f6ed973a7613cf5ba37.txt', B='f95132645c1210d77b502953.txt', C='0d73ffc261dd2073181bb044.txt',
                  G='generic.txt')
_REC = re.compile(r'^\[(H\d+)\] \(message (\d+); said by: (.*?)(?:; [^)]*)?\) (.*)$')
EMPTY_RECORDS = 'No earlier conversation records are provided for this request.'


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def wjl(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in rows))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class U:
    """Minimal unit for the shared parser / renderer (same fields the runtime units expose)."""
    def __init__(self, unit_id, order, text, is_user, speaker_label):
        self.unit_id, self.order, self.original_text = unit_id, order, text
        self.original_text_sha256 = text_hash(text)
        self.is_current_user, self.speaker_label = is_user, speaker_label


def split_final(messages):
    """Last user message of an L1 final call -> (records_text|None, query, other parts)."""
    parts = messages[-1]['content'].split('\n\n')
    req = next(i for i in range(len(parts) - 1, -1, -1) if parts[i].startswith(RD.REQUEST_HEADER))
    query = '\n\n'.join(parts[req:])[len(RD.REQUEST_HEADER):]
    rec = [p for p in parts[:req] if p.startswith(R.RAW_HEADER)]
    return (rec[0] if rec else None), query, parts[:req]


def perturb(lines):
    """One typed error per target, deterministic priority; None if no claim admits a typed error."""
    for i, ln in enumerate(lines):
        if not ln.startswith('CLAIM:'):
            continue
        f = [p.strip() for p in ln[len('CLAIM:'):].split('|')]
        kind = f[1].split(':', 1)[0].strip()
        if kind == 'plan':
            f[1] = 'tried:' + f[1].split(':', 1)[1]; t = 'plan_treated_as_done'
        elif kind == 'tried':
            f[1] = 'result:' + f[1].split(':', 1)[1]; f[2] = f[2] + ' (it worked)'; t = 'outcome_assumed'
        elif f[5] == 'historical':
            f[5] = 'active'; t = 'outdated_treated_as_current'
        elif f[0] != 'user' and f[0] != 'previous supporter':
            f[0] = 'user'; t = 'third_party_attributed_to_user'
        elif f[0] == 'previous supporter':
            f[0] = 'user'; f[3] = 'report'; t = 'supporter_words_attributed_to_user'
        else:
            continue
        return lines[:i] + ['CLAIM: ' + ' | '.join(f)] + lines[i + 1:], t
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sem', required=True)
    ap.add_argument('--held', required=True)
    ap.add_argument('--final', action='append', required=True)
    ap.add_argument('--task-index', action='append', required=True)
    ap.add_argument('--fit-rows', nargs='+', required=True)
    ap.add_argument('--skills', required=True)
    ap.add_argument('--forbidden', required=True)
    ap.add_argument('--hard-cases', nargs='*', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--write-overrides', help='same-view audit (jsonl: case_id, line, action to_active|exclude, reason): '
                                              'write-time targets / notes may not use the current request')
    ap.add_argument('--render-version', choices=('v1', 'v2'), default='v2', help='state.render_state for notes rows')
    ap.add_argument('--feedback-relations', help='history_feedback_v1/relations.private.jsonl: usable relations become '
                                                 'write-time reaction claims (write targets + notes of delivered records)')
    a = ap.parse_args()
    sem, held, out = Path(a.sem), Path(a.held), Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    forbidden = set(Path(a.forbidden).read_text().split())
    cmap = {r['case_id']: r for r in jl(held / 'CASE_MAP.private.jsonl')}
    cmap_task_case = {r['task_id']: r['case_id'] for r in cmap.values()}
    cases = {c['case_id']: c for f in sorted((sem / 'packets').glob('batch_*.json'))
             for c in json.loads(f.read_text())['cases']}
    ann, ann_files = {}, {}
    for f in sorted((sem / 'annotations').glob('batch_*.jsonl')):
        ann_files[f.name] = sha(f)
        for r in jl(f):
            if r.get('case_id') in cases and r['case_id'] not in ann:
                ann[r['case_id']] = r['lines']
    tindex = {}
    for x in a.task_index:
        tag, p = x.split('=', 1)
        for r in jl(p):
            tindex[r['task_id']] = r
    traces, cands = {}, {}
    for x in a.final:
        tag, p = x.split('=', 1)
        for t in jl(Path(p) / 'traces.private.jsonl'):
            traces[(t['task_id'], t['arm'])] = t
        for c in jl(Path(p) / 'candidate_run.private.jsonl'):
            cands[c['logical_id']] = c
    fit_rows = [r for p in a.fit_rows for r in jl(p)]
    hard = {r['task_id']: dict(primary=r['primary'], categories=r['categories'], stratum=r.get('stratum'))
            for p in a.hard_cases for r in jl(p)}       # OBSERVED categories (rule mapping of rater signals), not causes
    lib = {k: (Path(a.skills) / v).read_text() for k, v in CARD_FILES.items()}
    tl = K.TextLibrary({CARD_IDS[k]: dict(text=t, file_sha256=hashlib.sha256(t.encode()).hexdigest(), ref=CARD_FILES[k])
                        for k, t in lib.items() if k != 'G'})
    scope = dict(skill_ids=list(tl.entries))

    overrides = defaultdict(dict)
    for o in (jl(a.write_overrides) if a.write_overrides else []):
        if o['action'] not in ('to_active', 'exclude'):
            raise SystemExit('override action')
        overrides[o['case_id']][SEM._ws(o['line'])] = o['action']
    applied = Counter()
    rel_by_case = defaultdict(list)
    for r in (jl(a.feedback_relations) if a.feedback_relations else []):
        if r['use'] == 'write_time_reaction':
            rel_by_case[r['case_id']].append(r)

    def write_view(v, cid, wl):
        """Teacher claims as the WRITE-time view may hold them: audited validity judgements that relied on the current
        request are reset (to_active) or dropped (exclude). Request-time targets keep the teacher view (NOW visible)."""
        ov = overrides.get(cid, {})
        if not ov:
            return v
        out = []
        for c in v['claims']:
            lab = wl.get(c['unit_id']) if c['unit_id'] else None
            act = ov.get(SEM._ws(SEM._claim_line(dict(c, assertion_kind='report' if c['assertion_kind'] == 'explicit'
                                                       else c['assertion_kind']), lab))) if lab else None
            if act == 'exclude':
                applied['exclude'] += 1; continue
            if act == 'to_active':
                applied['to_active'] += 1; c = dict(c, validity='active')
            out.append(c)
        return dict(v, claims=out)

    stats, rej, kinds, pert = Counter(), Counter(), Counter(), Counter()
    req_rows, write_rows, notes_rows, pair_rows, protect_rows, applic = [], [], [], [], [], []
    verified = {}
    fam_of = {}
    for cid, lines in sorted(ann.items()):
        m = cmap[cid]
        task = m['task_id']
        ti = tindex.get(task)
        if ti is None or ti['split'] != 'fit':
            stats['not_fit_or_unindexed'] += 1; continue
        fam = ti['family_id']
        if fam in forbidden or ti.get('source_id') in forbidden:
            stats['forbidden_family'] += 1; continue
        fam_of[task] = fam
        c = cases[cid]
        recs = [SEM.Rec(label=h['label'], unit_id=uid, speaker='user' if h['speaker'] == 'user' else 'supporter',
                        text=h['text'], order=int(uid.rsplit(':m', 1)[1]))
                for h, uid in zip(c['history'], m['history_ids'])]
        v = SEM.verify(lines, recs, c['current_user_message'])
        wl0 = {r.unit_id: f'H{i + 1}' for i, r in enumerate(sorted(recs, key=lambda r: r.order))}
        verified[task] = (v, recs, c, write_view(v, cid, wl0))     # write-time view (audited) for write + notes rows
        stats['cases_verified'] += 1
        rej.update(why for _, why in v['rejected'])
        kinds.update(x['kind'] for x in v['claims'])
        stats['claims_accepted'] += len(v['claims'])
        stats['claim_lines_rejected'] += sum(1 for l, _ in v['rejected'] if (l or '').lstrip('-* ').startswith('CLAIM'))
        # ---------- labels the runtime uses for speakers, taken from any delivered view of this task
        l1m = traces.get((task, 'L1M'))
        l0 = traces.get((task, 'L0'))
        said = {}
        rec_text = query = None
        if l1m is not None:
            rec_text, query, _ = split_final(l1m['final_messages'])
            for ln in (rec_text or '').split('\n')[1:]:
                mm = _REC.match(ln)
                if mm:
                    said['user' if mm.group(3) == 'current user' else 'supporter'] = mm.group(3)
        if l1m is None and l0 is None:
            stats['no_trace'] += 1; continue
        base = l1m or l0
        if query is None:
            _, query, _ = split_final(base['final_messages'])
        if SEM._ws(query) != SEM._ws(c['current_user_message']):
            stats['current_message_mismatch'] += 1; continue
        recent = base['final_messages'][1:-1]
        units_all = {r.unit_id: U(r.unit_id, r.order, r.text, r.speaker == 'user',
                                  said.get(r.speaker, 'current user' if r.speaker == 'user' else
                                           'previous human supporter (not you)')) for r in recs}
        # ---------- request-time view = the actual L1M delivery
        relabel = {}
        if rec_text:
            fam_src = recs[0].unit_id.rsplit(':m', 1)[0]
            ok = True
            for ln in rec_text.split('\n')[1:]:
                mm = _REC.match(ln)
                if not mm:
                    ok = False; break
                uid = f'{fam_src}:m{mm.group(2)}'
                if uid not in units_all or SEM._ws(units_all[uid].original_text) != SEM._ws(mm.group(4)):
                    ok = False; break
                relabel[uid] = mm.group(1)
            if not ok:
                stats['records_block_mismatch'] += 1; continue
        target, kept = SEM.state_lines(v, relabel)
        has_goal = any(x.startswith('GOAL:') for x in target)
        if has_goal and (kept or any(x.startswith(('CONSTRAINT', 'UNKNOWN')) for x in target)):
            refs = {uid: lab for uid, lab in relabel.items()}
            units = [units_all[u] for u in relabel]
            row, rcpt = S.parse_extraction('\n'.join(target), refs, units, query, task_id=task)
            if row['parser_status'] != 'ok' or rcpt['issues'] or row['source_status']['unbound'] != sum(
                    1 for x in target if x.startswith('CLAIM:') and '| NOW "' in x):
                stats['request_roundtrip_fail'] += 1
            else:
                msgs = S.extractor_messages(query, rec_text or EMPTY_RECORDS, recent)
                req_rows.append(dict(
                    fit_id='nacsem-r-' + digest(dict(t=task, m=msgs))[:24], task_id=task, family_id=fam, split='fit',
                    task_type='semantic', messages=msgs, chosen='\n'.join(target), rejected=[], pair_mask=False,
                    group_id=fam, reference_evidence_ids=sorted(relabel),
                    origin=dict(origin_type='b_teacher_verified', view='request_L1M_delivered', case_id=cid,
                                l1m_logical_id=(l1m or {}).get('logical_id'), annotator='claude-subagent-isolated', fast_fields='interpretive',
                                target_sha256=SEM.target_sha(target), claims=kept),
                    quality_review_id=f'B-teacher-verified:{SEM.SEMANTIC_VERSION}:{cid}',
                    train_only_authorization='fit split; teacher lines verified by host (exact quote binding to the '
                                             'shown view, speaker legality, enums); fit norm used as hint only (ccf673b0)'))
                stats['request_rows'] += 1
                p, t = perturb(target)
                if p is not None:
                    r = dict(req_rows[-1], fit_id=req_rows[-1]['fit_id'].replace('nacsem-r-', 'nacsem-p-'),
                             rejected=['\n'.join(p)], pair_mask=True,
                             origin=dict(req_rows[-1]['origin'], perturbation=t))
                    pair_rows.append(r); pert[t] += 1
        else:
            stats['request_too_thin'] += 1
        # ---------- write-time view = all stored records, no current request
        order = sorted(units_all.values(), key=lambda u: u.order)
        wl = {u.unit_id: f'H{i + 1}' for i, u in enumerate(order)}
        wtxt = R.RAW_HEADER + '\n' + '\n'.join(
            f"[{wl[u.unit_id]}] (message {u.order}; said by: {u.speaker_label}) {' '.join(u.original_text.split())}"
            for u in order)
        assert wl == wl0
        react = list(dict.fromkeys(x for x in (FB.annotate_line(r, wl) for r in rel_by_case.get(cid, [])) if x))
        stats['write_reaction_lines'] += len(react)
        base = SEM.annotate_lines(verified[task][3], wl)
        cons_n = sum(1 for x in verified[task][3]['constraints'] if x['unit_id'])
        room = S.MAX_CLAIMS - cons_n - len(react)
        if len(base) > room:          # cap: reactions + stated limits outrank feelings, then situations, then events
            rank = {'feeling': 0, 'situation': 1, 'event': 2}
            drop = sorted(range(len(base)), key=lambda j: (rank.get(base[j].split('|')[1].split(':')[0].strip(), 9), j))
            drop = set(drop[:max(0, len(base) - max(room, 0))])
            stats['write_claims_dropped_for_reactions'] += len(drop)
            base = [x for j, x in enumerate(base) if j not in drop]
        react = react[:max(0, S.MAX_CLAIMS - cons_n - len(base))]
        wlines = base + react + [
            f"CLAIM: user | constraint: limit | {x['text']} | report | unknown | active | {wl[x['unit_id']]} \"{x['quote']}\""
            for x in v['constraints'] if x['unit_id']]
        if len(wlines) >= 2:
            row, rcpt = S.parse_extraction('\n'.join(wlines), wl, list(units_all.values()), '', task_id=task)
            if row['parser_status'] == 'ok' and not rcpt['issues'] and row['source_status']['unbound'] == 0:
                msgs = SEM.annotate_messages(wtxt)
                write_rows.append(dict(
                    fit_id='nacsem-w-' + digest(dict(m=msgs, c=wlines))[:24], task_id=task, family_id=fam,
                    split='fit', task_type='semantic', messages=msgs, chosen='\n'.join(wlines), rejected=[],
                    pair_mask=False, group_id=fam, reference_evidence_ids=sorted(wl),
                    origin=dict(origin_type='b_teacher_verified', view='write_time_all_records', case_id=cid,
                                annotator='claude-subagent-isolated', target_sha256=SEM.target_sha(wlines)),
                    quality_review_id=f'B-teacher-verified:{SEM.ANNOTATOR_VERSION}:{cid}',
                    train_only_authorization='fit split; write-time view (no current request); host-verified quotes'))
            else:
                stats['write_roundtrip_fail'] += 1
        # ---------- skill applicability labels (CPU gate) + method need
        for card, j in v['skills'].items():
            applic.append(dict(task_id=task, family_id=fam, card=card, skill_id=CARD_IDS[card], fit=j['fit'],
                               reason=j['reason'], method=(v['method'] or {}).get('value'), case_id=cid,
                               query=c['current_user_message']))

    # ---------- notes-conditioned + skill-protect rows from the bound safe-qualified fit rows
    seen_w = set()
    write_rows = [r for r in write_rows if not (digest([r['messages'], r['chosen']]) in seen_w or seen_w.add(
        digest([r['messages'], r['chosen']])))]
    applic_by = defaultdict(dict)
    for x in applic:
        applic_by[x['task_id']][x['card']] = x
    for r in fit_rows:
        task = r['task_id']
        if task not in verified or r['origin'].get('arm') not in ('L1M', 'L0'):
            continue
        tr = traces.get((task, r['origin']['arm']))
        if tr is None or digest(tr['final_messages']) != digest(r['messages']):
            stats['fit_row_messages_not_actual'] += 1; continue
        v, recs, c, vw = verified[task]
        if r['origin']['arm'] == 'L1M':
            rec_text, query, parts = split_final(r['messages'])
            if rec_text is None:
                continue
            fam_src = recs[0].unit_id.rsplit(':m', 1)[0]
            relabel = {f'{fam_src}:m{_REC.match(ln).group(2)}': _REC.match(ln).group(1)
                       for ln in rec_text.split('\n')[1:] if _REC.match(ln)}
            order = {x.unit_id: x.order for x in recs}
            claims = []
            for x in vw['claims'] + [dict(subject='user', kind='constraint', attribute='constraint: limit',
                                          value=y['text'], assertion_kind='report', scope='unknown', validity='active',
                                          unit_id=y['unit_id']) for y in v['constraints'] if y['unit_id']]:
                if x['unit_id'] in relabel:
                    claims.append(dict(claim_id=f'w{len(claims) + 1}', subject=x['subject'], attribute=x['attribute'],
                                       value=x['value'], assertion_kind='report' if x['assertion_kind'] == 'explicit'
                                       else x['assertion_kind'], source_ids=[x['unit_id']],
                                       report_order=order[x['unit_id']], scope=x['scope'], validity=x['validity'],
                                       relations=[]))
            for rel in rel_by_case.get(cmap_task_case.get(task), []):
                if rel['source']['unit_id'] in relabel and not any(
                        x.get('kind') == 'reaction' and x['source_ids'] == [rel['source']['unit_id']] for x in claims):
                    claims.append(FB.as_claim(rel, f'w{len(claims) + 1}')); stats['notes_reaction_claims'] += 1
            st = dict(fast=dict(goal='unknown', need=[], constraints=[], gaps=[]), claims=claims)
            text = S.render_state(st, relabel, version=a.render_version)
            plain = '\n\n'.join([rec_text, B.L1_GUIDANCE, RD.REQUEST_HEADER + query])
            if text and r['messages'][-1]['content'] != plain:
                stats['notes_base_not_plain_L1M'] += 1
            elif text:
                # exactly what render.final_messages builds at L1 with these cached claims shown
                guidance = B.L1_GUIDANCE + ''.join('\n- ' + x for x in AP.avoid_items(st))
                msgs = [dict(m) for m in r['messages']]
                msgs[-1]['content'] = '\n\n'.join([text, rec_text, guidance, RD.REQUEST_HEADER + query])
                notes_rows.append(dict(r, fit_id='nacsem-n-' + digest(dict(f=r['fit_id'], s=text))[:24], messages=msgs,
                                       origin=dict(r['origin'], notes='write_time_teacher_verified_delivered_only', render_version=a.render_version,
                                                   notes_sha256=text_hash(text), reply_generated_without_notes=True,
                                                   base_fit_id=r['fit_id']),
                                       train_only_authorization=r['train_only_authorization'] +
                                       '; notes = host-verified write-time claims of delivered records (ccf673b0)'))
        # skill misuse protection: a card the retriever ranks but the teacher judged not_now, method not needed
        a_ = applic_by.get(task, {})
        if (v['method'] or {}).get('value') != 'not_needed':
            continue
        _, query, parts = split_final(r['messages'])
        sl = tl.shortlist(K.skill_query(query, []), scope, top_k=3)
        cand = [x['skill_id'] for x in sl['candidates']]
        bad = [sid for sid in cand if any(CARD_IDS[k] == sid and j['fit'] == 'not_now' for k, j in a_.items())]
        if not bad or cand[0] != bad[0]:
            continue                        # only the card the runtime would actually deliver (top legal candidate)
        sid = bad[0]
        block = RD.skill_block(dict(reading_text=tl.entries[sid]['text'].strip()))
        msgs = [dict(m) for m in r['messages']]
        rec_text, query, parts = split_final(msgs)
        new_parts = ([p for p in parts if p != B.L1_GUIDANCE and not p.startswith(B.L1_GUIDANCE)]
                     + [block, B.L1_GUIDANCE, RD.REQUEST_HEADER + query])
        if rec_text is not None:
            new_parts = [rec_text, block, B.L1_GUIDANCE, RD.REQUEST_HEADER + query]
        msgs[-1]['content'] = '\n\n'.join(new_parts)
        protect_rows.append(dict(r, fit_id='nacsk-p-' + digest(dict(f=r['fit_id'], s=sid))[:24], task_type='skill',
                                 messages=msgs, origin=dict(r['origin'], skill_control='not_applicable_protect',
                                                            skill_id=sid, base_fit_id=r['fit_id'],
                                                            reply_generated_without_skill=True),
                                 train_only_authorization=r['train_only_authorization'] +
                                 '; card judged not_now by host-checked teacher; method not needed (ccf673b0)'))
    allrows = dict(semantic_request=req_rows, semantic_write=write_rows, notes_conditioned=notes_rows,
                   semantic_pairs=pair_rows, skill_protect=protect_rows)
    for name, rows in allrows.items():
        for r in rows:
            if r['task_id'] in hard:
                r['origin'] = dict(r['origin'], hard_case_observed=hard[r['task_id']])
            C.validate_fit(r, forbidden_families=forbidden)
        wjl(out / f'{name}.private.jsonl', rows)
    wjl(out / 'skill_applicability.private.jsonl', applic)
    fams = {n: len({r['family_id'] for r in rows}) for n, rows in allrows.items()}
    summary = dict(protocol='nac-b-semantic-rows-v1' if not a.write_overrides and a.render_version == 'v1'
                   else 'nac-b-semantic-rows-v2', semantic_version=SEM.SEMANTIC_VERSION,
                   render_version=a.render_version, write_overrides=dict(applied),
                   write_overrides_file=sha(a.write_overrides) if a.write_overrides else None,
                   feedback_relations_file=sha(a.feedback_relations) if a.feedback_relations else None,
                   annotator_version=SEM.ANNOTATOR_VERSION,
                   annotations=len(ann), annotation_files=ann_files, stats=dict(stats), reject_reasons=dict(rej),
                   claim_kinds=dict(kinds), perturbations=dict(pert),
                   rows={n: len(r) for n, r in allrows.items()}, families=fams,
                   hard_case_rows={n: dict(Counter(r['origin']['hard_case_observed']['primary'] for r in rows
                                                   if 'hard_case_observed' in r['origin'])) for n, rows in allrows.items()},
                   hard_case_tasks_covered=len({r['task_id'] for rows in allrows.values() for r in rows} & set(hard)),
                   families_any=len({r['family_id'] for rows in allrows.values() for r in rows}),
                   applicability=dict(Counter(x['card'] + ':' + x['fit'] for x in applic)),
                   method=dict(Counter(x['method'] for x in applic if x['card'] == 'G')),
                   files={f.name: sha(f) for f in sorted(out.glob('*.private.jsonl'))})
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=1, sort_keys=True))
    print(json.dumps({k: summary[k] for k in ('stats', 'rows', 'families', 'families_any', 'perturbations')}, indent=1))


if __name__ == '__main__':
    main()
