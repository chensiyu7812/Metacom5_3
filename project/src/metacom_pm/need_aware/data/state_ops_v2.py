"""Compact state-operation wire v2 (B, 2026-11-30; researcher instruction after PR #41).

One field contract, used verbatim both in the writer prompt and in this parser (E01/E03):
the model judges WHO an item is about, its kind, a short topic key, the brief content, whether it is unsure, and
which existing item an update / retraction refers to. The HOST fills everything deterministic: new entry and
tombstone IDs (E02/M04), source hashes and character spans, speaker, valid_from, default empty unknown_reason for
active items, valid_until = null, supersedes from the update target, archive reason.

Unchanged from v1 (valid_state.apply_delta is reused): the lifecycle (immutable IDs, supersession only within the
same subject + slot and only forward in time, withdrawal tombstones, no silent reactivation, archive != withdrawal),
the atomic transition (any invalid operation rejects the whole delta; nothing is trimmed, no truncated JSON is
completed, no missing fact is generated), the 12 usable entries / 1536 visible token limits, and the separation of
trusted source/snapshot integrity errors (RuntimeError, they stop the run) from ordinary model output errors.

Pre-declared envelope normalization (E02): the output may be wrapped in exactly ONE complete markdown code fence
(```json ... ``` or ``` ... ```) with nothing but whitespace around it; the fence is removed. Nothing else is
repaired. Quotes are optional; a given quote must occur exactly once in exactly one cited message (no fuzzy match).
"""
import json
import re
from copy import deepcopy

from .contracts import digest
from .semantic_state_ops import verify_writer_sources, MAX_USABLE, VISIBLE_BUDGET
from .state_failure import compact_coverage_gaps
from . import valid_state as VS

VERSION = 'naa-state-ops-v2'
RENDER_VERSION = 'naa-state-render-v2'
MAX_OPS = 8
KIND_MAP = {'goal': 'goal', 'preference': 'preference', 'constraint': 'constraint', 'fact': 'reported_fact'}
BASES = {'draft': 'quoted_draft', 'inferred': 'implicit_inference'}
SELF_WORDS = {'self', 'user'}
HOST_REASON = {'quoted_draft': 'from a draft or quoted text; not confirmed as the user\'s own statement',
               'implicit_inference': 'inferred, not stated by the user',
               'unknown': 'whom this is about is unclear'}
OP_KEYS = {  # required, optional -- the SAME sets are printed in the prompt
    'add': ({'op', 'about', 'kind', 'slot', 'value', 'src'}, {'quote', 'basis', 'unsure'}),
    'update': ({'op', 'target', 'value', 'src'}, {'quote', 'unsure', 'kind'}),
    'retract': ({'op', 'src'}, {'target', 'about', 'slot', 'quote'}),
    'archive': ({'op', 'target'}, set()),
}

WRITER_PROMPT = '''You keep a short list of key items about one user, taken only from the user's own messages. The list helps
a companion in later conversations. The full conversation history stays available separately, so do not copy
details that can be looked up later; keep what a companion must not overlook.

Keep, if it will still matter in later conversations:
- lasting preferences, goals and constraints the user states about themself (likes and dislikes, limits, health or
  practical constraints, how they do or do not want to be helped);
- a current situation with a clear time scope (state the scope in the value, e.g. "this semester: ...");
- facts about a clearly identified other person (about = that person, e.g. "sister") that matter beyond the
  current request.
Do not keep:
- the current task itself (translate, polish, explain, draft, recommend, answer a question); the conversation
  already records it. Keep only a lasting requirement stated together with it;
- the content of drafts, translations, quoted texts or stories as the user's own facts, unless the user clearly says
  it is about themself; if it matters but is not confirmed, use "basis":"draft";
- your own guesses; use "basis":"inferred" only for an important, clearly marked inference.
Add "unsure":"<reason>" when it is unclear whether something is true, still current, or whom it is about.
If the user withdraws something or asks you to forget it, use retract (target an existing item, or give about and
slot). Never add the withdrawn content.
If the user changes a kept item, use update with that item's id instead of adding a duplicate.
Prefer a few important items. {"ops":[]} is the right answer when nothing new deserves keeping.

Output exactly one JSON object on one line, no markdown, no comments, at most 8 operations:
{"ops":[...]}
{"op":"add","about":"self | unknown | <person, e.g. sister>","kind":"goal | preference | constraint | fact","slot":"<short topic key>","value":"<brief content>","src":[<message numbers>]}
   optional keys: "quote":"<short exact copy from one cited message>", "basis":"draft | inferred", "unsure":"<reason>"
{"op":"update","target":"<item id>","value":"<new brief content>","src":[<message numbers>]}   optional: "quote", "unsure", "kind"
{"op":"retract","target":"<item id>","src":[<message numbers>]}   or   {"op":"retract","about":"...","slot":"...","src":[...]}
{"op":"archive","target":"<item id>"}   only when 12 items are kept and a new one matters more
Use only message numbers shown below. The host fills ids, hashes, positions and dates; never write them.
'''


class ModelParseError(ValueError):
    """The model output is not one complete JSON object (after the declared fence normalization)."""


class ModelOperationError(ValueError):
    """Well-formed JSON whose operations break the field contract or the lifecycle."""


def classify(exc):
    if isinstance(exc, ModelParseError):
        return 'model_parse_error'
    if isinstance(exc, ModelOperationError):
        return 'model_operation_invalid'
    raise exc                                     # anything else is a host / trusted-data error: never a model failure


# ------------------------------------------------------------------ model-visible views
def _about(subject):
    return 'self' if subject['type'] == 'self' else subject['entity'] if subject['type'] == 'other' else 'unknown'


def entry_lines(state, *, with_ids):
    """One line per visible item. Superseded / archived / expired are hidden; a withdrawn value is never shown;
    an unsure item shows its topic and reason, never its value (it is not a fact)."""
    out = []
    for e in state['entries']:
        if e['status'] in ('superseded', 'archived', 'expired'):
            continue
        if e['valid_until'] is not None and e['valid_until'] < state['cutoff']:
            continue
        tag = (e['entry_id'] + ' ') if with_ids else ''
        src = e['valid_from']                     # host field: the latest cited message number
        kind = 'fact' if e['kind'] == 'reported_fact' else e['kind']
        if e['status'] == 'active':
            out.append(f'- {tag}[{_about(e["subject"])}] {kind}/{e["slot"]}: {e["value"]} (message {src})')
        elif e['status'] == 'unknown':
            out.append(f'- {tag}[{_about(e["subject"])}] UNSURE {kind}/{e["slot"]}: {e["unknown_reason"]} (message {src})')
        elif e['status'] == 'withdrawn' and not e['value']:
            out.append(f'- {tag}[{_about(e["subject"])}] WITHDRAWN topic {e["slot"]}: do not use or repeat it (message {src})')
    return out


def gap_lines(state):
    out = []
    for g in compact_coverage_gaps(state):
        out.append(f'- not processed: messages {g["first_order"]}-{g["last_order"]} ({g["messages"]} messages); '
                   'they may contain updates or withdrawals not shown here')
    return out


def render(state, *, count_tokens, budget=VISIBLE_BUDGET):
    """Compact state text for the selector and the Generator (RENDER_VERSION); budget enforced, no picking."""
    VS.verify_snapshot(state)
    if state['origin'] != 'model_proposal':
        raise ValueError('CPU/reference state cannot enter model requests')
    lines = entry_lines(state, with_ids=False) or ['- (no key items kept yet)']
    lines += gap_lines(state)
    text = '\n'.join(lines)
    if count_tokens(text) > budget:
        raise ValueError('visible state plus unknown coverage exceeds budget')
    return text


def writer_messages(previous, delivered):
    """Fully specified writer request: system = the field contract; user = kept items with host ids, unprocessed
    ranges, and the new legal user messages with their message numbers. No current/future evaluation query."""
    verify_writer_sources(previous, delivered)
    if previous['origin'] != 'model_proposal':
        raise ValueError('CPU reference cannot enter a model writer')
    usable = sum(e['status'] in ('active', 'unknown') for e in previous['entries'])
    kept = entry_lines(previous, with_ids=True) or ['- (none)']
    parts = [f'Kept items ({usable} of {MAX_USABLE} used):', *kept]
    gaps = gap_lines(previous)
    if gaps:
        parts += ['Earlier messages that were not processed:', *gaps]
    parts += ['', 'New messages from the user:']
    parts += [f'[message {r["order"]}] {r["original_text"]}' for r in delivered]
    parts += ['', 'Return only the JSON object {"ops":[...]}.']
    return [dict(role='system', content=WRITER_PROMPT), dict(role='user', content='\n'.join(parts))]


# ------------------------------------------------------------------ decoding
_FENCE = re.compile(r'\A\s*```(?:json|JSON)?[ \t]*\n(?P<body>.*?)\n?```\s*\Z', re.S)


def normalize_envelope(raw):
    """(text, normalization). Exactly one complete fence with only whitespace around it -> its body."""
    if not isinstance(raw, str):
        raise ModelParseError('model output is not text')
    m = _FENCE.match(raw)
    if m and '```' not in m.group('body'):
        return m.group('body'), 'single_fence_removed'
    return raw, None


def _str(x, what, *, empty=False):
    if not isinstance(x, str) or (not empty and not x.strip()):
        raise ModelOperationError(what + ' must be a non-empty string')
    return x.strip()


def _keys(op, kind):
    req, opt = OP_KEYS[kind]
    missing, extra = req - set(op), set(op) - req - opt
    if missing or extra:
        raise ModelOperationError(f'{kind} keys: missing {sorted(missing)}, not allowed {sorted(extra)}')


def _src(x):
    items = x if isinstance(x, list) else [x]
    if not items or any(type(i) is not int for i in items) or len(set(items)) != len(items):
        raise ModelOperationError('src must be one message number or a list of distinct message numbers')
    return items


def _parse_v2(ops):
    """v2 wire -> internal operations (still unbound)."""
    out = []
    for op in ops:
        if not isinstance(op, dict) or not isinstance(op.get('op'), str) or op['op'] not in OP_KEYS:
            raise ModelOperationError('operation must be an object with op in add/update/retract/archive')
        k = op['op']
        _keys(op, k)
        if k == 'add':
            kind = _str(op['kind'], 'kind')
            if kind not in KIND_MAP:
                raise ModelOperationError('kind must be goal/preference/constraint/fact')
            basis = op.get('basis')
            if basis is not None and basis not in BASES:
                raise ModelOperationError('basis must be draft or inferred')
            out.append(dict(op='add', about=_str(op['about'], 'about'), kind=KIND_MAP[kind], slot=_str(op['slot'], 'slot'),
                            value=_str(op['value'], 'value'), src=_src(op['src']), quote=op.get('quote'),
                            scope=BASES.get(basis), unsure=_str(op['unsure'], 'unsure') if 'unsure' in op else None,
                            supersedes=[]))
        elif k == 'update':
            kind = op.get('kind')
            if kind is not None and kind not in KIND_MAP:
                raise ModelOperationError('kind must be goal/preference/constraint/fact')
            out.append(dict(op='update', target=_str(op['target'], 'target'), value=_str(op['value'], 'value'),
                            src=_src(op['src']), quote=op.get('quote'), kind=KIND_MAP.get(kind),
                            unsure=_str(op['unsure'], 'unsure') if 'unsure' in op else None))
        elif k == 'retract':
            if ('target' in op) == ('about' in op or 'slot' in op) or ('about' in op) != ('slot' in op):
                raise ModelOperationError('retract takes either target, or about + slot')
            out.append(dict(op='retract', target=_str(op['target'], 'target') if 'target' in op else None,
                            about=_str(op['about'], 'about') if 'about' in op else None,
                            slot=_str(op['slot'], 'slot') if 'slot' in op else None, src=_src(op['src']), quote=op.get('quote')))
        else:
            out.append(dict(op='archive', target=_str(op['target'], 'target')))
    return out


LEGACY_ENTRY_KEYS = {'entry_id', 'subject', 'kind', 'slot', 'value', 'assertion_scope', 'status', 'valid_until',
                     'evidence', 'supersedes', 'unknown_reason'}
LEGACY_SCOPE = {'explicit_user_statement': None, 'reported_third_party': None, 'quoted_draft': 'quoted_draft',
                'implicit_inference': 'implicit_inference', 'unknown': 'unknown'}


def _legacy_subject(s):
    if not isinstance(s, dict) or set(s) != {'type', 'entity'} or s['type'] not in ('self', 'other', 'unknown') \
            or not isinstance(s['entity'], str) or not s['entity']:
        raise ModelOperationError('semantic subject shape')
    return 'self' if s['type'] == 'self' else 'unknown' if s['type'] == 'unknown' else s['entity']


def _legacy_evidence(items):
    if not isinstance(items, list) or not items:
        raise ModelOperationError('semantic sources required')
    src, quote = [], None
    for e in items:
        if not isinstance(e, dict) or not set(e) <= {'source_order', 'quote', 'text'} or ('quote' in e and 'text' in e):
            raise ModelOperationError('semantic source shape')
        src.append(e['source_order'])
        q = e.get('quote', e.get('text'))           # declared key alias for the CPU regression of v1 outputs only
        if q is not None:
            if quote is not None:
                raise ModelOperationError('legacy: more than one quote')
            quote = q
    return _src(src), quote


def _parse_legacy(ops):
    """CPU REGRESSION ONLY: the v1 wire of the saved real outputs mapped field-by-field onto the v2 internal form.
    Model entry IDs are only used to resolve references inside the same package; the host assigns the stored IDs."""
    out, local = [], {}
    for op in ops:
        if not isinstance(op, dict) or not isinstance(op.get('op'), str):
            raise ModelOperationError('semantic operation object required')
        if op['op'] == 'upsert':
            if set(op) != {'op', 'entry'} or not isinstance(op['entry'], dict):
                raise ModelOperationError('semantic upsert')
            e = op['entry']
            if set(e) - LEGACY_ENTRY_KEYS:
                raise ModelOperationError('legacy entry keys not allowed: ' + str(sorted(set(e) - LEGACY_ENTRY_KEYS)))
            for key in ('kind', 'slot', 'value', 'assertion_scope', 'status', 'evidence', 'subject'):
                if key not in e:
                    raise ModelOperationError('legacy entry missing ' + key)
            kind = {v: v for v in KIND_MAP.values()}.get(e['kind'])
            if kind is None:
                raise ModelOperationError('kind')
            if e['assertion_scope'] not in LEGACY_SCOPE or e['status'] not in ('active', 'unknown'):
                raise ModelOperationError('legacy scope/status enum')
            if e.get('valid_until') is not None:
                raise ModelOperationError('valid_until is host-only (null)')
            unsure = None
            if e['status'] == 'unknown':
                unsure = _str(e.get('unknown_reason'), 'unknown_reason')     # unknown still needs a real reason
            sup = e.get('supersedes', [])
            if not isinstance(sup, list) or any(not isinstance(p, str) for p in sup):
                raise ModelOperationError('semantic supersedes string list required')
            src, quote = _legacy_evidence(e['evidence'])
            about = _legacy_subject(e['subject'])
            scope = LEGACY_SCOPE[e['assertion_scope']]
            mid = e.get('entry_id')
            if mid is not None:
                if not isinstance(mid, str) or mid in local:
                    raise ModelOperationError('legacy: model entry id missing type or used twice in one package')
                local[mid] = len(out)
            out.append(dict(op='add', about=about, kind=kind, slot=_str(e['slot'], 'slot'), value=_str(e['value'], 'value'),
                            src=src, quote=quote, scope=scope, unsure=unsure,
                            supersedes=[('local', local[p]) if p in local else ('prev', p) for p in sup]))
        elif op['op'] == 'retract':
            if set(op) != {'op', 'entry_id', 'subject', 'slot', 'evidence'}:
                raise ModelOperationError('retract fields')
            src, quote = _legacy_evidence(op['evidence'])
            out.append(dict(op='retract', target=None, about=_legacy_subject(op['subject']), slot=_str(op['slot'], 'slot'),
                            src=src, quote=quote))
        elif op['op'] == 'archive':
            if set(op) != {'op', 'entry_id', 'reason'}:
                raise ModelOperationError('archive fields/reason')
            out.append(dict(op='archive', target=_str(op['entry_id'], 'entry_id')))
        else:
            raise ModelOperationError('unsupported semantic operation')
    return out


def _bind(internal, previous, cutoff, request_sha256, delivered):
    """Internal operations -> one v1 delta for valid_state.apply_delta (host fields filled deterministically)."""
    owner = previous['owner']
    records = {r['order']: r for r in delivered}
    prev = {e['entry_id']: e for e in previous['entries']}
    used_ids = set(prev)
    counter = [len(previous['entries'])]

    def new_id():
        while True:
            counter[0] += 1
            i = f'E{counter[0]}'
            if i not in used_ids:
                used_ids.add(i)
                return i

    def subject(about):
        if about in SELF_WORDS or about == owner:
            return dict(type='self', entity=owner)
        if about == 'unknown':
            return dict(type='unknown', entity='unknown')
        return dict(type='other', entity=about)

    def evidence(src, quote):
        if quote is not None and (not isinstance(quote, str) or not quote):
            raise ModelOperationError('quote must be a non-empty string')
        for o in src:
            if o not in records:
                raise ModelOperationError('model cited an undelivered message')
        hit = None
        if quote is not None:
            counts = {o: records[o]['original_text'].count(quote) for o in src}
            if sum(counts.values()) != 1:
                raise ModelOperationError('exact quote absent or ambiguous')
            hit = next(o for o, n in counts.items() if n == 1)
        bound = []
        for o in src:
            text = records[o]['original_text']
            q = quote if o == hit else text
            a = text.index(q)
            bound.append(dict(source_id=records[o]['source_id'], source_sha256=records[o]['original_text_sha256'],
                              char_start=a, char_end=a + len(q), quote=q))
        return bound, max(src)

    def usable_target(t):
        if t not in prev:
            raise ModelOperationError('target is not a kept item id: ' + t)
        if prev[t]['status'] not in ('active', 'unknown'):
            raise ModelOperationError('target is not usable (withdrawn, superseded or archived)')
        return prev[t]

    seen_targets, ops, local_ids = set(), [], []
    for x in internal:
        if x['op'] in ('update', 'retract', 'archive') and x.get('target') is not None:
            if x['target'] in seen_targets:
                raise ModelOperationError('the same item is targeted twice in one package')
            seen_targets.add(x['target'])
        if x['op'] in ('add', 'update'):
            if x['op'] == 'update':
                old = usable_target(x['target'])
                subj, kind, slot = old['subject'], x['kind'] or old['kind'], old['slot']
                scope = old['assertion_scope']
                sup = [old['entry_id']]
            else:
                subj, kind, slot, sup = subject(x['about']), x['kind'], x['slot'], []
                scope = x['scope'] or ('unknown' if subj['type'] == 'unknown' else
                                       'explicit_user_statement' if subj['type'] == 'self' else 'reported_third_party')
                for ref in x['supersedes']:
                    if ref[0] == 'local':
                        if local_ids[ref[1]] is None:
                            raise ModelOperationError('supersedes must name an added item')
                        sup.append(local_ids[ref[1]])
                    else:
                        usable_target(ref[1]); sup.append(ref[1])
            ev, latest = evidence(x['src'], x['quote'])
            reason = x['unsure'] or HOST_REASON.get(scope) or (HOST_REASON['unknown'] if subj['type'] == 'unknown' else None)
            status = 'unknown' if reason else 'active'
            eid = new_id()
            ops.append(dict(op='upsert', entry=dict(entry_id=eid, subject=subj, speaker='user', kind=kind, slot=slot,
                                                    value=x['value'], assertion_scope=scope, status=status, valid_from=latest,
                                                    valid_until=None, evidence=ev, supersedes=sup, unknown_reason=reason or '')))
            local_ids.append(eid)
        elif x['op'] == 'retract':
            if x['target'] is not None:
                old = usable_target(x['target'])
                subj, slot = old['subject'], old['slot']
            else:
                subj, slot = subject(x['about']), x['slot']
            ev, _ = evidence(x['src'], x['quote'])
            ops.append(dict(op='retract', entry_id=new_id(), subject=subj, slot=slot, evidence=ev))
            local_ids.append(None)
        else:
            usable_target(x['target'])
            ops.append(dict(op='archive', entry_id=x['target'], reason='capacity'))
            local_ids.append(None)
    if len(ops) > MAX_OPS:
        raise ModelOperationError(f'more than {MAX_OPS} operations; nothing is trimmed')
    return VS.parse_writer_delta(json.dumps(dict(operations=ops), ensure_ascii=False), previous, cutoff, request_sha256)


def decode(raw, previous, cutoff, request_sha256, delivered, *, count_tokens, legacy=False):
    """raw model text -> (v1 delta, info). Trusted integrity first (RuntimeError escapes). Every model-caused
    problem becomes ModelParseError / ModelOperationError; the trial transition and the visible-state limits are
    checked here so that the runtime and any replay apply exactly the same rule."""
    verify_writer_sources(previous, delivered, cutoff)
    text, norm = normalize_envelope(raw)
    try:
        body = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ModelParseError(type(exc).__name__ + ': ' + str(exc)[:200]) from exc
    key = 'operations' if legacy else 'ops'
    if not isinstance(body, dict) or set(body) != {key} or not isinstance(body[key], list):
        raise ModelOperationError('envelope must be {"%s": [...]}' % key)
    try:
        internal = (_parse_legacy if legacy else _parse_v2)(body[key])
        delta = _bind(internal, previous, cutoff, request_sha256, delivered)
        records = {r['source_id']: r for r in delivered}
        trial = VS.apply_delta(previous, delta, records)
        if sum(e['status'] in ('active', 'unknown') for e in trial['entries']) > MAX_USABLE:
            raise ModelOperationError('capacity: usable entries over the stated limit')
        render(trial, count_tokens=count_tokens)
    except ModelOperationError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        raise ModelOperationError(type(exc).__name__ + ': ' + str(exc)[:300]) from exc
    return delta, dict(normalization=norm, operations=len(delta['operations']),
                       wire='v1-legacy-regression' if legacy else VERSION)


def mechanism():
    """Identity of the v2 state production + render (bound into a manifest)."""
    from .state_failure import FAILURES
    return dict(codec=VERSION, render=RENDER_VERSION, contract=VS.VERSION, prompt_sha256=digest(WRITER_PROMPT),
                op_keys={k: [sorted(a), sorted(b)] for k, (a, b) in OP_KEYS.items()}, max_ops=MAX_OPS,
                max_usable=MAX_USABLE, budget=VISIBLE_BUDGET, failures=sorted(FAILURES),
                envelope='single complete markdown fence removed; nothing else repaired',
                host_fields=['entry_id', 'tombstone_id', 'source_sha256', 'char_start', 'char_end', 'speaker',
                             'valid_from', 'valid_until', 'supersedes(update)', 'unknown_reason(active)', 'archive_reason'])
