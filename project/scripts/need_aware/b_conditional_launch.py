#!/usr/bin/env python3
"""B conditional launcher: ONE run of a frozen NAA package (system 2026-11-29; state joint / writer pilot 2026-11-30).

Independent process (no AI session). It waits for A's ready file, verifies A's pre-run receipt against the frozen
package, verifies that A's evaluator is armed on THIS package and seal event, waits for an idle GPU and a free lock,
writes the naa-system-approval-v1 file (bound to the recorded researcher instruction and both receipts), generates the
sandboxed job with the frozen executor's own launcher, runs it once, records technical smoke coverage, and finally
writes the sealed event for A atomically, bound to the manifest SHA. It never relaunches, never changes caps, never
reads reply content, and launches nothing if any condition fails.
Must run under the run interpreter with PYTHONPATH = <frozen executor>/project/src.
"""
import argparse
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def read(p):
    return json.loads(Path(p).read_text())


def ledger_events(run_root):
    """Events of a ledger that is still being appended: a partially written (unparseable) line is skipped, never
    raised -- the launcher only observes the run, it must not die on a half-written line."""
    import glob
    out = []
    for f in sorted(glob.glob(str(Path(run_root) / 'model/LEDGER.*.jsonl'))):
        try:
            text = Path(f).read_text()
        except OSError:
            continue
        for line in text.splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def write_atomic(path, obj, mode=0o644):
    path = Path(path); tmp = path.with_name('.' + path.name + '.tmp')
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + '\n'); os.chmod(tmp, mode); os.replace(tmp, path)


class Launcher:
    def __init__(self, cfg):
        self.cfg = cfg; self.state = Path(cfg['state_dir']); self.state.mkdir(parents=True, exist_ok=True)
        spec = importlib.util.spec_from_file_location(
            'naa_system', Path(cfg['exec_root']) / 'project/scripts/need_aware/naa_system.py')
        self.NS = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.NS)
        self.last = None

    def status(self, state, **kw):
        obj = dict(utc=now(), pid=os.getpid(), status=state, **kw)
        write_atomic(self.state / 'STATUS.json', obj)
        key = json.dumps([state, kw.get('reasons')], sort_keys=True)
        if key != self.last:             # log only changes (no polling noise)
            with open(self.state / 'EVENTS.jsonl', 'a') as f:
                f.write(json.dumps(obj, ensure_ascii=False) + '\n')
            self.last = key

    # ---------------------------------------------------------------- conditions
    def manifest(self):
        m = self.NS.load_manifest(self.cfg['manifest_dir'])
        if self.NS.digest(m) != self.cfg['manifest_sha256']:
            raise SystemExit('manifest identity differs from the approved corrected package')
        f = self.cfg.get('manifest_file_sha256')
        if f and sha(Path(self.cfg['manifest_dir']) / 'MANIFEST.json') != f:
            raise SystemExit('manifest file bytes differ from the approved package')
        return m

    def check_a_state_joint(self, m, ready, ready_p):
        """A READY of the joint state run (A state_delivery: naa-state-joint-ready-v1): A receipt + evaluation
        config by path/SHA, the package identities, never a GPU authorization, a watcher pid only if really live."""
        c, bad = self.cfg, []
        for key in ('A_receipt', 'evaluation_config'):
            ref = ready.get(key) or {}
            if set(ref) != {'path', 'sha256'} or not Path(ref['path']).is_file() or sha(ref['path']) != ref['sha256']:
                bad.append('A ready ' + key)
        if bad:
            return None, bad
        r = read(ready['A_receipt']['path'])
        want = [(r.get('protocol'), 'naa-system-prerun-receipt-v1', 'A receipt protocol'), (r.get('side'), 'A', 'A receipt side'),
                (r.get('accepted_cpu_material_and_evaluation'), True, 'A acceptance flag'),
                (r['executor']['head'], c['executor_head'], 'A executor head'), (r['data']['bundle_sha256'], c['bundle_sha256'], 'A bundle'),
                (r['execution']['manifest_sha256'], c['manifest_sha256'], 'A manifest'),
                (r['execution']['runtime_sha256'], c['runtime_sha256'], 'A runtime'), (r['execution']['g_id'], c['g_id'], 'A model identity'),
                (r['execution']['caps_in_manifest'], m['caps'], 'A caps'), (r['evaluation']['policy_sha256'], c['policy_sha256'], 'A policy'),
                (ready.get('gpu_authorized'), False, 'A ready must not claim GPU authority')]
        for k in ('execution_head', 'manifest_file_sha256', 'bundle_sha256', 'material_freeze_sha256', 'evaluation_overlay_sha256',
                  'policy_sha256'):
            want.append((ready.get(k), c[k] if k != 'execution_head' else c['executor_head'], 'A ready ' + k))
        bad += [name for got, exp, name in want if got != exp]
        cp = c.get('a_receipt_copy')
        if cp is not None:     # the run sandbox hides a_state/: the run reads a byte-identical copy of A's receipt
            if not Path(cp).is_file() or sha(cp) != ready['A_receipt']['sha256']:
                bad.append('A receipt copy differs from the receipt named by A ready')
        if 'watcher_pid' in ready:
            try:
                os.kill(int(ready['watcher_pid']), 0)
            except (OSError, ValueError, TypeError):
                bad.append('A ready names a watcher pid that is not alive')
        return dict(ready=ready, ready_sha256=sha(ready_p), receipt=r), bad

    PILOT_RECEIPT_KEYS = (('execution_head', 'executor_head'), ('manifest_file_sha256', 'manifest_file_sha256'),
                          ('manifest_canonical_sha256', 'manifest_sha256'), ('bundle_sha256', 'bundle_sha256'),
                          ('selection_freeze_sha256', 'selection_freeze_sha256'), ('policy_sha256', 'policy_sha256'))

    def check_a_writer_pilot(self, ready_p):
        """Writer pilot (A event contract 2026-11-30): A's receipt itself is the ready file. It must name exactly this
        package, say accepted, and never claim GPU authority (that comes only from the researcher's approval record)."""
        c = self.cfg
        r = read(ready_p)
        want = [(r.get('protocol'), 'naa-a-writer-pilot-receipt-v1', 'A receipt protocol'), (r.get('side'), 'A', 'A receipt side'),
                (r.get('accepted'), True, 'A acceptance flag'), (r.get('gpu_authorized'), False, 'A receipt must not claim GPU authority')]
        want += [(r.get(k), c[ck], 'A receipt ' + k) for k, ck in self.PILOT_RECEIPT_KEYS]
        bad = [name for got, exp, name in want if got != exp]
        h = sha(ready_p)
        return dict(ready=dict(A_receipt=dict(path=str(ready_p), sha256=h)), ready_sha256=h, receipt=r), bad

    def check_a(self, m):
        c, bad = self.cfg, []
        ready_p = Path(c['a_ready'])
        if c.get('a_ready_protocol') == 'naa-a-writer-pilot-receipt-v1':
            if not ready_p.is_file():
                return None, ['A receipt not present']
            try:
                return self.check_a_writer_pilot(ready_p)
            except Exception as exc:
                return None, ['A receipt unreadable: ' + type(exc).__name__ + ': ' + str(exc)[:200]]
        if c.get('a_ready_protocol') == 'naa-state-joint-ready-v1':
            if not ready_p.is_file():
                return None, ['A ready file not present']
            try:
                ready = read(ready_p)
                if ready.get('protocol') != 'naa-state-joint-ready-v1':
                    return None, ['A ready protocol']
                return self.check_a_state_joint(m, ready, ready_p)
            except Exception as exc:
                return None, ['A ready material unreadable: ' + type(exc).__name__ + ': ' + str(exc)[:200]]
        if not ready_p.is_file():
            return None, ['A ready file not present']
        try:
            ready = read(ready_p)
            if ready.get('protocol') != c.get('a_ready_protocol', 'naa-a-system-joint2-ready-v1'):
                bad.append('A ready protocol')
            ar, wc = ready['A_receipt'], ready['watcher_config']
            if sha(ar['path']) != ar['sha256']:
                bad.append('A receipt hash')
            r = read(ar['path'])
            want = [(r.get('protocol'), 'naa-system-prerun-receipt-v1', 'A receipt protocol'),
                    (r.get('side'), 'A', 'A receipt side'),
                    (r.get('accepted_cpu_material_and_evaluation'), True, 'A acceptance flag'),
                    (r['executor']['head'], c['executor_head'], 'A executor head'),
                    (r['data']['bundle_sha256'], c['bundle_sha256'], 'A bundle'),
                    (r['execution']['manifest_sha256'], c['manifest_sha256'], 'A manifest'),
                    (r['execution']['runtime_sha256'], c['runtime_sha256'], 'A runtime'),
                    (r['execution']['g_id'], c['g_id'], 'A model identity'),
                    (r['execution']['caps_in_manifest'], m['caps'], 'A caps'),
                    (r['evaluation']['policy_sha256'], c['policy_sha256'], 'A evaluation policy')]
            bad += [name for got, exp, name in want if got != exp]
            if sha(wc['path']) != wc['sha256']:
                bad.append('A watcher config hash')
            w = read(wc['path'])
            if Path(w['manifest']).resolve() != Path(c['manifest_dir']).resolve():
                bad.append('A watcher manifest')
            if Path(w['bundle']).resolve() != Path(c['bundle']).resolve():
                bad.append('A watcher bundle')
            if Path(w['A_receipt']).resolve() != Path(ar['path']).resolve() or w.get('A_receipt_sha256') != ar['sha256']:
                bad.append('A watcher receipt')
            if Path(w['sealed_event']).resolve() != Path(c['sealed_event']).resolve():
                bad.append('A watcher sealed event')
            st = Path(w['output_root']) / 'STATUS.json'
            s = read(st) if st.is_file() else {}
            alive = False
            try:
                os.kill(int(s.get('pid', -1)), 0); alive = True
            except (OSError, ValueError, TypeError):
                pass
            if s.get('status') != 'waiting_for_final_seal' or not alive or \
                    Path(s.get('event', '/nonexistent')).resolve() != Path(c['sealed_event']).resolve():
                bad.append('A watcher not live-waiting on this seal event')
            for k in ('manifest_file_sha256', 'material_freeze_sha256', 'execution_code_sha'):   # joint state binding
                if k in c and ready.get(k) != c[k]:
                    bad.append('A ready ' + k)
            return dict(ready=ready, ready_sha256=sha(ready_p), receipt=r, watcher=w), bad
        except Exception as exc:          # malformed / partial file: not ready, never a launch
            return None, ['A ready material unreadable: ' + type(exc).__name__ + ': ' + str(exc)[:200]]

    def device_free(self):
        out = subprocess.run(['nvidia-smi', '--query-compute-apps=gpu_uuid,pid', '--format=csv,noheader'],
                             capture_output=True, text=True, timeout=60)
        if out.returncode:
            return ['nvidia-smi failed']
        busy = [l for l in out.stdout.splitlines() if self.cfg['gpu_uuid'] in l]
        bad = ['GPU busy: ' + ';'.join(busy)] if busy else []
        try:
            with open(self.cfg['lock'], 'a') as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(f, fcntl.LOCK_UN)
        except OSError:
            bad.append('exclusive GPU lock held by another job')
        return bad

    def approval(self, m, a):
        c = self.cfg
        return dict(
            protocol='naa-system-approval-v1', authorized=True, created_utc=now(),
            manifest_sha256=c['manifest_sha256'], bundle_sha256=c['bundle_sha256'], executor_checkout_head=c['executor_head'],
            runtime_sha256=c['runtime_sha256'], evaluation_policy_sha256=c['policy_sha256'], models=['Qwen35'], g_id=c['g_id'],
            model_identity=dict(model_id='Qwen/Qwen3.5-9B', revision='c202236235762e1c871ad0ccb60c8ee5ba337b9a'),
            max_physical_calls=m['caps']['max_physical_calls'], max_gpu_seconds=m['caps']['max_gpu_seconds'],
            per_model_gpu_seconds=m['caps']['per_model_gpu_seconds'], max_model_loads=m['caps']['max_model_loads_per_model'],
            max_retries_total=m['caps']['max_retries_total'], max_attempts_per_request=m['caps']['max_attempts_per_request'],
            terminals=m['counts'].get('new_terminals', 408), control_calls=m['counts'].get('control_calls', 96),
            logical_positions=m['counts'].get('logical_positions', 504),
            prerun_receipts=dict(a=dict(path=c.get('a_receipt_copy') or a['ready']['A_receipt']['path'],
                                        sha256=a['ready']['A_receipt']['sha256']),
                                 b=dict(c['b_receipt'])),
            researcher=c['researcher'], decision_evidence=c['decision_evidence'],
            recovery_of=c.get('first_launch'),
            conditions_verified=dict(a_ready_sha256=a['ready_sha256'],
                                     a_watcher_config=a['ready'].get('watcher_config') or a['ready'].get('evaluation_config'),
                                     device='GPU idle and exclusive lock free at approval time', admit_precheck=True),
            prepared_by=('B conditional launcher (independent program) from the recorded researcher instruction; '
                         'NOT a personal signature; no scope extension'),
            scope=c.get('approval_scope') or dict(model='original Qwen3.5-9B base only', budget='remaining envelope after the first technical stop',
                       frozen='tasks, model inputs, decoding, comparisons and evaluation policy unchanged; no stop on reply quality',
                       excluded=['training', 'formal test', 'paid API', 'new research experiments', 'cap enlargement', 'relaunch']))

    # ---------------------------------------------------------------- run
    def smoke_coverage_state(self, run_root, m):
        """Joint state run: the first smoke window must contain the initial writer, a control call, a reply, a
        post-reply update writer and a reply at a later turn (executed by objects rebuilt from disk)."""
        import glob
        ev = ledger_events(run_root)
        ends = [e for e in ev if e['event'] in ('ATTEMPT_RESULT', 'ATTEMPT_FAILED')][:m['caps']['smoke_calls']]
        starts = {(e['logical_id'], e['attempt']): e for e in ev if e['event'] == 'ATTEMPT_START'}
        ok = [e for e in ends if e['event'] == 'ATTEMPT_RESULT']
        phase = lambda e: 'initial' if starts[(e['logical_id'], e['attempt'])]['unit_id'].startswith('bank|') else 'update'
        kinds = dict(initial_writer=sum(e['kind'] == 'writer' and phase(e) == 'initial' for e in ok),
                     update_writer=sum(e['kind'] == 'writer' and phase(e) == 'update' for e in ok),
                     control=sum(e['kind'] == 'control' for e in ok), reply=sum(e['kind'] == 'reply' for e in ok),
                     reply_after_reload=sum(e['kind'] == 'reply' and e.get('turn', 0) >= 1 for e in ok))
        caps = {e['kind']: sorted({x['max_new_tokens'] for x in starts.values() if x['kind'] == e['kind']}) for e in ok}
        gate = next((e for e in ev if e['event'] in ('SMOKE_PASSED', 'SMOKE_FAILED')), None)
        out = dict(utc=now(), smoke_event=(gate or {}).get('event'), window_calls=len(ends), window_results=len(ok),
                   kinds=kinds, max_new_tokens_by_kind=caps, covered=all(kinds.values()),
                   scope='technical only (ledger identities, kinds and token caps); no content read; does not stop the run')
        write_atomic(run_root / 'SMOKE_COVERAGE.json', out)
        return out

    def smoke_coverage(self, run_root, m):
        import glob
        if m.get('decode_by_kind'):
            return self.smoke_coverage_state(run_root, m)
        ev = ledger_events(run_root)
        rows = {json.loads(l)['position']: json.loads(l) for l in open(Path(self.cfg['manifest_dir']) / m['positions_file'])}
        ends = [e for e in ev if e['event'] in ('ATTEMPT_RESULT', 'ATTEMPT_FAILED')][:m['caps']['smoke_calls']]
        starts = {(e['logical_id'], e['attempt']): e for e in ev if e['event'] == 'ATTEMPT_START'}
        ok = [e for e in ends if e['event'] == 'ATTEMPT_RESULT']
        ctrl = [e for e in ok if e.get('kind') == 'control']
        reply = [e for e in ok if e.get('kind') == 'reply']
        paths = []
        for e in ctrl:
            unit = e['logical_id'].rsplit('|', 2)[0]
            rid = e['logical_id'].replace('|control', '|reply')
            r = next((x for x in ok if x['logical_id'] == rid), None)
            turn = starts.get((e['logical_id'], e['attempt']), {}).get('turn')
            done = next((x for x in ev if x['event'] == 'TURN_DONE' and x.get('unit_id') == unit
                         and x.get('turn') == turn), None)
            cand = (rows.get(rid) or {}).get('candidate_actions') or {}
            mi = starts.get((rid, r['attempt']), {}).get('model_input_sha256') if r else None
            paths.append(dict(control=e['logical_id'], control_output_tokens=e.get('output_tokens'),
                              control_finish=e.get('finish_reason'), reply_in_smoke_window=bool(r),
                              resolved_arm=(done or {}).get('arm'),
                              reply_input_is_frozen_candidate_of_resolved_arm=bool(mi and done and cand.get(done.get('arm')) == mi)))
        gate = next((e for e in ev if e['event'] in ('SMOKE_PASSED', 'SMOKE_FAILED')), None)
        out = dict(utc=now(), smoke_event=(gate or {}).get('event'), window_calls=len(ends), window_results=len(ok),
                   control_8_token_results=len(ctrl), reply_384_token_results=len(reply),
                   reply_max_new_tokens=m['decode']['reply']['max_new_tokens'],
                   control_max_new_tokens=m['decode']['control']['max_new_tokens'],
                   control_to_reply_paths=paths,
                   covered=bool(ctrl and reply and any(p['reply_input_is_frozen_candidate_of_resolved_arm'] for p in paths)),
                   scope='technical only (ledger identities and token counts); no reply content read; does not stop the run')
        write_atomic(run_root / 'SMOKE_COVERAGE.json', out)
        return out

    def run(self, dry):
        c = self.cfg; run_root = Path(c['run_root'])
        lock = open(self.state / 'LAUNCHER.lock', 'a'); fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if run_root.exists() or Path(c['approval_out']).exists() or Path(c['sealed_event']).exists():
            self.status('refused_already_used', note='one launch only'); return 1
        if sha(c['b_receipt']['path']) != c['b_receipt']['sha256']:
            self.status('refused_b_receipt_changed'); return 1
        if 'researcher_approval_record' in c:             # joint state: the researcher's own approval of THIS package
            ra = c['researcher_approval_record'] or {}
            if not ra.get('path') or not Path(ra['path']).is_file() or sha(ra['path']) != ra.get('sha256') \
                    or not c.get('researcher') or not c.get('decision_evidence'):
                self.status('refused_no_recorded_researcher_approval'); return 1
        m = self.manifest()
        until = time.monotonic() + c['max_wait_seconds']
        while True:
            a, bad = self.check_a(m)
            if not bad:
                bad = self.device_free()
            if not bad:
                ap = self.approval(m, a)
                self.NS.admit(m, ap, self.NS.sha(Path(c['bundle']) / 'BUNDLE.json'), Path(c['exec_root']))   # raises on mismatch
                break
            self.status('waiting', reasons=bad)
            if dry:
                return 0
            if time.monotonic() >= until:
                self.status('waiting_window_elapsed_not_launched', reasons=bad); return 0
            time.sleep(c['poll_seconds'])
        if dry:
            self.status('dry_run_all_conditions_met'); return 0
        write_atomic(c['approval_out'], ap, 0o444)
        ap_sha = sha(c['approval_out'])
        env = dict(PATH='/usr/bin:/bin', HOME=os.environ.get('HOME', '/tmp'), PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
                   PYTHONPYCACHEPREFIX=c['pycache'], CUDA_VISIBLE_DEVICES='', PYTHONPATH=str(Path(c['exec_root']) / 'project/src'))
        raw_marker = run_root / 'RAW_SEAL_MARKER.json'
        g = subprocess.run([c['python'], 'scripts/need_aware/naa_system.py', 'launcher', '--exec-root', c['exec_root'],
                            '--bundle', c['bundle'], '--manifest-dir', c['manifest_dir'], '--run-root', str(run_root),
                            '--approval', c['approval_out'], '--python', c['python'], '--handoff', str(raw_marker),
                            '--receipt', ap['prerun_receipts']['a']['path'], '--receipt', c['b_receipt']['path'],
                            '--export-cmd', c.get('export_command', 'export')],
                           cwd=Path(c['exec_root']) / 'project', env=env, capture_output=True, text=True)
        if g.returncode:
            self.status('launcher_generation_failed_not_launched', stderr=g.stderr[-2000:]); return 1
        job_env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        with open(run_root / 'job.out', 'ab') as out:
            p = subprocess.Popen(['/bin/bash', str(run_root / 'JOB.sh')], cwd=run_root, env=job_env,
                                 stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        write_atomic(run_root / 'LAUNCH.json', dict(protocol='naa-system-launch-v1', utc=now(), launcher_pid=os.getpid(),
            job_pid=p.pid, job_sha256=sha(run_root / 'JOB.sh'), run_sha256=sha(run_root / 'RUN.sh'),
            approval=dict(path=c['approval_out'], sha256=ap_sha), method='B conditional launcher; never relaunches'))
        self.status('launched', job_pid=p.pid, run_root=str(run_root), approval_sha256=ap_sha)
        return self.watch_and_seal(p, run_root, m, ap, ap_sha, raw_marker)

    def watch_and_seal(self, p, run_root, m, ap, ap_sha, raw_marker, poll_seconds=30):
        """Observe the job until it exits, then ALWAYS write the seal event. Smoke statistics and reading the ledger
        while it is being appended are best effort: any error there is recorded and can never lose the final seal."""
        c, smoke, notes = self.cfg, None, []

        def record_smoke():
            try:
                out = self.smoke_coverage(run_root, m)
                self.status('running_smoke_recorded', smoke_event=out['smoke_event'], covered=out['covered'])
                return out
            except Exception as exc:
                notes.append('smoke coverage not recorded: ' + type(exc).__name__ + ': ' + str(exc)[:300])
                return None

        while p.poll() is None:
            try:
                if smoke is None and any(e.get('event') in ('SMOKE_PASSED', 'SMOKE_FAILED') for e in ledger_events(run_root)):
                    smoke = record_smoke()
            except Exception as exc:
                notes.append('ledger observation error: ' + type(exc).__name__ + ': ' + str(exc)[:300])
            time.sleep(poll_seconds)
        if smoke is None and list(run_root.glob('model/LEDGER.*.jsonl')):
            smoke = record_smoke()
        event = dict(protocol=c.get('sealed_protocol', 'naa-system-sealed-for-a-v2'), utc=now(), job_rc=p.returncode,
                     run_root=str(run_root), approval=c['approval_out'], approval_sha256=ap_sha)
        try:
            raw = read(raw_marker) if raw_marker.is_file() else {}
        except Exception as exc:
            raw = {}; notes.append('raw seal marker unreadable: ' + type(exc).__name__)
        exp = run_root / 'export'
        es = exp / 'EXPORT_SUMMARY.json'
        try:
            head = read(es) if es.is_file() else {}
        except Exception as exc:
            head = {}; notes.append('export summary unreadable: ' + type(exc).__name__)
        try:
            event.update(gpu_rc=raw.get('gpu_rc'), export_rc=raw.get('export_rc', 1), export=str(exp), manifest=c['manifest_dir'],
                         manifest_sha256=c['manifest_sha256'], bundle=c['bundle'], bundle_sha256=c['bundle_sha256'],
                         export_summary_sha256=sha(es) if es.is_file() else None,
                         export_summary_manifest_sha256=head.get('manifest_sha256'),
                         prerun_receipts=ap['prerun_receipts'],
                         smoke_coverage=(dict(path=str(run_root / 'SMOKE_COVERAGE.json'), sha256=sha(run_root / 'SMOKE_COVERAGE.json'))
                                         if smoke and (run_root / 'SMOKE_COVERAGE.json').is_file() else None),
                         first_launch_excluded=(c.get('first_launch') or {}).get('run_root'),
                         **({k: c[k] for k in ('manifest_file_sha256', 'material_freeze_sha256', 'execution_code_sha',
                                               'policy_sha256') if k in c} if c.get('export_command') == 'joint-state-export' else {}),
                         a_action="score under A's frozen evaluation; B has not read any gold or reply content")
            if c.get('sealed_protocol') == 'naa-state-joint-sealed-v1':      # A state_delivery.validate_seal_event keys
                event.update(final=bool(es.is_file() and p.returncode == 0 and raw.get('export_rc') == 0),
                             result_kind=head.get('result_kind'), execution_head=c['executor_head'],
                             manifest_sha256=c['manifest_file_sha256'], manifest_canonical_sha256=c['manifest_sha256'],
                             material_freeze_sha256=c['material_freeze_sha256'], evaluation_overlay_sha256=c['evaluation_overlay_sha256'],
                             policy_sha256=c['policy_sha256'], run_id=head.get('run_id'),
                             export_summary=dict(path=str(es.resolve()), sha256=sha(es)) if es.is_file() else None)
            if c.get('sealed_protocol') == 'naa-b-writer-pilot-sealed-v1':   # A writer-pilot event contract keys
                rr = exp / 'RESOURCE_RECEIPT.json'
                cost = read(exp / 'cost.json') if (exp / 'cost.json').is_file() else {}
                final = bool(es.is_file() and raw.get('export_rc') == 0)
                event.update(final=final, result_kind=head.get('result_kind'), run_id=head.get('run_id'),
                             execution_head=c['executor_head'], manifest_file_sha256=c['manifest_file_sha256'],
                             manifest_canonical_sha256=c['manifest_sha256'], bundle_sha256=c['bundle_sha256'],
                             selection_freeze_sha256=c['selection_freeze_sha256'], policy_sha256=c['policy_sha256'],
                             export_summary=dict(path=str(es.resolve()), sha256=sha(es)) if es.is_file() else None,
                             runner_exit_code=p.returncode,
                             actual_resource_receipt=dict(path=str(rr.resolve()), sha256=sha(rr)) if rr.is_file() else None,
                             run_status=('failed_no_export' if not final else 'stopped' if cost.get('stops') else
                                         'finished' if raw.get('gpu_rc') == 0 else 'failed'),
                             stops=[x.get('reason') for x in cost.get('stops', [])])
        except Exception as exc:                       # never lose the notification: seal what is known
            notes.append('seal field error: ' + type(exc).__name__ + ': ' + str(exc)[:300])
            event.setdefault('final', False)
        event['observer_notes'] = notes
        write_atomic(c['sealed_event'], event)
        self.status('sealed_handed_to_A', sealed_event=c['sealed_event'], sealed_sha256=sha(c['sealed_event']), notes=notes)
        return 0


def main():
    p = argparse.ArgumentParser(); p.add_argument('--config', required=True); p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    cfg = read(a.config)
    L = Launcher(cfg)
    try:
        sys.exit(L.run(a.dry_run))
    except SystemExit:
        raise
    except BaseException as exc:
        L.status('error_not_launched_or_stopped', error=type(exc).__name__ + ': ' + str(exc)[:2000]); raise


if __name__ == '__main__':
    main()
