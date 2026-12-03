#!/usr/bin/env python3
"""Reserve existing legal source identities; do not open or create formal tests."""
import argparse
import collections
import json
from pathlib import Path
from v21_pilot_assets import rows, sha, fsha, put, jsonl


def reserve(build, old, out):
    build, old, out = map(Path, (build, old, out))
    out.mkdir(parents=True, exist_ok=False)
    fit = rows(build/'train/G1_G2.fit.private.jsonl')
    dev = rows(build/'eval/Open-dev.runtime.private.jsonl')
    assigned = {x['source_family']: 'fit' for x in fit}
    assigned.update({x['source_family']: 'Open-dev' for x in dev})
    memfile = old/'reuse_sources_v4/memcalib_supervision.fit.jsonl'
    escfile = old/'scale_supplements_B_native_v1/G1.supplements.jsonl'
    sources = {
        'MemCalib_general_train': rows(memfile),
        'ESConv_existing_legal_pool': [x for x in rows(escfile) if x.get('reuse_source') == 'esconv'],
    }
    result = []
    for dataset, data in sources.items():
        unassigned = {x['source_family'] for x in data} - set(assigned)
        tune = set(sorted(unassigned, key=lambda x: sha('v21-reserve-tune|'+x))[:30])
        for x in data:
            family = x['source_family']
            split = assigned.get(family, 'tune_reserved' if family in tune else 'Cconfirm_source_reserve')
            result.append(dict(dataset=dataset, example_id=x['example_id'], source_family=family,
                released_owner_id=x['owner_id'], split=split,
                original_real_owner_known=False,
                released_owner_grain='simulated released record' if dataset=='MemCalib_general_train' else 'released conversation; not cross-conversation human identity',
                new_evaluation_instance_created=False, formal_test_opened=False))
    families = collections.defaultdict(set)
    for x in result: families[x['source_family']].add(x['split'])
    assert all(len(s) == 1 for s in families.values())
    jsonl(out/'SOURCE_RESERVATIONS.private.jsonl', result)
    put(out/'SUMMARY.json', dict(
        counts={d: dict(collections.Counter(x['split'] for x in result if x['dataset']==d)) for d in sources},
        source_family_split_overlap=0, formal_test_opened=False,
        current_fit_dev_unchanged=True,
        synthetic_fit_dev_families_bound_by=str(build/'FAMILY_FREEZE.json'),
        future_synthetic_tune_confirm_rule='Never reuse a fit/Cdev source or surface-template family. Future families are not yet authored or certified.',
        confirm_status='Source reserve only; not 400 constructed Cconfirm groups, not a formal-test release. Final size remains subject to the adopted power rule.',
        limitations='Released owner IDs do not establish original human-owner independence; reserve is at MemCalib record/source-family and ESConv conversation grain.',
        inputs={str(p):fsha(p) for p in [memfile,escfile,build/'train/G1_G2.fit.private.jsonl',build/'eval/Open-dev.runtime.private.jsonl']}))
    put(out/'MANIFEST.json', {p.name:fsha(p) for p in out.iterdir() if p.is_file()})
    print((out/'SUMMARY.json').read_text())


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    for k in ('build','old','out'): p.add_argument('--'+k, required=True)
    a=p.parse_args();reserve(a.build,a.old,a.out)
