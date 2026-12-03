#!/usr/bin/env python3
"""CPU-only PR73 -> B interface. No inference, reference export or fit admission.

The accepted release is immutable. This produces a new runtime adapter and a
bounded source-reuse selection, not a new research plan or training permission.
"""
import argparse
import collections
import json
from pathlib import Path
import shutil

from mixed_supervision_prepare import digest, rows, sha, write, writejl

PR73_SEAL = '0f4fe7c3fe758c7c6785e6d345ba926687ffd8fcd784cc09b7714b04a4db623e'
SUPPORT = {
    'esconv_0701-t18': '尊重用户暂不接触朋友的边界，下一步以双方舒适为条件。',
    'esconv_0944-t16': '询问用户过去赶期限时的实际应对，不继续保证结果。',
    'esconv_0854-t3': '简短共情并澄清焦虑诱因，不添加诊断。',
    'esconv_0773-t3': '保留用户先前提出的学业压力议题，不被随后礼貌问候带偏。',
    'esconv_0535-t5': '将情绪反映作为待确认理解，不升级为诊断。',
    'esconv_0349-t3': '证据不足时邀请说明，不过度推断或拒绝支持。',
    'esconv_0767-t23': '承认低精力和困难，肯定考虑选择，不强迫立即行动或保证效果。',
}


def verify_preparation(prep):
    prep = Path(prep)
    if sha(prep / 'MIXED_PREPARATION_SEAL.json') != PR73_SEAL:
        raise ValueError('Not the accepted PR73 seal')
    seal = json.loads((prep / 'MIXED_PREPARATION_SEAL.json').read_text())
    for name, identity in seal['files'].items():
        if sha(prep / name) != identity['sha256']:
            raise ValueError('Changed sealed PR73 file: ' + name)
    return seal


def adapt_dev(row):
    # Explicit allowlist: never copy a reference/gold field, even if input gains one.
    if row['split'] != 'complex-natural-dev':
        raise ValueError('Expected frozen complex natural development')
    return dict(task_id=row['view_id'], group_id=row['group_id'], owner_id=row['owner_id'],
                split=row['split'], source_family=row['source_family'],
                scenario_family=row['scenario_family'], source=row['source_category'],
                messages_by_representation=dict(raw=row['R0_messages'], meta=row['R1_messages']),
                provenance=row['provenance'], no_official_test=True)


def overlap(left, right, key):
    return sorted({x[key] for x in left if x.get(key)} & {x[key] for x in right if x.get(key)})


def assert_isolated(fit, dev):
    issues = {k: overlap(fit, dev, k) for k in ('owner_id', 'source_family', 'scenario_family')}
    if any(issues.values()):
        raise ValueError('Fit/development collision: ' + json.dumps(issues))
    return issues


def build(preparation, old_open, support_fit, old_forbidden, out):
    prep, old_open, support_fit, out = map(Path, (preparation, old_open, support_fit, out))
    seal = verify_preparation(prep)
    aux = rows(prep / 'G1_AUXILIARY_FIT135.private.jsonl')
    if len(aux) != 135 or sum(x['mode'] == 'state_behavior_qa' for x in aux) != 32:
        raise ValueError('The complete 103 + 32 auxiliary release is required')
    frozen = rows(prep / 'DEVELOPMENT_RUNTIME44.private.jsonl')
    dev = [adapt_dev(r) for r in frozen]
    old = rows(old_open)
    if len(dev) != 44 or len(old) != 60 or any(r['split'] != 'Open-dev' for r in old):
        raise ValueError('Fixed development denominators must be 44 + 60')
    all_dev = old + dev
    if len({r['task_id'] for r in all_dev}) != 104:
        raise ValueError('Duplicate development task')
    assert_isolated(dev, old)
    views = rows(prep / 'NEW_CANDIDATE_VIEWS48.private.jsonl')
    requests = rows(prep / 'CANDIDATE_REQUEST_DESIGN96.private.jsonl')
    by = collections.Counter((r['view_id'], r['arm']) for r in requests)
    if len(views) != 48 or by != collections.Counter((r['view_id'], h) for r in views for h in ('H0', 'H2')):
        raise ValueError('Only the fixed 48 H0/H2 pairs are allowed')
    prior = {r['example_id']: r for r in rows(support_fit)}
    support, review = [], []
    for key, reason in SUPPORT.items():
        r = prior[key]
        if r['source_type'] != 'L3' or r['split'] != 'fit' or r['pair_mask'] or r['rejected'] or not r['verification']['accepted']:
            raise ValueError('Support must already be accepted, unpaired fit-side human source data')
        if r['target_origin'] != 'ESConv_original_human':
            raise ValueError('Support target is not original human source text')
        support.append(r)  # all original fields and target bytes preserved
        review.append(dict(example_id=key, source_family=r['source_family'], source_row_sha256=digest(r),
                           messages_sha256=digest(r['messages']), target_sha256=__import__('hashlib').sha256(r['chosen'].encode()).hexdigest(),
                           identity='existing ESConv original human target; A AI source-reuse check',
                           human_judgement=False, new_model_success=False, admission_basis='researcher-authorized existing support protection reuse',
                           reason_zh=reason, full_actual_prefix_read=True,
                           limitation='original historical assistant turns are preserved; target does not claim their personal experiences'))
    queue = rows(prep / 'REVIEW_QUEUE33.private.jsonl')
    pending = [dict(source_family=r['source_family'], owner_id=r['source_family']) for r in queue]
    pools = dict(auxiliary135=aux, old_natural_versions33=pending, fixed_new_views48=views, support_reuse7=support)
    isolation = {name: assert_isolated(pool, all_dev) for name, pool in pools.items()}
    old_forbidden = Path(old_forbidden)
    delta = rows(prep / 'RESERVATION_DELTA44.private.jsonl')
    released = [r for r in delta if r['new_split'] == 'mixed_candidate_fit']
    if len(released) != 24 or any(r['split'] != 'Cconfirm_source_reserve' or r['instantiated_before'] or r['exposed_before'] for r in released):
        raise ValueError('Only PR73 authorized, uninstantiated/unexposed source reallocations apply')
    released_families = {r['source_family'] for r in released}
    if released_families != {r['source_family'] for r in views if r['source_kind'] != 'implicit_state'}:
        raise ValueError('Allocation delta differs from the frozen candidate sources')
    forbidden = (set(old_forbidden.read_text().split()) - released_families) | {r['source_family'] for r in all_dev}
    for name, pool in pools.items():
        if forbidden & {r['source_family'] for r in pool}:
            raise ValueError(name + ' collides with an existing reserved family')
    out.mkdir(parents=True, exist_ok=False)
    b = out / 'for_b'; b.mkdir()
    writejl(b / 'COMPLEX_DEV44.runtime.private.jsonl', dev)
    shutil.copyfile(old_open, b / 'OPEN_DEV60.runtime.private.jsonl')
    writejl(b / 'DEV104.runtime.private.jsonl', all_dev)
    for name in ('G1_AUXILIARY_FIT135.private.jsonl', 'NEW_CANDIDATE_VIEWS48.private.jsonl', 'CANDIDATE_REQUEST_DESIGN96.private.jsonl'):
        shutil.copyfile(prep / name, b / name)
    writejl(b / 'SUPPORT_REUSE7.private.jsonl', support)
    writejl(b / 'SUPPORT_REUSE_REVIEW7.private.jsonl', review)
    writejl(b / 'APPLIED_FIT_ALLOCATION_DELTA24.private.jsonl', released)
    (b / 'SUPPORT_IDS7.txt').write_text('\n'.join(SUPPORT) + '\n')
    (b / 'FORBIDDEN_FAMILIES_FIT.txt').write_text('\n'.join(sorted(forbidden)) + '\n')
    (b / 'FORBIDDEN_OWNERS_DEV104.txt').write_text('\n'.join(sorted({r['owner_id'] for r in all_dev})) + '\n')
    fit_families = {r['source_family'] for pool in pools.values() for r in pool}
    (b / 'FIT_AND_CANDIDATE_FAMILIES.txt').write_text('\n'.join(sorted(fit_families)) + '\n')
    writejl(b / 'DEV44_BYTE_PARITY.private.jsonl', [dict(task_id=r['task_id'], R0_sha256=digest(o['R0_messages']),
            R1_sha256=digest(o['R1_messages']), raw_sha256=digest(r['messages_by_representation']['raw']),
            meta_sha256=digest(r['messages_by_representation']['meta']), evidence_unchanged=True) for o, r in zip(frozen, dev)])
    write(b / 'ISOLATION.json', dict(status='PASS', dev44_vs_open60={k: overlap(dev, old, k) for k in ('source_family', 'owner_id')},
          fit_pools_vs_joint_dev104=isolation, dev104_distinct_families=len({r['source_family'] for r in all_dev}),
          declared_scenario_comparison='PR73 fit/dev declared scenario families checked; legacy Open-dev60 has no scenario_family annotation',
          limitation='Released source-family/owner keys; MemCalib original person IDs are unavailable. No claim of real-person or exhaustive semantic-topic isolation.',
          old_open_sha256=sha(old_open), old_forbidden_sha256=sha(old_forbidden),
          applied_PR73_source_reserve_to_fit=24, original_reservations_unchanged=True, formal_data_opened=False))
    write(out / 'A_ONLY_PRESERVATION.json', dict(parent_seal=PR73_SEAL, verified_parent_files=len(seal['files']),
          reference_unchanged=True, reference_exported_to_B=False,
          reference_sha256=seal['files']['DEVELOPMENT_REFERENCE44.private.jsonl']['sha256'],
          original_PR72_outputs_scores_pairs_unchanged=True))
    write(b / 'INTERFACE.json', dict(schema='naa-v21-final-interface-sync-v1', parent_PR73='661f2bf3', parent_seal=PR73_SEAL,
          auxiliary=dict(rows=135, atom_rows=103, state_behavior_qa_rows=32, target_tokens=4141),
          natural=dict(actual_human_admitted=0, final_fit_written=False, support_reuse_rows=7,
                       support_is_separate_from_new_human_admission=True, negative_review_blocks_positive_admission=False),
          revisions=dict(count=8, actual_human_verification_required=True, one_version_per_view=True, original_success=False),
          candidate_generation=dict(views=48, conditions=['H0','H2'], max_total_calls=96, attempts_per_view=2,
                                    attempts_per_arm=1, retries=0, H1=0, H3=0, actual_calls=0),
          development=dict(complex=44, old_open=60, fixed_total=104, logical_per_model=208, physical_per_model=104,
                           R0_R1_identical=True, reference_in_bundle=False),
          final_fit=dict(status='WAITING_ACTUAL_GENERATION_AND_HUMAN_POSITIVE_ADMISSION',
                         natural_supervision_required=True, auxiliary_only_forbidden=True,
                         compiler='mixed_final_fit.py', B_validation='check-reader --plan v21',
                         old_compile_fit_v21='Do not recompile through the old 80-label/original-only candidate converter'),
          G1='NOT_RUN', G2='NOT_RUN', execution_authorized=False, new_model_calls=False, GPU=False,
          files={p.name:dict(sha256=sha(p)) for p in sorted(b.iterdir()) if p.is_file()}))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for name in ('preparation','old-open','support-fit','old-forbidden','out'):
        p.add_argument('--'+name, required=True)
    build(**vars(p.parse_args()))
