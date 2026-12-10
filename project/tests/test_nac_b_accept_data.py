"""NAC B3: acceptance of an A NAC-Data increment (accept_nac_data.py). CPU, synthetic rows, no model."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
sys.path.insert(0, str(ROOT / 'tests'))
import accept_nac_data as AD  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import contracts as C  # noqa: E402
from test_nac_b_learning import fit_rows  # noqa: E402


def wjl(p, rows):
    p.write_text(''.join(json.dumps(r) + '\n' for r in rows))


def make(tmp, inc_rows, r2_rows, *, val_fams=('famV',), ledger=(), groups=()):
    inc, r2 = tmp / 'inc', tmp / 'r2'
    inc.mkdir(); r2.mkdir()
    wjl(inc / 'fit.private.jsonl', inc_rows); wjl(inc / 'groups.private.jsonl', list(groups))
    reader = [C.fit_to_reader(C.validate_fit(r)) for r in inc_rows]
    wjl(inc / 'reader_fit.private.jsonl', reader)
    (inc / 'val.private.jsonl').write_text('NOT JSON: A only, must never be opened\n')
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    files = {n: dict(audience='B_training', sha256=sha(inc / n), rows=None)
             for n in ('fit.private.jsonl', 'groups.private.jsonl', 'reader_fit.private.jsonl')}
    files['val.private.jsonl'] = dict(audience='A_only', sha256='x', rows=1)
    (inc / 'manifest.json').write_text(json.dumps(dict(files=files)))
    wjl(r2 / 'fit.private.jsonl', r2_rows); wjl(r2 / 'REVISION_LEDGER.private.jsonl', list(ledger))
    (r2 / 'forbidden_families.private.txt').write_text('\n'.join(val_fams))
    (r2 / 'SEAL.json').write_text('{}')
    return inc, r2


def test_accepts_inherited_with_new_provenance_and_never_reads_a_only(tmp_path):
    rows, groups = fit_rows()
    inherited = [dict(r, origin=dict(admission='A-v0.1')) for r in rows[:4]]
    rec = AD.accept(*make(tmp_path, inherited + rows[4:], rows[:4], groups=groups))
    assert rec['status'] == 'B_ACCEPTED', rec['failures']
    assert rec['checks']['inherited'] == dict(same_fit_id_as_r2=4, content_changed_under_same_id=0, new_fit_id=8,
                                              new_id_with_r2_io=0)
    assert rec['checks']['reader_equals_A_reader_fit']['equal'] and 'val.private.jsonl' not in rec['read_files']


def test_refuses_validation_family_superseded_parent_and_changed_inherited_content(tmp_path):
    rows, _ = fit_rows()
    old = dict(rows[2], fit_id='fam0:gone')
    led = [dict(op='exclude', fit_id='fam0:gone')]
    changed = dict(rows[3], chosen='keep 0 (edited)')
    inc_rows = [rows[0], rows[1], changed, dict(old)] + rows[4:]
    rec = AD.accept(*make(tmp_path, inc_rows, [rows[3]], val_fams=('fam2',), ledger=led))
    assert rec['status'] == 'B_REFUSED'
    kinds = {f.split(':')[0] for f in rec['failures']}
    assert {'placement', 'superseded', 'inherited'} <= kinds


def test_identical_io_under_distinct_ids_is_flagged_not_refused(tmp_path):
    rows, _ = fit_rows()
    dup = dict(rows[2], fit_id='fam0:sem-copy', task_id='fam0:ts-copy')
    rec = AD.accept(*make(tmp_path, rows + [dup], []))
    assert rec['status'] == 'B_ACCEPTED' and rec['checks']['duplicates']['io'] == 1 and 'note' in rec['checks']['duplicates']
