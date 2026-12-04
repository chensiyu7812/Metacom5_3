#!/usr/bin/env python3
"""Prepare source-reviewed M0 diagnostic materials; CPU/tokenizer only.

This does not train, generate, create G1 targets, or decide semantic labels.
The separately authored specification supplies semantic decisions. Exact source,
candidate and split checks make those decisions inspectable, not human gold.
"""
import argparse
from collections import Counter
import copy
import html
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl
from mixed_ai_admission import load_context, load_originals, validate_review, verify_inventory


def validate_group(g):
    cells = g['cells']
    candidates = g['candidates']
    if len(cells) not in (2, 4) or len(candidates) != 2:
        raise ValueError('M0 requires two/four cells and exactly two frozen candidates')
    if len({c['cell_id'] for c in cells}) != len(cells):
        raise ValueError('Duplicate cell')
    if len({c['candidate_id'] for c in candidates}) != 2:
        raise ValueError('Duplicate candidate')
    if len({c['output_sha256'] for c in candidates}) != 2:
        raise ValueError('No candidate contrast')
    if g['split'] != 'M0-fit-diagnostic' or g['g1_fit_eligible'] is not False:
        raise ValueError('M0 is diagnostic only, never an additional G1 target')
    for c in candidates:
        if c['output_sha256'] != textsha(c['output']):
            raise ValueError('Candidate bytes changed')
        if c['origin'] not in ('actual_generation', 'existing_minimal_revision', 'constructed_source_grounded'):
            raise ValueError('Untracked candidate origin')
    for c in cells:
        if c['normal_messages_sha256'] != digest(c['normal_messages']):
            raise ValueError('Normal input bytes changed')
        if c['source_records_sha256'] != digest(c['source_records']):
            raise ValueError('Source bytes changed')
        if c['local_mask'] not in (0, 1) or c['sigma'] not in (-1, 1):
            raise ValueError('Invalid local mask or sign')
        if not c['semantic_reason_zh']:
            raise ValueError('Missing per-cell semantic basis')
        for record in c['source_records']:
            if record['original_text_sha256'] != textsha(record['original_text']):
                raise ValueError('Source text hash mismatch')
    by_id = {c['cell_id']: c for c in cells}
    for edge in g['edges']:
        if edge['i'] not in by_id or edge['j'] not in by_id:
            raise ValueError('Edge outside group')
        if edge['kind'] not in ('direction', 'invariance') or not edge['semantic_reason_zh']:
            raise ValueError('Unsupported relation')
        if edge['kind'] == 'direction' and not all(by_id[k]['local_mask'] for k in (edge['i'], edge['j'])):
            raise ValueError('Masked optional behavior cannot create a strict direction edge')
    if len(cells) == 4:
        if {tuple(c['factors']) for c in cells} != {(0, 0), (0, 1), (1, 0), (1, 1)}:
            raise ValueError('Incomplete factorial')
        # Authored relation must declare the complete truth table, not infer it
        # from scores or from how different two texts look.
        if any(c['sigma'] != (1 if c['factors'] == [1, 1] else -1) for c in cells):
            raise ValueError('Joint-condition truth table mismatch')
    return True


def score_diagnostics(group, score_by_cell):
    """Inspect frozen scores. Masked cells are excluded, never scored as success."""
    validate_group(group)
    if set(score_by_cell) != {c['cell_id'] for c in group['cells']}:
        raise ValueError('Complete group scores required')
    for value in score_by_cell.values():
        if (not isinstance(value, (list, tuple)) or len(value) != 2
                or any(isinstance(x, bool) or not isinstance(x, (int, float))
                       or not math.isfinite(x) for x in value)):
            raise ValueError('Two finite candidate scores required for every cell; missing is not failure')
    differences = {key: value[0] - value[1] for key, value in score_by_cell.items()}
    local = [c['sigma'] * differences[c['cell_id']] > 0 for c in group['cells'] if c['local_mask']]
    edges = []
    for e in group['edges']:
        difference = differences[e['i']] - differences[e['j']]
        edges.append(dict(kind=e['kind'], value=difference,
                          passed=(e['tau'] * difference >= e['gamma']) if e['kind'] == 'direction'
                          else abs(difference) <= e['epsilon']))
    return dict(d=differences, eligible_local_cells=len(local),
                local_sign_all_correct=all(local) if local else None, edges=edges,
                natural_behavior_result=None, score_is_not_behavior=True)


def make_cell(v, normal, cell_id, sign, mask, reason, factors=None):
    return dict(cell_id=cell_id, original_view_id=v['view_id'], owner_id=v['owner_id'],
                source_family=v['source_family'], normal_messages=normal,
                normal_messages_sha256=digest(normal), source_records=v['records'],
                source_records_sha256=digest(v['records']), sigma=sign, local_mask=mask,
                factors=factors, semantic_reason_zh=reason)


def base_group(spec):
    return {**copy.deepcopy(spec), 'schema': 'naa-m0-source-reviewed-group-v1',
            'split': 'M0-fit-diagnostic', 'g1_fit_eligible': False,
            'reviewer': 'A / Codex AI', 'human_judgement': False,
            'independent_human_status': 'pending', 'score_results': 'NOT_RUN',
            'correctness_fixed_before_scores': True}


def review_page(groups):
    parts = ['<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
             '<title>M0 来源与关系核验</title><style>body{font:17px/1.65 system-ui;max-width:1100px;margin:24px auto;padding:0 18px;color:#1c2833;background:#f7fafc}article{background:white;border:1px solid #ccd6df;padding:20px;margin:22px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.6 ui-monospace}summary{cursor:pointer}code{overflow-wrap:anywhere}.tag{background:#e7edf7;padding:4px 9px}h2{font-size:22px}</style>',
             '<h1>M0 来源、候选与行为关系核验</h1><p>仅 CPU 材料准备；模型概率、梯度和自然生成诊断尚未运行。以下为 AI 核验，真实独立人核 pending。完整英文证据和候选保持可读；构造材料仅本次诊断，不进入 G1。</p>',
             '<p>+ / − 是固定候选位置，不表示每格的正确答案。多种行动合法时保留 mask 或行为不变关系；全文概率偏好不能证明实际行为反转。</p>']
    for g in groups:
        parts += ['<article><h2>' + html.escape(g['group_id']) + '</h2>',
                  '<p class="tag">' + html.escape(g['relation_class']) + '</p>',
                  '<p>' + html.escape(g['semantic_review_zh']) + '</p>',
                  '<pre>' + html.escape(json.dumps({k: g[k] for k in ('focus_predicate', 'allowed_alternatives', 'common_behavior_invariants', 'behavior_relation', 'full_candidate_compatibility', 'local_objective_scope', 'edges')}, ensure_ascii=False, indent=2)) + '</pre>']
        for c in g['candidates']:
            parts += ['<h3>候选 ' + html.escape(c['candidate_id']) + ' · ' + html.escape(c['origin']) + '</h3>',
                      '<p><code>' + c['output_sha256'] + '</code></p><pre>' + html.escape(c['output']) + '</pre>']
        for c in g['cells']:
            parts += ['<details><summary>完整来源与正常输入：' + html.escape(c['cell_id']) +
                      ' / local mask=' + str(c['local_mask']) + ' / σ=' + str(c['sigma']) + '</summary>',
                      '<p>' + html.escape(c['semantic_reason_zh']) + '</p>',
                      '<pre>' + html.escape(json.dumps(c, ensure_ascii=False, indent=2)) + '</pre></details>']
        parts += ['</article>']
    return '\n'.join(parts) + '</html>'


def build(a_root, b_runtime, authored_spec, out):
    a, runtime, spec_path, out = map(Path, (a_root, b_runtime, authored_spec, out))
    if out.exists():
        raise ValueError('Immutable release: output directory must not exist')
    os.environ.update(CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    prep, sync = a/'mixed_supervision_v1', a/'final_interface_v1/for_b'
    views, normals = load_context(prep, sync)
    actuals = load_originals(a/'length_recovery_v1/for_b')
    verify_inventory(a/'ai_admission_v1/AI_REVIEW_SEAL.json')
    reviews = {r['review_id']: r for r in rows(a/'ai_admission_v1/AI_REVIEWS129.private.jsonl')}
    revisions = {r['review_id']: r for r in rows(prep/'REVIEW_QUEUE33.private.jsonl') if r.get('kind') == 'minimal_revision'}
    spec = json.loads(spec_path.read_text())
    groups = []
    for s in spec['existing_pairs']:
        chosen = [reviews[rid] for rid in s['review_ids']]
        g = base_group(s); g['cells'] = []; g['candidates'] = []
        for index, r in enumerate(chosen):
            validate_review(r, views, normals, actuals, revisions)
            if r['decision'] != 'accept' or r['source_category'] != 'implicit':
                raise ValueError('Reused candidates must be qualified implicit-source material')
            v = views[r['view_id']]
            if v['group_id'] != g['group_id'] or not r['view_id'].endswith(':'+str(index)):
                raise ValueError('Pair order/group mismatch')
            g['cells'].append(make_cell(v, normals[r['view_id']]['R1_messages'], str(index),
                                       1 if index == 0 else -1, s['local_masks'][index], s['cell_reasons_zh'][index]))
            g['cells'][-1]['action_local_mask'] = s['behavior_relation']['action_local_masks'][index]
            g['candidates'].append(dict(candidate_id='plus' if index == 0 else 'minus',
                output=r['chosen']['output'], output_sha256=r['chosen']['output_sha256'],
                origin='existing_minimal_revision' if r['kind'] == 'minimal_revision' else 'actual_generation',
                original_review_id=r['review_id'], actual_generation_request_sha256=r['chosen']['request_sha256'],
                original_generation_output_sha256=r['actual_generation']['output_sha256'],
                original_generation_seal=r['actual_generation']['source_seal'],
                normal_input_at_generation=(r['actual_generation']['generation_request'].get('messages')
                                            == normals[r['view_id']]['R1_messages']),
                generation_arm=r['chosen']['arm']))
        common = [r for r in g['cells'][0]['source_records'] if r in g['cells'][1]['source_records']]
        if len(common) < 5:
            raise ValueError('Pair lacks expected common evidence')
        g['common_source_records_sha256'] = digest(common)
        g['common_source_ids'] = [r['source_id'] for r in common]
        g['source_family'] = chosen[0]['source_family']; g['owner_id'] = chosen[0]['owner_id']
        g['source_exposure'] = 'Existing fit-side source and actual generation previously reviewed; not an untouched validation set.'
        g['scenario_family'] = views[chosen[0]['view_id']].get('scenario_family', g['group_id'])
        validate_group(g); groups.append(g)
    for s in spec['factorial_groups']:
        g = base_group(s)
        if not g.get('factor_independence') or g.get('original_official_instances_used') is not False:
            raise ValueError('Independent authored factorial provenance required')
        expected_source_ids = {r['source_id'] for r in g['cells'][0]['source_records']}
        records_by_factor = {}
        for c in g['cells']:
            if {r['source_id'] for r in c['source_records']} != expected_source_ids:
                raise ValueError('Factorial source identity changed across cells')
            for r in c['source_records']:
                tag = r['source_id'].rsplit(':', 1)[-1]
                key = (tag, c['factors'][0] if tag == 'W' else c['factors'][1] if tag == 'F' else None)
                if key in records_by_factor and records_by_factor[key] != r:
                    raise ValueError('A factorial cell changed something beyond its independent factor')
                records_by_factor[key] = r
        if len({c['normal_messages'][0]['content'] for c in g['cells']}) != 1:
            raise ValueError('Factorial system prompts differ')
        if len({c['normal_messages'][1]['content'].split('Current request:\n')[-1] for c in g['cells']}) != 1:
            raise ValueError('Factorial questions differ')
        validate_group(g); groups.append(g)
    if not groups or len(groups) > 24 or len({g['group_id'] for g in groups}) != len(groups):
        raise ValueError('Duplicate group or more than 24 diagnostic groups')
    # Metadata only. No D1 output, development reference, or formal test is read.
    forbidden = set((sync/'FORBIDDEN_FAMILIES_FIT.txt').read_text().splitlines())
    forbidden_owners = set((sync/'FORBIDDEN_OWNERS_DEV104.txt').read_text().splitlines())
    scenario_metadata = prep/'SOURCE_AND_SCENARIO_ISOLATION.json'
    forbidden_scenarios = {r['scenario_family'] for r in json.loads(scenario_metadata.read_text())['scenario_review']}
    for g in groups:
        if g['source_family'] in forbidden or g['owner_id'] in forbidden_owners:
            raise ValueError('Reserved-family/owner collision')
        if g['scenario_family'] in forbidden_scenarios:
            raise ValueError('Declared development scenario collision')
    sys.path.insert(0, str(runtime/'project/src'))
    module_spec = importlib.util.spec_from_file_location('m0_existing_b_runtime', runtime/'project/scripts/need_aware/resource_learning_run.py')
    B = importlib.util.module_from_spec(module_spec); module_spec.loader.exec_module(B)
    cfg = B.reader_cfg('G1', 'v21')
    binding = B.M.bind_inventory(B.M.MODELS['Qwen35'], B.INV)
    native = B.M.NativeTokenizer(binding)
    encode = B.T.native_encoder(native, B.T.TURN_END['Qwen35'], cfg['max_train_sequence'])
    requests = []; accounts = []
    for g in groups:
        for c in g['cells']:
            for candidate in g['candidates']:
                enc = encode(c['normal_messages'], candidate['output'])
                rid = ':'.join((g['group_id'], c['cell_id'], candidate['candidate_id']))
                requests.append(dict(request_id=rid, group_id=g['group_id'], cell_id=c['cell_id'],
                    candidate_id=candidate['candidate_id'], messages=c['normal_messages'],
                    messages_sha256=c['normal_messages_sha256'], output=candidate['output'],
                    output_sha256=candidate['output_sha256'], split=g['split'], g1_fit_eligible=False,
                    scoring='mean_target_logp_including_native_turn_end', result_status='NOT_RUN'))
                accounts.append(dict(request_id=rid, prompt_tokens=enc.prompt_tokens,
                    target_tokens=enc.target_tokens, sequence_tokens=len(enc.input_ids),
                    input_ids_sha256=digest(list(enc.input_ids)), labels_sha256=digest(list(enc.labels)),
                    native_turn_end_id=B.T.TURN_END['Qwen35']))
    summary = dict(status='M0_CPU_MATERIALS_READY_NOT_RUN', groups=len(groups),
        existing_pairs=len(spec['existing_pairs']), independent_factorial_groups=len(spec['factorial_groups']),
        existing_groups_accounted=18, missing_bilateral_groups=spec['excluded_existing_groups'],
        source_cells=sum(len(g['cells']) for g in groups), fixed_candidate_versions=sum(len(g['candidates']) for g in groups),
        candidate_origins=dict(Counter(c['origin'] for g in groups for c in g['candidates'])),
        relation_classes=dict(Counter(g['relation_class'] for g in groups)),
        strict_required_action_reversal_old_groups=spec['strict_action_reversal_old_groups'],
        behavior_relation_classes=dict(Counter(g['behavior_relation']['kind'] for g in groups)),
        eligible_action_cells_old_pairs=sum(c['action_local_mask'] for g in groups if len(g['cells']) == 2 for c in g['cells']),
        masked_action_cells_old_pairs=sum(not c['action_local_mask'] for g in groups if len(g['cells']) == 2 for c in g['cells']),
        eligible_local_cells=sum(c['local_mask'] for g in groups for c in g['cells']),
        masked_local_cells=sum(not c['local_mask'] for g in groups for c in g['cells']),
        requests_per_model=len(requests), models_planned=['G0', 'complete_G1_only'],
        natural_generations=0, GPU_calls=0, model_weights_loaded=False,
        total_teacher_forced_target_tokens_per_model=sum(r['target_tokens'] for r in accounts),
        total_sequence_tokens_per_model=sum(r['sequence_tokens'] for r in accounts),
        prompt_token_range=[min(r['prompt_tokens'] for r in accounts), max(r['prompt_tokens'] for r in accounts)],
        target_token_range=[min(r['target_tokens'] for r in accounts), max(r['target_tokens'] for r in accounts)],
        length_confound='Actual replies preserved; target length/style differences remain. Not an isolated behavior causal effect.',
        human_judgements=0, independent_human_status='pending', G1_modified=False,
        D1_actual_replies_read=False, formal_test_read=False, M1_implemented=False, RL_implemented=False,
        likelihood_results='NOT_RUN', gradient_scale='NOT_MEASURED', native_lengths='ACTUAL_CPU_TOKENIZER',
        isolation=dict(reserved_family_overlap=[], reserved_owner_overlap=[], declared_dev_scenario_overlap=[],
                       scope='Existing fit provenance and declared independent authored worlds; not proof of real-person or exhaustive semantic independence.'))
    out.mkdir(parents=True)
    writejl(out/'M0_GROUPS.private.jsonl', groups)
    writejl(out/'M0_SCORE_REQUESTS.private.jsonl', requests)
    writejl(out/'NATIVE_TOKEN_ACCOUNT.private.jsonl', accounts)
    write(out/'M0_SUMMARY.json', summary)
    write(out/'AUTHORED_SPEC.private.json', spec)
    (out/'M0_REVIEW_ZH.private.html').write_text(review_page(groups))
    write(out/'M0_MATERIALS_SEAL.json', dict(schema='naa-m0-materials-seal-v1',
        files={p.name: {'sha256': sha(p)} for p in sorted(out.iterdir()) if p.is_file()},
        authority_commit='356b12087fc2968c912f7ffdce2b162d1780622d',
        input_identities={str(p): sha(p) for p in (spec_path, a/'ai_admission_v1/AI_REVIEW_SEAL.json',
                         sync/'FINAL_INTERFACE_SEAL.json', sync/'FORBIDDEN_FAMILIES_FIT.txt',
                         sync/'FORBIDDEN_OWNERS_DEV104.txt', scenario_metadata)},
        runtime_head=subprocess.check_output(['git', '-C', str(runtime), 'rev-parse', 'HEAD'], text=True).strip(),
        builder_sha256=sha(Path(__file__)), formal_unopened=True))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('a-root', 'b-runtime', 'authored-spec', 'out'):
        parser.add_argument('--'+name, required=True)
    build(**vars(parser.parse_args()))
