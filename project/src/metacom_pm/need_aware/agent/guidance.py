"""NAA v2.1 behaviour-learning revision (PR #69 fc76a0ee s4.2): offline guidance conditions over ONE natural request.

  H0  G0 + the normal input: R1 view (byte-identical to R0 when the records carry no real metadata)
  H1  H0 + R* source-cited state notes (no action, applicability level or reply)            N/A without notes
  H2  H1 (H0 when the view has no notes) + ONE offline behaviour-guidance segment (must / may / must-not / unknown)
  H3  the H2 messages on the existing 27B teacher (separate backend + approval; optional, never a gate)

Only the evidence turn differs: system, current turns and the request turn are byte-identical across conditions. The
records are rendered whole and first (reader R1); offline segments are appended after them, so guidance never displaces
evidence. Rendering goes through behavior.natural_messages + memory.reader exactly as A's PR #68 compiler does.
Guidance views are fit-side only; H1/H2/H3 messages are never student inputs (training refuses reader.OFFLINE_HEADERS).
"""
from __future__ import annotations

import hashlib
import re
from types import SimpleNamespace

from ..memory import reader as R
from . import behavior as B

VIEWS_PROTOCOL = 'naa-v21-guidance-views-v1'
GUIDANCE_RENDER_VERSION = 'naa-v21-guidance-render-v1'
CONDITIONS = ('H0', 'H1', 'H2', 'H3')
SOURCE_KINDS = ('MemCalib_general', 'implicit_state', 'researcher_verified')
# H1 gives state only: MemCalib applicability labels / ideal usage are answers of the atom task, not states.
LEVEL_LABELS = re.compile(r'\b(Ignore|Bound|Control|u_star|use_level|usage_rubric)\b')
# A's PR #68 compiler labels (v21_pilot_assets.units_of) when a record names no explicit speaker_label.
PR68_SPEAKER = dict(user='current user (synthetic scenario)')
PR68_OTHER = 'released memory record (simulated user; original speaker unknown)'
REQUIRED = ('protocol', 'view_id', 'group_id', 'source_kind', 'source_family', 'owner_id', 'split', 'system', 'query',
            'records', 'state_notes', 'guidance', 'provenance')


class NotApplicable(ValueError):
    """A condition that does not exist for this view (reported in the fixed denominator, never silently dropped)."""


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def units_of(records):
    seen, out = set(), []
    for r in records:
        if r['source_id'] in seen:
            raise ValueError('duplicate source_id ' + r['source_id'])
        seen.add(r['source_id'])
        if r.get('original_text_sha256') not in (None, _sha(r['original_text'])):
            raise ValueError('record text differs from its sha256: ' + r['source_id'])
        label = r.get('speaker_label') or PR68_SPEAKER.get(r.get('speaker'), PR68_OTHER)
        out.append(SimpleNamespace(unit_id=r['source_id'], order=r['order'], speaker_label=label,
                                   original_text=r['original_text'], coordinates=r.get('coordinates') or {},
                                   reported_at=r.get('reported_at'), original_text_sha256=_sha(r['original_text'])))
    return out


def packed(units):
    return R.Packed(tuple(units), tuple(u.unit_id for u in units), (), 0)


def validate_view(v):
    missing = [k for k in REQUIRED if k not in v]
    if missing:
        raise ValueError(f"{v.get('view_id')}: missing {missing}")
    if v['protocol'] != VIEWS_PROTOCOL or v['source_kind'] not in SOURCE_KINDS:
        raise ValueError(v['view_id'] + ': protocol / source_kind')
    if v['split'] != 'fit':
        raise ValueError(v['view_id'] + ': guidance views are fit-side only')
    for text in [v['system'], v['query'], *[m['content'] for m in v.get('current_messages') or []],
                 *[r['original_text'] for r in v['records']]]:
        if any(h in text for h in R.OFFLINE_HEADERS):
            raise ValueError(v['view_id'] + ': an offline header inside the normal input')
    units = units_of(v['records'])
    if v['state_notes']:
        if not units:
            raise ValueError(v['view_id'] + ': state notes need delivered records')
        R.validate_state_notes(units, v['state_notes'])
        bad = [n['text'] for n in v['state_notes'] if LEVEL_LABELS.search(n['text'])]
        if bad:
            raise ValueError(v['view_id'] + ': H1 gives state only, not applicability labels: ' + bad[0][:80])
    R.validate_guidance(units, v['guidance'])
    return units


def _task(v):
    return SimpleNamespace(user_query=v['query'], current_messages=[dict(m) for m in v.get('current_messages') or []])


def normal_messages(v, view='meta'):
    """The student-visible input: R1 ('meta', default) or R0 ('raw'). No offline segment, ever."""
    if view not in ('raw', 'meta'):
        raise ValueError('normal inputs are R0 / R1 only')
    units = units_of(v['records'])
    return B.natural_messages('U0', _task(v), None, packed(units), v['system'], view=view)


def condition_messages(v, cond):
    units = validate_view(v)
    if cond == 'H0':
        return normal_messages(v, 'meta')
    if cond == 'H1':
        if not v['state_notes']:
            raise NotApplicable('H1 N/A: no source-distinguishable state for this view')
        return B.natural_messages('U0', _task(v), None, packed(units), v['system'], view='rstar', notes=v['state_notes'])
    if cond in ('H2', 'H3'):
        base = condition_messages(v, 'H1') if v['state_notes'] else normal_messages(v, 'meta')
        base[-2] = dict(base[-2], content=base[-2]['content'] + '\n\n' + R.render_guidance(units, v['guidance']))
        return base
    raise ValueError('unknown guidance condition ' + cond)


def segments(v):
    """Rendered evidence-turn pieces for token accounting: R0 / R1 evidence, R* notes suffix, guidance segment."""
    units = validate_view(v)
    r0, r1 = R.render(units, 'raw'), R.render(units, 'meta')
    notes = R.render(units, 'rstar', v['state_notes'])[len(r1):] if v['state_notes'] else ''
    return dict(raw=r0, meta=r1, notes=notes, guidance=R.render_guidance(units, v['guidance']),
                r1_equals_r0=r0 == r1, metadata_coverage=R.metadata_coverage(units))


def assert_nested(v, msgs):
    """H0 -> H1 -> H2 differ only by suffixes of the evidence turn; every other turn is byte-identical."""
    order = [c for c in ('H0', 'H1', 'H2') if c in msgs]
    for a, b in zip(order, order[1:]):
        x, y = msgs[a], msgs[b]
        if len(x) != len(y) or any(p != q for i, (p, q) in enumerate(zip(x, y)) if i != len(x) - 2):
            raise ValueError(v['view_id'] + f': {a}/{b} differ outside the evidence turn')
        if not y[-2]['content'].startswith(x[-2]['content']):
            raise ValueError(v['view_id'] + f': {b} does not extend the {a} evidence turn')
    if any(h in m['content'] for m in msgs['H0'] for h in R.OFFLINE_HEADERS):
        raise ValueError(v['view_id'] + ': H0 carries an offline segment')
