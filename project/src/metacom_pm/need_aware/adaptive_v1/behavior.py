"""Behaviour plans (METHOD s1, s3): level = computation path, behaviour = the help given to the user.

L1 gets one fixed short guidance (identical for L1M/L1K/L1MK, so sub-arms differ only by the delivered resource).
L2 gets a model-written natural-language plan (merged with the state call) parsed from a line format; the host only
checks shape and label existence, never meaning. The Generator sees the plan as short natural language with the same
local record labels as the quoted records -- never claim/skill/plan ids. The user only ever sees the final reply.
"""
from __future__ import annotations

import re

from . import contracts as C

PLAN_VERSION = 'nac-plan-lines-v1'
DECISION_VERSION = 'nac-decision-v1'

L1_GUIDANCE = ('Before answering: decide which notes, records and method above matter for the current request, and '
               'ignore the rest. If the help depends on a detail that is still unknown, give the help that does not '
               'depend on it and ask one short question.')

PLAN_SYSTEM = (
    'You prepare an AI companion\'s reply. First write the state lines, then the plan lines, nothing else. Nothing you '
    'write is shown to the user.')
PLAN_FORMAT = (
    'Plan lines (after the state lines):\n'
    'USE: <a record, note or method that applies now, and how> [label]\n'
    'IGNORE: <something that does not apply now, and why> [label]\n'
    'DO: <ordinary|listen|clarify|analyze|suggest|information|experience|continuity|repair|conditional> | <short how>\n'
    'AVOID: <a mistake this reply must avoid>\n'
    'MORE: <none | memory: what earlier detail to look for | method: what kind of method would help>\n'
    'Use at most 3 DO lines; MORE only once. The reply may be short; a plan may decide to listen, ask, or answer directly.')
REVIEW_FORMAT = ('More records were added below (labels continue). Rewrite only the plan lines (USE / IGNORE / DO / AVOID), '
                 'taking them into account. No MORE line.')

REASSESS_FORMAT = ('More records were added below (labels continue). Write the complete state lines again for ALL records '
                   'now shown (they replace your first state lines), then the plan lines (USE / IGNORE / DO / AVOID). '
                   'No MORE line.')
SELF_CHECK = ('Check your draft reply above against the current request, the conversation and any quoted records: '
              'correct anything that misreads who said what, when, or what applies now, and anything that does not fit '
              'what the user asked for; keep what is right. Then write only the final reply to the user, nothing else.')

_P = re.compile(r'^\s*(?:[-*]\s*)?(GOAL|USE|IGNORE|DO|AVOID|MORE|UNKNOWN)\s*:\s*(.*)$', re.IGNORECASE)
_LAB = re.compile(r'\bH(\d+)\b')
MAX_ITEMS = 4


def parse_plan(text, refs, *, allow_more=True):
    """-> (plan dict, receipt). plan: goal, use[], ignore[], do[(move, how)], avoid[], unknown[], more."""
    labels = set(refs.values())
    plan = dict(goal=None, use=[], ignore=[], do=[], avoid=[], unknown=[], more=None)
    issues = []
    for raw in (text or '').splitlines():
        m = _P.match(raw)
        if not m:
            continue
        k, body = m.group(1).upper(), ' '.join(m.group(2).split())
        if not body:
            continue
        cited = {f'H{x}' for x in _LAB.findall(body)}
        if cited - labels:
            issues.append('unknown_label'); body = _LAB.sub('(unlabelled record)', body) if cited - labels else body
        if k == 'GOAL':
            plan['goal'] = body[:200]
        elif k == 'DO':
            move, _, how = body.partition('|')
            move = move.strip().lower()
            if move not in C.MOVES:
                issues.append('move_not_in_enum'); continue
            if len(plan['do']) < 3:
                plan['do'].append((move, how.strip()[:200]))
        elif k == 'MORE':
            if not allow_more:
                issues.append('more_not_allowed'); continue
            low = body.lower()
            if low.startswith('memory'):
                plan['more'] = ('memory', body.split(':', 1)[1].strip()[:200] if ':' in body else '')
            elif low.startswith('method'):
                plan['more'] = ('method', body.split(':', 1)[1].strip()[:200] if ':' in body else '')
            elif low.startswith('none'):
                plan['more'] = None
            else:
                issues.append('more_unparsed')
        else:
            key = k.lower()
            if len(plan[key]) < MAX_ITEMS:
                plan[key].append(body[:200])
    empty = not (plan['use'] or plan['ignore'] or plan['do'] or plan['avoid'])
    return plan, dict(issues=issues, empty=empty)


def render_plan(plan):
    if plan is None:
        return None
    lines = []
    if plan.get('goal'):
        lines.append('- Aim: ' + plan['goal'])
    lines += ['- Use: ' + x for x in plan['use']]
    lines += ['- Leave aside: ' + x for x in plan['ignore']]
    lines += ['- Unknown: ' + x for x in plan['unknown']]
    lines += [f'- Approach ({m}): {h}' if h else f'- Approach: {m}' for m, h in plan['do']]
    lines += ['- Avoid: ' + x for x in plan['avoid']]
    if not lines:
        return None
    return ('Plan for this reply (internal; follow it where it fits, do not mention it, the user sees only your reply):\n'
            + '\n'.join(lines))


def plan_row(task_id, level, *, memory_refs=(), skill_ids=(), needs=(), plan=None, route_features_sha='',
             reason_codes=(), legal=True, fallback_reason=None, model_call_count=0):
    moves = [m for m, _ in (plan or {}).get('do', [])]
    row = dict(schema_version=C.PLAN_SCHEMA, task_id=task_id, level=level, memory_refs=list(memory_refs),
               skill_ids=list(skill_ids), needs=[n for n in needs if n in C.NEEDS], behavior_moves=list(dict.fromkeys(moves)),
               action_conditions=list((plan or {}).get('use', [])), avoid=list((plan or {}).get('avoid', [])),
               uncertain=list((plan or {}).get('unknown', [])), route_features_sha=route_features_sha,
               decision_version=DECISION_VERSION, reason_codes=list(reason_codes), legal=legal,
               fallback_reason=fallback_reason, model_call_count=model_call_count)
    return C.validate_plan(row)
