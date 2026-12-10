"""Message builders. ONE system prompt for every path and every compared method (companion v2 common template:
WP2 base + source identity contract + J06 resource note + common answer guidance); one decode policy per model.

L0      system + recent dialogue + current request. No history, skill, state or extra model call.
L1*     + [short state] + [verbatim records (M)] + [method (K)] + fixed short guidance + current request.
L2      pre-call(s) use the SAME evidence block; final = L1-like block + the model plan in natural language.
Nothing internal (claim/skill/plan ids, scores, labels) reaches the Generator except local record labels H#.
"""
from __future__ import annotations

from ..agent import companion as CMP
from . import behavior as B
from . import skills as K
from . import state as S

TEMPLATE = 'v2'
REQUEST_HEADER = 'Current request from the user:\n'


def skill_block(skill):
    """A's sealed method texts already begin with the common header: never duplicate it, never alter the text."""
    text = skill['reading_text']
    return text if text.startswith(K.SKILL_HEADER) else K.SKILL_HEADER + '\n' + text


def dialogue_prefix(recent, situation):
    """Visible turns before the current request. SAME_AGENT (host log) keeps native roles; imported / unestablished
    supporter turns become ONE attributed transcript (semcap.render_current_dialogue, unchanged), so the model never
    sees another person's words as its own output. Identical for every path and arm."""
    from ...rl1v3.semcap import identity as I
    if not recent:
        return []
    if situation == I.SAME_AGENT:
        return [dict(m) for m in recent]
    turns = [dict(role='seeker' if m['role'] == 'user' else 'supporter', text=m['content']) for m in recent]
    return I.render_current_dialogue(turns + [dict(role='seeker', text='')], situation)[:-1]


def system_prompt(situation):
    return CMP.system_prompt(situation, TEMPLATE)


def final_messages(situation, recent, query, *, state_text=None, records_text=None, skill=None, guidance=None,
                   plan_text=None, dialogue_situation=None):
    parts = []
    if state_text:
        parts.append(state_text)
    if records_text:
        parts.append(records_text)
    if skill is not None:
        parts.append(skill_block(skill))
    if plan_text:
        parts.append(plan_text)
    elif guidance:
        parts.append(guidance)
    parts.append(REQUEST_HEADER + query)
    return [dict(role='system', content=system_prompt(situation)),
            *dialogue_prefix(recent, dialogue_situation or situation), dict(role='user', content='\n\n'.join(parts))]


def l0_messages(situation, recent, query, dialogue_situation=None):
    return final_messages(situation, recent, query, dialogue_situation=dialogue_situation)


def plan_messages(situation, recent, query, *, records_text, skill=None, state_text=None, dialogue_situation=None):
    """L2 pre-call 1 = state lines + plan lines in ONE call (counted as one model call)."""
    body = [records_text]
    if skill is not None:
        body.append(skill_block(skill))
    if state_text:
        body.append(state_text)
    body.append('Current request (label NOW):\n' + query)
    body.append(S.EXTRACT_FORMAT + '\n\n' + B.PLAN_FORMAT)
    return [dict(role='system', content=B.PLAN_SYSTEM), *dialogue_prefix(recent, dialogue_situation or situation),
            dict(role='user', content='\n\n'.join(body))]


def review_messages(situation, recent, query, *, records_text, extra_text, first_plan_text, skill=None,
                    dialogue_situation=None, reassess=False):
    """L2 pre-call 2 (optional, only after the one GET/EXPAND). reassess (Assessment post_expand): state lines are
    written again for the new observation, then plan lines; legacy (False) rewrites only the plan lines."""
    body = [records_text]
    if extra_text:
        body.append(extra_text)
    if skill is not None:
        body.append(skill_block(skill))
    body.append('Current request (label NOW):\n' + query)
    body.append('Your first plan:\n' + (first_plan_text or '(empty)'))
    if reassess:
        body.append(B.REASSESS_FORMAT + '\n\n' + S.EXTRACT_FORMAT + '\n\n' + B.PLAN_FORMAT.split('\n', 1)[1])
    else:
        body.append(B.REVIEW_FORMAT + '\n\n' + B.PLAN_FORMAT.split('\n', 1)[1])
    return [dict(role='system', content=B.PLAN_SYSTEM), *dialogue_prefix(recent, dialogue_situation or situation),
            dict(role='user', content='\n\n'.join(body))]


def extract_messages(situation, recent, query, *, records_text, dialogue_situation=None):
    """Stand-alone state extraction (offline slow-state building / L1 'understanding' extra-compute variant)."""
    return S.extractor_messages(query, records_text, dialogue_prefix(recent, dialogue_situation or situation))
