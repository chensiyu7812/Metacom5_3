# A → B：本轮唯一数据接口

根目录变量可取 `A_SCALE_ROOT=/opt/tokkio-data0/naa/resource_learning_20261202/a`。本批复用 `naa-rl-train-fit-v1`、RuntimeTask、SourceBundle 与既有请求协议；没有第二套 trainer 或 generator executor。

| 文件 | 用途 / 字段映射 |
|---|---|
| `scale5000_v1/ORDER.json`、`RULES.json` | 固定 5,000 顺序与程序过滤；前 500 为直接前缀 |
| `screen/requests.first500.private.jsonl` | B 首阶段 1,000 个实际请求；包含原生 input IDs、decode、g_id、request_sha256 |
| `screen/requests.remaining.private.jsonl` | 后 4,500 题 / 9,000 请求；须在实际批准范围内执行 |
| `runtime/tasks.mcq.jsonl` | 只用于 N/C 选择题，选项顺序已冻结，没有答案标签 |
| `runtime/tasks.natural.jsonl` | 自然训练输入，`task_mode=generation`、`options=[]` |
| `runtime/histories/`、`store_root/` | 复用既有合法 owner/cutoff 历史及 MemoryWriter 存储 |
| `evaluation/screen_gold.private.jsonl` | **A 评价侧**：原始正确回复、选项答案、来源行/原文哈希/坐标；不送给执行器 |
| `evaluation/candidates.private.jsonl` | train→fit 合法性、旧开发重用身份、来源簇、固定 condition |
| `materials/{C,Cn}.private.jsonl` | 实际自然 messages、source_ids、原生计数、trace；无 chosen / gold / options |
| `scale_retrieval_v2/R.private.jsonl` | 完整 CPU 检索结束后才封存；当前快照另见 `scale_retrieval_snapshot_v1` |
| `scale_supplements_v1/{G1,Gclean}.supplements.jsonl` | 472 条实际旧目标的配对补充目录；尚非最终混合集 |

全部路径和 SHA 以 [A_BINDINGS.json](A_BINDINGS.json) 为准；移动中的 `PROGRESS.json` 不能当作完成 manifest。CPU 检索 runner 自己写 `scale_job_v1/RETRIEVAL_V2_COMPLETION.json`，只有成功封存的完整 `MANIFEST.json` 才供最终编译。不要把部分检索快照当成独立测试或筛选效果。

CPU 接收输出（没有 `--ledgers` 时只生成全部未运行的状态，不产生伪标签）：

```bash
PYTHONPATH=project/src python project/scripts/need_aware/resource_scale_screen.py receive \
  --prepared "$A_SCALE_ROOT/scale5000_v1" \
  --ledgers /path/to/approved-first500-ledger.jsonl /path/to/approved-remainder-ledger.jsonl \
  --out "$A_SCALE_ROOT/scale_screen_observed_v1"
```

接收器兼容现有 runner 的实际事件格式，首个成功结果为该 physical SHA 的结果；重复执行成本仍单列，不择优选答案。拒绝 PLUMBING、其它请求或其它模型。未执行/错误终止/格式失败与 N 的有效错误分开统计。短答 length stop 只按执行器 `finish_reason=length`，达到 64 且 EOS 的情况另列，和 B 的格式报告一致。

编译必须具备指定固定阶段的真实筛选及有限 post-screen 来源审核；默认全量，也可加 `--scope first500` 先导出有效先导数据。2,000 条不是开训门槛。现在没有真实输出，执行会拒绝：

```bash
PYTHONPATH=project/src python project/scripts/need_aware/resource_scale_screen.py compile \
  --prepared "$A_SCALE_ROOT/scale5000_v1" \
  --retrieval "$A_SCALE_ROOT/scale_retrieval_v2" \
  --scores "$A_SCALE_ROOT/scale_screen_observed_v1" \
  --audit /path/to/post_screen_bounded_audit.json \
  --pre-screen-audit "$A_SCALE_ROOT/scale_source_audit_v1/AUDIT.private.json" \
  --supplements "$A_SCALE_ROOT/scale_supplements_v1" \
  --out "$A_SCALE_ROOT/scale_matched_fit_v1"
```

post-screen 审核必须绑定 `prepared_manifest_sha256`、`screen_scores_manifest_sha256`，注明 `phase=post_screen`、`decision=proceed_with_filters`、`withheld_task_ids`，并携带固定抽查选择及逐例理由。继承本批已知 12 个扣留 task IDs，不重新接纳已发现错误。此字段要求不是全量人工认证；A 以程序过滤和有限来源比较出具。

编译结果为 `G1.fit.jsonl` / `Gclean.fit.jsonl`。`chosen` 取官方正确回复全文，学生 messages 来自自然 RuntimeTask；`gold_choice_id` 只留在评价侧。原文回复和定位 source IDs 均保留在 provenance。两边 identical example/group ID 确保既有 `reader_epochs` 的种子排序一致。检查共同基座、LoRA、更新次数；不要求两边 token 量相同，不重新打开 G2 主比较。

预算规则实现于共享 `agent/native_budget.py` 与 `agent/resource_learning.py`：WP3 的旧 packer 只做候选供给；新身份对完整渲染做最终检查。超额只移除完整背景块，保护 Direct 坐标；Direct/显式输入本身超额则拒绝。不改历史 WP3 packing 身份，不覆盖旧评分。B 在新的 Ddiag/训练请求中应用该版本时重新记录 manifest 和代码身份；不能修改正在执行的批准包。

本分支 `check-reader` 仍生效 12,000，上限 4,096 仅作旧诊断。Gclean 使用同一 `train-reader --method Gclean` 后端，但还没有任何该命令的运行批准。训练后 Dselect 的 G0/G1/G2（若 G2 执行）和 Gclean 均应报告短答格式失败、length stop、实际长度及能力指标；严格保留同证据比较。5,000 条 N/C 请求的 GPU 秒预算由 B 基于这份实际输入及机器守卫提交，当前没有 N/C 运行授权。
