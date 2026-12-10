#!/usr/bin/env python3
"""Exact context linkage to MSC TRAIN only; does not confer training rights."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import re
import tarfile
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--msc',type=Path,required=True);p.add_argument('--facts',type=Path,required=True)
p.add_argument('--out',type=Path,required=True);a=p.parse_args()
# Optional data dependency is unnecessary for CLI help or argument validation.
import pyarrow.parquet as pq

normalize=lambda s:' '.join(re.sub(r'[^a-z0-9]+',' ',s.lower()).split())
index=defaultdict(set)
with tarfile.open(a.msc) as archive:
    for member in archive.getmembers():
        if '/msc_dialogue/session_' not in member.name or not member.name.endswith('/train.txt'):continue
        for line in archive.extractfile(member):
            row=json.loads(line);key=row['metadata']['initial_data_id']
            for session in [row]+row['previous_dialogs']:
                for msg in session['dialog']:
                    text=normalize(msg['text'])
                    if len(text)>=20:index[text].add(key)
rows=pq.read_table(a.facts).to_pylist();links=[]
for i,row in enumerate(rows):
    hits=sorted(index.get(normalize(row['context']),set()))
    links.append(dict(annotation_row=i,context_sha256=hashlib.sha256(row['context'].encode()).hexdigest(),
        matched_train_roots=hits,status='unique_train_context_match' if len(hits)==1 else 'ambiguous_train_match' if hits else 'unresolved',
        scope='Exact normalized utterance context in native train only; no test content read; not rights or full family clearance'))
a.out.mkdir(parents=True,exist_ok=False)
(a.out/'links.private.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in links))
summary=dict(rows=len(links),status_counts=dict(Counter(x['status'] for x in links)),training_admitted=0,
             raw_field_names=list(rows[0]),test_content_read=False)
(a.out/'SUMMARY.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))
