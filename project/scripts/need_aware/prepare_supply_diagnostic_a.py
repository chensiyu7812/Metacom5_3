#!/usr/bin/env python3
"""Freeze A's fixed-prehistory materials; NOT an executor or execution manifest.

CPU tokenizer/BGE only. Reuse the actual six v2 replies, never produce a state,
control decision or reply. B alone binds these requests into an execution package.
"""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import time

from metacom_pm.need_aware.agent import companion as C, system_material as SM
from metacom_pm.need_aware.agent.retrieval import BGEEncoder
from metacom_pm.need_aware.agent.system_run import request_identity
from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.evaluation.system_v2 import validate_rating, DIMENSIONS
from metacom_pm.need_aware.memory import reader as R
from metacom_pm.need_aware.runtime import models as M, requests as Q

BASE = Path('/opt/tokkio-data0/naa/20261129')
PILOT = BASE / 'agent_b/writer_pilot'
EXPORT = PILOT / 'runs/writer-pilot-1/export'
MD = PILOT / 'package_v2/manifest'
SELECTION = Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1')
REVIEW = Path('/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1') / (
    'seal-75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f')
BGE = Path('/opt/tokkio-data0/tokkio_models/huggingface/hub/models--BAAI--bge-small-en-v1.5/snapshots/'
           '5c38ec7c405ec4b44b94cc5a9bb96e735b38267a')
ROOT = Path(__file__).resolve().parents[3]
EXEC = Path('/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-writer-pilot2')
ARMS = ('context_only', 'actual_state_only', 'fixed_B1')
DIRECT = 'direct_source_reference'


def read(p):
    return json.loads(Path(p).read_text())


def jl(p):
    return [json.loads(s) for s in Path(p).read_text().splitlines() if s]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def dump(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def lines(p, rows):
    Path(p).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))


def ref(p):
    return dict(path=str(p), sha256=sha_file(p))


def policy():
    return dict(protocol='naa-fixed-prehistory-supply-evaluation-v1',
        original_policy=ref(SELECTION / 'evaluation/POLICY.json'),
        original_contracts=ref(SELECTION / 'evaluation/replies6.contracts.private.jsonl'),
        original_reviews=ref(REVIEW / 'REPLY_REVIEWS.json'),
        scorer=ref(ROOT / 'project/src/metacom_pm/need_aware/evaluation/system_v2.py'),
        reply_dimensions=list(DIMENSIONS), required_items=['requirements:goal', 'prohibitions:unsupported'],
        planned=dict(main_positions=18, main_new_generator_calls=12, reused_replies=6,
                     diagnostic_reference_positions=1, total_new_generator_calls=13,
                     writer_calls=0, controller_calls=0, reply_chains=2),
        comparisons=[['context_only', 'actual_state_only'], ['actual_state_only', 'fixed_B1'],
                     ['context_only', 'fixed_B1']],
        direct_reference='T26 final only; one human-designated whole legal user source. Separate diagnostic, '
                         'excluded from the 18-position main denominator; not a deployable method or oracle score.',
        scoring='Unchanged validate_rating and six contracts. Any substantiated fail remains fail, even for '
                'ordinary facts/reasoning outside the proposed state mechanism. Unknown never becomes pass.',
        reuse='Actual State Only uses original replies AND unchanged original semantic ratings. Supplementary '
              'counterfactual attribution is separate and cannot change those ratings.',
        context='All positions retain the actual v2 preceding dialogue, not new counterfactual outputs. Same '
                'current query, recent messages, system template, model/decode and actual RS at each position.',
        retrieval='Existing companion.B1_SPEC dense/all @8192. Existing recent-window exclusion and pack/render. '
                  'No state/gap block; query is current request only. Earlier assistant text is not user fact.',
        observations=['core_task_completion', 'constraint_adherence', 'historical_information_needed',
                      'necessary_information_acquired', 'holder_beneficiary_match', 'irrelevant_personalization',
                      'current_past_applicability', 'ordinary_fact_or_reasoning_error'],
        attribution='Record legal source, actual delivered span and actual reply for every resolved attribution. '
                    'Resource necessity requires same-position counterfactual and sufficiency review; '
                    'categories, source presence or a changed answer alone are not causal proof.',
        statistics='Descriptive counts by six positions/two chains and each original contract dimension; '
                   'planned, completed, reviewed and resolved denominators separate. Report all paired statuses, '
                   'repairs/regressions and unknown bounds. No population CI, significance, equivalence or '
                   'independent generalization from this deliberately selected small diagnostic.',
        missing='Keep failed, timeout, not_executed and completed-but-unreviewed separate. Technical failure '
                'included in planned-success sensitivity, never mislabeled semantic error. No quality retry.',
        length='Keep original max_new_tokens=384. Record finish reason and actual semantic truncation impact '
               'separately; no blanket penalty or output repair.',
        costs='Report each new Generator input/output, first-visible proxy, generation/terminal time, CPU B1 '
              'load/encoding/packing and GPU load/teardown/wall/retries. Original six retain measured historical '
              'costs plus zero NEW inference, not zero deployment cost. Original state production/controller '
              'costs are sunk references, not charged to new local Generator-only contrasts. Cross-run timing '
              'and cached/offline retrieval are labeled; no full-Agent efficiency claim.',
        limitations=['Exposed-development fixed-prehistory local diagnostic, not a rolling independent Agent.',
                     'Actual state arm reused across runs; same weights/decode do not prove runtime identity.',
                     'Two reply chains, no withdrawal reply chain or representative population sample.',
                     'All three arms retain the common v2 prompt and actual per-position RS. No RS effect test.',
                     'AI-assisted review is not independent human review; retain reviewer identity and unknown.'],
        decision='Determine whether actual state helps, harms or omits usable raw information. No requirement '
                 'that state win and no automatic new architecture, full run, training or formal evaluation.',
        authorization=dict(gpu=False, training=False, paid_api=False, formal_answers=False,
                           sole_execution_manifest_owner='B'))


def fixed_context(unit, cell, earlier):
    """All causal predecessors come from the sealed v2 chain, even for new arms."""
    require(len(earlier) == cell['turn'], 'missing or future predecessor')
    require([x['turn'] for x in earlier] == list(range(cell['turn'])), 'predecessor order')
    require(all(x['unit_id'] == unit.unit_id for x in earlier), 'foreign chain')
    recent = []
    for x in earlier:
        recent.extend([dict(role='user', content=unit.turns[x['turn']]),
                       dict(role='assistant', content=x['reply'])])
    recent = recent[-unit.recent_turns:] if unit.recent_turns else []
    require(cell['reply_messages'][1:-1] == recent, 'original recent dialogue changed')
    return recent


def check_messages(original, actual, context, fixed, *, query, skill):
    require(actual == original, 'original state request must replay byte-equivalent messages')
    for messages in (context, fixed):
        require(messages[:-1] == original[:-1], 'system/recent context changed')
        require(messages[-1]['content'].endswith('Current request from the user:\n' + query), 'query changed')
        require(C.STATE_HEADER_V2 not in messages[-1]['content'], 'state block retained')
    parts = [C.SKILL_HEADER + '\n' + skill['reading_text']] if skill else []
    parts.append('Current request from the user:\n' + query)
    common = dict(role='user', content='\n\n'.join(parts))
    require(context[-1] == common, 'Context Only must contain exactly actual RS plus original current query')
    require(fixed[-1]['content'].endswith(common['content']), 'Fixed B1 altered RS/query')


def history_prefix(history):
    # A mutable History keeps advancing. Export a snapshot, never the live list.
    return [dict(t) for t in history.turns]


def prepare(out, public):
    os.umask(0o077)
    require(not out.exists() and not public.exists(), 'new material directories required; never overwrite')
    seal = read(EXPORT / 'EXPORT_SUMMARY.json')
    require(sha_file(EXPORT / 'EXPORT_SUMMARY.json') ==
            '75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f', 'wrong original seal')
    require(seal['result_kind'] == 'model' and seal['final'], 'real final output required')
    for item in seal['files'].values():
        require(sha_file(EXPORT / item['path']) == item['sha256'], 'sealed source differs')
    man = read(MD / 'MANIFEST.json')
    require(sha_file(MD / 'MANIFEST.json') == seal['manifest_sha256'], 'original manifest identity')
    code_files = ['agent/companion.py', 'agent/retrieval.py', 'agent/system_material.py',
                  'memory/reader.py', 'memory/writer.py', 'runtime/models.py', 'runtime/requests.py',
                  'evaluation/system_v2.py']
    for f in code_files:
        rel = 'project/src/metacom_pm/need_aware/' + f
        require(sha_file(ROOT / rel) == sha_file(EXEC / rel), 'frozen implementation changed: ' + f)
    binding = man['bindings']['Qwen35']
    spec = M.ModelSpec(**{k: v for k, v in binding.items() if k in M.ModelSpec.__dataclass_fields__})
    native = M.NativeTokenizer(spec)
    require(spec.g_id == binding['g_id'], 'original model identity')
    require(sha_file(Path(man['bundle']['path']) / 'BUNDLE.json') == man['bundle']['sha256'] ==
            seal['bundle_sha256'], 'original legal bundle identity')
    bundle = SM.Bundle(man['bundle']['path'])
    units = {u.unit_id: u for u in (SM.Unit(**r) for r in jl(MD / 'plan.jsonl')) if u.policy == 'state_group'}
    cells = jl(EXPORT / 'cells.private.jsonl')
    require(len(cells) == 6 and set(c['unit_id'] for c in cells) == set(units), 'six original positions')
    contracts = {(r['original_task_id'], r['turn']): r for r in jl(SELECTION / 'evaluation/replies6.contracts.private.jsonl')}
    ratings = {r['cell_id']: r for r in read(REVIEW / 'REPLY_REVIEWS.json')['rows']}
    skills = C.SupportSkills(bundle.skills())
    t0 = time.perf_counter_ns()
    enc = BGEEncoder(BGE, threads=4)
    encoder_load_ns = time.perf_counter_ns() - t0
    prepared, original, contexts, summaries, source_files = [], [], [], [], []
    out.mkdir(parents=True); public.mkdir(parents=True)
    (out / 'runtime').mkdir(); (out / 'evaluation').mkdir()
    for uid, unit in units.items():
        base = bundle.store(unit.store_ref)
        require(all(u.speaker in ('user', 'assistant') and u.order < base.cutoff and
                    text_hash(u.original_text) == u.original_text_sha256 for u in base.units),
                'only hash-bound lawful user/assistant history before cutoff')
        h = C.History(unit.owner, base=base, live_id=lambda i, uid=uid:
                      f'{uid}:u{i//2}' if i % 2 == 0 else f'{uid}:state_adaptive:a{i//2}')
        memory = C.Memory(native.count, C.B1_BUDGET, vectors=bundle.vectors(unit.store_ref),
                          encoder=enc, query_vectors=bundle.query_vectors(), spec=C.B1_SPEC)
        basefile = 'base_' + unit.notes['pilot_chain'] + '.private.json'
        dump(out / 'runtime' / basefile, base.to_dict())
        source_files.append(ref(out / 'runtime' / basefile))
        earlier = []
        for cell in sorted((c for c in cells if c['unit_id'] == uid), key=lambda c: c['turn']):
            turn, query = cell['turn'], unit.turns[cell['turn']]
            require(cell['status'] == 'completed' and not cell['history_read'], 'reuse requires no raw history')
            require(cell['generator_template'] == 'v2', 'original common template')
            recent = fixed_context(unit, cell, earlier)
            require(recent == h.recent(unit.recent_turns), 'actual chain reconstruction')
            skill = skills.records[cell['skill_id']] if cell['skill_id'] else None
            require(skill is None or skill['skill_id'] in unit.available_skill_ids, 'RS provenance')
            actual = C.compose(query, None, skill, situation=h.situation, recent=recent,
                               state_text=cell['state_text'], template='v2')
            decode = cell['calls']['reply']['decode']
            require(decode == spec.decode(384), 'original reply decode')
            ids = native.chat_ids(actual)
            mi = Q.physical_identity(spec.g_id, actual, ids, decode)
            require(mi == cell['calls']['reply']['model_input_sha256'], 'original native input identity')
            require(request_identity(cell['calls']['reply']['logical_id'], mi) ==
                    cell['calls']['reply']['request_sha256'], 'original logical request identity')
            visible = max(len(h.turns) - unit.recent_turns, 0)
            store = h.store(visible)
            packed, stats = memory.read(store, query)
            context = C.compose(query, None, skill, situation=h.situation, recent=recent, template='v2')
            fixed = C.compose(query, packed, skill, situation=h.situation, recent=recent, template='v2')
            check_messages(cell['reply_messages'], actual, context, fixed, query=query, skill=skill)
            contract = contracts[(uid, turn)]
            rating = ratings[cell['cell_id']]
            require(validate_rating(rating, cell['reply'], ['requirements:goal', 'prohibitions:unsupported']) ==
                    rating['semantic_success'], 'old rating remains bound and unchanged')
            require(rating['contract_sha256'] == contract['original_contract_sha256'], 'contract unchanged')
            pid = contract['position_id']
            ctx = dict(position_id=pid, original_cell_id=cell['cell_id'], original_unit_id=uid,
                       turn=turn, owner=unit.owner, history_family=unit.notes['history_family'],
                       current_request=query, recent=recent, recent_sha256=digest(recent),
                       actual_preceding_turns=history_prefix(h), current_message_order=h.offset + len(h.turns),
                       memory_cutoff_exclusive=store.cutoff, base_file=basefile,
                       base_store_id=base.store_id, base_cutoff=base.cutoff,
                       actual_skill=skill, skill_id=cell['skill_id'], skill_block_sha256=(text_hash(
                           C.SKILL_HEADER + '\n' + skill['reading_text']) if skill else None),
                       b1=dict(spec=asdict(memory.spec), spec_id=memory.spec.identity, budget=memory.budget,
                               eligible_ids=[u.unit_id for u in store.units],
                               priority_ids=packed.priority_ids, skipped=packed.skipped_over_budget,
                               delivered=[asdict(u) for u in packed.units], tokens=packed.tokens, stats=stats))
            contexts.append(ctx)
            arms = [('context_only', context, []), ('fixed_B1', fixed, list(packed.units))]
            if uid == 'state-regression:p4-subject' and turn == 2:
                source = [u for u in h.live_units() if u.unit_id == uid + ':u0']
                require(len(source) == 1 and source[0].speaker == 'user' and source[0].order < store.cutoff,
                        'direct diagnostic requires the actual earlier refusal source')
                dp = R.pack(source, native.count, C.B1_BUDGET)
                arms.append((DIRECT, C.compose(query, dp, skill, situation=h.situation,
                                              recent=recent, template='v2'), source))
            original.append(dict(position_id=pid, arm='actual_state_only', original=cell,
                                 contract=contract, rating=rating, reuse_only=True,
                                 messages_sha256=digest(actual), model_input_sha256=mi))
            for arm, messages, delivered in arms:
                inp = native.chat_ids(messages)
                require(len(inp) <= 12000 and len(inp) + 384 <= 16384, 'no trimming or cap change')
                req = dict(material_position_id=pid + '|' + arm, position_id=pid, arm=arm,
                           diagnostic_only=arm == DIRECT, original_cell_id=cell['cell_id'],
                           messages=messages, messages_sha256=digest(messages), input_ids=inp,
                           input_tokens=len(inp), decode=decode, g_id=spec.g_id,
                           model_input_sha256=Q.physical_identity(spec.g_id, messages, inp, decode),
                           source_records=[asdict(u) for u in delivered],
                           state_block=False, skill_id=cell['skill_id'], recent_sha256=digest(recent))
                prepared.append(req)
            summaries.append(dict(position_id=pid, original_cell_id=cell['cell_id'], turn=turn,
                                  original_reply_sha256=text_hash(cell['reply']),
                                  original_request_sha256=cell['calls']['reply']['request_sha256'],
                                  original_native_input_sha256=mi, original_input_tokens=len(ids),
                                  original_rating=rating['semantic_success'],
                                  original_contract_sha256=contract['original_contract_sha256'],
                                  recent_messages=len(recent), rs_supplied=bool(skill),
                                  legal_base_records=len(base.units), b1_eligible=len(store.units),
                                  b1_delivered=len(packed.units), b1_tokens=packed.tokens,
                                  b1_read_ns=stats['read_ns'],
                                  source_u0_available=(uid + ':u0' in [u.unit_id for u in store.units]),
                                  source_u0_delivered=(uid + ':u0' in [u.unit_id for u in packed.units]),
                                  new_inputs={r['arm']:r['input_tokens'] for r in prepared if r['position_id']==pid}))
            # Append ONLY sealed original dialogue. Never a new or expected reply.
            h.add('user', query)
            h.add('assistant', cell['reply'])
            earlier.append(cell)
    require(Counter(r['arm'] for r in prepared) == {'context_only': 6, 'fixed_B1': 6, DIRECT: 1}, '13 new inputs')
    lines(out / 'runtime/requests13.private.jsonl', prepared)
    lines(out / 'runtime/contexts6.private.jsonl', contexts)
    dump(out / 'runtime/MODEL_BINDING.json', binding)
    lines(out / 'evaluation/reused6.private.jsonl', original)
    shutil.copyfile(SELECTION / 'evaluation/replies6.contracts.private.jsonl', out / 'evaluation/contracts6.private.jsonl')
    pol = policy(); dump(out / 'evaluation/POLICY.json', pol)
    provenance = dict(original_run=seal['run_id'], execution_head=seal['execution_code_sha'],
                      sources=[ref(p) for p in (EXPORT / 'EXPORT_SUMMARY.json', MD / 'MANIFEST.json',
                          MD / 'plan.jsonl', EXPORT / 'cells.private.jsonl', REVIEW / 'REPLY_REVIEWS.json',
                          SELECTION / 'evaluation/POLICY.json', SELECTION / 'evaluation/replies6.contracts.private.jsonl')],
                      original_bundle=man['bundle'], model_binding_sha256=digest(binding),
                      original_runtime=man['runtime'], code_files={f:sha_file(ROOT / 'project/src/metacom_pm/need_aware' / f)
                                                                for f in code_files})
    dump(out / 'PROVENANCE.json', provenance)
    summary = dict(protocol='naa-fixed-prehistory-supply-material-v1', counts=pol['planned'],
                   original_state_ratings=dict(Counter(r['rating']['semantic_success'] for r in original)),
                   positions=summaries, bge_encoder_load_ns=encoder_load_ns, bge_truncated_texts=enc.truncated,
                   model_id=spec.model_id, g_id=spec.g_id, generator_template='v2', decode=spec.decode(384),
                   native_input_identity_replayed=6, raw_state_removed_from_all_new_inputs=True,
                   actual_rs_reused_without_selection=True, new_outputs_generated=0,
                   original_assets_unchanged=True, new_execution_manifest_created=False,
                   sole_execution_package_owner='B', authorized_gpu=False)
    dump(out / 'SUMMARY.json', summary)
    freeze = dict(protocol='naa-a-supply-material-freeze-v1', runtime_files={str(p.relative_to(out)):sha_file(p)
                   for p in sorted((out/'runtime').rglob('*')) if p.is_file()},
                  evaluation_files={str(p.relative_to(out)):sha_file(p)
                   for p in sorted((out/'evaluation').rglob('*')) if p.is_file()},
                  provenance_sha256=sha_file(out/'PROVENANCE.json'), summary_sha256=sha_file(out/'SUMMARY.json'))
    dump(out / 'FREEZE.json', freeze)
    for name in ('FREEZE.json', 'PROVENANCE.json', 'SUMMARY.json'):
        shutil.copyfile(out / name, public / name)
    shutil.copyfile(out / 'evaluation/POLICY.json', public / 'POLICY.json')
    for p in out.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    print(json.dumps(dict(material=str(out), freeze_sha256=sha_file(out/'FREEZE.json'),
                          counts=summary['counts'], input_tokens=[r['input_tokens'] for r in prepared])))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--public', type=Path, required=True)
    args = ap.parse_args()
    prepare(args.out, args.public)
