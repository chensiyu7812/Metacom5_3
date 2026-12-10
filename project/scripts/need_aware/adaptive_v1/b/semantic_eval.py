"""Specialised semantic-state evaluation (P1, ccf673b0). CPU; scores ANY extractor output (G0 / trained G / mock)
against host-verified targets on the SAME runtime view.

  split  --rows <semantic_request + semantic_write jsonl>... --heldout-frac 0.2 --out <SPLIT.json>
         Family-level split frozen BEFORE any model output exists (sha recorded). Held-out families never enter the
         semantic training rows of the same round.
  score  --rows ... --split <SPLIT.json> --pred <jsonl: fit_id, text> [--baseline empty|target] --out <json>
  score2 (v2, 2026-12-10) same args: meaning-level checks (subject / action stage / negation / validity / scope /
         assertion) + <out>.judge_items.private.jsonl for open value meaning; judge-apply merges judge verdicts.
         Word overlap is never used as entailment. Primary evidence remains reply behaviour; these explain mechanism.

Metrics (micro over held-out rows; family-weighted means alongside): parse rate, claim recall / precision on
(source label, kind, subject), validity and assertion agreement on matched claims, illegal claim lines (unbound
quote, supporter words as user facts, ...), NEED agreement, constraint recall. Teacher targets are a reference, not
human gold; report as agreement with verified teacher lines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from _common import ROOT  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM

_REC = re.compile(r'^\[(H\d+)\] \(message (\d+); said by: (.*?)(?:; [^)]*)?\) (.*)$')


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def view(row):
    """Records (labels exactly as shown) + current request from the row's own prompt."""
    body = row['messages'][-1]['content']
    recs = []
    for ln in body.split('\n'):
        m = _REC.match(ln)
        if m:
            recs.append(SEM.Rec(m.group(1), m.group(1), 'user' if m.group(3) == 'current user' else 'supporter',
                                m.group(4), int(m.group(2))))
    now = body.split('Current request (label NOW):\n', 1)[1].split('\n\n' + 'Line formats', 1)[0] \
        if 'Current request (label NOW):\n' in body else ''
    return recs, now


def split(a):
    rows = [r for p in a.rows for r in jl(p)]
    fams = sorted({r['family_id'] for r in rows})
    held = [f for f in fams if int(hashlib.sha256(f'nac-sem-split|{f}'.encode()).hexdigest()[:8], 16) / 2 ** 32
            < a.heldout_frac]
    rec = dict(protocol='nac-b-semantic-split-v1', heldout_frac=a.heldout_frac, families=len(fams),
               heldout_families=sorted(held), heldout_rows=sum(r['family_id'] in set(held) for r in rows),
               train_rows=sum(r['family_id'] not in set(held) for r in rows),
               rows_sha256=hashlib.sha256(json.dumps(sorted(r['fit_id'] for r in rows)).encode()).hexdigest())
    rec['split_sha256'] = hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()
    Path(a.out).write_text(json.dumps(rec, indent=1))
    print(json.dumps({k: v for k, v in rec.items() if k != 'heldout_families'}, indent=1))


def score(a):
    rows = [r for p in a.rows for r in jl(p)]
    sp = json.loads(Path(a.split).read_text())
    held = set(sp['heldout_families'])
    rows = [r for r in rows if r['family_id'] in held]
    pred = {}
    if a.pred:
        pred = {r['fit_id']: r['text'] for r in jl(a.pred)}
    tot = defaultdict(float)
    fam = defaultdict(lambda: defaultdict(list))
    for r in rows:
        recs, now = view(r)
        target = r['chosen'].split('\n')
        text = (pred.get(r['fit_id']) if not a.baseline else '' if a.baseline == 'empty' else r['chosen'])
        if text is None:
            tot['missing_pred'] += 1; text = ''
        s = SEM.score(text, target, recs, now)
        for k, v in s.items():
            if v is not None:
                tot[k] += float(v)
        tot['rows'] += 1
        rec_ = s['claims_matched'] / s['claims_target'] if s['claims_target'] else None
        if rec_ is not None:
            fam[r['family_id']]['recall'].append(rec_)
    fw = (sum(sum(v['recall']) / len(v['recall']) for v in fam.values()) / len(fam)) if fam else None
    res = dict(protocol='nac-b-semantic-score-v1', split_sha256=sp['split_sha256'], rows=int(tot['rows']),
               families=len({r['family_id'] for r in rows}), predictor=a.baseline or a.pred,
               parse_rate=tot['parsed'] / tot['rows'] if tot['rows'] else None,
               claim_recall=tot['claims_matched'] / tot['claims_target'] if tot['claims_target'] else None,
               claim_recall_family_weighted=fw,
               claim_precision=tot['claims_matched'] / tot['claims_pred'] if tot['claims_pred'] else None,
               validity_agree=tot['validity_agree'] / tot['claims_matched'] if tot['claims_matched'] else None,
               assertion_agree=tot['assertion_agree'] / tot['claims_matched'] if tot['claims_matched'] else None,
               illegal_claim_line_rate=tot['claims_illegal'] / tot['claim_lines_pred'] if tot['claim_lines_pred'] else None,
               need_agree=tot['need_agree'] / tot['rows'] if tot['rows'] else None,
               constraint_recall=tot['constraints_matched'] / tot['constraints_target'] if tot['constraints_target'] else None,
               missing_pred=int(tot['missing_pred']))
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def score2(a):
    """v2: meaning-level deterministic checks + judge items for open value meaning (never word overlap)."""
    rows = [r for p in a.rows for r in jl(p)]
    sp = json.loads(Path(a.split).read_text())
    held = set(sp['heldout_families'])
    rows = [r for r in rows if r['family_id'] in held]
    pred = {r['fit_id']: r['text'] for r in jl(a.pred)} if a.pred else {}
    tot, items, missing = defaultdict(float), [], 0
    for r in rows:
        recs, now = view(r)
        text = pred.get(r['fit_id']) if not a.baseline else ('' if a.baseline == 'empty' else r['chosen'])
        if text is None:
            missing += 1; text = ''
        out = SEM.score_v2(text, r['chosen'].split('\n'), recs, now, item_prefix=r['fit_id'] + ':')
        for k, v in out['counts'].items():
            if v is not None:
                tot[k] += float(v)
        tot['rows'] += 1
        items += [dict(i, fit_id=r['fit_id'], family_id=r['family_id']) for i in out['judge_items']]
    al = tot['aligned'] or None
    rate = lambda k, d: (tot[k] / d) if d else None
    res = dict(protocol='nac-b-semantic-score-v2', split_sha256=sp['split_sha256'], rows=int(tot['rows']),
               predictor=a.baseline or a.pred, missing_pred=missing, parse_rate=rate('parsed', tot['rows']),
               claim_located_recall=rate('aligned', tot['target_claims']),
               claim_located_precision=rate('aligned', tot['pred_claims']),
               subject_agree=rate('subject_ok', al), third_party_to_user=int(tot['third_party_to_user']),
               stage_agree=rate('stage_ok', tot['stage_pairs']), plan_as_done=int(tot['plan_as_done']),
               done_as_plan=int(tot['done_as_plan']), polarity_flip=int(tot['polarity_flip']),
               validity_agree=rate('validity_ok', al), past_as_current=int(tot['past_as_current']),
               current_as_past=int(tot['current_as_past']), scope_agree=rate('scope_ok', al),
               assertion_agree=rate('assertion_ok', al), inference_as_fact=int(tot['inference_as_fact']),
               value_equal=int(tot['value_equal']), value_needs_judge=int(tot['value_judge']),
               constraint_located_recall=rate('constraint_aligned', tot['target_constraints']),
               need_agree=rate('need_agree', tot['need_target']), illegal_lines=int(tot['pred_illegal_lines']),
               judge_items=len(items),
               note='located = same cited record with overlapping quote; value meaning only via judge items')
    Path(a.out).write_text(json.dumps(res, indent=1))
    jp = Path(a.out).with_suffix('.judge_items.private.jsonl')
    jp.write_text(''.join(json.dumps(i, ensure_ascii=False, sort_keys=True) + '\n' for i in items))
    print(json.dumps(res, indent=1))


def judge_apply(a):
    """Merge judge verdicts (jsonl: item_id, verdict in semantic.JUDGE_VERDICTS) into the v2 result."""
    res = json.loads(Path(a.result).read_text())
    items = jl(Path(a.result).with_suffix('.judge_items.private.jsonl'))
    ver = {r['item_id']: r['verdict'] for r in jl(a.verdicts)}
    bad = {v for v in ver.values() if v not in SEM.JUDGE_VERDICTS}
    if bad:
        raise SystemExit('unknown verdicts: ' + ','.join(sorted(bad)))
    counts = dict(value_equal=res['value_equal'])
    res['judged'] = dict(SEM.apply_judgments(counts, items, ver), judge=a.judge, verdict_file=a.verdicts)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res['judged'], indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('split'); p.add_argument('--rows', nargs='+', required=True)
    p.add_argument('--heldout-frac', type=float, default=0.2); p.add_argument('--out', required=True)
    p = sub.add_parser('score'); p.add_argument('--rows', nargs='+', required=True); p.add_argument('--split', required=True)
    p.add_argument('--pred'); p.add_argument('--baseline', choices=['empty', 'target']); p.add_argument('--out', required=True)
    p = sub.add_parser('score2'); p.add_argument('--rows', nargs='+', required=True); p.add_argument('--split', required=True)
    p.add_argument('--pred'); p.add_argument('--baseline', choices=['empty', 'target']); p.add_argument('--out', required=True)
    p = sub.add_parser('judge-apply'); p.add_argument('--result', required=True); p.add_argument('--verdicts', required=True)
    p.add_argument('--judge', required=True, help='judge identity (fit: licensed AI / dev: independent)')
    p.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    return dict(split=split, score=score, score2=score2, **{'judge-apply': judge_apply})[a.cmd](a)


if __name__ == '__main__':
    main()
