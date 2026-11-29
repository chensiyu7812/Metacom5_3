"""Export the complete legal J06 AsOf pool, without reference-span retrieval."""
from ..data.contracts import EvidenceRecord, text_hash
from ...rl1v3 import contracts as K
from ...rl1v3.io import canonical_json, decode_contract


def legal_records(registry, task):
    prefix = decode_contract(K.PrefixSpec, canonical_json(task['availability_prefix']))
    registry.context(prefix)
    if prefix.split != 'train' or prefix.owner_id != task['owner']:
        raise ValueError('J06 owner/split mismatch')
    entries = sorted((e for e in registry.entries
        if e.availability_scope == 'personal_history'
        and registry.reason(e.source_id, prefix) is None),
        key=lambda e: (e.source.chronological_rank, e.source.session_id))
    records = []
    for entry in entries:
        src = entry.source
        for turn, original_index in zip(src.turns, entry.original_turn_indices):
            role = {'seeker': 'user', 'supporter': 'assistant'}.get(turn.role)
            if role is None:
                raise ValueError('non-dialogue role in legal J06 history')
            records.append(EvidenceRecord(
                source_id=f'{entry.source_id}:t{original_index}', owner_id=src.owner_id,
                source_family=src.family_id, session=src.session_id, order=len(records),
                speaker=role, situation='U_unknown_supporter_identity', reported_at=src.date,
                original_text=turn.text, original_text_sha256=text_hash(turn.text),
                coordinates=dict(source_session_id=src.session_id,
                    source_rank=src.chronological_rank, source_turn_index=turn.turn_index,
                    original_turn_index=original_index, char_start=0, char_end=len(turn.text))))
    return records
