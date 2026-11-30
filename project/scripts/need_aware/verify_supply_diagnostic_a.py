#!/usr/bin/env python3
"""Read-only A material verification; native tokenizer only, no model generation.

Deliberately checks source cutoffs/prefixes as well as the final model messages.
This is not B's execution manifest validator and cannot authorize GPU use.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from prepare_supply_diagnostic_a import read, jl, require, sha_file, ROOT
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.runtime import models as M, requests as Q
from metacom_pm.need_aware.agent import companion as C
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating


def verify(p):
    p = Path(p)
    f = read(p / 'FREEZE.json')
    for k in ('runtime_files', 'evaluation_files'):
        for rel, s in f[k].items():
            require(sha_file(p / rel) == s, 'frozen file changed: ' + rel)
    for rel, k in [('PROVENANCE.json', 'provenance_sha256'), ('SUMMARY.json', 'summary_sha256')]:
        require(sha_file(p / rel) == f[k], rel)
    provenance = read(p / 'PROVENANCE.json')
    for r in provenance['sources']:
        require(sha_file(r['path']) == r['sha256'], 'original source changed: ' + r['path'])
    for rel, sha in provenance['code_files'].items():
        require(sha_file(ROOT / 'project/src/metacom_pm/need_aware' / rel) == sha, 'original reusable code changed')
    bundle = provenance['original_bundle']
    require(sha_file(Path(bundle['path']) / 'BUNDLE.json') == bundle['sha256'], 'original bundle changed')
    b = read(p / 'runtime/MODEL_BINDING.json')
    spec = M.ModelSpec(**{k:v for k,v in b.items() if k in M.ModelSpec.__dataclass_fields__})
    require(spec.g_id == b['g_id'], 'model binding')
    n = M.NativeTokenizer(spec)
    rows = jl(p / 'runtime/requests13.private.jsonl')
    ctx = {r['position_id']: r for r in jl(p / 'runtime/contexts6.private.jsonl')}
    old = {r['position_id']: r for r in jl(p / 'evaluation/reused6.private.jsonl')}
    require(len(rows) == len({r['model_input_sha256'] for r in rows}) == 13, '13 unique new inputs')
    require(len(old) == len(ctx) == 6 and set(old) == set(ctx), 'six original positions')
    for pid, c in ctx.items():
        base = read(p / 'runtime' / c['base_file'])
        for u in base['units']:
            require(u['speaker'] in ('user', 'assistant') and u['order'] < c['base_cutoff'], 'lawful base cutoff')
            require(text_hash(u['original_text']) == u['original_text_sha256'], 'lawful base hash')
        u = old[pid]
        require(len(c['actual_preceding_turns']) == 2 * u['original']['turn'], 'future or missing prehistory')
        require(c['current_message_order'] == c['base_cutoff'] + len(c['actual_preceding_turns']), 'current cutoff')
        require(c['memory_cutoff_exclusive'] == c['base_cutoff'] + max(0, len(c['actual_preceding_turns'])-2),
                'recent exclusion cutoff')
        require(digest(u['original']['reply_messages']) == u['messages_sha256'], 'old complete input')
        require(Q.physical_identity(spec.g_id, u['original']['reply_messages'], n.chat_ids(u['original']['reply_messages']),
                                    u['original']['calls']['reply']['decode']) == u['model_input_sha256'], 'old native identity')
        require(validate_rating(u['rating'], u['original']['reply'], ['requirements:goal', 'prohibitions:unsupported']) ==
                u['rating']['semantic_success'], 'old rating changed')
        for i, t in enumerate(c['actual_preceding_turns']):
            require(t['role'] in ('user', 'assistant') and text_hash(t['text']) == t['text_sha256'], 'prior text hash')
            predecessor = next(x for x in old.values() if x['original']['unit_id'] == u['original']['unit_id']
                               and x['original']['turn'] == i // 2)
            past = ctx[predecessor['position_id']]
            require(t['text'] == (predecessor['original']['reply'] if t['role'] == 'assistant' else past['current_request']),
                    'prior dialogue is not actual original same-chain dialogue')
        position_rows = [r for r in rows if r['position_id'] == pid]
        expected = {'context_only', 'fixed_B1'} | ({'direct_source_reference'} if pid == 'subject_constraint:reply:2' else set())
        require({r['arm'] for r in position_rows} == expected, 'arm scope')
        for r in position_rows:
            require(r['messages'][:-1] == u['original']['reply_messages'][:-1], 'common prompt/recent changed')
            require(r['recent_sha256'] == digest(c['recent']), 'recent identity')
            require(r['skill_id'] == c['skill_id'] == u['original']['skill_id'], 'actual RS changed')
            require(C.STATE_HEADER_V2 not in r['messages'][-1]['content'], 'state retained')
            require(r['decode'] == u['original']['calls']['reply']['decode'], 'decode changed')
            require(r['messages'][-1]['content'].endswith('Current request from the user:\n' + c['current_request']), 'query')
            ids = n.chat_ids(r['messages'])
            require(ids == r['input_ids'] and len(ids) == r['input_tokens'] <= 12000, 'native capacity or tokens')
            require(Q.physical_identity(r['g_id'], r['messages'], ids, r['decode']) == r['model_input_sha256'], 'new identity')
            require(digest(r['messages']) == r['messages_sha256'], 'messages identity')
            for s in r['source_records']:
                require(s['speaker'] in ('user','assistant') and s['order'] < c['memory_cutoff_exclusive'], 'retrieved cutoff')
                require(text_hash(s['original_text']) == s['original_text_sha256'], 'retrieved source hash')
            if r['arm'] == 'context_only':
                require(r['source_records'] == [], 'Context Only raw history')
                parts = [C.SKILL_HEADER + '\n' + c['actual_skill']['reading_text']] if c['actual_skill'] else []
                parts.append('Current request from the user:\n' + c['current_request'])
                require(r['messages'][-1]['content'] == '\n\n'.join(parts), 'state gaps or other content retained')
            elif r['arm'] == 'fixed_B1':
                require(r['source_records'] == c['b1']['delivered'], 'B1 supply')
            else:
                require(pid == 'subject_constraint:reply:2' and r['diagnostic_only'], 'separate direct reference')
                require(len(r['source_records']) == 1, 'one direct source only')
                s = r['source_records'][0]
                require(s['unit_id'] == 'state-regression:p4-subject:u0' and s['speaker'] == 'user' and
                        s['original_text'] == c['actual_preceding_turns'][0]['text'], 'whole original refusal source')
    main = [r for r in rows if not r['diagnostic_only']]
    return dict(protocol='naa-a-supply-validation-v1', material_freeze_sha256=sha_file(p / 'FREEZE.json'), passed=True,
                main_new_inputs=len(main), extra_direct_inputs=len(rows)-len(main), new_model_calls=0,
                original_reply_identities=6, old_ratings_unchanged=True, planned_main_positions=18,
                synthetic_or_mock_model_results=False, counts_by_arm=dict(Counter(r['arm'] for r in rows)),
                input_tokens_main=sum(r['input_tokens'] for r in main), input_tokens_all=sum(r['input_tokens'] for r in rows),
                max_input_tokens=max(r['input_tokens'] for r in rows),
                max_output_tokens_all=sum(r['decode']['max_new_tokens'] for r in rows),
                rs_only_position='preference_change:reply:1', state_modules_modified=False, execution_manifest_created=False)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument('--material', type=Path, required=True)
    a = ap.parse_args()
    print(json.dumps(verify(a.material), ensure_ascii=False, indent=2))
