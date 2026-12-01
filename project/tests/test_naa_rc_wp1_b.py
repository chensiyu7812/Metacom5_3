"""RC-A5: export-only sandbox (synthetic git repository; no real data, model or gold)."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('rc_wp1_b', HERE / 'scripts/need_aware/rc_wp1_b.py')
R = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(HERE / 'scripts/need_aware'))
spec.loader.exec_module(R)


def repo(tmp_path):
    r = tmp_path / 'repo'
    for rel, text in (('project/src/pkg/__init__.py', 'X = 1\n'), ('project/scripts/need_aware/tool.py', 'print(1)\n'),
                      ('project/data/evaluator_only/GOLD.txt', 'GOLD-CANARY\n')):
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text)
    g = lambda *a: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *a], cwd=r, check=True,
                                  capture_output=True)
    g('init', '-q'); g('add', '-A'); g('commit', '-qm', 'synthetic')
    return r, subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=r, text=True).strip()


def test_export_matches_commit_and_detects_tampering(tmp_path):
    r, head = repo(tmp_path)
    files = R.export_tree(r, head, tmp_path / 'exec')
    assert sorted(files) == ['project/scripts/need_aware/tool.py', 'project/src/pkg/__init__.py']
    assert not (tmp_path / 'exec/project/data').exists() and not (tmp_path / 'exec/.git').exists()
    att = dict(files=len(files), tree_sha256=R.digest(files))
    assert R.verify_export(tmp_path / 'exec', att)['ok']
    t = tmp_path / 'exec/project/src/pkg/__init__.py'
    t.chmod(0o644); t.write_text('X = 2\n')
    assert not R.verify_export(tmp_path / 'exec', att)['ok']
    (tmp_path / 'exec/project/src/pkg/extra.py').write_text('')
    assert not R.verify_export(tmp_path / 'exec', dict(att, files=len(files)))['ok']


@pytest.mark.skipif(shutil.which('bwrap') is None, reason='bubblewrap not installed')
def test_sandbox_mounts_export_only(tmp_path):
    r, head = repo(tmp_path)
    R.export_tree(r, head, tmp_path / 'pkg/exec')
    md = tmp_path / 'pkg/manifest'; md.mkdir()
    (md / 'MANIFEST.json').write_text('{}')
    canary = tmp_path / 'outside/CANARY.txt'; canary.parent.mkdir(); canary.write_text('secret')
    argv = R.rc_bwrap_argv(export_root=tmp_path / 'pkg/exec', manifest_dir=md, run_root=tmp_path / 'run',
                           python=sys.executable)
    targets = [str(r / '.git/objects'), str(r / '.git/HEAD'), str(r / 'project/data/evaluator_only/GOLD.txt'),
               str(canary), str(tmp_path / 'pkg/exec/project/src/pkg/__init__.py'), str(md / 'MANIFEST.json')]
    probe = ('import json,os,sys\nres={}\nfor p in json.loads(sys.argv[1]):\n    try:\n'
             '        open(p).read(1) if os.path.isfile(p) else os.listdir(p); res[p]="READABLE"\n'
             '    except Exception as e:\n        res[p]=type(e).__name__\nprint(json.dumps(res))')
    p = subprocess.run([*argv, '--', sys.executable, '-c', probe, json.dumps(targets)], capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr
    res = json.loads(p.stdout)
    assert [res[t] == 'READABLE' for t in targets] == [False, False, False, False, True, True]
