# Assessment 模块实施说明：交给 Codex 的工作契约

日期：2026-12-10。对应主报告 Assessment_Research_Report_ZH.html。

## 0. 目的、基线与交付状态

目标：将当前 NAC 已有状态/记忆/反馈能力整合成可追溯、可修订、允许未知的在线 Assessment；能够支持普通陪伴、实务任务和情绪支持，并为 PM 和行为策略提供有依据的当前状态。

基线仓库 chensiyu7812/Metacom5_3。当前 B 基线固定为 e1dbbe7496168237e6535c2b6bd8997b95e79074；最近 A 归因记录为 aaa8687b10ea86f41826f147cdfb38d92b9eb132。不要以 main 的旧实现替代。执行前读实际工作面的 AGENTS 和当前 manifest；若当前分支已有后续改动，做语义合并并记录基线，保留旧实验重放能力。

本次已经提供：

- assessment_contract_guards.patch：两文件、opt-in 契约保护补丁；13 项检查通过。
- assessment_bridge.py：绑定观察身份、严格解析、拒绝过期状态的工程原型；14 项检查通过。
- verify_contract_patch.py：可在应用补丁后的独立 checkout 对照固定原始 commit 验证。
- test_bridge.py、运行收据、当前代码审计、外部数据审计与曝光登记。

尚未提供：训练好的 Assessment 权重；完成接入的 NACAgent；实际模型语义正确率；新的端到端帮助收益。不得用 mock、schema 成功或补丁测试冒充这些能力。

## 1. 功能边界

Assessment 负责 facts/reports、主体与事件、当前任务、明确互动方式、情绪/评价/需求假设、行动准备程度、约束、状态操作、历史适用性、信息缺口、反馈归属。

PM 负责获取什么和计算多少；Behavior Policy 负责实际采取何种支持或事务动作；Generator 负责表达与执行；Memory Host 负责授权、原文、持久化和撤回；Judge 负责独立评价。逻辑上分工，不要求独立模型部署。

不建立全局固定 trust/readiness 作为默认真值。普通轮可无情绪支持需求；没有行为改变目标时 readiness=not_applicable。需要可多选、可未知，不把“clarify”直接等同用户需求。

## 2. 修改范围

根目录：project/src/metacom_pm/need_aware/adaptive_v1/。

| 文件 | 工作 |
|---|---|
| state.py / feedback.py | 应用提供的 strict opt-in 补丁；保留旧默认；后续语义能力不要伪装成该补丁已解决 |
| 新 assessment.py 或同等薄 facade | 接入 Bridge 思路；pre / post / post_expansion / write 的输入构造、推断调用、收据与状态身份 |
| contracts.py | 增加版本化 Assessment sidecar 和配置身份；A2 与 A3 预算分开，旧契约不静默变义 |
| agent.py | pre 阶段前移；实际证据改变后重评状态；技能查询传入状态；显式绑定 state 与 plan 使用的观察 |
| render.py | 渲染有依据的 goal/need/affect/readiness/constraints/gaps；带范围与不确定性；不把推断写成硬事实 |
| applicability.py | 从状态枚举重映射升级为当前目标下的证据用途；首版以输出和校验协议为主，模型调用计入预算 |
| skills.py | 按当前目标/约束/适用性查询；技能不可得时记录 NONE 与真实回退 |
| router.py | 旧 15 维特征保留基线；新语义输入单独版本化；严禁把 A norm 转成路由特征 |
| slowstate.py | model/teacher/none 保持区分；NOW 重绑定；annotated-empty 的失败覆盖、重试与版本失效 |
| semantic.py / 数据 reader | 按观测可支持程度审查目标；保留原字段与质量来源；不拼接未来上下文 |
| 运行/评测脚本 | 记录每次模型调用、输入哈希、token、时长、来源暴露、失败与回退 |

不新增独立大检索框架；复用 HistoryResolver / MemoryWriter / OwnerIndex / EvidencePool / StateLog 和原始证据管理。不要为了字段漂亮而重写这些稳定组件。

## 3. 先运行已交付的契约检查

在独立、可重放的 B checkout 中，应用补丁前确认基线与工作区状态，然后检查和应用提供的 patch。以下 PATH_TO_PACKAGE 替换为解压目录；不是实际存在的环境变量。

~~~bash
git apply --check /PATH_TO_PACKAGE/implementation/assessment_contract_guards.patch
git apply /PATH_TO_PACKAGE/implementation/assessment_contract_guards.patch
PYTHONPATH=project/src python /PATH_TO_PACKAGE/implementation/verify_contract_patch.py --repo .
PYTHONPATH=project/src python /PATH_TO_PACKAGE/implementation/test_bridge.py
~~~

验证脚本要求固定原始 commit 对象已在本地，不会自动联网补齐。使用项目既有 Python 依赖环境。Bridge 通过当前补丁的参数签名检查拒绝静默回退到旧 parser。

13 项 patch 验证与 14 项 Bridge 验证应全部通过。已有 41 项可移植测试在本轮原版/补丁版均为 40 通过、同一个极短 mock 时间测试失败；先保留该日志，不能把它解释成新补丁退化。若在真实计时路径也出现错误，再修该具体风险。

## 4. 输入快照与证据权限

### 4.1 Observation

每次 Assessment 必须绑定：task_id、owner_id、query、实际 recent、实际已送达的 evidence units、H 标签映射、cutoff、scope、权限版本、phase。由宿主计算 observation_sha，不让模型生成或修改它。

phase 至少有 pre_retrieval / post_retrieval / post_expansion。pre 首版只用当前和近期内容；旧缓存只有来源已授权、在本次观察可见且绑定有效时才能进入。不要为了使用缓存隐式读取所有历史。

当前 Bridge 只将 recent 哈希绑定，短行 parser 仍仅接受 units/query 的引用。接线时把需要引用的近期话轮显式映射为已授权 source units 与 H refs，或在新契约中定义 recent refs；不能只把 recent 加入提示和哈希，却没有可解析的证据引用。重复进入 recent 和 units 的相同话轮保持单一来源身份，并记录实际 prompt 中的去重方式。

query、recent、证据文本、来源角色、证据集合、权限或 phase 变化，必须产生新身份。对新观察消费旧 envelope 应抛明确错误，而不是降级成“看起来差不多”的缓存命中。

Bridge 当前将 allowed scope 做哈希并绑定，不签发权限；真实权限仍由原宿主验证。主实现应继承完整 RuntimeTask 检查，不把 Bridge 当成完整访问控制服务。

### 4.2 在线与标注侧的隔离

模型可见：截至当前时刻的用户/助理话轮、已授权历史、工具实际回执、感知观察、经验证的旧状态。

不可见：norm.private、gold、required/allowed behaviors、参考答案、未来消息、终局摘要、评价分数、来源划分标签、数据生成 prompt 与预设需求。forced.state 只作明确 oracle 干预，不能出现在部署臂。

现有 runtime 的递归禁用字段包括 target、reference、rating 等字样。不要为通过新 schema 而删除这层保护。新 sidecar 输出和合法运行观察分别制定精确 allowlist；例如内部语义关系用 action_ref / issue_ref 表达指向，评测标签保持另一路。真正用户在当前交互提交的反馈值应通过专门、时间绑定的观察适配器进入，而不能把离线 rating 整字段直接放行。

## 5. 输出：兼容现有 state，逐步补证据和范围

第一阶段继续使用既有短行抽取，以复用 parser、训练 reader 和渲染预算。不要同时改格式、模型和语义目标而失去可归因性。当前格式支持 GOAL/NEED/CLAIM/CONSTRAINT/AFFECT/READINESS/UNKNOWN/FEEDBACK 等。

当前 FAST 字段的证据指向不足，因此 sidecar 应逐步补：

| 对象 | 最少内容 |
|---|---|
| task | 当前目标、完成条件、原文证据 |
| requested_mode | 明确希望怎样回应；未表达时 unknown |
| hypothesis | 需求/情绪/认知评价；支持与反向证据；explicit/report/inferred/unknown |
| claim | subject_ref、issue_ref、attribute、value、来源、report_time 与 event_time、scope、validity |
| operation | add/refine/retain/supersede/retract/local_exception/unresolved；旧 claim 引用、新证据、适用范围 |
| evidence_role | constrain/contextualize/offer_option/background/defer/not_applicable/unresolved；理由与条件 |
| gap | 未知点、会改变的决定、可查询来源、是否需要向用户澄清 |
| feedback | 类型、当前源、回复段或 action_ref、reported/observed 状态、归属未知与否 |

以上是新接口建议，不能直接塞进旧 parser 并声称已经实现。先在独立 sidecar 校验，再映射旧字段。受影响消费者要登记 receipt，明确实际使用了哪些字段。

当前 NEED 类别保留兼容映射，但不能作为八类互斥心理真值。普通/支持/事务是任务域，倾听/建议是互动模式，continuity 是历史需求，系统应否澄清是计划选择。模型可输出少量有依据的候选，不奖励多报所有标签。

## 6. 提示与模型选择

### 6.1 首个真实模型基线

使用仓库已有 G0 Qwen3.5-9B 的冻结配置与现有调用器做 Assessment 提示基线；不要先决定 4B 蒸馏或新 RL。和“同模型直接读相同证据生成”的强基线比较。已有 Gemma E 条件可作为生成能力比较，但不能把它自动当成校准过的 Assessment teacher。

模型参数、tokenizer、adapter、thinking、temperature、max_new_tokens、prompt SHA、输出格式、允许的 pre-call 数必须进入 manifest。失败、截断、重试按物理调用计数。若需要增加上下文或输出预算，建立新配置；不要静默改变封存基线。

### 6.2 提示中必须表达的任务约束

以下为可嵌入原 EXTRACT_SYSTEM / EXTRACT_FORMAT 的语义要求，输出格式仍使用冻结版本定义：

~~~text
Infer the user's current task from the visible request and recent dialogue.
Separate what is observed or reported from your interpretation.
Attribute statements to the correct person and issue; quoted or drafted first-person text is not automatically self-report.
Treat emotions, personal appraisal, requested interaction style, and support needs as different quantities.
Use exact evidence for claims and constraints. A bound quote is necessary but does not make an unsupported interpretation true.
Keep unknown when the evidence does not decide between plausible interpretations.
Do not treat an assistant suggestion as user acceptance, an intention as completion, or a self-reported change as a causal treatment effect.
Do not erase persistent information merely because the current turn omits it.
Distinguish correction, change over time, local exception, and withdrawal of permission.
Only report gaps that could change the next useful action.
Ordinary conversation and practical tasks need not be converted into emotional support.
~~~

这不是经实测证明最优的 prompt。先在已曝光开发例运行，保存失败，随后冻结并在独立家族验证。COMET 候选解释第一版关闭；加入时必须单独开关、保留 hypothesis 身份并报告成本。

## 7. 调用流程与预算

### 7.1 保持旧 L0/L1/L2 不变，新增实验身份

旧臂仍能按旧输入逐字节重放。新增两个清楚的候选配置：

- **A2：** pre Assessment 一次 → PM 有界获取 → post Assessment+plan 一次 → final。最多两次 pre-call、一次 final。post 之后若仍需要新证据，不允许没有新状态就强用旧 state；预算不足时保留未知、选择可行的已知动作或必要澄清。
- **A3：** pre 一次 → 获取 → post 一次 → 若符合触发条件且预算允许，EXPAND 一次 → post_expansion state+plan 一次 → final。最多三次 pre-call、一次 final；需要新契约预算版本，不能放宽原 BUDGET_CAPS 后冒充旧方法。

也可在 pre 指定缺口后，PM 在 post 前完成两次有界取证；所有送达证据一起进入 post。不能因名字叫“查缓存”而不计真实检索/模型成本。

A2/A3 是待实验的部署候选，不是已确认最优配置。最初只需用同一模型实现；独立小模型等到收益与开销清楚后再选择。

上述三次/四次上限以固定/宿主路由或路由合入 pre、无额外模型语义检查且无重试为前提。原 Agent 的 prompt-router control call、独立语义检查器和重试都算真实物理调用；启用时必须在同一总预算内分配或建立新的预算配置，不能另加却继续宣称 A2/A3 的总调用数未变。

### 7.2 EXPAND 后必须执行的依赖

新 unit 集合 → 新 refs / observation_sha → 新 state 解释/增量更新 → 新 applicability → plan 校验 → final。

禁止只运行 behavior.parse_plan(review)。即使复用同一次模型输出，也要解析并验证状态变化。新增状态必须引用新快照中的真实标签；没有新证据时不要制造一次伪修订。

### 7.3 写后

consolidate 继续异步/显式调度：已存储输入 → 因果窗口 → 模型抽取 → NOW 重绑定 → 严格状态操作 → 持久化。记录 scheduled/succeeded/failed/empty/invalidated，而不是空结果永久压制重试。

旧 turn 约束不可自动成为 persistent。topic/session 作用域需事件与会话身份，不能只凭模型任意字符串；无法确定时保留 unknown，不自动合并两个真实事件。

## 8. 语义校验与失败策略

宿主负责确定性事实：来源身份、权限、前缀、原文哈希、引用存在、角色、结构、预算、快照一致性。模型或独立审查负责语义：引文蕴含、主体归属、否定/条件、事件同一性、需求过推、范围和状态操作。

语义检查不必每次完整再调用一个大模型。先对高影响或存在冲突的更新做重点检查，其余保留 evidence-grade；实际触发和调用次数记录。若采用 NLI，必须在我们自己的主体/时间/范围/否定难例上校准；旧 NLI 失败意味着该配置不够，不意味着所有语义验证都无价值。

失败行为：

- 无法绑定硬约束：不进入硬约束；保留错误收据。
- 状态解析截断：不使用残缺高影响操作，按原始可见证据回退，记录 fallback。
- 语义冲突无定论：unresolved；不强行覆盖旧事实。
- 信息缺口不影响当前任务：不额外追问。
- 有效历史不可用或被撤回：不从旧 notes 绕过权限；后续回答仍可依据当前用户新表述。
- 相互矛盾的音视频与文本：保留来源与不确定性；显式用户任务不被感知推断自动覆写。

## 9. 数据准备

### 9.1 现有资产先审后用

627 teacher 例 /242 fit 源家族 /4,189 接受命题是弱监督起点。2,394 派生行必须继承 source-family，不独立随机分组。继承已修正的 5 排除+17复位记录。

teacher 的 norm_hint 包含 necessary_facts、meaningful_unknowns、allowed_behavior_sets。正常 runtime 没有这些字段；但教师目标可能受到特权信息影响。为每条目标补 observation_sufficient 判定和理由：只保留当前可见前缀能够支持的内容；有用但不可唯一确定的目标降为候选/unknown；明显未来泄漏重新标注。不要简单把所有教师标签删除，也不要以引用存在为由全部通过。

数据视图分开：request-time 理解当前目标；write-time 无未来问题维护状态；applicability 依据当前目标和历史；feedback 只在实际反馈发生后更新；plan/response 仍是下游任务。

### 9.2 外部映射

| 来源 | 允许用途 | 必要处理 |
|---|---|---|
| ESCA | 当前仅是写入时状态候选弱监督，尚未进入训练 | ESConv 同族；request-time 使用前须重做 prefix-only、建立新数据版本并复核用途/家族切分；unknown；去全局 trust 默认值 |
| ESCoT train | emotion/stimulus/appraisal | 目标策略/回复隔离；保留官方 val/test；追溯 ESConv 种子池谱系，官方分区不等于跨数据集独立 |
| ENPMR | need—memory 功能关系、适用性诊断 | 场景/生成 prompt/gold memory 留标注侧；补 none/多可接受/当前不可行 |
| PersonaMem-v2 | 隐含偏好、归属、普通任务、忘记请求 | 按人物重分组；updated=True 不等于一般偏好变化；人物 ID78 的边界重合单独处理 |
| EvoEmo / LongMemEval | 时间、冲突、更新、弃答 | 连通根会话；全资料/未来话题/答案禁入；oracle 与完整检索分开 |
| FADO / ESConv | 已发生的评分和自然语言反馈 | 指向回复段/行动；同族去重；高分不等于需求真值 |
| MemCalib / MemAdapter | 逐证据影响与合理个性化 | 保留条件、过/不足使用两方向；反事实不写回成真实经历 |

本轮外部审计/CPU 探针的曝光见 exposure ledger 和 source registry。已用于设计的案例与 gold 不再作为未见盲测。不要重新运行银标分类就宣称新 Assessment 在真实用户需求上有效。

### 9.3 训练配方

保留强提示基线。训练先按任务与 source-family 归一，监测语义/回复 token 比重；避免大量短 schema 成为容易优化的主任务。既有 R2-Core 尚未训练，可在目标修订完成后承接，不另造一套庞大流水线。

选择模型大小依据：语义质量、下游帮助、当前延迟和显存实测。小模型、LoRA、蒸馏是可比较选择；不能仅凭 PersonaMem-v2 某模型的论文成绩预定我们的最优架构。

## 10. 最小有信息量的实验顺序

1. **工程回归：** 13+14 检查，补消费者接线测试：不同 NEED 必须能进入渲染/检索参数；EXPAND 新证据必须改变 snapshot；测试只断言契约，不编造语义模型预测。
2. **开发级真实推断：** 从既有允许的 fit 家族取覆盖主体、条件、时间、纠正、反馈和普通事务的前缀，跑相同 G0 的直接/结构化状态；双人审关键分歧。数量按现有覆盖选择，不先制造新的几百题门槛。
3. **完成现有归因：** 24 位置/120 槽既有 A 评审。修状态是否改善行为？只修计划或换 Generator 的收益多大？报告单一/多重错误和未知。
4. **跑已有慢状态计划：** 30 家族/60 检查点，59 写调用+120 final 的真实回放；记录覆盖、时序、过期与收益，不用 mock 结果替代。
5. **同证据、同预算对照：** 当前 NAC；强直接模型；严格结构化 Assessment；+修订；+适用性。先在固定 evidence 下定位读与判断问题，再单独开放检索前 Assessment，区分取证收益与读证据收益。
6. **训练后独立验证：** source-family 隔离；版本和阈值先冻结；必要时与不同容量 Generator 交叉验证，避免只对某个生成器的提示偏好有效。

最少评价维度：证据/主体正确性、范围/时间、需求 precision 与 recall、更新操作、反馈归属、unknown 的 coverage–risk、额外澄清、违反限制、需要改变/应保持行为、支持/事务完成质量、token/调用/首 token/总延迟。

研究单位是独立家族，家族内多轮/多变体保持配对；聚类 bootstrap 或家族级配对统计。独立审查员看合法输入和中立标准，不让被测 Assessment 的推断成为评判事实。不要只报告单一 judge 总分。

## 11. 决策标准与停止条件

工程确定性契约要求零违规；语义质量和帮助收益没有预设一个未经论证的“90% 就可靠”。在正式评测前规定严重错误类型、允许的误差界和最小有用提升，依据开发审查与任务成本决定。

如果结构化状态改善但行为不改善，先检查消费与 Generator；如果理想状态干预也没有收益，重新检查任务与标注；如果强直接模型已同样可靠，不能只凭更多模块声称贡献；如果加入 pre 提升很小且延迟明显增加，采用只在关键缺口时升级的版本。不要不断扩大数据和模型来回避这些可能结果。

只有在状态与行为两层出现可重复的改善后，再做压缩/蒸馏或在线 RL。未来奖励独立于 Assessment 自评分；真实反馈记录对象与时间，不能把“用户报告好些”直接宣称为系统造成疗效。

## 12. Codex 应输出的下一批可审阅结果

- 新配置和代码差异；旧版本重放路径；完整输入/输出身份。
- 真实模型的少量代表性状态、证据、修订日志与失败例。
- 字段消费追踪：谁使用了 NEED/范围/约束/缺口，如何改变查询或计划。
- 24 个既有归因位置的完整独立结果，未完成部分明确标记。
- 慢状态实际回放结果和调用成本；无 GPU 可用时明确 NOT_RUN，不能填 mock 性能。
- 标签修复与家族拆分 manifest；外部数据的来源、版本、用途、曝光情况。
- “改了什么、为什么、模型真实做到了什么、还没做到什么”的简明结论。

本任务的完成判据是得到一个经过真实语义和行为验证的 Assessment，而不是完成一个更大的 JSON schema。当前交付为这个目标提供了固定基线、可运行修复、具体接口与可执行实验顺序。