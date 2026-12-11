#!/usr/bin/env python
"""B9-D1 stage approval (naa-wp2) -- written ONLY from the verbatim researcher record of 12-11.
usage: d1_approval.py <record> <quote> <stage dir> <k> <exec tree>
Refuses unless: the quote is in the recorded instruction and the record caps the package at 1800 s / 186 calls; the exec
tree is clean at the record's exec SHA and the stage was prepared there; stage k's --prev chain is exactly the sealed
runs d1-s0..s(k-1) (outputs equal their seals); every earlier D1 run has a RUN_SUMMARY (else the remaining budget is
unknown). cap = 1800 - GPU seconds of every earlier D1 run (never above the manifest cap; <= 60 s left -> refused);
physical = the manifest's unique requests (one attempt each). Never overwrites an approval."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
B = Path('/opt/tokkio-data0/naa/20261207/nac_v1/b')
TOTAL_S, TOTAL_CALLS = 1800.0, 186
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def gpu_seconds(run):
    led = run / 'stage/model/LEDGER.001.jsonl'
    rows = [json.loads(x) for x in led.read_text().splitlines() if x.strip()] if led.exists() else []
    s = [e for e in rows if e['event'] == 'RUN_SUMMARY']
    if not s:
        raise SystemExit('earlier D1 run without RUN_SUMMARY (budget unknown): %s' % run)
    return float(s[-1]['gpu_seconds'])


def main(rec_path, quote, mdir, k, ex):
    rec_path, mdir, k, ex = Path(rec_path), Path(mdir), int(k), Path(ex)
    rec = json.loads(rec_path.read_text())
    if quote not in rec['instruction_text'] or rec.get('package_cap_gpu_seconds') != TOTAL_S \
            or rec.get('max_generation_calls') != TOTAL_CALLS:
        raise SystemExit('quote / caps not in the recorded researcher instruction')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ex, text=True).strip()
    dirty = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=ex, text=True)
    if head != rec['b_binding']['exec'] or dirty.strip():
        raise SystemExit('exec tree %s is not the clean %s' % (head, rec['b_binding']['exec']))
    sys.path.insert(0, str(ex / 'project/src'))
    from metacom_pm.need_aware.runtime.authorization import manifest_sha256
    m = json.loads((mdir / 'MANIFEST.json').read_text())
    st = json.loads((mdir / 'STAGE.json').read_text())
    if st.get('code_head') != head or not st.get('code_clean') or st.get('d1_version') != rec['b_binding']['d1_version']:
        raise SystemExit('stage not prepared on the approved clean exec tree')
    if st.get('plan_items_sha256') != rec['b_binding']['plan_items_sha256']:
        raise SystemExit('stage built from another plan')
    want = [str((B / 'runs' / f'd1-s{i}' / 'stage').resolve()) for i in range(k)]
    if sorted(str(Path(p).resolve()) for p in st.get('prev', [])) != sorted(want):
        raise SystemExit('stage %d prev chain differs from the sealed runs' % k)
    for i in range(k):
        r = B / 'runs' / f'd1-s{i}'
        seal = json.loads((r / 'SEAL.json').read_text())
        if seal['files']['stage/stage_outputs.private.jsonl']['sha256'] != sha(r / 'stage/stage_outputs.private.jsonl'):
            raise SystemExit('previous stage outputs differ from their seal: %s' % r)
    earlier = sorted(p for p in (B / 'runs').glob('d1-s*') if p.is_dir())
    used = sum(gpu_seconds(r) for r in earlier)
    if st['issued_before'] + st['pending'] > TOTAL_CALLS:
        raise SystemExit('approved call count would be exceeded')
    cap = round(TOTAL_S - used, 1)
    if cap <= 60:
        raise SystemExit('remaining D1 budget %.1f s is exhausted' % cap)
    cap = min(cap, m['caps']['max_gpu_seconds'])
    # no retry: one attempt per request and no retry budget. Exact duplicate requests (same messages / ids / decode)
    # share ONE physical generation (runner reused_exact), so the approval caps physical calls at the unique count
    # (the runner takes min(manifest, approval)); the logical count is never a licence for extra calls. (v2 fix)
    if m['caps']['max_attempts_per_request'] != 1 or m['caps']['max_retries_total'] != 0 \
            or m['caps']['max_physical_calls'] < m['counts']['physical_unique']:
        raise SystemExit('manifest allows retries: refused (no retry approved)')
    physical = m['counts']['physical_unique']
    ap = dict(protocol='naa-wp2-approval-v1', authorized=True, manifest_sha256=manifest_sha256(m),
              max_physical_calls=physical, max_gpu_seconds=cap, models=list(m['model_order']),
              executor_checkout_head=head, researcher='researcher (verbatim, B record)',
              decision_evidence=dict(record=str(rec_path), record_sha256=sha(rec_path),
                                     instruction_sha256=rec['instruction_sha256'], quote=quote, package='B9-D1', stage=k,
                                     manifest_dir=str(mdir), total_cap=TOTAL_S, used_by_earlier_d1_runs=round(used, 1),
                                     earlier_runs=[r.name for r in earlier], issued_before=st['issued_before'],
                                     pending=st['pending'], physical_unique=physical,
                                     exact_duplicates=m['counts'].get('exact_duplicates', 0),
                                     max_generation_calls=TOTAL_CALLS),
              scope=m['scope'], requests_sha256=m['requests_sha256'])
    p = B / 'authorization' / f'D1_S{k}_APPROVAL.json'
    if p.exists():
        raise SystemExit('%s exists (never overwritten)' % p)
    p.write_text(json.dumps(ap, ensure_ascii=False, indent=1))
    print(json.dumps(dict(path=str(p), sha256=sha(p), stage=k, cap=cap, used_before=round(used, 1),
                          physical=ap['max_physical_calls'])))


if __name__ == '__main__':
    main(*sys.argv[1:6])
