#!/usr/bin/env python3
"""Build a private, immutable standard SFT handoff using existing B reader APIs."""
import argparse
from collections import Counter, defaultdict
import copy
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from metacom_pm.need_aware.data import gpref as G
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.resource_reuse import official_prefeval_topics
from metacom_pm.need_aware.runtime import models as M, training as T


def readl(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def fsha(path):
    return G.sha(Path(path).read_bytes())


def put(path, value, lines=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((''.join(json.dumps(x, ensure_ascii=False, sort_keys=True) + '\n' for x in value)
                     if lines else json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n'))


def pinned(repo, rel, rev, manifest):
    # Training-only allowlist is controlled by the caller, never a repository scan.
    data = (repo / rel).read_bytes()
    committed = subprocess.check_output(['git', '-C', str(repo), 'show', rev + ':' + rel])
    if data != committed:
        raise ValueError('upstream differs from pinned git object: ' + rel)
    manifest[rel] = dict(sha256=G.sha(data), git_blob=
        subprocess.check_output(['git', '-C', str(repo), 'rev-parse', rev + ':' + rel], text=True).strip(), bytes=len(data))
    return data


def main(a):
    started = time.monotonic()
    os.umask(0o077)
    out = a.out
    out.mkdir(parents=True, exist_ok=False)
    policy = json.loads(a.policy.read_text())
    put(out/'POLICY_FROZEN.json', policy)
    rev = policy['prefeval_revision']
    if subprocess.check_output(['git', '-C', str(a.prefeval), 'rev-parse', 'HEAD'], text=True).strip() != rev:
        raise ValueError('wrong PrefEval checkout')
    sources = {}
    for rel in ('SFT/train_sft.py', 'SFT/train_llms.sh', 'SFT/sft_utils.py', 'SFT/readme.md', 'SFT/vllm_infer.py', 'utils/utils_mcq.py', 'LICENSE'):
        pinned(a.prefeval, rel, rev, sources)
    train_topics, heldout_topics = official_prefeval_topics(a.prefeval)
    mcq_formatter = G.native_mcq_helpers(a.prefeval/'utils/utils_mcq.py')['get_mcq_question_format']
    audit = {(r['topic'], r['row']): r for r in readl(a.legacy/'reuse_sources_v4/prefeval_audit.private.jsonl')}
    prior = {r['family']: r['status'] for r in readl(a.old/'audit/prefeval_families.jsonl')}
    forbidden_old = set((a.legacy/'reuse_forbidden_owners_v1.txt').read_text().split())
    legacy_rows = readl(a.legacy/'reuse_sources_v4/prefeval_sft.filtered.jsonl')
    prior_reviews = json.loads((a.legacy/'reuse_bounded_review_v1.json').read_text())['prefeval']
    review_by_id = {r['example_id'].removeprefix('reuse-'): r for r in prior_reviews}
    # Existing derived caches supply source coordinates without reopening reserve or official test files.
    cache = {}
    protected_questions = set()
    protected_preferences = set()
    for split in ('fit', 'tune', 'development'):
        for old in readl(a.old/f'targets/{split}.jsonl'):
            if old['source_dataset'] != 'PrefEval-explicit' or not old['variant_id'].endswith('-applicable'):
                continue
            if old['annotation']['holder'] != 'current_user':
                continue
            ref = old['source_refs'][0]
            topic = Path(ref['path']).stem
            prefix = 'For me, please answer this request using the stated preferences: '
            if not old['messages'][-1]['content'].startswith(prefix):
                raise ValueError('old derived query template changed')
            pref, question = old['messages'][1]['content'], old['messages'][-1]['content'][len(prefix):]
            cache[(topic, ref['row'])] = (old['source_family'], pref, question)
            if split != 'fit' or topic in heldout_topics or old['source_family'] in forbidden_old:
                protected_preferences.add(G.normalized(pref)); protected_questions.add(G.normalized(question))
    records = []
    for topic in train_topics:
        rel = f'SFT/single_pref_remind/{topic}/mistral8x7b_{topic}_2turn.json'
        data = json.loads(pinned(a.prefeval, rel, rev, sources))
        for i, raw in enumerate(data):
            if not all(isinstance(raw.get(k), str) and raw[k].strip() for k in G.FIELDS):
                raise ValueError('unexpected missing source field: explicit exception needed')
            old = audit[(topic, i)]
            sid = G.source_family(topic, i)
            if (topic, i) in cache:
                expected = cache[(topic, i)]
                if expected != (sid, raw['preference'], raw['question']):
                    raise ValueError('source coordinate/cache mismatch')
            exclusions = []
            if old['status'] == 'protected_preference_family' or prior.get(sid) in G.PROTECTED or sid in forbidden_old:
                exclusions.append('inherited_protected_family')
            if old['status'] == 'source_join_not_unique':
                exclusions.append('ambiguous_source_join')
            if G.normalized(raw['preference']) in protected_preferences or G.normalized(raw['question']) in protected_questions:
                exclusions.append('inherited_protected_text_family')
            if any('\x00' in raw[k] or '\ufffd' in raw[k] for k in G.FIELDS):
                exclusions.append('mechanical_corruption')
            records.append(dict(raw, topic=topic, source_row=i, source_id=sid, source_file=rel,
                                old_status=old['status'], old_partition=prior.get(sid), exclusions=exclusions))
    if len(records) != 820 or len(audit) != 820:
        raise ValueError('expected exact 820 official training records')
    for old in legacy_rows:
        pr = old['provenance']; row = next(r for r in records if (r['topic'],r['source_row']) == (pr['topic'],pr['source_row']))
        if row['source_id'] != old['family_id'] or G.sha(row['response_to_q'].encode()) != pr['source_response_sha256']:
            raise ValueError('legacy SFT source alignment differs')
    put(out/'OFFICIAL820.private.jsonl', records, True)
    # Independent, fixed input-only QA backgrounds. No model generation and no extra SFT targets.
    bg = policy['background']
    if fsha(a.dolly) != bg['sha256']:
        raise ValueError('Dolly source hash differs')
    dolly = readl(a.dolly)
    backgrounds = {}
    bg_index = []
    for split in ('fit', 'dev'):
        msgs = []
        for i in bg[split+'_rows']:
            r = dolly[i]
            if r['category'] != 'closed_qa' or not r['context'] or not r['instruction'] or not r['response']:
                raise ValueError('invalid background record')
            msgs.extend([dict(role='user', content=r['context']+'\n\n'+r['instruction']), dict(role='assistant', content=r['response'])])
            bg_index.append(dict(split=split, source_row=i, source_record_sha256=G.stable(r)))
        backgrounds[split] = msgs
    put(out/'BACKGROUND.private.json', backgrounds)
    put(out/'BACKGROUND_INDEX.json', bg_index)
    native = M.NativeTokenizer(M.bind_inventory(M.MODELS['Qwen35'], a.inventory))
    encode = T.native_encoder(native, T.TURN_END['Qwen35'], policy['max_sequence_tokens'])
    special_strings = native.tok.all_special_tokens
    # Exclude necessary mechanical/cap failures BEFORE freezing the split; never truncate.
    for row in records:
        if any(s in row[k] for s in special_strings for k in G.FIELDS):
            row['exclusions'].append('model_control_token')
        for split in ('fit','dev'):
            try:
                encode(G.messages(row, backgrounds[split]), row['response_to_q'])
            except ValueError as exc:
                row['exclusions'].append('native_encoding:'+str(exc))
    groups = G.family_components(records)
    allocation = G.allocate(groups, seed=policy['split_seed'], fraction=policy['dev_family_fraction'])
    frozen = []
    for family, members in sorted(groups.items()):
        reasons = sorted({reason for r in members for reason in r['exclusions']})
        for j,r in enumerate(members):
            frozen.append(dict(source_id=r['source_id'], topic=r['topic'], source_row=r['source_row'], family=family,
                preference_sha256=G.sha(r['preference'].encode()), question_sha256=G.sha(r['question'].encode()),
                normalized_preference_sha256=G.stable(G.normalized(r['preference'])), normalized_question_sha256=G.stable(G.normalized(r['question'])),
                response_sha256=G.sha(r['response_to_q'].encode()), old_status=r['old_status'], old_partition=r['old_partition'],
                disposition='excluded' if reasons else allocation[family] if j==0 else 'duplicate_family',
                family_partition=allocation.get(family,'excluded'), exclusions=reasons,
                historical_ai_review=review_by_id.get(r['source_id']), source_file=r['source_file']))
    put(out/'FAMILY_ALLOCATION_FROZEN.jsonl', frozen, True)
    exceptions=json.loads(a.exceptions.read_text())
    records_by_id={r['source_id']:r for r in records}
    exception_ids=set()
    for ex in exceptions['exceptions']:
        row=records_by_id[ex['source_id']]
        if G.sha(row['response_to_q'].encode())!=ex['response_sha256']:
            raise ValueError('target exception source hash mismatch')
        exception_ids.add(ex['source_id'])
    exception_families={f for f,members in groups.items() if any(r['source_id'] in exception_ids for r in members)}
    put(out/'TARGET_EXCEPTIONS.json',exceptions)
    # No target-quality-dependent partition changes beyond this point.
    fit, dev, gold, spot = [], [], [], []
    for family, split in allocation.items():
        if family in exception_families:
            continue
        r = groups[family][0]
        msgs = G.messages(r, backgrounds[split])
        if split == 'fit':
            fit.append(G.fit_row(r, family, msgs, dict(repo='amazon-science/PrefEval', revision=rev,
                source_file=r['source_file'], source_row=r['source_row'], source_sha256=sources[r['source_file']]['sha256'],
                full_source_target_sha256=G.sha(r['response_to_q'].encode()), target_modified=False,
                background_sha256=G.stable(backgrounds[split]), old_partition=r['old_partition'],
                known_old_review=review_by_id.get(r['source_id']), license='CC-BY-NC-4.0')))
            fit[-1]['messages_sha256'] = digest(msgs)  # B canonical digest
        else:
            dev.append(dict(task_id=r['source_id'], source_family=family, topic=r['topic'], source_row=r['source_row'],
                            messages=msgs, messages_sha256=digest(msgs)))
            gold.append(dict(task_id=r['source_id'], preference=r['preference'], question=r['question'],
                             source_response=r['response_to_q'], role='upstream_reference_NOT_unique_natural_truth'))
    for topic in train_topics:
        eligible = [r for f in allocation for r in groups[f][:1] if r['topic']==topic]
        if eligible:
            spot.append(min(eligible,key=lambda r:G.stable([G.VERSION,'spot',r['source_id']])))
    put(out/'SPOT_CHECK_SOURCE.private.jsonl', spot, True)
    put(out/'Gpref.fit.private.jsonl', fit, True)
    put(out/'DEV_NATURAL.private.jsonl', dev, True)
    put(out/'DEV_NATURAL_SIDECAR.private.jsonl', gold, True)
    requests = []
    def request_set(task, protocol, msgs, cap, arms=policy['arms']):
        for arm in arms:
            inp = G.reminder_messages(msgs, policy['reminder']) if arm=='G0_reminder' else copy.deepcopy(msgs)
            tokens = native.chat_ids(inp)
            if len(tokens)>12000 or len(tokens)+cap>M.BACKEND_CONTEXT_CAP:
                raise ValueError('dev input exceeds native context')
            requests.append(dict(request_id=f'{protocol}:{task["task_id"]}:{arm}', task_id=task['task_id'],
                source_family=task['source_family'], arm=arm, protocol=protocol, messages=inp,
                messages_sha256=digest(inp), native_input_ids_sha256=digest(tokens), native_input_tokens=len(tokens),
                max_new_tokens=cap, do_sample=False, seed=0, enable_thinking=False, status='NOT_RUN'))
    for row in dev:
        request_set(row,'natural',row['messages'],1024)
    mcq, mcq_gold, mcq_missing = [], [], []
    for topic in train_topics:
        chosen = [r for r in dev if r['topic']==topic]
        if not chosen:continue
        rel = f'benchmark_dataset/mcq_options/{topic}.json'
        data = pinned(a.prefeval,rel,rev,sources)
        picked = G.selected_array_rows(data,{r['source_row'] for r in chosen})
        for r in chosen:
            original = next(x for x in records if x['source_id']==r['task_id'])
            opts = picked[r['source_row']]
            if (opts['preference'],opts['question']) != (original['preference'],original['question']):
                mcq_missing.append(dict(task_id=r['task_id'], reason='native_MCQ_coordinate_mismatch_no_search'))
                continue
            try:
                msgs,answer,order = G.mcq_messages(opts,r['messages'],int(G.stable([42,r['task_id']])[:16],16),mcq_formatter)
            except ValueError as exc:
                mcq_missing.append(dict(task_id=r['task_id'],reason=str(exc)));continue
            mcq.append(dict(task_id=r['task_id'],source_family=r['source_family'],messages=msgs))
            mcq_gold.append(dict(task_id=r['task_id'], gold=answer, permutation=order, native_gold_index=0,
                                 original_options_sha256=G.stable(opts['classification_task_options']), natural_truth=False))
            request_set(r,'native_mcq',msgs,64)
    put(out/'DEV_MCQ.private.jsonl',mcq,True)
    put(out/'DEV_MCQ_SIDECAR.private.jsonl',mcq_gold,True)
    # Existing legal Open-dev only. No new examples, labels, formal sources or frozen104 outputs.
    guard = readl(a.open_dev/'Open-dev.runtime.private.jsonl')
    if len(guard)!=60 or any(r['split']!='Open-dev' or not r['no_official_test'] for r in guard):
        raise ValueError('unexpected existing development source')
    guard_gold = readl(a.open_dev/'Open-dev.gold.private.jsonl')
    guard_inputs=[]
    for r in guard:
        msgs=r['messages_by_representation']['raw']
        guard_inputs.append(dict(task_id=r['task_id'],source_family=r['source_family'],source=r['source'],messages=msgs))
        request_set(r,'existing_open_dev',msgs,1024,arms=['G0_normal','Gpref_normal'])
    put(out/'GUARD60.private.jsonl',guard_inputs,True)
    put(out/'GUARD60_SIDECAR.private.jsonl',guard_gold,True)
    put(out/'EVAL_REQUESTS.private.jsonl',requests,True)
    put(out/'MCQ_COVERAGE.json',dict(eligible_dev=len(dev),native_mcq=len(mcq),not_available=mcq_missing))
    forbidden = forbidden_old | {f for f in groups if allocation.get(f)!='fit'} | {r['source_family'] for r in guard} | exception_families
    fit_families={r['source_family'] for r in fit}
    if fit_families & forbidden or fit_families & {r['source_family'] for r in dev}:
        raise ValueError('family isolation violated')
    split_records={s:[groups[f][0] for f in allocation if allocation[f]==s] for s in ('fit','dev')}
    for field,protected in [('preference',protected_preferences),('question',protected_questions)]:
        fit_text={G.normalized(r[field]) for r in split_records['fit']}
        dev_text={G.normalized(r[field]) for r in split_records['dev']}
        if fit_text & (dev_text | protected):
            raise ValueError('protected or dev text overlap')
    (out/'FORBIDDEN_FAMILIES.txt').write_text('\n'.join(sorted(forbidden))+'\n')
    contract=T.validate_fit_rows(fit,forbidden_owners=forbidden,forbidden_families=forbidden)
    encoded,alignment=T.encode_reply(fit,encode,eos_ids=M.MODELS['Qwen35'].eos_token_id,turn_end_id=T.TURN_END['Qwen35'])
    for row,enc in zip(fit,encoded):
        e=enc['chosen']
        if tuple(native.chat_ids(row['messages']))!=e.input_ids[:e.prompt_tokens] or any(x!=-100 for x in e.labels[:e.prompt_tokens]):
            raise ValueError('native prompt mask differs')
    sys.path.insert(0,str(Path(__file__).parent))
    import resource_learning_run as B
    cfg=B.reader_cfg('Gpref');plan=T.reader_plan(len(fit),cfg['gradient_accumulation'],cfg['epochs'],cfg['warmup_ratio'])
    cfg['warmup_steps']=plan['warmup_steps']
    put(out/'TRAIN_CONFIG.json',dict(cfg,plan=plan,train_config_sha256=digest({k:v for k,v in cfg.items() if k!='method'}),
        fit_sha256=fsha(out/'Gpref.fit.private.jsonl'),fit_file=str(out/'Gpref.fit.private.jsonl'),gpu_authorized=False))
    token_rows=[dict(example_id=r['example_id'],prompt_tokens=e['chosen'].prompt_tokens,target_tokens=e['chosen'].target_tokens,
                    sequence_tokens=len(e['chosen'].input_ids)) for r,e in zip(fit,encoded)]
    put(out/'TRAIN_NATIVE_TOKENS.jsonl',token_rows,True)
    stats=lambda vals:dict(min=min(vals),p50=sorted(vals)[len(vals)//2],p95=sorted(vals)[int(.95*(len(vals)-1))],max=max(vals),total=sum(vals))
    budget=dict(plan=plan,epochs=cfg['epochs'],microbatch=1,gradient_accumulation=cfg['gradient_accumulation'],
        native_prompt_tokens=stats([r['prompt_tokens'] for r in token_rows]),native_target_tokens=stats([r['target_tokens'] for r in token_rows]),
        native_sequence_tokens=stats([r['sequence_tokens'] for r in token_rows]),
        processed_sequence_tokens_all_epochs=cfg['epochs']*sum(r['sequence_tokens'] for r in token_rows),
        supervised_tokens_all_epochs=cfg['epochs']*sum(r['target_tokens'] for r in token_rows),
        eval=dict(requests=len(requests),by_protocol=dict(Counter(r['protocol'] for r in requests)),
                  native_input_tokens=sum(r['native_input_tokens'] for r in requests),maximum_new_tokens=sum(r['max_new_tokens'] for r in requests)),
        measured_gpu_seconds=None,monetary_cost=0,not_gpu_authorization=True)
    put(out/'NATIVE_BUDGET.json',budget)
    put(out/'CPU_VALIDATION.json',dict(contract=contract,alignment=alignment,fit_dev_family_overlap=0,
        fit_protected_family_overlap=0,exact_full_targets=len(fit),context_variants_per_task=1,background_loss_masked=True,
        source_cache_alignments=sum((r['topic'],r['source_row']) in cache for r in records),legacy_alignments=len(legacy_rows),
        gpu_started=False,model_weights_loaded=False,formal_test_rows_deserialized=0))
    dependencies=[a.policy,a.exceptions,a.dolly,a.inventory,a.old/'FREEZE.json',a.old/'audit/prefeval_families.jsonl',
                  a.legacy/'reuse_sources_v4/prefeval_audit.private.jsonl',a.legacy/'reuse_sources_v4/prefeval_sft.filtered.jsonl',
                  a.legacy/'reuse_forbidden_owners_v1.txt',a.legacy/'reuse_isolation_v1.json',a.legacy/'reuse_bounded_review_v1.json',
                  a.open_dev/'Open-dev.runtime.private.jsonl',a.open_dev/'Open-dev.gold.private.jsonl']
    dependencies += [a.old/f'targets/{s}.jsonl' for s in ('fit','tune','development')]
    put(out/'SOURCE_MANIFEST.json',dict(prefeval=dict(revision=rev,train_topics=train_topics,heldout_topics_not_opened=heldout_topics,files=sources),
        dependencies=[dict(path=str(p),sha256=fsha(p)) for p in dependencies],background=bg))
    summary=dict(version=G.VERSION,status='CPU_READY_NOT_TRAINED',official_records=len(records),
        unique_preferences=len({r['preference'] for r in records}),unique_questions=len({r['question'] for r in records}),
        all_source_families=len(groups),legal_families=len(allocation),fit_tasks=len(fit),dev_tasks=len(dev),native_mcq_tasks=len(mcq),guard_tasks=len(guard),
        dispositions=dict(Counter(r['disposition'] for r in frozen)),exclusion_reasons=dict(Counter(x for r in frozen for x in r['exclusions'])),
        post_split_target_exceptions=len(exception_families),post_exception_usable_families=len(fit)+len(dev),
        post_split_exception_partitions=dict(Counter(allocation[f] for f in exception_families)),
        fit_topics=dict(Counter(r['provenance']['source_file'].split('/')[2] for r in fit)),
        upstream_ending_flags=dict(fit=sum(not re.search(r'[.!?][\s\"\u201d\u2019\)\*]*$',r['chosen']) for r in fit),
                                   rule='diagnostic only; exact full released text retained; stop reasons not released'),
        limited_spot_check_rows=len(spot),prior_reviews_preserved=len(prior_reviews),
        budget=budget,source_manifest_sha256=fsha(out/'SOURCE_MANIFEST.json'),split_sha256=fsha(out/'FAMILY_ALLOCATION_FROZEN.jsonl'),
        fit_sha256=fsha(out/'Gpref.fit.private.jsonl'),cpu_wall_seconds=round(time.monotonic()-started,3),
        model_calls=0,gpu_runs=0,training_runs=0,formal_test_opened=False)
    put(out/'SUMMARY.json',summary)
    put(out/'ARTIFACT_MANIFEST.json',dict(artifacts=[dict(name=str(p.relative_to(out)),path=str(p),sha256=fsha(p),bytes=p.stat().st_size)
        for p in sorted(out.rglob('*')) if p.is_file()],private_raw_text=True))
    print(json.dumps({k:v for k,v in summary.items() if k not in ('budget','fit_topics')},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('prefeval','old','legacy','dolly','inventory','policy','exceptions','open-dev','out'):
        p.add_argument('--'+name,required=True,type=Path)
    main(p.parse_args())
