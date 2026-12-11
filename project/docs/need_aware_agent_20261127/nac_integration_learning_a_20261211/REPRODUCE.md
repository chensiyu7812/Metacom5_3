# 复现入口

在本PR工作树执行。私有原始资产与旧seal必须存在；每个 `--out` 必须是新目录，不能覆盖本文交付。脚本均为CPU路径，没有模型执行授权。B根固定 `201cbfccd61cf7a2ed56ccbbfa28d842ad81f89d`；A脚本通过参数引用B，未改B实现。

```bash
export PYTHONPATH=project/src
NAA=/opt/tokkio-data0/naa
ART=$NAA/20261211/nac_integration_learning_a
BROOT=/opt/tokkio-data0/tokkio_projects/Metacom5_3-journal-b
SCRIPT=project/scripts/need_aware/adaptive_v1/a
DOC=project/docs/need_aware_agent_20261127/nac_integration_learning_a_20261211
CPU=/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python
NATIVE=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python

python "$SCRIPT/integration_source_scan.py" --naa "$NAA" --out /path/to/new_scan
python "$SCRIPT/export_native_supply.py" --data "$NAA/20261211/nac_data_a" --out /path/to/new_native_supply
python "$SCRIPT/recover_qualified_history.py" --naa "$NAA" --out /path/to/new_history --verifiable-manifest project/docs/need_aware_agent_20261127/verifiable_training_20261206/ARTIFACT_MANIFEST_PUBLIC.json

# Reviewed annotations remain private input artifacts; this compiles them, never generates new labels.
python "$SCRIPT/materialize_prefix_reviews.py" --pool "$ART/wf_prefix_review_pool.private.jsonl" --annotations "$ART/wf_prefix_annotations.private.json" --out /path/to/new_wf_cases.jsonl
# Equivalent command applies to multiturn_* and esca_prefix_* pools/annotations.
python "$SCRIPT/materialize_condition_groups.py" --parents "$NAA/20261211/nac_v12_a/v02_r2/cases.private.jsonl" --plans "$ART/challenge_frozen_plans.private.json" --freeze "$ART/challenge_plan_freeze.json" --labels "$ART/challenge_context_labels.private.json" --out /path/to/new_condition_groups

python "$SCRIPT/build_integration_learning.py" --naa "$NAA" --out /path/to/new_mixed --scan "$ART/source_scan_r1" --additional-cases "$ART/additional_cases_r3.private.jsonl" --native-feedback-rows "$ART/prism_native_feedback.private.jsonl" --native-feedback-masks "$ART/prism_native_feedback_masks.private.jsonl" --history "$ART/history_recovery_r1"
"$NATIVE" "$SCRIPT/native_capability_audit.py" --b-root "$BROOT" --fit "$ART/for_b_mixed_final_v2/fit.private.jsonl" --reserve "$ART/history_recovery_r1/long_context_qualified.private.jsonl" --out /path/to/new_native_audit
python "$SCRIPT/native_role_probe.py" --b-root "$BROOT" --cases "$NAA/20261211/nac_v12_a/v02_r2/cases.private.jsonl" --out /path/to/new_probe
python "$SCRIPT/snapshot_role_contract.py" --b-root "$BROOT" --out /path/to/new_role_contract.json
"$CPU" "$SCRIPT/condition_shortcuts.py" --bundle "$ART/condition_groups_r2" --out /path/to/new_shortcuts

# Full old learning + frozen postprocessing, not just reading an old report.
"$CPU" "$SCRIPT/replay_v02_dev.py" --private-root "$NAA/20261211/nac_v12_a" --expected project/docs/need_aware_agent_20261127/nac_v12_a_20261211/DEV_BASELINES.json --out /path/to/new_dev_rerun --rerun
python "$SCRIPT/export_learning_dev.py" --v12 "$NAA/20261211/nac_v12_a" --out /path/to/new_dev_interface
# Only after actual B predictions arrive; A-only labels are never B inference inputs.
python "$SCRIPT/score_learning_dev.py" --gold "$ART/dev_interface_r3/gold.private.jsonl" --predictions /path/to/actual_B_predictions.jsonl --edges "$ART/dev_interface_r3/plan_edges.private.jsonl" --out /path/to/new_scores.json

PYTHONDONTWRITEBYTECODE=1 "$CPU" -m pytest -q project/tests/test_nac_a_integration_learning.py project/tests/test_nac_a_state_action_v02.py project/tests/test_nac_data_sources.py project/tests/test_nac_a_recovered_sources.py
python "$SCRIPT/e1_summary_plot.py" --help
```

B原生检查在B工作树、以其自带 `_common` 和inventory执行，实际命令：

```bash
/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python project/scripts/need_aware/adaptive_v1/b/train.py --method G-task --plan-only --fit /opt/tokkio-data0/naa/20261211/nac_integration_learning_a/for_b_mixed_final_v2/fit.private.jsonl --groups /opt/tokkio-data0/naa/20261211/nac_integration_learning_a/for_b_mixed_final_v2/groups.private.jsonl --out /path/to/new_plan.json
```

依赖：源扫描使用pyarrow；CPU分类诊断使用numpy/scikit-learn；测试使用pytest；原生计数使用B已固定transformers/tokenizers及本地tokenizer文件，不载入模型权重。绘图才需要matplotlib。实际环境与旧E1环境分开，未安装或修改依赖。

公开文件只含统计/接口/哈希。`ARTIFACT_MANIFEST_PUBLIC.json`是交接入口：其中 `A_only` 文件不能作为B输入；原生辅助对象、接口探针、gold-state诊断各有独立audience与用途。`native_audit_final_v2`中PM兼容副本未加入规范主fit。所有生产版本的输入哈希和私有注释绑定留在seal与sidecar；没有把手工AI审查伪装成自动可重复的独立真人判断。
