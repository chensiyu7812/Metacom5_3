"""NAC-Data source adapters. Metadata/annotations never enter observed messages.

These functions validate structure, not semantic quality. Candidate views require
source-bound review before the existing supervision/reader pipeline admits them.
"""
from collections import Counter, defaultdict
import re

from .artifacts import digest
from .families import normalized


def thoughttrace_identity(row):
    match = re.fullmatch(r'(user\d+)_task\d+_conversation\d+', row['id'])
    if not match:
        raise ValueError('unsupported ThoughtTrace identity')
    return 'thoughttrace:' + match[1], 'thoughttrace:' + row['id']


def thoughttrace_views(row):
    owner, root = thoughttrace_identity(row)
    prefix, views, seen = [], [], set()
    for offset, msg in enumerate(row['messages']):
        if msg['type'] not in {'user', 'assistant'} or not isinstance(msg['content'], str):
            raise ValueError('invalid ThoughtTrace role/content')
        if msg['id'] in seen:
            raise ValueError('duplicate ThoughtTrace message ID')
        seen.add(msg['id'])
        prefix.append(dict(role=msg['type'], content=msg['content']))
        if msg['type'] == 'user' and msg['content'].strip():
            views.append(dict(source_id=root, owner_id=owner, cutoff=offset + 1,
                source_locator=['messages', offset], messages=list(prefix),
                observation_sha256=digest(prefix), target_message_id=msg['id']))
    return views


def prism_views(row):
    """Stop future-prefix construction at an ambiguous selected branch.

    All model candidates were presented for rating. Only the selected continuation
    belongs to the conversational prefix. A multiple-chosen flag is not resolved
    by score, list position or model name, even when the texts happen to match.
    """
    uid, cid = row['user_id'], row['conversation_id']
    if not all(isinstance(x, str) and x for x in (uid, cid)):
        raise ValueError('missing PRISM identity')
    turns = defaultdict(list)
    for offset, msg in enumerate(row['conversation_history']):
        if type(msg['turn']) is not int or msg['role'] not in {'user', 'model'} or not isinstance(msg['content'], str):
            raise ValueError('invalid PRISM turn/role/content')
        turns[msg['turn']].append((offset, msg))
    prefix, views, issues = [], [], []
    ordered = sorted(turns)
    for pos, turn in enumerate(ordered):
        if pos and turn != ordered[pos - 1] + 1:
            issues.append(dict(turn=turn, reason='noncontiguous_turns'))
            break
        prompts = [(i, m) for i, m in turns[turn] if m['role'] == 'user']
        models = [(i, m) for i, m in turns[turn] if m['role'] == 'model']
        if len(prompts) != 1 or not prompts[0][1]['content'].strip():
            issues.append(dict(turn=turn, reason='missing_or_ambiguous_user'))
            break
        ids = [m['within_turn_id'] for _, m in models]
        if len(ids) != len(set(ids)):
            raise ValueError('duplicate PRISM candidate identity')
        if any(type(m.get('if_chosen')) is not bool for _, m in models):
            raise ValueError('invalid PRISM chosen flag')
        offset, prompt = prompts[0]
        prefix.append(dict(role='user', content=prompt['content']))
        views.append(dict(source_id='prism:' + cid, owner_id='prism:' + uid,
            cutoff=turn, source_locator=['conversation_history', offset],
            messages=list(prefix), observation_sha256=digest(prefix),
            candidates=[dict(locator=['conversation_history', i], **m) for i, m in models]))
        selected = [m for _, m in models if m['if_chosen']]
        if len(selected) != 1 or not selected[0]['content'].strip():
            issues.append(dict(turn=turn, reason='ambiguous_or_empty_selected_branch', selected=len(selected)))
            break
        prefix.append(dict(role='assistant', content=selected[0]['content']))
    return views, issues


def inventory(source, rows, revision):
    index, seen, counts = [], set(), Counter()
    for offset, row in enumerate(rows):
        if source == 'thoughttrace':
            owner, sid = thoughttrace_identity(row)
            views, issues = thoughttrace_views(row), []
            first = next((m['content'] for m in row['messages'] if m['type'] == 'user'), '')
            counts['reason_annotations'] += sum(len(m.get('reasons') or []) for m in row['messages'])
            counts['reaction_annotations'] += sum(len(m.get('reactions') or []) for m in row['messages'])
        elif source == 'prism':
            owner, sid = 'prism:' + row['user_id'], 'prism:' + row['conversation_id']
            views, issues = prism_views(row)
            first = row['opening_prompt']
            counts['rated_model_candidates'] += sum(m['role'] == 'model' for m in row['conversation_history'])
            counts['unguided_conversations'] += row['conversation_type'] == 'unguided'
        else:
            raise ValueError('unsupported source')
        if sid in seen:
            raise ValueError('duplicate root conversation')
        seen.add(sid)
        counts['legal_prefix_views'] += len(views)
        counts.update(i['reason'] for i in issues)
        # A conservative linkage edge, not proof that the humans are identical.
        fp = normalized(first)
        index.append(dict(source_id=sid, owner_id=owner, dataset=source,
            revision=revision, raw_row=offset, content_sha256=digest(row),
            fingerprints=['opening:' + digest(fp)] if len(fp) >= 80 else [],
            derived_from=[], issues=issues,
            conversation_type=row.get('conversation_type'), first_user_sha256=digest(first)))
    return index, dict(counts)


def allocate_new(index, exposed_owners, *, seed=20261211, test_count=200,
                 dev_count=60, judge_count=60):
    """Family graph first; all source participants' conversations remain together."""
    from .families import components
    groups = components(index)
    eligible = sorted((f for f, rows in groups.items()
                       if not any(r['owner_id'] in exposed_owners for r in rows)),
                      key=lambda f: digest([seed, f]))
    roles = {f: ('test_reserve' if i < test_count else
                 'judge_qualification_reserve' if i < test_count + judge_count else
                 'dev' if i < test_count + judge_count + dev_count else 'fit')
             for i, f in enumerate(eligible)}
    allocation = []
    for family, rows in sorted(groups.items()):
        allocation.append(dict(family_id=family, split=roles.get(family, 'exposed_quarantine'),
            connected_ids=sorted(r['source_id'] for r in rows),
            owner_ids=sorted({r['owner_id'] for r in rows}),
            reason='fixed before semantic review; component-level random allocation',
            manifest_sha256=digest(sorted(rows, key=lambda r:r['source_id']))))
    return allocation
