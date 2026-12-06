# 可验证反馈训练候选：实际数据与 CPU 核验（2026-12-06）

**得到一个可用于有限学习比较的窄任务子集，但尚未得到可靠的完整动态对话行为监督。**
128 个 IF-RLVR 原生文本操作任务已保留原输入、确定性目标和可执行核验；96 个 PersonaMem 候选仅验证选择题。
MemCalib 原子标签不能认证实际自然行为。24 个 τ-bench 训练任务的实际工具回放暴露参考动作错误和数据库奖励的覆盖缺口。
本轮没有模型输出、训练或效果提升结果；下面的“实际执行”均指数据处理、确定性验证器和原工具执行。

| 来源与用途 | 本轮实际数量／可辨认的独立单位 | 能验证什么 | 不能据此声称什么 |
|---|---|---|---|
| IF-RLVR 主候选 | 128 输入，128 原 key、128 不同基础文本；4 constraint ID，实际仅 3 操作家族 | 按当前明确指令复制、重复及提取字符范围的结果 | 动态用户状态、完整问答、潜在需求；128 不是 128 种机制 |
| PersonaMem 辅助候选 | 96 输入／96 原 fit 来源家族／96 合成 persona | 原生四选一标签；含 17 个 ask-to-forget 和 8 个第三方任务 | 自然回复落实、真实用户心理，或 17 条真实纵向状态轨迹 |
| MemCalib 来源审查 | 已批准 general fit32／32 query 家族／519 原子 | 原子 A/B/C 标签是否匹配；本轮不新增分类训练 | 519 个独立任务、真实人级独立、完整行为自动成功 |
| τ-bench 工具诊断 | 24 官方 train 任务／24 不同 user，涉及订单不重叠；共享初始数据库 | 原工具前提、数据库修改及最终状态等价 | 征求确认、完整政策遵循、自然帮助已正确 |
| ToolSandbox 代码审查 | 未运行场景、未纳入任务 | 可复用状态快照、增删改和 guardrail 评价代码 | 其所有评价均为精确原生反馈，或已有获准训练划分 |

以上单位不能相加后称为独立泛化样本。统计是来源与反馈能力诊断，无显著性或学习成效宣称。

## 真实候选和执行结果

### IF-RLVR：128 条原生操作任务，可用于窄范围 SFT／结果反馈比较

官方 [IFBench 说明](https://github.com/allenai/IFBench/blob/36e538d6c7fd293a810c662db36f2e359f87855d/README.md)
将测试集、双轮测试集与 **IF-RLVR training data** 分开。`allenai/IFBench_test` 即使使用名为 `train` 的 HF split，仍是测试来源，未读取其任务。
本轮仅读取 [IF_multi_constraints_upto5 的固定 train revision](https://huggingface.co/datasets/allenai/IF_multi_constraints_upto5/tree/2e3a77407b7fce69f95b248d64a884e3ae1c2423)：95,373 行、无 assistant 完成文本。
复用 [open-instruct/IFEvalG](https://github.com/allenai/open-instruct/tree/c1342e93c019b553fca6a86b8565c55b251ca865/open_instruct/IFEvalG) 的训练验证器，未用 IFBench 的 OOD 测试约束作训练任务。

只纳入原指令明确要求复制或范围提取、无需回答基础请求的单约束任务。原 prompt 必须与原 kwargs 及官方描述连续一致，未改写原输入；目标直接执行原生字符串操作产生。
固定每 ID 32 条，按固定哈希顺序、跨 ID 去重 key 和基础文本；目标超过 4,096 字符则排除，不截断。

| 原 constraint ID | 满足机械条件的可用池 | 本轮固定候选 |
|---|---:|---:|
| `copy:copy` | 404 | 32 |
| `copy:copying_simple` | 422 | 32 |
| `copy:copying_multiple` | 386 | 32 |
| `new:copy_span_idx` | 408 | 32 |

72,366 多约束行未纳入；另 21,342 个其他单约束任务的验证通常只覆盖形式要求，不能认证基础问答完成，因此未纳入完整结果子集。
本次四类池另排除目标过长 44 条、空白或原验证不通过 1 条。没有用生成器、Judge 或人工编写答案。

实际核验：

| 确定性检查输入 | 数量 | 官方接受 | 大小写敏感补充检查接受 |
|---|---:|---:|---:|
| 原生操作参考目标 | 128 | 128 | 128 |
| 空输出 | 128 | 0 | 0 |
| 增加未要求文字 | 128 | 0 | 0 |
| 删去最后字符 | 128 | 10 | 10 |
| 改变大小写（存在变化） | 120 | 119 | 0 |

删字符仍通过的 10 条均只删除末尾空白，属于所声明的边缘空白容忍，并非内容删除成功。
官方复制验证使用 `strip().lower()`，会接受大小写变化；唯一拒绝涉及非均一的 Unicode 大小写转换。
本地补充检查仅取消大小写折叠，保留原重复分隔符、次数和边缘空白处理。它**不是官方指标**；原官方结果独立保留。检查与选择规则在实际核验前写定，没有根据输出调阈值。
这些变体仅作验证器诊断，未加入训练数据。

[128 条公开候选索引](CANDIDATE_INDEX_PUBLIC.jsonl) 给出官方 train 的行号、constraint ID 和哈希，不发布原文或完整目标。
私有 `IF_RUNTIME` 与 `IF_SUPERVISION` 分开：前者只有原 messages；后者包含原参数、目标和来源。
普通 SFT 可以使用这些确定性目标；未来结果反馈学习使用同一批输入和上述明示核验，不借助语义 Judge。
这只支持**当前明确文本操作的执行学习**，不是已有动态用户信息学习成果，也不是本轮训练许可。

### PersonaMem：96 个原 fit 家族，保留 MCQ 边界

复用本机 [PersonaMem-v2 固定 revision](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/tree/ed956dea41521fc4499acbc63f966e0fd3c053ba) 的 train、原生四选一标签，以及项目现成的短答案协议和兼容解析器。
原 fit、历史未曝光候选共 2,218 条；原文片段可唯一定位且 MCQ 合法的池为 2,006 条，从每个原 fit 家族固定选一条，共 96 条。没有回收旧开发材料。
实际主体覆盖 self 88、others 8；ask-to-forget 17（也是该批 updated=True 的 17 条）。其他类型及计数见 [汇总](SUMMARY_PUBLIC.json)。不要把 `updated` 自动解释成真实时间演进。

保留完整合法 user/assistant 历史，删除源文件的隐藏 persona system 内容；标签和参考解释不进入 runtime。
输入完整文本为 119,716–176,193 字符，未截断，也未冒充精确 token 数。是否适合下一次有限预算取决于已选模型的上下文和预算，不能默认为低成本任务。

96 个原标签答案、96 个错误选项分别被短协议接受 96／0。
旧官方兼容解析器会接受“先给正确选项、再给相反选项”的全部 96 个矛盾输出；既有严格短协议接受 0。两套统计都保留，未改官方解析器。
自然表达、主体归属和约束落实只能通过选择偏好间接涉及，**不因此得到自然行为正确标签**。

### MemCalib：不把原子标签或关键词检查冒充行为验证

本机完整 `MemCalib_train_v2.full.jsonl` 有 13,500 条有效训练记录：general 3,375、coding 3,375、health_seed 6,750。
仅做训练文件结构清点；没有打开 test。旧 `MemCalib_train.jsonl` 是 11,880 条完整行加一条截断行，不能当完整训练源。
[实际文件哈希及结构清点](MEMCALIB_SCHEMA_PUBLIC.json) 保留这个问题；旧文件未修写。

coding 的 52,735 个原子仍是 `u_star` 与 `usage_rubric`；发布结构没有原生可执行测试用例字段。
实际抽读的三条 coding train 问题要求描述行为、步骤或机制，即使来源标为 APPS，也不能直接等同于原 APPS 程序与单元测试任务。没有新接回 APPS 或打开其测试集。

内容审查主要复用已批准 general fit32：519 原子中 Ignore 452、Bound 35、Control 32，保持原标签。
例如章节归位需要同时判断“属于哪个章节”和“是否误称先前已有该内容”；食谱限制需要区分推荐、否定与引用；链接格式可局部程序检查，但不能验证应恢复的全部资源。简单出现／不出现关键词不足以认证这些行为。
用户潜在心理需求没有可靠自动真值，未产生此类监督。

[官方实现说明](https://github.com/Quark-Medical/memcalib/blob/8eb018c18e9da84ba24fc2278a3ed5f906e80e47/README.md) 的训练流程依赖 Judge API；原标签是监督资产，不是自动判断新回复的执行器。
本轮完整行为主候选纳入 **0 条**。不新训练旧需求分类器，不把 519 原子扩充成 519 独立行为任务，不移动其余 reserve、Open-dev 或 tune。

### τ-bench／ToolSandbox：实际状态反馈有用，但不是完整交互监督

只读取旧版 [τ-bench 官方 retail `tasks_train.py`](https://github.com/sierra-research/tau-bench/blob/59a200c6d575d595120f1cb70fea53cef0632f6b/tau_bench/envs/retail/tasks_train.py)：500 synthetic 训练任务、271 user ID，全部 `outputs=[]`。
从六类首动作各固定选 4 个，事前去重 user 与所涉订单，得到 24 个任务。直接调用原版订单工具，不实例化 LLM user 或完整 Env；实际回放 47 个参考动作，并检查无动作与遗漏最后动作的状态。

24 个任务均改变数据库，静止不动均失败；但 3 个参考序列含余额不足错误。
训练行 253、148 的换支付动作失败；行 376 的最后一个改商品动作失败，**删掉这个动作仍得到同一个参考数据库**。
这是 [原数据库比较规则](https://github.com/sierra-research/tau-bench/blob/59a200c6d575d595120f1cb70fea53cef0632f6b/tau_bench/envs/base.py) 的实际覆盖缺口，不是模型表现。
所有参考回放均没有用户确认记录，而数据库检查本身不检查确认。不能把这些动作序列转成绕过确认的单轮 SFT 答案。
因此没有纳入完整交互训练；原工具执行代码和私有真实观测已保留，可供预算确定后判断复用价值。

旧仓库明确提示任务过时。新版 [τ³/τ2 评价说明](https://github.com/sierra-research/tau2-bench/blob/65e418bb7cea9cbf546811ac9ec96e7f4468e6c4/docs/evaluation.md) 区分 DB、环境断言、动作以及需语义判断的沟通／自然语言断言。
只核对其 retail split ID 元数据（train 74、test 40）；混合 `tasks.json` 未读取，未导入新测试任务。
本轮不创建完整环境、不修复旧 benchmark、不用语义 Judge 填补确认缺口。

[ToolSandbox 评价代码](https://github.com/apple-aiml-research/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/common/evaluation.py)
可复用快照增删改、精确／数值列匹配、milestone DAG 和 minefield 检查，但部分文本列默认使用 ROUGE-L。未证实适用的官方训练分区，未读取或纳入其 benchmark 场景。

## 隔离与下一次有限学习的结论

- PersonaMem 对原 tune／diag／select 的 owner 和 family 重叠均为 0；不读这些任务回复或评价。IF 基础文本对已有 2,035 个保护 query 哈希精确规范化匹配为 0。
- 哈希不证明跨语料语义无重叠，也不证明预训练未见。正式测试内容未打开；不能以未读取的测试集作完全无污染保证。
- 104 对原冻结评价及 163 注释未重新分析，未回填训练；G1、J1、M1 状态和两份不同的 48 调用清单均未改动。
- 未来普通 SFT 与结果反馈学习只能先对同一 128 条原输入、同一确定性目标／验证边界作有限比较；具体模型、学习方式与预算等研究者和 B 决定。96 个 MCQ 必须单列，不与自然行为成功率混合。
- **尚缺能同时验证动态信息变化、必要确认及自然帮助完成的可靠训练子集。** 不把本轮复制任务或旧 τ-bench 状态回放包装成解决这个缺口。本轮收口，不启动 router、GCU/NLI 修复、新标签、环境框架或训练。

AI 身份：本报告由 Codex A 做来源核验和探索性科学审读；程序返回值为实际 CPU 执行结果，不是人工评审或真实用户心理金标。

## 交付入口与复核

- [实际数值](SUMMARY_PUBLIC.json)、[固定配置和上游哈希](CONFIG_PUBLIC.json)、[候选索引](CANDIDATE_INDEX_PUBLIC.jsonl)、[隔离结果](ISOLATION_PUBLIC.json)。
- [最小数据／验证连接代码](../../../src/metacom_pm/need_aware/data/verifiable_training.py)、[准备脚本](../../../scripts/need_aware/prepare_verifiable_training.py)、[边界测试](../../../tests/test_need_aware_verifiable_training.py)。
- [复核命令及依赖](REPRODUCE.md)、[私有 artifact manifest](ARTIFACT_MANIFEST_PUBLIC.json)。后者记录真实本地位置和哈希，不伪造私有文件的 GitHub 链接。

公开范围仅统计、代码、固定配置和公开 train 的不含原文索引。完整 messages、历史、目标、工具观测和来源标签留在私有封存中。来源许可沿用 PersonaMem CC-BY-4.0、MemCalib CC-BY-SA-4.0 及上游 attribution、IF-RLVR ODC-BY-1.0 及其模型输出附加条款；本仓库没有重新发布这些完整数据。
