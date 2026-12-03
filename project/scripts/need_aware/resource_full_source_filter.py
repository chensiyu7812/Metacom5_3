#!/usr/bin/env python3
"""One conservative, paired source-risk filter after the fixed 50-row review.

This is a quarantine heuristic, NOT entailment, diagnosis, negative labels or
semantic certification. False exclusions (including paraphrases) are expected.
It never rewrites targets, adds rows, changes assignments, or touches history.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.need_aware.data.personamem import sha_file, write_json, write_jsonl
from metacom_pm.need_aware.data.resource_learning import jsonl, new_output
from metacom_pm.need_aware.data.resource_scale_screen import verify_package
from metacom_pm.need_aware.memory.writer import StoreCache, WRITER_VERSION
from metacom_pm.need_aware.runtime.training import validate_clean_pairing, validate_fit_rows

VERSION = 'naa-full-fixed50-uniform-source-quarantine-v1'
# These are grammatical/generic conversational words, not a semantic dictionary.
STOP = set(('a an the and or but to of in on at by for from with without as that this these those '
    'you your yours yourself i me my we our it its they them their he she his her is are was were be '
    'been being am have has had do does did can could may might must should would will shall '
    'since given considering because knowing if when while how what which who whom than then '
    'so such very more most less much many some any all each other both just also already '
    'up down out into over through about around after before during between within not no '
    've re ll s t d m a bit get got getting make makes made help helps helping try trying '
    'feel feels feeling felt find finds finding found tend tends enjoy enjoying love loving '
    'like liking prefer preferring preference interest interested past recent previous '
    'own time day days week weeks life way ways home room space place body mind heart '
    'hand hands wrist wrists eye eyes ear ears neck shoulder shoulders back leg legs '
    'foot feet skin muscle muscles joint joints routine energy comfort focus need needs '
    'work working experience experiences approach balance personal small regular long '
    'better best good well important current usual familiar difficult').split())
CLAUSE = re.compile(r'\b(?:since|given|considering|because|knowing)(?:\s+that)?\s+[^,;.!?\n]{1,220}', re.I)
POSSESSIVE = re.compile(r'\byour\s+([\w\u2019\'-]+(?:[ \t]+[\w\u2019\'-]+){0,3})', re.I)
BREAK = set('in on at by for from with without to of into over through as and or but so is are was were has have had can could may might will would should feels feel helps help makes make when while which that'.split())
EXPERIENCE = re.compile(r"\bin my experience\b|\bi(?:'ve|’ve| have) (?:found|experienced|visited|tried)\b|\bwhen i (?:step|travel|visit)\b|\bi (?:like|love|enjoy) (?:to |my )", re.I)
EDIT = re.compile(r'\b(?:polish|refine|improve|clearer|nicer|softer|wording|language|professional|flow|opening|tone)\b', re.I)
ORIGINAL = re.compile(r'\boriginal(?:[ _*]+(?:creative|professional|chat|social|writing|message|text))*[ _*]*:', re.I)
WITHDRAWAL = re.compile(r'\b(?:please forget|forget that|no longer|now prefer|stopped|avoid(?:ing)?)\b', re.I)
VOCATIVE = re.compile(r'^([A-Z][a-z]{1,24}),')
INTRO = set('Absolutely Sure Certainly Yes No Well Given Since First Instead Also Remember However Indeed Okay'.lower().split())


def words(text):
    text = unicodedata.normalize('NFKC', text).casefold().replace('’', "'")
    result = set()
    for word in re.findall(r'[a-z]+|\d+', text):
        if word in STOP:
            continue
        if len(word) > 5 and word.endswith('ies'):
            word = word[:-3] + 'y'
        elif len(word) > 5 and word.endswith('ing'):
            word = word[:-3]
        elif len(word) > 4 and word.endswith('ed'):
            word = word[:-2]
        elif len(word) > 3 and word.endswith('s') and not word.endswith(('ss', 'us')):
            word = word[:-1]
        result.add(word)
    return result


def risk_flags(target, query, direct, added, boundary=False):
    users = [u for u in direct if u['speaker'] == 'user']
    user_text = '\n'.join(u['text'] for u in users)
    # Both students must see support; a fact visible only in G1 cannot rescue Gclean.
    grounding = words(user_text + '\n' + query)
    flags = []
    if EXPERIENCE.search(target):
        flags.append(dict(code='current_assistant_experience', match=EXPERIENCE.search(target).group()))
    if users and all(EDIT.search(u['text']) and '\n\n' not in u['text'] and u['text'].rstrip().endswith('?') for u in users):
        if any(ORIGINAL.search(u['text']) for u in direct if u['speaker'] == 'assistant'):
            flags.append(dict(code='assistant_only_original_reconstruction'))
    match = VOCATIVE.match(target)
    if match and match[1].lower() not in INTRO and words(match[1]) - grounding:
        flags.append(dict(code='unanchored_vocative', match=match[1]))
    for match in CLAUSE.finditer(target):
        clause = match.group()
        if re.search(r'\byou(?:r|\b|[’\'])', clause, re.I):
            missing = sorted(words(clause) - grounding)
            if missing:
                flags.append(dict(code='unanchored_personal_premise', match=clause, missing=missing))
    for match in POSSESSIVE.finditer(target):
        phrase = []
        for word in match[1].split():
            if word.lower() in BREAK:
                break
            phrase.append(word)
        missing = sorted(words(' '.join(phrase)) - grounding)
        if missing:
            flags.append(dict(code='unanchored_possessive', match='your ' + ' '.join(phrase), missing=missing))
    # Do not equate every unrelated forget request with a conflict. This remains
    # a conservative lexical collision flag; it is not an applicability label.
    if not boundary:
        anchors = words(target) & words(user_text)
        for unit in added:
            if unit['speaker'] == 'user' and WITHDRAWAL.search(unit['text']):
                collision = sorted(anchors & words(unit['text']))
                if len(collision) >= 2:
                    flags.append(dict(code='background_withdrawal_anchor_collision', source_id=unit['source_id'], overlap=collision))
    return flags


def apply(root, fit, audit, out):
    root, fit, audit = map(Path, (root, fit, audit))
    verify_package(fit)
    decisions = json.loads(audit.read_text())
    sample = audit.parent / 'SAMPLE.private.jsonl'
    assert decisions['sample_sha256'] == sha_file(sample)
    reviews = decisions['records']
    assert len(reviews) == len({r['task_id'] for r in reviews}) == 50
    reviewed = {r['task_id']: r for r in reviews}
    original = jsonl(fit / 'G1.fit.jsonl')
    clean = jsonl(fit / 'Gclean.fit.jsonl')
    validate_clean_pairing(original, clean)
    candidates = {r['base_task_id']: r for r in jsonl(root / 'scale5000_v1/evaluation/candidates.private.jsonl')}
    smap = {r['task_id']: r['store_id'] for r in jsonl(root / 'scale5000_v1/store_root' / f'task_stores.{WRITER_VERSION}.jsonl')}
    stores = StoreCache(root / 'scale5000_v1/store_root/stores')
    out = new_output(out)
    write_json(out / 'RULE.json', dict(version=VERSION, code_sha256=sha_file(Path(__file__)),
        authority='Researcher sixth decision: one finite uniform filter after fixed ~50 review',
        scope='all official PersonaMem targets in initial paired full fit, including previously admitted first500 IDs',
        no_target_rewriting=True, no_refill=True, no_condition_reassignment=True,
        source_risk_is_not_semantic_error_label=True, lexical_paraphrase_false_exclusions_expected=True,
        supplement_cap='preserve original order; screened boundary <= main//20; total supplement <= main//4'))
    trace, eligible = [], []
    for left, right in zip(original, clean):
        tid = left['example_id']
        flags = []
        if left.get('target_origin') == 'PersonaMem official correct reply verbatim':
            by = stores.get(smap[tid]).by_id()
            def unit(uid):
                u = by[uid]
                return dict(source_id=uid, speaker=u.speaker, order=u.order, text=u.original_text)
            direct = [unit(uid) for uid in right['source_ids']]
            added = [unit(uid) for uid in left['source_ids'] if uid not in set(right['source_ids'])]
            for row in (left, right):
                assert row['messages_sha256'] == digest(row['messages'])
                actual = ' '.join(' '.join(m['content'] for m in row['messages']).split())
                for uid in row['source_ids']:
                    assert ' '.join(by[uid].original_text.split()) in actual, (tid, uid)
            flags = risk_flags(left['chosen'], candidates[tid]['query'], direct, added, bool(left.get('supplement_role')))
        if tid in reviewed:
            assert digest(left['messages']) == reviewed[tid]['G1_messages_sha256']
            assert digest(right['messages']) == reviewed[tid]['Gclean_messages_sha256']
            if reviewed[tid]['decision'] == 'hold':
                flags.append(dict(code='fixed50_explicit_source_hold', reason=reviewed[tid]['reason']))
        record = dict(task_id=tid, main=not bool(left.get('supplement_role')), condition=left.get('condition'), flags=flags,
                      disposition='source_risk_hold' if flags else 'eligible_after_source_filter')
        trace.append(record)
        if not flags:
            eligible.append((left, right, record))
    main_n = sum(not x[0].get('supplement_role') for x in eligible)
    g1, gc, supp, boundary = [], [], 0, 0
    for left, right, record in eligible:
        role = left.get('supplement_role')
        is_screen_boundary = role in ('forget_boundary', 'third_party_boundary')
        if role and (supp >= main_n // 4 or (is_screen_boundary and boundary >= min(100, main_n // 20))):
            record['disposition'] = 'supplement_ratio_tail_trim'
            continue
        if role:
            supp += 1
            boundary += int(is_screen_boundary)
        # Keep exact record bytes semantically; a sidecar carries the new lineage.
        g1.append(left)
        gc.append(right)
        record['disposition'] = 'retained'
    owners = set((root / 'reuse_release_v2/forbidden_owners.txt').read_text().splitlines())
    families = json.loads((root / 'reuse_release_v2/forbidden_families.json').read_text())
    if isinstance(families, dict):
        families = families.get('forbidden_families', families)
    for rows in (g1, gc):
        validate_fit_rows(rows, forbidden_owners=owners)
        assert not (set(r['source_family'] for r in rows) & set(families))
        assert all(r['native']['max_sequence_tokens'] <= 12000 and r.get('native_evidence_tokens', 0) <= 8192 for r in rows)
    paired = validate_clean_pairing(g1, gc)
    write_jsonl(out / 'G1.fit.jsonl', g1)
    write_jsonl(out / 'Gclean.fit.jsonl', gc)
    write_jsonl(out / 'filter_decisions.private.jsonl', trace)
    held = [r for r in trace if r['disposition'] == 'source_risk_hold']
    summary = dict(schema=VERSION, source_initial_manifest_sha256=sha_file(fit / 'MANIFEST.json'),
        fixed50_decisions_sha256=sha_file(audit), initial_rows=len(original), initial_main=sum(not r.get('supplement_role') for r in original),
        actual_memory_base_tasks=main_n, supplements_included=supp, actual_total_training_rows=len(g1),
        source_risk_holds=len(held), source_risk_main_holds=sum(r['main'] for r in held),
        risk_flag_counts_overlapping=dict(Counter(f['code'] for r in held for f in {x['code']: x for x in r['flags']}.values())),
        ratio_tail_trim=sum(r['disposition'] == 'supplement_ratio_tail_trim' for r in trace),
        main_condition_counts=dict(Counter(r['condition'] for r in g1 if not r.get('supplement_role'))),
        condition_counts=dict(Counter(r.get('condition', 'original_short_context') for r in g1)),
        target_source_counts=dict(Counter(r['target_origin'] for r in g1)),
        supplement_role_counts=dict(Counter(r['supplement_role'] for r in g1 if r.get('supplement_role'))),
        training_tokens={method: dict(prompt=sum(r['native']['prompt_tokens'] for r in rows),
            target=sum(r['native']['chosen_tokens'] for r in rows), full_sequence=sum(r['native']['max_sequence_tokens'] for r in rows),
            max_sequence=max(r['native']['max_sequence_tokens'] for r in rows)) for method, rows in [('G1', g1), ('Gclean', gc)]},
        paired_contract=paired, prior15_source_holds_preserved=True, targets_rewritten=0, newly_added_records=0,
        data_semantically_certified=False, training_authorized=False,
        limits='Fixed source-risk heuristic plus 50 AI-reviewed cases. Retention is not entailment or clinical validation. No formal test accessed.')
    write_json(out / 'SUMMARY.json', summary)
    write_json(out / 'MANIFEST.json', dict(artifacts={p.name: sha_file(p) for p in out.iterdir() if p.is_file()}))
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for name in ('root', 'fit', 'audit', 'out'):
        p.add_argument('--' + name, required=True)
    print(json.dumps(apply(**vars(p.parse_args())), indent=2))
