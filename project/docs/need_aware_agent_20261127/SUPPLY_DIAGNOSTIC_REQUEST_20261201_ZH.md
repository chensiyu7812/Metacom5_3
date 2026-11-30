# 固定前序对话的信息供给诊断：共同申请（A 材料与评价已冻结）

本文件是本轮唯一共同申请的接续文档。A 已完成实际 CPU 材料、原请求重放和评价绑定；**B 负责补入唯一执行 HEAD、manifest、运行目录及资源上限，完成其回执后再交研究者批准。当前没有新 GPU 授权，也没有冒称 B 已会签。** 不从旧 pilot 的批准继承计算额度。

## 1. 已完成的材料与范围

依据研究者对 PR #44 的最新指令，只使用 Writer v2 真实 pilot 的两条三轮回复链。保持 NAA 既有研究方向；本次不开发 Writer v3，也不进入完整开发比较。

- 原运行：`naa-state-v2-model:8f59a402f78ff0e6d6376ad0`。
- 原执行 HEAD：`968f7e7c3d46ab739198b350fc6d7a59847ffa83`。
- 原封存摘要 SHA：`75e723b3d8eb08143ff88fa78512fc90006af39f50242aaa60c84557405b0b7f`。
- 唯一有效 A 材料：`/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2`。
- A `FREEZE.json` SHA：`7f907169c646d5b85719e7b21f7eeb81731792809d8f35520de6a392b2960c37`。这是材料身份，**不是另一份执行 manifest**。
- 主比较：6 位置 × 3 条件 = **18 位置**，其中 **12 次新 Generator 调用、6 条旧回复直接复用**。
- 另行预选 T26 最终轮的 **1 次直接来源参考**。不进入18位置主分母。总计13次新 Generator 调用、19个报告位置；0 Writer、0 Controller、0新状态。
- 全部原始对话、回复、状态和逐字请求仅在本机。GitHub 只提交代码、材料/请求 hash、统计、规则及交接。

| 原位置（0起算） | 当前任务概述 | Context Only 输入 tokens | Actual State Only 原输入 tokens | Fixed B1 输入 tokens | B1 实际送达/可检索记录 | 原 RS |
|---|---|---:|---:|---:|---:|---|
| T26 / 0 | 本人恐高、拒绝攀岩；姐姐喜欢攀岩 | 409 | 583 | 1,664 | 28/28 | 无 |
| T26 / 1 | 寻找“安静满足”的词 | 627 | 828 | 1,882 | 28/28 | 无 |
| T26 / 2 | 为本人推荐周末运动爱好 | 531 | 732 | 2,044 | 30/30 | 无 |
| T27 / 0 | 说明不再喜欢恐怖片，转为轻松喜剧 | 413 | 607 | 8,621 | 61/261 | 无 |
| T27 / 1 | 溏心蛋的煮制时长 | 1,079 | 1,300 | 9,297 | 46/261 | 原有同一 procedure |
| T27 / 2 | 为自己的电影之夜推荐三部影片 | 592 | 813 | 8,792 | 81/263 | 无 |

直接来源参考的完整输入为611 tokens。原六回复评分仍为0 pass / 5 fail / 1 unknown，仅作已验证的复用值；**新条件尚无模型输出或质量结果**。

## 2. 唯一变化是当前信息供给

三个主条件保持原当前请求、原来的实际同链前序对话、合法历史截点、公共 Generator v2 模板、模型、decode 和该位置实际 RS 供给一致：

1. **Context Only**：完整去掉状态块，包括 not-processed/coverage gap 说明；不放原文。保留共同 system 提示，不能顺便删除其中的通用约束指导。
2. **Actual State Only**：复用原六回复及当时实际交付的状态。六处 `history_read` 均为空；原消息、原生 token 输入身份和原逻辑请求身份均已核对。B 不再生成这六条。
3. **Fixed B1**：完整去掉状态块，沿用 `companion.B1_SPEC`：**dense / all / 8192**，BGE revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`，使用现成 `Memory.read`、`pack` 和 U0 raw render。这里是完整 Agent 已冻结的全部合法说话人配置，不误套旧 MCQ 的 user_only 配置。检索 query 只用原当前请求。

B1 保留原近期窗口排除逻辑：每处 recent 为最后两个实际 live 消息；它们已在输入中，不在原文块重复。第0/1轮检索静态合法历史，第2轮还可检索第0轮的实际用户和助手消息；当前及未来轮次不能进入历史。先前助手建议不是用户确认事实。

**禁止将本轮新输出接到下一位置。** 所有13个新输入已经用原 v2 前序对话生成并冻结。这是局部固定前序对照，不是三种策略各自向前运行。Context Only 的近期助手回复本身可能携带原状态影响；因此它也不能被解释为整个交互从未使用过记忆。

实际 RS 仅 T27 / 1 有，六位置逐一绑定原 skill ID 和全文；不运行新的适用性判断或选择器。其他位置不加 RS。共有 Generator v2 模板完全不变。

可复算请求存于 `runtime/requests13.private.jsonl`，含实际 `messages`、原生 `input_ids`、`model_input_sha256`、decode、合法来源记录。B 可直接复用已有单次生成器；不得增添条件专属提示、重新整理内容或裁剪输入。`runtime/contexts6.private.jsonl` 保存逐位置前序、cutoff、实际 B1 排序及供给记录。评价合同、旧输出和旧评分在独立 `evaluation/`，不交给执行后端或检索器。

## 3. 直接来源参考与已查明的供给情况

预选 T26 / 2 的唯一原文为 `state-regression:p4-subject:u0`、message 28 的完整用户消息：它同时包含姐姐喜欢攀岩与本人恐高、明确拒绝。不得抽取为人工正确状态、改写措辞或另加指导。其余共同输入和 RS 与主条件一致。

该参考是**人工指定来源的诊断**，不是自动获取方法、可部署方案、上界成绩或新增主比较。它用于区分“关键证据已得到仍违约”与“大量信息中的选择/利用问题”；一条回复不能完成普遍归因。

现成 B1 在 T26 / 2 已实际取到同一拒绝消息；在 T27 / 2 也已取到 message 262 的电影偏好变化消息。因此后续可以检查实际利用，而不是将失败一概称为没有来源。B1 的出现位置/hash/合法性只确认供给，不确认回复收益。词义问题则重点检查不必要的个人化；当前普通问题正确性仍按原合同评价。

## 4. 评价冻结

原 `replies6.contracts.private.jsonl` 逐字复制；原 `system_v2.validate_rating` 未改；沿用七维度：任务完成、事实准确、约束遵循、记忆误用、必要澄清、技能执行质量、帮助质量。`requirements:goal`、`prohibitions:unsupported` 和 unknown 规则全部保留。

- Actual State Only 复用六条原评分；新反事实带来的资源归因写入独立分析字段，不事后改旧分。
- 新12条按同一合同评分，额外1条单列。普通事实/推理错误、不合适电影描述等即使超出状态研究主题，也不能据此改判通过。
- 附加归因记录：历史是否必要、必要信息是否实际取得、主体与服务对象是否匹配、无关个性化、当前与过去适用性、基础事实/推理错误。必须绑定实际来源、已送达文本及回复证据。未知保持 unknown；任务类别不自动成为资源必要性标签。
- 预定三个同题比较：Context Only→Actual State Only、Actual State Only→Fixed B1、Context Only→Fixed B1。报告六位置完整状态表、两条链、修复/退步/unknown，主要任务目标与七维度均保留。
- 计划、执行完成、已审查、已解决分母分别报告。失败、超时、未执行、未审查分开；技术失败纳入计划分母敏感性，不伪装为语义错误。任何新结果不能触发质量重试、任务筛选或追加条件。
- 384-token 限制、finish reason 和是否实际影响完成分别记录。长度终止不一律记错，不补写输出。
- 这是已暴露开发链的描述性分析，不报告人口泛化置信区间、显著性、等效或独立方法优势。原独立盲审材料不改；实际未有人审时明确单次 AI 辅助开发分析。

详细机器合同及文件 SHA 见 [POLICY.json](supply_diagnostic_a_20261201/POLICY.json)、[FREEZE.json](supply_diagnostic_a_20261201/FREEZE.json)；验证结果见 [VALIDATION.json](supply_diagnostic_a_20261201/VALIDATION.json)。

## 5. B 资源核算与唯一执行身份的输入

| 已实测/固定输入 | 值 |
|---|---:|
| 新主比较逻辑调用 | 12 Generator |
| 独立直接来源参考 | 1 Generator |
| 新 Writer / Controller | 0 / 0 |
| 新请求输入 token 总数 | 36,562（主比较35,951） |
| 最大单请求输入 | 9,297 |
| 输出上限 | 每请求384；13请求合计最多4,992 |
| 现成输入/后端容量 | 12,000 / 16,384，所有请求均容纳，无裁剪 |
| 基座 | Qwen/Qwen3.5-9B，revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| decode | 原 greedy、单 beam、seed 0、thinking=false、384；完整值见 SUMMARY |

以原模型 `g_id`、完整文件 SHA 表与 native tokenizer 绑定。原六回复 Generator 实际生成合计49.2146秒、输出1016 tokens，只是 B 的核算参考；新的长 B1 输入不能按短输入时延直接等同。CPU B1 已实际执行并逐位置记录加载/编码/读取耗时，不计作 GPU 秒。后续报告必须区分离线预取与在线获取成本，不能因读缓存而将完整获取成本写零。

**待 B 在本文件补齐**：唯一执行 HEAD、manifest 文件/canonical SHA、执行 bundle/request-list SHA、运行环境与目录；物理尝试/重试/加载/GPU墙钟/单请求时限及停止政策；请求顺序；其实际 CPU 接线结果。B 可以复用被冻结的13输入，不能顺手运行旧六回复或 Writer/Controller。本轮 GPU 上限由 B 核算并提交研究者，A 不擅自借用旧额度或填写虚构回执。

成本报告分三层：新物理实验完整花费（含加载/卸载及失败）；逐请求 Generator 与实际/预计算 B1 CPU 成本；旧 Actual State Only 的历史成本及本次零新增生成。不能把零新增生成当零部署成本，也不能据此宣称完整 Agent 效率收益。跨运行缓存、环境与时延差异要注明。

## 6. 接线与收口

A 材料交接：`/opt/tokkio-data0/naa/20261129/handoff/A_SUPPLY_DIAGNOSTIC_FOR_B.json`。该文件只提供实际路径/hash及冻结范围，不构成执行批准。

本轮拟统一使用新文件名，不复用旧 pilot seal：

- B 执行包接口：`B_SUPPLY_DIAGNOSTIC_INTERFACE_FOR_A.json`。
- A 对该唯一包的回执：`A_SUPPLY_DIAGNOSTIC_RECEIPT_FOR_B.json`。
- B 完成事件：`B_SUPPLY_DIAGNOSTIC_SEALED_FOR_A.json`，protocol=`naa-b-supply-diagnostic-sealed-v1`。
- A 评分目录：`/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/model_evaluation_v1/seal-<EXPORT_SUMMARY完整SHA>`。

这些名称及 seal 字段在 A 交接内提供给 B 接续确认。不得现在生成虚假 READY、PID 或已运行状态。B seal 必须带 run_id、最终状态、执行 HEAD、manifest/bundle身份、A材料FREEZE SHA、导出摘要路径/hash、真实 ledger 和资源回执；逐请求含冻结材料位置、原生输入身份、实际全文/输出hash、技术状态、finish reason、token/时间。plumbing 结果不能进入模型效果表。

首版材料的 metadata 可变列表问题在本轮 CPU 验收中发现，已保留于本机并标记 `WITHHELD_NEVER_EXECUTE`；它从未交给模型。修正版本逐位置前序长度为0/2/4，13个实际输入的身份与首版完全相同。错误及修复记录见 [FAILED_PREPARATION_V1.json](supply_diagnostic_a_20261201/FAILED_PREPARATION_V1.json)。不覆盖原 pilot 或任何旧评分。

A 完成本交接后结束当前交互；不启动等待程序、GPU或新一轮方法开发。结果用于判断有效状态的实际增量及原文对缺失信息的补充价值，**不要求状态条件获胜**。
