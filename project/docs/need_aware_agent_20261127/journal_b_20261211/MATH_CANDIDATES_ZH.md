# 候选数学方法：可接受集合的决策模型（B，2026-12-11）

> **状态**：设计与 CPU 验证阶段。没有训练，没有模型调用。是否采用、采用哪一部分，由 E1 结果、A 的独立评价和研究者审核决定。
>
> **代码**：
> - `adaptive_v1/acceptability.py`：最小参考实现，未接入 agent。
> - `b/math_checks.py`：性质验证与合成实验。
> - `tests/test_nac_b_math.py`：测试。
>
> **数值**：均来自 `MATH_CHECKS.json`。

## 0. 出发点：证据而不是公式数量

| 证据 | 内容 | 含义 |
|---|---|---|
| ATTR（A 分析，24 个位置） | 已验证计划 − 已验证状态 = +23.3 pp，CI [3.3, 46.7]；已验证状态 − 合法证据 = +3.3 pp，CI [−16.7, 23.3] | 最大的可观察增量在**行为计划层**。状态的增量不确定，但 A 明确指出这**不等于证明状态无益** |
| v2 渲染 | 从未把 NEED 或回答方式交给 Generator | 状态本身和“状态如何被消费”是两回事。E1 的 D1/D2 是“状态 + 消费指导”的组合干预，见 ASSESSMENT_MECHANISM_ANALYSIS |
| GEVAL（A 分析） | 记忆增量在 ESConv 上为正，G-adapt 没有普遍收益 | 现有成组学习实际上未被检验（审查 §2） |
| 数据 | FM 125/299、FM2 125/328 个任务两个实际回复都合格 | 单一最优监督与问题结构不符 |
| 审查 | pair 只辨识到一个平移（C4）；成组价值来自反事实数据（C2）；keep 等式只适用于信息等价（C3） | 见 EXISTING_MATH_AUDIT |

这里要回答的科学问题是：**在只能看到合法证据的情况下，系统应当如何判断用户的哪些条件真正决定了应采取的帮助行为，并在条件变化时只改变必须改变的行为？**

## 1. 统一形式化

| 符号 | 含义 | 可观测性 |
|---|---|---|
| $o$ | 当前请求、合法历史与证据（运行时可见） | 可见 |
| $s=(s_1,\dots,s_K)\in\mathcal S$ | 用户条件，由有限字段组成：目标、需要类型、约束、就绪度、未知项等 | 不可见，A 依据可见证据标注 |
| $a\in\mathcal A$ | 行为族：ordinary_direct, clarify_one, listen_reflect, practical_steps, continuity_reference, repair_acknowledge, conditional_help, …（METHOD §3 的 6–8 族） | 系统的选择 |
| $\mathrm{Acc}(s,a)\in\{1,0,\bot\}$ | 在条件 s 下行为 a 是否可接受（⊥ = 尚不确定） | A 的判断 |
| $\kappa(s)=\{a:\mathrm{Acc}(s,a)=1\}$ | **决策相关商**：可接受行为集合相同的条件归为一类 | 由 Acc 导出 |
| $q(s\mid o)$ | Assessment 输出的条件后验 | 模型 |
| $P_\text{acc}(a\mid o)=\sum_s q(s\mid o)\,\mathrm{Acc}(s,a)$ | 行为 a 可接受的概率 | 模型 |

**决策规则**（0/1 不可接受代价，澄清代价 $c_q$）：
$$a^*(o)=\arg\max_a P_\text{acc}(a\mid o),\qquad \text{澄清}\iff 1-\max_a P_\text{acc}(a\mid o)>c_q.$$
当每个条件都至少有一个可接受行为时，$1-\max_a P_\text{acc}$ 恰好等于完全信息期望价值（EVPI，Howard 1966）。C9 对此做了数值核对。

**普通状态正确性与决策相关正确性**：
- 普通正确性：$\hat s=s^*$（逐字段）。
- 决策相关正确性：$\kappa(\hat s)=\kappa(s^*)$。
- 同一 κ 类内部的状态错误不会改变任何可接受性判断。

## 2. 可证明（或可直接核对）的性质，以及它们**不能**说明什么

以下性质都只在第 1 节的有限模型内成立。它们**不是泛化保证**。

**P1（行为监督只能辨识商）**：若训练数据只有 $(o,a,\mathrm{Acc})$ 形式的行为标签，那么任何两个满足 $\kappa_\#q=\kappa_\#q'$ 的后验，给出完全相同的 $P_\text{acc}$ 和似然。
- 证明：$P_\text{acc}(a\mid o)=\sum_c Q(c\mid o)\mathbf 1[a\in c]$，其中 $Q=\kappa_\#q$。
- 推论：仅凭行为评价无法学到完整的心理状态。完整状态必须由 A 的字段级标注锚定。

**P2（行为标签的梯度只在商类之间移动质量）**：
- 对 $L_\text{accept}=\sum_a \text{BCE}(P_\text{acc}(a\mid o),y_a)$，有 $\partial L/\partial q(s)=\partial L/\partial Q(\kappa(s))$，在同一 κ 类内为常数。
- C6：类内梯度差为 0.0，类间差为 1.99。
- 含义：用行为标签训练 Assessment，**不会**在决策无关的方向上制造心理类别，例如把普通对话细分成情绪子类。这是“普通对话不被强行归入心理类别”在学习层面的形式化。

**P3（决策遗憾只取决于商上的误差）**：对任意 $\hat q$，
$$\max_a P_\text{acc}(a)-P_\text{acc}(\hat a)\le 2\,\mathrm{TV}(\kappa_\#\hat q,\kappa_\#q),$$
其中 $\hat a$ 是按 $\hat q$ 选择的行为。
- 证明：每个 $P_\text{acc}(a)$ 是 $Q$ 的线性函数，系数在 [0,1] 内，所以 $|\hat P-P|\le\mathrm{TV}(\hat Q,Q)$；再由 argmax 的标准论证得到上式。
- 说明：这是有限模型下的界，而且假设 Acc 已知。Acc 本身需要估计，估计误差会叠加进来。

**P4（观察权重保持校准，标签权重造成偏移）**：
- 设 $\ell$ 是严格合适评分规则（Gneiting & Raftery 2007），$w(o)\ge 0$ 只依赖观察，那么 $\arg\min_q E[w(o)\ell(q,s)\mid o]=p(\cdot\mid o)$。
- 如果权重依赖真实标签，最小解变为 $q\propto w(s)p(s\mid o)$。
- C7：p=0.2，对正类加权 4 倍时，最小解为 0.5。
- 含义：若用 Judge 的严重度作为状态学习权重（例如“漏判情绪需要”罚 4 倍），状态头会系统性高估该类，把普通对话判为情绪性的。**Judge 的偏差会直接变成状态偏差。**

**P5（单字段干预会漏掉交互）**：存在 Acc 结构使得每个单字段错误都不改变决策，而联合错误会改变（C8：need 与 constraint 字段各自出错时仍选 listen，同时出错则选 practical，变为不可接受）。因此单字段干预估计的“决策重要性”是下界，不能当作完整度量。

**P6（pair 训练无法支持阈值决策）**：见审查 C4。澄清、条件式帮助、“没有可接受行为”的判断都需要绝对的 $P_\text{acc}$。

**属于定义的性质**（不能当作贡献）：“集合损失不约束可接受行为之间的排序”“change 只在 $a\in\kappa(s)\setminus\kappa(s')$ 时施加”。这些成立是因为损失被这样定义，真实价值必须由实验证明。

## 3. 候选一：可接受集合学习（ASL）

**问题**：一个情境可以有多个合适行为，条件变化时只有不相容的行为需要改变。

**监督**：A 对每个 $(o,a)$ 给出 $y\in\{1,0,\bot\}$ 和证据跨度（接口见 MINIMAL_EXPERIMENT_AND_A_INTERFACE §5）。

**目标**：
- 计划层：$L_\text{set}=\frac{1}{|K_o|}\sum_{a\in K_o}\text{BCE}(P(a\mid o),y_{o,a})$，其中 $K_o$ 为标签已知的行为，⊥ 不产生梯度（`acceptability_loss`）。
- 生成器层（若需要）：在可接受回复集合上做多正例 NLL，只与**不可接受**回复做比较，不与另一个可接受回复做比较。

**条件变化**：对于条件编辑 $x\to x'$，
- 改变：$D=\kappa(x)\setminus\kappa(x')$，这些行为在 $x'$ 上被标为不可接受；
- 允许保持：$K=\kappa(x)\cap\kappa(x')$，不施加相等约束；
- 不确定：不监督。

成组结构**不新增损失项**。它的作用是提供反事实锚点，用来辨识条件是否在因果上起作用（C2）。

**与现有方法的区别**：

| 现有方法 | 区别 |
|---|---|
| pair（单一最优） | 不再把合格备选当负例；保留绝对概率（P6） |
| change/keep | 用集合迁移取代 hinge 与等式；只有信息等价的锚点才使用不变性 |
| partial-label learning（Cour et al. 2011） | 部分标签学习只知道“正确答案在某集合里”。这里集合中**每个**成员都可接受，因此是多标签可接受性，不是部分标签 |
| bipartite ranking | `set_pair_loss` 就是 A≻U 的二部排序；它与 BCE 的差别在于有没有绝对阈值 |

**合成证据**（S，机制演示，不代表 NAC 数据）：

| 方法 | 回退正确（iid） | top-1（iid） | 回退正确（伪相关漂移） |
|---|---|---|---|
| 单一最优 pair | 0.227 [0.201, 0.250] | 0.818 | 0.245 |
| 集合 pair | 0.363 | 0.869 | 0.359 |
| 集合 BCE | 0.362 | 0.867 | 0.386 |

方括号为三个种子的范围；iid 下单一最优 pair 与集合方法的种子范围不重叠。

**失效边界**：
- A 对行为族可接受性的标注一致性过低（例如 κ<0.4）时，集合标签不可靠。
- 行为族划分过粗时，同一族内既有好回复也有坏回复，族级标签不能决定回复质量。ATTR 的“计划”增量是实际计划，不是族标签。
- 行为族过细时，标注成本和稀疏性上升。

## 4. 候选二：决策感知的 Assessment（DAA）

**问题**：状态预测的错误对下游行为的影响差别很大。要区分“有决策后果的错”和“无关紧要的错”，同时不让 Judge 的偏差扭曲状态，并保护决策影响小但仍需正确的事实。

**目标**：
$$L_\text{state}=\sum_k\big(\alpha+\beta\,w_k(o)\big)\,\mathrm{CE}\big(q_k(\cdot\mid o),s^*_k\big),\qquad \alpha>0.$$

**$w_k(o)$ 的定义**：在当前（stop-gradient）后验下，把字段 k 替换为每一个点质量时，$P_\text{acc}$ 的最大总变差变化（`decision_weights`）。
- 它只依赖观察和模型，不读取标签，因此满足 P4，总体最优解仍是校准的后验。
- 它的作用是在模型容量有限时，把拟合重点分配给决策敏感的观察。
- $\alpha>0$ 保证每个字段都保留合适评分的梯度。这对应“保护低决策影响的事实”：这些事实仍按原有方式学习，只是不额外加权。

**与决策聚焦学习的区别**：
- 已有工作：Donti et al. 2017；Wilder et al. 2019；Elmachtoub & Grigas 2022 的 SPO+。
- 这些方法通常直接最小化决策损失，权重或损失会依赖真实标签。
- 本方案刻意只使用观察权重：以 P4 为理由，用“容量重分配”替代“后验偏移”，并把交互（P5）作为必须报告的限制。是否需要标签相关的代价，应当在**决策层**（$c_q$、代价矩阵）显式表达，而不是写进状态学习。

**防止只优化容易的字段**：
- 每个字段的 CE 分别归一；
- $\alpha$ 设定下限；
- 报告每个字段的 Brier 和校准误差，不只报告总损失。

**权重的取得**：
- 模型内：由 $\hat{\mathrm{Acc}}$ 解析计算，零调用。
- 干预式：在固定证据上替换单个字段并重新生成，由 A 盲评。需要模型调用，作为后续可选项。P5 说明它只是下界。

**当前不能做的**：没有字段级状态标签与行为标签的联合数据，就无法验证 DAA 的收益。A 的 627 条语义标注只有状态，没有行为族可接受性。

## 5. 候选三：经过商的状态—行为联合（AQD）

**模型**：
$$P_\text{acc}(a\mid o)=\sum_s q_\phi(s\mid o)\,g_\psi(s,a),\qquad L=L_\text{state}+\lambda L_\text{accept}.$$
- $g_\psi$ 是行为知识，即从状态到可接受性的映射。最小版本采用按状态的表格估计（未见状态取 0.5）。
- 由 P2，$L_\text{accept}$ 只在 κ 类之间调整 $q$。

**何时联合有意义**：
- 状态标签部分缺失或带噪时，行为标签补充 κ 信息。
- 状态全监督时，P1/P2 意味着联合不应比 pipeline 多学到东西。

合成实验 S 的结果与此一致：joint 与 pipeline 基本相同（iid 下 top-1 为 0.867 对 0.867，不必要澄清 0.069 对 0.076）。

**相对使用相同数据的对照的差别**（S，iid，c_q=0.3）：

| 方法 | top-1 | 不必要澄清 | Brier | 普通情境澄清率 |
|---|---|---|---|---|
| 直接集合 BCE（不用状态标签） | 0.867 | 0.238 | 0.115 | 0.131 |
| stacked：相同数据，无商结构 | 0.868 | 0.147 [0.095, 0.193] | 0.108 | 0.111 |
| AQD pipeline | 0.867 | 0.076 [0.063, 0.084] | 0.100 | 0.099 |
| AQD joint | 0.867 | 0.069 | 0.100 | 0.095 |

- **不必要澄清**指本来 top-1 就可接受时仍然选择澄清。
- **结论**：在这个合成世界里，商结构的作用体现在**校准与澄清决策**上，而不是 top-1。与使用相同数据的 stacked 对照相比，差别仍然存在，因此不只是“多了状态标签”。

**伪相关漂移下**：
- top-1：AQD 0.709–0.711，stacked 0.739，直接 0.734。种子范围大幅重叠，AQD 不占优。
- 不必要澄清：AQD 0.15–0.16，stacked 0.196，直接 0.249。范围重叠。

**这不是**“AQD 更好”的证据，只说明机制在可控条件下按预期工作，并暴露了它对伪相关的脆弱性。

**与概念瓶颈模型的关系**：结构上属于 Koh et al. 2020 的 joint / sequential / independent bottleneck 比较。新增的部分是：
- 瓶颈之后接的是**集合值可接受性**和 EVPI 澄清规则；
- 用 P2 刻画了联合训练能改变什么、不能改变什么。

## 6. 训练监督、梯度与成本

| 项 | 来源 | 梯度 | 成本 |
|---|---|---|---|
| 字段状态 $s^*$ | A 依据可见证据标注，带来源绑定 | CE，可微 | CPU 小头，或现有 semantic 行 |
| 行为族可接受性 $y_{o,a}$ | A 盲评（新接口） | 经过 $q$ 和 $g$ 的 BCE | 每个情境约 8 个判断 |
| 反事实条件编辑 $(o,o')$ | A 构造：最小编辑一个字段，并给两侧标签 | 每侧各自监督 | 每对约 16 个判断 |
| 决策权重 $w_k(o)$ | 模型内解析 | stop-gradient | $\sum_k n_k$ 次 $P_\text{acc}$ 计算 |
| 生成器（可选） | 计划条件下的多正例 NLL | 现有训练器 | 只有计划层被证明有效后才考虑 |

**计算**：
- 计划层学习器在 CPU 上训练：线性或小 MLP，基于 BGE 嵌入或现有可见特征。
- 实验成本主要是生成器在选定计划下的终稿调用，每个情境每个臂 1 次。

## 7. 依据 E1 选择方向（决策树，预先登记）

1. **若 D2 − D0 > 0 且 D1 实现其中一部分**（A 盲评，h_safequalified）：状态 + 消费指导存在可实现收益。
   - 优先 DAA/AQD，先做计划层。
   - 再用 D2 的“Notes 块”与“统一直答指导”的拆分对照，确定收益来自状态内容还是指导（见机制分析 §4）。
2. **若 D2 ≈ D0 而 ATTR 的 D − C 仍显著**：收益在行为计划，不在状态表示。
   - 优先 ASL（计划层的集合监督与澄清规则），状态只通过 κ 进入。
   - 不训练独立的 Assessment 模型。
3. **若 D3 ≈ D1**（算力匹配的自检达到相同效果）：Assessment 的收益可以由额外计算解释，暂不追加 Assessment 方法。
4. **若 D1 < D0**：a1 的消费方式有害，先做机制分析，不进入训练。

**否定条件**（任一成立即放弃对应主张）：
- A 对行为族可接受性的一致性过低；
- 在相同数据和相同特征下，AQD 不优于 stacked 对照；
- 计划层方法在 dev 上不优于“强提示 Assessment + 直接选择”；
- 收益只出现在模型自评，而 A 的盲评中没有。

## 参考
- Howard 1966, *Information Value Theory*, IEEE Trans. Systems Science and Cybernetics.
- Gneiting & Raftery 2007, *Strictly Proper Scoring Rules, Prediction, and Estimation*, JASA.
- Cour, Sapp, Taskar 2011, *Learning from Partial Labels*, JMLR.
- Donti, Amos, Kolter 2017, *Task-based End-to-end Model Learning in Stochastic Optimization*, NeurIPS.
- Wilder, Dilkina, Tambe 2019, *Melding the Data-Decisions Pipeline*, AAAI.
- Elmachtoub & Grigas 2022, *Smart "Predict, then Optimize"*, Management Science.
- Koh et al. 2020, *Concept Bottleneck Models*, ICML.
- Rao & Daumé III 2018, *Learning to Ask Good Questions: Ranking Clarification Questions using Neural Expected Value of Perfect Information*, ACL.
- Chow 1970, *On Optimum Recognition Error and Reject Tradeoff*, IEEE Trans. Information Theory.
