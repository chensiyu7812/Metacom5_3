# 核心机制的定向先行研究核查

对象固定为 Evidence-Conditioned State Revision and Plan Adaptation；不重新选择方向。**当前没有已证实的数学创新。** 普通 BCE、多任务损失、概念中间层、增量修订、反事实增强或将状态连到动作都已有明确先例。原 18 项公式核对继续保留于 [先前数学审查](../nac_mechanism_20261211/MATHEMATICAL_RELATED_WORK_ZH.md)，以下只补足直接约束本机制的研究及可用性。

|先行研究|已经解决的对象与方法|可复用资产 / 对 NAC 的限制|
|---|---|---|
|[ESCA](https://ojs.aaai.org/index.php/AAAI/article/download/38807/42769)|情绪、信任、话语行为、变化阶段的状态表示→策略分类；策略 CE、回复 NLL、提示策略 PPO。不是自由具体计划的来源/范围资格证明。|[官方仓库](https://github.com/outsider-lj/ESCA) 确有 reader、SFT、RL 及约 10.2 MB 的 `data/annotated_esconv_with_states.json`，blob `e696373f498e56f7bbe8440d65f077cdd741d27c`。代码 MIT；README 明确 PsyQA/ER 知识因许可不提供。现有状态标注可作竞争监督候选，但须对齐原 ESConv 家族、源模型和许可，不能直接再计新增家族。|
|[HierINT](https://aclanthology.org/2026.emnlp-main.1729/)|表层意图与 EI→PA→SA→UN 解释链，心理状态→多支持意图→策略及回复。公式为三个条件映射 f_seeker、f_supporter、f_gen；共同训练支持意图与策略回复模块。数据含 GPT-4.1 合成对话及解释标注，不能直接当真实需求。|2026-12-11 实查 [官方目录](https://api.github.com/repos/43zxj/HierINT/contents) **只有 README**，blob `d286f3ecee7c0b95de10be252f0b2e422b5b0284`，写着数据和代码将发布。目前不能下载训练资产，也没有可据此认定已满足本项目训练条件的数据许可。心理理解→支持规划本身已经直接重叠。|
|[SOM-DST](https://aclanthology.org/2020.acl-main.53/)|固定槽记忆的 carryover/delete/dontcare/update，只有 update 生成新值；操作/域 CE＋值 NLL。|[官方代码](https://github.com/clovaai/som-dst) 及 MultiWOZ 预处理实际可访问。可复用操作基线；开放用户状态、局部例外、多主体与具体行动可接受性不是其保证。|
|[Correctable-DST](https://aclanthology.org/2022.emnlp-main.56/)|上一状态删除/插入噪声模拟 partial/over prediction；激活/更新检测＋状态生成，L=L_active+L_update+L_state。直接解决训练真状态与推理预测状态的不匹配。|论文全文与 MultiWOZ 协议可用；本轮定向检索未确认官方实现，不能将别人的 MultiWOZ 链接冒充该代码。可复用错误状态注入实验，不能只测 Gold 状态。|
|[Truth/Reason Maintenance](https://www.csc2.ncsu.edu/faculty/jdoyle2/publications/io83.pdf)|依据 justification 记录推导依赖，在前提撤回时更新结论；IN/OUT 与支持关系有经典形式。|“依据失效则复查依赖动作”的图传播思想不新；它假定有适当形式化理由，不能自动完成自然语言主体、语义与范围判定。本轮未引入第三方 TMS 实现。|
|[Concept Bottleneck Models](https://proceedings.mlr.press/v119/koh20a.html)|x→概念 c→任务 y；独立、顺序、联合训练，以及人工概念替换。联合目标 L_y+λL_c。|状态→行动与 Gold 状态替换是直接竞争基线，须比较 direct、stacked、依赖结构与预测状态。状态字段不是现实因果变量的自动识别。|
|[Decision-Focused Learning / SPO](https://arxiv.org/abs/1710.08005)|预测成本后求决策；后悔 L=cᵀw*(ĉ)−cᵀw*(c)，SPO+ 为凸替代。|已有决策影响学习；需要真实成本及可行优化器。本项目的 silver 适切性不是用户真实效用，不能借用其一致性保证。|
|[MemCalib](https://arxiv.org/abs/2609.24259)|原子记忆 Ignore/Bound/Control、过用/不足使用、反事实移除后的固定回复 token 信用与 GRPO。|原子记忆对行为影响、使用强度、反事实归因高度相关。不能以“状态依赖”重命名现成目标；原文公式及版本已在先前审查核对，本轮未复现作者训练。|
|[MemAdapter](https://arxiv.org/abs/2610.05162)|固定记忆改变任务，归纳能支持/可影响/不能证明的边界，生成使用反思指令；主要为推理时框架。|边界和反事实保持已有先例。本处特指 2610.05162，不能与另一个同名论文 2602.08369 混用。|
|[Supersede](https://arxiv.org/abs/2606.27472)|有界记忆跨会话维护当前事实；r_cur=1[答案符合当前值]，可另加已知 stale 惩罚；论文主训练只用 r_cur。|[代码](https://github.com/Vrin-cloud/supersede) README、环境、合成时间线、reward 实际可访问，Apache-2.0。可借鉴时间变化与旧值惩罚；规则型事实更新不能处理所有共存/例外。作者收益不是本项目复现。|
|[BeliefTrack](https://arxiv.org/abs/2605.30219)|规则发现/电路诊断的有限候选 belief 集，由符号 verifier 定义真集；GRPO 用 Jaccard 集合奖励，分 Failed Stay/Update/Isolation。|[CBM 仓库](https://github.com/zjunlp/CBM) 有训练/评价代码，[数据卡](https://huggingface.co/datasets/zjunlp/BeliefTrackDataset/raw/main/README.md) 标 Apache-2.0 且提供 train/test 路径。仓库根目录未见 LICENSE，代码许可需补核；数据生成模型与曝光也需核对。可复用失败类型与有限规则任务，不能将封闭世界的 verifier 当开放用户心理 Gold。|
|[Contrast Sets](https://aclanthology.org/2020.findings-emnlp.117/)|人工局部语义变体检验决策边界；反事实/受控增强的基本思想成熟。|本轮的 Change/Keep 是应用和测量，不能单凭名称宣称新算法。必须保留原前缀、编辑范围和真实/受控身份。|

新增原文下载哈希（全文本抽取，核心方法段已读）：HierINT `691806583837c9a44db9abd01b4f6eea9031cf5153ba4a5f7d8d769c1eb43cb3`；Correctable-DST `89c7317a179b1db225d2d8f58743264249f925916d91f3203d574f647d0334f4`；BeliefTrack `665b1cdc249f20400d2b77b2d824f93c1170c1c3ff0da50ffa4d42f4e4bdffca`；Supersede `ba7175324f30b02ff1967242250d421afdb0a6f1f80c3f48d2576f4f77de7e1b`。没有下载/运行这些作者模型，也未将它们的数据加入本批 fit。

## 实质新增必须满足什么

研究对象可以写成合法证据 x、完整而部分已知的状态 s、具体计划 a、局部状态—计划关系 D、适切标签 y。D 的对象必须是 `(命题, 具体计划, 作用域)`，不能等于 y 的另一种编码，也不是把 Assessment 压成当前决策分类器。候选集合有限且非穷尽，未知与未标需要显式 mask。

可检验假设是：在相同数据、成本和状态可用性下，学习有来源/范围的 D 能比直接计划学习、普通状态堆叠、CBM 式训练及反事实增强更可靠地识别何时旧计划失效、何时仍适切，并提高最终 H_help。该假设尚未成立；本轮原生 dev 和相同计划受控检查已给出反面压力测试。

以下任一情况将否证对应主张：plan-only/位置基线已解释增益；依赖监督在相同输入的直接/堆叠基线上无增益；unknown 被当负例或 D 可从 y 模板恢复；收益在预测状态而非 Gold 状态输入时消失；对合理 Keep 误改增加；独立人评或最终回复无帮助提升；收益不足以抵消成本和风险；换源/换措辞后消失。若出现，应报告失败和修订供给，不用重新命名结构规避。
