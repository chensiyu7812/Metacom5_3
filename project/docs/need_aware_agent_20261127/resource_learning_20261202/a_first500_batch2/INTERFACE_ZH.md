# B 接线与 A 结果编译

研究者指定的 N/C 请求保持 PR #59 的 `scale5000_v1/screen/requests.*.private.jsonl` 原字节。不要重新抽样、重新排序或用新训练材料改写这些请求。此次变更只更换训练材料的预算实现，并解除 first500 对剩余 4,500 题检索完成的依赖。

## 输入合同与字段映射

| 原字段/资产 | 训练用途 | 进入学生输入 |
| --- | --- | --- |
| PersonaMem train owner/family 与冻结 fit 身份 | 防跨划分、来源定位 | 不作为提示添加 |
| 原 question + cutoff 内历史 | 用户任务与 B 证据包 | 是 |
| 官方正确回复文本 | G1/Gclean 相同 `chosen` | 只作目标，不放入提示 |
| options、gold letter、source_spans | N/C 评分、来源检查、C 构造 | 自然训练提示无选项/gold 字段 |
| 原冻结 `g1_condition` | C/Cn/R 固定分配 | 仅交付该条件实际证据 |
| `reference_complete` | 原回复能否用于该条件的必要检查 | 否；不是语义充分性标签 |
| N/C 实际 ledger | 严格 64-token 协议与优先信号 | 否 |
| 12 条旧来源问题 + 新有限抽查 | 取并集排除 | 否 |

## 已完成文件

以下均在 `/opt/tokkio-data0/naa/resource_learning_20261202/a`：

- `scale_native_first500_v1/{C,Cn,R}.private.jsonl`：各 500 条，含实际 messages、来源、原生长度、目标可用标志；`MANIFEST.json` 已封存。
- `scale_supplements_B_native_v1/{G1,Gclean}.supplements.jsonl`：各 472 条，来源回复不变，非最终混合比例。
- `scale_source_audit_v1/AUDIT.private.json`：已有 12 条来源问题，必须保留。
- `first500_distribution_v1.json`、`first500_delivery_checks_v1.json`：实际计数和不覆盖历史检查。
- `FIRST500_READY_FOR_B.json`：本次机器可读交接，不是 GPU runner 的授权文件。

编译入口只读取所选 scope 的完整封存材料。`--retrieval` 在此指统一 C/Cn/R 材料包；不能继续传旧的不完整 R 目录或 192 题旧快照。扩展至 all 时需要相应 5,000 条同版本封存包，不能把 scope 检查关掉。

## 收到封存 N/C 输出后的 CPU 命令

在本分支工作目录使用既有 Python 环境。`NC_LEDGER` 指 B 交付的实际完成日志；若有多个已封存分片，按实际先后在 `--ledgers` 后列出。`POST_SCREEN_AUDIT` 是 A 有限分层抽查后的真实记录，不能复制 pre-screen 审计并改 phase。

```bash
A_DATA=/opt/tokkio-data0/naa/resource_learning_20261202/a
PY=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python
env CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 PYTHONPATH=project/src "$PY" \
  project/scripts/need_aware/resource_scale_screen.py receive \
  --prepared "$A_DATA/scale5000_v1" --ledgers "$NC_LEDGER" \
  --out "$A_DATA/first500_observed_scores_v1"

env CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 PYTHONPATH=project/src "$PY" \
  project/scripts/need_aware/resource_scale_screen.py compile \
  --prepared "$A_DATA/scale5000_v1" \
  --retrieval "$A_DATA/scale_native_first500_v1" \
  --scores "$A_DATA/first500_observed_scores_v1" \
  --pre-screen-audit "$A_DATA/scale_source_audit_v1/AUDIT.private.json" \
  --audit "$POST_SCREEN_AUDIT" --scope first500 \
  --supplements "$A_DATA/scale_supplements_B_native_v1" \
  --out "$A_DATA/first500_matched_fit_v1"
```

两个输出目录必须全新；重复执行应使用新版本目录。接收器可接纳 first500 日志而将其余 4,500 题留为 NOTRUN；编译只要求所选前 500 题的 N、C 各有实际完成记录。C 正确/N 有效错误只是训练优先信号，格式失败和截断不转为有效错误。

后置有限抽查 JSON 必须包含 `prepared_manifest_sha256`、实际 `screen_scores_manifest_sha256`、`phase="post_screen"`、`decision="proceed_with_filters"`、`withheld_task_ids`，并附实际样本与理由。无须全量人工认证。源问题名单与 pre-screen 取并集，不能因该次抽查未再次命中而解除。

最终产物 `G1.fit.jsonl` / `Gclean.fit.jsonl` 包含相同任务和目标，调用 B `validate_clean_pairing` 验证。SUMMARY 分开报告实际主样本数、主样本条件分布、目标来源、补充角色、完整序列 token 及短缺，不把补充量计作主记忆学习产出。B 接收后使用既有 `check-reader --max-seq 12000` 与匹配训练检查，绑定最终文件身份、初始化/LoRA/更新次数及实际预算。最终模型能力须在独立 Dselect/自然行为上验证。

## STALE 接口检查的可重放命令

```bash
env CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 PYTHONPATH=project/src "$PY" \
  project/scripts/need_aware/stale_bridge_check.py \
  --upstream-runner "$A_DATA/external_stale_v1/vendor/STALE/Evaluation/run_target_model.py" \
  --out "$A_DATA/external_stale_v1/cpu_bridge_check_v2"
```

这是三个合成夹具的 CPU 检查，不读正式数据、不调用模型。真实外部评价始终标记 `external_eval`/`training_allowed=false`；同一题不同模型使用同一 B 证据包。官方 state/前提/行为建议维度分开报告，缺失判定保留缺失，不输出伪造语义分数。此脚本没有自动下载权重、正式开封或申请预算的副作用。
