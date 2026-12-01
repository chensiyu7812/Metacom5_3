"""Strict runtime projections, separate from A's task/evaluation contracts.

Host checks establish identity/permission, never semantic truth or applicability.
No filesystem loader, evaluation field, model or network is reachable here.
"""
from dataclasses import asdict, dataclass

from ..data.contracts import digest, text_hash


def exact(row, fields):
    if not isinstance(row, dict) or set(row) != set(fields):
        raise ValueError('unexpected or missing contract fields')


@dataclass(frozen=True)
class RuntimeTask:
    task_id: str
    owner: str
    cutoff: int
    query: str
    recent: tuple

    @classmethod
    def parse(cls, row):
        exact(row, ('task_id', 'owner', 'cutoff', 'query', 'recent'))
        if any(not isinstance(row[k], str) or not row[k].strip() for k in ('task_id', 'owner', 'query')):
            raise ValueError('runtime strings required')
        if type(row['cutoff']) is not int or row['cutoff'] < 0 or not isinstance(row['recent'], list):
            raise ValueError('runtime cutoff/recent')
        recent = []
        for m in row['recent']:
            exact(m, ('role', 'content'))
            if m['role'] not in ('user', 'assistant') or not isinstance(m['content'], str):
                raise ValueError('visible user/assistant messages only')
            recent.append((m['role'], m['content']))
        return cls(row['task_id'], row['owner'], row['cutoff'], row['query'], tuple(recent))

    def messages(self):
        return [dict(role=role, content=content) for role, content in self.recent]


@dataclass(frozen=True)
class LegalScope:
    """Trusted host permissions, independent of task/skill gold labels."""
    owner: str
    cutoff: int
    permitted_sources: frozenset
    revoked_ids: frozenset = frozenset()
    memory_allowed: bool = True


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    owner: str
    order: int
    speaker: str
    text: str
    text_sha256: str

    @classmethod
    def parse(cls, row, scope):
        exact(row, cls.__dataclass_fields__)
        item = cls(**row)
        item.validate(scope)
        return item

    def validate(self, scope):
        if (not scope.memory_allowed or self.owner != scope.owner or type(self.order) is not int
                or not 0 <= self.order < scope.cutoff or self.evidence_id in scope.revoked_ids
                or self.speaker not in ('user', 'assistant') or not self.evidence_id
                or not isinstance(self.text, str) or not self.text
                or self.text_sha256 != text_hash(self.text)):
            raise ValueError('illegal or changed evidence')

    @property
    def identity(self):
        return digest(asdict(self))


def validate_evidence(items, scope):
    ids = set()
    for item in items:
        item.validate(scope)
        if item.evidence_id in ids:
            raise ValueError('duplicate evidence ID')
        ids.add(item.evidence_id)


def evidence_text(items):
    # Exact text, no whitespace normalisation or truncation; assistant is not user report.
    return '\n\n'.join(f'[{e.evidence_id}; message {e.order}; said by {e.speaker}]\n{e.text}' for e in items)
