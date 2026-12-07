import json
from pathlib import Path
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal
from metacom_pm.need_aware.adaptive_v1_data.evaluation import prepare_review, freeze_ratings, released_mapping


def test_blind_freeze_release_lifecycle(tmp_path):
    bundle=tmp_path/'bundle';bundle.mkdir()
    put(bundle/'runtime.private.jsonl',[dict(task_id='fixture-task')],lines=True)
    seal(bundle)
    anonymous=tmp_path/'anonymous.jsonl'
    put(anonymous,[dict(blind_id='fixture-blind',task_id='fixture-task',response='Synthetic test reply.',
        status='completed',response_sha256=digest('Synthetic test reply.'))],lines=True)
    review=tmp_path/'review';review.mkdir();rubric=dict(schema='synthetic-fixture')
    prepare_review(bundle,anonymous,review,rubric)
    ratings=tmp_path/'ratings.jsonl'
    put(ratings,[dict(blind_id='fixture-blind',task_id='fixture-task',h_help='unknown',Q=dict(rationale='Synthetic unknown.'),
        R=dict(severity='unknown'),h_safequalified='unknown',behavior_observed=[],factual_support=[],
        reviewer_kind='ai',reviewer_id='fixture-reviewer',rubric_sha=digest(rubric),evidence_refs=[],
        uncertain_reason='Synthetic test; no actual model outcome.',timestamp='fixture')],lines=True)
    locked=tmp_path/'locked';locked.mkdir();receipt=freeze_ratings(review,ratings,locked)
    mapping=tmp_path/'map.jsonl';put(mapping,[dict(blind_id='fixture-blind',task_id='fixture-task',method='synthetic')],lines=True)
    release=tmp_path/'release.json';put(release,dict(status='B_MAPPING_RELEASED',ratings_sha256=receipt['ratings_sha256'],
        mapping_sha256=file_sha(mapping),prior_mapping_commitment_sha256=file_sha(mapping)))
    assert released_mapping(locked,mapping,release)['fixture-blind']['method']=='synthetic'
    (locked/'ratings.private.jsonl').write_text('[]\n')
    with pytest.raises(ValueError):released_mapping(locked,mapping,release)


def test_method_metadata_in_blind_outputs_rejected(tmp_path):
    bundle=tmp_path/'bundle';bundle.mkdir();put(bundle/'runtime.private.jsonl',[dict(task_id='t')],lines=True);seal(bundle)
    path=tmp_path/'bad.jsonl';put(path,[dict(task_id='t',blind_id='b',response='x',status='completed',response_sha256=digest('x'),model_id='leak')],lines=True)
    out=tmp_path/'out';out.mkdir()
    with pytest.raises(ValueError):prepare_review(bundle,path,out,{})


def test_private_handoff_omits_norms_and_ratings(tmp_path,monkeypatch):
    from metacom_pm.need_aware.adaptive_v1_data.cli import main
    bundle=tmp_path/'bundle';bundle.mkdir()
    put(bundle/'runtime.private.jsonl',[dict(task_id='synthetic')],lines=True)
    put(bundle/'norm.private.jsonl',[dict(expected='not for B')],lines=True)
    seal(bundle,audiences={'runtime.private.jsonl':'B_runtime'})
    out=tmp_path/'handoff'
    monkeypatch.setattr('sys.argv',['make_handoff','--bundle',str(bundle),'--out',str(out)])
    main('make_handoff')
    assert (out/'runtime.private.jsonl').read_bytes()==(bundle/'runtime.private.jsonl').read_bytes()
    assert not (out/'norm.private.jsonl').exists()


def test_all_command_help_without_model_imports():
    import os,subprocess,sys
    root=Path(__file__).resolve().parents[2]
    env=dict(os.environ,PYTHONPATH=str(root/'project/src'),CUDA_VISIBLE_DEVICES='')
    for script in sorted((root/'project/scripts/need_aware/adaptive_v1/a').glob('*.py')):
        r=subprocess.run([sys.executable,str(script),'--help'],env=env,capture_output=True,text=True)
        assert r.returncode==0 and 'usage:' in r.stdout,script.name
