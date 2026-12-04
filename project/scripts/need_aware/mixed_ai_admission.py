#!/usr/bin/env python3
"""CPU evidence/AI-admission interface. Never creates a human review or calls a model.

The review notes are actual separately authored AI judgements. This module binds
them to sealed evidence; a successful integrity check is not a semantic review.
"""
import argparse
import collections
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from mixed_supervision_prepare import digest, rows, sha, textsha, write, writejl

CHECKS = ('source', 'behavior', 'facts', 'completeness')


def separate_checks(checks):
    """Validate new authored evidence; never derive semantic checks from a verdict.

    Historical v1 packets remain immutable and readable. New recovery reviews
    use v2, with a separately authored basis for each dimension.
    """
    if not isinstance(checks, dict) or set(checks) != set(CHECKS):
        raise ValueError('New reviews require four separate authored checks')
    for check in checks.values():
        if check.get('status') not in ('pass', 'fail', 'unknown', 'unresolved') or not check.get('basis', '').strip():
            raise ValueError('Each check needs an explicit status and substantive basis')
    if len({checks[k]['basis'].strip() for k in ('behavior', 'facts', 'completeness')}) != 3:
        raise ValueError('Behavior, facts and completeness must not reuse one rationale')
    return copy.deepcopy(checks)


def verify_inventory(seal_path):
    from mixed_final_fit import sealed_files
    return sealed_files(seal_path)


def actual_outputs(seal_path, allow_stopped=False):
    """Read ONLY the explicitly supplied fit-side B part seal, with its ledger."""
    files = verify_inventory(seal_path)
    teacher_request = next((k for k in ('manifest/H3_REQUESTS.private.jsonl','manifest/H3_LENGTH_RECOVERY_REQUESTS.private.jsonl') if k in files), None)
    h3 = teacher_request is not None
    reqs = rows(files[teacher_request if h3 else 'manifest/requests.private.jsonl'])
    by = {r['request_sha256']: r for r in reqs}
    events = [r for name, p in files.items() if 'LEDGER' in name for r in rows(p)]
    starts = collections.Counter(r['request_sha256'] for r in events if r.get('event') == 'ATTEMPT_START')
    results = {r['request_sha256']: r for r in events if r.get('event') == 'ATTEMPT_RESULT'}
    terminal = {r['request_sha256'] for r in events if r.get('event') in ('ATTEMPT_RESULT','ATTEMPT_FAILED','ATTEMPT_INVALID')}
    if not set(starts) <= terminal or not set(starts) <= set(by) or any(n!=1 for n in starts.values()):
        raise ValueError('Unfinished, extra or repeated generation attempts')
    if h3:
        if not any(r.get('event')=='PHASE_END' for r in events):
            raise ValueError('Teacher phase has not ended')
    elif not any(r.get('event')=='RUN_SUMMARY' and r.get('status') in (('FINISHED','STOPPED') if allow_stopped else ('FINISHED',)) for r in events):
        raise ValueError('Student run is not sealed complete')
    preds = rows(files['run/H3_OUTPUTS.private.jsonl']) if h3 else [r for name, p in files.items()
              if name.startswith('export/predictions.') for r in rows(p)]
    actual = {}
    for p in preds:
        if p['status'] not in ('ok', 'completed'):
            continue
        key = p['request_sha256']; req = by[key]; event = results[key]
        if key in actual or starts[key] != 1:
            raise ValueError('Duplicate output or retried actual request')
        finish = p['finish'] if h3 else p['finish_reason']
        tokens = p['completion_tokens'] if h3 else event['output_tokens']
        if h3:
            if event['completion_tokens'] != tokens or event['finish'] != finish or p['attempts'] != 1:
                raise ValueError('Teacher export / ledger mismatch')
        elif event['text'] != p['output'] or event['finish_reason'] != finish:
            raise ValueError('Student export / ledger mismatch')
        actual[key] = dict(view_id=p['view_id'] if h3 else p['task_id'],
            arm='guide:H3' if h3 else p['arm'], request_sha256=key,
            output=p['output'], output_sha256=textsha(p['output']), finish_reason=finish,
            output_tokens=tokens, max_new_tokens=req['decode']['max_new_tokens'],
            generation_request=req, source_seal=dict(path=str(seal_path), sha256=sha(Path(seal_path))))
    return actual, by, starts


def load_originals(ready):
    ready = Path(ready); verify_inventory(ready/'LENGTH_RECOVERY_READY_SEAL.json')
    interface = json.loads((ready/'INTERFACE.json').read_text()); all_outputs = {}
    for category, seal in interface['source_seals'].items():
        if sha(Path(seal['path'])) != seal['sha256']:
            raise ValueError('Original B seal changed')
        actual, _, _ = actual_outputs(seal['path'])
        for key, r in actual.items():
            if key in all_outputs:
                raise ValueError('Original request identity collision')
            all_outputs[key] = dict(r, category=category)
    if len(all_outputs) != 287:
        raise ValueError('All 191 GUIDANCE and 96 E1 actual originals are required')
    return all_outputs


def b_ai_export(reviewed):
    """Adapt actual AI judgements to B 675ca0e3; never a human-schema export."""
    from mixed_admit_human import packet_digest
    return dict(schema='naa-mixed-ai-review-v1',reviewer_kind='AI',reviewer='A / Codex AI',human_judgement=False,
        exported_at=max(r['verification']['reviewed_at'] for r in reviewed),packet_sha256=packet_digest(reviewed),
        decisions=[dict(review_id=r['review_id'],view_id=r['view_id'],kind=r['kind'],
            messages_sha256=r['normal_messages_sha256'],output_sha256=r['chosen']['output_sha256'],
            positive='accept' if r['decision']=='accept' else 'pending',negative='not_applicable',
            notes=r['note']['reason'],source_basis=[s['source_id'] for s in r['full_source_records']]+[r['checks']],
            edited_at=r['verification']['reviewed_at'],human_judgement=False) for r in reviewed])


def json_file_sha(value):
    return textsha(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def load_context(prep, sync):
    from mixed_final_interface import verify_preparation
    prep, sync = Path(prep), Path(sync); verify_preparation(prep)
    verify_inventory(sync/'FINAL_INTERFACE_SEAL.json')
    # Accepted PR70/71 context identities; PR73 independently seals the new48.
    frozen_old={
        'guidance48_v3/GUIDANCE_VIEWS.private.jsonl':'85ca43b7beb97f84f576fec24227d01e8a42e55131dc60ea45c9291de22cd6fd',
        'b_materialized_v3/NORMAL_INPUTS.private.jsonl':'a613c2baba377f03f4975e3da9fceb3281f9fcaae064e26d5ddf788fe0b39f53'}
    for name,expected in frozen_old.items():
        if sha(prep.parent/name)!=expected:raise ValueError('Frozen old view/normal input changed: '+name)
    views = {r['view_id']: r for p in (prep.parent/'guidance48_v3/GUIDANCE_VIEWS.private.jsonl',
             prep/'NEW_CANDIDATE_VIEWS48.private.jsonl') for r in rows(p)}
    normals = {r['view_id']: r for p in (prep.parent/'b_materialized_v3/NORMAL_INPUTS.private.jsonl',
               sync/'candidate96_cpu/NORMAL_INPUTS.private.jsonl') for r in rows(p)}
    if len(views) != 96 or set(views) != set(normals):
        raise ValueError('Expected 48 old and 48 new frozen fit-side views')
    return views, normals


def reviewed_record(review_id, view, normal, actual, note, revision=None):
    output = revision['chosen']['output'] if revision else actual['output']
    accepted = note['decision'] == 'accept'
    if note['decision'] not in ('accept', 'hold') or not note['reason'].strip():
        raise ValueError('Explicit AI decision with grounds required')
    # v1 is retained solely for exact historical packet reconstruction. New
    # recovery reviews must supply independently authored dimension evidence.
    legacy_checks = dict(source=dict(status='pass', basis='Frozen source records, speakers, normal input and actual generation provenance checked.'),
        behavior=dict(status='pass' if accepted else note.get('behavior', 'unresolved'), basis=note['reason']),
        facts=dict(status='pass' if accepted else note.get('facts', 'unresolved'), basis=note['reason']),
        completeness=dict(status='pass' if accepted else ('fail' if note.get('complete') is False else 'unresolved'),
                          basis=note['reason']))
    detailed = 'checks' in note
    if actual.get('max_new_tokens') == 1024 and not detailed:
        raise ValueError('New recovery reviews require separate authored checks')
    checks = separate_checks(note['checks']) if detailed else legacy_checks
    if accepted and any(c['status'] != 'pass' for c in checks.values()):
        raise ValueError('Accepted target has unresolved checks')
    if accepted and not revision and actual['finish_reason'] == 'length':
        raise ValueError('A truncated original is not an admitted complete target')
    return dict(schema='naa-v21-ai-natural-review-v2' if detailed else 'naa-v21-ai-natural-review-v1', review_id=review_id, view_id=view['view_id'],
        owner_id=view['owner_id'], source_family=view['source_family'],
        source_category=('implicit' if view['source_kind']=='implicit_state' else
                         ('ESConv' if 'esconv' in view['view_id'].lower() else 'MemCalib')),
        kind='minimal_revision' if revision else 'original_actual_model_output',
        normal_messages=normal['R1_messages'], normal_messages_sha256=digest(normal['R1_messages']),
        full_source_records=view['records'], source_records_sha256=digest(view['records']),
        chosen=dict(output=output, output_sha256=textsha(output), arm=actual['arm'],
                    request_sha256=actual['request_sha256']), actual_generation=actual,
        revision=revision, note=note, checks=checks, decision=note['decision'],
        verification=dict(accepted=accepted, reviewer='A / Codex AI', review_kind='exploratory_AI',
            reviewed_at=datetime.now(timezone.utc).isoformat(), human_judgement=False,
            independent_human_gold=False, full_actual_input_and_output_read=True),
        original_384_scores_unchanged=True, negative_review_required_for_positive_admission=False)


def validate_review(r, views, normals, actual, revisions):
    v, n = views[r['view_id']], normals[r['view_id']]
    if r['owner_id'] != v['owner_id'] or r['source_family'] != v['source_family']:
        raise ValueError('Owner/source mismatch; source_family must not replace owner_id')
    if r['full_source_records'] != v['records'] or r['source_records_sha256'] != digest(v['records']):
        raise ValueError('Changed source evidence')
    if r['normal_messages'] != n['R1_messages'] or r['normal_messages_sha256'] != digest(n['R1_messages']):
        raise ValueError('Natural fit must use the frozen normal evidence, never guided prompts')
    got = actual[r['chosen']['request_sha256']]
    if r['actual_generation'] != got or got['view_id'] != r['view_id']:
        raise ValueError('Review not bound to the actual sealed generation')
    if r['chosen']['output_sha256'] != textsha(r['chosen']['output']):
        raise ValueError('Changed reviewed output')
    if r['kind'] == 'minimal_revision':
        rev = revisions.get(r['review_id'])
        if rev is None or r['revision'] != rev or rev['original_output'] != got['output'] or rev['original_output_sha256'] != got['output_sha256']:
            raise ValueError('Revision not one of the frozen eight / original mismatch')
        value = got['output']
        for edit in rev['edits']:
            pos, old = edit['start_in_intermediate'], edit['old']
            if not old or value.count(old)!=1 or value[pos:pos+len(old)] != old:
                raise ValueError('Revision span mismatch')
            value = value[:pos] + edit['new'] + value[pos+len(old):]
        if value.rstrip() != r['chosen']['output'] or rev['chosen']['output'] != r['chosen']['output']:
            raise ValueError('Revision replay mismatch')
    elif r['kind'] != 'original_actual_model_output' or r['revision'] is not None or r['chosen']['output'] != got['output']:
        raise ValueError('Original actual output modified')
    ver = r['verification']
    if ver.get('human_judgement') is not False or ver.get('review_kind') != 'exploratory_AI' or not ver.get('reviewer') or not ver.get('reviewed_at'):
        raise ValueError('AI review must not impersonate a human export')
    if ver.get('independent_human_gold') is not False or ver.get('full_actual_input_and_output_read') is not True:
        raise ValueError('Actual full-input/full-output AI review required, never human gold')
    if set(r['checks']) != set(CHECKS) or any(not x.get('basis','').strip() for x in r['checks'].values()):
        raise ValueError('All four substantive checks need grounds')
    if got.get('max_new_tokens') == 1024 or r.get('schema') == 'naa-v21-ai-natural-review-v2':
        if r.get('schema') != 'naa-v21-ai-natural-review-v2' or r['checks'] != separate_checks(r['note'].get('checks')):
            raise ValueError('New review checks must bind to separately authored evidence')
    if r['decision'] == 'accept':
        if not ver['accepted'] or any(x['status'] != 'pass' for x in r['checks'].values()):
            raise ValueError('Accepted target has unresolved checks')
        if r['kind'] != 'minimal_revision' and got['finish_reason'] == 'length':
            raise ValueError('Incomplete original cannot enter natural fit')
    elif r['decision'] != 'hold' or ver['accepted']:
        raise ValueError('Inconsistent admission')


def build(preparation, sync, ready, notes_dir, out):
    prep, sync, ready, notes_dir, out = map(Path, (preparation, sync, ready, notes_dir, out))
    views, normals = load_context(prep, sync); actual = load_originals(ready)
    queue = rows(prep/'REVIEW_QUEUE33.private.jsonl'); notes = {}
    for name in ('AI_OLD25_REVIEW_NOTES.private.json', 'AI_REVISION8_REVIEW_NOTES.private.json'):
        notes.update(json.loads((notes_dir/name).read_text()))
    reviewed = []
    for r in queue:
        rev = r if r.get('kind') == 'minimal_revision' else None
        if rev:
            matches = [a for a in actual.values() if a['view_id']==r['view_id']
                       and a['arm']=='guide:'+r['chosen']['arm'].split()[0]
                       and a['output_sha256']==r['original_output_sha256']]
            if len(matches)!=1:
                raise ValueError('Revision original must identify exactly one sealed output')
            a = matches[0]
        else:
            a = actual[r['chosen']['request_sha256']]
        if not rev and r['chosen']['output'] != a['output']:
            raise ValueError('Old positive differs from sealed original')
        reviewed.append(reviewed_record(r['review_id'], views[r['view_id']], normals[r['view_id']], a, notes[r['review_id']], rev))
    e1_notes = json.loads((notes_dir/'AI_E1_REVIEW_NOTES.private.json').read_text())
    e1 = {(r['view_id'],r['arm']):r for r in actual.values() if r['category']=='E1_9B'}
    for i, v in enumerate(rows(prep/'NEW_CANDIDATE_VIEWS48.private.jsonl'), 1):
        for arm in ('H0','H2'):
            rid = 'E%02d'%i
            reviewed.append(reviewed_record(rid+'-'+arm, v, normals[v['view_id']], e1[v['view_id'],'guide:'+arm], e1_notes[rid][arm]))
    revisions = {r['review_id']:r for r in queue if r.get('kind')=='minimal_revision'}
    for r in reviewed:
        validate_review(r, views, normals, actual, revisions)
    if len(reviewed)!=129 or len({r['review_id'] for r in reviewed})!=129:
        raise ValueError('Expected 25 + 8 + 96 independently reviewed versions')
    out.mkdir(parents=True, exist_ok=False)
    writejl(out/'AI_REVIEWS129.private.jsonl',reviewed)
    summary = dict(reviewed_versions=129, eligible_versions=sum(r['decision']=='accept' for r in reviewed),
        eligible_views=len({r['view_id'] for r in reviewed if r['decision']=='accept'}),
        by_pool={pool:dict(collections.Counter(r['decision'] for r in reviewed if r['review_id'].startswith(pool))) for pool in ('N','R','E')},
        by_source={source:dict(reviewed=sum(r['source_category']==source for r in reviewed),
            eligible_versions=sum(r['source_category']==source and r['decision']=='accept' for r in reviewed),
            eligible_views=len({r['view_id'] for r in reviewed if r['source_category']==source and r['decision']=='accept'}))
            for source in ('MemCalib','implicit','ESConv')},
        human_judgements=0, final_fit_written=False, waiting_for='B sealed 70 length recovery actuals and individual comparison',
        G1='NOT_RUN', G2='NOT_RUN', D1_actual_replies_read=False)
    write(out/'AI_REVIEW_SUMMARY.json',summary)
    write(out/'AI_REVIEW_SEAL.json',dict(schema='naa-v21-ai-review-release-v1',
        files={p.name:dict(sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()},
        ready_seal_sha256=sha(ready/'LENGTH_RECOVERY_READY_SEAL.json'),
        source_seals=json.loads((ready/'INTERFACE.json').read_text())['source_seals'],
        notes_sha256={p.name:sha(p) for p in notes_dir.glob('AI_*_REVIEW_NOTES.private.json')}))
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('preparation','sync','ready','notes-dir','out'):p.add_argument('--'+k, required=True)
    build(**vars(p.parse_args()))
