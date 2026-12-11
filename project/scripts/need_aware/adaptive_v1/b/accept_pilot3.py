#!/usr/bin/env python
"""B independent acceptance of A's NAC-Data v0.2 mechanism pilot3 (for_b_pilot3) — CPU, no model call.

Checks what a TRAINING objective would actually receive, not only that a reader parses:
  identity    manifest sha per file, fit == reader_fit (chosen, messages sha), parent rows in v0.1 (sha + same prefix)
  isolation   one family per row, families/owners unique, parent family/split unchanged
  visibility  evidence ids used by the target vs labels actually visible in the input messages
  labels      admissibility counts, label-by-position leakage, dependency degeneracy (which state each action
              depends on, per label), templated reasons, evidence-empty <-> unresolved, acceptable_action_sets shape
  objective   with --tokenizer: native chat-template prompt/target tokens, mask prefix check, target-token share of
              each target field (what an SFT LM loss weights); plan edges vs reply groups
Writes a PUBLIC summary (counts only) and a PRIVATE per-case table. Never overwrites.
usage: accept_pilot3.py --pilot DIR --parent-fit FILE --out-public P.json --out-private P.private.jsonl [--tokenizer DIR]"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def jl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def label_checks(fit):
    pos, dep, reasons, rel, ev_empty, comp, sets = Counter(), Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    per = []
    for r in fit:
        c = json.loads(r['chosen'])
        status = {s['state_id']: s['status'] for s in c['state']}
        comp[tuple(sorted(Counter(a['admissibility'] for a in c['candidate_actions']).items()))] += 1
        sets['all_singletons' if all(len(s) == 1 for s in c['acceptable_action_sets']) else 'has_multi'] += 1
        for i, a in enumerate(c['candidate_actions']):
            pos[(i, a['admissibility'])] += 1
            dep[(a['admissibility'], len(a['depends_on']), tuple(sorted(status.get(d, 'missing') for d in a['depends_on'])))] += 1
            reasons[a['reason']] += 1
            rel[a['state_behavior_relation']['relation']] += 1
            ev_empty[(a['admissibility'], not a['evidence_refs'])] += 1
        per.append(dict(fit_id=r['fit_id'], family_id=r['family_id'], n_actions=len(c['candidate_actions']),
                        n_state=len(c['state']), n_revision=len(c['revision']),
                        labels=[a['admissibility'] for a in c['candidate_actions']]))
    # how well does candidate POSITION alone predict the label (majority label per position, in-sample)
    by_pos = {}
    for (i, lab), n in pos.items():
        by_pos.setdefault(i, Counter())[lab] += n
    pos_acc = sum(c.most_common(1)[0][1] for c in by_pos.values()) / max(1, sum(sum(c.values()) for c in by_pos.values()))
    return dict(
        composition={'/'.join(f'{k}={v}' for k, v in comp_): n for comp_, n in comp.items()},
        label_by_position={str(i): dict(c) for i, c in sorted(by_pos.items())},
        position_only_label_accuracy=round(pos_acc, 4),
        dependency_pattern={f'{a}|deps={k}|{"+".join(s)}': n for (a, k, s), n in dep.items()},
        relation_types=dict(rel), distinct_reasons=len(reasons), actions=sum(reasons.values()),
        top_reason_share=round(sum(n for _, n in reasons.most_common(3)) / max(1, sum(reasons.values())), 4),
        evidence_empty_by_label={f'{a}|empty={e}': n for (a, e), n in ev_empty.items()},
        acceptable_action_sets=dict(sets)), per


def token_stats(rows, tokdir):
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(tokdir)
    n = lambda s: len(tok(s, add_special_tokens=False)['input_ids'])
    P, T, prefix, fields, sub = [], [], 0, Counter(), Counter()
    for r in rows:
        pt = tok.apply_chat_template(r['messages'], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        ft = tok.apply_chat_template(r['messages'] + [dict(role='assistant', content=r['chosen'])], tokenize=False,
                                     enable_thinking=False)
        p, f = tok(pt, add_special_tokens=False)['input_ids'], tok(ft, add_special_tokens=False)['input_ids']
        prefix += f[:len(p)] == p
        P.append(len(p)); T.append(len(f) - len(p))
        c = json.loads(r['chosen'])
        for k, v in c.items():
            fields[k] += n(json.dumps({k: v}, ensure_ascii=False))
        for a in c['candidate_actions']:
            for k in ('plan', 'reason', 'admissibility'):
                sub[k] += n(a[k])
            for k in ('depends_on', 'evidence_refs', 'state_behavior_relation'):
                sub[k] += n(json.dumps(a[k], ensure_ascii=False))
    tot = sum(T)
    share = lambda c: {k: dict(tokens=v, share=round(v / tot, 4)) for k, v in sorted(c.items(), key=lambda x: -x[1])}
    return dict(tokenizer=str(tokdir), template='chat template, enable_thinking=False', rows=len(rows),
                mask_prefix_ok=prefix, prompt_tokens=dict(max=max(P), total=sum(P)), target_tokens=dict(max=max(T), total=tot),
                seq_max=max(p + t for p, t in zip(P, T)), target_share_by_field=share(fields),
                target_share_candidate_subfields=share(sub),
                note='shares from standalone JSON fragments (approximate; sum ~ target)')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pilot', required=True); ap.add_argument('--parent-fit', required=True)
    ap.add_argument('--out-public', required=True); ap.add_argument('--out-private', required=True)
    ap.add_argument('--tokenizer')
    a = ap.parse_args(argv)
    for p in (a.out_public, a.out_private):
        if Path(p).exists():
            raise SystemExit(f'{p} exists (never overwritten)')
    d = Path(a.pilot)
    man = json.loads((d / 'manifest.json').read_text())
    files_ok = {f: fsha(d / f) == v['sha256'] for f, v in man['files'].items() if f != 'receipt.json'}
    fit, rf = jl(d / 'fit.private.jsonl'), jl(d / 'reader_fit.private.jsonl')
    edges, groups = jl(d / 'plan_edges.private.jsonl'), jl(d / 'groups.private.jsonl')
    split = jl(d / 'family_split.private.jsonl')
    rfi = {r['example_id']: r for r in rf}
    parents = {}
    for line in Path(a.parent_fit).read_text().splitlines():
        if line.strip():
            x = json.loads(line)
            parents[x['fit_id']] = (x, hashlib.sha256(line.encode()).hexdigest())
    ident = Counter()
    for r in fit:
        x = rfi.get(r['fit_id'])
        ident['reader_row_present'] += x is not None
        ident['reader_chosen_equal'] += bool(x) and x['chosen'] == r['chosen']
        ident['reader_messages_equal'] += bool(x) and x['messages'] == r['messages']
        p = parents.get(r['origin']['parent_fit_id'])
        ident['parent_found'] += p is not None
        if p:
            ident['parent_row_sha_match'] += p[1] == r['origin']['parent_row_sha256']
            ident['parent_same_prefix'] += p[0]['messages'][1:] == r['messages'][1:]
            ident['parent_same_family'] += p[0]['family_id'] == r['family_id']
            ident['parent_split_fit'] += p[0]['split'] == 'fit'
    iso = dict(rows=len(fit), families=len({r['family_id'] for r in fit}), owners=len({r['origin']['owner_id'] for r in fit}),
               split=dict(Counter(r['split'] for r in fit)), family_split_rows=len(split),
               family_split_all_fit=all(s['split'] == 'fit' for s in split))
    lab_re = re.compile(r'\bE\d+\b')
    vis = dict(input_messages=sum(len(r['messages']) - 1 for r in fit),
               input_messages_with_E_labels=sum(bool(lab_re.search(m['content'])) for r in fit for m in r['messages'][1:]),
               reference_ids_equal_message_count=sum(len(r['reference_evidence_ids']) == len(r['messages']) - 1 for r in fit),
               target_actions_citing_evidence=sum(bool(a['evidence_refs']) for r in fit for a in json.loads(r['chosen'])['candidate_actions']))
    labels, per = label_checks(fit)
    obj = dict(task_type=dict(Counter(r['task_type'] for r in fit)), pair_mask=dict(Counter(str(r['pair_mask']) for r in fit)),
               rejected_nonempty=sum(bool(r['rejected']) for r in fit), reply_groups=len(groups), plan_edges=len(edges),
               plan_edges_kinds=dict(Counter(e['change_keep'] for e in edges)),
               plan_edges_response_pair=sum(bool(e['response_pair']) for e in edges),
               plan_edges_requires_equal_text=sum(bool(e['requires_equal_text']) for e in edges),
               structured_targets_in_current_trainer='none: rows are SFT (messages -> JSON); admissibility/depends_on enter '
                                                     'only as LM target tokens; no BCE/CE head consumes them')
    if a.tokenizer:
        obj['tokens'] = token_stats(rf, a.tokenizer)
    pub = dict(protocol='nac-b-accept-pilot3-v1', pilot_manifest_sha256=fsha(d / 'manifest.json'), version=json.loads(
        (d / 'receipt.json').read_text()).get('version'), files_sha_ok=files_ok, identity=dict(ident), isolation=iso,
        visibility=vis, labels=labels, objective=obj, model_calls=0)
    Path(a.out_public).write_text(json.dumps(pub, indent=1, ensure_ascii=False))
    Path(a.out_private).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in per))
    print(json.dumps(dict(files_sha_ok=all(files_ok.values()), identity=dict(ident), visibility=vis,
                          position_only=labels['position_only_label_accuracy']), indent=1))


if __name__ == '__main__':
    main()
