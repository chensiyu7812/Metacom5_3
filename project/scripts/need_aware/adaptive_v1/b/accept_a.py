#!/usr/bin/env python
"""B acceptance (签收) of A's current packages (CPU only; no model, no GPU).

Per package: seal re-verification of every B-audience file (bytes / SHA-256 / rows; A_only files never opened), runtime
rows through B's parser (A's implemented allowlist), every history resolved (hash, owner, cutoff, scope ids), request
rows bound to their runtime digests, skill6 arm resources vs controls, train rows through the existing B reader
contract, training owners vs the protection table, and fit/dev family isolation. READY is not APPROVED."""
import argparse
from collections import Counter
import json
import sys
import time
from pathlib import Path

import _common as X
from _common import C, EV
from metacom_pm.need_aware.adaptive_v1 import apkg as AP


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default='/opt/tokkio-data0/naa/20261207/nac_a_v1')
    ap.add_argument('--runtime', default='for_b_runtime_m1t')
    ap.add_argument('--train', default='for_b_train_m1u')
    ap.add_argument('--exclusions', default='for_b_exclusions_m1s')
    ap.add_argument('--cost', nargs='+', default=['for_b_cost_inputs_m1u'])
    ap.add_argument('--identity', default=None, help='host source identity package matching --runtime (M1w+)')
    ap.add_argument('--dev-requests', nargs='*', default=[])
    ap.add_argument('--memory-requests', nargs='*', default=['for_b_fit_memory_requests_m1e', 'for_b_fit_memory_requests_m1k',
                    'for_b_fit_memory_requests_m1m', 'for_b_fit_memory_requests_m1r', 'for_b_fit_memory_requests_m1t'])
    ap.add_argument('--skill6', nargs='*', default=['for_b_fit_skill6_cases_m1h:for_b_fit_skill6_requests_m1h',
                    'for_b_fit_skill6_cases_m1l:for_b_fit_skill6_requests_m1l', 'for_b_skill6_cases_m1o:for_b_skill6_requests_m1o'])
    ap.add_argument('--other', nargs='*', default=['for_b_attribution_cases_m1s', 'for_b_attribution_requests_m1s',
                    'for_b_replay_cases_m1q', 'for_b_replay_requests_m1q'])
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    R = Path(a.root)
    rec = dict(protocol='nac-b-acceptance-v1', root=str(R), packages={}, checks={}, refused_a_only={})

    def seal(name):
        man, files, a_only = AP.verify(R / name)
        rec['packages'][name] = dict(manifest_sha256=C.file_sha(R / name / 'manifest.json'), b_files=len(files),
                                     a_only_not_opened=len(a_only), code_commit=man.get('code_commit'),
                                     producer_code_dirty=man.get('producer_code_dirty'))
        return man, files

    # runtime
    ident = None
    if a.identity:
        seal(a.identity)
        ident = AP.source_identity(R / a.identity)
    rt = AP.runtime(R / a.runtime, ident)
    seal(a.runtime)
    if ident is not None:
        rec['checks']['identity'] = dict(rows=len(ident['rows']), bound_runtime_tasks=len(rt['identity']),
                                         by_situation=dict(Counter(r.get('situation') or r.get('source_situation') or '?'
                                                                   for r in rt['identity'].values())))
    split = {r['family_id']: r['split'] for r in AP.rows(rt['files']['family_split.jsonl'])}
    index = {r['task_id']: r for r in AP.rows(rt['files']['task_index.host.private.jsonl'])}
    resolved = Counter()
    for t in rt['tasks'].values():
        recs, meta = EV.resolve(t, rt['root'])
        resolved[meta['visible_check']] += 1
        if {r.source_id for r in recs if r.validity != 'excluded'} != set(t.scope['source_ids']):
            raise SystemExit('scope ids differ from resolved history: ' + t.task_id)
    rec['checks']['runtime'] = dict(tasks=len(rt['tasks']), resolved=dict(resolved),
                                    split=dict(Counter(index[t]['split'] for t in rt['tasks'])),
                                    owners=len({t.owner_id for t in rt['tasks'].values()}))
    # requests bound to runtime digests
    mem = []
    for name in a.memory_requests:
        seal(name)
        req = AP.requests(R / name)
        specs = AP.arm_specs(req, rt)
        if any(split[index[s['task_id']]['family_id']] != 'fit' for s in specs):
            raise SystemExit('fit memory request on a non-fit family: ' + name)
        mem += specs
    rec['checks']['fit_memory'] = dict(logical=len(mem), tasks=len({s['task_id'] for s in mem}),
                                       families=len({index[s['task_id']]['family_id'] for s in mem}),
                                       arms=dict(Counter(s['arm'] for s in mem)))
    dev = []
    for name in a.dev_requests:
        seal(name)
        specs = AP.arm_specs(AP.requests(R / name), rt)
        if any(split[index[s['task_id']]['family_id']] == 'fit' for s in specs):
            raise SystemExit('dev request on a fit family: ' + name)
        dev += specs
    rec['checks']['dev_requests'] = dict(logical=len(dev), tasks=len({s['task_id'] for s in dev}),
                                         families=len({index[s['task_id']]['family_id'] for s in dev}),
                                         arms=dict(Counter(s['arm'] for s in dev)))
    sk = {}
    for pair in a.skill6:
        cname, rname = pair.split(':')
        seal(cname); seal(rname)
        cases = AP.skill6_cases(R / cname)
        specs = AP.arm_specs(AP.requests(R / rname), cases)
        fam = {c['family_id'] for c in cases['cases'].values()}
        sk[rname] = dict(logical=len(specs), cases=len(cases['cases']), families=len(fam),
                         split=sorted({c['split'] for c in cases['cases'].values()}), arms=dict(Counter(s['arm'] for s in specs)),
                         methods=len(cases['controls']))
    rec['checks']['skill6'] = sk
    for name in a.other:
        seal(name)
    # training rows + protection
    seal(a.train)
    man, files = seal(a.exclusions)
    forbidden = set(files['forbidden_owners.private.txt'].read_text().split())
    tr = AP.verify(R / a.train)[1]
    reader = AP.rows(tr['reader_fit.private.jsonl'])
    fit = AP.rows(tr['fit.private.jsonl'])
    from metacom_pm.need_aware.runtime import training as T
    summary = T.validate_fit_rows(reader, forbidden_owners=forbidden)
    tsplit = {r['family_id']: r['split'] for r in AP.rows(tr['family_split.jsonl'])}
    rec['checks']['train'] = dict(rows=len(reader), by_task_type=dict(Counter(r['task_type'] for r in fit)),
                                  families=len({r['family_id'] for r in fit}),
                                  non_fit_family=sum(tsplit.get(r['family_id']) != 'fit' for r in fit),
                                  owners_in_forbidden=sum(r['owner_id'] in forbidden for r in reader),
                                  families_in_forbidden=sum(r['family_id'] in forbidden for r in fit),
                                  reader_contract=dict(schema=summary['schema'], valid_pairs=summary['valid_pairs'],
                                                       source_type=summary['source_type']),
                                  forbidden_keys=len(forbidden))
    dev_fams = {f for f, s in split.items() if s != 'fit'}
    rec['checks']['isolation'] = dict(train_families_in_runtime_dev=len({r['family_id'] for r in fit} & dev_fams),
                                      fit_memory_families_in_dev=len({index[s['task_id']]['family_id'] for s in mem} & dev_fams),
                                      train_families_in_dev_requests=len({r['family_id'] for r in fit}
                                                                         & {index[s['task_id']]['family_id'] for s in dev}))
    pop = []
    for name in a.cost:
        seal(name)
        cost = AP.verify(R / name)[1]
        pop += AP.rows(next(p for k, p in cost.items() if k.endswith('population.host.private.jsonl')))
    rec['checks']['cost_population'] = dict(slots=len(pop), by=dict(Counter(f"{p['experiment']}/{p['split']}" for p in pop)))
    ok = (rec['checks']['train']['owners_in_forbidden'] == 0 and rec['checks']['train']['non_fit_family'] == 0
          and not any(rec['checks']['isolation'].values()))
    rec.update(status='B_ACCEPTED' if ok else 'B_REJECTED', cpu_seconds=round(time.monotonic() - t0, 1),
               code_head=X.git('rev-parse', 'HEAD'), ready_is_not_approved=True)
    X.jdump(a.out, rec)
    print(json.dumps(dict(status=rec['status'], checks={k: v for k, v in rec['checks'].items() if k != 'skill6'},
                          skill6={k: (v['logical'], v['families'], v['split']) for k, v in sk.items()}), indent=1,
                     ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
