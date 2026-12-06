"""One bounded, post-hoc evidence diagnostic on PR82's unchanged candidates.

Automatic selection has no reference argument. Oracle IDs are joined only after
automatic selections are saved. No generation, hypothesis repair or graph update.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import time

LABELS = ('contradiction', 'entailment', 'neutral')
REVISION = '6c749ce3425cd33b46d187e45b92bbf96ee12ec7'
TREE = '731feaa9d5ac050259901848250bbea33ac9adb3016427f37101bab0dc3ce37d'

def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def pair_key(premise, hypothesis):
    return hashlib.sha256(json.dumps([' '.join(premise.split()),
        ' '.join(hypothesis.split())], ensure_ascii=False).encode()).hexdigest()

def automatic_refs(claim, ordered_refs):
    """Original valid citation IDs plus one immediate neighbor on either side."""
    seeds = {e['source_ref'] for e in claim.get('evidence', [])
             if e.get('source_ref') in ordered_refs}
    if not seeds:
        seeds = {'CURRENT_QUERY'}
    selected = set()
    for ref in seeds:
        i = ordered_refs.index(ref)
        selected.update(ordered_refs[max(0, i - 1):i + 2])
    return [r for r in ordered_refs if r in selected]

def hypothesis(claim, scoped=False):
    statement = claim['statement']
    if not scoped:
        return statement
    # Literal existing fields, including their errors. Never substitute gold scope.
    fields = '\n'.join(f'Candidate {k}: {json.dumps(claim.get(k, "unknown"), ensure_ascii=False)}'
                       for k in ('subject', 'time', 'condition'))
    return fields + '\nStatement: ' + statement

def render(refs, sources):
    return '\n'.join(f"{r} is a statement by the {'current user' if sources[r]['speaker']=='user' else 'earlier supporter'}: {sources[r]['text']}"
                     for r in refs)

def accepted(label, epistemic):
    return label == 'entailment' and epistemic != 'unknown'

def prepare(old, root, oracle_path):
    if (root/'PLAN.private.json').exists():
        raise ValueError('No replanning after freeze')
    rows = [json.loads(s) for s in (old/'INPUTS12.private.jsonl').read_text().splitlines()]
    bindings = {'INPUTS12.private.jsonl': sha(old/'INPUTS12.private.jsonl')}
    observations = []
    prior = {}
    automatic = []
    for i, row in enumerate(rows, 1):
        p = old/f'verification/{i:02d}.RESULT.private.json'
        v = json.loads(p.read_text()); bindings[str(p.relative_to(old))] = sha(p)
        sources = {s['source_ref']:s for s in row['sources']}
        sources['CURRENT_QUERY'] = dict(speaker='user', text=row['current_query'])
        for c in v['FLAT']:
            claim = c['claim']; key = f'{i:02d}:{claim["id"]}'
            observations.append(dict(key=key, input=i, claim=claim, original=c,
                                     sources=sources))
            refs = automatic_refs(claim, list(sources))
            automatic.append(dict(key=key, refs=refs,
                                  premise=render(refs, sources), reference_read=False))
            for z in c['cited_nli'] + c['visible_nli']:
                k = pair_key(z['premise'], claim['statement'])
                if k in prior and prior[k]['label'] != z['label']:
                    raise ValueError('Inconsistent prior cache')
                prior[k] = dict(premise=z['premise'], hypothesis=claim['statement'],
                                label=z['label'], probabilities=z['probabilities'],
                                origin='PR82_native_cache')
        for e in v['relations']:
            for z in e['nli']:
                prior[pair_key(z['premise'], e['hypothesis'])] = dict(
                    premise=z['premise'], hypothesis=e['hypothesis'], label=z['label'],
                    probabilities=z['probabilities'], origin='PR82_native_cache')
    assert len(observations) == 64 and len(prior) == 141
    dump(root/'AUTOMATIC_SELECTION.private.json', automatic)
    # The automatic artifact is complete before opening Oracle selections.
    oracle = json.loads(oracle_path.read_text())
    assert set(oracle['selections']) == {x['key'] for x in observations}
    tasks = []; pairs = {}
    for obs, auto in zip(observations, automatic):
        sources = obs['sources']; selected = oracle['selections'][obs['key']]
        assert selected and len(selected) == len(set(selected)) and set(selected) <= set(sources)
        refs = [r for r in sources if r in selected]
        for name, ev in [('AUTO', auto['refs']), ('ORACLE', refs)]:
            for scoped in (False, True):
                hyp = hypothesis(obs['claim'], scoped); premise = render(ev, sources)
                k = pair_key(premise, hyp)
                pairs[k] = dict(premise=premise, hypothesis=hyp)
                tasks.append(dict(key=obs['key'], arm=name+('_SCOPE' if scoped else '_STATEMENT'),
                    pair=k, refs=ev, original_quote_status_unchanged=True,
                    independent_full_record_evidence=True, oracle=name=='ORACLE'))
    new = [k for k in pairs if k not in prior]
    assert len(tasks) == 256 and len(new) <= 256
    dump(root/'PLAN.private.json', dict(observations=observations, tasks=tasks, pairs=pairs,
        new_pair_keys=new, prior_cache=prior, source_bindings=bindings,
        automatic_selection_sha256=sha(root/'AUTOMATIC_SELECTION.private.json'),
        oracle_selection_sha256=sha(oracle_path), claim_count=64))
    dump(root/'PRE_RUN_FREEZE.json', dict(plan_sha256=sha(root/'PLAN.private.json'),
        script_sha256=sha(Path(__file__)), policy_sha256=sha(root/'POLICY_FROZEN.json'),
        automatic_selection_sha256=sha(root/'AUTOMATIC_SELECTION.private.json'),
        oracle_selection_sha256=sha(oracle_path), tasks=256,
        new_unique_pairs=len(new), old_cache_unique_pairs=len(prior),
        new_pairs_cap=256, cpu_model_wall_cap_seconds=600,
        no_generation=True, hypotheses_not_corrected=True))
    print(json.dumps(dict(tasks=256, new_unique_pairs=len(new), cached=len(pairs)-len(new))))

def run(root):
    if (root/'RUN_STARTED.json').exists():
        raise ValueError('One execution only; no retries')
    freeze = json.loads((root/'PRE_RUN_FREEZE.json').read_text())
    assert sha(root/'PLAN.private.json') == freeze['plan_sha256']
    assert sha(Path(__file__)) == freeze['script_sha256']
    assert sha(root/'POLICY_FROZEN.json') == freeze['policy_sha256']
    started = time.monotonic()
    def timeout(*args):
        raise TimeoutError('600 second CPU model wall cap')
    signal.signal(signal.SIGALRM, timeout); signal.alarm(595)
    dump(root/'RUN_STARTED.json', dict(one_attempt=True, wall_cap_seconds=600))
    os.environ.update(CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1',
                      TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false')
    plan = json.loads((root/'PLAN.private.json').read_text())
    predictions = {}; error = None; attempted = 0; skipped = []; max_tokens = 0
    try:
        import torch
        from metacom_pm.v1_5_support_need_bakeoff import FrozenSupportNeedNLIScorer, FrozenSupportNeedNLISpec
        torch.set_num_threads(4); torch.set_num_interop_threads(1)
        spec = FrozenSupportNeedNLISpec(candidate_id='evidence-diagnostic-native-nli',
            model_id='cross-encoder/nli-deberta-v3-base', revision=REVISION,
            snapshot_tree_sha256=TREE, max_length=512)
        scorer = FrozenSupportNeedNLIScorer.load(spec, device='cpu', batch_size=4)
        dump(root/'NLI_BINDING.json', scorer.binding.model_dump(mode='json'))
        valid = []
        for k in plan['new_pair_keys']:
            p = plan['pairs'][k]
            n = len(scorer.tokenizer(' '.join(p['premise'].split()),
                ' '.join(p['hypothesis'].split()), truncation=False)['input_ids'])
            max_tokens = max(max_tokens, n)
            if n > 512:
                skipped.append(dict(pair=k, tokens=n, reason='capacity_no_truncation'))
            else:
                valid.append((k, n))
        assert len(valid) <= 256
        with (root/'NEW_PREDICTIONS.private.jsonl').open('x') as log:
            for j in range(0, len(valid), 4):
                batch = valid[j:j+4]; attempted += len(batch)
                probs = scorer.score([plan['pairs'][k]['premise'] for k,n in batch],
                                     [plan['pairs'][k]['hypothesis'] for k,n in batch])
                for (k,n), pr in zip(batch, probs):
                    value = dict(pair=k, label=LABELS[int(pr.argmax())],
                                 probabilities=pr.tolist(), tokens=n, origin='new_CPU_inference')
                    predictions[k] = value; log.write(json.dumps(value)+'\n'); log.flush()
                print(json.dumps(dict(completed=len(predictions), seconds=time.monotonic()-started)), flush=True)
    except Exception as exc:
        error = type(exc).__name__ + ': ' + str(exc)
    finally:
        signal.alarm(0)
        dump(root/'RUN_SUMMARY.json', dict(new_unique_pairs_planned=len(plan['new_pair_keys']),
            new_pairs_attempted=attempted, new_pairs_completed=len(predictions),
            skipped=skipped, max_new_pair_tokens=max_tokens,
            wall_seconds=time.monotonic()-started, error=error, retries=0,
            generation_calls=0, GPU=False, external_model_api=False))
    if error:
        raise RuntimeError(error)

if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('action', choices=['prepare', 'run'])
    p.add_argument('--root', type=Path, required=True); p.add_argument('--old', type=Path)
    p.add_argument('--oracle', type=Path); a = p.parse_args()
    if a.action == 'prepare': prepare(a.old, a.root, a.oracle)
    else: run(a.root)
