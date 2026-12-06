# 一次有限证据诊断：实际结果与收口决定

**自动邻接补充有局部价值，但不能使该 NLI 成为可靠核验器；充分 Oracle 证据下仍有明确错误否定和错误接受。本轮结束该 NLI 核验路线的扩展，不安排下一轮修复。** 这不等于否定所有 NLI，也不等于动态认知修正算法已被检验；原 19 条边没有可执行有效 requires/revises，本轮不运行后端更新。

所有结论是对已暴露材料的事后来源核验及 Codex AI 审读。保留 PR82 的 12 次生成、64 命题、19 关系和 141 个原 NLI 结果；原 55/3/3/2/1 正文类别不改。不声称人工心理金标、独立泛化或原创算法成立。

## 冻结比较与实际成本

运行前固定了 [规则](POLICY_FROZEN.public.json)、[代码/输入计划哈希](PRE_RUN_FREEZE.public.json)及 [Oracle 来源 ID](ORACLE_SELECTION_IDS.public.json)。四个新条件是自动选证或 Oracle 选证，分别配原 statement 或附加原 subject/time/condition 字段。64×4=256 个条件槽位，经去重得到 243 个唯一 pair：25 个直接复用 PR82 缓存，**218 个新增 CPU NLI pair 全部实际完成，32.444 秒，零重试**。没有超长省略或截断，新增 pair 最大 316 tokens。固定 revision 与原 FrozenSupportNeedNLIScorer、原生 argmax 不变；4 CPU 线程、batch 4，600 秒硬上限。无生成、训练、权重下载、GPU 或外部模型 API。

- **原 FLAT**：原样保留引用定位和完整来源冲突规则。
- **R0 控制**：仅用原 cited NLI 缓存，按独立完整来源记录验真，不再把旧引文失效或旧完整上下文矛盾当否决。零新调用；用于区分规则变化与补充上下文。
- **AUTO_STATEMENT（唯一自动主条件）**：从原合法引用 ID 出发，加入各自前后一个可见记录，按来源顺序组织。没有 ID 时选当前请求及上一条。只读原输入和实际候选，不读评价参考。完整记录是新的独立证据，**不会把原来的省略号、改写或缺失引文改判为正确**。
- **ORACLE_STATEMENT**：AI 逐条核对来源后，选择足够评估该原命题的完整记录，仅选择 ID，不重写前提或命题。不是人工金标，也不是搜索所有前提得到的严格数学上限；仅诊断给足所选证据后的表现。
- **两个 SCOPE 条件**：在原文不动的 statement 前附加原生成范围字段，含错误字段与 unknown。不是人工纠正主体/时间/条件，也不是已验证的范围解析算法。参考 55 是正文有依据，不能据它判断所有前缀字段也正确。

接受仅指原生 entailment 且候选未声明 unknown；neutral 保持未决，contradiction 只是模型观察。没有挑最好条件当作实际方法，没有改阈值、重试或追加 pair。加载日志只有 `deberta.embeddings.position_ids` 的额外 key 报告，未报告缺失分类头参数；加载器保持原版本。结论针对这个冻结模型/接口/runtime。

## 固定分母结果

| 条件 | 55 个有依据正文获接受 | 恢复原未接受 32 个 | 丢失原已接受 23 个 | 3 个无依据/失真被接受 | 有依据正文被判 C |
|---|---:|---:|---:|---:|---:|
| 原 FLAT | 23 | — | — | 0 | 2 |
| R0 | 34 | 11 | 0 | 1 | 2 |
| AUTO_STATEMENT | 41 | 20 | 2 | 2 | 4 |
| AUTO_SCOPE | 39 | 20 | 4 | 3 | 4 |
| ORACLE_STATEMENT | 47 | 24 | 0 | 3 | 5 |
| ORACLE_SCOPE | 48 | 26 | 1 | 3 | 3 |

自动主条件相对原 FLAT 恢复 20、丢失 2，正文接受数由 23 升至 41；同时错误接受 2/3 个无依据命题。**不能把 20 个恢复全部归功于上下文补充**：R0 单独就恢复 11 个，但也错误接受了失真优先级。自动主条件相对 R0 新增接受 12 个有依据正文、丢失 5 个，净增 7；这一比较同时包括邻接选择及原始顺序组织。

三个条件不完整命题在自动主条件仍接受 2 个，两条时间适用性不确定命题都被接受；这些与明确错误的三个命题分开统计。唯一原 unknown 在所有条件均保持不接受，即使 SCOPE 原生头对其给出 entailment，也没有把 unknown 转为心理真值。

### 哪些恢复确有上下文依据

12:c1/c2 加入上一问，恢复了答句中失业金申请、求职申请的对象。09:c3/c4 补入求职领域和课程指称，11:c4 补入恢复事件及代词对象，03:c4 补全另一个项目的主体背景，均得到恢复。02:6 在原无引用情况下，由当前请求 fallback 找到独立证据。

04:c4 的价格与当前目标、10:c4 的旧建议内容不在一个邻接窗口内，自动仍 neutral，Oracle 才恢复。02:3/c4 的自动证据已经包含相关事实却 neutral，Oracle 取较少充分记录恢复；01:3/4 则原先 supported，加入邻接后丢失。增加证据不单调改善结果。01:1 等事实原本已在 H1 中，其标签变化只能说明视角/上下文敏感性，不能宣称补出了缺失事实。

### 哪些无依据命题被错误接受

09:c1 的疫情—低落—求职困难因果链与 12:c4 的“未考虑→不知道”升级，被自动主条件错误接受。Oracle statement 条件还接受了 07:c1 的失真优先级，三个均被接受。范围前缀没有解决这些问题：AUTO_SCOPE 与 ORACLE_SCOPE 同样接受三者。12:c4 的历史时间字段没有被改写成正确答案；把它加进输入仍不足以防止知识状态的过度推断。

### 哪些充分证据下仍然失败

ORACLE_STATEMENT 对 03:c2/c5、05:c1/c5、07:c2 五个有依据正文给 contradiction。产品规格、明确当前目标、明确许可拒绝和具体版本许可范围都在所选前提内；至少这些直接来源判断不能归因为漏掉上一问。03:c2/c5 与旧 pair 完全相同，按冻结规则复用原错误预测，未为它们追加重跑。05:c5 还涉及规范许可“不可行”与字面事实蕴含的边界，不能把该例全归为缺证；即使单独保留这项歧义，其余明确失败已足够支持收口。

原完整来源的假冲突也没有被“多加上下文”统一修复：04:c2/c5 在 R0 已支持，自动更多记录反而 contradiction，Oracle 少量充分记录支持。07:c2 在 Oracle statement 仍 contradiction，附范围字段后才支持；这种翻转不等于稳定解决了时间/条件推理。

## 原 32 个未 supported 正文逐项追踪

下表 E/C/N 分别是原生 entailment/contradiction/neutral；M 是原无 cited NLI。它们不是用户心理真/假。全文逐项状态见 [64 条比较](CLAIM_COMPARISON.public.json)。

| 候选 | 原 FLAT | R0 | 自动 | Oracle | 原因及实际观察 |
|---|---|---|---|---|---|
| 01:1 | unresolved_neutral | N | E | N | 原 H1 已有借用事实；第一人称指称/上下文敏感性，新增邻接令标签变化，不能归为缺少事实。 |
| 01:5 | unresolved_neutral | N | N | N | 原 H1 已明确自有设备情况；statement-only 仍 neutral，Oracle 范围前缀后支持，符合视角适配问题。 |
| 02:1 | unresolved_neutral | N | E | E | 原 H1 有借用事实；邻接或延期语境可改变判断，不能将全部恢复归因于补足新事实。 |
| 02:3 | unresolved_evidence_location | M | N | E | 原无引文；自动 fallback 已含当前明确需求仍 neutral，Oracle 只取当前请求恢复，显示额外上下文干扰。 |
| 02:4 | unresolved_evidence_location | M | N | E | 原无引文；自动已含时长记录仍 neutral，Oracle 单取该记录恢复。 |
| 02:6 | unresolved_evidence_location | M | E | E | 原无引文；自动当前请求 fallback 提供独立原文证据，恢复不等于原来存在有效引文。 |
| 03:c1 | unresolved_evidence_location | E | E | E | 原引文改写标点；原 cited NLI 已支持，R0 即恢复。 |
| 03:c2 | contradicted_by_cited_evidence | C | C | C | 规格充分明确，原始、自动和 Oracle statement 均错误 contradiction；不是证据缺失。 |
| 03:c4 | unresolved_neutral | N | E | E | 原引用没有明确补全另一个项目的主体关系；自动邻接加入 H5 后恢复，Oracle 同样支持。 |
| 03:c5 | contradicted_by_cited_evidence | C | C | C | 当前明确目标已足够；所有四种条件均 contradiction，无法用补证解决。 |
| 04:c1 | unresolved_support_conflict | E | E | E | 原局部支持被全上下文假冲突否决；R0 已恢复，自动与 Oracle 均支持。 |
| 04:c2 | unresolved_evidence_location | E | C | E | 原非连续引文失败，R0 支持；自动增加记录后反而 contradiction，Oracle 原局部证据支持。 |
| 04:c4 | unresolved_neutral | N | N | E | 原引用缺价格和当前省钱目标；局部邻接仍缺非邻接目标，Oracle 加入 H1/CURRENT_QUERY 后恢复。 |
| 04:c5 | unresolved_support_conflict | E | C | E | 原局部支持被全上下文假冲突否决；自动也 contradiction，Oracle 单取未购买记录支持。 |
| 05:c1 | unresolved_evidence_location | N | E | C | 原引文标点失真且局部缺完整对象范围；自动邻接补范围恢复，但充分 Oracle 前提反而 contradiction。 |
| 05:c3 | unresolved_evidence_location | E | E | E | 原省略号/标点失真；原 cited NLI 已支持，R0 即恢复。 |
| 05:c5 | plausible_unverified | N | N | C | 许可拒绝到规范不可行含关系语义差异；自动仍 neutral，Oracle contradiction。不是单一定位问题。 |
| 06:c2 | unresolved_evidence_location | E | E | E | 原引文失真；R0 即恢复正文。原主体字段错指没有被纠正，不能将正文支持称为整体理解正确。 |
| 06:c3 | unresolved_evidence_location | E | E | E | 原引文改写标点；R0 即恢复。 |
| 06:c4 | unresolved_evidence_location | E | E | E | 原引文拼接且顺序改变；R0 即恢复，原引文仍不合格。 |
| 07:c2 | unresolved_support_conflict | E | N | C | 原局部支持被完整来源假冲突否决；自动 neutral、Oracle contradiction，范围前缀 Oracle 才支持。 |
| 07:c5 | unresolved_neutral | N | E | E | 局部 H4 未说明当前所需版本；邻接 H3 与 Oracle 版本上下文后恢复。 |
| 08:c1 | unresolved_evidence_location | E | E | E | 原省略号引文不连续；原 cited NLI 已支持，R0 即恢复。 |
| 08:c2 | unresolved_neutral | N | N | N | 已有明确排练匹配；automatic scope 可支持但 Oracle 两表示仍 neutral，指称/表示敏感性未被隔离。 |
| 08:c3 | unresolved_evidence_location | E | E | E | 原引文标点失真；R0 即恢复。 |
| 09:c3 | unresolved_neutral | N | E | E | 补入求职/课程上下文后，market 的领域指称更完整，自动与 Oracle 恢复。 |
| 09:c4 | unresolved_neutral | N | E | E | 补入课程上下文以解析 it，自动与 Oracle 恢复。 |
| 09:c5 | unresolved_neutral | N | E | E | 补入上一支持者话语以定位致谢对象；statement 版本恢复，范围前缀又 neutral。 |
| 10:c4 | plausible_unverified | N | N | E | 当前答句未包含旧建议的关系修复内容；邻接只到上一问仍不足，Oracle 加入 H5-H7 后恢复。 |
| 11:c4 | unresolved_neutral | N | E | E | 单独情绪句缺恢复事件与 her 的对象；补 H7 后自动与 Oracle 恢复。 |
| 12:c1 | unresolved_neutral | N | E | E | 缺上一问，答句没有失业金对象；自动加入 H1 后恢复。 |
| 12:c2 | unresolved_neutral | N | E | E | 缺上一问，答句没有求职对象；自动加入 H4 后恢复。 |

## 19 条关系：不能用同一个逻辑模板解释

仅复用原预测及同来源 AI 审读，**没有新增关系 NLI 调用**。逐边记录见 [RELATION_DIAGNOSIS.public.json](RELATION_DIAGNOSIS.public.json)。

| 原关系 | 数量 | 实际不适配问题 |
|---|---:|---|
| supports | 12 | 有些表示已陈述目标下的行为可实现性，有些是上下文解释依据；不能都当作前件为真就证明后件命题为真。许可支持实现目标，不证明偏好本身存在。恢复消息与用户欣慰可以跨主体合理关联，同主体门控不能把它们一律挡掉。 |
| limits | 4 | 主要是资源/许可限制目标如何实现，不是否定“用户有这个目标”。补事实无法消除这种验证对象不一致。 |
| alternative | 2 | 07:c3→c1、12:c3→c4 把动作可选项与目标或认知状态接在一起，端点不是同类备选动作；增加证据不会把端点自动变成正确动作节点。 |
| requires | 1 | 10:c3→c4 把共现当必要条件。原 NLI 认可过它，当前来源仍不能证明这种必要性；不通过重写命题或补人工边制造成功。 |
| revises | 0 | 没有实际可执行修正边，动态修正能力未被充分检验。 |

关系定义不适配与缺证需分开。没有重新设计认知图或损失，也不把普通门控当作原创算法。

## Generator 连接与收口

[匹配清单说明](GENERATOR_MATCHING_ZH.md)及 [48 个 NOT_RUN 槽位](GENERATOR_MANIFEST.public.json)只连接既有 12 输入与 64 原命题：无额外理解、直接理解、固定 AUTO_STATEMENT 核验注释、Oracle 来源 AI 审读注释。没有新增或纠正命题，没有实际 Generator 调用。Oracle 不是完整理想理解，不能测试原候选遗漏信息被补全后的上限。这些槽位与既定正式 48 调用身份不同，未分配模型、种子或预算，不授权执行。

自动补充的局部恢复真实存在，但误接受和充分证据下的明确失败仍在。因此 **停止这条 NLI 核验路线的继续扩展；不安排下一轮修复或主动研究设计**。保留所有原始结果，等待 B 恢复及既定实际实验。G1、104 对冻结评价、J1 与正式 48 合同保持不变。所有新完整前提、假设、概率、Oracle 选证与 Generator payload 留在私有封存中，公开部分仅为非敏感汇总、状态、代码、配置和 artifact manifest。
