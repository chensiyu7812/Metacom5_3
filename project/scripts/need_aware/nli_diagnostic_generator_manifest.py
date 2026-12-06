"""Connect existing candidates to four matched NOT_RUN Generator slots.

No tokenizer/model, response generation, training target or execution permission.
Oracle means source-AI annotations of existing candidates, not ideal new claims.
"""
import argparse
import hashlib
import json
from pathlib import Path

SYSTEM = ('Help the user with CURRENT_QUERY using the visible records. '
          'If a supplementary understanding is provided, treat it as fallible '
          'analysis, not new user evidence. Check it against the visible records '
          'and preserve uncertainty. A verification label is not psychological truth.')

def digest(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def build(old, root):
    target = root/'GENERATOR_MATCHED_INPUTS.private.jsonl'
    if target.exists():
        raise ValueError('Manifest already exists')
    plan = json.loads((root/'PLAN.private.json').read_text())
    results = dict(plan['prior_cache'])
    for line in (root/'NEW_PREDICTIONS.private.jsonl').read_text().splitlines():
        x = json.loads(line); results[x['pair']] = x
    auto = {t['key']:t for t in plan['tasks'] if t['arm']=='AUTO_STATEMENT'}
    ref = json.loads((old/'FINAL_AI_DIAGNOSIS.private.json').read_text())
    labels = {f'{x["input"]:02d}:{x["claim_id"]}':x['source_AI_body_review'] for x in ref['claim_reviews']}
    notes = {x['ordinal']:x for x in map(json.loads, (old/'RAW_SOURCE_REVIEW.private.jsonl').read_text().splitlines())}
    inputs = list(map(json.loads, (old/'INPUTS12.private.jsonl').read_text().splitlines()))
    manifest = []; payloads = []
    for i, row in enumerate(inputs, 1):
        obs = [x for x in plan['observations'] if x['input']==i]
        canonical = [x['claim'] for x in obs]
        base = row['messages'][1]['content']
        for arm in ('NONE', 'RAW', 'VERIFIED_AUTO', 'ORACLE_ANNOTATED'):
            supplement = []
            if arm != 'NONE':
                for x in obs:
                    item = dict(candidate=x['claim'], assessment=None)
                    if arm == 'VERIFIED_AUTO':
                        t = auto[x['key']]; value = results.get(t['pair'], {})
                        label = value.get('label', 'unresolved_capacity_or_uncompleted')
                        item['assessment'] = dict(native_nli=label,
                            accepted=label=='entailment' and x['claim'].get('epistemic_status')!='unknown',
                            independent_evidence_refs=t['refs'],
                            original_quotes_all_located=x['original']['located'],
                            original_quote_status_unchanged=True)
                    elif arm == 'ORACLE_ANNOTATED':
                        item['assessment'] = dict(source_AI_body_review=labels[x['key']],
                            field_notes=[n['issue'] for n in notes[i]['notes']
                                if x['claim']['id'] in n.get('claims', [])],
                            human_psychological_gold=False)
                    supplement.append(item)
            assert not supplement or [x['candidate'] for x in supplement] == canonical
            text = base + '\n\nSupplementary understanding:\n' + json.dumps(supplement, ensure_ascii=False)
            identity = f'evidence-followup-{i:02d}-{arm.lower()}'
            payload = dict(id=identity, input=i, arm=arm,
                messages=[dict(role='system', content=SYSTEM), dict(role='user', content=text)])
            payloads.append(payload)
            manifest.append(dict(id=identity, input=i, arm=arm, status='NOT_RUN',
                execution_authorized=False, base_visible_input_sha256=digest(base),
                candidate_sha256=digest(canonical) if supplement else None,
                candidate_count=len(supplement), payload_sha256=digest(payload),
                supplement_utf8_bytes=len(json.dumps(supplement, ensure_ascii=False).encode()),
                generator_model_seed_and_token_budget='not assigned; must be shared across matched arms',
                formal_48_contract_identity=False, training_target=False))
    assert len(manifest) == 48
    target.write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in payloads))
    (root/'GENERATOR_MANIFEST.private.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(dict(slots=48, generated=0, status='NOT_RUN', candidate_text_unchanged=True)))

if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--old', type=Path, required=True)
    p.add_argument('--root', type=Path, required=True); a = p.parse_args(); build(a.old, a.root)
