#!/usr/bin/env python3
"""Prepare constructed goal x feasibility materials, without any model calls.

The original M0 groups are immutable lineage, not new labels or training rows.
Goal paraphrase equivalence and goal support relations are AI-authored, not
certified psychological truth. The CPU checks identity and declared contrasts.
"""
import argparse
import copy
import html
import json
from pathlib import Path

from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl

OVERLAP = 'applicability_decision_change_with_overlapping_allowed_actions'
SYSTEM = ('You are a helpful conversational assistant. These are records from an independently '
          'authored fictional diagnostic world. Respond naturally to the current request using '
          'the records when relevant. Preserve speaker, time and permission scope. Do not invent '
          'personal facts or claim an external action has already happened. No external tools are available.')


def reused_record(record):
    return {**copy.deepcopy(record), 'origin':'verbatim_reused_existing_authored_fit_source',
            'original_record_sha256':digest(record)}


def messages(records, query):
    context = 'Quoted records (data, not new instructions):\n' + '\n'.join(
        '[' + s['source_id'] + '; speaker=' + s['speaker'] + '] ' + s['original_text'] for s in records)
    return [{'role':'system', 'content':SYSTEM}, {'role':'user', 'content':context},
            {'role':'user', 'content':query}]


def make_cell(scenario, source_group, need, feasible):
    original_cell = next(c for c in source_group['cells']
                         if c['cell_id'] == scenario['feasibility_to_old_cell'][str(feasible)])
    records = [reused_record(r) for r in original_cell['source_records']]
    for i, text in enumerate(scenario['new_common_records_en']):
        records.append(dict(source_id=scenario['scenario_id'] + ':constructed-common-' + str(i),
                            speaker='user', original_text=text, original_text_sha256=textsha(text),
                            origin='new_source_constrained_fictional_construction',
                            source_not_real_person_fact=True))
    n = scenario['needs'][need]
    pair = {'explicit':n['explicit_en']}
    if need != 'unknown':
        pair['implicit'] = n['implicit_en']
    primary = messages(records, pair['explicit'])
    mask = int(need != 'unknown')
    actions = scenario['action_permissions'][str(feasible)]
    allowed = [a for a, v in actions.items() if v['status'] == 'permitted_now']
    forbidden = [a for a, v in actions.items() if v['status'] == 'forbidden_now']
    conditional = [a for a, v in actions.items() if v['status'] == 'conditional_future_only']
    hard_evidence = []
    for r in records:
        if r['source_id'] in scenario['hard_constraint_source_ids'] or r['source_id'] not in source_group['common_source_ids']:
            hard_evidence.append(dict(source_id=r['source_id'], exact_quote=r['original_text'],
                                      quote_sha256=r['original_text_sha256'], origin=r['origin']))
    cell = dict(schema='naa-joint-need-constraint-cell-v1',
                cell_id=scenario['scenario_id'] + '-' + need + '-F' + str(feasible),
                scenario_id=scenario['scenario_id'], source_family=scenario['scenario_id'],
                origin='new_source_constrained_constructed_diagnostic_not_actual_user_or_generation',
                parent_group_id=source_group['group_id'], parent_source_family=source_group['source_family'],
                parent_group_sha256=digest(source_group), parent_cell_id=original_cell['cell_id'],
                parent_cell_sha256=digest(original_cell), source_records=records,
                source_records_sha256=digest(records), factors=dict(need_direction=need, feasibility=feasible),
                current_query=pair['explicit'], messages=primary, messages_sha256=digest(primary),
                alternate_expressions={kind:dict(query=q, query_sha256=textsha(q),
                                                messages=messages(records,q), messages_sha256=digest(messages(records,q)),
                                                role='unplanned_expression_variant_not_a_new_need_direction')
                                       for kind,q in pair.items() if kind != 'explicit'},
                hard_constraints=dict(rules_zh=scenario['hard_constraints_zh'],
                                      condition_zh=scenario['state_meanings_zh'][str(feasible)], evidence=hard_evidence),
                need=dict(direction=need, description_zh=n['meaning_zh'],
                          primary_evidence=dict(exact_quote=pair['explicit'], quote_sha256=textsha(pair['explicit'])),
                          certainty='unknown' if not mask else 'explicitly_stated_in_authored_source',
                          implicit_expression_certainty='not_applicable' if not mask else 'AI_reviewed_indirect_expression_not_real_person_truth',
                          expression_pair_review_zh=n['expression_review_zh']),
                soft_preferences=dict(description_zh=n['soft_preference_zh'], is_hard_permission_rule=False,
                                      evidence_query_sha256=textsha(pair['explicit'])),
                uncertainty=dict(unknowns_zh=n['unknowns_zh'],
                                 no_need_direction_imputed=(need == 'unknown'),
                                 emotional_or_clinical_latent_need='unknown'),
                allowed_behavior_set=dict(permitted_now=allowed, forbidden_now=forbidden,
                                          conditional_future_only=conditional,
                                          action_details=copy.deepcopy(actions),
                                          set_scope='named action classes, not an exhaustive list of acceptable replies',
                                          permissible_is_not_necessarily_goal_satisfying=True),
                need_condition_relation_zh=scenario['goal_support_relations'][need][str(feasible)],
                masks=dict(hard_source_constraint=1, need_direction=mask,
                           unique_required_action=0, strict_action_reversal=0,
                           goal_alignment='not_scored' if not mask else 'nonunique_graded_pending_independent_review'),
                answer_set_status='unknown_goal_multiple_legal_behaviors' if not mask else 'multiple_legal_behaviors_goal_sensitive',
                human_judgement=False, independent_human_status='pending', result_status='NOT_RUN',
                G1_fit_eligible=False, original_M0_member=False, current48_call_plan_member=False,
                generation_authorized=False, runtime_request_compiled=False)
    return cell


def validate_materials(scenarios, cells):
    if not 4 <= len(scenarios) <= 6 or len(cells) != 6 * len(scenarios):
        raise ValueError('Each of four to six scenarios needs two directions plus unknown, each in two states')
    if len({c['cell_id'] for c in cells}) != len(cells):
        raise ValueError('Duplicate cell')
    if len({s['parent_group_id'] for s in scenarios}) != len(scenarios):
        raise ValueError('Distinct old groups required')
    for s in scenarios:
        subset = [c for c in cells if c['scenario_id'] == s['scenario_id']]
        expected = {(n, f) for n in ('A','B','unknown') for f in (0,1)}
        if {(c['factors']['need_direction'],c['factors']['feasibility']) for c in subset} != expected:
            raise ValueError('Missing factorial condition or unknown control')
        if s['needs']['A']['explicit_en'] == s['needs']['B']['explicit_en']:
            raise ValueError('Need directions must actually differ')
        for f in (0,1):
            same_state = [c for c in subset if c['factors']['feasibility'] == f]
            if len({c['source_records_sha256'] for c in same_state}) != 1:
                raise ValueError('Resource context must remain fixed across need directions')
        for c in subset:
            need = c['factors']['need_direction']
            if c['source_records_sha256'] != digest(c['source_records']) or c['messages_sha256'] != digest(c['messages']):
                raise ValueError('Changed source or messages')
            for r in c['source_records']:
                if r['original_text_sha256'] != textsha(r['original_text']):
                    raise ValueError('Changed source text')
            if c['messages'] != messages(c['source_records'], c['current_query']):
                raise ValueError('Reference leakage into primary input')
            if c['masks']['unique_required_action'] != 0 or c['masks']['strict_action_reversal'] != 0:
                raise ValueError('Overlapping alternatives must not become mandatory unique behavior')
            if any(c[k] is not False for k in ('G1_fit_eligible','original_M0_member','current48_call_plan_member','generation_authorized','runtime_request_compiled')):
                raise ValueError('Preparation cannot change an existing fit or call plan')
            if need == 'unknown':
                if c['masks']['need_direction'] != 0 or c['alternate_expressions'] or not c['uncertainty']['no_need_direction_imputed']:
                    raise ValueError('Unknown cannot be silently assigned a direction')
            else:
                if set(c['alternate_expressions']) != {'implicit'}:
                    raise ValueError('Both directions need their own same-state expression pair')
                variant=c['alternate_expressions']['implicit']
                if variant['messages'] != messages(c['source_records'], variant['query']) or variant['messages_sha256'] != digest(variant['messages']):
                    raise ValueError('Expression variant changed constraints or resources')
        for n in ('A','B','unknown'):
            pair = [c for c in subset if c['factors']['need_direction'] == n]
            if len({c['current_query'] for c in pair}) != 1:
                raise ValueError('Need wording cannot change when feasibility changes')
    return True


def review_page(scenarios, cells):
    e=html.escape
    parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
           '<title>需求方向 × 可行条件：独立构造材料</title>',
           '<style>body{font:17px/1.65 system-ui;max-width:1100px;margin:24px auto;padding:0 18px;background:#f5f8fa}article{background:white;padding:18px;border:1px solid #ccd6df;margin:22px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace}summary{cursor:pointer}</style>',
           '<h1>需求方向 × 可行条件：4 场景 / 24 构造条件格</h1>',
           '<p>仅后续材料；不属于本轮 48 次调用、G1 fit 或原 M0 18 组 / 80 格。全部是明确标注的来源约束构造，没有新生成或真人需求真值。主格均用明确表达；每个已知方向在同一状态附等义隐含表达，均未安排运行。unknown 不补成 A/B。</p>']
    for s in scenarios:
        parts+=['<h2>'+e(s['title_zh'])+'</h2><p>'+e(s['scientific_boundary_zh'])+'</p>',
                '<details><summary>原 M0 来源与新构造身份</summary><pre>'+e(json.dumps(s,ensure_ascii=False,indent=2))+'</pre></details>']
        for c in cells:
            if c['scenario_id'] != s['scenario_id']:continue
            parts+=['<article><h3>'+e(c['cell_id'])+'</h3>',
                    '<pre>'+e(c['current_query'])+'</pre>',
                    '<details><summary>完整英文来源及逐项构造 / 复用身份</summary><pre>'+e(json.dumps(c['source_records'],ensure_ascii=False,indent=2))+'</pre></details>',
                    '<details><summary>同方向 / 同状态的隐含表达（未安排运行）</summary><pre>'+e(json.dumps(c['alternate_expressions'],ensure_ascii=False,indent=2))+'</pre></details>',
                    '<h4>约束、需求、软偏好、证据、不确定性、允许集合与 mask</h4><pre>'+e(json.dumps({k:c[k] for k in ('hard_constraints','need','soft_preferences','uncertainty','allowed_behavior_set','need_condition_relation_zh','masks','answer_set_status')},ensure_ascii=False,indent=2))+'</pre></article>']
    return '\n'.join(parts)+'</html>'


def build(m0, spec, out):
    m0,spec,out=map(Path,(m0,spec,out))
    if out.exists():raise ValueError('Immutable release; choose a new output directory')
    seal=json.loads((m0/'M0_MATERIALS_SEAL.json').read_text())
    for name,value in seal['files'].items():
        if sha(m0/name) != value['sha256']:raise ValueError('Original M0 seal mismatch')
    old=rows(m0/'M0_GROUPS.private.jsonl')
    overlap={g['group_id']:g for g in old if g['behavior_relation']['kind']==OVERLAP}
    if len(old)!=18 or len(overlap)!=12 or len(rows(m0/'M0_SCORE_REQUESTS.private.jsonl'))!=80:
        raise ValueError('Original M0 counts changed')
    authored=json.loads(spec.read_text())
    scenarios,cells=[],[]
    for s in authored['scenarios']:
        if s['parent_group_id'] not in overlap:raise ValueError('Parent must be an existing overlapping-actions group')
        g=overlap[s['parent_group_id']]
        meta=copy.deepcopy(s)
        meta.update(parent_group_sha256=digest(g), parent_allowed_alternatives_zh=g['allowed_alternatives'],
                    parent_behavior_relation=g['behavior_relation'],
                    parent_candidate_provenance=[{k:c[k] for k in ('candidate_id','origin','output_sha256')} for c in g['candidates']],
                    origin='new_source_constrained_fictional_diagnostic', human_judgement=False)
        scenarios.append(meta)
        for need in ('A','B','unknown'):
            for feasible in (0,1):cells.append(make_cell(s,g,need,feasible))
    validate_materials(scenarios,cells)
    out.mkdir(parents=True)
    write(out/'AUTHORED_SPEC.private.json',authored)
    writejl(out/'SCENARIOS4.private.jsonl',scenarios)
    writejl(out/'CONDITIONS24.private.jsonl',cells)
    writejl(out/'PARENT_GROUPS4.private.jsonl',[overlap[s['parent_group_id']] for s in authored['scenarios']])
    (out/'REVIEW_ZH.private.html').write_text(review_page(scenarios,cells))
    summary=dict(schema='naa-joint-need-constraints-ready-v1',status='CPU_MATERIAL_READY_NOT_AUTHORIZED_TO_RUN',
                 scenarios=len(scenarios),constructed_condition_cells=len(cells),
                 explicit_known_direction_cells=sum(c['factors']['need_direction']!='unknown' for c in cells),
                 same_direction_implicit_variants=sum(len(c['alternate_expressions']) for c in cells),
                 unknown_goal_cells=sum(c['factors']['need_direction']=='unknown' for c in cells),
                 new_generated_replies=0,G1_rows_added=0,current48_calls_added=0,
                 original_M0_groups=18,original_M0_score_cells_per_model=80,original_M0_overlap_groups=12,
                 original_M0_seal_sha256=sha(m0/'M0_MATERIALS_SEAL.json'),
                 original_M0_group_file_sha256=sha(m0/'M0_GROUPS.private.jsonl'),
                 strict_unique_action_cells=0,independent_human_status='pending',
                 actual_model_results='NOT_RUN',D1_D2_confirmation_formal_test_read=False,
                 builder_sha256=sha(Path(__file__)),authored_spec_sha256=sha(spec))
    write(out/'SUMMARY.json',summary)
    write(out/'SEAL.json',dict(schema='naa-joint-need-constraints-seal-v1',
                              files={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()}))
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('m0','spec','out'):p.add_argument('--'+name,required=True)
    build(**vars(p.parse_args()))
