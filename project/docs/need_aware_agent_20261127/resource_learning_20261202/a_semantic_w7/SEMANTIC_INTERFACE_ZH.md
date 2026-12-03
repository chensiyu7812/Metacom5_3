# 固定语义池的官方工具接线与结果合同

这是已有实际数据的接线合同，不是新的研究架构。它不实现事实判断算法，不赋予 JSON 通过、来源字符串匹配或教师自报最终准入权。

## 已核对的官方实现

| 资源 | 实际核查与本轮接法 |
| --- | --- |
| [RefChecker](https://github.com/amazon-science/RefChecker/tree/1df1b25cee792ba2b171302e31ca4f768bd67703) | 观察到的官方代码 commit `1df1b25cee792ba2b171302e31ca4f768bd67703`；Apache-2.0。复用 `LLMExtractor(claim_format='subsentence')` 的 `.extract(batch_responses, batch_questions, custom_llm_api_func=...)` 和官方 parser。B 通过官方自定义后端入口调用获准的本地 Thinking 教师；A 不建立第二个模型执行器。 |
| [MiniCheck](https://github.com/Liyan06/MiniCheck/tree/b58b9fa69acbd1015ec970fa65dd752413a053d2) | 观察到的官方代码 commit `b58b9fa69acbd1015ec970fa65dd752413a053d2`；代码 Apache-2.0。[Bespoke-MiniCheck-7B](https://huggingface.co/bespokelabs/Bespoke-MiniCheck-7B) 模型卡标明 CC-BY-NC-4.0。复用 `MiniCheck(model_name='Bespoke-MiniCheck-7B').score(docs=..., claims=...)`，不自行实现打分器。 |
| [Qwen3.5-27B](https://huggingface.co/Qwen/Qwen3.5-27B)、[GGUF](https://huggingface.co/unsloth/Qwen3.5-27B-GGUF) | 模型卡 Apache-2.0。Q4_K_M 只是待 B 固定和实测的首选候选；本次未下载文件、未验证量化语义能力、未假定显存或吞吐。原生 Thinking 必须独立计入上下文、输出与耗时。具体权重 snapshot／文件 SHA 和运行器由 B 固定。 |
| [RARR](https://aclanthology.org/2023.acl-long.910/) | 复用证据驱动、尽量保持原回复的后编辑思想；不增加个人事实互联网检索。 |
| 现有 MemCalib | 保留 3,375 条专项记录和 52,659 个原子标签。参考 `correct_use/over_use/under_use/expected_answer_behavior/validity_scope` 等既有 rubric 定义；不把原任务标签传播给本轮 PersonaMem/ESConv/PrefEval 任务。 |

以上是来源及简要许可记录，不构建额外许可审批流程。代码观察身份与**实际运行身份**分开；B 的最终运行回执必须绑定实际 checkout、环境、权重字节、模板、输入和预算。

RefChecker 默认远端调用实现有重复尝试逻辑；通过官方 `custom_llm_api_func` 接入 B 的有限预算本地调用，避免绕过账本和硬上限。`RCClaim.attributed_sent_ids` 配合 `RCText.get_sentence_by_id()` 保留原回复句子定位。`RCSentence.start/end` 来自 spaCy token offsets，不能冒充字符 offsets。保留原句、声明文本、原始抽取响应、解析状态。官方嵌入定位器的相似度不是支持判定，也没有在本轮额外部署。

MiniCheck 官方输出依次为二元标签、聚合支持概率、文档分块及逐块支持概率。当前实现对文档分块取最大值，再在声明句子间取最小值。必须保存原始四项输出；本轮不可用任意块的最大值掩盖全历史冲突。优先让实际完整文档进入一次核验，并记录该模型的完整输入原生长度和实际分块数。无法完整容纳时保留未知或已批准的明确完整上下文处理，禁止静默裁剪、擅自换短文档或把分块最大值当最终准入依据。MiniCheck 二元支持不替代主体、状态、适用性和任务完成度判断。

## 实际字段映射

| 原数据／输入 | 本轮产物字段 | 约束 |
| --- | --- | --- |
| `example_id/group_id/owner_id/source_family/provenance` | `runtime/records.private.jsonl` 同名身份及 `original_provenance` | 对账字段；不整体暴露给教师 |
| 原 `chosen` | `original_target`、官方抽取输入 `response`、视图 `original_response` | 未经核验的候选回复，不是事实来源 |
| 当前请求 | 官方抽取输入 `question`、视图 `question` | 从原 renderer 的固定分隔符还原；不带 MCQ gold |
| 两侧实际 `messages` | `runtime/views.private.jsonl:messages` | 逐字保留、哈希绑定；禁止回查完整 persona/store 补事实 |
| 实际消息文档 | `document` | 按角色和消息序号完整序列化，用于 MiniCheck；问题中的前提仍需教师判别，不能一概当真 |
| 相同原回复／问题 | `extraction_id` | G1/Gclean 共享官方声明抽取 |
| 相同实际输入／目标 | `view_id` | 完全相同才共享核验，背景不同则分别判断 |
| 历史风险及旧处置 | `private/historical_navigation.private.jsonl` | 只供回归与分层报告；不进入运行或盲评提示 |

## 真实输出需要保留什么

每个模型事件保留实际模型与执行身份、请求哈希、原始输出、token、显存、耗时、终止原因及解析失败。每个声明保留抽取方法、原回复位置、显式／隐含、主体和说话者、时间／条件、否定／不确定性，以及全部 MiniCheck 原始输出、实际证据文档哈希。证据引用须定位到本视图的消息序号和原文；字符串核对只保证引用存在，不能证明语义正确。

Thinking 评价逐侧分别保留历史支持、主体归属、时间状态条件、当前适用性、言语行为及隐含前提、任务完成度六个维度；另报记忆依赖、依据充分性、有依据的个性化行为、严重错误和未知。实际提示见 `semantic_requests1700_v1/SEMANTIC_INSTRUCTION.txt`；调用时附真实官方工具观察，不得用占位字段运行后宣称已接入 MiniCheck。教师发现的遗漏声明或隐含个人前提需要事实核验，不能只查最初抽出的容易声明。空抽取、Abstain、超预算、输出截断、解析失败均不自动合格。

60 条校准评审只读取 `blind.review_forms.private.jsonl`，记录两侧各自的判断及可核对来源，不读取旧规则或工具结论。保留评审者身份与接触情况，未完成的判断保持空／未知。比较旧规则、事实核验、加入教师及修复三个层级的关键声明遗漏、错误接纳、错误排除、适用性错误与修复后完成度；同时报告各项可判断分母和未知数。60 条不证明整体零错误，先前 A 的 AI 审查不是独立金标。校准最多一次针对明确失败的修正，记录前后版本；不能按产量改规则。局部失败仅约束相应错误类型。

## 配对处置与一次修复

保留、恢复、修复、未知、无法使用及另列语义适配候选必须逐条有实际结果；已发现错误与潜在风险分开。历史 407 条不预先接纳，历史风险扣留及比例裁剪不预先排除。

一次修复调用只使用该任务的 **Gclean 实际可见输入**，避免把 G1 背景中额外事实制造为 Gclean 目标。原回复中的无依据断言本身不算证据。修复应最小化改动并保留完成任务所需的有依据个性化行为。两侧使用同一修复目标，随后重新抽取、核验，并在两个原始视图下分别检查适用性和完成度。再失败即未知／无法使用，不循环修复。真实状态变化导致两侧正确答案不同的记录，转为单独语义适配候选，不进入相同目标配对。

最终训练文件保持原任务、匹配顺序、初始化／更新计划约束。继续复用 B 的 reader、完整渲染 token 预算与 `check-matched`；记录每侧实际 token、目标修改和哈希。任何最终准入都必须有真实语义证据与有限校准支持，不能仅靠教师自报、二元分数、JSON 验证或 CPU 测试。当前没有最终训练文件，也没有新训练授权。
