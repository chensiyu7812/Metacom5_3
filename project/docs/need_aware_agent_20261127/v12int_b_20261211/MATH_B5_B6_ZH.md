# B5/B6 数学对象、性质与反例（2026-12-11）

读者：研究者。

本文只陈述标准构造、它们的性质与反例。按指令，这些都**不是**数学创新。它们是让后续公平比较成立的正确基线。B7 规定：只有公平比较证明普通方法不足时，才设计新机制。目前没有这样的证据，所以本轮没有新增任何复杂 loss。

## 1. 能力混合目标（B5，`capability_train.py`）

### 1.1 对象

- 任务 k ∈ {assess.state, assess.feedback, assess.relation, policy.judge}（Mixed 臂另加 reply）。
- 任务 k 有源家族 f，家族 f 下有派生视图（行）i。
- 行损失 ℓ_i 是行内被监督 token 的平均 NLL（token_mean）。field_group 只作消融：决策、内容、形式三组的组均值等权平均。

目标：

  L = Σ_k λ_k · E_{f∼U(F_k)} E_{i∼U(f)} [ℓ_i] = Σ_i c_i ℓ_i，其中 c_i = λ_k / (Λ · F_k · n_kf)，Λ = Σ_k λ_k。

对照 C-pool 是普通的 token 汇总：c_i = T_i / Σ_j T_j，T_i 为行 i 的监督 token 数。

### 1.2 F09 的三个缺陷与修正

1. **长度加权。** 旧 G-task 先对 token 求和再除以 step 内的总数，行权重于是与 T_i 成正比。在真实的 337 行上，行权重与 token 数的相关系数为 0.90；任务份额为 relation 2.4%、policy 51.6%。C-cap 的 c_i 不含 T_i，四个任务各占 25%。
2. **跨 step 归一化。** 旧做法除以“本 step 内”的总量，同一行的权重于是随打包方式变化：跨 epoch 的权重比 p50 为 1.66，max 为 10.6×。C-cap 的 step loss 为 S · Σ_{i∈step} c_i ℓ_i，c_i 是常数。由于每行每 epoch 恰好被采样一次，epoch 梯度之和等于 Σ_i c_i ∇ℓ_i，与打包方式无关。测试 `test_step_gradient_is_sum_of_task_gradients_and_epoch_mean_is_packing_free` 用两种打包方式验证了这一点。
3. **双重平衡。** 不做重复采样（每行每 epoch 一次），也不再额外加权；家族等权只通过 c_i 体现一次。

### 1.3 记录与解释

- 每个任务记录：更新次数、目标 token、目标系数 c、家族数、实际步数。
- 梯度：用累计梯度差分得到精确的逐任务梯度 g_k，并记录 cos(g_j, g_k)。
- 三者分开解释：目标系数（λ、c）是设计；损失数值是观测；梯度贡献 ‖c·∇ℓ‖ 是结果。

### 1.4 F10：计划级 Change/Keep

- 一条边 (s → s′, a) 被拆成两个普通的 policy.judge 端点，用标准监督：
  - change：FITS(a | s) ≠ FITS(a | s′)。
  - keep：两端相同。
- Keep 只要求判断相同，不要求分值或回复文字相等。
- group/对比 loss 关闭，因为现有 6 条边（3 change、3 keep）不足以学习组结构。
- 度量要求两端都对，并记录方向性改变。

## 2. 依赖与条件（B6，`dependency.py` d2）

### 2.1 对象分离

| 符号 | 含义 | 运行时载体 | 监督来源（v0.2/v3） |
|---|---|---|---|
| z | 有据用户状态（命题 p，带出处） | a3 CLAIM / notes S# | state_attribution、X1_state |
| D(p, a) | 状态与行动的依赖：needs / limits / supports / shapes / irrelevant / unknown | DEP 行 | plan.dependency（needs 为 0） |
| C(p, a) | 前提状态：satisfied / violated / unknown | DEP 行的状态位 | violated_pids（61 个中只有 17 个指向用户约束）；satisfied 为 0 |
| Y(a) | 当前情境下可接受：yes / no / conditional | FITS | plan.acceptability |
| H | 最终实际帮助质量 | Generator 输出 | 只有 A 盲评可以给出（D-6） |

### 2.2 d2 的定义

- 交互特征：z_pac = [p⊙a, p⊙c, a⊙c, p, a, c]。
- 两个头：D 头 r = W_D z_pac，C 头 k = W_C z_pac。
- 违反概率：q_j = P(needs ∪ limits | p_j, a, c) · P(violated | p_j, a, c)。
- 可接受概率：P(Y=1) = σ(base(a, c) + Σ_j Σ_K P(K | p_j) s_K) · Π_j (1 − q_j)。

### 2.3 性质（均有测试）

- **P1（违反不可抵消）。** P(Y=1) ≤ 1 − q_j 对任意 j 成立。q_j → 1 时 P → 0，无论 supports 的权重多大。测试 `test_violated_necessary_condition_cannot_be_offset_by_supports`：supports 权重为 50 时，加入一个“limits ∧ violated”命题后 P < 1e-5（下界来自 q 的 clamp）。
- **P2（单调）。** ∂P/∂P(violated_j) = −σ(·) · P(nec_j) · Π_{i≠j}(1 − q_i) ≤ 0。测试 `test_gate_is_monotone_in_violation_probability`。
- **P3（情境依赖）。** D、C 两个头都读取 c。d1 的关系头不读取 c：同一 (p, a) 在不同情境下，d1 的输出相同。测试 `test_d2_reads_the_context_and_d1_cannot`。
- **P4（重复不变）。** dedupe_props 去掉重复命题后，评分不变。d1 的 soft sum 会随重复次数改变。测试 `test_duplicates_change_d1_but_dedupe_removes_them`。
- **P5（mask 无梯度）。** 被 mask 的 D/C/Y 标签梯度恰为 0。数据中 needs 没有标签，所以 needs 头不可识别。测试 `test_masked_labels_carry_no_gradient_and_needs_has_no_label_here`。
- **unknown ≠ 0.5。** unknown 是一个类别，不是负例，也不按概率 0.5 处理。Y=unknown 不进入 BCE 的分母。

### 2.4 反例（d1 的缺陷）

- **软加和抵消违反。** d1 中足够多的 supports 可以把已违反的必要条件抵消掉。测试 `test_d1_soft_sum_lets_supports_offset_a_violation`。
- **重复命题改变评分。** 见 P4。
- **不读取情境。** 见 P3。
- **prerequisite 槽位没有监督来源。** 编译器的 needs 计数为 0。

### 2.5 C 标签的一个依赖关系（须披露）

- X2 CV 中，limits 边的 C 标签规则是：pid ∈ violated_pids 记为 violated；y=1 记为 satisfied（依据是 gate 的逻辑：被接受的计划不可能违反必要前提）。satisfied 标签因此部分来自 Y。
- 当前数据中 limits ∧ y=1 的样本数为 0，所以 satisfied 标签数为 0，这条规则实际没有生效。
- 数据一旦补充，satisfied 应当由 A 独立标注，不能由 Y 推出，否则 C 头在评测中会泄露 Y。

### 2.6 公平对照（同一份证据、同一个 TF-IDF、同一优化器、epoch、wd、种子、分组 10 折）

| 臂 | 形式 | 作用 |
|---|---|---|
| plan_only | w·x(a) | 表面可分性：只看计划文本 |
| direct | w·[x(a), x(c)] | d1 的 Direct |
| interaction | w·[x(a), x(c), x(a)⊙x(c)] | 有情境–行动交互的普通方法 |
| joint | + mean x(p)、x(a)⊙mean x(p) | 状态与计划的普通联合模型 |
| flat_aux | joint + 平铺的 D 辅助头 | 相同 D 标签作为辅助监督，D 不进入 y |
| d1 / d1_noD | DependencyScorer | 旧候选，有 / 无 D 监督 |
| d2 / d2_noDC | ConditionScorer | 依赖与条件候选，有 / 无 D、C 监督 |
| relation_oracle | 用金标 D/C 做逻辑回归 | 不是模型：度量标签本身编码了多少 Y（D→Y 捷径） |
| 强 LLM 提示 | — | 需要模型调用，见申请 D1，本轮 NOT_RUN |

**否证条件。** 满足以下任一条件，d2 机制就没有证据：
- 在同样的监督下，d2 不优于 joint、flat_aux 或 interaction（AUC 差值的家族 bootstrap CI 跨 0）；
- relation_oracle 接近 1，此时数据中的 Y 由 D 决定，任何差异都不可识别。

## 3. X2 v0.2 CPU 结果

<!-- X2_RESULTS_MATH -->
