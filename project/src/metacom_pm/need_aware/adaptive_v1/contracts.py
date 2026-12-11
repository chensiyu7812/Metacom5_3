"""NAC v1 A/B exchange contracts (CONTRACTS_ZH.md s1). B validates, A produces.

Canonical JSON = UTF-8, sort_keys, separators (",", ":") -- identical to data.contracts.digest, which is reused.
Every runtime-facing row is an exact allowlist; gold-like keys are refused recursively (substring match on the
lower-cased key) so a sidecar field can never ride into a model input. Host checks establish identity, scope and
format only -- never semantic truth.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path

from ..data.contracts import digest, text_hash

RUNTIME_SCHEMA = 'nac-runtime-v1'
STATE_SCHEMA = 'nac-state-v1'
PLAN_SCHEMA = 'nac-plan-v1'
CANDIDATE_SCHEMA = 'nac-candidate-run-v1'
FIT_SCHEMA = 'nac-fit-v1'
GROUP_SCHEMA = 'nac-group-v1'
MANIFEST_SCHEMA = 'nac-manifest-v1'
RECEIPT_SCHEMA = 'nac-receipt-v1'

LEVELS = ('L0', 'L1M', 'L1K', 'L1MK', 'L2')
NEEDS = ('ordinary', 'emotional_listening', 'clarify', 'cognitive_analysis', 'practical_help', 'continuity', 'mixed',
         'unknown')
MOVES = ('ordinary', 'listen', 'clarify', 'analyze', 'suggest', 'information', 'experience', 'continuity', 'repair',
         'conditional')
SCOPES = ('turn', 'session', 'topic', 'persistent', 'unknown')
ASSERTION_KINDS = ('explicit', 'report', 'inferred', 'unknown')
VALIDITY = ('active', 'historical', 'superseded', 'local_exception', 'unresolved', 'revoked')
FEEDBACK = ('accept', 'reject', 'correct', 'update', 'report_result', 'unknown')
TASK_TYPES = ('semantic', 'memory', 'skill', 'response', 'conditioned', 'protect', 'pair')
EDGE_KINDS = ('change', 'keep', 'ambiguous')
CANDIDATE_STATUS = ('completed', 'failed', 'length', 'not_run', 'not_evaluable', 'capacity_exceeded', 'missing')

# Recursive refusal in every runtime input (model-visible or feature-visible). Substrings of lower-cased keys.
FORBIDDEN_KEY_PARTS = ('gold', 'expected', 'reference', 'chosen', 'rejected', 'future', 'review_score',
                       'variant_label', 'variant_kind', 'rating', 'rubric', 'norm', 'h_help', 'allowed_behavior',
                       'required_goal', 'necessary_fact', 'stratum', 'family', 'split', 'answer', 'target')


class ContractError(ValueError):
    pass


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sha(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


assert digest({'a': 'é', 'b': [1]}) == sha({'a': 'é', 'b': [1]})   # one canonical form across NAA and NAC


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def exact(row, fields, what):
    if not isinstance(row, dict):
        raise ContractError(f'{what}: object required')
    extra, missing = set(row) - set(fields), set(fields) - set(row)
    if extra or missing:
        raise ContractError(f'{what}: unexpected {sorted(extra)} / missing {sorted(missing)}')


def allow(row, required, optional, what):
    if not isinstance(row, dict):
        raise ContractError(f'{what}: object required')
    extra, missing = set(row) - set(required) - set(optional), set(required) - set(row)
    if extra or missing:
        raise ContractError(f'{what}: unexpected {sorted(extra)} / missing {sorted(missing)}')


def refuse_forbidden(obj, where='runtime'):
    """Walk dicts/lists; any key containing a forbidden part is refused (also nested)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            low = str(k).lower()
            hit = next((p for p in FORBIDDEN_KEY_PARTS if p in low), None)
            if hit:
                raise ContractError(f'{where}: forbidden key {k!r} ({hit}) in a runtime input')
            refuse_forbidden(v, where + '.' + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            refuse_forbidden(v, f'{where}[{i}]')
    return obj


def _str(x, what, *, empty=False):
    if not isinstance(x, str) or (not empty and not x.strip()):
        raise ContractError(what + ': non-empty string required')
    return x


def _strs(x, what, *, empty_ok=True):
    if not isinstance(x, list) or (not empty_ok and not x) or not all(isinstance(v, str) and v.strip() for v in x):
        raise ContractError(what + ': list of non-empty strings required')
    return x


def read_jsonl(path, *, key=None):
    rows, seen = [], set()
    for i, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines()):
        if not line.strip():
            raise ContractError(f'{path}:{i + 1}: empty line (unknown must be explicit)')
        row = json.loads(line)
        if key is not None:
            k = row.get(key)
            if k in seen:
                raise ContractError(f'{path}: duplicate {key} {k!r}')
            seen.add(k)
        rows.append(row)
    return rows


def write_jsonl(path, rows):
    """Atomic write (tmp + rename); returns the file SHA."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n')
    tmp.replace(p)
    return file_sha(p)


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(p)
    return file_sha(p)


# ------------------------------------------------------------------ runtime task (A -> B)
RUNTIME_FIELDS = ('schema_version', 'task_id', 'owner_id', 'cutoff', 'history_ref', 'history_sha256',
                  'current_messages', 'user_query', 'available_resource_catalog', 'allowed_scope', 'budget')
# Field names as IMPLEMENTED by A (adaptive_v1_data.contracts.validate_runtime, PR #88..#109): A is the producer of
# record, B parses exactly the same allowlist so the two sides can never drift.
SCOPE_FIELDS = ('owner_id', 'cutoff', 'source_ids', 'revoked_source_ids', 'skill_ids')
CATALOG_FIELDS = ('memory_available', 'skill_ids')
BUDGET_FIELDS = ('max_evidence_expansions', 'max_pre_calls')
BUDGET_CAPS = dict(max_evidence_expansions=1, max_pre_calls=2)


@dataclass(frozen=True)
class RuntimeTask:
    task_id: str
    owner_id: str
    cutoff: int
    history_ref: str
    history_sha256: str
    current_messages: tuple          # visible dialogue; the LAST message is the current user turn (== user_query)
    user_query: str
    catalog: dict
    scope: dict
    budget: dict
    schema_version: str = RUNTIME_SCHEMA

    def to_dict(self):
        return dict(schema_version=self.schema_version, task_id=self.task_id, owner_id=self.owner_id,
                    cutoff=self.cutoff, history_ref=self.history_ref, history_sha256=self.history_sha256,
                    current_messages=[dict(m) for m in self.current_messages], user_query=self.user_query,
                    available_resource_catalog=dict(self.catalog), allowed_scope=dict(self.scope),
                    budget=dict(self.budget))

    @property
    def digest(self):
        """== A's runtime_sha256 (canonical JSON of the runtime row)."""
        return sha(self.to_dict())

    @property
    def observation_sha(self):
        """What a pre-router may see: the visible dialogue and inventory -- nothing else."""
        return sha(dict(task_id=self.task_id, current_messages=[dict(m) for m in self.current_messages],
                        catalog=self.catalog, budget=self.budget))

    def recent(self):
        """Visible dialogue BEFORE the current user turn (native chat turns of every path, L0 included)."""
        return [dict(m) for m in self.current_messages[:-1]]

    @property
    def max_level(self):
        return 'L2' if self.budget['max_pre_calls'] > 0 else 'L1MK'


def parse_runtime(row):
    exact(row, RUNTIME_FIELDS, 'runtime')
    refuse_forbidden(row)
    if row['schema_version'] != RUNTIME_SCHEMA:
        raise ContractError('runtime schema_version')
    for k in ('task_id', 'owner_id', 'history_ref', 'history_sha256', 'user_query'):
        _str(row[k], 'runtime.' + k)
    if type(row['cutoff']) is not int or row['cutoff'] < 0:
        raise ContractError('runtime.cutoff: exclusive non-negative int')
    if row['history_ref'].startswith('/') or '..' in row['history_ref'].split('/'):
        raise ContractError('runtime.history_ref must stay inside the runtime root')
    if len(row['history_sha256']) != 64:
        raise ContractError('runtime.history_sha256')
    msgs = row['current_messages']
    if not isinstance(msgs, list) or not msgs:
        raise ContractError('runtime.current_messages: non-empty list')
    for m in msgs:
        exact(m, ('role', 'content'), 'runtime.current_messages[]')
        if m['role'] not in ('user', 'assistant') or not isinstance(m['content'], str):
            raise ContractError('runtime.current_messages: user/assistant text only')
    if msgs[-1] != dict(role='user', content=row['user_query']):
        raise ContractError('runtime: the last visible message must be the current user turn == user_query')
    sc = row['allowed_scope']
    exact(sc, SCOPE_FIELDS, 'runtime.allowed_scope')
    if sc['owner_id'] != row['owner_id'] or sc['cutoff'] != row['cutoff']:
        raise ContractError('allowed_scope must name the task owner and cutoff (host-produced)')
    for k in ('source_ids', 'revoked_source_ids', 'skill_ids'):
        if not isinstance(sc[k], list) or len(set(sc[k])) != len(sc[k]):
            raise ContractError('allowed_scope.' + k)
        _strs(sc[k], 'allowed_scope.' + k)
    if set(sc['source_ids']) & set(sc['revoked_source_ids']):
        raise ContractError('revoked evidence offered as permitted')
    cat = row['available_resource_catalog']
    exact(cat, CATALOG_FIELDS, 'runtime.available_resource_catalog')
    if type(cat['memory_available']) is not bool or cat['skill_ids'] != sc['skill_ids']:
        raise ContractError('catalog must equal the host skill permission; memory_available bool')
    exact(row['budget'], BUDGET_FIELDS, 'runtime.budget')
    for k, cap in BUDGET_CAPS.items():
        v = row['budget'][k]
        if type(v) is not int or not 0 <= v <= cap:
            raise ContractError('budget.' + k + ' exceeds NAC limits')
    return RuntimeTask(task_id=row['task_id'], owner_id=row['owner_id'], cutoff=row['cutoff'],
                       history_ref=row['history_ref'], history_sha256=row['history_sha256'],
                       current_messages=tuple(dict(m) for m in msgs), user_query=row['user_query'], catalog=dict(cat),
                       scope=dict(sc), budget=dict(row['budget']))


def load_runtime(path):
    tasks = [parse_runtime(r) for r in read_jsonl(path, key='task_id')]
    return tasks


# ------------------------------------------------------------------ history (host file; nac-history-v1 or NAA formats)
HISTORY_SCHEMA = 'nac-history-v1'
HISTORY_FIELDS = ('schema_version', 'owner_id', 'source_family', 'dataset', 'messages')
HISTORY_MSG_REQUIRED = ('message_index', 'role', 'content', 'original_text_sha256')
HISTORY_MSG_OPTIONAL = ('session_id', 'reported_at')


# ------------------------------------------------------------------ state (B actual prediction)
CLAIM_REQUIRED = ('claim_id', 'subject', 'attribute', 'value', 'assertion_kind', 'source_ids', 'report_order', 'scope',
                  'validity', 'relations')
CLAIM_OPTIONAL = ('span', 'event_time', 'confidence', 'quote', 'kind')   # quote: bound source text (kept verbatim)
# nac-state-v13 (NAC v1.2 integration, F06): one versioned protocol for revision r2 / StateLog / slow state / renderer /
# reload. Adds 'withdrawn' (a request the user took back; not a negated fact) and the 'window' scope (a bounded time
# window, e.g. 'this week'); claims may carry the host's event identity, source role and order basis. v1 rows validate
# exactly as before (sealed runs replay unchanged).
STATE_SCHEMA_V13 = 'nac-state-v13'
STATE_SCHEMAS = (STATE_SCHEMA, STATE_SCHEMA_V13)
VALIDITY_V13 = VALIDITY + ('withdrawn',)
SCOPES_V13 = SCOPES + ('window',)
CLAIM_OPTIONAL_V13 = CLAIM_OPTIONAL + ('event_ref', 'window', 'source_role', 'order_basis', 'local_ref')
ORDER_BASES = ('native', 'unknown')       # native = the host's message order of the cited event; unknown = not comparable
SOURCE_ROLES = ('current_user', 'same_agent', 'imported_human_supporter', 'unknown_supporter', 'external', 'host')
FAST_FIELDS = ('goal', 'situation', 'affect', 'need', 'readiness', 'constraints', 'gaps', 'unknowns')
STATE_FIELDS = ('schema_version', 'task_id', 'observation_sha', 'fast', 'slow_refs', 'claims', 'source_status',
                'parser_status', 'model_id', 'version')


def validate_claim(c, delivered_ids=None, schema=STATE_SCHEMA):
    v13 = schema == STATE_SCHEMA_V13
    allow(c, CLAIM_REQUIRED, CLAIM_OPTIONAL_V13 if v13 else CLAIM_OPTIONAL, 'claim')
    for k in ('claim_id', 'subject', 'attribute', 'value'):
        _str(c[k], 'claim.' + k)
    if c['assertion_kind'] not in ASSERTION_KINDS or c['scope'] not in (SCOPES_V13 if v13 else SCOPES) \
            or c['validity'] not in (VALIDITY_V13 if v13 else VALIDITY):
        raise ContractError('claim enum')
    if v13:
        if c.get('order_basis', 'native') not in ORDER_BASES or c.get('source_role', 'host') not in SOURCE_ROLES:
            raise ContractError('claim order_basis / source_role enum')
        if c.get('order_basis') == 'unknown' and c['report_order'] is not None:
            raise ContractError('an unknown order never carries a number (no position may stand in for time)')
        if c['scope'] == 'window' and not c.get('window'):
            raise ContractError('a window-scoped claim names its window')
    _strs(c['source_ids'], 'claim.source_ids')
    if not isinstance(c['relations'], list):
        raise ContractError('claim.relations')
    now = any(isinstance(r, dict) and r.get('kind') == 'current_request' for r in c['relations'])
    if c['assertion_kind'] in ('explicit', 'report') and not c['source_ids'] and not now:
        raise ContractError('explicit/report claims need a bound source (or the bound current request)')
    if delivered_ids is not None and not set(c['source_ids']) <= set(delivered_ids):
        raise ContractError('claim cites a record outside the legal delivered set')
    if c['report_order'] is not None and type(c['report_order']) is not int:
        raise ContractError('claim.report_order: int or null (message order, never a date)')
    if not isinstance(c['relations'], list):
        raise ContractError('claim.relations')
    return c


def validate_state(row, delivered_ids=None):
    exact(row, STATE_FIELDS, 'state')
    if row['schema_version'] not in STATE_SCHEMAS:
        raise ContractError('state schema_version')
    exact(row['fast'], FAST_FIELDS, 'state.fast')
    f = row['fast']
    if not isinstance(f['need'], list) or not set(f['need']) <= set(NEEDS):
        raise ContractError('state.fast.need: subset of NEEDS')
    for k in ('constraints', 'gaps', 'unknowns'):
        _strs(f[k], 'state.fast.' + k)
    for c in row['claims']:
        validate_claim(c, delivered_ids, schema=row['schema_version'])
    if len({c['claim_id'] for c in row['claims']}) != len(row['claims']):
        raise ContractError('duplicate claim_id')
    return row


# ------------------------------------------------------------------ plan (internal; G never sees ids)
PLAN_FIELDS = ('schema_version', 'task_id', 'level', 'memory_refs', 'skill_ids', 'needs', 'behavior_moves',
               'action_conditions', 'avoid', 'uncertain', 'route_features_sha', 'decision_version', 'reason_codes',
               'legal', 'fallback_reason', 'model_call_count')


def validate_plan(row):
    exact(row, PLAN_FIELDS, 'plan')
    if row['schema_version'] != PLAN_SCHEMA or row['level'] not in LEVELS:
        raise ContractError('plan schema/level')
    if not set(row['needs']) <= set(NEEDS) or not set(row['behavior_moves']) <= set(MOVES):
        raise ContractError('plan needs/moves enum')
    if row['level'] == 'L0' and (row['memory_refs'] or row['skill_ids']):
        raise ContractError('L0 never delivers long-term evidence or skills')
    if row['level'] == 'L1M' and row['skill_ids'] or row['level'] == 'L1K' and row['memory_refs']:
        raise ContractError('L1 sub-arm delivers only its own resource class')
    if type(row['model_call_count']) is not int or row['model_call_count'] < 0:
        raise ContractError('plan.model_call_count')
    if row['level'] != 'L2' and row['model_call_count'] > 1:
        raise ContractError('only L2 may make pre-generation model calls beyond one declared understanding call')
    if row['level'] == 'L2' and row['model_call_count'] > 2:
        raise ContractError('L2: at most two pre-generation model calls')
    return row


# ------------------------------------------------------------------ candidate run (B -> A, private)
COST_FIELDS = ('control_calls', 'model_calls', 'retrieval_calls', 'input_tokens', 'output_tokens',
               'first_effective_ms', 'total_ms')
CANDIDATE_FIELDS = ('logical_id', 'request_sha256', 'task_id', 'arm', 'generator_id', 'base', 'adapter_sha',
                    'native_input_ids_hash', 'messages_sha', 'decode_sha', 'evidence_sha', 'skill_sha', 'state_sha',
                    'plan_sha', 'attempt_id', 'status', 'response', 'finish_reason', 'cost', 'fallback_reason',
                    'result_kind')


def validate_candidate(row):
    exact(row, CANDIDATE_FIELDS, 'candidate_run')
    if row['status'] not in CANDIDATE_STATUS:
        raise ContractError('candidate status')
    exact(row['cost'], COST_FIELDS, 'candidate.cost')
    if row['result_kind'] not in ('model', 'mock', 'plumbing'):
        raise ContractError('result_kind must say whether this is a real model output')
    return row


# ------------------------------------------------------------------ fit rows (A -> B) and adapter to READER_SCHEMA
FIT_REQUIRED = ('fit_id', 'task_id', 'family_id', 'split', 'task_type', 'messages', 'chosen', 'rejected', 'pair_mask',
                'group_id', 'reference_evidence_ids', 'origin', 'quality_review_id', 'train_only_authorization')
MCQ_MARKERS = ('Final Answer:', 'Answer with the letter', '(A)', '(B)', '(C)', '(D)')


def validate_fit(row, *, forbidden_families=()):
    exact(row, FIT_REQUIRED, 'fit')
    if row['split'] != 'fit':
        raise ContractError(row['fit_id'] + ': training reads split=fit only')
    if row['task_type'] not in TASK_TYPES:
        raise ContractError(row['fit_id'] + ': task_type')
    if row['family_id'] in set(forbidden_families):
        raise ContractError(row['fit_id'] + ': family reserved for dev/locked')
    m = row['messages']
    if not m or m[-1]['role'] != 'user' or any(x.get('role') not in ('system', 'user', 'assistant') for x in m):
        raise ContractError(row['fit_id'] + ': prompt must end with the user turn (assistant-only supervision)')
    _str(row['chosen'], row['fit_id'] + '.chosen')
    if not isinstance(row['rejected'], list) or len(row['rejected']) > 1:
        raise ContractError(row['fit_id'] + ': rejected is [] or one reply')
    if bool(row['pair_mask']) != bool(row['rejected']):
        raise ContractError(row['fit_id'] + ': pair_mask iff a confirmed rejected reply exists')
    if row['task_type'] in ('response', 'conditioned', 'skill', 'protect', 'pair') and any(k in row['chosen'] for k in MCQ_MARKERS[:2]):
        raise ContractError(row['fit_id'] + ': an MCQ answer is never a natural-reply target')
    if not row['train_only_authorization']:
        raise ContractError(row['fit_id'] + ': train-only authorization missing')
    _strs(row['reference_evidence_ids'], row['fit_id'] + '.reference_evidence_ids')
    return row


def fit_to_reader(row):
    """Adapter to the existing naa-rl-train-fit-v1 rows so the native reader/encoder/check-reader apply unchanged.
    owner_id := family_id (the NAC isolation unit); task_type and group metadata ride in provenance only."""
    return dict(example_id=row['fit_id'], group_id=row['group_id'], owner_id=row['family_id'], split='fit',
                messages=row['messages'], chosen=row['chosen'], rejected=list(row['rejected']),
                pair_mask=bool(row['pair_mask']), source_ids=list(row['reference_evidence_ids']), source_type='L1',
                verification=dict(quality_review_id=row['quality_review_id'], origin=row['origin']),
                provenance=dict(nac_task_type=row['task_type'], nac_task_id=row['task_id'], nac_schema=FIT_SCHEMA))


# ------------------------------------------------------------------ group sidecar (A -> B)
GROUP_REQUIRED = ('family_id', 'anchor_ids', 'contrast_edges')
EDGE_REQUIRED = ('a', 'b', 'kind', 'comparable_behavior_ids', 'direction_or_allowed_sets', 'evidence_refs',
                 'confidence', 'mask_reason')
EDGE_OPTIONAL = ('pair_fit_ids', 'keep_form')  # B extensions: anchor -> fit_id preferred there; keep form (same_texts | own_chosen_shared_rejected)


def validate_group(row):
    exact(row, GROUP_REQUIRED, 'group')
    _strs(row['anchor_ids'], 'group.anchor_ids', empty_ok=False)
    for e in row['contrast_edges']:
        allow(e, EDGE_REQUIRED, EDGE_OPTIONAL, 'group.edge')
        if e['kind'] not in EDGE_KINDS or e['a'] not in row['anchor_ids'] or e['b'] not in row['anchor_ids']:
            raise ContractError('edge kind/anchors')
        if e['a'] == e['b']:
            raise ContractError('edge connects two different anchors')
        if 'pair_fit_ids' in e and set(e['pair_fit_ids']) != {e['a'], e['b']}:
            raise ContractError('pair_fit_ids must map exactly the two anchors')
    return row


def usable_edge(e):
    """An edge drives a group loss only with a confirmed kind, no mask reason and both anchors' pair rows."""
    return e['kind'] in ('change', 'keep') and not e['mask_reason'] and 'pair_fit_ids' in e


# ------------------------------------------------------------------ manifest / receipt
MANIFEST_REQUIRED = ('schema_version', 'code_commit', 'shas', 'planned', 'caps', 'files', 'run_mode', 'licenses',
                     'output_location', 'parent_seal', 'private_files', 'no_run')


def file_entry(path, *, rows=None):
    p = Path(path)
    return dict(path=str(p), bytes=p.stat().st_size, sha256=file_sha(p), rows=rows)


def verify_files(entries):
    out = {}
    for name, e in entries.items():
        p = Path(e['path'])
        ok = p.is_file() and p.stat().st_size == e['bytes'] and file_sha(p) == e['sha256']
        if ok and e.get('rows') is not None:
            ok = sum(1 for x in p.read_text(encoding='utf-8').splitlines() if x.strip()) == e['rows']
        out[name] = ok
    return out


def receipt(*, consumer, accepted, rejected, counts, hash_checks, tests, run_identity, missing):
    return dict(schema_version=RECEIPT_SCHEMA, consumer_version=consumer, accepted=accepted, rejected=rejected,
                counts=counts, hash_checks=hash_checks, tests=tests, run_identity=run_identity, missing=missing,
                ready_is_not_approved=True)


def family_counts(rows, key='family_id'):
    return dict(rows=len(rows), families=len({r[key] for r in rows}), by=dict(Counter(r.get('task_type') for r in rows)))
