# NAC v1.2 第二轮 — B 交付：B9-D1 真实运行、模块能力判断、监督验收与下一次学习申请（2026-12-11）

读者：研究者与 Codex A。

固定依据：
- B PR127 `0db48c39`（上一轮交付）
- A PR126 `b96003ca`
- A PR129 `44769b82`（磁盘恢复与语义回归资产）
- 本轮 B 的固定 SHA 见 PR127 评论与本文末尾。

本轮 B 只使用以下真实模型资源：B9-D1 已批准的 G0（Qwen3.5-9B，无 adapter）生成调用，0 训练，0 付费。GPU 秒数、调用数和缺失项全部列在 `D1_RESULTS_ZH.md`。

> 判读边界：
> - D1 是开发能力诊断，不是正式泛化实验，也不证明长期运行效果。
> - 格式事实、parser 往返、mock 轨迹和测试数量都不是语义能力证据。
> - B 在 held-out 上的分数使用的是 v0.2 标签，其中已知存在 D→Y 捷径。
> - dev 项由 A 合法评价。B 不读取 A_only 资产。

## 0. 文件

| 文件 | 内容 |
|---|---|
| `D1_RESULTS_ZH.md` | **B9-D1 真实运行收据、逐模块失败分析、能力判断、A 评价交接** |
| `receipts/D1_RUN_RECEIPT.json` | D1 运行收据与结算全文（只含聚合，不含文本） |
| `ROLE_TASK_CONTRACT_v3.json` | 契约 v3（digest `45d67ace…`），附相对 v2 的变更记录，等待 A 联合回执 |
| `APPLICATION_B10_LEARNING.json` / `APPLICATION_B10_LEARNING_ZH.md` | 修订后的有限申请（NOT_RUN，未授权）：第 1 步协议修复测量（不训练），第 2 步有条件的 Assessment 学习 |
| `MATH_M0_M3_ZH.md` | M0–M3 的对象、M2/M3 可比性条件、noisy-AND 假设、真实比较依据 |
| `receipts/ACCEPT_ROLE_ADMITTED_v3.json` | A 403 行与 Policy20 的独立验收聚合 |
| 上一轮文件 | `README_ZH.md`、`ROLE_TASK_CONTRACT.json`（v1，冻结）、`ROLE_TASK_CONTRACT_v2.json`（冻结，D1 绑定） |

## 1. F01–F16 问题账（按 12-11 §3 定义补齐）

F01–F04、F06–F10、F13 的证据见上一轮 `README_ZH.md` §1，状态不变。F07 和 F03 有更新，列在下表。

| ID | 定义（研究者 §3） | 状态 | 证据 |
|---|---|---|---|
| F03 | 导入的 supporter 被说成本助手 | 运行时已修复。**数据侧：** v3 中 `'assistant'` 主语只绑定到本助手；A 未给 situation 时一律为 UNKNOWN_SOURCE，从不当作 same_agent。D1 的 dev 案例全部是 UNKNOWN_SOURCE | `test_v3_state_keeps_inferred_status_and_assistant_subject`；D1 handoff MANIFEST `situation` |
| F05 | 新 revision / dependency / consumption_check 未进入真实 Agent | **接线完成，真实语义能力首次测量。** pipeline v13 已接入 r2、d2（默认只记录）和消费检查。D1 第一次用真实模型分别跑 Assessment、REL、Policy、Generator 四个角色，结果见 `D1_RESULTS_ZH.md`。真实运行暴露了 B 自己的接口缺陷：a3 模板中 `|` 有歧义，导致运行时 claim 为 0，Policy 收不到状态。**完整组合路径的真实运行未做**，需要另行批准 full_mechanism 预算（§6） | `D1_RESULTS_ZH.md`；`test_5_1_bounded_skips_relate_and_is_not_mechanism_evidence_full_mechanism_runs_it_and_counts_extension` |
| F07 | A 数据是 JSON，运行时是短行协议 | **对已准入的行已解决。** A 的 403 行由 B 编译器生成，B 从 A 源头独立重推，403/403 相同；native 0 失败。v3 不改变这 403 行 | `receipts/ACCEPT_ROLE_ADMITTED_v3.json` |
| F11 | Direct/Stacked 线性相加，dependency 不消费情境；flat_aux / interaction 对照有构造缺陷 | **确认，不在 CPU 原型上修。** 按指示不设计 d3、不重复 X2 CPU。共享 LM 中的 M2/M3 可比性条件见 `MATH_M0_M3_ZH.md` §3（同监督、同参数，只有信息流不同） | `MATH_M0_M3_ZH.md` |
| F12 | 监督不均衡、表面捷径、独立开发规模过小 | **部分缓解，未解决。** 403 行的分布：state 218 / feedback 169 / relation 16；Policy20 现在可编译（20/20）。relation 只有 16 行，Policy 只有 20 个案例。v0.2 held-out 上 D→Y 查表与 Y 一致 100%。dev 只有 X1 8 个、X2 24 个案例 | `D1_RESULTS_ZH.md` §3；`ROLE_TASK_CONTRACT_v3.json` effect |
| F14 | DEV 公开产物缺少筛除、配对、后处理入口 | **A 已解决**（PR126 补充入口并报告重跑一致）。B 只记录，不重跑（不做新的全面审计） | A PR126 |
| F15 | Observation 身份遗漏顺序和 speaker；task 调用预算未完整传递 | **身份已修复**：obs.sha 绑定 order、speaker、source_role、situation 和 sections。**预算**：pipeline 记录 condition、task_max、effective_max、pre_calls、skipped 和 budget_extension（§6）。**仍开放两项**：(1) 真实时间语义：宿主只给 order，不给日历时间，B 不制造时间；(2) REL 预算：bounded 条件跳过 REL，full_mechanism 需要另批预算 | 同 F05 测试；`pipeline.py` `mechanism()` |
| F16 | 旧评价的适配器、分母、目标与状态快照绑定有复用风险 | **新入口已核查**： (1) 分母在 PLAN 中固定（185 项，逐任务；X1.relate 7 为上限）；(2) 静态请求核对 messages_sha256，动态请求绑定上游输出 sha 并做确定性重建；(3) 结算只用执行树代码（a3d0c1d7，模块路径写入结算并核验）；(4) 旧评价适配器未复用 | `receipts/D1_RUN_RECEIPT.json` settlement.content.code；D1 PLAN |

## 2. A/B 共同角色契约

- **v1 `7d1d904d…`**：冻结，未编辑。
- **v2 `7c12f38e…`**：冻结，未编辑。它是 B9-D1 计划绑定的版本。相对 v1 的差别只有 6 个 H.relation 端点文本和 addition 的 mask，已在 PLAN 中记录。
- **v3 `45d67ace…`**：基于 A PR129 的语义回归。变更记录见 `ROLE_TASK_CONTRACT_v3.json` 的 `changelog_vs_v2`：
  - v3.1 DEP 词表：A 可以直接用运行时名称；未知名称 mask，不猜。
  - v3.2 有条件 Y：只有 `y_source=independent_review` 时才监督 conditional。
  - v3.3 C 状态：独立审核的 satisfaction 优先使用。
  - v3.4 状态保真：inferred 不升格为事实；首个 goal 写成 GOAL 行；assistant 主语正确绑定。
  - r2.2 G11：只有用户本人说过的话可以撤回，撤回不蕴含其反面；别人说的事实只能被更正。
- **状态：B 提出，等待 A 联合回执。** A 须回执该 digest，或指出具体不同意的字段或规则。v3 没有改变任何 D1 项。

## 3. 修复后的语义编译器与真实数据往返验收（P1）

使用 A 的语义回归资产，不重建数据集，也不要求 A 修改正确标签。

| 对象 | 结果 | 证据 |
|---|---|---|
| A 403 行（321 fit / 82 held-out） | B 从 A 源头独立重推（v2 与 v3 都试过），403/403 相同。split 两侧家族不重叠，与 D1 held-out 家族也不重叠。native token mask 0 失败，turn_end 属于 EOS | `receipts/ACCEPT_ROLE_ADMITTED_v3.json` |
| Policy20（60 个计划 / 138 条 D 边） | v2 下 0/20 通过：100 条 D 边被丢弃，13 个 conditional Y 被 mask。v3 下 20/20 通过：A 的检查脚本原样运行，rc 0，模型调用 0 | 同上；`ROLE_TASK_CONTRACT_v3.json` effect.policy20 |
| 51 个 withheld 对象 | 14/51 在 v3 下通过：inferred 保真 10、撤回语义 2、主体绑定 1、单引用即足够 1。**37 个是接口缺口**：这些对象需要多条证据共同支持，而 a3 的 CLAIM 一行只能带一个引用。它们继续 withheld，不编译成行，也不静默丢弃，等待联合决定（选项见 v3 `open_interface_gap`） | 同上 |
| 已知限制 | B 自己的 roundtrip 是自指的：在有损代码上它也通过过。所以 A 的外部检查必不可少 | — |

## 4. 运行路径

完整机制条件与有界预算条件见 §6。

## 5. 5.2 Policy 的合法证据消费

**现在 Policy 能看到什么**（policy v1 / pipeline v13）：
- situation 说明；
- 近期回合块（obs.recent；pipeline 默认 2 回合）；
- 状态 notes：最多 12 条，约束在前；值截断到 160 字符，attribute 截断到 60 字符；
- 当前请求与候选计划。

**看不到什么：**
- GOAL、NEED、AFFECT、READINESS、UNKNOWN（gaps）都不进入 Policy；
- 超过 12 条上限的 notes；
- 引用记录的原文。记录单元只能通过引用它的 note 间接进入。

**在 D1 实际输入上的计数**（CPU 计算，不是性能数字；见 `D1_RESULTS_ZH.md` §5）：
- dev 案例的全部证据（92 个单元）都在近期回合块里，不可达的为 0；notes 上限和截断都没有发生。
- 丢失的是**状态**：gold 臂中 goal 30 条、unknown 24 条、event/time 各 18 条不进入 Policy；预测臂因为 a3 模板缺陷，notes 为 0 行，另有 GOAL 24、gaps 27、NEED 14、AFFECT 11 没有展示给 Policy。
- 24 个案例中有 6 个，两臂的 Policy 输入完全相同。

**公平比较设计（不加入 D1，作为下一实验的输入绑定）：**

| 臂 | 输入 | 输出 |
|---|---|---|
| raw（M0） | 与 Assessment 相同的合法窗口：记录、近期回合、NOW，本地标签 R/H/NOW | 同一 DEP/FITS/CHOOSE 协议 |
| state（M1） | 状态 notes（与运行时相同） | 同上 |
| state+raw（M1+E） | notes 加上同一合法窗口 | 同上 |

可比性要求：

1. 三臂使用同一案例、同一候选、同一解码和同一 max tokens；
2. 状态必须由同一合法窗口抽取；
3. DEP 的引用在 raw 臂指向证据标签，在 state 臂指向 S 标签。为了让 C 能跨臂计分，A 的前提需要带 `evidence_refs`，B 把两种标签都映射到同一证据单元；
4. 比较时去掉 12 条上限，或者逐案例报告被截掉的条数；
5. 记录每臂的输入 token，长度差异如实报告，不宣称已控制长度。

调用数：3 臂 × 案例数，须另行批准。

## 6. 5.1 完整机制与有界预算

`pipeline.PipelineConfig.condition ∈ {bounded, full_mechanism}`。

- **bounded（默认，旧身份不变）：** 严格遵守 task 的 max_pre_calls=2。需要三次前置调用时，保留 Policy、跳过 REL，并记录 `skipped` 和 `mechanism.complete=False`。**这条路径不是状态修订机制的证据。**
- **full_mechanism：** 实际执行 Assessment → REL → revision → Policy。`effective_max = max(task_max, 实际需要)`；超出部分记为 `budget_extension`，每次调用进入 ledger。`mechanism.complete` 只在三种情况同时成立时为真：assess 运行且解析成功；REL 已运行或确实不需要；Policy 已运行。
- **本轮 D1 不提高原任务预算。** D1 按角色分别调用，没有运行组合路径。full_mechanism 的任何真实调用都需要另行批准（学习申请中单列）。

证据：`test_5_1_bounded_skips_relate_and_is_not_mechanism_evidence_full_mechanism_runs_it_and_counts_extension`。

## 7. 5.3 行为门控

| 规则 | 实现 | 证据 |
|---|---|---|
| 软偏好、情绪、需求、未确认的推断永远不是硬约束 | `hard_constraint`：kind 为 constraint，validity 为 active 或 local_exception，assertion 为 explicit 或 report，来源是当前用户（或 NOW）。preference、feeling、need、appraisal、inferred、unknown、supporter 的话、已撤回的内容，都不是硬约束。a3.1 中，supporter 或记录里引用的 CONSTRAINT 不升格（写入 `dropped: not_user_words`） | `test_5_3_only_a_user_said_constraint_in_force_is_hard_soft_kinds_and_inferences_never_are` |
| 可靠来源、预测关系和满足结果三者分开 | D（关系）、C（满足状态）和 hard（来源可靠性）是三个独立对象。H1 只在"C=violated 且该 note 属于 hard 且关系是 needs/limits"时拒绝 | `test_policy_gate_violation_unknown_and_no_automatic_question` |
| unknown 不自动触发提问 | H4 | 同上 |
| **没识别出依赖 ≠ 可行：已知缺口** | policy v1 的 gate 把没有 FITS 的给定计划当作 `conditional` 放行（`fits or 'conditional'`），不会当成 yes，但 H3 回退仍可能选中它。G0 经常只判定部分计划（见 D1），所以这个缺口在真实运行里会被触发：D1 结算统计了 `final_unjudged_plan` | `test_5_3_no_dependency_found_is_not_feasibility_unjudged_plan_is_at_most_conditional_known_gap`；`D1_RESULTS_ZH.md` |
| d2 | 继续作为候选，`scorer_mode='record'`，不代替决策 | — |

对这个缺口的修复建议（未实施）：policy v1.1 增加 H5，未判定的计划不可被选中，全部未判定时进入 none 或 ask。这是一个新的运行时版本，需要随下一次评价一起验证，不静默修改 D1 身份。

## 8. 下一次学习

见 `APPLICATION_B10_LEARNING_ZH.md`。旧 L1 和 3 个 adapter 申请继续不批准，也不使用。
