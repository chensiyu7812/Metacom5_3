"""Assessment: a thin, versioned facade over the existing short-line state extraction (state.parse_extraction).

What it adds to the old path (journal plan PR120, Assessment_Implementation_Spec section 4-8):
  * Observation: the exact input of one assessment call -- phase, task, owner, current request, the RECENT visible
    turns (now citable as R1..Rk), the delivered evidence units (H1..Hn), scope digest. The HOST computes
    observation_sha; the model never sees or writes it. Any change of query / recent / evidence text / roles / scope /
    phase changes the identity.
  * Envelope: the parsed state is bound to that observation; consuming it under another observation raises
    StaleAssessment (no "looks similar" cache hit).
  * strict parsing (state.parse_extraction(strict=True)): a citation that does not bind is not evidence -> the claim /
    hard constraint is dropped (receipt), never silently downgraded; truncation -> fallback (unchanged).
  * applicability roles per delivered unit for the CURRENT request (constrain / contextualize / background / defer /
    none / unknown), derived by the host from the bound state -- separate from the claim validity enum.
  * render 'a1': the Generator sees goal, needs (with their epistemic status), constraints, gaps and claims; v2 never
    rendered NEED/affect at all (parsed, never consumed).
  * consumption trace: which assessed fields reached which consumer (final prompt, skill query, guidance).
Host verifies identity / labels / quotes / budget; the MODEL's semantic judgement is NOT verified here (no claim
that a bound quote entails the interpretation). Mock outputs prove plumbing only."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib

from ..data.contracts import digest
from . import state as S

ASSESSMENT_VERSION = 'nac-assessment-a1'
PHASES = ('pre_retrieval', 'post_retrieval', 'post_expansion')

ASSESS_SYSTEM = (
    'You assess the current situation for an AI companion before it answers. You do not answer the user. Read the '
    'recent turns, the quoted earlier records and the current request, then write only lines in the format below, '
    'nothing else. The note is for the companion and is never shown to the user.')

ASSESS_RULES = (
    'How to judge:\n'
    '- Infer the user\'s current task from the visible request and recent dialogue.\n'
    '- Separate what is observed or reported from your interpretation.\n'
    '- Attribute statements to the correct person and issue; quoted or drafted first-person text is not automatically '
    'self-report.\n'
    '- Treat emotions, personal appraisal, requested interaction style, and support needs as different quantities.\n'
    '- Use exact evidence for claims and constraints. A bound quote is necessary but does not make an unsupported '
    'interpretation true.\n'
    '- Keep unknown when the evidence does not decide between plausible interpretations.\n'
    '- Do not treat an assistant suggestion as user acceptance, an intention as completion, or a self-reported change '
    'as a causal treatment effect.\n'
    '- Do not erase persistent information merely because the current turn omits it.\n'
    '- Distinguish correction, change over time, local exception, and withdrawal of permission.\n'
    '- Only report gaps that could change the next useful action.\n'
    '- Ordinary conversation and practical tasks need not be converted into emotional support.\n'
    '- If nothing beyond the request itself is needed, a single GOAL line and NEED: ordinary is a complete answer.')

ASSESS_FORMAT = S.EXTRACT_FORMAT.replace(
    'Rules: <label> is a record label such as H3, or NOW for the current request.',
    'Rules: <label> is a record label such as H3, a recent-turn label such as R2, or NOW for the current request.'
).replace('NEED: <ordinary|emotional_listening|clarify|cognitive_analysis|practical_help|continuity|mixed|unknown> | '
          '<short reason>',
          'NEED: <ordinary|emotional_listening|clarify|cognitive_analysis|practical_help|continuity|mixed|unknown> | '
          '<explicit|inferred> | <short reason>   (one line per need; none, one or several)')

ROLES = ('constrain', 'contextualize', 'background', 'defer', 'none', 'unknown')


class StaleAssessment(RuntimeError):
    """An assessment envelope consumed under a different observation."""


@dataclass(frozen=True)
class RecentUnit:
    """A visible recent turn as a citable source (R label). Not long-term memory; never 'delivered evidence'."""
    unit_id: str
    order: int
    original_text: str
    is_current_user: bool
    speaker_label: str

    @property
    def original_text_sha256(self):
        return hashlib.sha256(self.original_text.encode()).hexdigest()


def recent_units(task_id, recent, units=()):
    """recent chat messages -> (citable RecentUnits, dedupe record). A recent turn whose exact text is already a
    delivered unit of the same speaker keeps ONE identity (the H unit); the R copy is not created."""
    have = {(' '.join(u.original_text.split()), bool(u.is_current_user)) for u in units}
    out, dup = [], []
    for i, m in enumerate(recent or []):
        if m.get('role') not in ('user', 'assistant'):
            continue
        txt = m.get('content') or ''
        key = (' '.join(txt.split()), m['role'] == 'user')
        if key in have:
            dup.append(i); continue
        out.append(RecentUnit(unit_id=f'{task_id}:recent:{i}', order=-(len(recent) - i), original_text=txt,
                              is_current_user=m['role'] == 'user',
                              speaker_label='current user' if m['role'] == 'user' else 'assistant (you, earlier)'))
    return out, dict(recent_turns=len(recent or []), deduplicated_with_evidence=dup)


@dataclass
class Observation:
    phase: str
    task_id: str
    owner_id: str
    query: str
    recent: list                 # RecentUnit
    units: list                  # delivered evidence units (H labels)
    refs: dict                   # unit_id -> H label (stable across expansion)
    scope_sha: str = ''
    dedupe: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.phase not in PHASES:
            raise ValueError('unknown assessment phase: ' + self.phase)

    @property
    def all_refs(self):
        r = dict(self.refs)
        for i, u in enumerate(self.recent):
            r[u.unit_id] = f'R{i + 1}'
        return r

    def identity(self):
        return dict(version=ASSESSMENT_VERSION, phase=self.phase, task_id=self.task_id, owner_id=self.owner_id,
                    query_sha256=hashlib.sha256(self.query.encode()).hexdigest(),
                    recent=[(u.unit_id, int(u.is_current_user), u.original_text_sha256) for u in self.recent],
                    units=sorted((u.unit_id, self.refs.get(u.unit_id), u.original_text_sha256,
                                  int(bool(u.is_current_user))) for u in self.units),
                    scope_sha=self.scope_sha)

    def sha(self):
        return digest(self.identity())


def observe(ctx, units, refs, phase):
    rec, dedupe = recent_units(ctx.task_id, ctx.recent, units)
    return Observation(phase=phase, task_id=ctx.task_id, owner_id=ctx.owner_id, query=ctx.query, recent=rec,
                       units=list(units), refs=dict(refs), scope_sha=digest(ctx.scope or {}), dedupe=dedupe)


def recent_block(obs):
    if not obs.recent:
        return 'No recent turns.'
    lines = ['Recent turns of this conversation (oldest first):']
    for i, u in enumerate(obs.recent):
        lines.append(f"[R{i + 1}] ({u.speaker_label}) {' '.join(u.original_text.split())}")
    return '\n'.join(lines)


def messages(obs, records_text, *, system_prompt=None):
    """The assessment request. The SAME verbatim records block the Generator receives; recent turns as labelled
    lines (citable) instead of chat turns."""
    user = '\n\n'.join([recent_block(obs), records_text or 'No earlier conversation records are provided.',
                        'Current request (label NOW):\n' + obs.query, ASSESS_RULES, ASSESS_FORMAT])
    return [dict(role='system', content=(system_prompt + '\n\n' if system_prompt else '') + ASSESS_SYSTEM),
            dict(role='user', content=user)]


@dataclass
class Envelope:
    observation_sha: str
    phase: str
    state: dict
    receipt: dict
    consumed: list = field(default_factory=list)

    def require(self, obs):
        if obs.sha() != self.observation_sha:
            raise StaleAssessment('assessment bound to %s consumed under %s' % (self.observation_sha[:12], obs.sha()[:12]))
        return self.state

    def consume(self, consumer, fields):
        self.consumed.append(dict(consumer=consumer, fields=sorted(set(fields))))


def parse(text, obs, *, finish_reason='eos', model_id='unknown'):
    """Strict parse bound to one observation -> Envelope. Labels: H (delivered), R (recent), NOW."""
    sha = obs.sha()
    st, rec = S.parse_extraction(text, obs.all_refs, list(obs.units) + list(obs.recent), obs.query,
                                 finish_reason=finish_reason, model_id=model_id, task_id=obs.task_id,
                                 observation_sha=sha, strict=True)
    return Envelope(observation_sha=sha, phase=obs.phase, state=st, receipt=rec)


# ------------------------------------------------------------------ host-derived evidence roles (applicability a1)
def evidence_roles(state, units):
    """unit_id -> role for the CURRENT request, from the bound state only (no gold, no norm):
      none          revoked by the user (withheld upstream)
      constrain     cited by an active hard constraint
      contextualize cited by an active explicit/now claim
      background    cited only by reported / historical / superseded claims
      defer         cited only by unresolved or inferred/unknown claims
      unknown       delivered but not cited by the assessment (relevance not judged)"""
    roles = {u.unit_id: 'unknown' for u in units}
    rank = {r: i for i, r in enumerate(('none', 'constrain', 'contextualize', 'background', 'defer', 'unknown'))}

    def put(uid, role):
        if uid in roles and rank[role] < rank[roles[uid]]:
            roles[uid] = role
    for c in (state or {}).get('claims', []):
        revoke = c['validity'] == 'revoked' or any(r.get('kind') == 'revokes' for r in c['relations'])
        for r in c['relations']:
            if r.get('kind') == 'revokes' and r.get('target'):
                put(r['target'], 'none')
        if revoke:
            continue
        kind = c.get('kind') or S.claim_kind(c['attribute'])
        for uid in c['source_ids']:
            if c['validity'] == 'unresolved' or c['assertion_kind'] in ('inferred', 'unknown'):
                put(uid, 'defer')
            elif kind == 'constraint' and c['validity'] in ('active', 'local_exception'):
                put(uid, 'constrain')
            elif c['validity'] == 'active' and c['assertion_kind'] == 'explicit':
                put(uid, 'contextualize')
            else:
                put(uid, 'background')
    return roles


# ------------------------------------------------------------------ rendering a1 (consumed fields are traced)
NEED_TEXT = dict(ordinary='an ordinary reply (no special support)', emotional_listening='to be listened to',
                 clarify='a clarifying exchange', cognitive_analysis='help thinking it through',
                 practical_help='practical help', continuity='continuity with earlier conversations',
                 mixed='more than one kind of help')


def render(st, receipt, refs, *, max_lines=12):
    """state (merged, assessed) + parse receipt -> (text or None, consumed field names). v2 lines + needs with their
    explicit/inferred status; affect/readiness only when the assessment states them (no default psychological
    profile)."""
    if st is None or st.get('parser_status') == 'fallback_raw':
        return None, []
    lines, _ = S.render_lines(st, refs, max_lines=max_lines)
    used = set()
    f = st['fast']
    if f['goal'] != 'unknown':
        used.add('goal')
    if f['constraints']:
        used.add('constraints')
    if f['gaps']:
        used.add('gaps')
    if st['claims']:
        used.add('claims')
    status = {n: s for n, s, _ in (receipt or {}).get('need_reasons') or []}
    extra = []
    needs = [n for n in f['need'] if n != 'unknown']
    if needs:
        txt = ', '.join(NEED_TEXT.get(n, n) for n in needs)
        explicit = all(status.get(n) == 'explicit' for n in needs)
        extra.append(('- The user asked for: ' if explicit else '- Possibly wants (a guess, check it lightly): ') + txt)
        used.add('need')
    if f['affect'] not in ('unknown', ''):
        extra.append('- Possible feeling (an interpretation, not a fact): ' + S._clip(f['affect'], 120))
        used.add('affect')
    if f['readiness'] not in ('unknown', '', 'not_applicable', 'n/a'):
        extra.append('- Readiness for action (an interpretation): ' + S._clip(f['readiness'], 120))
        used.add('readiness')
    out = (lines[:1] + extra + lines[1:]) if lines and lines[0].startswith('- What the user wants now') else extra + lines
    out = out[:max_lines + len(extra)]
    return (S.STATE_HEADER + '\n' + '\n'.join(out) if out else None), sorted(used)


def guidance(st):
    """Behaviour guidance from the assessed state (appended to the fixed L1 guidance). Traced."""
    if st is None or st.get('parser_status') == 'fallback_raw':
        return [], []
    f = st['fast']
    g, used = [], set()
    if f['gaps']:
        g.append('If one of the "still unknown" details would change what helps, ask one short question about it; '
                 'otherwise answer directly.')
        used.add('gaps')
    else:
        g.append('Nothing essential is missing: answer directly, without extra questions.')
    if f['need'] and set(f['need']) <= {'ordinary', 'practical_help', 'unknown'}:
        g.append('Do not turn this into emotional support unless the user asks for it.')
        used.add('need')
    for c in f['constraints']:
        g.append('Do not suggest anything that conflicts with: ' + c)
        used.add('constraints')
    return list(dict.fromkeys(g))[:5], sorted(used)


def skill_query_terms(st):
    """Assessment fields used to query the skill library (goal + needs), traced; empty when unusable."""
    if st is None or st.get('parser_status') == 'fallback_raw':
        return '', []
    f = st['fast']
    parts, used = [], []
    if f['goal'] != 'unknown':
        parts.append(f['goal']); used.append('goal')
    needs = [n for n in f['need'] if n not in ('unknown', 'ordinary')]
    if needs:
        parts.append(' '.join(n.replace('_', ' ') for n in needs)); used.append('need')
    return '\n'.join(parts), used


# ------------------------------------------------------------------ a2 (NAC v1.2 B2): new version, a1 above unchanged
# Fixes (a1 behaviour kept for replay):
#  1 NEED mixes user need, task domain and system policy -> split into requested_mode (explicit only), hypotheses
#    (inferred), task_domain; 'clarify' is a Policy action, never a user need (dropped, logged).
#  2 gaps == [] is "none reported", not "nothing essential missing": no direct-answer directive is ever derived from it;
#    a partial parse means "not assessed".
#  3 need 'unknown' (or only inferred practical) never licenses "do not turn this into emotional support".
#  4 semantic conflicts: revision.py (relation model + host guards) instead of subject+topic+scope cues.
#  5 consumption_check: high-impact state (constraints, local exceptions, withdrawn/revoked, unresolved conflicts)
#    must actually reach the consumer text; misses are reported.
ASSESSMENT_VERSION_A2 = 'nac-assessment-a2'
ASSESSMENT_VERSIONS = ('a1', 'a2')
DOMAIN = dict(ordinary='ordinary_conversation', practical_help='practical_task', emotional_listening='emotional',
              cognitive_analysis='reflection', continuity='continuity', mixed='mixed')
MODE = dict(emotional_listening='to be listened to', practical_help='practical help or advice',
            cognitive_analysis='help thinking it through', continuity='continuity with earlier conversations')
POLICY_ONLY = ('clarify',)


def need_view(st, receipt):
    """-> dict(requested_mode, hypotheses, task_domain, policy_hints_dropped, unknown). requested_mode only from
    NEED lines the parser marked explicit; inferred ones stay hypotheses; 'unknown' is kept as unknown."""
    f = (st or {}).get('fast', {})
    status = {n: s for n, s, _ in (receipt or {}).get('need_reasons') or []}
    needs = list(f.get('need') or [])
    out = dict(requested_mode=[], hypotheses=[], task_domain=[], policy_hints_dropped=[], unknown='unknown' in needs or not needs)
    for n in needs:
        if n == 'unknown':
            continue
        if n in POLICY_ONLY:
            out['policy_hints_dropped'].append(n)
            continue
        out['task_domain'].append(DOMAIN.get(n, n))
        if n in MODE:
            (out['requested_mode'] if status.get(n) == 'explicit' else out['hypotheses']).append(n)
    return out


def gap_status(st):
    """'reported' | 'none_reported' | 'not_assessed'. There is no 'complete': an empty gap list is not evidence that
    nothing essential is missing."""
    if st is None or st.get('parser_status') == 'fallback_raw':
        return 'not_assessed'
    if st['fast'].get('gaps'):
        return 'reported'
    return 'none_reported' if st.get('parser_status') == 'ok' else 'not_assessed'


def render_a2(st, receipt, refs, *, max_lines=12):
    if st is None or st.get('parser_status') == 'fallback_raw':
        return None, []
    lines, _ = S.render_lines(st, refs, max_lines=max_lines)
    f, used, extra = st['fast'], set(), []
    for k, cond in (('goal', f['goal'] != 'unknown'), ('constraints', bool(f['constraints'])), ('gaps', bool(f['gaps'])),
                    ('claims', bool(st['claims']))):
        if cond:
            used.add(k)
    nv = need_view(st, receipt)
    if nv['requested_mode']:
        extra.append('- The user asked for: ' + ', '.join(MODE[n] for n in nv['requested_mode']))
        used.add('need')
    if nv['hypotheses']:
        extra.append('- Possibly wants (a guess, check it lightly): ' + ', '.join(MODE[n] for n in nv['hypotheses']))
        used.add('need')
    if f['affect'] not in ('unknown', ''):
        extra.append('- Possible feeling (an interpretation, not a fact): ' + S._clip(f['affect'], 120)); used.add('affect')
    if f['readiness'] not in ('unknown', '', 'not_applicable', 'n/a'):
        extra.append('- Readiness for action (an interpretation): ' + S._clip(f['readiness'], 120)); used.add('readiness')
    out = (lines[:1] + extra + lines[1:]) if lines and lines[0].startswith('- What the user wants now') else extra + lines
    out = out[:max_lines + len(extra)]
    return (S.STATE_HEADER + '\n' + '\n'.join(out) if out else None), sorted(used)


def guidance_a2(st, receipt=None):
    """Information for the Policy, not a decision: no 'answer directly' from an empty gap list, no emotional-support
    exclusion from an unknown or inferred need."""
    if st is None or st.get('parser_status') == 'fallback_raw':
        return [], []
    f, g, used = st['fast'], [], set()
    if gap_status(st) == 'reported':
        g.append('Some details are still unknown. Ask about one only if its answer would change what helps; otherwise '
                 'help with what does not depend on it.')
        used.add('gaps')
    nv = need_view(st, receipt)
    if 'practical_help' in nv['requested_mode'] and 'emotional_listening' not in nv['requested_mode'] + nv['hypotheses']:
        g.append('The user asked for practical help; do not turn this into emotional support unless the user asks for it.')
        used.add('need')
    for c in f['constraints']:
        g.append('Do not suggest anything that conflicts with: ' + c); used.add('constraints')
    return list(dict.fromkeys(g))[:5], sorted(used)


def render_v(version, st, receipt, refs):
    if version not in ASSESSMENT_VERSIONS:
        raise ValueError('assessment version')
    return render(st, receipt, refs) if version == 'a1' else render_a2(st, receipt, refs)


def guidance_v(version, st, receipt=None):
    if version not in ASSESSMENT_VERSIONS:
        raise ValueError('assessment version')
    return guidance(st) if version == 'a1' else guidance_a2(st, receipt)


def consumption_check(st, consumer_text):
    """High-impact state that exists but did not reach the consumer text -> {'missing': [...], 'checked': n}.
    Checks verbatim presence of constraint text and of claim values that are local exceptions, withdrawn / revoked or
    in unresolved conflict (these change what is acceptable). Presence is necessary, not sufficient, for correct use."""
    text = (consumer_text or '').lower()
    items = [('constraint', c) for c in (st or {}).get('fast', {}).get('constraints', [])]
    for c in (st or {}).get('claims', []):
        if c.get('validity') in ('local_exception', 'withdrawn', 'revoked', 'unresolved'):
            items.append((c['validity'], S._clip(c.get('value') or '', 60)))
    missing = [dict(kind=k, value=v) for k, v in items if v and S._ws(v).lower()[:40] not in text]
    return dict(checked=len(items), missing=missing)
