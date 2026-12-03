#!/usr/bin/env python3
"""Independent CPU contract and arithmetic checks for a prepared private release."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import sys


def load(p):
    return [json.loads(s) for s in Path(p).read_text().splitlines() if s.strip()]


def check(root):
    o = Path(root)
    fit = load(o / 'G1.fit.private.jsonl')
    account = load(o / 'G1_NATIVE_TOKEN_ACCOUNT135.private.jsonl')
    summary = json.loads((o / 'SUMMARY.json').read_text())
    candidates = load(o / 'NEW_CANDIDATE_VIEWS48.private.jsonl')
    requests = load(o / 'CANDIDATE_REQUEST_DESIGN96.private.jsonl')
    dev = load(o / 'DEVELOPMENT_RUNTIME44.private.jsonl')
    refs = load(o / 'DEVELOPMENT_REFERENCE44.private.jsonl')
    queue = load(o / 'REVIEW_QUEUE33.private.jsonl')
    issues = []

    def ok(condition, name):
        if not condition:
            issues.append(name)

    ok(len(fit) == 135 == len(account), 'actual fit/account count')
    ok(len({x['example_id'] for x in fit}) == len(fit), 'unique fit ids')
    ok(all(not r['natural_target'] and not r['pair_mask'] and not r['rejected'] for r in fit), 'no pending natural/negative admission')
    ok(all(not r['verification']['human_judgement'] for r in fit), 'no fake human provenance')
    ok(sum(t['target_tokens'] for t in account) == summary['G1']['auxiliary_target_tokens'], 'independent target total')
    ok(sum(t['prompt_tokens'] for t in account) == summary['G1']['prompt_tokens'], 'independent input total')
    for r in fit:
        if r['mode'] == 'state_behavior_qa':
            y = json.loads(r['chosen'])
            prompt = '\n'.join(m['content'] for m in r['messages'])
            ok(all(ref == 'Current request' or '[' + ref + ']' in prompt for ref in y['evidence']), 'visible evidence refs ' + r['example_id'])
            ok(not any(re.search(r'memcalib_|esconv_|guidance-implicit-', ref) for ref in y['evidence']), 'no hidden database prediction ids')
    for x in account:
        ok(x['sequence_tokens'] == x['prompt_tokens'] + x['target_tokens'] <= 12000, 'no truncation ' + x['example_id'])
    ok(len(queue) == 33 and all(x['human_positive'] == 'pending' and not x['train_admitted'] for x in queue), 'all human decisions pending')
    ok(sum(x.get('kind') == 'minimal_revision' for x in queue) == 8 <= 12, 'finite revision cap')
    ok(sum(bool(x['actual_H0_negative']) for x in queue) == 9, 'original paired evidence preserved')
    ok(len(requests) == 96 and len(candidates) == 48, 'finite candidate budget')
    by = collections.defaultdict(list)
    for x in requests:
        by[x['view_id']].append(x)
        ok(x['status'] == 'NOT_RUN' and not x['execution_authorized'], 'no execution authorization')
        ok(x['decode']['max_new_tokens'] == 384 and x['decode']['do_sample'] is False, 'frozen decode scope')
    ok(all({x['arm'] for x in rs} == {'H0', 'H2'} and len(rs) == 2 for rs in by.values()), 'two calls maximum/no H1')
    for rs in by.values():
        h0 = next(x['messages'] for x in rs if x['arm'] == 'H0')
        h2 = next(x['messages'] for x in rs if x['arm'] == 'H2')
        ok(len(h0) == len(h2), 'condition message length')
        ok(all(a == b for i, (a, b) in enumerate(zip(h0, h2)) if i != len(h0) - 2), 'same normal turns')
        ok(h2[-2]['content'].startswith(h0[-2]['content']), 'complete evidence prefix')
    ok(len(dev) == len(refs) == 44, 'fixed independent dev denominator')
    ok({x['view_id'] for x in dev} == {x['view_id'] for x in refs}, 'runtime/reference join')
    ok(not {x['source_family'] for x in dev} & ({x['source_family'] for x in fit} | {x['source_family'] for x in candidates}), 'fit/dev source isolation')
    ok(not {x['scenario_family'] for x in dev} & {x['scenario_family'] for x in candidates}, 'new-fit/dev declared family isolation')
    for r in dev:
        ok(not {'chosen', 'rejected', 'state', 'gold', 'guidance', 'options', 'necessary_behavior'} & r.keys(), 'no gold in runtime')
        for key in ('R0_messages', 'R1_messages'):
            text = '\n'.join(m['content'] for m in r[key])
            ok('Final Answer:' not in text and 'Offline behavior guidance' not in text and 'Source-cited state notes' not in text, 'natural-only dev input')
    for subset in (candidates, [x for x in dev if x['source_category'] == 'implicit']):
        groups = collections.defaultdict(list)
        for v in subset:
            if v.get('source_kind') == 'implicit_state' or v.get('source_category') == 'implicit':
                groups[v['group_id']].append(v)
        ok(len(groups) == 12 and all(len(g) == 2 for g in groups.values()), 'twelve complete paired worlds')
        for pair in groups.values():
            if 'query' in pair[0]:
                ok(pair[0]['query'] == pair[1]['query'], 'same paired query')
                ok(pair[0]['records'][:-1] == pair[1]['records'][:-1], 'same common history with stable event ids')
            else:
                ok(pair[0]['R1_messages'][-1] == pair[1]['R1_messages'][-1], 'same natural development query')
    baseline = json.loads((o / 'BASELINE_PRESERVATION.json').read_text())
    prior = o.parent / 'guidance_results_v1'
    ok(all(hashlib.sha256((prior / n).read_bytes()).hexdigest() == d['sha256'] for n, d in baseline['A_preserved_files'].items()), 'all PR72 artifacts unchanged')
    receipt = dict(status='PASS' if not issues else 'FAIL', failures=issues, qualified_auxiliary_rows=len(fit),
                   actual_human_natural_admissions=0, source_isolation=True if not issues else None,
                   fixed_candidate_views=48, call_cap=96, fixed_dev_views=44, no_model_calls=True,
                   scope='CPU structural/content-binding validation; semantic annotations remain AI reviews')
    (o / 'VALIDATION.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    if issues:
        raise ValueError('\n'.join(issues))
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--root', required=True)
    check(p.parse_args().root)
