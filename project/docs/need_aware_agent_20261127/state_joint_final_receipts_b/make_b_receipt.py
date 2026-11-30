"""B final pre-run receipt for A's final state-joint package (b02ed654 / e85611f9 / 4f0e45bf).
CPU only; reads runtime-side files, A's handoff/receipt/READY, the receiver's config identity and status, and B-authored
verifier outputs. Never opens A's evaluation material, overlay or score outputs. Writes nothing if any check fails."""
import datetime, hashlib, importlib.util, json, os, subprocess, sys
from pathlib import Path

EXEC = Path('/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-state-final-v1')
F = Path('/opt/tokkio-data0/naa/20261129/agent_b/state_joint_final_v1')
A = Path('/opt/tokkio-data0/naa/20261129/a_state/joint_final_v1')
H = Path('/opt/tokkio-data0/naa/20261129/handoff')
OUT = F / 'receipts/B_PRERUN_RECEIPT.state-joint-final.json'
WANT = dict(head='b02ed65476a9734be7498ffb76e3c8ca254914f8',
            manifest='e85611f99568a3fbbe896462b6f563ff2aa6993173023e284fa8c9864a1a4984',
            manifest_file='33cb28f1e52b6721ede60526d024f19cc56010ae13d6b336aa0ea907d579ef9d',
            bundle='4f0e45bfdaa72fd24f218855f269b537f52e3e8ba98fdd1b6eb859abcdf27458',
            policy='fdad18d7f1451e0ebcb161ea0c3f4f7db978e34b95f6e4832d669702b0f85e05',
            overlay='d7e82e747cfbe6e5b1626b37aaafc5257e8c4a7093c619d2444362b392c4f089',
            freeze='123f4c0c07823a446b6e0b8d0f7b16934958c21f7a5c97371b949b80b70d85dc',
            runtime='c3e1919e150dd3402e109410e06bcd68c174ab98578e19cb415c718802badc7b',
            g_id='naag:Qwen35:8ab8d77bb4e7d2b741e1f4582a659d874cdecb49e704f03202d1598bae513ceb',
            ready='ab2c6fe97d1fe6b69ce5e0ce7b361c20406e840dc7010393b47c9b08023611d3',
            a_receipt='3d8316e3db794b41eb0c878bc5fd55fd25d435e5dcde25460a6253da1a668d3d',
            receiver_config='3fcb4b0071ffd758ecff67713b75d247aacf2c87f31fa3dc594faa12735a8083',
            binding='1c0b75d7d51edd2ea2ed18e76581fecc9878ddc01642613271cd358b23a8cf59',
            candidate='f5327f53d40838bffe3d1fd79153960fd3e551cb9e9790515f5c0d54bba14b0a')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


checks, bad = {}, []


def check(name, ok, detail=None):
    checks[name] = dict(passed=bool(ok), **({'detail': detail} if detail is not None else {}))
    if not ok:
        bad.append(name)


spec = importlib.util.spec_from_file_location('ns', EXEC / 'project/scripts/need_aware/naa_system.py')
NS = importlib.util.module_from_spec(spec); spec.loader.exec_module(NS)
from metacom_pm.need_aware.runtime.authorization import executor_clean, runtime_identity
from metacom_pm.need_aware.data.contracts import digest

pkg = json.loads((H / 'A_STATE_FINAL_PACKAGE_FOR_B.json').read_text())
head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=EXEC, text=True).strip()
clean = executor_clean(EXEC)
check('executor_head_and_clean', head == WANT['head'] == pkg['execution_head'] and clean['clean'], dict(head=head, clean=clean))
check('runtime_identity', digest(runtime_identity()) == WANT['runtime'])
check('bundle_sha', sha('/opt/tokkio-data0/naa/20261129/agent_b/state_joint_v4/bundle/BUNDLE.json') == WANT['bundle'] == pkg['bundle_sha256'])

m = NS.load_manifest(F / 'manifest')
files = {f: (sha(A / 'manifest' / f), sha(F / 'manifest' / f)) for f in ('MANIFEST.json', 'positions.jsonl', 'MATERIALIZE_SUMMARY.json')}
check('manifest_copy_byte_identical_to_A', all(a == b for a, b in files.values()), {f: a for f, (a, b) in files.items()})
check('manifest_identity', digest(m) == WANT['manifest'] == pkg['manifest_canonical_sha256']
      and files['MANIFEST.json'][0] == WANT['manifest_file'] == pkg['manifest']['sha256'])
check('manifest_executor_and_model', m['executor_checkout_head'] == WANT['head'] and m['bindings']['Qwen35']['g_id'] == WANT['g_id']
      and m['bindings']['Qwen35']['model_id'] == 'Qwen/Qwen3.5-9B' and digest(m['runtime']) == WANT['runtime'])
caps = m['caps']
check('caps_360_12000_2_40', (caps['max_physical_calls'], caps['max_gpu_seconds'], caps['max_model_loads_per_model'],
                              caps['max_retries_total'], caps['per_model_gpu_seconds']) == (360, 12000.0, 2, 40, 12000.0), caps)
dec = {k: v['max_new_tokens'] for k, v in m['decode'].items()}
check('decode_8_384_1536_greedy', m.get('decode_by_kind') is True and dec == dict(control=8, reply=384, writer=1536)
      and all(v['do_sample'] is False and v['num_beams'] == 1 and v['enable_thinking'] is False for v in m['decode'].values()), dec)
c = m['counts']
check('scope_counts', (c['new_terminals'], c['control_calls'], c['by_kind']['writer'], c['initial_writer_calls'], c['update_writer_calls'],
                       c['logical_positions'], c['groups']) == (116, 116, 88, 52, 36, 320, 28), c)
check('package_scope_matches', pkg['scope'] == dict(main_tasks=24, regressions=4, state_writers=88, new_replies=116, controls=116,
                                                    reused_old_replies=28, comparison_cells=144)
      and pkg['caps'] == dict(attempts=360, retries=40, loads=2, gpu_seconds=12000))

# A receipt <-> manifest (A/B receipts must agree on every identity)
ar = json.loads((A / 'A_PRERUN_RECEIPT.state-joint-final.json').read_text())
check('a_receipt_hash_and_copy', sha(A / 'A_PRERUN_RECEIPT.state-joint-final.json') == WANT['a_receipt'] == pkg['a_receipt']['sha256']
      == sha(F / 'receipts/A_PRERUN_RECEIPT.state-joint-final.json'))
check('a_receipt_agrees', ar['side'] == 'A' and ar['accepted_cpu_material_and_evaluation'] is True and ar['executor']['head'] == WANT['head']
      and ar['data']['bundle_sha256'] == WANT['bundle'] and ar['data']['material_freeze_sha256'] == WANT['freeze']
      and ar['data']['counts'] == c and ar['execution']['manifest_sha256'] == WANT['manifest']
      and ar['execution']['manifest_file_sha256'] == WANT['manifest_file'] and ar['execution']['runtime_sha256'] == WANT['runtime']
      and ar['execution']['g_id'] == WANT['g_id'] and ar['execution']['caps_in_manifest'] == caps
      and ar['execution']['decode'] == m['decode'] and ar['evaluation']['policy_sha256'] == WANT['policy']
      and ar['evaluation']['overlay_sha256'] == WANT['overlay'] and ar['evaluation']['config']['sha256'] == WANT['receiver_config'])

ready = json.loads((H / 'A_STATE_JOINT_READY_FOR_B.json').read_text())
check('a_ready', sha(H / 'A_STATE_JOINT_READY_FOR_B.json') == WANT['ready'] == pkg['a_ready']['sha256']
      and ready['protocol'] == 'naa-state-joint-ready-v1' and ready['gpu_authorized'] is False
      and (ready['execution_head'], ready['manifest_file_sha256'], ready['bundle_sha256'], ready['material_freeze_sha256'],
           ready['evaluation_overlay_sha256'], ready['policy_sha256']) ==
      (WANT['head'], WANT['manifest_file'], WANT['bundle'], WANT['freeze'], WANT['overlay'], WANT['policy'])
      and ready['A_receipt']['sha256'] == WANT['a_receipt'] and ready['evaluation_config']['sha256'] == WANT['receiver_config'])

# receiver: identity of its config, and that it is live-waiting on THIS run root / seal path (config read for routing keys only)
rc_path = A / 'receiver/CONFIG.json'
rc = json.loads(rc_path.read_text())
st = json.loads((A / 'receiver/STATUS.json').read_text())
alive = False
try:
    os.kill(int(st['pid']), 0); alive = True
except (OSError, ValueError, KeyError):
    pass
cand = json.loads((A / 'B_LAUNCH_CONFIG.CANDIDATE.json').read_text())
check('receiver_live_on_this_run', sha(rc_path) == WANT['receiver_config'] and st.get('status') == 'waiting_for_final_seal' and alive
      and st.get('config_sha256') == WANT['receiver_config'] and rc['execution_head'] == WANT['head'] and rc['result_kind'] == 'model'
      and rc['manifest_sha256'] == WANT['manifest_file'] and rc['bundle_sha256'] == WANT['bundle'] and rc['policy_sha256'] == WANT['policy']
      and rc['event_path'] == cand['sealed_event'] and rc['run_root'] == cand['run_root']
      and rc['sealed_root'] == cand['run_root'] + '/export', dict(pid=st.get('pid'), status=st.get('status'), utc=st.get('utc')))
bd = json.loads((A / 'JOINT_STATE_BINDING.json').read_text())
check('binding', sha(A / 'JOINT_STATE_BINDING.json') == WANT['binding'] and bd['manifest_sha256'] == WANT['manifest_file']
      and bd['execution_code_sha'] == WANT['head'] and bd['caps'] == dict(max_physical_attempts=360, max_gpu_seconds=12000,
                                                                          max_model_loads=2, max_retries=40))
check('candidate_config', sha(A / 'B_LAUNCH_CONFIG.CANDIDATE.json') == WANT['candidate'] and cand['executor_head'] == WANT['head']
      and cand['manifest_sha256'] == WANT['manifest'] and cand['bundle_sha256'] == WANT['bundle'] and cand['runtime_sha256'] == WANT['runtime']
      and not Path(cand['run_root']).exists() and not Path(cand['approval_out']).exists() and not Path(cand['sealed_event']).exists())

for n in ('echo', 'none'):
    d = json.loads((A / f'B_AUTHORED_CHECK.{n}.json').read_text())
    check(f'b_authored_verifier_{n}', d['passed'] is True and not d['failed'], dict(checks=len(d['checks'])))
can = json.loads((F / 'check/SANDBOX_CANARY.json').read_text())
check('sandbox_canary_relocated_manifest', can['passed'] and can['guards_passed'] and can['inside_guards']['head'] == WANT['head'])

if bad:
    raise SystemExit('B receipt NOT written; failed: ' + ', '.join(bad))
r = dict(
    protocol='naa-system-prerun-receipt-v1', side='B', utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    prepared_by='Claude Code (NAA work line B): independent CPU verification of A\'s final package; not a researcher or human signature',
    accepted_common_package=True, gpu_authorized_by_this_receipt=False, training_authorized=False,
    gold_read=False, evaluation_side_read=False,
    basis=dict(researcher='2026-11-30: adopt A final package (PR #39 c8dc93cb); B 0d27da5e/2e728991 package not adopted, kept, never run',
               a_final_package=dict(path=str(H / 'A_STATE_FINAL_PACKAGE_FOR_B.json'), sha256=sha(H / 'A_STATE_FINAL_PACKAGE_FOR_B.json'))),
    executor=dict(head=head, worktree=str(EXEC), clean=clean),
    data=dict(bundle='/opt/tokkio-data0/naa/20261129/agent_b/state_joint_v4/bundle', bundle_sha256=WANT['bundle'],
              material_freeze_sha256=WANT['freeze'], counts=c),
    execution=dict(manifest=str(F / 'manifest'), manifest_sha256=WANT['manifest'], manifest_file_sha256=WANT['manifest_file'],
                   manifest_copy_of=str(A / 'manifest'), runtime_sha256=WANT['runtime'], g_id=WANT['g_id'],
                   caps_in_manifest=caps, decode=m['decode']),
    evaluation=dict(policy_sha256=WANT['policy'], overlay_sha256=WANT['overlay'],
                    config=dict(path=str(rc_path), sha256=WANT['receiver_config'])),
    a_receipt=dict(path=str(A / 'A_PRERUN_RECEIPT.state-joint-final.json'), sha256=WANT['a_receipt'],
                   run_copy=str(F / 'receipts/A_PRERUN_RECEIPT.state-joint-final.json')),
    a_ready=dict(path=str(H / 'A_STATE_JOINT_READY_FOR_B.json'), sha256=WANT['ready']),
    checks=checks,
    sandbox_relocation=('The frozen executor hides /opt/tokkio-data0/naa/20261129/a_state inside the run sandbox; binding the manifest or '
                        'A receipt from there makes the run refuse itself before any GPU use (CPU probe: forbidden_visible=[a_state]). '
                        'The run therefore reads byte-identical copies under agent_b/state_joint_final_v1; identities unchanged.'),
    limitations=['CPU verification only; model capability unknown until the real run and A scoring.',
                 '11,906 s is an estimate; hard caps 360/12,000/2/40 remain binding.'])
OUT.write_text(json.dumps(r, indent=1, ensure_ascii=False) + '\n'); os.chmod(OUT, 0o444)
print(json.dumps(dict(written=str(OUT), sha256=sha(OUT), checks=len(checks)), indent=1))
