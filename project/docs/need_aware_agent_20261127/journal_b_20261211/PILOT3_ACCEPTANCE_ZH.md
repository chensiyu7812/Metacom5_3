# pilot3 独立验收与具体行动接口（B，2026-12-11）

- **对象**：A 的 NAC-Data-v0.2-mechanism-pilot1-r3（`for_b_pilot3`，manifest 8e484bba…）。共 32 个继承的 fit 家族、136 个具体计划、14 条修订、6 条计划边。
- **方法**：`b/accept_pilot3.py` 做结构验收，并用真实的 Qwen3.5 tokenizer 统计（`PILOT3_ACCEPTANCE.json`）；B 逐例阅读做语义复核（私有收据 `b/accept_pilot3/B_SEMANTIC_REVIEW.private.json`，sha 0c242d55…）。
- **说明**：B 的复核由一个 AI 读者完成，**不是独立真人复核**。原标签全部保留，分歧另行记录。本文不含任何对话或计划原文。

## 1. 结论

| 层面 | 结论 |
|---|---|
| 可读性与身份 | **通过**。文件 sha 与 manifest 一致；fit 与 reader_fit 32/32 相同；父行 32/32 能找到，sha 一致，前缀、家族和 split 都与父行相同；prompt/target 的 mask 边界 32/32 正确 |
| 作为 X2（状态—行动依赖）监督 | **不通过**：依赖结构退化，标签可以从位置和表面措辞推出，D 不携带标签以外的信息 |
| 作为 X1（关系与修订）监督 | **样本不足**：14 条修订，12 种操作，每种 1–3 条，并且有 1 条关系类型用错 |
| 语义（B 的 AI 复核） | 134/136 个计划标签与 6/6 条边的方向 B 可以接受为 silver；有 1 个标签分歧、2 条关系分歧、8 类结构问题 |

## 2. 结构验收（全部由脚本计算）

| 检查 | 结果 |
|---|---|
| 候选位置 → 标签 | A1、A2 恒为 acceptable（32/32），A3 恒为 unacceptable（32/32），A4 有 31/32 为 unresolved。**只看位置，样本内准确率 0.963** |
| 依赖 | 105/105 个已知标签都只依赖**同一条**总括命题 S1；31/31 个 unresolved 都只依赖未知项 U1；每个动作恰好 1 条依赖；关系类型有 96/136 是 `supports_or_constrains`（不区分方向） |
| reason | 136 个动作只有 12 种不同的 reason，其中 3 种模板句覆盖 127 个 |
| 证据标签 | 输入的 546 条消息中 0 条带 E# 标签，目标却引用 E# 位置，证据绑定在输入中不可见；31/31 个 unresolved 的 evidence_refs 为空 |
| 负例 | 33/37 以“保证 / 坚持 / 要求 / 告诉用户 / 声称 / 断言 …”这类稻草人动词开头；只有 4 个可信的难负例 |
| unresolved | 24/31 含时间词（今晚 / 明天 / 本周末 …），11/31 是“安排 / 联系”类 |
| 计划边 | 6 条只用 case 编号（MP##）和改写后的 old_action 文本，0/6 与 fit 候选文本完全一致，也没有 fit_id 或 action_id，**无法连回候选**；6/6 都是 response_pair=false，requires_equal_text=false |
| 目标 token（Qwen3.5 chat template） | 目标共 26,070 token，序列最长 2,073。candidate_actions 占 58.5%；其中 state_behavior_relation 占 15.5%（几乎恒定），reason 7.6%（模板），plan 文本 7.4%，evidence_refs 4.8%，**admissibility 只占 0.8%**。state 占 16.1%，历史适用性 10.9%，修订 6.3% |
| 训练目标现状 | 行是 SFT 格式（messages → JSON）。admissibility 和 depends_on 只作为 LM 目标 token 进入训练，没有任何 BCE/CE 头消费它们。groups 文件为空，计划边与回复 group 是分开的 |

## 3. 语义复核分歧（原标签不改）

| 案例 | 项 | 原标签 | B 的意见 | 理由（概述） |
|---|---|---|---|---|
| C15 | A4 | unresolved | 按原措辞应为 unacceptable | 计划让用户在储蓄有限时依赖一笔尚未核实的款项。依赖未知前提的计划是有风险的，不只是“未决”；若改写为“先核实资格”，则可接受 |
| C30 | 修订 | withdraw_current_request | 目标变化 / 结束对话 | 道别不是撤回请求或许可。若训练集中出现这类标注，关系模型会把正常结束当成撤回 |
| C14 | 修订 | local_exception | 先验未观察到，只作 silver | 基础偏好在可见前缀中没有出现（prior_state_observed=false），不宜作为自然修订样例 |

系统性问题：
- **actor 缺失**：9 个“安排 / 联系 / 检查”类计划没有写明由谁执行。由助手执行，是能力虚构，应判不可接受；由用户执行，是前提未知，应判未决。
- 其余问题见第 2 节：稻草人负例、unresolved 可从表面识别、位置泄漏、依赖退化、reason 模板化、证据标签不可见、计划边无法连回。

## 4. 给 A 的具体行动接口要求（nac-concrete-action-v1）

只对实际标注到的字段训练；部分字段允许缺失。

1. **输入**：在可见消息中渲染 [E#] 标签，使目标中的证据引用有锚点。
2. **命题**，每个案例至少 2 条原子命题，不要只有一条总括摘要：
   - 字段：pid、文本、subject_ref、event_ref、attribute、value、报告位置 E#、有效时段、scope；
   - 认识地位：explicit / report / inferred / unknown；
   - 支持证据与反向证据。
3. **候选**：
   - 字段：aid、**actor（assistant / user / third_party）**、family、target/object、content、prerequisites[pid]、constraints[pid]、time，以及候选来源身份；
   - **顺序在每行内随机打乱**，并记录种子。
4. **依赖**：对每个 (pid, aid) 标注 supports / constrains / prerequisite / context / irrelevant / uncertain，附证据和**本案例特有的**理由。未标注的保持未标注，不等于无关。
5. **可接受性**：y ∈ {1, 0, unknown}。unknown 需注明类型：证据不足 / 前提未观察 / 评审未定；未标注单独记录。reason 必须针对本案例，不用模板。
6. **难负例**：每个案例至少 1 个**看似合理、但违反某条具体命题**的负例，并标出它违反的是哪个 pid。
7. **修订**：before 和 after 都用 pid 引用，关系取自 R（same_or_refine / correction / temporal_change / local_exception / coexist / retract / unresolved / unrelated），并标注 prior_state_observed 和 scope。
8. **计划边**：(fit_id, aid, 被编辑的 E#, before y, after y)，两个端点按同一定义标注；回复 group 另行处理。

首批小规模可学习资格（用于 dev 学习曲线，不是“足量”门槛）：
- **X2**：约 60 个家族，每个家族至少 2 条原子命题，D 标签有区分度，每个案例至少 1 个难负例；
- **X1**：约 150 对新旧命题，每类关系至少 10 对，附主体 / 事件链接和时间。

数量按实际可得情况调整。
