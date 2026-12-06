#!/usr/bin/env python3
"""Independent CPU byte/lineage reader check, no tokenizer or model loading."""
import argparse
import json
import subprocess
from pathlib import Path
from metacom_pm.need_aware.data import gpref as G
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.runtime import training as T


def rows(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def sha(p):return G.sha(p.read_bytes())


def verify(root, prefeval=None):
    for f in json.loads((root/'ARTIFACT_MANIFEST.json').read_text())['artifacts']:
        if sha(root/f['name'])!=f['sha256']:raise ValueError('artifact changed: '+f['name'])
    source=json.loads((root/'SOURCE_MANIFEST.json').read_text())
    for d in source['dependencies']:
        if sha(Path(d['path']))!=d['sha256']:raise ValueError('source dependency changed: '+d['path'])
    originals={r['source_id']:r for r in rows(root/'OFFICIAL820.private.jsonl')}
    allocation={r['source_id']:r for r in rows(root/'FAMILY_ALLOCATION_FROZEN.jsonl')}
    source_joins=None
    if prefeval is not None:
        selected=[r for r in allocation.values() if r['disposition'] in ('fit','dev')]
        for topic in {r['topic'] for r in selected}:
            chosen=[r for r in selected if r['topic']==topic]
            rel=f'benchmark_dataset/explicit_preference/{topic}.json'
            data=(prefeval/rel).read_bytes()
            committed=subprocess.check_output(['git','-C',str(prefeval),'show',source['prefeval']['revision']+':'+rel])
            if data!=committed:raise ValueError('explicit source differs from pinned revision')
            picked=G.selected_array_rows(data,{r['source_row'] for r in chosen})
            for r in chosen:
                if any(picked[r['source_row']][k]!=originals[r['source_id']][k] for k in ('preference','question')):
                    raise ValueError('original source coordinate differs')
        source_joins=len(selected)
    bg=json.loads((root/'BACKGROUND.private.json').read_text())
    fit=rows(root/'Gpref.fit.private.jsonl');dev=rows(root/'DEV_NATURAL.private.jsonl')
    forbidden=set((root/'FORBIDDEN_FAMILIES.txt').read_text().split())
    T.validate_fit_rows(fit,forbidden_owners=forbidden,forbidden_families=forbidden)
    for r in fit:
        sid=r['example_id'].removeprefix('gpref:');orig=originals[sid]
        if r['chosen']!=orig['response_to_q'] or r['messages']!=G.messages(orig,bg['fit']):
            raise ValueError('source target or context changed')
        if allocation[sid]['disposition']!='fit' or r['messages_sha256']!=digest(r['messages']):
            raise ValueError('fit allocation/hash differs')
    for r in dev:
        if r['messages']!=G.messages(originals[r['task_id']],bg['dev']) or allocation[r['task_id']]['disposition']!='dev':
            raise ValueError('dev allocation/context differs')
    requests=rows(root/'EVAL_REQUESTS.private.jsonl')
    by={(r['protocol'],r['task_id'],r['arm']):r for r in requests}
    if len(by)!=len(requests):raise ValueError('duplicate evaluation request')
    for (protocol,tid,arm),r in by.items():
        if any(k in r for k in ('gold','chosen','preference','source_response','atom_supervision')):
            raise ValueError('sidecar in inference request')
        if r['messages_sha256']!=digest(r['messages']):raise ValueError('request input changed')
        if arm=='G0_normal' and by[protocol,tid,'Gpref_normal']['messages']!=r['messages']:
            raise ValueError('G0/Gpref prompt mismatch')
    # Compare inherited caches to their pre-existing seals, opening no further raw source.
    dep={Path(x['path']).name:Path(x['path']) for x in source['dependencies']}
    old=dep['FREEZE.json'].parent
    frozen=json.loads((old/'FREEZE.json').read_text())['artifacts']
    for rel in ['audit/prefeval_families.jsonl',*[f'targets/{s}.jsonl' for s in ('fit','tune','development')]]:
        if sha(old/rel)!=frozen[rel]:raise ValueError('old source seal differs')
    legacy=dep['prefeval_audit.private.jsonl'].parent
    seal=json.loads((legacy/'data_manifest.json').read_text())
    if isinstance(seal,dict) and 'artifacts' in seal:seal=seal['artifacts']
    # Old resource manifest stores a list under files, with relative paths.
    if isinstance(seal,dict) and 'files' in seal:seal=seal['files']
    if isinstance(seal,list):
        lookup={x.get('path',x.get('name')):x['sha256'] for x in seal}
    else:lookup=seal
    for rel in ('prefeval_audit.private.jsonl','prefeval_sft.filtered.jsonl'):
        expected=lookup.get(rel)
        if isinstance(expected,dict):expected=expected['sha256']
        if expected is None or sha(legacy/rel)!=expected:raise ValueError('legacy seal differs: '+rel)
    open_dev=dep['Open-dev.runtime.private.jsonl'].parent
    sealed=json.loads((open_dev.parent/'MANIFEST.json').read_text())
    for name in ('Open-dev.runtime.private.jsonl','Open-dev.gold.private.jsonl'):
        if sha(open_dev/name)!=sealed['eval/'+name]:raise ValueError('Open-dev seal differs')
    return dict(status='PASS',fit=len(fit),dev=len(dev),requests=len(requests),full_target_identity=True,
                prompt_and_gold_separation=True,old_seals_verified=True,source_joins=source_joins,gpu_started=False)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--out',type=Path)
    p.add_argument('--prefeval',type=Path,help='Optional pinned local repo for selective source-coordinate checks')
    a=p.parse_args();result=verify(a.bundle,a.prefeval);text=json.dumps(result,indent=2)+'\n'
    if a.out:a.out.write_text(text)
    print(text)
