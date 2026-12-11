"""Behavior Policy (NAC v1.2 integration B2 / B6): propose and judge CONCRETE plans against the current state.

Objects (B6): z = the bound user state (claims, shown with local labels S<n>); a concrete plan a_j (actor + content);
D_jk = how note S<k> bears on plan j: needs (prerequisite) | limits (constraint) | supports | shapes (how to do it) |
       irrelevant | unknown -- a relation, NOT a truth value;
C_jk = for needs / limits only: is that condition satisfied | violated | unknown NOW (n/a for the other relations);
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
COND = ('satisfied', 'violated', 'unknown', 'n/a')
DEPS = ('needs', 'limits', 'supports', 'shapes', 'irrelevant', 'unknown')
CONDITIONAL_DEPS = ('needs', 'limits')        # only these carry a condition status that can block a plan
FITS = ('yes', 'no', 'conditional')
MODES = ('direct', 'conditional', 'ask', 'none')
MAX_PLANS = 3

SYSTEM = ('You plan the next reply of an AI companion. You do not write the reply. Propose concrete things the reply '
          'could do or suggest, judge whether each fits what is known now, and choose. Write only lines in the format '
          'below.')
FORMAT = (
    'Lines (at most 3 plans; P<n> numbers your plans):\n'
    'PLAN P<n>: <assistant|user|third_party> | <one concrete thing the reply would do or suggest>\n'
    'DEP P<n>: <S<m> or NOW> | <needs|limits|supports|shapes|irrelevant|unknown> | <satisfied|violated|unknown|n/a>\n'
    'FITS P<n>: <yes|no|conditional> | <short reason>\n'
    'CHOOSE: P<n> | <direct|conditional>      or      CHOOSE: ask | <one short question>      or      '
    'CHOOSE: none | <why no concrete plan is needed>\n'
    'DEP says how a note bears on the plan (needs = must hold first; limits = must not be broken; supports = makes it '
    'more suitable; shapes = changes how to do it); the last field says whether a needs/limits condition is satisfied, '
    'violated or unknown now (n/a otherwise). '
    'Rules: judge the concrete plan, not its general type. A plan that breaks a stated limit does not fit, however '
    'helpful it would otherwise be. If something it needs is unknown, it is at most conditional: offer it with its '
    'condition, choose another plan, or ask -- asking is not required just because something is unknown. A '
    'preference or a feeling is not a hard limit. Ordinary conversation may need no plan at all.')


def _ws(s):
    return ' '.join(str(s).split())


def situation_note(situation):
    """Who wrote the earlier supporter turns, for the Policy prompt (shared by the pipeline and role_tasks)."""
    from ...rl1v3.semcap import identity as I
    return {I.SAME_AGENT: 'Earlier assistant turns were written by this companion.',
            I.IMPORTED_HUMAN: 'Earlier supporter turns were written by a previous human supporter, not by this '
                              'companion.'}.get(situation, 'Who wrote earlier supporter turns is not established.')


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


JUDGE_NOTE = ('The candidate plans are given above as P<n>: do not write PLAN lines for them; write their DEP and FITS '
              'lines, then CHOOSE.')


def messages(situation_note, recent_text, notes_text, skill_text, query, candidates=None):
    """candidates: host-given plans [(actor, content)] to judge (fixed-candidate mode: same candidates for every
    compared method); None = the model proposes its own."""
    parts = [recent_text or 'No recent turns.', notes_text]
    if skill_text:
        parts.append('A method that may apply (use it only if it fits):\n' + skill_text)
    if candidates:
        parts.append('Candidate plans:\n' + '\n'.join(f'P{i}: {a} | {_ws(c)}' for i, (a, c) in enumerate(candidates, 1)))
    parts += ['Current request:\n' + query, FORMAT + ('\n' + JUDGE_NOTE if candidates else '')]
    sysm = SYSTEM + (' ' + situation_note if situation_note else '')
    return [dict(role='system', content=sysm), dict(role='user', content='\n\n'.join(parts))]


_PLAN = re.compile(r'^\s*PLAN\s+P(\d+)\s*:\s*(.*)$', re.I)
_DEP = re.compile(r'^\s*DEP\s+P(\d+)\s*:\s*(.*)$', re.I)
_FITS = re.compile(r'^\s*FITS\s+P(\d+)\s*:\s*(.*)$', re.I)
_CHOOSE = re.compile(r'^\s*CHOOSE\s*:\s*(.*)$', re.I)


def parse(text, labels, candidates=None):
    """-> (plans, choice, receipt). plans: P<n> -> dict(actor, content, needs=[...], fits, reason); needs holds the
    DEP lines (relation + condition status). candidates: the host-given plans of judge mode."""
    plans, choice, issues = {}, None, []
    for i, (a, c) in enumerate(candidates or [], 1):
        plans[f'P{i}'] = dict(actor=a, content=_ws(c)[:300], needs=[], fits=None, reason='', given=True)
    for raw in (text or '').splitlines():
        if not raw.strip():
            continue
        m = _PLAN.match(raw)
        if m:
            p = [x.strip() for x in m.group(2).split('|')]
            if f'P{m.group(1)}' in plans and plans[f'P{m.group(1)}'].get('given'):
                issues.append('plan_rewrites_given_candidate'); continue
            if len(p) != 2 or p[0].lower() not in ACTORS or not p[1]:
                issues.append('plan_format'); continue
            if len(plans) >= MAX_PLANS:
                issues.append('plans_over_cap'); continue
            plans[f'P{m.group(1)}'] = dict(actor=p[0].lower(), content=_ws(p[1])[:300], needs=[], fits=None, reason='')
            continue
        m = _DEP.match(raw)
        if m:
            p = [x.strip() for x in m.group(2).split('|')]
            pid = f'P{m.group(1)}'
            if pid not in plans or len(p) < 3 or p[1].lower() not in DEPS or p[2].lower() not in COND:
                issues.append('dep_format'); continue
            ref = p[0].upper().strip()
            bound = ref in labels or ref == 'NOW'
            rel, status = p[1].lower(), p[2].lower()
            if rel not in CONDITIONAL_DEPS:
                status = 'n/a'
            elif status == 'n/a':
                status = 'unknown'                       # a needs/limits condition without a status is unknown
            plans[pid]['needs'].append(dict(ref=ref if bound else None, relation=rel, status=status,
                                            what=_ws(p[3])[:200] if len(p) > 3 else '',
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
        viol = [n['ref'] for n in p['needs'] if n['status'] == 'violated' and n['ref'] in hard
                and n.get('relation', 'limits') in CONDITIONAL_DEPS]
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
            unk = [n['what'] or notes_by_label.get(n['ref'], 'a needed detail') for n in p['needs']
                   if n['status'] == 'unknown']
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
