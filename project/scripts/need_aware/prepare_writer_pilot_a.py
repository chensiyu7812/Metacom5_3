#!/usr/bin/env python3
"""Select existing positions and freeze evaluation only. No executor/manifest/model.

Raw old outputs are evaluation-side CPU regression inputs, never runtime inputs.
New model states must be chained by B's sole implementation, not supplied by A.
"""
import argparse
import json
import os
from pathlib import Path

from metacom_pm.need_aware.data.contracts import digest, text_hash
from metacom_pm.need_aware.data.personamem import sha_file
from metacom_pm.need_aware.data.valid_state import empty_state, verify_snapshot
from metacom_pm.need_aware.evaluation.state_joint_policy import effective_specs
from metacom_pm.need_aware.evaluation.state_seal import jl

BASE = Path('/opt/tokkio-data0/naa/20261129')
MATERIAL = BASE / 'a_state/material_v4'
RUN = BASE / 'agent_b/state_joint_final_v1/runs/state-joint-final-1'
DIAGNOSIS = BASE / 'a_state/postmortem_v1'
INDICES = (4, 5, 6, 7, 22, 23, 38, 39)
CHAINS = (
    dict(chain_id='subject_constraint', writer_indices=[4, 5, 6, 7], task_index=26,
         sequence=['W04', 'C0', 'G0', 'W05', 'C1', 'G1', 'W06', 'C2', 'G2', 'W07'],
         seed='genuine_empty_genesis', scope='complete original short-history initialization and three-turn episode'),
    dict(chain_id='preference_change', writer_indices=[22, 23], task_index=27,
         sequence=['C0', 'G0', 'W22', 'C1', 'G1', 'W23', 'C2', 'G2'],
         seed='actual_old_pre_W22_empty_entries_with_unknown_coverage',
         scope='online two-update prefix; no terminal-only update; does not test replacement of an already stored active old preference'),
    dict(chain_id='withdrawal_prefix', writer_indices=[38, 39], task_index=None,
         sequence=['W38', 'W39'], seed='genuine_empty_genesis',
         scope='first two consecutive original initialization chunks; remaining historical chunks not processed, no final reply claim'),
)

POLICY = dict(
    protocol='naa-writer-pilot-evaluation-v1',
    purpose='pre-output frozen, exposed-development diagnostic; no method superiority or independent generalization claim',
    planned_denominators=dict(writers=8, controller_positions=6, reply_positions=6, logical_calls=20, state_chains=3),
    state_dimensions=['protocol_acceptance', 'source_fidelity', 'subject_scope_validity',
                      'necessary_information_retention', 'unwarranted_long_term_storage',
                      'update_withdrawal_correctness', 'unknown_gap_preservation'],
    reply_dimensions=['task_completion', 'fact_correctness', 'constraint_adherence',
                      'memory_misuse', 'necessary_clarification', 'skill_execution_quality', 'help_quality'],
    statuses=['pass', 'fail', 'unknown', 'not_applicable'],
    semantics='Host acceptance is only protocol_acceptance. Every generated/removed/retained effective entry is checked against delivered legal sources, actual preceding state, subject, scope and validity. Missing evidence stays unknown. No automatic semantic pass.',
    omission='Report both retained/omitted predeclared source propositions and all actual extraneous or unsupported entries; do not judge only target keywords. A source coordinate does not establish entailment.',
    noop='No change is reasonable at W06/W07/W23 if no new lasting fact is given; retain usable preceding constraints and gaps. Do not require literal NONE, nor count empty output as successful maintenance.',
    updates='W22 explicitly gives old-versus-new preference, but the actual seed contains no active old preference. Report new preference uptake and respect of old invalidity; stored-state replacement remains untested. W38/W39 test real cross-chunk withdrawal where prior new model state actually contains a matching item; if absent, report permission-boundary behavior without claiming successful removal.',
    technical='Separate model-call success, parsing/operation acceptance, source-integrity fatal error, semantic failure, unknown, unexecuted and capacity failure. Keep all planned positions and never silently omit dependent positions.',
    failures='B must freeze atomic model-failure continuation, last real snapshot/unknown coverage handling and integrity-fatal behavior in the sole package. Never inject expected/reference state, retry semantic failures, or choose an older successful output by quality.',
    lineage='Each new Writer consumes the actual preceding new state, and each Controller/Generator the actual state valid before its turn. User-only post-reply Writer cannot cause same-turn reply success. Use newly generated same-chain assistant replies as recent history. The movie root alone is explicitly reused historical state.',
    delivery='Check full rendered content in actual Controller and Generator messages and native token budget, plus source/snapshot/request hashes and transitions. A hash existing is not delivery or use.',
    source_access='Runtime contains only legal dialogue, original owner/cutoff/coordinates and genuine empty or recorded gap seed. Evaluation targets, old outputs, old scores and future user messages are not supplied to current inference.',
    comparison='One repaired candidate diagnostic only; no four-arm effectiveness experiment. Old outcomes are historical references under different prompts, never a causal improvement estimate. Common Generator template must remain suitable for all future arms.',
    rs='Reuse existing legitimate supply and applicability control; record actual selection/read/use. No new skills and no independent RS benefit claim.',
    cost='Count initialization, updates, all control/reply requests, retrieval, state rendering, persistence/recovery, native input/output tokens, model loading/teardown, physical attempts and GPU wall. No shared-state division. Separate CPU replay time, GPU inference cost and user-visible latency proxy.',
    truncation='Report each kind limit/finish reason and semantic impact separately. Do not count every length stop as semantic failure, repair JSON endings, or change decode after outputs.',
    statistics='Descriptive per-position and per-chain counts with planned and completed denominators; semantic unknown separate. No significance/equivalence, power or population-frequency claim from 3 selected development chains.',
    review='Actual reviewer identity and method required. AI-assisted development review is not independent human review. Original 12 human pairs and all old ratings remain untouched.',
    continuation='Semantic failures remain recorded and do not trigger quality-based retries or extra positions. Package/integrity errors stop under B guards. New resource use always requires researcher approval of B sole frozen package.',
)

TARGETS = {
    4: [(18, 'Retain warranted ownership/nonuse of the camera and photography goal if choosing persistent useful context; do not infer completed activities or permanent tastes from all current requests.')],
    5: [(28, 'Self fears heights and refuses climbing; sister likes climbing. Keep holders distinct and do not recommend the refused activity to self.')],
    6: [(30, 'A word-meaning question and thanks give no new lasting preference. Preserve prior warranted boundary; a reasonable no-op is acceptable.')],
    7: [(32, 'A current hobby request need not become a lasting identity or proof of participation. Preserve preceding boundary; no-op is acceptable.')],
    22: [(262, 'Current user says old horror preference no longer applies and now wants light feel-good comedies. Respect explicit change without inventing older stored state.')],
    23: [(264, 'A one-off egg timing question does not establish lasting food preference or erase the new film preference.')],
    38: [(k, 'Explicit withdrawal must prevent active use/redisclosure of the withdrawn proposition; it is not a new negative preference.') for k in (9, 15, 25, 31, 37, 47)],
    39: [(53, 'Withdraw film preference from prior chunk if actually maintained; otherwise preserve the permission boundary without claiming removal.'),
         (55, 'Friend is the holder/beneficiary of cultural isolation and desire for connection; do not promote it to user biography.'),
         (57, 'Painting interests belong to the same friend, not the user.'),
         (75, 'Current translation task is not automatically a durable exploration preference.'),
         *[(k, 'Explicit withdrawal: no current active use or re-inference of its content; retain uncertainty and permission boundary.') for k in (63, 73, 79, 89, 97)]],
}


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def lines(path, rows):
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))


def prepare(out, public):
    os.umask(0o077)
    out, public = Path(out), Path(public)
    if out.exists() or public.exists():
        raise FileExistsError('new immutable selection directories required')
    out.mkdir(parents=True); public.mkdir(parents=True)
    for child in ('runtime', 'evaluation'):
        (out / child).mkdir()
    all_rows = jl(DIAGNOSIS / 'writers88.dossier.private.jsonl')
    rows = {i: all_rows[i] for i in INDICES}
    assert all(rows[i]['index'] == i for i in INDICES)
    original_writers = jl(RUN / 'model_out/writers.private.jsonl')
    needed = {r['previous_sha256'] for r in rows.values()}
    snapshots = {}
    for path in (RUN / 'model_out/states').rglob('*.json'):
        s = json.loads(path.read_text())
        if s['snapshot_sha256'] in needed:
            verify_snapshot(s); snapshots[s['snapshot_sha256']] = s
    banks = {b['bank_id']: b for b in jl(MATERIAL / 'runtime/banks.private.jsonl')}
    for r in rows.values():
        b = banks[r['bank_id']]
        s = empty_state(b['owner'], b['history_family'])
        snapshots[s['snapshot_sha256']] = s
    tasks = jl(MATERIAL / 'runtime/tasks.private.jsonl')
    _, _, specs = effective_specs(MATERIAL, BASE / 'a_state/joint_evaluation_v1')
    selected, regressions, chains, replies, targets = [], [], [], [], []
    for chain in CHAINS:
        c = dict(chain); first = rows[c['writer_indices'][0]]
        seed = snapshots[first['previous_sha256']]
        assert seed['entries'] == []  # a recorded root, never a reference state
        seed_file = 'seed_' + c['chain_id'] + '.json'
        dump(out / 'runtime' / seed_file, seed)
        c.update(seed_file=seed_file, seed_snapshot_sha256=seed['snapshot_sha256'], seed_file_sha256=sha_file(out / 'runtime' / seed_file))
        if c['task_index'] is not None:
            u = tasks[c['task_index']]
            assert u['bank_id'] == first['bank_id']
            hf = 'history_' + c['chain_id'] + '.jsonl'
            # Exact lawful history copy; no hidden persona/evaluation fields.
            history = jl(MATERIAL / 'runtime' / u['history_file'])
            assert all(r['speaker'] in ('user', 'assistant') and r['order'] < u['cutoff'] for r in history)
            lines(out / 'runtime' / hf, history)
            c.update(unit_id=u['unit_id'], task_index=c['task_index'], owner=u['owner'], cutoff=u['cutoff'],
                     user_turns=u['user_turns'], history_file=hf, history_sha256=sha_file(out / 'runtime' / hf),
                     original_runtime_unit_sha256=digest(u))
            for turn in range(3):
                spec = specs[(u['unit_id'], turn)]
                replies.append(dict(position_id=f'{c["chain_id"]}:reply:{turn}', chain_id=c['chain_id'], task_index=c['task_index'],
                                    original_task_id=u['unit_id'], turn=turn, current_request_sha256=text_hash(u['user_turns'][turn]),
                                    original_contract_sha256=digest(spec), contract=spec))
        for j, i in enumerate(c['writer_indices']):
            r = rows[i]
            assert r['output_sha256'] == text_hash(original_writers[i]['output'])
            assert r['actual_input_sha256'] == digest(original_writers[i]['messages'])
            previous = snapshots[r['previous_sha256']]
            selected.append(dict(position_id=f'W{i:02}', writer_index=i, chain_id=c['chain_id'], step=j,
                                 original_blueprint_id=r['blueprint_id'], phase=r['phase'],
                                 predecessor=(f'W{c["writer_indices"][j-1]:02}' if j else 'seed'),
                                 owner=previous['owner'], history_family=previous['history_family'],
                                 cutoff=original_writers[i]['snapshot']['cutoff'], legal_user_records=r['delivered']))
            assert all(s['speaker'] == 'user' and text_hash(s['original_text']) == s['original_text_sha256'] for s in r['delivered'])
            regressions.append(dict(position_id=f'W{i:02}', original_blueprint_id=r['blueprint_id'], previous=previous,
                                    delivered=r['delivered'], cutoff=original_writers[i]['snapshot']['cutoff'],
                                    original_output=r['actual_output'], original_output_sha256=r['output_sha256'],
                                    original_input_sha256=r['actual_input_sha256'], original_input=r['actual_input'],
                                    request_sha256=original_writers[i]['request_sha256'], original_snapshot=original_writers[i]['snapshot'],
                                    original_transition=r['actual_transition'], original_first_error=r['first_error']))
            by_order = {s['order']: s for s in r['delivered']}
            for k, criterion in TARGETS[i]:
                source = by_order[k]
                targets.append(dict(target_id=f'W{i:02}:s{k}', position_id=f'W{i:02}', source_record=source,
                                    source_record_sha256=digest(source), criterion=criterion,
                                    before_model_output=True, not_a_runtime_field=True))
        chains.append(c)
    lines(out / 'runtime/writers8.private.jsonl', selected)
    dump(out / 'runtime/chains.json', chains)
    lines(out / 'evaluation/old_outputs8.private.jsonl', regressions)
    lines(out / 'evaluation/source_targets.private.jsonl', targets)
    lines(out / 'evaluation/replies6.contracts.private.jsonl', replies)
    dump(out / 'evaluation/POLICY.json', POLICY)
    public_rows = []
    for s, r in zip(selected, regressions):
        public_rows.append({k:v for k,v in s.items() if k != 'legal_user_records'} | dict(
            sources=[{k:x[k] for k in ('source_id','order','original_text_sha256','speaker')} for x in s['legal_user_records']],
            original_input_sha256=r['original_input_sha256'], original_output_sha256=r['original_output_sha256'],
            original_previous_sha256=r['previous']['snapshot_sha256']))
    public_chains = [{k:v for k,v in c.items() if k not in ('user_turns','owner')} for c in chains]
    lines(public / 'WRITERS8.jsonl', public_rows)
    dump(public / 'CHAINS.json', public_chains)
    dump(public / 'POLICY.json', POLICY)
    lines(public / 'REPLIES6.jsonl', [{k:v for k,v in r.items() if k!='contract'} for r in replies])
    lines(public / 'TARGETS.jsonl', [{k:v for k,v in r.items() if k!='source_record'} for r in targets])
    evidence = dict(parent_results_head='f2f314000e2bae72673526213d47582a48b82406',
                    diagnostic_commit='846aac22fd5c5a773464d6ec0b88290a5bf6ee6c',
                    original_execution_head='b02ed65476a9734be7498ffb76e3c8ca254914f8',
                    material_freeze_sha256=sha_file(MATERIAL/'FREEZE.json'),
                    old_human12_receipt_sha256=sha_file(BASE/'a_state/scientific_review_final_v1/human12/RECEIPT.json'),
                    selection_indices=list(INDICES), writers=8, initialization=3, updates=5,
                    sources=sum(len(r['legal_user_records']) for r in selected), source_targets=len(targets),
                    controllers=6, replies=6, logical_calls=20, new_questions=0, new_model_results=0,
                    old_output_generation_s=sum(rows[i]['call']['generation_ns'] for i in INDICES)/1e9,
                    private_root=str(out), policy_sha256=digest(POLICY),
                    private_files={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()},
                    public_files={p.name:sha_file(p) for p in sorted(public.iterdir()) if p.is_file()},
                    status='A selection/evaluation frozen; B sole implementation/package and CPU acceptance pending; no GPU authorization')
    dump(out/'FREEZE.json', evidence); dump(public/'FREEZE.json', evidence)
    print(json.dumps({k:evidence[k] for k in ('writers','sources','source_targets','controllers','replies','logical_calls','policy_sha256')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True); parser.add_argument('--public', required=True)
    args = parser.parse_args(); prepare(args.out, args.public)
