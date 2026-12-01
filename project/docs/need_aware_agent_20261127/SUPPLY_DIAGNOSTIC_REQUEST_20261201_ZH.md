# 固定前序对话的信息供给诊断：共同申请（A/B 有限 CPU 验收完成）

本文件是本轮唯一共同申请。A 已完成材料和评价冻结，B 已完成唯一执行包及预算；**A 于2026-12-01完成针对执行 HEAD `561ce400`、manifest `f4c5d6e2` 的一次有限 CPU 验收，双边回执见第7.8、8节。保留原14次尝试、1次技术重试、2次加载、90秒/请求、700 GPU秒候选，拟在研究者具体批准后24小时内执行一次。当前仍没有新 GPU 授权。** 不从旧 pilot 的批准继承额度，不为压缩预算重建包。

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

**待 B 在本文件补齐**（B 已于 2026-12-01 在第 7 节补齐）：唯一执行 HEAD、manifest 文件/canonical SHA、执行 bundle/request-list SHA、运行环境与目录；物理尝试/重试/加载/GPU墙钟/单请求时限及停止政策；请求顺序；其实际 CPU 接线结果。B 可以复用被冻结的13输入，不能顺手运行旧六回复或 Writer/Controller。本轮 GPU 上限由 B 核算并提交研究者，A 不擅自借用旧额度或填写虚构回执。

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

## 7. B 的唯一执行身份、资源上限与回执（2026-12-01，B）

B 只读了 A 交接文件、`FREEZE.json`、`SUMMARY.json`、`PROVENANCE.json`、`runtime/MODEL_BINDING.json` 和 `runtime/requests13.private.jsonl`，**没有打开 `evaluation/` 下任何文件**。`SUMMARY.json` 中的原六条评分即本文第 1 节已公开的数字，不影响任何输入。

### 7.1 唯一执行身份

| 项目 | 值 |
|---|---|
| 执行 HEAD | `561ce4009d2279d7b79d1f31981ab387a1e313c4`（PR #46；干净工作树 `Metacom5_3-naa-exec-supply1`） |
| manifest 文件 SHA | `f4c5d6e20bae5a97b0dca3f8a91c7062154ec3fb64322f0c99340f124fec7928` |
| manifest canonical SHA | `4484db012babd9ff5aa93a39c55ed21b7dacea0280bc1ccf84307820c9890954` |
| 执行 bundle（runner 请求清单）SHA | `d7039542ae242bb16a3f93bbc075daba6a2d50103b004a214a9120bd81fe0886` |
| A FREEZE SHA | `7f907169c646d5b85719e7b21f7eeb81731792809d8f35520de6a392b2960c37` |
| A 交接文件 SHA | `a6b783c4fe0748f7b12ecc49346f20f545ce4ae440b63fb93e326d3653bf8b31` |
| 运行环境 SHA | `c3e1919e…`（与 writer pilot 相同的 Python 与依赖） |
| 模型 | Qwen/Qwen3.5-9B，`g_id` `naag:Qwen35:8ab8d77b…`；只绑定并放行 384-token 回复 decode |
| 包目录 | `/opt/tokkio-data0/naa/20261129/agent_b/supply_diagnostic/package_v1` |
| 计划运行目录 | `/opt/tokkio-data0/naa/20261129/agent_b/supply_diagnostic/runs/supply-1`（批准后才生成） |

运行器沿用现有的 `runtime.runner` + `NAAHFBackend` + `hf_worker`，代码未改。新增的 `supply_diagnostic_b.py` 只做接线：manifest、导出、技术核验、封存、沙箱和批准文件。

### 7.2 13 个输入的身份核对

逐条核对，13/13 全部通过：

- `naareq` 身份一致；
- native tokenizer 重新分词后与冻结的 `input_ids` 一致；
- `messages_sha256` 一致；
- 容量足够（最大 9,297 + 384 ≤ 16,384）；
- 没有状态块或 not-processed 文本；
- 没有评价字段；
- 共同 v2 guidance 在 system 消息中。

worker 只收到 `request_sha256`、`g_id`、`messages`、`input_ids` 和 `decode`。`source_records` 等 A 的元数据只留在 B 的私有副本中。

A 的 `MODEL_BINDING` 记录的 decode 是原 pilot 在 binding 层的 Writer decode（1536）；除此之外，所有字段与 B 的绑定一致。本次只绑定 13 个请求共同携带的 384-token 回复 decode。

### 7.3 执行顺序

1. 同一位置的两条成对执行：先 Context Only，再 Fixed B1。
2. 两条链按轮次交替：T26/0、T27/0、T26/1、T27/1、T26/2、T27/2。
3. 直接来源参考最后执行。

这样，同题请求相邻且直接参考不会挤占主位置；**技术停止仍可能发生在一对中间，不能保证任意前缀均有完整配对**。评价保留全部计划位置，完整配对另计。所有输入都已冻结，新输出不进入任何输入，所以顺序不会改变任何输入。这是对执行顺序的描述澄清，不改变原顺序或评分规则。

### 7.4 资源核算

吞吐取两次实测运行中偏保守的一侧：最近一次的 writer pilot（2026-11-30）和 c6000aa0。c6000aa0 含 23 个不少于 6k token 的输入（最长 9,236），0 失败。

| 实测项 | 取值 |
|---|---:|
| prefill | 4,850 tok/s |
| decode | 21.2 tok/s |
| 每次调用额外开销 | 0.26 s |
| 加载 | 38.7 s |
| 首次调用预热 | 33.1 s |
| 新长度档预热 | 8.3 s（按 2 次计） |
| teardown | 1.4 s（runner 预留 10 s） |

| 情形 | GPU 秒 |
|---|---:|
| 计划（每条输出 169 token，取 v2 回复的中位数） | 204 |
| 全部输出达 384 token、无失败 | 345 |
| 失败余量：2 次尝试跑满 90 s 超时，worker 退出后的 teardown 与重新加载，1 次重试最长请求 | 282 |
| **严格最坏** | **627** |

**B 的候选上限**：

- 13 个位置；
- 物理尝试最多 14 次；
- 技术重试最多 1 次；
- 加载最多 2 次；
- 单请求时限 90 s；
- **GPU 硬上限 700 s**，包含加载、预热、推理、失败及关闭（最坏值向上取整到百位）。

为什么要 2 次加载：任何一次 generate 失败后 worker 都会退出。只批 1 次加载的话，技术重试永远跑不起来（writer pilot 也是如此，那次 0 失败，所以没有影响）。第 2 次加载只在 worker 因技术失败退出后，用于那 1 次重试。

按研究者本轮指令及 A 的有限验收，保留上述唯一候选，不采用此前讨论的1次加载/0重试替代预算，也不因此重建 manifest。表中627秒是按实测速率加失败余量的预算估计，并非任何故障情形下均能完成13请求的数学上界；执行硬上限仍是700秒，达到上限则按原停止政策保留未完成位置。

### 7.5 停止政策

- **全局停止**：GPU 上限（预留 10 s teardown）、物理尝试上限、清单外的请求、设备或存储守卫。
- **模型停止**：连续 2 次技术失败，或需要第 3 次加载。
- **单请求**：最多 2 次尝试；全程只有 1 次技术重试。
- **不设 smoke 门**。空输出和 384-token 长度终止都是模型输出，原样记录，不重试，也不触发停止。
- 不按回复内容重试、筛选或停止。停止后不自动续跑或重跑，需要研究者重新批准。
- **已知代价**：重新加载后，runner 会先重试失败的那一条。如果是确定性失败，就会因连续 2 次失败而停止，其后的位置记为 not_executed（见 7.7 的超时演示）。

### 7.6 导出、技术核验与封存

导出目录为 `<run root>/export`，包含：

- `outputs.private.jsonl`：13 行，含 A 要求的 12 个字段，另有 `attempts`、`output_token_ids_sha256`、`length_stop`、`main_comparison` 等。状态只有 completed、failed、timeout 和 not_executed 四种。
  - `model_input_sha256`：A 冻结的 `naareq`；
  - `request_sha256`：`naasup:` 加 A FREEZE SHA 与完整 A 行的摘要；
  - `terminal_ns`：终止那次尝试的 supervisor 墙钟。
- `EXPORT_SUMMARY.json`：主比较 12 行与直接参考 1 行分开计数；18 个主位置 = 这 12 行 + A 复用的 6 条。
- `RESOURCE_RECEIPT.json`：本次物理运行的全部成本（加载、生成、teardown、其他、失败），以及每个 arm 的 token 数和时间。B1 由 A 预先在 CPU 上算好，不计入 GPU。
- ledger 的字节副本。

**技术核验**（`B_VERIFY.json`）只检查身份、完整性、失败保留、成本和上限。completed 只代表模型返回了输出，不代表语义成功。

**封存**：无论运行、导出、核验是否成功，`JOB.sh` 都会写 `handoff/B_SUPPLY_DIAGNOSTIC_SEALED_FOR_A.json`（protocol `naa-b-supply-diagnostic-sealed-v1`），含 A 要求的 12 个字段。没有导出时 `final=false`、`run_status=failed_no_export`。A 的评分目录为 `model_evaluation_v1/seal-<EXPORT_SUMMARY 完整 SHA>`。

### 7.7 B 的一次 CPU 接线检查（执行 HEAD `561ce400`，干净工作树）

- **测试**：need_aware 共 307 项通过、2 项跳过（新增 9 项）。
- **三次 plumbing**：都在与真实运行相同的沙箱内进行，输出为合成文本，不是模型结果；技术核验均通过。

| 情形 | 结果 | 尝试 / 重试 / 加载 | 封存 |
|---|---|---|---|
| 正常 | 13/13 完成 | 13 / 0 / 1 | final，finished |
| 瞬时 worker 失败（T27/1 Fixed B1） | 重新加载后重试成功，13/13 完成；失败的那次尝试保留在记录中 | 14 / 1 / 2 | final，finished |
| 持续超时（T26/1 Context Only） | 该位置 timeout，其后 8 个 not_executed，原因"连续 2 次技术失败" | 6 / 1 / 2 | final，stopped |

- **沙箱 canary 通过**：
  - 沙箱内不可见：A 的整个 supply 根（runtime、evaluation、FREEZE）、A 交接文件、旧评价目录和所有禁止根；
  - 沙箱内可读：manifest 和模型；
  - 沙箱内的 HEAD、干净度、运行环境，以及存储、设备、锁守卫全部通过。
- **篡改探测 8 类全部被检出或拒绝**：
  - 改请求文件；
  - 改输出文本；
  - 删失败的尝试；
  - 删计划行；
  - 换输入身份；
  - A 回执不符（包括 `gpu_authorized=true` 和旧 material_v1 的 FREEZE）；
  - 批准文件不符（旧协议、其他包的 manifest、超出上限）；
  - 无批准或在沙箱外运行：在碰设备前拒绝，且未建立运行目录。

### 7.8 B 回执

| 文件 | SHA |
|---|---|
| B 预运行回执 `package_v1/receipts/B_PRERUN_RECEIPT.supply.json` | `ad207c0c0037df1e88a767488cb915206816e4d15a0a8c2e33c2f9caabe52e2f` |
| B 接口 `handoff/B_SUPPLY_DIAGNOSTIC_INTERFACE_FOR_A.json` | `a9e0932dfac184196accdc3ed291bd5bee389fad78afbb766b447adccf4e4e6b` |
| 沙箱 canary `package_v1/SANDBOX_CANARY.json` | `64c5c7bee65552426269d492818e19d363508fc4300c8e509eaba6873f62f257` |
| 篡改记录 `package_v1/TAMPER.json` | `68590351d3ec23620b7f68bfc618cc8456ddebb7a3ee1fa9b8983692a0b0021e` |

B 确认第 6 节的接口、回执、封存文件名和字段，并接受 A 的冻结材料作为唯一输入。B 不运行 Writer、Controller、原六条回复或 material_v1，不新增提示，不裁剪输入，不重新检索。

**A 已完成一次有限验收**，并写入 `handoff/A_SUPPLY_DIAGNOSTIC_RECEIPT_FOR_B.json`（见第8节）。以下实际字段已通过 B 原 `check_a_receipt()` 接口：

- `protocol=naa-a-supply-diagnostic-receipt-v1`
- `side=A`
- `accepted=true`
- `gpu_authorized=false`
- `execution_head`
- `manifest_file_sha256`
- `manifest_canonical_sha256`
- `bundle_sha256`
- `a_material_freeze_sha256`
- `policy_sha256`：FREEZE 中 `evaluation/POLICY.json` 的 SHA，即 `4e430e49…`

A 接受700秒、2次加载等原候选上限，未改变 manifest。

**研究者批准后**，B 按以下顺序启动：

1. 逐字记录研究者指令（这是记录，不是签名）。
2. 用 `approval` 子命令核对 A 回执、GPU 空闲与锁、干净的 HEAD，然后写批准文件。
3. 生成 `JOB.sh`，启动一次。
4. 报告 PID 和日志路径后结束交互。不常驻监视，不轮询，不重跑。

**当前没有任何 GPU 授权，本文件也不是批准。**

## 8. A 的有限验收及最终交接（2026-12-01，A）

A 从 B 文档提交 `d08c255f12ddb4818320c5b463094ab5e629bb41` 安全接续；实际验收对象始终是干净执行树中的 `561ce4009d2279d7b79d1f31981ab387a1e313c4`。没有改执行器、状态代码、提示词、decode、任务、评价合同或 manifest，没有运行新模型或新 plumbing 作业，也没有启动等待程序。

| 事前交接 | 实际值 |
|---|---|
| A 回执 | `handoff/A_SUPPLY_DIAGNOSTIC_RECEIPT_FOR_B.json` |
| 回执 SHA | `a01346b6d509fc1c5b6aa9a8a2ef3f78084d291f71e018c082585e270b62fae3` |
| protocol / side | `naa-a-supply-diagnostic-receipt-v1` / `A` |
| accepted / gpu_authorized | `true` / `false` |
| 独立验收材料 | `/opt/tokkio-data0/naa/20261201/a_supply_diagnostic/acceptance_v1/ACCEPTANCE.A.json` |
| 验收材料 SHA | `e5ed3798b476b34afba650b83fe33b8e0b2c9b0d599ccbbcbf4aff74ba3b6031` |
| 评价政策 SHA | `4e430e4997b78683fc6eaecfe08fef81f53c66e0050f039600328b408e202607` |
| B 回执接口核对 | 原 `check_a_receipt()` 返回空问题列表 |

公开副本：[A回执](supply_acceptance_a_20261201/A_SUPPLY_DIAGNOSTIC_RECEIPT_FOR_B.json)、[验收统计](supply_acceptance_a_20261201/ACCEPTANCE_SUMMARY.A.json)。实际模型回复和原始历史没有上传。

**请求与评价边界**：13条 B 完整 A 行逐字段相等（含原文来源），并核对运行器真正送给 worker 的五个字段：request identity、g_id、messages、input_ids、decode。A 原生分词与严格前序检查通过；当前问题、0/2/4条实际前序、recent、RS全文、共同模板及384-token decode不变。六条原回复/评分及源文件hash不变，仍0 pass / 5 fail / 1 unknown；这不是新增模型评价。B绑定层由原Writer的1536改为本批实际回复384，其余模型身份字段相同，13条实际decode没有改变。

**接收演示**：只读取 B 已封存的三份 CPU plumbing，独立验证封存文件hash、完整ledger链、请求/输出转换、每个失败尝试、session成本与已返回token；没有再生成三份替身结果。

| 已有 CPU 情形 | 12个新主位置状态 | 单列参考 | 新主比较完整配对 | 尝试 / 重试 / 加载 |
|---|---|---|---:|---:|
| normal | completed 12 | completed 1 | 6/6 | 13 / 0 / 1 |
| transient | completed 12，保留失败尝试 | completed 1 | 6/6 | 14 / 1 / 2 |
| timeout | completed 4、timeout 1、not_executed 7 | not_executed 1 | 2/6 | 6 / 1 / 2 |

主计划分母仍18（12新＋6原真实回复），直接参考始终单列。上表只是接线证据：**plumbing被真实模型质量入口拒绝，不与六条真实评分合算准确率/质量**。未执行位置保留、没有输出的失败不作为“已完成但答错”。无导出事件也在内存中检查为 `failed_no_export` / `final=false`，进入技术失败接收而不评分；没有创建假终局封存事件。

**成本解释**：失败/重试按独立请求身份及attempt复算；加载和整个session保留。`terminal_ns`仅指最终那次尝试，A接收记录另列所有尝试时间，不能忽略前次失败及重新加载。`first_token_latency_ns`是worker内部代理值，不称客户端首次可见延迟。返回成功的输入/输出token可以精确复算；未返回的失败输出token保持未知，其时间已在session墙钟中。三份plumbing的原字段虽叫`gpu_wall_s`，这里只是CPU替身session时间，不是真实GPU消耗。实际运行后还需报告A预计算B1成本以及原状态条件的历史成本。

候选24小时窗口指具体研究者批准后的单次调度窗口，由B在批准记录和启动操作中遵守；本次没有增加或声称执行器具备新的日历期限检查。唯一HEAD、manifest、bundle及第7节预算完整保留；本回执允许共同申请进入研究者具体授权环节，本身不是GPU批准。

实际验收命令（退出0）：

```bash
cd /opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-writer-pilot-a
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python \
  project/scripts/need_aware/accept_supply_diagnostic_a.py \
  --interface /opt/tokkio-data0/naa/20261129/handoff/B_SUPPLY_DIAGNOSTIC_INTERFACE_FOR_A.json \
  --out /opt/tokkio-data0/naa/20261201/a_supply_diagnostic/acceptance_v1
```

该程序只读原材料，只在新的验收目录写记录；已存在的目录拒绝覆盖。需要复算时使用另一个临时输出目录，无须重新准备数据或启动后端。本轮有限验收和回执交接已完成，A结束交互。
