# B9-D1 真实运行结果与逐模块能力判断（2026-12-11）

读者：研究者、Codex A。

> D1 是开发能力诊断，不是正式泛化实验，也不证明长期运行效果。
>
> B 计分只覆盖 B 的 held-out 行，使用 v0.2 编译期望，只计决策字段，被 mask 的字段不进分母。v0.2 已知有 D→Y 捷径和类别覆盖不全的问题。dev 项（X1/X2/D6）的 gold 属于 A_only，由 A 合法评价，B 只报告不需要 gold 的事实。
>
> 格式事实不是语义评价。文中所有"宽松读法"数字都来自**诊断用阅读器**：字段按位置和枚举读取，标签和引文可以出现在行内任意位置，绑定仍用运行时 `bind`；它不去掉尖括号，所以 `<explicit>` 这类值记为 unknown，属于保守读法。这个阅读器不是运行时，只用来区分"格式失败"和"内容失败"。

公开收据：
- `receipts/D1_RUN_RECEIPT.json`（sha `49217dbb…`），内含结算全文 `SETTLEMENT.json`（sha `fdeb73d3…`）；
- 结算代码 `scripts/need_aware/adaptive_v1/b/d1_settle.py`，只导入执行树 a3d0c1d7 的解析器、宿主和 builder，并核验模块路径。

## 0. 运行收据

| 项 | 值 |
|---|---|
| 批准 | B9-D1（研究者 §6）；记录 sha `4786181f…` |
| 身份 | G0 Qwen3.5-9B，无 adapter；执行树 `a3d0c1d7`（全程干净）；PLAN items `5c6cffc5…`；契约 v2 `7c12f38e`（与申请 v1 的差异已在 PLAN 中记录） |
| 运行时 | assess a3.1 / relate v1 / policy v1 / revision r2.1；四个角色分别调用，**没有运行组合路径** |
| 逻辑项 | 185/185 都有输出，缺失 0 |
| 物理生成调用 | **166**（上限 186）。各阶段：s0 50、s1 65、s2 43、s3 8 |
| 复用 | 段内精确复用 19 次（同一请求只调用一次）。另有 9 个相同请求在不同阶段各生成了一次，9/9 输出逐字一致（贪心解码可复现）。没有任何项被重发 |
| GPU | **1370.1 s**（上限 1800）：s0 452.5、s1 392.2、s2 397.2、s3 128.1 |
| GPU 等待 | 0 s（上限 12 h） |
| 其他 | 4 次模型加载；训练 0；额外前向 0；付费 0；重试 0 |
| finish | eos 183，length 2（H.feedback 1 次，H.policy 1 次） |
| 停止规则 | 没有触发：10 个任务都通过了首 20 探针，错误率 0 |
| 准入拒绝（加载前，0 调用） | (1) s0 a1：磁盘不足（A 恢复磁盘前），收据 `b7649143…`；(2) s2 a1：**B 自己的错误**。CPU 结算的 dry-run 在执行树里写下 2 个被忽略的 .pyc，执行守卫正确地拒绝了运行。已删除这两个 .pyc，结算从此不写字节码。收据 `1a4fb5ee…`。两次都用原 manifest 和未消耗的批准恢复，预算和身份都没变 |
| 封存 | s0 `27b07404…`，s1 `15a22de6…`，s2 `846f4a90…`，s3 `dd5cb7a1…` |

**首 20 探针的格式判定过粗（需披露）。** 预注册的格式检查只拒绝整行 fallback_raw（Assessment）、"无一 FITS"（Policy）和"无一 REL"（relate）。Assessment 输出里 GOAL/UNKNOWN 行可以解析，所以状态是 `partial`，探针通过了；但 CLAIM 行全部被拒（§1）。规则是事先冻结的，B 没有在事后修改它；这次的教训写入下一次申请：格式检查按字段级别做。

## 1. Assessment

**数据。** held-out H.state 12 行（期望 15 条 claim）；H.feedback 44 行（期望 53 个目标）；dev X1 8 个、X2P 24 个。

**格式：运行时接受的 CLAIM 行是 0。** H.state 0/61，X1 0/20，X2P 0/61。所以任何角色、任何案例都没有得到一条运行时 claim，X2P 的 Policy 在 24/24 个案例里收到的都是"No notes."。

**原因是 B 的协议模板有歧义，不能简单归为模型不懂语义。** a3 的模板写作：

```
CLAIM: <who> | <kind>: <topic> | <value> | <explicit|report|inferred|unknown> | <turn|session|window: <which window>|topic|persistent|unknown> | <active|...> | <label> "<exact quote>"
```

竖线 `|` 同时用作字段分隔和 `<a|b|c>` 中的备选分隔。G0 的输出因此出现：
- 字段数为 6、8、9、10、12，都不是 7；
- 照抄尖括号（`<explicit>`、`<active>`）；
- 把引用标签写进 scope 字段（`turn: R1`）；
- 把标签和引文拆成两个字段。

X2P 中恰好 7 个字段的 26 行，也因为枚举值和引用格式不合法被拒。FEEDBACK 模板有同样的歧义：模型写成 `FEEDBACK: R16 "…" "…"`，缺少 kind 和 target 字段。

**内容（宽松读法，同一运行时 bind）：**

| 量 | 结果 |
|---|---|
| H.state 单元召回（期望 claim 的证据单元被某条预测 claim 引用） | 9/15 |
| 命中项中：主语一致 | 9/9 |
| 命中项中："亲口说 vs 推断"一致 | 8/9 |
| 命中项中：kind 一致 | **2/9**（模型自造 kind，如 reaction、change） |
| GOAL | 7/7 |
| UNKNOWN（gaps） | 预测 17 条，期望 12 条 |
| CONSTRAINT | **预测 0 条，期望 3 条** |
| dev X1 | 20 条 claim 中 20 条能绑定到真实证据，8/8 个案例有已绑定 claim |
| dev X2P | 61 条中 60 条能绑定，24/24 个案例有已绑定 claim |
| H.feedback 目标召回 | 34/53（运行时为 0：目标没有绑定） |
| feedback kind 命名 | 49 行中 12 行写了封闭 kind |
| feedback kind 与可映射的 A 标签一致 | 1/6 |

**对研究者三个问题的回答：**

1. **能否识别有据事实、情绪、需求、约束和未知？**
   - 有据事实：内容大部分存在（宽松读法下可绑定），但被格式挡住了。
   - GOAL 和 UNKNOWN：能识别。
   - 需求：X2P 有 14 条 NEED 行。
   - 情绪：X2P 有 11 个 AFFECT。
   - **约束：漏报**（held-out 0/3）。
   - kind 分类和反馈 kind：弱。
2. **是格式失败还是语义失败？** 以格式为主，而且根源是 B 的模板歧义。语义上的弱点集中在 kind 分类、反馈 kind 和约束漏报三处。
3. **是否把推断当事实？** held-out 的期望中没有 inferred，所以无法从 B 侧计分。运行时的降级守卫（非用户来源的 explicit/report 降为 inferred）是否起作用，要由 A 在 dev 上判断。

## 2. Revision（REL + 宿主）

| 量 | 结果 |
|---|---|
| 格式 | H.relation 6/6 都有判断；X1.relate 7/7 |
| v0.2 普通 addition（5 行，关系被 mask，只按宿主结果计） | 模型标签：same_or_refine 4、coexist 1；**没有一行被标成破坏性关系** |
| 唯一有监督的标签（coexistence） | 1/1 |
| 宿主 | 端点主体未知时，r2.1 G12 使结果**按构造**不具破坏性（5/5）。same_or_refine 本身也不具破坏性：旧条目保留，新条目加 `refines` 链接。所以状态没有丢失，但链接错了（把一般新增当成细化，正是 4.1 指出的那个混淆） |
| dev X1（A 计分） | same_or_refine 3、coexist 3、temporal_change 1 |

**对研究者问题的回答：**
- **主体、事件、时间、作用域。** v0.2 的端点不带这些信息，B 无法计分。这要靠 A 对 X1 的 attribution/temporal 字段计分。
- **能否区分补充、纠错、变化、例外、撤回和未定？** 有监督的样本只有 1 个，**无法判断**。观察到的倾向是把补充当成细化。
- **正确关系进入宿主后，状态是否正确更新？** 有 CPU 反例测试（r2.x）。真实运行中没有测量：D1 没有运行组合路径（full_mechanism 需另批）。

## 3. Policy

| 量 | H.policy（12 行，44 个计划） | X2G（24 个案例，40 个计划） | X2P（24，40） |
|---|---|---|---|
| 被判定（有 FITS）的计划 | **24/44** | 34/40 | 38/40 |
| 所有计划都被判定的行 | 3/12 | — | — |
| 重写主机给定候选的 PLAN 行（提示明确禁止） | 25 | 28 | 29 |
| 最终模式 | direct 9 / conditional 3 | direct 14 / conditional 1 / ask 4 / none 5 | direct 17 / ask 5 / none 2 |
| 最终选中的是未判定计划（5.3 缺口） | 1 | 0 | 0 |

**H.policy 的计分**（v0.2 期望，只计 yes/no 计划）：

| 量 | 结果 |
|---|---|
| 已判定的 yes/no 计划 | 18/20 |
| 全部 yes/no 计划（缺失算失败） | 18/32 |
| actor-only 基线 | 20/32 |
| D→Y 查表 | 32/32（v0.2 是确定性查表，没有信息量） |
| C（needs/limits 的满足状态） | 4/12 |
| 期望为 "no" 的 12 个计划中被 gate 拒绝的 | 4 个。其余主要是未判定，gate 会把它们当作 conditional 放行 |
| **最终决策** | 12 次最终选择中 11 次落在期望 yes 的计划上、1 次在 conditional 上，**0 次选中期望 no 的计划** |

**gold 状态与预测状态（dev）：**
- 24 个案例中有 6 个，两臂的 Policy 输入**完全相同**：这些案例的 gold 状态只有 goal/unknown，而这两类不进入 Policy；预测臂则因为 §1 的问题是 0 条 notes。
- dev 案例的全部证据都在近期回合块里，所以 D1 的 X2P 实际上近似"只看原文"（M0），X2G 是"原文 + gold 状态"（M1+E）。这是**未经设计的自然对照**，只作为观察。
- 两臂对同一 aid 给出相同标签：34/40。

**对研究者问题的回答：**
1. **在正确状态下能否理解计划前提？** 对实际判定了的计划，v0.2 上大多正确；但 v0.2 有捷径，C 只对了 4/12。以 A 对 X2G 的计分为准。
2. **使用预测状态损失多少？** D1 里的"预测状态"等于没有状态。所以 A 测到的差异是"gold notes 对比无 notes"，两臂都能看到原文。
3. **同一计划跨条件时，标签是否正确改变？** 由 A 对 16 个受控案例做成对计分（同一 aid）。
4. **是否仍依赖措辞、行动者或标签捷径？** 在 v0.2 上无法下结论（D→Y 是确定的，actor-only 基线 20/32 高于模型因覆盖不足得到的 18/32）。覆盖不足比捷径更突出。

## 4. Generator

D6 共 24 条回复：0 次 length 截断，p50 224 token；gold 臂中 15 条带有选中的计划，9 条是 ask 或 none。执行质量、是否违反约束、是否改写用户事实、是否有不必要的追问，**全部交给 A 盲评**（§7）。B 不做质量结论。表面检查"计划文本前缀是否出现在回复里"为 0/15，这只说明模型没有逐字照抄计划，不代表执行好坏。

## 5. 5.2 证据可达性（实际 D1 Policy 输入，CPU 计数）

| 臂 | 数值 |
|---|---|
| gold_state | 24 个案例。gold 字段不进入 Policy 的：goal 30、unknown 24、event 18、time 18（运行时没有对应字段）。notes 共 18 行，超过 12 条上限的案例 0 个，被截断的值 0 个。证据单元 92 个，全部在近期回合块里，不可达的 0 个 |
| predicted_state | 24 个案例。notes **0 行**。未展示给 Policy 的：GOAL 24、gaps 27、NEED 14、AFFECT 11。证据单元 92 个，全部可达 |

结论：在 D1 的 dev 案例上，**丢失的不是原文，而是状态**。原因有两个：(1) 抽取格式失败；(2) goal、unknown、需求、情绪这几类在设计上就不进入 Policy。notes 上限和截断在这批短对话上没有发生。长对话下的上限和截断问题需要 §7 的三臂设计来测量。

## 6. 模块能力账（B 侧初稿，A 计分后与 A 共同完成）

| 模块 | 格式 | 语义 | 宿主执行 | 决策 | 生成执行 |
|---|---|---|---|---|---|
| Assessment | **失败**（模板歧义；运行时 0 条 claim） | 部分具备：绑定、主语、亲口说/推断大致正确；kind、反馈 kind 弱，约束漏报 | — | — | — |
| Revision | 通过 | 数据不足；倾向把补充当细化 | 未知主体时按构造不破坏；真实主体未测 | — | — |
| Policy | 部分（覆盖不足，重写给定候选） | 已判定计划大多正确（v0.2，有捷径）；C 4/12 | 未判定计划被放行为 conditional（缺口，发生 1 次） | 最终从未选中 v0.2 期望 no 的计划 | — |
| Generator | 通过（无截断） | — | — | — | 等待 A 盲评 |

历史证据复用（按研究者决定，不重跑）：
- Memory/Skill/长期能力沿用已有结果：GEVAL +15.27 至 +20.72 pp，ATTR +23.33 pp，G1 从 42/104 到 49/104（同时错误更多）。
- 只针对关键缺口提出最小补充：本轮没有提出新的 Memory/Skill 实验。

## 7. 最值得修复或训练的对象（由真实结果决定）

1. **Assessment 行协议（不训练，最小修复）。** a3.2 模板：备选值不再用 `|` 写在行内，改为在规则中列出，并给一个示例行；行语法和解析器不变，宽松变体单独记录。目的是先排除模板歧义，再判断模型能力。需要一次 Base 重测（申请第 1 步）。
2. **Policy 覆盖（不训练）。** policy v1.1：要求对每个给定计划都写 FITS，并增加 gate H5（未判定的计划不可选中）。在 gold 状态输入上单独测量。
3. **Assessment 的 kind、反馈 kind 和约束：** 第 1 步之后如果仍然偏弱，作为训练候选（申请第 2 步）。
4. **REL：** 先补数据（端点主体和作用域），不训练。
5. **Generator：** 等 A 盲评之后再决定。

**不默认所有模块都需要微调。**

## 8. A 合法评价交接

私有，留在本地，audience 为 A_evaluation：`/opt/tokkio-data0/naa/20261207/nac_v1/b/d1/SETTLEMENT_r1/handoff_A/`。MANIFEST sha `98c9ee77…`。

| 文件 | 行数 | sha256 | 内容（遵循 A 的 `prediction_schema`） |
|---|---|---|---|
| `assessment.private.jsonl` | 32 | `b4711f6b…` | X1/X2P：原始输出、原始输出 sha、parsed_state、feedback、dropped |
| `x1_relations.private.jsonl` | 7 | `8fe70a72…` | 每条关系：运行时 label、A 标签（仅在唯一映射时）、超过 6 对时标为 not_offered；scope 和 evidence_refs 不由运行时产生 |
| `x2_plans.private.jsonl` | 48 | `a9ef2c55…` | 两臂 × 24：plans[{aid, label acceptable/unacceptable/unknown/missing, condition_satisfaction}]、choice、gate |
| `d6_replies.private.jsonl` | 24 | `b68883b5…` | 回复全文、选中计划、决策模式（供盲评） |

请 A 完成以下评价：
1. 按 `CONTRACT.json` scoring 计分：X1 关系 macro-F1、attribution/temporal、证据；X2 每计划 exact match，二值指标排除 gold unknown，缺失算失败；natural 与 controlled 分开，按家族宏平均，两臂分开；同一 aid 的成对变化。
2. 对 D6 做盲评，使用已有的人类协议维度。
3. 与 B 共同完成 §6 的能力账。

B 不读取 A_only 的 gold、existing_human_review 或 plan_edges。
