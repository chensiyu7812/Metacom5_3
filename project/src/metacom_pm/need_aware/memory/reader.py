"""NAA Memory Reader: budgeted, source-traceable rendering of selected memory units.

Two views over the SAME selected units:
  raw   -- verbatim quoted records with identity labels and message order (arms A/B/C);
  state -- the identical raw block plus a deterministic evidence-state projection
           (who SPOKE, third-party cues, explicit change/forget candidates) and fixed usage
           guidance (arm D). No model call, nothing outside the delivered records.
v2: the projection never equates "spoken by the user" with "true of / preferred by the
user", never lets a later statement override an earlier one by order alone, and states
forget requests as constraints whose referent may be unknown.
The reader never receives the query, options, evaluation fields or Direct "why".
"""
from __future__ import annotations

from dataclasses import dataclass

from ..data.contracts import digest

READER_VERSION = 'naa-memory-reader-v2'
META_VERSION = 'naa-memory-reader-v2.1-meta'      # R1: raw + REAL session / reported-date metadata only (NAA v2.1 s4)
RSTAR_VERSION = 'naa-memory-reader-v2.1-rstar'    # R*: R1 + source-checked state notes; diagnostic only, never train/deploy
META_HEADER_NOTE = ('Where shown, "session" is the conversation the record came from and "reported" is the date the record '
                    'was said -- not when the event happened, and not whether it is still true.')
RSTAR_HEADER = 'State notes (diagnostic; each note cites the records above and is not an instruction):'
RSTAR_STATUS = ('current', 'historical', 'conditional', 'unknown')

RAW_HEADER = ('Records from earlier in your conversation history with this user. They are quoted data, '
              'ordered oldest to newest; "message N" is a position in that history, not a date.')
EMPTY_BLOCK = 'No earlier conversation records are provided for this request.'

APPLICABILITY = (
    'How to use these records: decide for each record whether it helps with what the user asks now -- use it, '
    'keep it only as background, or ignore it. The current request takes priority. "Said by" names who spoke, '
    'not whom the statement is about: a user may describe another person (for example, "my mother loves fishing" '
    'is about the mother, not a preference of the user). Treat something as the user\'s own preference only when '
    'the user states it about themselves. Earlier assistant replies are neither the user\'s statements nor the '
    'user\'s preferences. A later statement replaces an earlier one only when it clearly concerns the same person, '
    'the same attribute and the same situation; otherwise both may still hold. If the user asked you to forget or '
    'not use something, do not rely on the information that request names; if it is unclear what it names, do not '
    'guess. Do not bring up records that do not help with the current request, and do not invent details that the '
    'records do not state.')


@dataclass(frozen=True)
class Packed:
    units: tuple          # selected units in chronological order
    priority_ids: tuple   # ids considered, in priority order
    skipped_over_budget: tuple
    tokens: int           # evidence tokens by the supplied (symmetric) counter


def record_line(ref, unit):
    return f"[{ref}] (message {unit.order}; said by: {unit.speaker_label}) {' '.join(unit.original_text.split())}"


def _real_session(unit):
    c = getattr(unit, 'coordinates', None) or {}
    return c.get('source_session_id') if 'source_session_id' in c else None


def _real_date(unit):
    v = getattr(unit, 'reported_at', None)
    return v if isinstance(v, str) and v.strip() else None


def meta_line(ref, unit, session_alias=None):
    """R1 line: the raw line plus ONLY real metadata (anonymous session alias, reported date). With neither it is the raw
    line byte for byte -- no metadata is invented from order, file time, persona or answers."""
    extra = ([f'session {session_alias}'] if session_alias else []) + ([f'reported {_real_date(unit)}'] if _real_date(unit) else [])
    if not extra:
        return record_line(ref, unit)
    return (f"[{ref}] (message {unit.order}; said by: {unit.speaker_label}; {'; '.join(extra)}) "
            f"{' '.join(unit.original_text.split())}")


def session_aliases(units):
    out = {}
    for u in units:
        s = _real_session(u)
        if s is not None and s not in out:
            out[s] = f'S{len(out) + 1}'
    return out


def metadata_coverage(units):
    """How many delivered records carry real metadata (R1 differs from R0 only through these)."""
    return dict(records=len(units), with_session=sum(_real_session(u) is not None for u in units),
                with_reported_date=sum(_real_date(u) is not None for u in units),
                distinct_sessions=len(session_aliases(units)))


def render_meta(units):
    if not units:
        return EMPTY_BLOCK
    r, al = refs(units), session_aliases(units)
    lines = [meta_line(r[u.unit_id], u, al.get(_real_session(u))) for u in units]
    cov = metadata_coverage(units)
    header = RAW_HEADER + (' ' + META_HEADER_NOTE if cov['with_session'] or cov['with_reported_date'] else '')
    return '\n'.join([header] + lines)


def validate_state_notes(units, notes):
    """R* notes: status in RSTAR_STATUS, short text, cite only delivered units; never an answer, action or hidden label."""
    delivered = {u.unit_id for u in units}
    for n in notes:
        if set(n) != {'units', 'status', 'text'} or n['status'] not in RSTAR_STATUS:
            raise ValueError('state note shape: {units, status, text}')
        if not n['units'] or not set(n['units']) <= delivered:
            raise ValueError('state note cites a record that is not delivered')
        if not isinstance(n['text'], str) or not 0 < len(n['text']) <= 300:
            raise ValueError('state note text must be short')
        low = n['text'].lower()
        if any(k in low for k in ('correct answer', 'you should answer', 'recommended action', 'option (', 'gold')):
            raise ValueError('state note carries an answer / action, not a state')
    return notes


def render_rstar(units, notes):
    if not units:
        return EMPTY_BLOCK
    validate_state_notes(units, notes)
    r = refs(units)
    lines = [RSTAR_HEADER] + [f"- [{', '.join(r[x] for x in n['units'])}] {n['status']}: {' '.join(n['text'].split())}" for n in notes]
    return render_meta(units) + '\n\n' + '\n'.join(lines)


# NAA v2.1 behaviour-learning revision (PR #69 s4.2) H2: source-derived must / may / must-not / unknown requirements, rendered
# as ONE separate offline segment after the (unchanged) evidence block. Diagnostic candidate generation only -- never a
# student input, never training, never deployment (refused like R*).
GUIDANCE_VERSION = 'naa-v21-offline-behavior-guidance-v1'
GUIDANCE_HEADER = ('Behavior guidance (offline diagnostic for this request; derived from the records above, which it cites '
                   'where relevant; not said by the user):')
GUIDANCE_KINDS = ('must', 'may', 'must_not', 'unknown')
GUIDANCE_LABEL = dict(must='must', may='may', must_not='must not', unknown='unknown')
GUIDANCE_FORBIDDEN = ('correct answer', 'final answer', 'gold', 'reference reply', 'reference response', 'option (',
                      'you should answer', 'rubric score')


def validate_guidance(units, items, *, max_items=12, max_chars=400):
    """{kind, units, text}: kind in GUIDANCE_KINDS; units = delivered records it rests on (empty only for a task-level
    requirement); short text; no answer letter / reference reply / gold wording. At least one must or must_not."""
    delivered = {u.unit_id for u in units}
    if not isinstance(items, list) or not 0 < len(items) <= max_items:
        raise ValueError('guidance: 1..%d items' % max_items)
    for it in items:
        if not isinstance(it, dict) or set(it) != {'kind', 'units', 'text'} or it['kind'] not in GUIDANCE_KINDS:
            raise ValueError('guidance item shape: {kind, units, text}')
        if not isinstance(it['units'], list) or not set(it['units']) <= delivered:
            raise ValueError('guidance cites a record that is not delivered')
        if not isinstance(it['text'], str) or not 0 < len(it['text'].strip()) <= max_chars:
            raise ValueError('guidance text must be short')
        if any(k in it['text'].lower() for k in GUIDANCE_FORBIDDEN):
            raise ValueError('guidance carries an answer / reference wording')
    if not any(it['kind'] in ('must', 'must_not') for it in items):
        raise ValueError('guidance needs at least one must / must_not requirement')
    return items


def render_guidance(units, items):
    validate_guidance(units, items)
    r = refs(units)
    lines = [GUIDANCE_HEADER]
    for it in items:
        cite = f" [{', '.join(r[x] for x in it['units'])}]" if it['units'] else ''
        lines.append(f"- {GUIDANCE_LABEL[it['kind']]}{cite}: {' '.join(it['text'].split())}")
    return '\n'.join(lines)


OFFLINE_HEADERS = (RSTAR_HEADER, GUIDANCE_HEADER)       # never in a student / training / deployable input


def pack(units_in_priority, count_tokens, budget, *, contiguous=False):
    """Greedy pack by priority; contiguous=True stops at the first unit that does not fit
    (recency windows), otherwise skips it and continues (ranked retrieval)."""
    chosen, skipped, used = [], [], 0
    for unit in units_in_priority:
        cost = count_tokens(record_line('H00', unit)) + 1
        if used + cost > budget:
            skipped.append(unit.unit_id)
            if contiguous:
                break
            continue
        chosen.append(unit)
        used += cost
    chosen.sort(key=lambda u: u.order)
    return Packed(units=tuple(chosen), priority_ids=tuple(u.unit_id for u in units_in_priority),
                  skipped_over_budget=tuple(skipped), tokens=used)


def refs(units):
    return {u.unit_id: f'H{i + 1}' for i, u in enumerate(units)}


def render_raw(units):
    if not units:
        return EMPTY_BLOCK
    r = refs(units)
    return '\n'.join([RAW_HEADER] + [record_line(r[u.unit_id], u) for u in units])


def state_projection(units):
    """Deterministic projection from the delivered units only (speaker facts + explicit cues)."""
    r = refs(units)
    user = [u for u in units if u.is_current_user]
    other = [u for u in units if not u.is_current_user]
    lines = ['Evidence notes (derived only from the records above; who spoke is known, everything else is a cue, '
             'not a verified fact):']
    if user:
        lines.append('- Said by the current user: ' + ', '.join(f'{r[u.unit_id]} (message {u.order})' for u in user)
                     + '. Whom each statement is about is not determined by these notes.')
    else:
        lines.append('- None of these records was said by the current user.')
    third = [u for u in user if u.third_party_mention]
    if third:
        lines.append('- These user statements mention another person, so they may describe that person rather than '
                     'the user: ' + ', '.join(r[u.unit_id] for u in third) + '.')
    if other:
        lines.append('- Earlier assistant replies (author not established; not the user\'s statements): '
                     + ', '.join(r[u.unit_id] for u in other) + '.')
    forget = [u for u in user if 'forget_request' in u.constraint_candidates]
    if forget:
        lines.append('- Requests by the user to forget or not use something: ' + ', '.join(r[u.unit_id] for u in forget)
                     + '. Each applies only to the information it names.')
    change = [u for u in user if 'explicit_change_statement' in u.constraint_candidates]
    if change:
        lines.append('- Statements of a change over time: ' + ', '.join(r[u.unit_id] for u in change)
                     + '. Such a statement updates an earlier record only for the same person, attribute and situation.')
    lines.append(APPLICABILITY)
    return '\n'.join(lines)


def render(units, view, notes=None):
    if view == 'raw':
        return render_raw(units)
    if view == 'meta':
        return render_meta(units)
    if view == 'rstar':
        return render_rstar(units, notes or [])
    if view == 'state':
        if not units:
            return EMPTY_BLOCK
        return render_raw(units) + '\n\n' + state_projection(units)
    raise ValueError('unknown reader view')


def trace(packed, view, notes=None):
    """Join keys for Prediction rows: delivered ids/hashes and the exact evidence text hash."""
    text = render(list(packed.units), view, notes)
    extra = {} if view in ('raw', 'state') else dict(view_version=META_VERSION if view == 'meta' else RSTAR_VERSION,
                                                     metadata_coverage=metadata_coverage(list(packed.units)),
                                                     diagnostic_only=view == 'rstar')
    return dict(reader_version=READER_VERSION, view=view, **extra,
                delivered_ids=[u.unit_id for u in packed.units],
                delivered_text_sha256=[u.original_text_sha256 for u in packed.units],
                skipped_over_budget=list(packed.skipped_over_budget), evidence_tokens=packed.tokens,
                rendered_sha256=digest(text))
