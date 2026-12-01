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
    # B v2 (researcher 2026-12-01): which skill statuses this experiment admits, and its id (the researcher's use
    # confirmation must name it). Default = formal stage: reviewed research skills only.
    admit_statuses: frozenset = frozenset({'reviewed_research_skill'})
    experiment: str = ''
    # B v2.1 (2026-12-01, contract clarified with A's v2 material): permitted_sources = the legal MEMORY records of this
    # position (every delivered Evidence must be one of them); skill sources are a separate host-level allowlist set
    # by the experiment freeze.
    permitted_skill_sources: frozenset = frozenset()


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
        if (not scope.memory_allowed or self.owner != scope.owner or self.evidence_id not in scope.permitted_sources
                or type(self.order) is not int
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


# ------------------------------------------------------------------ R2A plan contract (WP2 interface only; B 2026-12-01)
# MASTER_PLAN 5.1/5.3: one compact model output, validated structurally (never semantically). Not used by WP1.
ROLES = ('SUPPORT', 'CONSTRAIN', 'UPDATE_OR_CONTRAST', 'NOT_APPLICABLE', 'UNKNOWN')
STRENGTHS = ('hard', 'soft')
REPLY_MODES = ('direct_help', 'conditional_help', 'clarify', 'listen')   # provisional; A/researcher freeze the set
MAX_REQUIREMENTS, MAX_RELATIONS, MAX_TEXT = 4, 16, 200


def parse_plan(obj, candidate_ids):
    """Returns (plan, None) or (None, reason). Candidate IDs come from the host pool; unknown IDs reject the whole plan
    (no partial use), so an illegal reference can never reach the reply."""
    try:
        candidate_ids = {c for c in candidate_ids if isinstance(c, str)}
        exact(obj, ('requirements', 'relations', 'unresolved', 'reply_mode'))
        reqs, rels = obj['requirements'], obj['relations']
        if not isinstance(reqs, list) or not 1 <= len(reqs) <= MAX_REQUIREMENTS:
            return None, 'requirements_count'
        rids = []
        for r in reqs:
            exact(r, ('rid', 'goal', 'beneficiary', 'strength'))
            if (not isinstance(r['rid'], str) or not r['rid'] or r['rid'] in rids or not isinstance(r['strength'], str)
                    or r['strength'] not in STRENGTHS
                    or any(not isinstance(r[k], str) or not r[k].strip() or len(r[k]) > MAX_TEXT for k in ('goal', 'beneficiary'))):
                return None, 'requirement_fields'
            rids.append(r['rid'])
        if not isinstance(rels, list) or len(rels) > MAX_RELATIONS:
            return None, 'relations_count'
        seen = set()
        for x in rels:
            exact(x, ('rid', 'cid', 'role', 'qualification'))
            if not all(isinstance(x[k], str) for k in ('rid', 'cid', 'role')):
                return None, 'relation_field_types'
            if x['rid'] not in rids:
                return None, 'unknown_requirement'
            if x['cid'] not in candidate_ids:
                return None, 'unknown_candidate'
            if x['role'] not in ROLES or not isinstance(x['qualification'], str) or len(x['qualification']) > MAX_TEXT:
                return None, 'relation_fields'
            if (x['rid'], x['cid']) in seen:
                return None, 'duplicate_relation'
            seen.add((x['rid'], x['cid']))
        un = obj['unresolved']
        if not isinstance(un, list) or any(not isinstance(u, str) or len(u) > MAX_TEXT for u in un):
            return None, 'unresolved_fields'
        if not isinstance(obj['reply_mode'], str) or obj['reply_mode'] not in REPLY_MODES:
            return None, 'reply_mode'
        return obj, None
    except ValueError:
        return None, 'unexpected_or_missing_fields'
    except TypeError:                     # RC-A9: any malformed type is a recorded parse failure, never a crash
        return None, 'malformed_types'
