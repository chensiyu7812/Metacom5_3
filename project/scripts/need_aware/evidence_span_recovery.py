"""Conservative CPU quote-location proposal; never decides entailment.

Keep original strict-parser results. A normalized match is usable only with one
recoverable contiguous raw span. No case, punctuation, synonym or ellipsis repair.
Blank paragraphs are boundaries, not whitespace to splice across.
"""
import re


def _normal(text, markdown=False, bullets=False):
    omit = set()
    if markdown:
        protected = set()
        for m in re.finditer(r'```[\s\S]*?```|`[^`\n]*`', text):
            protected.update(range(m.start(), m.end()))
        # Deliberately small subset: paired emphasis within a single line.
        for pattern in (r'(?<!\w)(\*\*|__)(?=\S)(.+?\S|\S)\1',
                        r'(?<![\w*])(\*)(?=[^\s*])([^\n*]+?\S|[^\s*])\1(?!\*)',
                        r'(?<!\w)(_)(?=\S)([^\n_]+?\S|[^\s_])\1(?!\w)'):
            for m in re.finditer(pattern, text):
                if any(i in protected for i in range(m.start(), m.end())):
                    continue
                omit.update(range(m.start(1), m.end(1)))
                omit.update(range(m.end()-len(m[1]), m.end()))
        if bullets:
            for m in re.finditer(r'(?m)^[ \t]{0,3}[*+-](?=[ \t])', text):
                if not any(i in protected for i in range(m.start(), m.end())):
                    omit.update(range(m.start(), m.end()))
    chars, spans = [], []
    i = 0
    while i < len(text):
        if i in omit:
            i += 1
        elif text[i].isspace():
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            value = '\u2029' if re.search(r'\n[ \t\r]*\n', text[i:j]) else ' '
            if value == ' ' and chars and chars[-1] == ' ':
                spans[-1] = (spans[-1][0], j)
            else:
                chars.append(value); spans.append((i, j))
            i = j
        else:
            chars.append(text[i]); spans.append((i, i+1)); i += 1
    return ''.join(chars), spans


def recover(reply, quote):
    if not isinstance(quote, str) or not quote:
        return dict(status='empty', matches=0)
    candidates = {}
    for method, md, bullets in [('exact', False, False), ('whitespace', False, False),
                                ('emphasis_whitespace', True, False),
                                ('markdown_whitespace', True, True)]:
        if method == 'exact':
            source, target = reply, quote
            mapping = [(i, i+1) for i in range(len(reply))]
        else:
            source, mapping = _normal(reply, md, bullets)
            target, _ = _normal(quote, md, bullets)
        if not target or '\u2029' in target:
            continue
        start = 0
        while True:
            pos = source.find(target, start)
            if pos < 0:
                break
            a, b = mapping[pos][0], mapping[pos+len(target)-1][1]
            if method != 'exact':
                # Include adjacent emphasis delimiters when a match starts or
                # ends inside a marked phrase. The raw slice must round-trip.
                bounds = [(a, b)]
                if md:
                    bounds += [(a-left, b+right) for left in range(3) for right in range(3)
                               if a >= left and b+right <= len(reply)
                               and all(c in '*_' for c in reply[a-left:a] + reply[b:b+right])]
                valid = [(x, y) for x, y in bounds
                         if _normal(reply[x:y], md, bullets)[0] == target]
                if not valid:
                    start = pos + 1
                    continue
                a, b = min(valid, key=lambda z: z[1]-z[0])
            candidates.setdefault((a, b), method)
            start = pos + 1
    # Different mappings of one match can differ only by surrounding emphasis.
    # Prefer exact raw location if unique, but reject genuinely repeated text.
    exact = [span for span, method in candidates.items() if method == 'exact']
    if len(exact) == 1:
        a, b = exact[0]
        if all((x <= a and y >= b) or (a <= x and b >= y) for x, y in candidates):
            return dict(status='exact', start=a, end=b, original=reply[a:b], matches=1)
    if len(candidates) != 1:
        return dict(status='ambiguous' if candidates else 'unrecoverable', matches=len(candidates))
    (a, b), method = next(iter(candidates.items()))
    return dict(status=method, start=a, end=b, original=reply[a:b], matches=1)


def validate_structure(item, predicate_ids, schema):
    """Validate delivered V2 schema and mode consistency, without semantic repair."""
    item_schema = schema['properties']['items']['items']
    if set(item) != set(item_schema['required']):
        return 'keys'
    for key, spec in item_schema['properties'].items():
        if 'enum' in spec and item.get(key) not in spec['enum']:
            return 'enum:' + key
    if item['predicate_id'] not in predicate_ids or not isinstance(item['evidence_quote'], str):
        return 'id_or_quote_type'
    modes = {'yes': {'asserted', 'recommended'}, 'no': {'denied'},
             'conditional': {'conditional'}, 'not_addressed': {'absent'}, 'unknown': {'unknown'}}
    if item['assertion_mode'] not in modes[item['observed']]:
        return 'mode_mismatch'
    if item['observed'] in {'yes', 'no', 'conditional'} and not item['evidence_quote']:
        return 'missing_quote'
    if item['observed'] in {'not_addressed', 'unknown'} and item['evidence_quote']:
        return 'unexpected_quote'
    return None


def self_test():
    a = recover('Use **blue** now.', 'Use blue now.')
    assert a['original'] == 'Use **blue** now.'
    assert recover('Use\n blue now.', 'Use blue now.')['status'] == 'whitespace'
    for text, quote in [('A.\n\nB.', 'A. B.'), ('A middle B', 'A ... B'),
                        ('No permission', 'Permission denied'), ('one one', 'one'),
                        ('"hello world"', '"hello"'), ('x_y', 'xy'),
                        ('`"*ab*"`', '`"ab"`')]:
        assert recover(text, quote)['status'] in {'unrecoverable', 'ambiguous'}
    return 'CPU span-recovery tests passed; no semantic certification'


if __name__ == '__main__':
    print(self_test())
