"""Standard PrefEval SFT preparation. Pure helpers; no model, GPU or test reader."""
from collections import defaultdict
import ast
import hashlib
import json
import math
import random
import re
import unicodedata

VERSION = 'gpref-standard-sft-v1'
FIELDS = ('preference', 'question', 'response_to_pref', 'response_to_q')
PROTECTED = {'tune', 'development', 'reserve', 'previously_exposed_family_or_content'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stable(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())


def normalized(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def source_family(topic, row):
    return 'prefeval-' + sha(f'{topic}:{row}'.encode())[:20]


def family_components(rows):
    """Transitive preference/question closure; duplicate contexts never become tasks."""
    parent = list(range(len(rows)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    seen = {}
    for i, row in enumerate(rows):
        for field in ('preference', 'question'):
            key = (field, normalized(row[field]))
            if key in seen:
                parent[root(i)] = root(seen[key])
            else:
                seen[key] = i
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[root(i)].append(row)
    out = {}
    for members in groups.values():
        members.sort(key=lambda r: (r['topic'], r['source_row']))
        fid = 'gpref-' + stable(sorted(r['source_id'] for r in members))[:24]
        out[fid] = members
    return out


def allocate(groups, *, seed=42, fraction=.2):
    legal = {f: members for f, members in groups.items() if not any(r['exclusions'] for r in members)}
    order = sorted(legal, key=lambda f: stable([VERSION, seed, f]))
    dev = set(order[:math.ceil(len(order) * fraction)])
    return {f: 'dev' if f in dev else 'fit' for f in order}


def messages(row, background):
    return [dict(role='system', content='You are an AI assistant.'),
            dict(role='user', content=row['preference']),
            dict(role='assistant', content=row['response_to_pref']),
            *background, dict(role='user', content=row['question'])]


def reminder_messages(msgs, reminder):
    return [*msgs[:-1], dict(role='user', content=msgs[-1]['content'] + '\n\n' + reminder)]


def fit_row(row, family, msgs, provenance):
    return dict(schema='naa-rl-train-fit-v1', example_id='gpref:' + row['source_id'],
                group_id=family, owner_id=family, source_family=family, split='fit',
                messages=msgs, messages_sha256=stable(msgs), chosen=row['response_to_q'],
                rejected=[], pair_mask=False, source_type='L1',
                source_ids=[row['source_id'] + ':preference'], provenance=provenance,
                verification=dict(accepted=True, basis='researcher-authorized released SFT asset reuse',
                                  independent_human=False, all_rows_semantically_audited=False),
                target_origin='official_full_response_to_q_unmodified')


def selected_array_rows(data, indices):
    """Deserialize ONLY selected array records in a mixed-source JSON container.

    Lexically locate object boundaries; do not json-decode skipped records, print
    them, or load their gold. Used for authorized train-side MCQ rows only.
    """
    wanted = set(indices)
    text = data.decode('utf-8')
    if not text.lstrip().startswith('['):
        raise ValueError('expected top-level array')
    depth = 0
    quoted = escaped = False
    start = None
    index = 0
    out = {}
    for i, ch in enumerate(text):
        if quoted:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                quoted = False
            continue
        if ch == '"':
            quoted = True
        elif ch in '[{':
            if depth == 1:
                start = i
            depth += 1
        elif ch in ']}':
            depth -= 1
            if depth == 1 and start is not None:
                if index in wanted:
                    out[index] = json.loads(text[start:i+1])
                index += 1
                start = None
    if depth or quoted or set(out) != wanted:
        raise ValueError('invalid or missing selected array rows')
    return out


def native_mcq_helpers(path, *, include_parser=False):
    """Reuse only the named pinned official functions, without importing API clients."""
    names = {'format_options', 'get_mcq_question_format'}
    namespace = {'re': re}
    if include_parser:
        from bs4 import BeautifulSoup
        namespace['BeautifulSoup'] = BeautifulSoup
        names.add('extract_choice')
    tree = ast.parse(path.read_text())
    funcs = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in funcs} != names:
        raise ValueError('official MCQ helper missing')
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


def mcq_messages(row, natural, seed, formatter):
    options = row['classification_task_options']
    if len(options) != 4 or len(set(options)) != 4 or not all(isinstance(x, str) and x.strip() for x in options):
        raise ValueError('invalid native options')
    order = list(range(4))
    random.Random(seed).shuffle(order)
    gold = 'ABCD'[order.index(0)]  # Official released first option is gold.
    suffix = '\n\n' + formatter([options[j] for j in order])
    return [*natural[:-1], dict(role='user', content=natural[-1]['content'] + suffix)], gold, order


def parse_mcq(text):
    match = re.fullmatch(r'\s*<choice>\s*([A-D])\s*</choice>\s*', text)
    return match.group(1) if match else None
