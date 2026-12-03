#!/usr/bin/env python3
"""Render a private, offline human-review queue; never infer human decisions."""
import argparse
import hashlib
import json
from pathlib import Path


def render(rows, output):
    payload = json.dumps(rows, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    template = Path(__file__).with_suffix('.html').read_text()
    # JSON inside script must not terminate the element, even for hostile evidence.
    template = template.replace('__PAYLOAD__', payload.replace('<', '\\u003c'))
    template = template.replace('__DIGEST__', digest)
    Path(output).write_text(template)
    return digest


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--input', required=True)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    print(render([json.loads(s) for s in Path(a.input).read_text().splitlines() if s], a.output))
