"""Behavior Policy (NAC v1.2 integration B2 / B6): propose and judge CONCRETE plans against the current state.

Objects (B6): z = the bound user state (claims, shown with local labels S<n>); a concrete plan a_j (actor + content);
C_jk = status of a condition plan j needs: satisfied | violated | unknown, tied to a state note S<n> or NOW or nothing;
Y_j = fits (yes | no | conditional) in this situation; the mode of the reply (direct | conditional | ask | none).
H (help quality) is NOT judged here; it is measured on the reply.

The model proposes and judges (semantic); the host enforces only consequences it can verify:
  H1 a plan whose condition is marked violated against a RELIABLE hard constraint (an active, user-said constraint
     note, or a CONSTRAINT line) cannot be chosen; no other support compensates a violated necessary condition;
  H2 a plan with a necessary condition marked unknown is at most 'conditional' (never asserted as fitting);
  H3 a CHOOSE of a plan the host refused falls back to the first remaining 'yes', else the first 'conditional', else
     the model's question if it wrote one, else 'none' (answer without a concrete plan);
  H4 unknown never triggers a question by itself: 'ask' happens only when the model chose it.
Hard constraints, soft preferences, expressed emotions and stated needs are kept apart: only constraint notes and
CONSTRAINT lines are hard; a preference / feeling note can make a plan 'conditional' through the model's judgment,
never a host refusal. A dependency scorer (dependency.py) may re-score the candidates; its output is recorded and,
only in scorer_mode='gate', used as an extra refusal -- the default is record-only (no unproven gate)."""
from __future__ import annotations

import re

from . import state as S

POLICY_VERSION = 'nac-policy-v1'
ACTORS = ('assistant', 'user', 'third_party')
COND = ('satisfied', 'violated', 'unknown')
FITS = ('yes', 'no', 'conditional')
MODES = ('direct', 'conditional', 'ask', 'none')
MAX_PLANS = 3

SYSTEM = ('You plan the next reply of an AI companion. You do not write the reply. Propose concrete things the reply '
          'could do or suggest, judge whether each fits what is known now, and choose. Write only lines in the format '
          'below.')
FORMAT = (
    'Lines (at most 3 plans; P<n> numbers your plans):\n'
    'PLAN P<n>: <assistant|user|third_party> | <one concrete thing the reply would do or suggest>\n'
    'NEEDS P<n>: <S<m> or NOW or none> | <satisfied|violated|unknown> | <what must hold for this plan to fit>\n'
    'FITS P<n>: <yes|no|conditional> | <short reason>\n'
    'CHOOSE: P<n> | <direct|conditional>      or      CHOOSE: ask | <one short question>      or      '
    'CHOOSE: none | <why no concrete plan is needed>\n'
    'Rules: judge the concrete plan, not its general type. A plan that breaks a stated limit does not fit, however '
    'helpful it would otherwise be. If something it needs is unknown, it is at most conditional: offer it with its '
    'condition, choose another plan, or ask -- asking is not required just because something is unknown. A '
    'preference or a feeling is not a hard limit. Ordinary conversation may need no plan at all.')


def _ws(s):
    return ' '.join(str(s).split())


def hard_constraint(c):
    """A RELIABLE hard constraint note: kind constraint, in force, said by the user (or bound to NOW)."""
    kind = c.get('kind') or S.claim_kind(c.get('attribute', '')) or ''
    now = any(r.get('kind') == 'current_request' for r in c.get('relations', []))
    return (kind == 'constraint' and c.get('validity') in ('active', 'local_exception')
            and c.get('assertion_kind') in ('explicit', 'report') and (now or bool(c.get('source_ids')))
            and c.get('source_role', 'current_user') == 'current_user')


def state_notes(claims, fast, refs, *, max_notes=12):
    """Claims in force -> numbered notes for the Policy. Returns (text, labels: S<n> -> claim_id or 'constraint:<i>',
    hard: set of S labels that are reliable hard constraints). Withdrawn / revoked / superseded notes are shown as
    such (they change what fits), local labels only."""
    order = {'constraint': 0, 'active': 1, 'local_exception': 2, 'unresolved': 3, 'withdrawn': 4, 'revoked': 4,
             'historical': 5, 'superseded': 6}
    lab = lambda c: (' [' + ', '.join(refs[s] for s in c['source_ids'] if s in refs) + ']'
                     if any(s in refs for s in c['source_ids']) else
                     ' [NOW]' if any(r.get('kind') == 'current_request' for r in c['relations']) else '')
    rows, labels, hard = [], {}, set()
    for i, g in enumerate((fast or {}).get('constraints', [])):
        rows.append((0, f'constraint:{i}', f'must respect: {_clip(g)}', True))
    for c in claims:
        key = 'constraint' if hard_constraint(c) else c['validity']
        if key not in order:
            continue
        who = '' if c['subject'] == 'user' else f"(about {c['subject']}) "
        status = {'withdrawn': ' (withdrawn by the user)', 'revoked': ' (the user asked not to use this)',
                  'historical': ' (true before, not necessarily now)', 'superseded': ' (corrected later)',
                  'unresolved': ' (unclear which is current)', 'local_exception': ' (only for now)'}.get(c['validity'], '')
        epi = ' (a guess)' if c['assertion_kind'] in ('inferred', 'unknown') else ''
        rows.append((order[key], c['claim_id'], f"{who}{_clip(c['attribute'], 60)}: {_clip(c['value'])}{status}{epi}{lab(c)}",
                     key == 'constraint'))
    rows.sort(key=lambda r: r[0])
    lines = []
    for n, (_, cid, txt, is_hard) in enumerate(rows[:max_notes], 1):
        labels[f'S{n}'] = cid
        if is_hard:
            hard.add(f'S{n}')
        lines.append(f'S{n}: {txt}')
    return ('Notes about the user and this conversation:\n' + '\n'.join(lines)) if lines else 'No notes.', labels, hard


def _clip(x, n=160):
    x = _ws(x)
    return x if len(x) <= n else x[:n - 1].rstrip() + '…'


def messages(situation_note, recent_text, notes_text, skill_text, query):
    parts = [recent_text or 'No recent turns.', notes_text]
    if skill_text:
        parts.append('A method that may apply (use it only if it fits):\n' + skill_text)
    parts += ['Current request:\n' + query, FORMAT]
    sysm = SYSTEM + (' ' + situation_note if situation_note else '')
    return [dict(role='system', content=sysm), dict(role='user', content='\n\n'.join(parts))]


_PLAN = re.compile(r'^\s*PLAN\s+P(\d+)\s*:\s*(.*)$', re.I)
_NEEDS = re.compile(r'^\s*NEEDS\s+P(\d+)\s*:\s*(.*)$', re.I)
_FITS = re.compile(r'^\s*FITS\s+P(\d+)\s*:\s*(.*)$', re.I)
_CHOOSE = re.compile(r'^\s*CHOOSE\s*:\s*(.*)$', re.I)


def parse(text, labels):
    """-> (plans, choice, receipt). plans: P<n> -> dict(actor, content, needs=[...], fits, reason)."""
    plans, choice, issues = {}, None, []
    for raw in (text or '').splitlines():
        if not raw.strip():
            continue
        m = _PLAN.match(raw)
        if m:
            p = [x.strip() for x in m.group(2).split('|')]
            if len(p) != 2 or p[0].lower() not in ACTORS or not p[1]:
                issues.append('plan_format'); continue
            if len(plans) >= MAX_PLANS:
                issues.append('plans_over_cap'); continue
            plans[f'P{m.group(1)}'] = dict(actor=p[0].lower(), content=_ws(p[1])[:300], needs=[], fits=None, reason='')
            continue
        m = _NEEDS.match(raw)
        if m:
            p = [x.strip() for x in m.group(2).split('|')]
            pid = f'P{m.group(1)}'
            if pid not in plans or len(p) != 3 or p[1].lower() not in COND:
                issues.append('needs_format'); continue
            ref = p[0].upper().strip()
            bound = ref in labels or ref in ('NOW', 'NONE')
            plans[pid]['needs'].append(dict(ref=ref if bound else None, status=p[1].lower(), what=_ws(p[2])[:200],
                                            ref_status='bound' if bound else 'unknown_label'))
            continue
        m = _FITS.match(raw)
        if m:
            p = [x.strip() for x in m.group(2).split('|')]
            pid = f'P{m.group(1)}'
            if pid not in plans or not p or p[0].lower() not in FITS:
                issues.append('fits_format'); continue
            plans[pid]['fits'], plans[pid]['reason'] = p[0].lower(), _ws(p[1] if len(p) > 1 else '')[:200]
            continue
        m = _CHOOSE.match(raw)
        if m:
            p = [x.strip() for x in m.group(1).split('|')]
            head = p[0].upper()
            if head in plans:
                mode = p[1].lower() if len(p) > 1 and p[1].lower() in ('direct', 'conditional') else 'direct'
                choice = dict(kind='plan', plan=head, mode=mode)
            elif head == 'ASK' and len(p) > 1 and p[1]:
                choice = dict(kind='ask', question=_ws(p[1])[:300])
            elif head == 'NONE':
                choice = dict(kind='none', reason=_ws(p[1] if len(p) > 1 else '')[:200])
            else:
                issues.append('choose_format')
            continue
        issues.append('unrecognised_line')
    for pid, p in plans.items():
        if p['fits'] is None:
            issues.append('fits_missing:' + pid)
    return plans, choice, dict(version=POLICY_VERSION, plans=len(plans), issues=issues, chose=(choice or {}).get('kind'))


def gate(plans, choice, hard, *, scorer=None, scorer_mode='record'):
    """Host consequences H1-H4 -> decision dict(mode, plan, plan_id, question, refused, downgraded, fallback)."""
    refused, downgraded, admissible = {}, {}, {}
    for pid, p in plans.items():
        viol = [n['ref'] for n in p['needs'] if n['status'] == 'violated' and n['ref'] in hard]
        if viol:
            refused[pid] = 'H1 violates hard constraint ' + ','.join(viol)
            continue
        fits = p['fits'] or 'conditional'
        if fits == 'no':
            refused[pid] = 'judged not fitting'
            continue
        if fits == 'yes' and any(n['status'] == 'unknown' for n in p['needs']):
            fits = 'conditional'
            downgraded[pid] = 'H2 a needed condition is unknown'
        if scorer is not None and scorer_mode == 'gate' and scorer.get(pid, 1.0) < 0.5:
            refused[pid] = 'scorer gate'
            continue
        admissible[pid] = fits
    dec = dict(refused=refused, downgraded=downgraded, scorer=scorer, scorer_mode=scorer_mode if scorer else None,
               fallback=None, question=None, plan_id=None, plan=None, mode='none')
    if choice and choice['kind'] == 'plan' and choice['plan'] in admissible:
        pid = choice['plan']
        mode = 'conditional' if admissible[pid] == 'conditional' else choice['mode']
        dec.update(plan_id=pid, plan=plans[pid], mode=mode)
        return dec
    if choice and choice['kind'] == 'plan':
        dec['fallback'] = 'H3 chosen plan refused: ' + refused.get(choice['plan'], 'unknown plan')
    yes = [p for p, f in admissible.items() if f == 'yes']
    cond = [p for p, f in admissible.items() if f == 'conditional']
    if choice and choice['kind'] == 'ask':
        dec.update(mode='ask', question=choice['question'])
    elif choice and choice['kind'] == 'none' and not dec['fallback']:
        dec.update(mode='none')
    elif yes:
        dec.update(plan_id=yes[0], plan=plans[yes[0]], mode='direct')
    elif cond:
        dec.update(plan_id=cond[0], plan=plans[cond[0]], mode='conditional')
    return dec


def render_decision(dec, plans, notes_by_label=None):
    """Decision -> short natural language for the Generator (no ids)."""
    notes_by_label = notes_by_label or {}
    lines = []
    if dec['mode'] in ('direct', 'conditional') and dec['plan']:
        p = dec['plan']
        lines.append('Plan for this reply: ' + p['content'])
        if dec['mode'] == 'conditional':
            unk = [n['what'] for n in p['needs'] if n['status'] == 'unknown']
            lines.append('Offer it conditionally: it fits only if ' + ('; '.join(unk) if unk else 'its condition holds')
                         + ' -- say so, without asserting it.')
    elif dec['mode'] == 'ask':
        lines.append('Ask this one short question, and help with what does not depend on it: ' + dec['question'])
    else:
        lines.append('No specific plan is needed: respond to what the user said.')
    for pid, why in dec['refused'].items():
        if why.startswith('H1'):
            lines.append('Do not suggest: ' + plans[pid]['content'] + ' (it conflicts with a limit the user stated).')
    return '\n'.join(lines)
