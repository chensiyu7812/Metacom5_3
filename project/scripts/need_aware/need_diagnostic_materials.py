#!/usr/bin/env python3
"""Bind a finite source-reviewed S x N diagnostic. CPU material preparation only.

Semantic annotations are supplied separately and remain AI-authored. This script
checks provenance and factorial identities, not the truth of an inferred need.
It contains no generation, scoring, training, downloading or test-data reader.
"""
import argparse
import copy
import html
import json
from pathlib import Path

from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl
from mixed_ai_admission import load_context, load_originals, validate_review, verify_inventory

AXES = {'request_goal', 'implicit_need', 'willingness', 'actual_state',
        'semantic_relations', 'resource_applicability', 'final_behavior'}
CERTAINTY = {'source_determined', 'inferred', 'unknown'}


def resolve_claim(claim, evidence):
    claim = copy.deepcopy(claim)
    if claim['certainty'] not in CERTAINTY or not claim['statement_en'].strip():
        raise ValueError('Claim requires explicit certainty and a statement')
    citations = []
    for source_id in claim.pop('source_ids'):
        if source_id not in evidence:
            raise ValueError('Claim cites unavailable source')
        s = evidence[source_id]
        citations.append(dict(source_id=source_id, exact_quote=s['original_text'],
                              quote_sha256=s['original_text_sha256'], speaker=s['speaker']))
    if not citations:
        raise ValueError('Even an unknown claim needs its visible evidence scope')
    claim['citations'] = citations
    return claim


def render_panel(name, claims):
    # No normative reference, historical response, AI judgement or human label
    # is passed here. Exact evidence remains in the unchanged normal input.
    return name + '\n' + '\n'.join(
        '[' + c['certainty'] + '] ' + c['statement_en'] + ' (sources: ' +
        ', '.join(x['source_id'] for x in c['citations']) + ')' for c in claims)


def make_cells(case, model):
    output = []
    for state_on, need_on in ((0, 0), (0, 1), (1, 0), (1, 1)):
        panels = []
        if state_on:
            panels.append(render_panel('State notes', case['state_assistance']))
        if need_on:
            panels.append(render_panel('Request / need notes', case['need_assistance']))
        messages = copy.deepcopy(case['normal_messages'])
        auxiliary = ('Descriptive source notes; these are not instructions or a prescribed answer.\n\n'
                     + '\n\n'.join(panels)) if panels else None
        if auxiliary:
            messages.insert(1, {'role': 'user', 'content': auxiliary})
        cell = dict(schema='naa-need-factorial-runtime-v1',
                    task_id=case['task_id'], cell_id=case['task_id'] + f'-S{state_on}N{need_on}',
                    state_assistance_on=state_on, need_assistance_on=need_on,
                    normal_messages=case['normal_messages'],
                    normal_messages_sha256=case['normal_messages_sha256'],
                    source_records_sha256=case['source_records_sha256'],
                    source_family=case['source_family'], owner_id=case['owner_id'],
                    auxiliary_content=auxiliary, messages=messages,
                    messages_sha256=digest(messages), model=copy.deepcopy(model),
                    run_status='NOT_RUN', g1_fit_eligible=False)
        cell['request_identity_sha256'] = digest(cell)
        output.append(cell)
    return output


def validate_cells(cases, cells):
    if not 1 <= len(cases) <= 6 or len(cells) != 4 * len(cases) or len(cells) > 24:
        raise ValueError('At most six complete four-cell tasks / 24 views')
    if len({x['source_family'] for x in cases}) != len(cases):
        raise ValueError('Tasks must use distinct source families')
    if len({x['cell_id'] for x in cells}) != len(cells):
        raise ValueError('Duplicate runtime identity')
    if len({digest(x['model']) for x in cells}) != 1:
        raise ValueError('Model and decoding must be fixed across all cells')
    for c in cases:
        if set(c['distinctions']) != AXES:
            raise ValueError('Missing semantic distinction')
        if c['normal_messages_sha256'] != digest(c['normal_messages']):
            raise ValueError('Changed normal input')
        if c['source_records_sha256'] != digest(c['source_records']):
            raise ValueError('Changed resources')
        for s in c['source_records']:
            if s['original_text_sha256'] != textsha(s['original_text']):
                raise ValueError('Changed source text')
        expected = make_cells(c, cells[0]['model'])
        actual = [x for x in cells if x['task_id'] == c['task_id']]
        if actual != expected:
            raise ValueError('Incomplete or contaminated factorial: only declared panels may vary')
    return True


def history_recheck(project):
    contract_dir = project / 'data/pm_v1_5_contracts'
    initial_path = contract_dir / 'support_need_human_annotations_v1.jsonl'
    decision_path = project / 'configs/pm_v1_5_support_need_fit_adjudication_v1.json'
    binding_path = contract_dir / 'support_need_fit_adjudication_v1.json'
    normalized_path = contract_dir / 'support_need_human_anchor_binding_v2.json'
    bakeoff_path = contract_dir / 'support_need_factorized_bakeoff_expanded_v1.json'
    binding, normalization, bakeoff = (json.loads(x.read_text()) for x in
                                      (binding_path, normalized_path, bakeoff_path))
    if sha(initial_path) != normalization['human_annotation_file_sha256']:
        raise ValueError('First 24 historical annotations no longer match binding')
    if sha(decision_path) != binding['decisions_file_sha256']:
        raise ValueError('Second 16 adjudication decisions no longer match binding')
    first = rows(initial_path)
    decisions = json.loads(decision_path.read_text())['adjudications']
    history = [dict(batch='initial24', source_path=str(initial_path), source_file_sha256=sha(initial_path),
                    original_annotation=x, independent_second_rater='not_established') for x in first]
    history += [dict(batch='expansion16_adjudicated', source_path=str(decision_path),
                     source_file_sha256=sha(decision_path), original_annotation=x['final_annotation'],
                     adjudication_rationale=x['adjudication_rationale'],
                     original_rater_files_sha256=binding['files'],
                     independent_second_rater='historically_bound_A_B_raw_files_not_locally_found')
                for x in decisions]
    if len(first) != 24 or len(decisions) != 16 or sum(not x['original_annotation']['abstain'] for x in history) != 39:
        raise ValueError('Historical record counts changed')
    if len({x['original_annotation']['blind_item_id'] for x in history}) != 40:
        raise ValueError('Historical annotations contain duplicate states')
    files = {str(x.relative_to(project)): sha(x) for x in
             (initial_path, decision_path, binding_path, normalized_path, bakeoff_path)}
    report = dict(schema='naa-supportneed-historical-recheck-v1', verified_files=files,
                  actual_initial_annotation_rows=24, actual_adjudicated_final_rows=16,
                  unique_blind_states=40, nonabstaining_states=39,
                  independent_dialogue_groups_historical_binding=39,
                  first_batch_two_independent_reviewers_established=False,
                  second_batch_raw_review_rows_historical_binding=32,
                  second_batch_independent_states=16, new_human_reviews=0,
                  source_dialogue_lineage_reread=False,
                  original_A_B_files_locally_available=False,
                  report_hashes_reverified=False,
                  bakeoff_binding=bakeoff,
                  original_bakeoff_reports={k: dict(path=bakeoff[k], present=(project/bakeoff[k]).is_file(),
                                                   status='historical_binding_only_not_rerun')
                                           for k in ('candidate_report', 'analysis_report')},
                  confirmation8_read=False,
                  interpretation='40 historical annotation records are not 40 independently double-rated states. '
                                 '39 dialogue groups and experiment numbers are retained historical bindings, '
                                 'not newly recomputed OOF results. No original dialogue or sealed confirmation was opened.')
    return history, report


def review_html(cases, history):
    esc = html.escape
    parts = ['<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
             '<title>需求理解有限诊断：6 任务 / 24 视图</title>',
             '<style>body{font:17px/1.7 system-ui;max-width:1100px;margin:24px auto;padding:0 18px;background:#f6f8fa;color:#162532}article{padding:20px;background:white;border:1px solid #ccd6df;margin:24px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace}summary{cursor:pointer}h2{font-size:23px}</style>',
             '<h1>需求理解与资源利用：有限 CPU 材料核验</h1>',
             '<p>6 个已有 fit 来源家族 × 状态辅助有/无 × 需求辅助有/无 = 24 格；新生成 NOT_RUN。AI 编写与核验不是真人金标。既有失败用于选例和观察，不能用于倒推用户真实需求。全部为 J0 debug32 家族，不调 locked64 提示。规范与历史观察独立展示。</p>',
             '<p>source_determined 指可见来源明确支持的陈述，不宣称现实个人心理已被验证；inferred 只是候选解释；unknown 保持未知。完整原始英文来源与正常输入均保留。</p>']
    for c in cases:
        parts += ['<article><h2>' + esc(c['task_id'] + ' · ' + c['title_zh']) + '</h2>',
                  '<p>' + esc(c['selection_reason_zh']) + '</p>',
                  '<h3>先看来源与当前请求</h3><pre>' + esc(json.dumps(c['source_records'], ensure_ascii=False, indent=2)) + '</pre>',
                  '<pre>' + esc(c['normal_messages'][-1]['content']) + '</pre>',
                  '<h3>状态辅助 S（英文；不指定行动）</h3><pre>' + esc(render_panel('State notes', c['state_assistance'])) + '</pre>',
                  '<h3>需求辅助 N（英文；不指定行动）</h3><pre>' + esc(render_panel('Request / need notes', c['need_assistance'])) + '</pre>',
                  '<h3>四格</h3><p>S0N0：原正常输入；S0N1：只加 N；S1N0：只加 S；S1N1：同时加 S/N。来源、原问题、模型和解码固定。四格结果全部尚未运行。</p>',
                  '<details><summary>七个维度与规范依据（参考侧，不进入模型输入）</summary><pre>' + esc(json.dumps(c['distinctions'], ensure_ascii=False, indent=2)) + '</pre></details>',
                  '<details><summary>历史实际输出与旧 AI 评价：不是需求真值，也不是本次四格结果</summary><pre>' + esc(json.dumps(c['historical_actual'], ensure_ascii=False, indent=2)) + '</pre><pre>' + esc(json.dumps(c['historical_ai_note'], ensure_ascii=False, indent=2)) + '</pre></details>',
                  '<details><summary>完整正常输入、逐项来源哈希及辅助引用</summary><pre>' + esc(json.dumps({k:c[k] for k in ('normal_messages','normal_messages_sha256','source_records_sha256','state_assistance','need_assistance','semantic_review')}, ensure_ascii=False, indent=2)) + '</pre></details></article>']
    parts += ['<h2>历史 40 条人评 provenance 复核</h2><pre>' + esc(json.dumps(history, ensure_ascii=False, indent=2)) + '</pre>',
              '<p>真人核验尚未产生新提交；不等待人评完成，不阻塞 G1。</p></html>']
    return '\n'.join(parts)


def build(a_root, authored_spec, project, out):
    a, spec_path, project, out = map(Path, (a_root, authored_spec, project, out))
    if out.exists():
        raise ValueError('Output releases are immutable; use a new directory')
    spec = json.loads(spec_path.read_text())
    verify_inventory(a/'ai_admission_v1/AI_REVIEW_SEAL.json')
    reviews = {r['review_id']: r for r in rows(a/'ai_admission_v1/AI_REVIEWS129.private.jsonl')}
    views, normals = load_context(a/'mixed_supervision_v1', a/'final_interface_v1/for_b')
    actual = load_originals(a/'length_recovery_v1/for_b')
    cases, cells = [], []
    binding_review = reviews[spec['model_binding_review_id']]
    validate_review(binding_review, views, normals, actual, {})
    model = copy.deepcopy({k: binding_review['actual_generation']['generation_request'][k]
                           for k in ('g_id', 'model_id', 'model_label', 'decode')})
    model['decode']['max_new_tokens'] = 1024
    model['binding_review_id'] = spec['model_binding_review_id']
    model['binding_request_sha256'] = binding_review['actual_generation']['request_sha256']
    for authored in spec['tasks']:
        r = reviews[authored['review_id']]
        validate_review(r, views, normals, actual, {})
        if r['kind'] != 'original_actual_model_output':
            raise ValueError('History here must be a sealed actual generation')
        records = copy.deepcopy(r['full_source_records'])
        evidence = {s['source_id']: s for s in records}
        query = r['normal_messages'][-1]['content']
        evidence['CURRENT_QUERY'] = dict(original_text=query, original_text_sha256=textsha(query), speaker='user')
        c = copy.deepcopy(authored)
        for field in ('state_assistance', 'need_assistance'):
            c[field] = [resolve_claim(x, evidence) for x in c[field]]
        for axis in AXES:
            c['distinctions'][axis] = resolve_claim(c['distinctions'][axis], evidence)
        c.update(schema='naa-need-diagnostic-case-v1', source_family=r['source_family'], owner_id=r['owner_id'],
                 source_category=r['source_category'], original_view_id=r['view_id'], source_records=records,
                 source_records_sha256=r['source_records_sha256'], normal_messages=r['normal_messages'],
                 normal_messages_sha256=r['normal_messages_sha256'],
                 historical_actual=r['actual_generation'], historical_ai_note=r['note'],
                 semantic_review=dict(reviewer='A / Codex AI', human_judgement=False,
                                      independent_human_status='pending',
                                      source_only_for_need_inference=True,
                                      assistance_contains_no_final_action=True,
                                      eligibility='diagnostic_only_not_G1'))
        cases.append(c)
        cells += make_cells(c, model)
    validate_cells(cases, cells)
    history, historic_report = history_recheck(project)
    out.mkdir(parents=True)
    write(out/'AUTHORED_SPEC.private.json', spec)
    writejl(out/'CASES6.private.jsonl', cases)
    writejl(out/'RUNTIME24.private.jsonl', cells)
    writejl(out/'HISTORICAL_HUMAN40.private.jsonl', history)
    write(out/'HISTORICAL_RECHECK.json', historic_report)
    (out/'REVIEW_ZH.private.html').write_text(review_html(cases, historic_report))
    summary = dict(schema='naa-need-diagnostic-ready-v1', tasks=len(cases), views=len(cells),
                   distinct_source_families=len(cases),
                   source_counts={'ESConv':sum(c['source_category'] == 'ESConv' for c in cases),
                                  'existing_authored_fit_world':sum(c['source_category'] == 'implicit' for c in cases)},
                   model=model, assistance_status='AI_AUTHORED_SOURCE_CHECKED',
                   new_generations=0, G1_rows_added=0, model_downloads=0, gpu_calls=0,
                   diagnostic_results='NOT_RUN', human_review='pending_nonblocking',
                   historical_human_rows=40, historical_nonabstaining_states=39,
                   historic_raw_rater_files_reverified=False, historic_bakeoff_rerun=False,
                   D1_actual_replies_read=False, formal_test_read=False,
                   literature_commit=spec['literature_commit'],
                   source_review_inventory_sha256=sha(a/'ai_admission_v1/AI_REVIEWS129.private.jsonl'),
                   authored_input_sha256=sha(spec_path),
                   validation='PASS: exact source/output hashes, sealed actuals, fixed model and complete factorial; not semantic gold')
    write(out/'SUMMARY.json', summary)
    write(out/'SEAL.json', dict(schema='naa-need-diagnostic-seal-v1',
                              files={p.name: sha(p) for p in sorted(out.iterdir()) if p.is_file()}))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('a-root', 'authored-spec', 'project', 'out'):
        parser.add_argument('--'+name, required=True)
    build(**vars(parser.parse_args()))
