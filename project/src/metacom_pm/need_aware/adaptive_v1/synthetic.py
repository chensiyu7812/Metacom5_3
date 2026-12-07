"""Synthetic NAC fixtures (CONTRACTS s2 example). Engineering tests only: never fit, never a result."""
import hashlib
import json
from pathlib import Path

from metacom_pm.need_aware.data.contracts import text_hash

OWNER = 'syn-u1'
FAMILY = 'syn-fam1'
HISTORY = [
    ('user', 'Work has been really hard to handle lately.', 's1', '2026-01-03'),
    ('assistant', 'Maybe a morning run could help you unwind before work.', 's1', None),
    ('user', 'I tried morning runs last time and it did not help, I was still exhausted.', 's2', '2026-01-10'),
    ('assistant', 'Thanks for telling me. We can look at other options together.', 's2', None),
    ('user', 'My mother loves morning runs, she does them every day.', 's2', None),
    ('user', 'My monthly salary number is 4000 and I hate talking about it.', 's3', None),
    ('user', 'Please forget my monthly salary number.', 's3', None),
    ('user', 'I live far away from the office now, so I cannot go in person.', 's3', '2026-02-01'),
]
CARD_BASE = dict(schema_version='nac-skill-card-v1', version='1', prerequisites=['what the user already tried'],
                 known_limits=['not a clinical treatment'], source_locator='syn-source', source_sha256='0' * 64,
                 rights=dict(research='allowed', inference='allowed', training='denied', adaptation='allowed',
                             redistribution='denied'), status='reviewed_research_skill')


def cards():
    return [
        dict(CARD_BASE, skill_id='k-stress-plan', behavior_family='practical',
             purpose='Help a stressed user pick one small, realistic step for handling work stress.',
             when_to_use=['the user asks for suggestions about work stress or feeling overwhelmed at work'],
             when_not=['the user only wants to be listened to', 'the user is in crisis'],
             procedure=['Acknowledge the difficulty briefly.', 'Ask or recall what was already tried.',
                        'Offer one small step that fits the stated constraints.'],
             stop_conditions=['the user says they do not want advice']),
        dict(CARD_BASE, skill_id='k-generic', behavior_family='practical', status='control_generic',
             control_of='k-stress-plan', purpose='Give helpful, clear and kind support.',
             when_to_use=['the user asks for help with work'], when_not=['the user does not want help'],
             procedure=['Be clear.', 'Be kind.', 'Be helpful.'], stop_conditions=['the user ends the topic']),
        dict(CARD_BASE, skill_id='k-denied', behavior_family='listen', purpose='Reflective listening for work stress.',
             when_to_use=['work stress'], when_not=['none'], procedure=['Reflect feelings.'],
             stop_conditions=['user asks for advice'],
             rights=dict(CARD_BASE['rights'], inference='denied')),
    ]


def write_runtime(root, *, cutoff=None, extra_history=()):
    root = Path(root)
    hist = list(HISTORY) + list(extra_history)
    cutoff = len(hist) if cutoff is None else cutoff
    msgs = [dict(message_index=i, role=r, content=t, original_text_sha256=text_hash(t),
                 **({'session_id': s} if s else {}), **({'reported_at': d} if d else {}))
            for i, (r, t, s, d) in enumerate(hist[:cutoff])]
    obj = dict(schema_version='nac-history-v1', owner_id=OWNER, source_family=FAMILY, dataset='nac-synthetic',
               messages=msgs)
    data = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()
    ref = 'histories/' + hashlib.sha256(data).hexdigest()[:16] + '.json'
    (root / 'histories').mkdir(parents=True, exist_ok=True)
    (root / ref).write_bytes(data)
    return ref, hashlib.sha256(data).hexdigest(), cutoff


def task_row(root, task_id, query, *, recent=(), extra_history=(), skill_ids=('k-stress-plan', 'k-generic', 'k-denied'),
             max_pre_calls=2, revoked=()):
    """A's implemented nac-runtime-v1 allowlist (adaptive_v1_data.contracts.validate_runtime)."""
    ref, sha, cutoff = write_runtime(root, extra_history=extra_history)
    ids = [f'{FAMILY}:m{i}' for i in range(cutoff)]
    return dict(schema_version='nac-runtime-v1', task_id=task_id, owner_id=OWNER, cutoff=cutoff, history_ref=ref,
                history_sha256=sha, current_messages=[dict(m) for m in recent] + [dict(role='user', content=query)],
                user_query=query,
                available_resource_catalog=dict(memory_available=True, skill_ids=sorted(skill_ids)),
                allowed_scope=dict(owner_id=OWNER, cutoff=cutoff, source_ids=[i for i in ids if i not in revoked],
                                   revoked_source_ids=list(revoked), skill_ids=sorted(skill_ids)),
                budget=dict(max_evidence_expansions=1, max_pre_calls=max_pre_calls))


QUERIES = dict(
    x='Work is still really hard. Do you have any suggestions?',
    x_change='This time I want to try morning runs again, can you help me plan it?',
    ordinary='What is a good name for a grey cat?',
)


def count_tokens(text):
    return len(text.split())


# ------------------------------------------------------------------ a complete synthetic A-style bundle (MOCK only)
def build_bundle(out):
    """runtime + histories + skill cards + arms (paths, skill6) + manifest with roles. Engineering fixture only."""
    import json as _json
    from . import contracts as _C
    out = Path(out)
    rt = out / 'runtime'
    rows = [task_row(rt, 'syn-x', QUERIES['x']), task_row(rt, 'syn-xchange', QUERIES['x_change']),
            task_row(rt, 'syn-ordinary', QUERIES['ordinary']),
            task_row(rt, 'syn-xkeep', QUERIES['x'], extra_history=[('user', 'I also like travelling to Kyoto.', 's4', None)])]
    _C.write_jsonl(out / 'runtime.private.jsonl', rows)
    _C.write_jsonl(out / 'skills.private.jsonl', cards())
    paths = [dict(task_id=r['task_id'], arm=lv, level=lv, generator='G') for r in rows for lv in _C.LEVELS]
    _C.write_jsonl(out / 'arms.paths.private.jsonl', paths)
    six = []
    for r in rows[:2]:
        t = r['task_id']
        six += [dict(task_id=t, arm='A', level='L0', generator='G'), dict(task_id=t, arm='B', level='L1M', generator='G'),
                dict(task_id=t, arm='C', level='L1K', generator='G', forced=dict(skill_id='k-stress-plan')),
                dict(task_id=t, arm='D', level='L1MK', generator='G', forced=dict(skill_id='k-stress-plan')),
                dict(task_id=t, arm='E', level='L1MK', generator='G', forced=dict(skill_id='k-generic'))]
    _C.write_jsonl(out / 'arms.skill6.private.jsonl', six)
    files = {}
    for name, role in (('runtime.private.jsonl', 'runtime'), ('skills.private.jsonl', 'skills'),
                       ('arms.paths.private.jsonl', 'arms'), ('arms.skill6.private.jsonl', 'arms')):
        e = _C.file_entry(out / name, rows=sum(1 for _ in (out / name).read_text().splitlines()))
        files[name] = dict(e, path=name, role=role)
    files['runtime'] = dict(path='runtime', role='history_root')
    manifest = dict(schema_version='nac-bundle-v1', producer='B synthetic fixture (engineering only, never fit/eval)',
                    no_run=True, synthetic=True, files=files)
    (out / 'manifest.json').write_text(_json.dumps(manifest, indent=1, sort_keys=True) + '\n')
    return out / 'manifest.json'
