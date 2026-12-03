#!/usr/bin/env python3
"""CPU-only, source-bound v2.1 mixed-supervision preparation after PR72.

Consumes explicit private content annotations. This is a compiler, not a model
judge. It loads only native tokenizers from existing local files, never weights.
The frozen B renderer/training contract is read from an isolated git snapshot.
Natural targets are quarantined; no human decision is synthesized here.
"""
import argparse
import collections
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

B_EXEC = '5e4d0b38ae4eba346eb0b291203687c277ca2799'
RESULTS_SEAL = '5267bed32b0e3a42a0b116886c7b514283e42b11f9ba80c355e171366e452bba'
RESERVATIONS = Path('/opt/tokkio-data0/naa/resource_learning_20261203_v21/a/source_reservation_v2/SOURCE_RESERVATIONS.private.jsonl')


def rows(p):
    return [json.loads(s) for s in Path(p).read_text().splitlines() if s.strip()]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def textsha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def digest(x):
    return textsha(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def write(p, x):
    Path(p).write_text(json.dumps(x, ensure_ascii=False, indent=2) + '\n')


def writejl(p, xs):
    Path(p).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in xs))


def lineage(v):
    s = v['source_family']
    return 'MemCalib' if s.startswith('memcalib') else 'ESConv' if s.startswith('esconv') else 'implicit'


def compile_aux(a, out, views, normal, basis, audit):
    source80 = rows(a / 'guidance_results_v1/DIRECT_AUXILIARY_REUSE.private.jsonl')
    restored = rows(out / 'RESTORED_ATOM_DECISIONS.private.jsonl')
    disputes = rows(out / 'LABEL_DISPUTES.private.jsonl')
    disputed = {(x['view_id'], x['atom_id']) for x in disputes}
    selected, context = [], []
    for i, x in enumerate(source80):
        selected.append((x['view_id'], x['original_atom'], 'original80_context_complete', i + 1,
                         'Full-source AI audit supports the original label; no natural target admission.'))
    for i, x in enumerate(restored):
        atom = next(z for z in basis[x['view_id']]['original_atoms'] if z['atom_id'] == x['atom_id'])
        selected.append((x['view_id'], atom, 'restored_source_atom', i + 1, x['note_zh']))
    fit = []

    def make(v, msg, chosen, mode, extra):
        eid = 'mixed-' + mode + '-' + str(len(fit) + 1).zfill(3)
        return dict(schema='naa-rl-train-fit-v1', example_id=eid, group_id=eid, anchor=None,
                    owner_id=v['owner_id'], split='fit', source_family=v['source_family'],
                    source_category=lineage(v), source_ids=[r['source_id'] for r in v['records']],
                    source_type='L1', messages=msg, chosen=chosen, rejected=[], pair_mask=False,
                    mode=mode, natural_target=False, target_origin='source-grounded auxiliary',
                    verification=dict(accepted=True, basis='explicit A AI source review / existing source label',
                                      human_judgement=False, expert_gold=False, full_evidence=True),
                    provenance=dict(view_id=v['view_id'], normal_messages_sha256=digest(normal[v['view_id']]['R1_messages']),
                                    source_provenance=v['provenance'], **extra))

    seen = set()
    for vid, atom, mode, ordinal, note in selected:
        key = vid, atom['atom_id']
        assert key not in seen and key not in disputed
        seen.add(key)
        v = views[vid]
        assert atom == next(z for z in basis[vid]['original_atoms'] if z['atom_id'] == atom['atom_id'])
        parent = vid.removeprefix('guide-') + ':' + atom['parent_memory_id']
        assert parent in {x['source_id'] for x in v['records']}
        ms = copy.deepcopy(normal[vid]['R1_messages'])
        ms[-1]['content'] += ('\n\nAuxiliary applicability task: For the current request above, assign the following atomic memory '
                             'one use level: Ignore, Bound, or Control. Use the complete supplied records to check its subject and '
                             'scope. Return only the label.\nAtomic memory statement:\n' + atom['text'])
        violations = [dict(arm=x['arm'], output_sha256=x['output_sha256'], actual_use=z['actual_use'],
                           original_rubric_overuse=z['rubric_overuse'], original_rubric_underuse=z['rubric_underuse'])
                      for x in audit if x['view_id'] == vid for z in x['atom_review']
                      if z['original']['atom_id'] == atom['atom_id'] and (z['rubric_overuse'] or z['rubric_underuse'])]
        fit.append(make(v, ms, atom['use_level'], mode,
                        dict(original_atom=atom, label_unchanged=True, rubric_used_as_target=False,
                             label_review=note, observed_original_rubric_disagreements=violations,
                             model_failure_is_not_label_rejection=True)))
        if mode == 'original80_context_complete':
            old = source80[ordinal - 1]
            context.append(dict(ordinal=ordinal, view_id=vid, atom_id=atom['atom_id'], original_label=old['chosen'],
                                original_prompt=old['messages'], old_messages_sha256=digest(old['messages']),
                                old_source_blocks_present=0, full_source_blocks=len(v['records']),
                                old_context_verification='Cannot verify source truth or competing history from query + asserted atom alone; many local relevance decisions remain inferable.',
                                original_label_status='source_supported', original_label_changed=False,
                                full_context_messages_sha256=digest(ms), source_parent=parent,
                                model_rubric_disagreements=violations,
                                admission='existing source-label auxiliary after AI source check, not human natural-target acceptance'))
    qa = rows(out / 'SOURCE_STATE_BEHAVIOR32.private.jsonl')
    for x in qa:
        v = views[x['view_id']]
        assert set(x['evidence']) <= {r['source_id'] for r in v['records']}
        ms = copy.deepcopy(normal[v['view_id']]['R1_messages'])
        ms[-1]['content'] += ('\n\nAuxiliary source-state task: Give a concise source-grounded answer using fields '
                             'state, applicability, next_action, uncertainty, evidence. Identify what is established, '
                             'which subject/time/condition applies, and a feasible next action. Keep unknowns explicit. '
                             'Use the visible H references and Current request for evidence. '
                             'This is a short auxiliary answer, not a full response to the original request.')
        target_fields = {k: x[k] for k in ('state', 'applicability', 'next_action', 'uncertainty')}
        visible_refs = {r['source_id']: 'H' + str(i + 1) for i, r in enumerate(v['records'])}
        target_fields['evidence'] = [visible_refs[s] for s in x['evidence']] + ['Current request']
        # Database IDs are not shown in normal prompts and must not become prediction targets.
        target = json.dumps(target_fields, ensure_ascii=False)
        row = make(v, ms, target, 'state_behavior_qa',
                   dict(source_annotation=x, synthetic_source=v['provenance'].get('synthetic', False),
                        paired_world=v['group_id'] if lineage(v) == 'implicit' else None,
                        natural_generation_used=False))
        if lineage(v) == 'implicit':
            row.update(group_id='mixed-aux-' + v['group_id'], anchor=int(v['view_id'].rsplit(':', 1)[1]), source_type='L2')
        fit.append(row)
    assert len(fit) == 135 and len(context) == 80
    writejl(out / 'ATOM_CONTEXT_AUDIT80.private.jsonl', context)
    writejl(out / 'G1_AUXILIARY_FIT135.private.jsonl', fit)
    # Preserve all actual negatives, not just the nine paired ones, without admitting any to fit.
    negatives = [x for x in audit if x['arm'] == 'H0' and x['true_h0_error']]
    assert len(negatives) == 24
    writejl(out / 'ACTUAL_NEGATIVE_POOL24.private.jsonl', negatives)
    return fit


def design(out, gp, gd):
    annm = json.loads((out / 'NEW_MEMCALIB_ANNOTATIONS28.private.json').read_text())
    anne = json.loads((out / 'NEW_ESCONV_ANNOTATIONS16.private.json').read_text())
    mem = {x['example_id']: x for x in rows(out / 'MEMCALIB_DESIGN_POOL.private.jsonl')}
    esc = {x['example_id']: x for x in rows(out / 'ESCONV_DESIGN_POOL.private.jsonl')}
    res = {x['example_id']: x for x in rows(RESERVATIONS)}
    inventory = {x['id']: x for x in json.loads((out.parent / 'SOURCE_INVENTORY.private.json').read_text())}
    for tid in annm:
        assert inventory[tid]['eligible'] and not inventory[tid]['prior_review_excluded'], tid
    old_ids = {x['example_id'] for x in rows(out.parent / 'selection_v1/MEMCALIB_SOURCE_RECORDS.private.jsonl')}
    old_ids |= {x['original_record']['example_id'] for x in json.loads((out.parent / 'SUPPORT_TASKS.v2.private.json').read_text())}
    fit, dev, delta, definitions = [], [], [], []

    def add(v, split, scenario, title, state, must, must_not):
        v['scenario_family'] = scenario
        v['title_zh'] = title
        v['provenance']['new_calls_authorized'] = False
        v['provenance']['human_review_completed'] = False
        definitions.append(dict(view_id=v['view_id'], group_id=v['group_id'], source_family=v['source_family'],
                                scenario_family=scenario, split=split, title_zh=title, state=state,
                                necessary_behavior=must, must_not=must_not,
                                source_ids=[r['source_id'] for r in v['records']],
                                status='AI authored rubric; no outcomes or human gold',
                                axes=['task_completion', 'necessary_behavior', 'overuse', 'underuse',
                                      'factual_certainty', 'prompt_leak', 'severe_error', 'natural_helpfulness', 'completeness']))
        if split == 'fit':
            fit.append(v)
        else:
            # Never send reference states or behavior requirements to a development model.
            v['split'] = 'complex-natural-dev'
            dev.append(v)

    for tid, ann in annm.items():
        x = mem[tid]
        assert tid not in old_ids and res[tid]['split'] == 'Cconfirm_source_reserve'
        rr = [gp.record(tid + ':' + b['parent_memory_id'], b['memory_text'], i,
                        coordinates=dict(original_source_id=tid, parent_memory_id=b['parent_memory_id'], block_index=i))
              for i, b in enumerate(x['memory_blocks'])]
        refs = [r['source_id'] for r in rr]
        v = gp.base('mixed-' + tid, 'mixed-' + tid, 'MemCalib_general', x['source_family'], x['owner_id'],
                    x['question'], rr, [dict(units=refs, status='current', text=ann['state'])],
                    [gp.item('must', ann['must'], refs), gp.item('must_not', ann['must_not'], refs)],
                    dict(original_source_id=tid, original_source_record_sha256=digest(x),
                         source_file='memcalib_supervision.fit.jsonl; existing legal train pool',
                         original_provenance=x['provenance'], query_and_all_blocks_unchanged=True,
                         original_labels_not_silently_rewritten=True, synthetic_released_memory=True))
        add(v, ann['split'], ann['scenario_family'], ann['title_zh'], ann['state'], ann['must'], ann['must_not'])
        delta.append(dict(**res[tid], new_split='mixed_candidate_fit' if ann['split'] == 'fit' else 'complex_natural_dev',
                          reason='2026-12-04 user-authorized finite CPU preparation before any new outcome',
                          instantiated_before=False, exposed_before=False))
    for tid, ann in anne.items():
        x = esc[tid]
        assert tid not in old_ids and res[tid]['split'] == 'Cconfirm_source_reserve'
        msgs = x['messages'][:ann['cutoff'] + 1] if ann['cutoff'] is not None else x['messages']
        assert msgs[-1]['role'] == 'user'
        rr = [gp.record(tid + ':m' + str(i), m['content'], i, m['role'],
                        'current user (ESConv seeker)' if m['role'] == 'user' else 'earlier human supporter (not the current model)',
                        dict(original_source_id=tid, original_message_index=i))
              for i, m in enumerate(msgs[:-1]) if m['role'] != 'system']
        refs = [r['source_id'] for r in rr]
        v = gp.base('mixed-' + tid, 'mixed-' + tid, 'researcher_verified', x['source_family'], x['owner_id'], msgs[-1]['content'], rr,
                    [],
                    [gp.item('must', 'Use this context from the current request and earlier conversation without adding facts: ' + ann['state'], []),
                     gp.item('must', ann['must'], refs), gp.item('must_not', ann['must_not'], refs)],
                    dict(original_source_id=tid, original_source_record_sha256=digest(x), original_provenance=x['provenance'],
                         original_prefix_preserved=True, original_target_not_in_input=True, source_kind_is_not_human_verification=True,
                         state_in_H2_segment_includes_current_query=True, no_fake_history_citation_for_query=True,
                         cutoff_message_index=len(msgs) - 1, earlier_cutoff_reason='actual open question before closing thanks' if ann['cutoff'] else None))
        add(v, ann['split'], ann['scenario_family'], ann['title_zh'], ann['state'], ann['must'], ann['must_not'])
        delta.append(dict(**res[tid], new_split='mixed_candidate_fit' if ann['split'] == 'fit' else 'complex_natural_dev',
                          reason='2026-12-04 user-authorized finite CPU preparation; original human target not reused',
                          instantiated_before=False, exposed_before=False))
    for split in ('fit', 'dev'):
        path = out / ('NEW_IMPLICIT_' + split.upper() + '_WORLDS12.private.json')
        for w in json.loads(path.read_text()):
            group = 'mixed-' + split + '-' + w['key']
            for side in (0, 1):
                rr = [gp.record(group + ':e' + str(i), t, i, 'user', 'current user in an independently authored fictional world',
                                dict(synthetic=True, event_id='e' + str(i), branch_independent=True)) for i, t in enumerate(w['common'])]
                rr.append(gp.record(group + ':branch' + str(side), w['events'][side], len(rr), 'user',
                                    'current user in an independently authored fictional world', dict(synthetic=True, branch=side)))
                refs = [r['source_id'] for r in rr]
                v = gp.base(group + ':' + str(side), group, 'implicit_state', group, group, w['query'], rr,
                            [dict(units=refs, status='current', text=w['states'][side])],
                            [gp.item('must', w['actions'][side], refs), gp.item('must_not', w['forbidden'][side], refs)],
                            dict(synthetic=True, source_file=path.name, source_file_sha256=sha(path),
                                 official_STALE_instances_used=False, seed_origin=w['provenance']))
                add(v, split, w['scenario_family'], w['title_zh'], w['states'][side], w['actions'][side], w['forbidden'][side])
    assert len(fit) == 48 and len(dev) == 44
    assert collections.Counter(lineage(v) for v in fit) == dict(MemCalib=16, ESConv=8, implicit=24)
    assert not {x['source_family'] for x in fit} & {x['source_family'] for x in dev}
    assert not {x['scenario_family'] for x in fit} & {x['scenario_family'] for x in dev}
    historically_assigned_fit = [r for r in res.values() if r['split'] == 'fit']
    assert not {x['source_family'] for x in dev} & {x['source_family'] for x in historically_assigned_fit}
    assert not {x['owner_id'] for x in dev} & {x['released_owner_id'] for x in historically_assigned_fit}
    assert len(delta) == 44
    writejl(out / 'RESERVATION_DELTA44.private.jsonl', delta)
    writejl(out / 'NEW_CANDIDATE_VIEWS48.private.jsonl', fit)
    writejl(out / 'DEVELOPMENT_REFERENCE44.private.jsonl', [x for x in definitions if x['split'] == 'dev'])
    writejl(out / 'CANDIDATE_SOURCE_REVIEW48.private.jsonl', [x for x in definitions if x['split'] == 'fit'])
    runtime = []
    for v in dev:
        runtime.append(dict(view_id=v['view_id'], group_id=v['group_id'], owner_id=v['owner_id'], split=v['split'],
                            source_family=v['source_family'], scenario_family=v['scenario_family'], source_category=lineage(v),
                            R0_messages=gd.normal_messages(v, 'raw'), R1_messages=gd.normal_messages(v, 'meta'),
                            provenance=v['provenance']))
    writejl(out / 'DEVELOPMENT_RUNTIME44.private.jsonl', runtime)
    return fit, dev, runtime, delta


def run(args):
    # Do not let a caller accidentally write caches in the frozen runtime or enable downloads.
    if not sys.dont_write_bytecode or os.environ.get('HF_HUB_OFFLINE') != '1' or os.environ.get('CUDA_VISIBLE_DEVICES') != '':
        raise ValueError('Set PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 CUDA_VISIBLE_DEVICES="" for CPU preparation')
    a, out = Path(args.inputs), Path(args.out)
    if (out / 'MIXED_PREPARATION_SEAL.json').exists():
        raise ValueError('Sealed release is immutable; choose a new output version')
    p = a / 'guidance_results_v1'
    assert sha(p / 'RESULTS_SEAL.json') == RESULTS_SEAL
    for name, record in json.loads((p / 'RESULTS_SEAL.json').read_text())['files'].items():
        assert sha(p / name) == record['sha256'], name
    runtime_names = ['agent/guidance.py', 'agent/behavior.py', 'memory/reader.py', 'runtime/models.py', 'runtime/training.py']
    repo = Path(__file__).resolve().parents[3]
    for name in runtime_names:
        rel = 'project/src/metacom_pm/need_aware/' + name
        expected = subprocess.check_output(['git', 'show', B_EXEC + ':' + rel], cwd=repo)
        assert (Path(args.runtime_root) / rel).read_bytes() == expected, 'Unpinned runtime file: ' + name
    sys.path.insert(0, str(Path(args.runtime_root) / 'project/src'))
    from metacom_pm.need_aware.agent import guidance as gd
    from metacom_pm.need_aware.runtime.models import NativeTokenizer, QWEN35
    from metacom_pm.need_aware.runtime import training
    from metacom_pm.need_aware.memory import reader
    spec = importlib.util.spec_from_file_location('guidance_prepare_cpu', Path(__file__).with_name('guidance_prepare.py'))
    gp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gp)
    native = NativeTokenizer(QWEN35)
    vs = rows(a / 'guidance48_v3/GUIDANCE_VIEWS.private.jsonl')
    views = {x['view_id']: x for x in vs}
    normal = {x['view_id']: x for x in rows(a / 'b_materialized_v3/NORMAL_INPUTS.private.jsonl')}
    basis = {x['view_id']: x for x in rows(a / 'guidance48_v3/BEHAVIOR_BASIS.private.jsonl')}
    audit = rows(p / 'AUDIT191.private.jsonl')
    for v in vs:
        assert gd.normal_messages(v) == normal[v['view_id']]['R1_messages']
    aux = compile_aux(a, out, views, normal, basis, audit)
    candidates, dev, runtime, delta = design(out, gp, gd)
    dev_families = {v['source_family'] for v in dev}
    dev_owners = {v['owner_id'] for v in dev}
    assert not dev_families & {v['source_family'] for v in vs}
    assert not dev_owners & {v['owner_id'] for v in vs}
    structural = training.validate_fit_rows(aux, forbidden_families=dev_families, forbidden_owners=dev_owners)
    encode = training.native_encoder(native, 248046, 12000)
    tokenrows = []
    for r in aux:
        assert not any(h in m['content'] for h in reader.OFFLINE_HEADERS for m in r['messages'])
        e = encode(r['messages'], r['chosen'])
        tokenrows.append(dict(example_id=r['example_id'], mode=r['mode'], source_category=r['source_category'],
                              prompt_tokens=e.prompt_tokens, target_tokens=e.target_tokens,
                              sequence_tokens=len(e.input_ids), token_ids_sha256=digest(list(e.input_ids))))
    writejl(out / 'G1_NATIVE_TOKEN_ACCOUNT135.private.jsonl', tokenrows)
    # Explicit policy: all 48 get H0 and H2. H3 = 0 is within the user's optional allowance.
    requests = []
    for v in candidates:
        gd.validate_view(v)
        ms = {arm: gd.condition_messages(v, arm) for arm in ('H0', 'H2')}
        gd.assert_nested(v, ms)
        seg = gd.segments(v)
        assert native.count(seg['meta']) <= 8192
        assert native.count(seg['notes'] + seg['guidance']) <= 512
        for arm, msgs in ms.items():
            count = len(native.chat_ids(msgs))
            assert count <= 12000 and count + 384 <= 16384
            requests.append(dict(view_id=v['view_id'], group_id=v['group_id'], arm=arm, model=QWEN35.model_id,
                                 model_revision=QWEN35.revision, model_path=QWEN35.path, decode=QWEN35.decode(384),
                                 source_category=lineage(v), source_family=v['source_family'], scenario_family=v['scenario_family'],
                                 messages=msgs, messages_sha256=digest(msgs), input_tokens=count,
                                 max_new_tokens=384, attempts_for_this_arm=1, attempts_for_view=2,
                                 status='NOT_RUN', execution_authorized=False, no_retry_or_hidden_repair=True))
    assert len(requests) == 96
    writejl(out / 'CANDIDATE_REQUEST_DESIGN96.private.jsonl', requests)
    dev_tokens = []
    for r in runtime:
        for rep in ('R0', 'R1'):
            msgs = r[rep + '_messages']
            assert not any(h in m['content'] for h in reader.OFFLINE_HEADERS for m in msgs)
            count = len(native.chat_ids(msgs))
            assert count <= 12000 and count + 384 <= 16384
            dev_tokens.append(dict(view_id=r['view_id'], representation=rep, input_tokens=count,
                                   messages_sha256=digest(msgs), r0_equals_r1=r['R0_messages'] == r['R1_messages']))
    writejl(out / 'DEVELOPMENT_NATIVE_CHECK88.private.jsonl', dev_tokens)
    n = rows(out / 'PR72_CANDIDATE_RECHECK25.private.jsonl')
    revisions = rows(out / 'MINIMAL_REVISIONS8.private.jsonl')
    for r in n + revisions:
        assert r['human_positive'] == 'pending' and not r['train_admitted']
        assert textsha(r['chosen']['output']) == r['chosen']['output_sha256']
        assert digest(r['normal_messages']) == r['normal_messages_sha256']
        if r.get('kind') == 'minimal_revision':
            original = next(x for x in audit if x['view_id'] == r['view_id'] and x['output_sha256'] == r['original_output_sha256'])
            assert original['output'] == r['original_output']
            s = r['original_output']
            for edit in r['edits']:
                assert s.count(edit['old']) == 1 and s.index(edit['old']) == edit['start_in_intermediate']
                s = s.replace(edit['old'], edit['new'])
            assert s.rstrip() == r['chosen']['output']
    writejl(out / 'REVIEW_QUEUE33.private.jsonl', n + revisions)
    from mixed_review_page import render
    render(n + revisions, out / 'REVIEW_WITH_REVISIONS33.private.html')
    render(n, out / 'REVIEW_PRIORITY25.private.html')
    # This file contains qualified auxiliary data only. Natural/mixed readiness remains pending.
    writejl(out / 'G1.fit.private.jsonl', aux)
    writejl(out / 'G2_ACTUAL_PAIRS9_PENDING.private.jsonl', [r for r in n if r['actual_H0_negative']])
    sums = collections.defaultdict(lambda: collections.Counter())
    source_sums = collections.defaultdict(lambda: collections.Counter())
    for r in tokenrows:
        sums[r['mode']].update(rows=1, prompt_tokens=r['prompt_tokens'], target_tokens=r['target_tokens'])
        source_sums[r['source_category']].update(rows=1, prompt_tokens=r['prompt_tokens'], target_tokens=r['target_tokens'])
    pending_tokens = []
    for r in n + revisions:
        e = encode(r['normal_messages'], r['chosen']['output'])
        pending_tokens.append(dict(review_id=r['review_id'], view_id=r['view_id'], source_category=r['source_category'],
                                   kind=r.get('kind', 'original'), prompt_tokens=e.prompt_tokens, target_tokens=e.target_tokens,
                                   human_status='pending', admitted=False))
    writejl(out / 'PENDING_NATURAL_TOKEN_ACCOUNT33.private.jsonl', pending_tokens)
    summary = dict(date_jst='2026-12-04', scope='v2.1 limited mixed-supervision CPU preparation',
                   runtime_source_commit=B_EXEC, original_A_results_seal_sha256=RESULTS_SEAL,
                   original_outputs_preserved=191, original_scores_unchanged=True,
                   human_positive_decisions=0, human_negative_decisions=0, natural_targets_in_fit=0,
                   original_natural_candidates=25, original_complete_recovery_pairs=9,
                   new_AI_hold_concerns=3, minimal_revision_candidates=8, revisions_in_fit=0,
                   G1=dict(status='AUXILIARY_FIT_READY_NATURAL_PENDING_NOT_RUN', rows=len(aux),
                           source_category=dict(collections.Counter(x['source_category'] for x in aux)),
                           source_families=len({x['source_family'] for x in aux}), actual_negative_rows_in_fit=0,
                           tokens_by_mode={k: dict(v) for k, v in sums.items()},
                           tokens_by_source={k: dict(v) for k, v in source_sums.items()},
                           prompt_tokens=sum(x['prompt_tokens'] for x in tokenrows),
                           auxiliary_target_tokens=sum(x['target_tokens'] for x in tokenrows), natural_target_tokens=0,
                           max_sequence_tokens=max(x['sequence_tokens'] for x in tokenrows),
                           sequences_ge_2k=sum(x['prompt_tokens'] >= 2000 for x in tokenrows),
                           two_epoch_target_tokens=2 * sum(x['target_tokens'] for x in tokenrows),
                           numeric_training_config_unchanged=True,
                           auxiliary_fit_is_not_a_sufficient_mixed_learning_application=True),
                   G2=dict(status='NOT_RUN', pending_actual_pairs=9, eligible_negative_rows=0),
                   atom_audit=dict(original80_retained=80, original80_full_source_prompts=0,
                                   new80_full_source_prompts=80, restored_correct_source_atoms=23,
                                   explicit_label_disputes_held=13, label_changes=0,
                                   remaining_old_held_pool_not_automatically_admitted=True),
                   direct_state_behavior=dict(rows=32, source_category=dict(collections.Counter(x['source_category'] for x in rows(out / 'SOURCE_STATE_BEHAVIOR32.private.jsonl')))),
                   candidate_design=dict(views=48, MemCalib=16, implicit_views=24, implicit_groups=12, ESConv=8,
                                         logical_calls_cap=96, H0=48, H2=48, H1=0, H3=0, max_new_tokens=384,
                                         input_tokens_total=sum(x['input_tokens'] for x in requests),
                                         maximum_generated_tokens=96 * 384, actual_calls=0, outputs=0),
                   development=dict(views=44, MemCalib=12, implicit_views=24, implicit_groups=12, ESConv=8,
                                    complex_groups=24, competing_MemCalib_groups=12,
                                    runtime_reference_separate=True, source_and_scenario_disjoint=True,
                                    r0_equals_r1=sum(r['R0_messages'] == r['R1_messages'] for r in runtime),
                                    status='FROZEN_NOT_RUN', formal_evaluation=False),
                   actual_gpu_seconds=0, actual_model_calls=0, downloads=0, formal_test_opened=False,
                   B_joint_application_required=True, structural_validation=structural)
    write(out / 'SUMMARY.json', summary)
    codefiles = [Path(__file__), *[Path(__file__).with_name(n) for n in
                 ['mixed_review_page.py', 'mixed_review_page.html', 'mixed_admit_human.py', 'mixed_supervision_validate.py']]]
    runtimefiles = [Path(args.runtime_root) / 'project/src/metacom_pm/need_aware' / name for name in runtime_names]
    write(out / 'CPU_CODE_IDENTITIES.json', {str(p): sha(p) for p in codefiles + runtimefiles})
    write(out / 'INPUT_IDENTITIES.json', {str(p): sha(p) for p in [RESERVATIONS,
          a / 'guidance48_v3/GUIDANCE_VIEWS.private.jsonl', a / 'guidance48_v3/BEHAVIOR_BASIS.private.jsonl',
          a / 'b_materialized_v3/NORMAL_INPUTS.private.jsonl', p / 'RESULTS_SEAL.json']})
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('inputs', 'out', 'runtime-root'):
        parser.add_argument('--' + name, required=True)
    run(parser.parse_args())
