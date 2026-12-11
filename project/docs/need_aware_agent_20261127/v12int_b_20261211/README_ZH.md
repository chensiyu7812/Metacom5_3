# NAC v1.2 Integration & Learning — B 交付（2026-12-11）

读者：研究者与 Codex A。

固定依据：
- PR #120 `9b13bd8a`
- B PR #121 `201cbfcc`
- A PR #125 `38a552db`

本轮 B 的全部工作都是 CPU 上的工作，没有 GPU、模型生成或付费调用：`model_calls=0`，`gpu_seconds=0`。E1 没有重跑。旧的 a1/a2、r1、d1、G-* 身份保持不变，新修复全部使用新版本号。

> 判读边界：mock 轨迹、合成对话、parser 往返、token 对齐和测试数量都只是接口事实，不是语义能力证据。本目录中没有任何能力结论。

## 0. 文件

| 文件 | 内容 |
|---|---|
| `ROLE_TASK_CONTRACT.json` | B3 角色契约（digest `7d1d904d…`），等待 A 回执 |
| `A_HANDOFF_ZH.md` | 回执请求；A v3 包的独立语义/角色验收；数据请求 |
| `MATH_B5_B6_ZH.md` | 目标函数（F09/F10）、d2 的数学对象、性质、反例、公平基线 |
| `APPLICATION_B9_D1_DIAGNOSTIC.json` | 强提示能力诊断的有限申请（NOT_RUN） |
| `APPLICATION_B9_L1_LEARNING.json` | X1/X2 首轮学习的有限申请（NOT_RUN） |
| `receipts/` | 聚合回执（不含私有文本）与 B8 合成轨迹 |

## 1. F01–F16 状态

| ID | 问题 | 状态 | 证据 |
|---|---|---|---|
| F01 | 近期回合用负 order、历史用正 order，更正被判为 unresolved | **已修复**（a3 使用宿主原生 order；无法比较时保持 None，不用显示编号代替时间） | `test_f01_legacy_negative_recent_order_blocks_a_correction_and_a3_uses_native_order`、`test_f01_unknown_order_stays_unknown_never_a_display_number`；提交 f508ad87 |
| F02 | R/H/NOW 被当作身份；写回后无法重新定位；同文本被误删 | **已修复**（R/H/NOW 只作显示别名；写入真实 source_id；同一事件重复送达合并为一个身份；同文本不同事件两条都保留） | `test_f02_legacy_text_dedupe_merges_two_events_and_a3_keeps_both`、`test_f02_legacy_recent_alias_is_not_relocatable_and_a3_writes_real_ids`；B8 S02/S03 |
| F03 | 导入的 supporter 被说成本助手 | **运行时已修复**（speaker 和 source_role 来自宿主 situation）。**数据侧未解决**：A 没有提供 situation，只能编为 UNKNOWN_SOURCE；A 的 8 条 probe 有 12 处 `assistant (you, earlier)` | `test_f03_legacy_labels_every_assistant_turn_as_you_and_a3_uses_the_host_situation`；`receipts/ROLE_ACCEPT_final_v2_r2.json` |
| F04 | Assessment 反馈存在 assess_env，但持久化只读 extract_receipt | **已修复**（反馈进入实时日志并指向具体对象；无对象时写 unknown） | `test_f04_assessment_feedback_reaches_the_live_log_and_names_its_target`；B8 S09 |
| F05 | — | **无定义来源**：本指令、PR #120/#121/#125 正文与评论、仓库文档中都没有找到 F05 的定义。B 不自行指派含义，请研究者给出定义 | — |
| F06 | 新 revision 与公共状态协议不兼容 | **已修复**（state v13 + revision r2：withdrawn、window、局部例外、作用域、撤回记录、undo；旧版本可以重放；错误的关系提议按反例被降级为未决） | `test_f06_r1_output_breaks_the_v1_state_protocol_and_r2_validates_as_v13`、`test_f06_revision_counterexamples`（参数化）、`test_f06_statelog_replays_revisions_and_undo`；B8 S01/S04/S05/S06 |
| F07 | A 数据是 JSON，运行时是短行协议 | **B 侧已修复（针对 v0.2 r2）**：337/337 行由运行时 builder 编译，经运行时 parser 与消费者往返通过；原生 token 0 失败。**A v3 规范包未解决**：3248 行中使用运行时 prompt 的为 0（A 自己标为 AUXILIARY_ONLY）。**契约回执**：A 尚未回执 | `receipts/COMPILE_RECEIPT.json`、`receipts/NATIVE.json`、`receipts/ROLE_ACCEPT_final_v2_r2.json`；`tests/test_nac_b_v12int_roletasks.py`（21 个） |
| F08 | 所有调用共用同一个模型和 adapter | **已修复**：Assessment、Policy、Generator 三个角色可以分别选用 base 或 adapter；manifest 记录 model_order；分阶段重放逐字节一致 | `test_f08_role_bindings_reach_the_manifest_and_the_composed_path_replays` |
| F09 | 长度加权、跨 step 归一化、双重平衡 | **代码已修复**（C-cap 为每行使用固定系数，epoch 均值与打包方式无关）。真实行上的旧 G-task 测量：relation 份额 2.4%、policy 51.6%；行权重与 token 数相关 0.90；同一行跨 epoch 权重比 p50 1.66、max 10.6×。C-cap 下每个任务恰为 25%。**尚未训练** | `receipts/CAPABILITY_PLAN_v02r2_r1.json`；`tests/test_nac_b_v12int_capability.py`（10 个） |
| F10 | 计划级 Change/Keep 被当作回复偏好组 | **已修复**：作为两个端点的普通 policy.judge 监督（6 条边：3 change、3 keep，12 个端点全部承载）；group loss 关闭；Keep 的两端都参与度量。A v3 的 6 条边也只作 sidecar，进入回复排序的为 0，两边一致 | 同上；`test_plan_edges_are_two_ordinary_endpoints_and_both_ends_metric` |
| F11 | — | **无定义来源**（同 F05） | — |
| F12 | — | **无定义来源**（同 F05） | — |
| F13 | accept_nac_data 的 audience 只参与 hash 过滤，随后无条件打开文件 | **已修复**：`Guarded.open` 先核对 manifest、audience、sha、用途，再打开文件；每次读取写入回执。本轮所有 A 数据都经由它读取，只有一处例外（见 A_HANDOFF §4 披露） | `test_f13_a_only_fit_is_refused_before_it_is_opened` |
| F14–F16 | — | **无定义来源**（同 F05） | — |

指令中未编号的问题：
- **B2 组合路径与统一预算。** 已完成。pipeline v13 统一计数每次前置调用：max_pre_calls、扩展预算和 ledger 分别核验；在 policy 之前跳过 relate；unknown 不自动触发提问。证据：`test_pipeline_budget_counts_every_precall_and_skips_relate_before_policy`、`test_policy_gate_violation_unknown_and_no_automatic_question`、`test_pipeline_live_agent_reload_rebuilds_the_same_state`。
- **DependencyScorer 的五个缺陷。** 已作为 d2 新版本实现，见 §7 和 `MATH_B5_B6_ZH.md`。
- **Observation 身份。** obs.sha 绑定 order、speaker 和 source_role、原文 sha、situation 与 sections。时间只有 order，没有日历时间，因为宿主没有提供。

## 2. ROLE_TASK_CONTRACT 与回执

- **B 侧。** `ROLE_TASK_CONTRACT.json`，digest `7d1d904d23fc9a4b8b6c7c601223fab6f2f4e74d0247506e2f822e73fc3a1e5a`，状态 `B_PROPOSED_FROZEN_PENDING_A_RECEIPT`。
- **A 侧。** 尚未回执：A 工作目录中没有任何文件引用这个 digest。A 当前的交付状态是 `A_CPU_DELIVERED_B_ROLE_FREEZE_AND_INDEPENDENT_ACCEPTANCE_PENDING`。B 对 A 七项核对的逐项回答见 `A_HANDOFF_ZH.md` §2。
- **结论。** 契约目前只有 B 单方冻结，双方回执未完成。

## 3. 运行路径与跨轮重放（B8）

组合路径（pipeline v13）：

合法原始事件 → a3 Assessment → REL 语义关系 → revision r2 → StateLog → reload → 证据与状态取得 → policy.judge（DEP/FITS/CHOOSE，gate H1–H4）→ Generator 实际输入 → 反馈归属 → 下一轮更新。

`receipts/b8_trajectories_mock_r1/`：
- 10 个场景，检查项 92/92 通过：明确更正、同主体不同事件、同文不同时间、临时限制与局部例外、撤回、未定冲突、无关信息、普通交流与日常任务、用户拒绝具体行动、正确计划的回复落实。
- 每个场景在两个新目录中各跑一次，比较确定性；再用新的 StateLog 重放，并重新加载 history。
- 模型是读取局部标签的 mock，所以这些结果只说明宿主没有破坏正确语义，不说明模型具备能力。
- 真实执行属于申请 D1 的范围。

## 4. 角色绑定（F08）

- 三个角色 assessment、policy、generator 分别绑定 `(model, adapter|None)`。
- 运行 manifest 记录 `role_bindings`、`model_order`，以及每条请求的 `model_label`。
- 支持固定 Generator、只改变 Assessment 或 Policy 的对照。
- 共享同一个 Qwen3.5-9B 基础模型，不部署多份 9B。
- 证据：`test_f08_…`；`scripts/need_aware/adaptive_v1/b/prepare_run.py`。

## 5. A 数据的独立语义与 native reader 验收

**v0.2 r2（`for_b_v02_r2`）**：`B_ACCEPTED`（`receipts/ACCEPT_v02r2_guarded.json`）。
- 编译为 337 行运行时角色任务，往返 337/337 通过。
- 原生 reader 与 A 的 `reader_fit` 813/813 一致。

**v3 规范包（`for_b_mixed_final_v2`，3248 行）**：
- 结构验收 `B_ACCEPTED`（`receipts/ACCEPT_final_v2_guarded.json`）：与 R2 验证家族重叠 0；重复 0；reader 3248/3248 一致。
- 作为运行时角色监督：当前形式拒绝。原因：0 行使用运行时 prompt，没有案例级对象，没有 situation，反馈 kind 不封闭，D→Y 是确定性映射。
- 作为源对象和辅助视图：接受。逐项结论见 `A_HANDOFF_ZH.md`。

**接口包（`for_b_acceptance_r2`，64 行 + 8 条 probe）**：
- mask 语义通过。
- probe 拒绝：user 消息是旧版 a2，并违反 F03。

v3 的捷径（按 aid 关联 233 个计划）：
- 含 constrains：69/69 unacceptable。
- 含 unknown：55/55 unknown。
- 只有 supports/shapes：101/101 acceptable。

因此在当前数据上，任何 X2 方法都无法把“依赖建模”与“D→Y 查表”区分开。

## 6. Sampler、mask 与目标函数（B5）

- **代码。** `src/metacom_pm/need_aware/adaptive_v1/capability_train.py`（`nac-capability-objective-v1`）。
- **目标函数。** L = Σ_k λ_k · E_family E_view [loss_k]，其中 loss_k 是行内被监督 token 的平均 NLL。
- **C-cap 系数。** c_i = λ_k / (Λ · F_k · n_kf)：任务 k 有 F_k 个家族；行 i 所在的家族在该任务中有 n_kf 行。
- **对照 C-pool。** c_i = T_i / ΣT，即普通的 token 汇总。
- **step 归一化。** step loss = S · Σ c_i · loss_i。每行每 epoch 恰好覆盖一次，所以 epoch 均值与打包方式无关（有测试）。
- **记录内容。** 逐任务记录更新次数、目标 token、目标系数、家族数、实际步数，以及由累计梯度差分得到的精确逐任务梯度和两两余弦。
- **训练入口。** `scripts/need_aware/adaptive_v1/b/train_capability.py`。
  - `--plan-only` 不需要 GPU，已产出 `receipts/learn_plans_r1/*/PLAN.json`：Spec-pool、Spec-cap 各 37 步；Mixed-cap 49 步，含 R2 回放 87 行、22 个家族。
  - GPU 路径与已有审批入口 `RUN.train_admission` 共用同一套核验（rows、split、fit 的 sha）。
- 数学细节见 `MATH_B5_B6_ZH.md` §1。

## 7. 具体行动条件与依赖的最小实现

**运行时 policy（`policy.py`）。**
- 每个计划先写 DEP 行（`P# needs|limits|supports|shapes|irrelevant|unknown S#`，带状态 `satisfied|violated|unknown`），再写 FITS（yes/no/conditional）。
- gate H1–H4：只要可靠的必要前提被违反，就拒绝该计划，其他支持也不能抵消；关键条件未知时允许条件式帮助或改选其他计划，但不自动提问。

**学习对象 d2（`dependency.py`，`nac-dependency-d2`，d1 不变）。**
- D 头与 C 头读取 context–proposition–action 的交互特征。
- 门控：P = σ(base + soft) · Π_j (1 − P(needs|limits)_j · P(violated)_j)（noisy-AND）。
- 去重：重复命题不改变评分。
- 性质与反例见 `MATH_B5_B6_ZH.md` §2。

## 8. 公平强基线（B6）

代码：`scripts/need_aware/adaptive_v1/b/x2_v02_baselines.py`。回执：`receipts/X2_V02_BASELINES_r2.json`。完整表格与判读见 `MATH_B5_B6_ZH.md` §3。

设置：同一份证据、同一个 TF-IDF（只在训练折上拟合）、同一优化器、epoch、wd 和种子；按家族分组 10 折；家族 bootstrap CI。

- **d2 没有证据。** d2 的 AUC 为 0.926，显著低于 joint 的 0.937（差 −0.011，CI [−0.023, −0.002]），与其他对照的差值都跨 0。B 不宣称 d2 有任何增益，也不新增机制。
- **X2 在 v0.2 上不可识别。**
  - 只用金标 D/C 的 relation_oracle 达到 AUC 1.000（D 标签决定 Y）。
  - 只看计划文本的 plan_only 达到 0.939。
  - pilot3 的位置泄漏已消除（position 0.426）。
- **基线的构造缺陷（披露）。**
  - flat_aux 与 joint 不共享参数，两者逐位相同，不是有效的平铺辅助对照。
  - interaction 与 direct 实际相同。
  - 强 LLM 提示基线需要模型调用，属于 D1 申请，未运行。
- **r1 失败。** r1 因预测键错误崩溃，没有产出结果；r2 已修复（`f60880d6`）。

## 9. X1/X2 材料、申请与执行状态

| 项 | 状态 |
|---|---|
| 运行时角色任务行（337，私有） | 已编译；`COMPILE_RECEIPT` sha `406f3512…` |
| 学习计划 Spec-pool / Spec-cap / Mixed-cap | PLAN_ONLY_NOT_RUN；split `60517fa5…`；rows `08b2dfd4…` |
| D1 强提示诊断（186 次调用；预计 860 s，上限 1800 s） | **NOT_RUN，等待批准** |
| L1 学习（3 个 adapter、123 步、222 次生成 + 296 次前向；预计约 2878 s，上限 5500 s） | **NOT_RUN，等待批准**；前置条件之一是 A 回执契约 |
| 原 150 次生成 / 750 次前向 / 3000 s | 已按新接口重新绑定（见两份申请的 `rebinding`），旧数字作废 |

## 10. 核心方法尚未解决的问题

1. **X2 不可识别。** 在 v0.2 和 v3 中，依赖标签都能唯一决定可接受性，`needs` 也没有监督。除非 A 交付反捷径样本和带 pid 的必要前提，否则任何依赖机制都无法与查表区分。B 不会在这类数据上宣称 d2 有增益。
2. **v3 能力行与运行时角色不对齐。** 需要 A 回执契约，并交付案例级对象（或由 A 运行 B 编译器）。在此之前，L1 只能使用 v0.2 r2 编译出的 337 行（训练 263 行，留出 74 行，共 27 个留出家族），样本量很小。
3. **来源身份缺失。** 所有 supporter 回合都只能是 UNKNOWN_SOURCE，F03 的数据面无法训练。
4. **反馈 kind 开放。** 187 行中有 120 种标签，只有 29 行可映射；`assess.feedback` 的 kind 字段大部分被 mask。
5. **破坏性修订样本太少。** 更正 2、时间变化 1、撤回 0、未决 0。“错误保留失效计划”这一核心问题没有足够的监督。
6. **没有独立人工。** 全部标签都是 AI silver，独立人工 0。A 的开发接口也标为“已暴露，非确证”。
7. **Generator 落实（H）。** 只有 B8 mock 检查；D-6 需要 A 盲评，并且要先批准 D1。
8. **时间。** 只有消息 order，没有日历时间；“同文不同时间”只能按事件身份区分。
9. **公平基线还不够强。** CPU 上的 flat_aux 与 joint 不共享表示（逐位相同），interaction 实际等于 direct。有信息量的“相同 D 标签作平铺辅助监督”对照需要共享编码器，例如同一 LLM 中比较“只训 FITS”与“DEP+FITS”目标；这要在数据捷径修复后另行申请。
10. **未做的事。** 按指令本轮暂缓 AQD/DAA、EVSI、选择性重评、新 router 和全系统 RL，也没有新增复杂 loss（B7：没有证据表明普通方法不足）。
