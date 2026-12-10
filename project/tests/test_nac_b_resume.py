"""NAC B: staged continuation inherits the FROZEN agent config (resume regression of 12-10: a v2 stage0 continued with
the old 'v1 when --prev' default produced different requests). CPU, MOCK only."""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
import prepare_run as PR  # noqa: E402
from _common import AG, C  # noqa: E402


def sealed_stage(tmp, name, cfg, *, legacy=False, prev=(), g_id='g-mock'):
    """A stage dir (STAGE.json) + a run dir (stage_outputs + STAGE_RUN.json) as run.py leaves them."""
    sd, rd = tmp / f'{name}.stage', tmp / f'{name}.run'
    sd.mkdir(); rd.mkdir()
    d = asdict(cfg)
    if legacy:
        d.pop('state_version')
    st = dict(agent_config=d, agent_config_sha256=cfg.identity(), g_id=g_id, generator='MOCK',
              prev=[dict(path=str(p), sha256=C.file_sha(p)) for p in prev])
    (sd / 'STAGE.json').write_text(json.dumps(st))
    out = rd / 'stage_outputs.private.jsonl'
    out.write_text(json.dumps(dict(call_id=name + ':c0', text='x')) + '\n')
    (rd / 'STAGE_RUN.json').write_text(json.dumps(dict(manifest_dir=str(sd), outputs_sha256=C.file_sha(out))))
    return out


def test_fresh_run_defaults_v2_and_honours_explicit():
    assert PR.inherited_config([])[0].state_version == 'v2'
    cfg, rec = PR.inherited_config([], 'v1')
    assert cfg.state_version == 'v1' and rec is None


def test_continuation_inherits_v2_not_old_v1_default(tmp_path):
    out = sealed_stage(tmp_path, 's0', AG.NACConfig(state_version='v2', final_max_new_tokens=777))
    cfg, rec = PR.inherited_config([str(out)])
    assert cfg.state_version == 'v2' and cfg.final_max_new_tokens == 777       # full config, not only the version
    assert rec['agent_config_sha256'] == cfg.identity()


def test_legacy_stage_without_state_version_is_v1_and_keeps_identity(tmp_path):
    cfg0 = AG.NACConfig(state_version='v1')
    out = sealed_stage(tmp_path, 's0', cfg0, legacy=True)
    cfg, rec = PR.inherited_config([str(out)])
    assert cfg.state_version == 'v1' and rec['inherited_from'][0]['legacy_v1']
    assert cfg.identity() == cfg0.identity()


def test_explicit_conflict_mixed_chain_and_missing_provenance_are_refused(tmp_path):
    s0 = sealed_stage(tmp_path, 's0', AG.NACConfig(state_version='v2'))
    with pytest.raises(SystemExit, match='conflicts'):
        PR.inherited_config([str(s0)], 'v1')
    other = sealed_stage(tmp_path, 'o0', AG.NACConfig(state_version='v1'))
    with pytest.raises(SystemExit, match='mix agent configs'):
        PR.inherited_config([str(s0), str(other)])
    s1 = sealed_stage(tmp_path, 's1', AG.NACConfig(state_version='v2'), prev=[s0])
    with pytest.raises(SystemExit, match='incomplete continuation chain'):
        PR.inherited_config([str(s1)])
    assert PR.inherited_config([str(s0), str(s1)])[0].state_version == 'v2'
    bare = tmp_path / 'bare'; bare.mkdir()
    (bare / 'stage_outputs.private.jsonl').write_text('{"call_id": "b:c0"}\n')
    with pytest.raises(SystemExit, match='without provenance'):
        PR.inherited_config([str(bare / 'stage_outputs.private.jsonl')])


def test_outputs_changed_after_run_record_or_identity_drift_refused(tmp_path):
    s0 = sealed_stage(tmp_path, 's0', AG.NACConfig())
    s0.write_text(s0.read_text() + '{"call_id": "s0:c1"}\n')
    with pytest.raises(SystemExit, match='differ from their STAGE_RUN'):
        PR.inherited_config([str(s0)])
    s2 = sealed_stage(tmp_path, 's2', AG.NACConfig())
    st = tmp_path / 's2.stage' / 'STAGE.json'
    d = json.loads(st.read_text()); d['agent_config']['final_max_new_tokens'] = 5
    st.write_text(json.dumps(d))
    with pytest.raises(SystemExit, match='does not reproduce its identity'):
        PR.inherited_config([str(s2)])


def test_synthetic_mock_multi_stage_replay_completes(tmp_path):
    """The reproduced failure: stage0 (fresh v2) -> mock run -> stage1 with --prev must replay identical requests."""
    import replay
    from metacom_pm.need_aware.adaptive_v1 import synthetic as SY
    SY.build_bundle(tmp_path / 'bundle')
    stages, final, sd = replay.staged(tmp_path / 'bundle', 'arms.paths.private.jsonl', tmp_path)
    assert final['status'] == 'FINAL_EXPORTED' and len(stages) >= 2
    st1 = json.loads((tmp_path / 'arms.paths.private.jsonl.stage1' / 'STAGE.json').read_text())
    assert st1['config_inherited']['state_version'] == 'v2'
    assert st1['agent_config_sha256'] == json.loads((tmp_path / 'arms.paths.private.jsonl.stage0' /
                                                     'STAGE.json').read_text())['agent_config_sha256']
