"""E1 same-evidence arms on the ATTR positions (journal PR120 work package B2). CPU only; writes B-side arm files.

  python e1_arms.py --a-runtime <for_b_attribution_cases_m1s> --a-identity <source_identity_attribution_m1s> \
      --out <dir>

Every arm reads EXACTLY the evidence of ATTR's B_legal_evidence arm (A's legal evidence ids), the same G and the same
final-reply budget; one level (L1M) so the final prompt differs only by what the arm adds:
  D0_direct     records + fixed L1 guidance, ONE final call                         (NACConfig default)
  D1_assess     + Assessment a1 call (state lines, strict, observation-bound) -> final (NACConfig assessment=post)
  D2_verified   + A's verified ATTR state (oracle, diagnostic only), same a1 renderer  (assessment=post, forced state)
  D3_selfcheck  draft -> check-and-revise final, no state; 2 calls like D1             (NACConfig self_check=True)
Reused, not re-run: ATTR A_autonomous_nac / B_legal_evidence (old L2 state+plan) / C_verified_state / D_verified_plan.
One stage config per file (the NACConfig is stage-level): arms_D0.jsonl, arms_D12.jsonl (D1 + D2), arms_D3.jsonl."""
import argparse
import json
from pathlib import Path

import _common as X  # noqa: F401
from _common import C
from metacom_pm.need_aware.adaptive_v1 import apkg as AP

ARMS = {'D0_direct': ('D0', ('evidence',)), 'D1_assess': ('D12', ('evidence',)),
        'D2_verified': ('D12', ('evidence', 'state')), 'D3_selfcheck': ('D3', ('evidence',))}
CONFIG = {'D0': {}, 'D12': {'assessment': 'post'}, 'D3': {'self_check': True}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--a-runtime', required=True)
    ap.add_argument('--a-identity', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('output exists')
    ident = AP.source_identity(a.a_identity)
    rt = AP.attribution_cases(a.a_runtime, ident)
    tasks = sorted(rt['cases'])
    files = {k: [] for k in CONFIG}
    for tid in tasks:
        for arm, (f, comps) in ARMS.items():
            forced = AP.attribution_forced(rt, tid, comps)
            files[f].append(dict(task_id=tid, arm=arm, level='L1M', generator='G', forced=forced))
    out.mkdir(parents=True)
    rec = dict(protocol='nac-b-e1-arms-v1', a_runtime=str(a.a_runtime), a_runtime_manifest_sha256=rt['manifest_sha256'],
               a_identity=str(a.a_identity), tasks=len(tasks), stages={})
    for f, rows in files.items():
        C.write_jsonl(out / f'arms_{f}.private.jsonl', rows)
        rec['stages'][f] = dict(file=f'arms_{f}.private.jsonl', sha256=C.file_sha(out / f'arms_{f}.private.jsonl'),
                                rows=len(rows), arms=sorted({r['arm'] for r in rows}), config=CONFIG[f])
    ev = {tid: AP.attribution_forced(rt, tid, ('evidence',))['evidence_ids'] for tid in tasks}
    rec['evidence'] = dict(same_ids_as='ATTR B_legal_evidence (A legal evidence)', ids_per_task_sha256=C.sha(ev),
                           tasks_with_evidence=sum(bool(v) for v in ev.values()))
    rec['reused_attr_arms'] = ['A_autonomous_nac', 'B_legal_evidence', 'C_verified_state', 'D_verified_plan']
    (out / 'E1_ARMS.json').write_text(json.dumps(rec, indent=1, sort_keys=True))
    print(json.dumps(rec['stages'], indent=1))


if __name__ == '__main__':
    main()
