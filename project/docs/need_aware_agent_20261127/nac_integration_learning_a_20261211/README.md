# NAC Integration & Learning：A 的实际交付（2026-12-11）

**唯一规范混训视图为 3,248 个目标、1,136 个来源家族；另交付完整合法前缀与原生偏好辅助对象。A 的 CPU 准备已交付，B 独立语义验收与共同接口冻结仍未完成。** 没有模型训练、生成、GPU 调用或新的人评结果。家族是保守的来源关联单位，包含合成人设、文本操作和重复测量，不是 1,136 名独立真人。

研究主线保持 Evidence-Grounded User Assessment and Adaptive Help Planning，机制保持 Evidence-Conditioned State Revision and Plan Adaptation。[PR120 固定研究方案](https://github.com/chensiyu7812/Metacom5_3/tree/9b13bd8a53f870823c46e5fac15cd386f370c9b8)、[PR125 A 基线](https://github.com/chensiyu7812/Metacom5_3/tree/38a552dbb176ba5602281a93702e436060ce5de4)、[PR121 B 基线](https://github.com/chensiyu7812/Metacom5_3/tree/201cbfccd61cf7a2ed56ccbbfa28d842ad81f89d)均核对过实际 HEAD；本 PR 叠在 PR125，不合并 main，不修改 B 实现。

## 实物与边界

[公开 manifest](ARTIFACT_MANIFEST_PUBLIC.json)记录私有文件路径、SHA256、大小、行数与 audience。私有根为 `/opt/tokkio-data0/naa/20261211/nac_integration_learning_a`，当前指针是 `CURRENT_DELIVERY_V2.json`。

| 包 | 实际对象 | 用途及状态 |
|---|---:|---|
| `for_b_mixed_final_v2` | 3,248 目标 / 1,136 家族 | 唯一规范混训候选；逐行 field mask、替换与派生账；`B_training` |
| `for_b_native_supply_r1` | TT 6,454、PRISM 19,164 个合法 fit 前缀 | TT 公开多轮输入不含 Reason/Reaction；全部前缀保持来源分区；没有自动补写状态 gold |
| 同包原生偏好对象 | 19,164 集、48,379 个真人原生评分、19,006 个唯一选中分支 | 41,181 个不同分值候选对是可导出偏好关系，非独立用户；158 个分支问题不强选。需要 B 的仅偏好损失消费者，未加进正回复 NLL |
| `history_recovery_r1` / `native_audit_final_v2` | IF-RLVR128、Gpref445 已进入主包；PM96 单列 | PM 为合成人设 MCQ；96 个旧模板的末尾 system 被当前模板拒绝，另存移至开头的兼容候选；全文 24,449–34,154 tokens，全部超过 12,000，未截断或入主包 |
| `for_b_acceptance_r2` | 64 个真实辅助目标、8 个原生接口探针 | 请 B 独立审查并接受/拒绝各任务；A 没有代签 B 回执 |
| `dev_interface_r3` | X1：8 家族；X2：8 自然 +16 受控案例、8 边 | input-only / gold-state-only / A-only gold 分离；现有20家族人评材料保留，12个 fit 曝光家族退出 X1/X2 运行 |

主 fit SHA256：`d717a2470a2fa3d9164f9c898f46c787aa2bf25331f8970094ba149271dbd7db`。旧 r1–r4 为过程候选，不再是规范训练入口；旧文件没有覆盖。新增原文、Gold、逐例判断、私人想法和预测均未公开。

## 来源供给与实际资格修复

[完整机器可读供给表](SOURCE_SUPPLY.json)将原始记录、根身份、合法前缀、保护分区、能力候选、实际训练目标、未知和未使用原因分开。未做全库语义逐例裁决的来源，其 reject 数明确为 null，不能把 unreviewed 算成拒绝或通过。新审查均为 A 的 AI silver，独立真人为 0。

| 来源 | 本轮实测 / 修复 | 进入主混训目标 |
|---|---|---:|
| ThoughtTrace | 2,155 根 /1,058 用户；1,629 fit 根 /801 用户；6,454 个 fit 前缀全量导出，含4,825多轮；另审8个真实多轮前缀 | 419 |
| PRISM | 8,011 根 /1,396 用户；5,751 fit 根 /1,000 用户；全部19,164 fit前缀及原生评分导出，另审4个多轮前缀 | 284，其中13原生评分任务，不能称13条自然回复 |
| ESConv | 1,300 原记录；既有835 native train根、629已分配fit根；实查12,849 seeker前缀与原生策略/反馈字段 | 1,475 |
| ESCA | 1,300衍生根、15,067 seeker标注；标注代码窗口包含后续 seeker 和其后的 supporter，不能直接释放回顾性标注。6个合法fit前缀重审产生27目标 | 27，与ESConv共享来源家族 |
| ESCoT | 1,195 train根认知候选；val/test保护，未查到明确数据授权；前缀支持性仍须审查 | 0 |
| WildFeedback | 20,281偏好对、12,368原对话；角色/文本规范化和上下文连接使已关联项17,154→17,189，未解3,092；125项原身份集合扩充、53项触及旧曝光；最终新增排除1条旧训练行。另审4个失败回复前缀，保留状态及3个反馈归属目标 | 38 |
| PersonaMem-v2 | 18,549 native train、800合成人设；恢复已批准96个原fit MCQ，含17忘记、8第三方。许可、fit身份已有依据；阻塞改为真实模板/上下文限制 | 0；96个合法辅助候选另存 |
| MSC | 9,001 train session记录、4,000根、7,936人设签名、3,937保守连通组件、105,549话轮前缀；缺数据条款及历史曝光闭包 | 0 |
| Personal Facts | 对2,223条train尝试联合上下文、规范化与2–4连续话轮匹配；1唯一根、2,222未定。注释许可不能代替MSC原文许可 | 0 |
| MemCalib | 519既有原子保留；432 fit /27查询家族、87 B validation；原生 A/B/C 保持，不能认证自然帮助结果 | 432 |
| ENPMR-Bench | 仅用已有元数据：2,692对话、11,846记忆、50人设；授权与目标as-of未解决，未打开 benchmark 内容 | 0 |
| FADO / MemAdapter | 复用已取得ESConv反馈、方法和桥接代码；不虚增独立语料 | 0新增来源 |
| EvoEmo / ES-MemEval | 恢复固定v1.0.0身份与旧曝光线索：18用户、401会话、1,427QA、125摘要、34生成任务；与论文1,209QA区分。只读旧metadata，不重新打开评价gold；尚无当前NAC独立fit释放 | 0 |
| IF-RLVR / Gpref | 恢复128个原生确定性文本操作、445个原标准SFT目标；65项旧文件哈希核验。Gpref399条结尾风险标记、未独立核实事实等旧缺陷继续披露 | 128 /445 |

MSC、Personal Facts 的匹配仍不能支持强行归属。ESCA 的回顾标注改为仅当前前缀重审；情绪、策略、信任均未自动成为唯一需求。PRISM 的评分是候选偏好；WildFeedback 原反馈、作者偏好抽取和后写 chosen/rejected 分开。TT 私人想法没有出现在部署输入或新目标中。上述 candidate 数不等于已审核合格数。

## 能力、字段与训练预算

[逐能力实际计数、token、来源比例、字段覆盖](CAPABILITY_SUPPLY.json)：一次遍历输入 **3,006,068 tokens**，有效目标 **297,335 tokens**（含原生 turn-end），最长5,077，主包超限0。能力交叠，因此表中行、家族及token不能相加。

| 能力 | 目标行 | 来源家族 | 目标tokens /1 epoch |
|---|---:|---:|---:|
| T1 用户语义、情绪、目标、需求、约束 | 1,101 |449 |114,153 |
| T2 主体、事件、时间与命题关系 |122 |75 |7,973 |
| T3 修订、例外、撤回与保持 |37 |37 |3,051 |
| T4 记忆适用性 |432 |27 |8,640 |
| T5 计划依赖、前提、条件、可接受性 |1,159 |244 |109,138 |
| T6 反馈与对象归属 |200 |98 |16,108 |
| T7 技能、回复与执行相关任务 |764 |662 |113,050 |
| T8 普通任务保护 |129 |129 |23,068 |

T7包括13个评分目标，其余是742 response、5 skill、4 conditioned；评分目标不属于自然执行监督。T8新增128条仅覆盖3个操作家族。T1状态候选归属验证不同于自由抽取；需求假设稀少，不能声称全面的情绪/需求能力覆盖。Gpref是旧标准SFT目标，未升级为自然帮助金标。

全部3,248目标有显式字段记录。9818 annotated、83 explicit_negative、207 insufficient_evidence、491 unlabeled、224 not_applicable；pending_review为0。新任务从请求和target物理删除未标注/不适用/待定字段，证据不足保留unknown且binary mask=0。旧完整原生任务保留原监督范围，不给不存在的心理字段补标签。宿主ID不再成为无法由输入识别的目标；引用对象带ID及文本。

[目标与谱系审计](TRAINING_SUMMARY.json)：旧v0.2的813目标精确按任务替换为979重编译对象，新增审查/原生目标199；老R2只沿用A既有747项allowlist，其余2721项没有自动晋级。17个明确审查替换保留，旧目标及未经批准的派生失效；10个跨家族相同目标隔离事件。ledger中的retain是过程事件而非最终训练数，最终只有3,248行。受控组未单独标注依赖，56个由可接受性直接派生的依赖目标已撤出新版主包；311个旧独立标注依赖仍保留。前提满足与可接受性各自保留。六条旧计划边保持sidecar身份，进入回复排序为0；旧3对已合格回复对仍保留。

[能力采样提案](SAMPLING_PROPOSAL.json)提供T1–T8各1/8、能力内先家族后任务的明确权重文件；这是供B决定的候选。**现有B `G-task`仍用semantic/memory/reply等大类，并未实现这一配置。** [B原生plan-only实测](B_NATIVE_PLAN.json)为2epoch、459步、594,670目标tokens，7,200s是旧吞吐外推提案，不是实测训练耗时或授权；没有启动它。

## 真实消费与未完成的共同接口

[ROLE_TASK_CONTRACT](ROLE_TASK_CONTRACT.json)是A对固定B HEAD实际prompt、schema、parser、consumer的版本化快照，包含原生Assessment完整提示文本与代码哈希；**不是B发布/共同签署的冻结合同**。

[实际消费回执](NATIVE_CONSUMPTION.json)：66个真实fit来源、60家族，调用B的 `messages → strict parse → Envelope.require → render_a2`，66解析通过、丢弃0；5个目标字段因长度/单GOAL限制无法表示。这里是既有AI目标的接口探针，无模型输出；sparse native整条SFT准入为0，presence不等于语义正确。近期assistant身份标签仍有来源敏感性，需B接受。

T3还存在A九类/B八类关系定义差异：addition不能无条件映射为same_or_refine。B有revision.revise宿主执行器，但固定HEAD没有独立关系模型prompt或agent回合调用；合同保留这一缺口及逐标签候选映射，不伪造已对齐。T5在固定B代码中只有offline CPU dependency模块；尚无在线计划执行接口验收。原生NLL可读JSON不等于Assessment短行任务对齐。B还须确认稀疏字段损失、T5消费者、PRISM只偏好损失和能力预算。64目标+8探针及这些具体检查已交私有B handoff，见[当前状态](HANDOFF_STATUS.json)。B独立语义回执尚未收到，A不会代签。

## 捷径、评价与保留结果

先固定8个具体候选及身份，再为4个旧fit来源家族的28个受控情境标注：56个计划判断、48条计划边。包含关键改变、放宽后Keep、无关编辑、未知、同族不同实施和特定反馈失效；9个例子前提满足但计划仍不可接受。反馈情境是受控改写，不能称真实用户新反馈；真实反馈另来自来源前缀和PRISM。

[实际leave-family-out诊断](SHORTCUTS.json)：plan-only AUC **0.5069**、context-only **0.6667**、joint **0.6586**、position-only **0.5694**。48个已知标签36正/12负，另8unknown被binary mask；所有模型accuracy都为0.75，等于多数类基线。关键/反馈/实施三组每组4个Change，**Change两端同时正确均0/4**；context及joint分数方向有变化，但未过判定阈值，不能说机制已学会或完全不看状态。8个固定计划均跨情境含正负。无关编辑分数变化、同计划两端正确、关键证据扰动逐组报告；特征不含关系标签、解释、case ID或干预名。只有4个已fit家族，不是独立确认结果，也没有把自然语料AUC强制压到0.5。

[完整DEV复现入口](../../../scripts/need_aware/adaptive_v1/a/replay_v02_dev.py)重跑原CPU模型、按原8自然案例过滤、8边配对、原后处理与X1关系评价，和PR125全部已报指标一致，见[实际回执](DEV_REPRODUCTION.json)。开发位置已曝光，不是最终测试。

[评价合同](EVALUATION_CONTRACT.json)与[标签评分入口](../../../scripts/need_aware/adaptive_v1/a/score_learning_dev.py)区分自然/受控、gold/predicted state；predicted arm必须绑定实际assessment输出哈希。缺失预测保留分母，unknown不当negative。自由文本状态的证据支持及端到端帮助、事实、约束、计划执行、风险继续由既定审查协议评价，不能用关键词/选项正确率替代。20家族的人评范围不扩大；12个fit曝光家族只留原审查用途。

[验证](VALIDATION.json)：33项相关测试通过，19份历史seal逐字验证。matplotlib改为CLI解析后的可选导入，无该包仍可 `--help`；用原环境重绘与旧PNG SHA256完全相同。GEVAL/ATTR、v0.1、pilot3、v0.2、E1封存没有改写。E1主终点仍为 **+6.7 pp，95% CI [−10.0,+23.3]**，只作旧开发位置诊断。

剩余优先缺口是B独立接口验收、真实模型预测与既定真人审查；以及更充分的自然时序修订、需求不确定性、计划实施/执行监督。MSC/PF/ESCoT/EvoEmo保留具体准入阻塞；96个PM保留具体长度阻塞。所有这些都没有阻止已合法资产的交付，也没有被包装为已解决。复现与依赖见[REPRODUCE](REPRODUCE.md)。
