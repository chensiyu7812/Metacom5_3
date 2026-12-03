# A：60 条原目标封存与阶段 1 交接（2026-12-03）

本交付执行研究者第七号决定的运行授权。固定 1,700 条处理池、50 条回归材料和新增 60 条校准材料均保持不变，不重新筛选 N/C，不产生新的词汇准入规则。旧训练申请继续暂停。

## 已完成的实际来源判断

60 条原目标已在读取阶段 1 模型结论前完成并封存。每条包含实际输入身份、原目标哈希、六个语义维度的判断、可定位的来源引用、错误或不确定性说明，以及 AI 审查身份。

| 原目标两侧适用性 | 数量 |
| --- | ---: |
| 两侧均有效 | 24 |
| 至少一侧存在可定位错误 | 20 |
| 无法可靠确定 | 16 |

10 条被本次 AI 来源审查标记为具有严重错误。此数字不是人类金标、总体错误率或模型校准结果。59 个关键声明参考条目仍需与实际模型输出进行语义对齐；59 不能直接充当遗漏率分母。

120 个侧输入中，99 个完成了全文阅读。其余 21 个主要是干净侧已出现决定性问题或仍无法确定时未继续阅读的长侧，明确记录为未知。24 条“两侧有效”均完成两侧阅读；相同输入保留相同判断。不能把未读侧写成已核验。

私有原始记录：`/opt/tokkio-data0/naa/resource_learning_20261202/a/semantic_calibration60_pre_model_v1/`。其中 `ORIGINAL_REVIEW.private.jsonl` 是 60 条可读实际记录；`MANIFEST.json` 的 SHA-256 为 `f797bc2da7adac700b671ce10268e8b8df852c4993673e774a5a49628f69cce8`。原记录不改写；后续异议另行记录。不要把这些标签送入教师或用于调提示词。

已冻结的 60 条与原 16 条烟测范围无交集。来源审查表未包含旧词汇处置、G1/Gclean 名称或模型结论。AI 审查者仍可能有共同模型偏差，不声称独立人类认证。

## 实际模型运行证据

已核对 B 的下载回执及**已结束的** `stage0/a_teacher_np8` 批次，摘要见 [运行回执](B_STAGE0_COMPLETED_PHASE_RECEIPT.json)：

- 下载回执记录 32,217,831,690 字节模型文件及其哈希；A 未重复下载或启动 GPU。
- Qwen3.5-27B Q4_K_M 成功加载，8 槽、总上下文 163,840，实际最长 J 输入 10,391 token。
- 该批耗时 951.8 GPU 秒，峰值显存 27,363 MiB，采样平均利用率 72.1%。它不是阶段 0 总成本。
- E：6 个输出，5 个正常、1 个 Abstain；P：6 个正常输出。
- J：10 个计划逻辑输出中 7 个最终解析失败、1 个传输失败、2 个未执行，成功解析为 0；18 次物理尝试完整保留。

B 已在 `af6c1682` 记录针对该烟测的输出合同修正。该批不能证明语义能力接入成功；本交付不宣布阶段 0、阶段 1 或阶段 2 达标。没有读取活跃批次作持续监督，也没有修改其执行代码。

## 有限实现修正

本分支合入 B 的 `020ec45b` 与后续 `af6c1682`，复用其单一执行器、官方接口和历史进程组硬截止守卫。另在本工作树补充以下修正，供 B 在下一执行身份冻结时集成：

1. MiniCheck 保存官方返回的精确 `used_chunks`，并记录各分块/声明组合的原生渲染长度；保留原标签、总分及逐块分数。多块最高分仍不能直接准入。
2. J/R 中任一不可定位引用均显式失败，包括混合真伪引用和维度判断中的引用；存在引用仍不等于语义支持。
3. J 的 `not_in_evidence` 与 MiniCheck 的支持结果冲突时保留分歧，不直接计为确认错误。
4. JM 交叉复核中新发现的声明不得消失后通过；缺少完整逐侧检查时保留未知，不递归增加修复轮次。

上述修正独立提交为 `d71738d4`，便于 B 合入同一个执行器。

这些是输入输出及处置检查，未使用 60 条模型结果调方法，未改语义提示词、模型、采样、总体架构或 GPU 预算。若 B 已有后续等价修正，应合并而非创建第二套实现。代码检查不能替代真实校准。

## 校准接收

[CALIBRATION_METRICS.json](CALIBRATION_METRICS.json) 固定本次分母及推进条件。原目标保留/恢复分母为全部 24 条 AI 审查有效任务，缺失和未执行不能从分母剔除。修复成功分母取全部实际 R 尝试任务，包含失败、未知、无输出和任务未完成者。修复成功必须依据新目标的单独盲态复核；原评分不复用。50 条回归与 60 条校准分别报告。

`project/scripts/need_aware/resource_semantic_calibration.py` 直接读取 B 现有 `merge` 和 `targets` 文件：

```bash
python project/scripts/need_aware/resource_semantic_calibration.py compare-originals \
  --review-root /opt/tokkio-data0/naa/resource_learning_20261202/a/semantic_calibration60_pre_model_v1 \
  --key-file /opt/tokkio-data0/naa/resource_learning_20261202/a/semantic_pool1700_v1/private/calibration_key.private.jsonl \
  --merged "$B_ORIGINAL_MERGE" --out "$A_NEW_COMPARISON_DIR"

python project/scripts/need_aware/resource_semantic_calibration.py prepare-repairs \
  --review-root /opt/tokkio-data0/naa/resource_learning_20261202/a/semantic_calibration60_pre_model_v1 \
  --key-file /opt/tokkio-data0/naa/resource_learning_20261202/a/semantic_pool1700_v1/private/calibration_key.private.jsonl \
  --targets "$B_REVISED_TARGETS" --out "$A_NEW_REPAIR_REVIEW_DIR"
```

三个 B/A 输出变量绑定真实封存文件及新的输出目录，不能填合成结果。工具拒绝身份变化、重复任务、旧评分套用到新目标和覆盖输出；修复盲表不携带原评分或模型结论。它不会自动判定修复成功或发放阶段 2 放行。

阶段 1 的实际 E/P/M/J/JM/R、修复后复核及账本封存后，A 才能完成模型比较、遗漏对齐、修复质量评价与有效训练文件编译。当前新增合格训练对为 0，含义是**尚未取得完整语义校准及修复复核结果**，不是已判定无可用监督。不得用空分母、全拒绝或通用化回复宣布质量通过。阶段 2 在已有授权内按实际条件推进，不为普通批次重复申请；Generator 训练仍不在本次授权内。
