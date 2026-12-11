# 现有数学方法审查（B，2026-12-11）

> **依据**
> - 代码：`work/journal-b-20261211`，审查起点为 87872b8b，本次新增的审查代码见本目录下的 PR 提交。
> - 源码：`adaptive_v1/policy_loss.py`、`generator_train.py`、`router.py`、`env.py`、`state.py`、`assessment.py`。
> - 方法文档：`adaptive_companion_20261207/METHOD_ZH.md` §4–§6。
> - 实际训练日志：第一轮 `train_runs/G-adapt-b2/out/steps.jsonl`。
> - 实际计划核算：R2_v01、rev17 的 `PLAN_*.json`。
> - A 的独立评价：GEVAL `geval_analysis/SUMMARY.json`、ATTR `attr_analysis/SUMMARY.json`。
> - CPU 验证：`b/math_checks.py` 的输出 `MATH_CHECKS.json`（C1–C9），测试 `tests/test_nac_b_math.py`。
>
> 本次没有模型调用，也没有使用 GPU。凡是“证明”，都只针对下文写明的有限、精确命题；凡是“推断”，都会单独标注。

## 0. 结论摘要

1. **L_change 的第三项不是独立约束。**
   - 它的零集包含前两项的零集（命题 1）。
   - 它只作用于条件对比 $\Delta=d(x)-d(x')$，不作用于条件无关的均值 $\mu$（命题 2）。
   - 单独使用时，它在没有任何偏好反转的情况下也可以为 0（反例 1）。
   - 在生成器的定向形式中，三项对两个锚点 $\delta$ 的梯度始终同号（命题 3），因此只改变权重和优化路径。
2. **在生成器实现中，change 与 keep 形式 2（hinge）没有提供 pair 项之外的约束方向。**
   - 第一轮 G-adapt 中，change 只在 10/79 个含边 step 中非零，占总损失 **0.006%**；keep 占 0.03%，pair 占 2.5%。
   - 因此第一轮 G-adapt 与 G-task 的比较**实际上没有检验成组学习目标**，与 A 的 GEVAL 结果一致（G-adapt−G-task 在 DG 上的 CI 跨 0）。
3. **成组数据的价值在于辨识，不在于额外的损失项。** C2 的反事实锚点实验显示：
   - 同样的锚点作为普通 pair 行，就能区分真实原因和伪相关；
   - 再叠加 change 项，结果不变；
   - 只用 change 项（hinge，margin m）时，锚点一越过 margin 约束就失效，即使 λc=1 也没有辨识出真实原因。
4. **Keep 的等式形式是反事实不变性约束。**
   - 它只适合信息上等价的锚点（等义改写、无关记忆）。
   - 对于“条件变化后原行为仍然可接受”，它要求过强：会惩罚可接受集合内部合理的偏好变化。同时它也过弱：两个锚点一致地错误时，它仍可以为 0（C3）。
5. **pair 损失只能辨识到“每个上下文一个平移”为止（C4）。**
   - 因此无法从 pair 训练的值得出绝对的“可接受”阈值，也无法做澄清或“没有可接受行为”的判断。
   - 数据中多个回复同时合格很常见：FM 有 125/299 个任务两臂都合格，FM2 为 125/328。单一最优标签会把合格的备选当作负例。
6. **family weighting 没有实现家族等权（C5）。**
   - 实现方式是在每个 step、每个 bucket 内先乘 $1/n_f$，再按 token 归一，结果是家族权重与其平均目标长度成正比（400 token 对 50 token 时，份额为 0.889 对 0.111）。
   - bucket 权重 λ 按 step 生效。稀有 bucket 只要出现在某个 step，就拿到完整的 λ：在 R2_v01 的 G-task 中，skill 行占 0.33%、目标份额却是 3.5%；conditioned 为 0.27% 对 2.2%。
   - pooled G-SFT 同样按 step 归一：memory 的 token 份额 7.3%，目标份额 20.1%。
7. **router 的文档与代码不一致。** `calibrate` 的文档写的是选择“通过率 − λ·成本”最大的参数，代码实际按（通过率, −风险, −成本）字典序选择，成本只用于打破平局。
8. **在当前数据下，以下对象无法有效学习：**
   - 成组目标：v0.1 中 change/keep 边为 0；
   - pair 目标：v0.1 只有 3 个 pair；
   - Assessment 的决策相关性：没有字段级的行为监督；
   - router 阈值：dev 样本过小。
   Assessment a1 与状态更新本身没有可学习参数（它们是 prompt 和规则）。

## 1. 实现与文档公式对照

| 项目 | 文档（METHOD_ZH §4–5） | 实现 | 差异 |
|---|---|---|---|
| L_pair（价值模型） | $\text{softplus}(-s\,d)$ | `pair_loss` 相同 | 无 |
| L_pair（生成器） | 同一 prompt 的 mean-token logprob 差 | $\text{softplus}(m-\delta)$，$\delta=\overline{\log p}(c)-\overline{\log p}(r)$ | 多了 margin，长度归一 |
| L_change | $\text{relu}(m-sd(x))+\text{relu}(m+sd(x'))+\eta\,\text{relu}(2m-s(d(x)-d(x')))$ | 一致；生成器用定向形式 | 文档已注明“冗余由消融证实”，本文给出证明 |
| L_keep | $\text{relu}(\lvert d(x)-d(\tilde x)\rvert-\epsilon)^2$ | 形式 1 一致；形式 2 默认 off，可选 hinge / equal | 形式 2 的 hinge 等同于 pair，见 §3 |
| 家族均权 | “每族贡献相同” | 每 step、每 bucket 内 $1/n_f$ 后按 token 归一 | 不等权，见 §5 |
| bucket 权重 | $L_\text{resp}+\alpha L_\text{ground}+\beta L_\text{preserve}+\gamma(\cdot)$ | 按 step 生效 | 实际份额取决于 step 内的共现，见 §5 |
| DPO | 固定参考、序列 logprob | `dpo_loss` 一致 | 无 |
| router calibrate | 最大化通过率 − λ·成本 | 按（通过率, −风险, −成本）字典序 | 不一致，见 §7 |

## 2. Change Loss 第三项

设方向 $s=+1$（不失一般性），记 $u=s\,d(x)$，$v=-s\,d(x')$。

$$L_\text{change}=\underbrace{\text{relu}(m-u)+\text{relu}(m-v)}_{L_{12}}+\eta\,\underbrace{\text{relu}(2m-(u+v))}_{L_3}.$$

**命题 1（蕴含）**：$\{L_{12}=0\}=\{u\ge m,\ v\ge m\}\subseteq\{u+v\ge 2m\}=\{L_3=0\}$。
- 当 margin 约束可同时满足时，对任意 $\eta\ge 0$，$L_\text{change}$ 的零损失解集不变。
- 证明：两个不等式相加即得。
- 反方向不成立：C1 均匀采样 200,000 点，其中 22,362 点满足 $L_3=0$ 但 $L_{12}>0$；“$L_{12}=0$ 而 $L_3>0$”的点数为 0。

**命题 2（只作用于对比）**：令 $d(x)=\mu+\Delta/2$、$d(x')=\mu-\Delta/2$，则 $L_3=\text{relu}(2m-s\Delta)$ 与 $\mu$ 无关，$\partial L_3/\partial\mu\equiv 0$（C1 数值核对：最大绝对值 0.0）。
- 相比之下，前两项合起来等价于 $s\Delta/2\ge m+\lvert\mu\rvert$，同时约束对比 $\Delta$ 和条件无关偏置 $\mu$。
- 因此，当某个锚点违反 margin 时，第三项会把一部分“纠正”从“减小偏置 $\mu$”转移到“增大对比 $\Delta$”。这是优化路径上的差异，不改变可行解集。

**反例 1（第三项单独不保证反转）**：$\mu=5m,\ \Delta=2m$ 时，$d(x)=1.2$，$d(x')=0.8$（m=0.2）。两个锚点偏好同一个动作，$L_3=0$，而 $L_{12}=1.0$。所以第三项不能单独承担“偏好反转”的含义。

**命题 3（生成器定向形式无新方向）**：生成器使用 $\text{relu}(m-\delta_x)+\text{relu}(m-\delta_{x'})+\eta\,\text{relu}(2m-\delta_x-\delta_{x'})$。
- 每一项对 $(\delta_x,\delta_{x'})$ 的次梯度分量都 $\le 0$。下降方向始终是同时增大两个锚点的 $\delta$，与每个锚点自身 pair 项 $\text{softplus}(m-\delta)$ 的方向相同。
- C1：5,000 个随机点中，两个梯度分量异号的点数为 0。
- 由于生成器中 change 边的两个锚点本身就是带 pair 项的 ranked 行，L_change 在约束方向上不增加任何东西，只改变权重，以及第三项在一个锚点已超过 margin 时的“补偿”耦合。

**辨识实验（C2，线性价值模型，LBFGS）**：
- 设置：特征为 c（真实原因）和 z（伪相关）；观察数据中始终 c=z；反事实锚点翻转 c、固定 z；测试点为 c≠z。

| 训练数据 | 测试正确 | $w_c$ / $w_z$（listen−practical） |
|---|---|---|
| 观察 pair | 0/2（平局 d≈−0.0001） | 4.67 / 4.67 |
| 观察 + 反事实锚点作为 pair 行 | 2/2 | 7.70 / 1.46 |
| 上一行 + change 项 | 2/2 | 7.70 / 1.46（相同） |
| 观察 + 仅 change 项（λc=0.1） | 1/2 | 4.81 / 4.66 |
| 观察 + 仅 change 项（λc=1） | 1/2 | 4.79 / 4.72 |

- 结论：能辨识因果的是反事实**数据**。hinge 形式的 change 项一旦让 x′ 越过 margin 就不再提供梯度，没有利用到这部分信息。
- 这说明成组数据的价值在于提供打破伪相关的干预（反事实锚点），而不在于新增损失项。

**第一轮实际训练**（G-adapt-b2，205 step，change 40 / keep 4 条边）：

| 项目 | 数值 |
|---|---|
| 含排序项的 step | 122 |
| 含 change 边的 step | 79，其中 change>0 的只有 10 个（最大 0.397） |
| γ·λc·change 占总损失 | **0.006%** |
| γ·λk·keep 占总损失 | 0.03% |
| γ·pair 占总损失 | 2.5% |

- pair 损失均值 0.61，可以反推出平均 $\delta\approx 0.37>m=0.2$（推断）。
- 原因：chosen 来自训练所用 prompt 下生成的 L1M 回复，rejected 来自另一 prompt（L0）下生成的回复，因此在 G0 处 margin 已经基本满足，hinge 不起作用。
- 结论：第一轮“G-adapt vs G-task”比较的实际差异只有约 2.5% 的 pair 项。A 的 GEVAL 中 G-adapt−G-task 在 DG 上的 CI 跨 0，与此一致。DS A_context 的 −0.222 不可能来自 change/keep 项；它的成因需要另行核查。

## 3. Keep Loss

- **形式 1（同一对文本出现在两个锚点）**：$\text{relu}(\lvert\delta_x-\delta_{\tilde x}\rvert-\epsilon)^2$ 是对动作差值的**反事实不变性**约束（与 counterfactual logit pairing，Garg et al. 2019，以及 counterfactual invariance，Veitch et al. 2021 同类）。它适用的前提是：两个锚点在决策上信息等价，例如等义改写或与当前请求无关的记忆。
- **反例（C3）**：
  - 两锚点上两个动作都可接受，用户条件使偏好合理地从“直接回答”移向“澄清”（$d=1.0\to-0.5$）。等式 keep 的损失为 1.96，而这时没有违反任何可接受性事实；按集合语义的 keep 损失为 0。
  - 两锚点一致地把更优动作排在后面（$d=-1,-1$）时，等式 keep 的损失为 0。所以它是一致性约束，不是正确性约束。
- **形式 2 的 hinge**（每个锚点让自己的正确回复以 margin 胜出）：与该锚点的 pair 项方向相同，只是重复加权。形式 2 的 equal 不适用，因为不同正例文本的 logprob 没有共同尺度（README §9 已注明）。
- **建议**：区分两类 keep。
  - **不变性 keep**：信息等价时可以使用等式。
  - **持续性 keep**：条件变了但原行为仍可接受。只要求在新锚点上它仍属于可接受集合，且高于不可接受行为；不要求差值相等。这就是“在每个锚点上做可接受集合监督”，不需要新的成组损失项（见 MATH_CANDIDATES §3）。

## 4. Pair Loss 与单一最优标签

- **平移不变（C4）**：对任意 $g(o)$，$V(o,a)+g(o)$ 的所有 pair 损失不变（数值核对：285.046368438 = 285.046368438），但“V>0 的比例”从 0.535 变为 0.605。
  - 因此 pair 训练无法给出绝对可接受性。基于阈值的“澄清 / 没有可接受行为 / 条件式帮助”决策都缺少辨识依据。
  - router 的 $Q_l,R_l$ 使用逐层 logistic，属于绝对量，不受此限。
- **多可接受是常态**：在 B 临时评审的 fit 数据中（每个任务 L0 与 L1M 两臂）：

  | 数据 | 两臂都合格 | 混合 | 都不合格 |
  |---|---|---|---|
  | FM | 125/299 | 122 | 52 |
  | FM2 | 125/328 | 161 | 40 |

  单一最优标签（chosen 之外全部记为 rejected）会对合格的备选施加错误约束。合成实验 S 中，单一最优 pair 的回退正确率（top-2 可接受）为 0.227，集合监督为 0.36–0.37；iid 下 top-1 为 0.818 对 0.867–0.869。三个种子的范围不重叠。这只是机制演示，不代表 NAC 数据上的结论。

## 5. Family weighting 与 bucket 份额

**实现**（`step_coefficients`）：在 step 内、bucket b 内，行 i 的 NLL 系数为 $\lambda_b\,w_i/\sum_j w_j T_j$，其中 $w_i=1/n_{f(i)}$，$T_j$ 为目标 token 数。

- **家族份额**：家族 f 的梯度份额（每 token 损失相等时）$\propto \frac{1}{n_f}\sum_{i\in f}T_i=\bar T_f$，即与其平均目标长度成正比，而不是相等。C5：$\bar T=400$ 与 $\bar T=50$ 的两个家族，份额为 0.889 / 0.111。
- **bucket 份额**：每个 step 内各 bucket 独立归一，因此 bucket b 在一个 epoch 中的份额 $\approx\lambda_b\times(\text{b 出现的 step 数})$，与 b 的行数无关。C5：16 行的 step 中，1 行 skill 得到该 step 50% 的权重。

  | 计划 | 行份额 → 目标份额 |
  |---|---|
  | R2_v01 G-task | skill 0.33% → 3.5%；conditioned 0.27% → 2.2%；reply 19.8% → 68.9% |
  | rev17 G-task | conditioned 22.9% token → 39.9% 目标 |

- **pooled G-SFT 也按 step 归一**：每个 step 权重相等，而不是全局 token 平均。memory 的 token 份额 7.3%，目标份额 20.1%。
- **家族口径**：A 指出 531 个 legacy family id 对应 530 个来源连通分量。按 legacy id 加权会让其中一个分量得到双倍权重。

**精确的家族等权替代（建议，未实现为默认）**：设 epoch 内 bucket b 有 $F_b$ 个家族，家族 f 在 b 中的目标总 token 为 $T_{b,f}$，行系数取
$$c_i=\frac{\lambda_b}{F_b\,T_{b,f(i)}}\quad(\text{不再除以 step 内的分母}).$$
这样 epoch 目标恰好等于 $\sum_b\lambda_b\cdot\frac{1}{F_b}\sum_f \bar\ell_{b,f}$，其中 $\bar\ell_{b,f}$ 是家族 f 的 token 平均损失。家族严格等权，bucket 份额严格由 λ 决定，且与 packing 和种子无关。

注意：
- 这会改变已封存方法的身份，只能作为新命名的方法或消融，并且需要在 dev 上核对梯度尺度（学习率）。
- 家族单位应改为 A 的来源连通分量。

## 6. 冗余约束与只改变梯度权重的项

| 项 | 与已有项的关系 | 是否改变最优解集 |
|---|---|---|
| change 第三项 | 被前两项蕴含（命题 1） | 在可行情形下不改变；不可行、有正则或有竞争目标时，改变 $\mu/\Delta$ 之间的取舍 |
| change 前两项（生成器） | 与锚点上的 pair 项同向 | 不改变约束方向，只叠加 hinge 权重 |
| keep 形式 2 hinge | 与 pair 项同向 | 只重复加权 |
| keep 形式 1 | 新的等式约束 | 改变：加入不变性；适用范围见 §3 |
| bucket λ 与 family weighting | 按 step 实现 | 改变各数据源的有效权重，与文档的含义不同 |

## 7. PM 价值、router 与 RL 环境

- **PathValue**：每个级别各自拟合独立的 logistic $Q_l,R_l$。增量价值 $Q_{l'}-Q_l$ 是两个独立模型之差，没有利用同一任务在多个级别上的配对结果，方差较大。配对或分组的增量模型属于 `policy_loss` 一侧，尚未用于 router。
- **calibrate**：文档写的是“最大化通过率 − λ_report·成本”，代码按（通过率, −风险, −成本）字典序选择。λ 只在 `select` 内部起作用，外层选择不考虑成本，会偏向更深的级别。修复属于新的方法身份，先记录、不改。
- **历史结果**：policy CPU v1 中，学习策略与始终 L1M 基本相同（0.651 对 0.652），oracle 为 0.775。可实现的路由收益空间尚未被学习方法利用。
- **RL 环境**（env.py）：DP/greedy 是事后上限，只有 fixed/bc/ppo 可部署。只有终局反馈，没有真实的用户状态转移。第一篇期刊不需要 RL（与研究者指令一致）。

## 8. 哪些参数有可辨识的监督

| 组件 | 可学习参数 | 现有监督 | 可辨识性 |
|---|---|---|---|
| Generator LoRA | 是 | NLL：v0.1 共 1508 行 / 530 个分量 | 可辨识；份额由 §5 的实现决定 |
| Generator pair | 共享 LoRA | v0.1：3 个 pair；第一轮 311 个 | v0.1 几乎为空；第一轮 hinge 基本不起作用 |
| change / keep | 共享 LoRA | v0.1：0 条边；第一轮 40 / 4 条 | v0.1 无法学习；第一轮实际未起作用 |
| Assessment a1 | 无（prompt） | — | 当前没有可学习对象；字段级的决策监督为 0 |
| 状态更新 v2 | 无（规则） | — | — |
| router $Q_l,R_l$ | logistic | FM 299×2、FM2 328×2、skill6 18×6 | 逐层可辨识；增量方差大；阈值 dev 太小 |
| 价值模型（CPU） | 线性或 MLP | 从 pair / 组构造 | 只辨识到一个平移（C4） |

## 9. 对后续方法的含义

1. 不要把“G-adapt 已有成组损失”当作数学贡献。成组学习还没有被真正检验，而且在当前实现下，它与 pair 学习的差别只是加权。
2. 成组数据应当作为**反事实辨识数据**使用（每个锚点各自监督，按条件编辑配对），而不是叠加更多 hinge 项。
3. 需要绝对可接受性（集合标签加校准概率），才能支持澄清、条件式帮助和“允许保持”的决策。
4. 任何新的训练比较都要先修正家族和 bucket 的权重口径，或者明确报告实际份额，否则方法差异会与权重差异混在一起。
5. 详细的候选设计见 `MATH_CANDIDATES_ZH.md`，最小实验见 `MINIMAL_EXPERIMENT_AND_A_INTERFACE_ZH.md`。

## 参考
- Garg et al. 2019, *Counterfactual Fairness in Text Classification through Robustness*, AIES.
- Veitch et al. 2021, *Counterfactual Invariance to Spurious Correlations*, NeurIPS.
- Kaushik, Hovy, Lipton 2020, *Learning the Difference that Makes a Difference with Counterfactually-Augmented Data*, ICLR.
- Rafailov et al. 2023, *Direct Preference Optimization*, NeurIPS.
