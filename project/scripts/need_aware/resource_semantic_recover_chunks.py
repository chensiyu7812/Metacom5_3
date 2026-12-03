#!/usr/bin/env python3
"""Recover historical MiniCheck chunk text on CPU, against recorded chunk hashes.

Uses the installed, pinned official chunker and local tokenizer, never a model
engine. Original scores and files are untouched. Output is supplementary evidence,
not a new inference run or semantic admission decision. Refuse any mismatch.
"""
import argparse
from collections import Counter
import hashlib
import inspect
import json
import os
from pathlib import Path

from resource_semantic_calibration import rows, sha, unique, write_json, write_rows


def recover(semver, pool, out):
    if os.environ.get('CUDA_VISIBLE_DEVICES') != '':
        raise ValueError('set CUDA_VISIBLE_DEVICES="" for this CPU-only recovery')
    if os.environ.get('HF_HUB_OFFLINE') != '1':
        raise ValueError('set HF_HUB_OFFLINE=1; only existing local assets allowed')
    semver, pool, out = map(Path, (semver, pool, out))
    identity_path = semver / 'plan/SEMVER_IDENTITY.json'
    identity = json.loads(identity_path.read_text())['minicheck']
    receipt_path = semver / 'models/FETCH_RECEIPT.json'
    receipt = json.loads(receipt_path.read_text())
    snapshot = Path(receipt['minicheck_snapshot'])
    if snapshot.name != identity['model']['commit']:
        raise ValueError('tokenizer snapshot is not pinned model revision')
    token_model = snapshot / 'tokenizer.model'
    if sha(token_model) != identity['model']['weights']['tokenizer.model']['sha256']:
        raise ValueError('tokenizer bytes changed')
    os.environ['NLTK_DATA'] = identity['nltk_data']['path']
    import nltk
    from transformers import AutoTokenizer
    from minicheck.inference import LLMCheck
    from minicheck.utils import SYSTEM_PROMPT, USER_PROMPT

    # __init__ constructs a vLLM GPU engine: intentionally never invoke it.
    official = Path(inspect.getfile(LLMCheck))
    frozen = Path(identity['code']['frozen_copy']) / 'minicheck/inference.py'
    if sha(official) != sha(frozen):
        raise ValueError('installed chunker differs from pinned official source')
    checker = LLMCheck.__new__(LLMCheck)
    checker.tokenizer = AutoTokenizer.from_pretrained(
        str(snapshot), trust_remote_code=True, local_files_only=True)
    checker.chunk_size = identity['settings']['max_model_len'] - 300
    checker.doc_chunk_cache = {}
    checker.operating_mode = 'bespoke'
    checker.user_prompt, checker.system_prompt = USER_PROMPT, SYSTEM_PROMPT

    m_file = semver / 'stages/stage0/b_minicheck/M.jsonl'
    pair_file = m_file.with_name('pairs.jsonl')
    view_file = pool / 'runtime/views.private.jsonl'
    inputs = [identity_path, receipt_path, official, frozen, token_model,
              m_file, pair_file, view_file]
    inputs += sorted(p for p in snapshot.iterdir() if p.suffix in ('.json', '.py'))
    before = {str(p): sha(p) for p in inputs}
    original = rows(m_file)
    unique(original, 'pair_id')
    pairs = unique(rows(pair_file), 'pair_id')
    if set(pairs) != {r['pair_id'] for r in original}:
        raise ValueError('incomplete/duplicate historical M pair set')
    needed = {r['view_id'] for r in original}
    views = unique((v for v in rows(view_file) if v['view_id'] in needed), 'view_id')
    recovered = []
    for r in original:
        pair = pairs[r['pair_id']]
        if any(r[k] != v for k, v in pair.items()) or r['status'] != 'ok':
            raise ValueError('M result does not match original scored request')
        doc, claim = views[r['view_id']]['document'], r['claim']
        chunks = checker.get_all_chunks_per_doc(doc, claim)['doc_chunks']
        hashes = [hashlib.sha256(c.encode()).hexdigest() for c in chunks]
        if hashes != r['chunk_sha256'] or len(chunks) != r['n_chunks']:
            raise ValueError(f'cannot reproduce historical chunks: {r["pair_id"]}')
        if 'used_chunks' in r and r['used_chunks'] != chunks:
            raise ValueError('stored text conflicts with recovered text')
        sentences = nltk.sent_tokenize(claim)
        encode = lambda s: len(checker.tokenizer(s, add_special_tokens=False)['input_ids'])
        lengths = [encode(checker.apply_chat_template(c, s)) for c in chunks for s in sentences]
        if (encode(doc) != r['doc_native_tokens'] or
                max(lengths) != r['max_prompt_native_tokens'] or
                len(sentences) != r['claim_sentences']):
            raise ValueError('native tokenizer/claim splitting no longer matches run')
        if (len(r['support_prob_per_chunk']) != len(chunks) or
                any(len(x) != len(sentences) for x in r['support_prob_per_chunk'])):
            raise ValueError('official probability matrix shape mismatch')
        whole = ''.join(''.join(chunks).split()) == ''.join(doc.split())
        if whole != r['coverage_whole_document']:
            raise ValueError('whole-document coverage mismatch')
        recovered.append(dict(r, used_chunks=chunks, prompt_native_tokens=lengths))
    for p, digest in before.items():
        if sha(p) != digest:
            raise ValueError(f'input changed during CPU recovery: {p}')
    out.mkdir(parents=True, exist_ok=False)
    target = out / 'M.recovered.private.jsonl'
    write_rows(target, recovered)
    report = dict(schema='naa-minicheck-historical-chunk-recovery-v1',
        status='all_historical_chunk_hashes_and_native_lengths_reproduced',
        inference_repeated=False, gpu_seconds=0, scores_changed=False,
        historical_output_rewritten=False, model_commit=identity['model']['commit'],
        official_code_commit=identity['code']['commit'],
        model_engine_initialized=False, recovery_method='official LLMCheck chunking + pinned local tokenizer',
        pairs=len(recovered), tasks=len({r['example_id'] for r in recovered}),
        views=len(views), chunks=dict(Counter(r['n_chunks'] for r in recovered)),
        all_whole_document=all(r['coverage_whole_document'] for r in recovered),
        labels=dict(Counter(r['pred_label'] for r in recovered)),
        doc_native_tokens_max=max(r['doc_native_tokens'] for r in recovered),
        prompt_native_tokens_max=max(r['max_prompt_native_tokens'] for r in recovered),
        inputs=before, files={target.name: sha(target)},
        qualification='Recovered missing text, not semantic calibration; historical binary scores are not admission labels.')
    write_json(out / 'MANIFEST.json', report)
    return {k: v for k, v in report.items() if k not in ('inputs', 'files')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('semver', 'pool', 'out'):
        parser.add_argument('--' + name, required=True)
    print(json.dumps(recover(**vars(parser.parse_args())), indent=2))
