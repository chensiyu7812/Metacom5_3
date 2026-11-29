"""New, immutable runtime projection. Old history/task identities remain reproducible.

Only conversation text enters this format. Original indices are never compacted;
the source-file digest is provenance, not permission to open the original file.
"""
from dataclasses import replace
import json
from pathlib import Path
from .contracts import digest, text_hash
from .history import HistoryResolver
from .personamem import sha_file, write_json, write_jsonl

VERSION = 'naa-legal-history-v2'
FIELDS = {'schema_version', 'owner_id', 'source_family', 'source_history_sha256',
          'original_cutoff', 'messages'}


def validate(obj, task):
    if set(obj) != FIELDS or obj['schema_version'] != VERSION:
        raise ValueError('unexpected legal history fields')
    if obj['owner_id'] != task.persona_group or obj['source_family'] != task.source_family:
        raise ValueError('wrong owner/source family')
    if type(obj['original_cutoff']) is not int or obj['original_cutoff'] != task.cutoff:
        raise ValueError('runtime file must contain exactly this task prefix')
    if not isinstance(obj['source_history_sha256'], str) or len(obj['source_history_sha256']) != 64:
        raise ValueError('missing source file digest')
    previous = -1
    for msg in obj['messages']:
        if set(msg) != {'message_index', 'role', 'content', 'original_text_sha256'}:
            raise ValueError('unexpected message fields')
        i = msg['message_index']
        if type(i) is not int or not previous < i < task.cutoff:
            raise ValueError('duplicate, reordered or future coordinate')
        if msg['role'] not in {'user', 'assistant'} or not isinstance(msg['content'], str):
            raise ValueError('runtime permits only user/assistant text')
        if text_hash(msg['content']) != msg['original_text_sha256']:
            raise ValueError('message text hash mismatch')
        previous = i
    return obj


def export(runtime_root, task_lists, out):
    """task_lists maps output JSONL basename to RuntimeTask lists; no eval inputs."""
    out = Path(out)
    if out.exists():
        raise FileExistsError('never overwrite frozen runtime projection')
    out.mkdir(parents=True)
    old = HistoryResolver(runtime_root)
    mappings, summaries, histories = [], {}, {}
    for name, tasks in task_lists.items():
        if Path(name).name != name or not name.endswith('.jsonl'):
            raise ValueError('invalid task list name')
        projected = []
        for task in tasks:
            records = old.resolve(task)
            legal = [r for r in records if r.speaker in {'user', 'assistant'}]
            obj = dict(schema_version=VERSION, owner_id=task.persona_group,
                       source_family=task.source_family, source_history_sha256=task.history_sha256,
                       original_cutoff=task.cutoff, messages=[dict(message_index=r.order,
                       role=r.speaker, content=r.original_text,
                       original_text_sha256=r.original_text_sha256) for r in legal])
            validate(obj, task)
            ref = 'histories/' + digest(obj) + '.json'
            if ref not in histories:
                write_json(out/'runtime'/ref, obj)
                histories[ref] = dict(legal_messages=len(legal), excluded_messages=len(records)-len(legal))
            new = replace(task, history_ref=ref, history_sha256=sha_file(out/'runtime'/ref))
            resolved = HistoryResolver(out/'runtime').resolve(new)
            if [r.to_dict() for r in resolved] != [r.to_dict() for r in legal]:
                raise AssertionError('legal evidence is not equivalent')
            for k, v in task.to_dict().items():
                if k not in {'history_ref', 'history_sha256'} and new.to_dict()[k] != v:
                    raise AssertionError('task semantics changed')
            projected.append(new.to_dict())
            mappings.append(dict(task_list=name, task_id=task.task_id, owner=task.persona_group,
                cutoff=task.cutoff, source_family=task.source_family,
                old_task_sha256=digest(task.to_dict()), new_task_sha256=digest(new.to_dict()),
                old_history_sha256=task.history_sha256, new_history_sha256=new.history_sha256,
                legal_records_sha256=digest([r.to_dict() for r in legal]),
                source_ids=[r.source_id for r in legal], legal_evidence_equal=True,
                current_request_equal=True, old_identity_preserved=True))
        write_jsonl(out/'runtime'/name, projected)
        summaries[name] = len(projected)
    # Mapping is evaluation-side; runtime needs only its self-contained history files.
    write_jsonl(out/'evaluation/IDENTITY_MAP.private.jsonl', mappings)
    report = dict(protocol=VERSION, task_lists=summaries, histories=len(histories),
        legal_messages=sum(x['legal_messages'] for x in histories.values()),
        excluded_messages=sum(x['excluded_messages'] for x in histories.values()),
        legal_evidence_equal=all(x['legal_evidence_equal'] for x in mappings),
        current_requests_equal=all(x['current_request_equal'] for x in mappings),
        new_task_identity=True, old_assets_modified=False, os_access_control_claimed=False)
    write_json(out/'SUMMARY.json', report)
    write_json(out/'FREEZE.json', dict(protocol=VERSION, artifacts={str(p.relative_to(out)):sha_file(p)
        for p in sorted(out.rglob('*')) if p.is_file()}))
    return report
