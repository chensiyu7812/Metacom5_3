# 数学问题与先行研究核查

核查日期：2026-12-11。结论先行：**按决策影响学习状态、多种可接受行动、增量修订、选择性预测、反事实记忆使用均已有重要先例。当前没有已证明的新数学创新。** 候选贡献须在可观察监督、具体学习机制及独立实验上超出这些方法。换术语、把几个常用损失相加、普通 JSON SFT 或模块接线均不足以建立新颖性。

本轮以原论文的方法段、定义、公式及实验协议为依据；矩阵共 18 项原始研究；其中 17 份 PDF 下载成功，另 1 项为出版社索引方法段。下载原文 hash 见 [文献来源收据](LITERATURE_SOURCE_RECEIPT.json)。没有运行作者模型。ESCA 出版社直接下载被 BotStopper 拒绝，但出版社索引中的方法第 4–5 页可读，已核对式 (1)–(12)；不伪造 PDF hash。代码实现与论文定义分开记录。

## 数学定义与任务差异矩阵

记本任务合法可见前缀为 (x)，源支持状态为 (s)，候选计划为 (a)，最终回复为 (y)。可接受标签不是用户真实效用；未知不是错误标签；当前有限候选池不穷尽所有合理行动。

|研究与原始输入→输出|原数学对象／损失与监督|理论性质、实验及与本任务的差异|复用／新增判断|
|---|---|---|---|
|[SPO / SPO+，Elmachtoub & Grigas](https://arxiv.org/abs/1710.08005)：特征→成本向量→可行优化解|已知可行集 (S)、真实训练成本 (c)，(w^*(c)=\arg\min_{w\in S}c^Tw)。决策后悔而非预测 MSE；见下式|凸替代、一致性需论文假设；最短路与组合投资。我们没有可验证的完整真实成本向量，AI 计划标签不能直接充当用户效用|成熟 DFL；直接声称“下游影响加权”新颖不成立|
|[Wilder et al., AAAI 2019](https://arxiv.org/abs/1809.05504)：特征→未知优化参数→离散决策|最大化真实参数下的 (f(x^*(\hat\theta),\theta))；对连续松弛解经 KKT 求导，线性情形平滑，亦研究单调次模目标|梯度与近似性质依赖目标、约束及局部最优假设；匹配、预算分配等任务。自由文本计划没有现成可微优化器或真效用|可借鉴训练目标，不能直接迁移其保证|
|[Young et al., POMDP dialogue survey, 2013](https://mi.eng.cam.ac.uk/~sjy/papers/ygtw13.pdf)：观测／动作历史→belief→策略|Bayes belief 更新；策略优化累计期望奖励，见下式。需转移、观测及奖励模型或其估计|Markov 等假设下 belief 是充分统计；任务型语音对话、模拟器及在线策略评价。心理需求非离散可直接观测真状态；固定回放不提供新行动后的真实转移|成熟建模框架；当前数据不足以训练／验证完整 POMDP|
|[SOM-DST, ACL 2020](https://aclanthology.org/2020.acl-main.53/)：上一状态＋邻近对话→槽操作／新值|CARRYOVER、DELETE、DONTCARE、UPDATE；只生成 UPDATE 值。(L=L_{opr}+L_{dom}+L_{svg})，分别操作／域 CE 和值 token NLL|MultiWOZ 2.0/2.1 joint goal accuracy、速度及操作消融；无跨开放状态最优性保证。我们的局部例外、来源归属、保持未知比固定槽复杂|“只改变化状态／保留旧值”已解决核心形式；属于领域适配|
|[Cour et al., JMLR 2011](https://jmlr.org/papers/v12/cour11a.html)：样本＋含真类的候选标签集→单类预测|CLPL：(\psi(|Y|^{-1}\sum_{a\in Y}g_a(x))+\sum_{a\notin Y}\psi(-g_a(x)))。候选集中**只有一个真实标签**|凸替代及 ambiguity degree 条件下界／一致性；人脸与电视剧人物识别。我们的多个行动可以同时真正可接受，不是在其中找唯一真标签|不能把 partial-label 论文直接当多合理行为的完整解法；多标签学习更接近|
|[Posterior Regularization, JMLR 2010](https://www.jmlr.org/papers/v11/ganchev10a.html)：未标注数据＋矩约束→受约束后验|最小化负对数似然加 (\min_{q\in Q}KL(q\|p_\theta))，(Q=\{q:E_q[\phi]\le b\})；交替后验投影和参数更新|适当凸约束可处理投影；词性、对齐等弱监督。期望约束不保证每条生成回复满足硬条件；我们的约束需先被可靠标注|成熟约束学习；“把规则加入损失”本身不新|
|[CRM / POEM, ICML 2015](https://proceedings.mlr.press/v37/swaminathan15.html)：日志 ((x_i,a_i,\delta_i,p_i))→新随机策略|截断 IPS 风险加经验方差项，见下式；需要记录行为概率及所选行为的损失|有界损失、支持覆盖与复杂度条件下经验 Bernstein 风险界；日志多标签任务。感谢、试过、后续原话没有 propensity，亦不是新策略的反事实结果|不能将 ESConv 后续话语或 AI 对比冒称 CRM／因果学习|
|[IRM, 2019](https://arxiv.org/abs/1907.02893)：多个训练环境→共享表示／分类器|所有环境同一最优分类器的双层约束；IRMv1 用各环境风险加 dummy classifier 梯度惩罚|线性／环境丰富性等条件下可讨论识别；Colored MNIST 等环境转移实验。不是所有输入变化都该输出相同动作，也不保证任意 OOD 泛化|不变性成熟；Change/Keep 必须先区分语义相关与无关改变|
|[Contrast Sets, Findings EMNLP 2020](https://aclanthology.org/2020.findings-emnlp.117/)：原测试样本＋人工局部语义编辑→局部评测集|围绕决策边界构造有意义变体并标注；核心是评价方法，不是新训练损失|多项 NLP 基准上的原样本／局部变体对比；不提供普遍因果定理。我们的条件编辑需证明旧行动不相容或仍适切，不能把任何编辑都标必改|领域适配；局部变体与一致性测量并非首次提出|
|[SelectiveNet, ICML 2019](https://proceedings.mlr.press/v97/geifman19a.html)：样本→预测与选择／弃答|选择风险 (E[\ell g]/E[g])，coverage 约束，加辅助预测头；见下式。需要标签及独立覆盖校准|图像分类和回归，risk–coverage；训练覆盖不等于测试覆盖。决策相关未知可能需要有界行动或澄清，不能一律拒答|可直接复用风险覆盖评价；本轮没有概率预测，不能编造 ECE/Brier|
|[Value Equivalence, NeurIPS 2020](https://arxiv.org/abs/2011.03506)：转移／奖励数据→决策充分模型|对指定策略集与值函数集，(T_\pi v=\tilde T_\pi v)；以 Bellman 更新差学习模型|等价类随策略／函数集合扩大而缩小；闭包／span 条件下可保持规划结果；网格及控制任务。我们没有完整转移奖励，行动可接受等价并非 Bellman 等价|“只保留影响决策的信息”有直接数学先例；新任务定义需另证|

|[Concept Bottleneck Models, ICML 2020](https://proceedings.mlr.press/v119/koh20a.html)：输入→概念→任务输出|训练三元组 (x,c,y)；独立训练概念／任务头、先概念再用预测概念训练任务头，或联合 (L_y(f(g(x)),y)+λΣ_j L_{c_j}(g_j(x),c_j))|膝关节分级、鸟类识别，比较任务／概念准确率及概念纠正；纠正的是模型中间量，不是现实概念的因果干预。标签对齐决定干预解释|状态→行为及 gold 状态替换已有直接形式；联合／分步训练应成为竞争基线，不能单凭该结构主张新颖|
|[Strictly Proper Scoring Rules, Gneiting & Raftery 2007](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf)：概率预测＋实际观测→评分|正向评分 (E_Q S(Q,Y)≥E_Q S(P,Y))，严格性要求等号仅在 (P=Q)；log score 对应 NLL，Brier 是另一成熟选择|理论以概率空间、可积性及相应凸性条件刻画 propriety；含天气概率预报案例。总体期望最优不等于有限神经模型自动校准|若权重仅依赖观察 x 且严格为正，逐点最优不变；学习权重、模型错设、零权区域另需证明，不能以一句“CE proper”保证 DAA 校准|
|[Rao & Daumé, ACL 2018](https://aclanthology.org/P18-1255/)：帖子＋候选问题／回答→问题排序|原文式 (1) 为 (Σ_a P(a\mid p,q)U(p+a))；回答表示按相似度训练，效用头用原配对为正、检索配对为负的二元监督，两目标联合；是可能含噪的代理|约 77k StackExchange 三元组、三领域与 500 专家标注样本；比较问题排序。论文称 EVPI，但实现对候选回答建模，不等于一次问答揭示全部潜在状态；没有真实帮助最优性保证|决策相关澄清已有先例；需真实回答分布和问答成本，不能把全状态完美信息上界当可执行澄清价值|

### 关键公式核对

SPO 的真实决策损失与其凸替代为：

\[
 L_{SPO}(\hat c,c)=c^Tw^*(\hat c)-c^Tw^*(c),\qquad
 L_{SPO+}=\max_{w\in S}(c-2\hat c)^Tw+2\hat c^Tw^*(c)-c^Tw^*(c).
\]

一个次梯度是 (2[w^*(c)-w^*(2\hat c-c)])，不是遗漏系数 2 的版本。它依赖能调用优化器和真实成本；不是给语义错误任意乘权重就得到同一理论。

POMDP 的递推为 (b_{t+1}(s')\propto O(o_{t+1}\mid s',a_t)\sum_sT(s'\mid s,a_t)b_t(s))，策略优化 (E_\pi\sum_t\gamma^t r_t)。本轮 source-supported/unknown 标签只描述证据状态，没有估出 (O,T,r)。

CRM 的 (u_i=\delta_i\min\{M,h(a_i\mid x_i)/p_i\})，目标为 (n^{-1}\sum_i u_i+\lambda\sqrt{\widehat{Var}(u)/n})。原界使用相应有界损失缩放和支持假设；不应以教师打分代替缺失的行为概率。

IRMv1 为 (\sum_e R^e(\Phi)+\lambda\|\nabla_{w\mid w=1}R^e(w\Phi)\|^2)。SelectiveNet 为 (\alpha[\hat R(f,g)+\lambda\max(0,c-\hat\phi(g))^2]+(1-\alpha)\hat R(h))，辅助头覆盖全部训练样本。二者分别约束环境最优性和覆盖率，均不直接定义什么行为在用户新条件下应该改变。

## 四项直接竞争方法

|方法|实际机制／监督／优化|实验与理论边界|对 NAC 新颖性的约束|
|---|---|---|---|
|[ESCA, AAAI 2026](https://ojs.aaai.org/index.php/AAAI/article/download/38807/42769)|对情绪、信任、话语行为、变化阶段做注意力汇聚：(H_s=\sum_j\alpha_jW_vH_j)，策略 (softmax(FFN([H_s;H_D])))。策略 CE；Q-former 式知识／指令 soft prompt 用回复 NLL；冻结基础 LLM，随后高斯 soft-prompt policy＋clipped PPO＋value MSE，LLM 对策略落实评分 1/.5/0|ESConv 的 LLM 状态标注；8:1:1 划分、自动文本指标、100 对话人工比较、模拟用户 SR/AT。PPO 稳定化不保证真实帮助；论文规划器仍主要监督训练|状态→策略→表达已是直接基线。需超出固定策略类、LLM 状态投票和策略落实奖励；状态注意力本身不能作为新增贡献|
|[D²RCU, SIGIR 2024](https://arxiv.org/abs/2404.02505)|对话／persona 动态检索示范；COMET 生成 want/need/intent/effect 候选，编码、refinement/gating 与双 co-attention 融合；回复目标为 (L=-n^{-1}\sum_t\log p(r_t\mid C,r_{<t}))|ESConv 实验、PESConv 训练 persona 复用、自动及人工回复评价、模块消融；主要为 NLL 监督，无用户潜在状态可识别性保证。COMET 关系是模型生成的推断，不是用户需求真值|认知状态增强生成已有先例；新工作必须检验来源／范围／未知以及具体决策影响，而非只增加认知字段|
|[MemCalib, arXiv 2609.24259 v3](https://arxiv.org/abs/2609.24259)|原子记忆的 Ignore/Bound/Control 理想与实际等级，分开 over-/under-use；9 个转移通道 reward。移除对应原子后固定原回复 teacher-force，取 token log-likelihood 差，按方向截断／门控定位信用；通道标准化 advantage 经均值保持重分配进入 clipped GRPO|由 8 个 QA 来源构造 15k 数据；13.5k/1.5k，多个模型与 SFT/GRPO 等比较。均值保持是代数性质，不是因果收益或人类有效性保证；固定回复消融不是新行动的真实后果|原子级过用／不足使用、反事实信用定位、decision-related memory calibration 已高度重叠；不能作为 NAC 首创|
|[MemAdapter: Counterfactual Adaptation Against Memory-induced Sycophancy, arXiv 2610.05162](https://arxiv.org/abs/2610.05162)|固定记忆，改变任务设定，归纳它能支持、可影响、不能证明什么；等价任务归组得到使用边界。当前查询／上下文＋边界→反思使用指令→带证据约束生成|推理时提示框架，核心未给新的训练损失；相同冻结检索候选，在 MemSyco/MemTrap/PersistBench 等评测。边界来自模型归纳，无一般正确性定理|条件适用性、反事实边界、语义等价下保持已经有直接竞争方法。不能因 NAC 叫 Change/Keep 就认定不同|

MemCalib 的指标原型：(O=\sum_k[rank(\hat l_k)-rank(l_k)]_+)，(U=\sum_k[rank(l_k)-rank(\hat l_k)]_+)，SCS 为样本平均 (\rho^{O+U})，Exact 为 (O+U=0)。其信用分配保持序列均值但改变 token 位置；这个性质不等于得到真因果信用。

MemAdapter 存在同名异文：这里指 **2610.05162 的反事实记忆谄媚方法**，不能与另一篇 2602.08369 的同名方法混用。前者的任务边界归纳属于直接相关对象；本轮不把同名论文合并计证据。

ESCA [作者仓库](https://github.com/outsider-lj/ESCA) 与论文的策略规划／prompt RL 职责还需复现实验逐项核对；不能看到代码中的 PPO 函数就声称所有模块已经联合决策训练。四篇的结果均为作者报告，本轮未复现。

## 对候选方法的约束

**直接复用**：家族聚类、masked 多标签监督、risk–coverage、固定槽修订思想、约束损失、SPO/CRM 的已有数学定义。

**领域适配**：把用户报告、时效、来源主体、资源可行性映射为具体计划可接受性；对开放式计划保留多个合法解；把 unknown 分成信息未知、计划前提未知、评审未知。这些可能具有实用价值，但单独不足以宣称新算法。

**可能的实质新增，尚未证明**：在部分可观察且多行动可接受的场景，构造可检验的“状态误差何时改变行动合法性”的监督目标，并说明它比直接行为学习、多任务 SFT、反事实增强、MemAdapter/MemCalib 适配为何更有效。需要非平凡可识别性／误差界或清楚的算法差异，以及独立人评与真实最终回复上的验证。

**当前无法证明**：将状态损失按 AI 估计“影响”加权是否比等权好；保持可接受交集是否产生更好策略；有限候选集合是否覆盖用户实际可用行为；短期合格回复是否改善长期帮助。32 家族银标不提供这些答案。下一步的数据供给、竞争基线和否证条件见 [数学候选可行性报告](MATHEMATICAL_CANDIDATE_FEASIBILITY_ZH.md)。
