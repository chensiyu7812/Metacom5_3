# GCU：预训练用户理解候选的证据与复用边界

核验日期：2026-12-04。已读 PR76 注册表 `e93801dad0396b935fb75c38c519e9258501fba5`；本轮没有收到另一份独立“交叉研究”文件，不声称读过未提供材料。本记录承接该表及用户要求，不另开论文执行线、不变更 PR79 的 212 行 fit。

GCU 可以作为独立的用户理解模块研究：输入当前可见对话和有来源的历史，输出可核对的理解及候选解释，再交给 Generator 使用。它不必与 Generator 共用权重，也不必先从零训练。现有 COMET、COMET-M、DIALeCT 已提供不同粒度的预训练候选生成路径；应先核查复用条件，再验证候选覆盖、来源支持和下游贡献。现阶段没有证据把它们提前排除，也没有证据认定其中任一已经解决本项目的真实用户理解。

## 预训练资产与名称核对

COMET 的原始论文是 Bosselut 等 ACL 2019 [*COMET: Commonsense Transformers for Automatic Knowledge Graph Construction*](https://aclanthology.org/P19-1470/)；下表可复用版本 COMET-ATOMIC 2020 对应 Hwang 等 AAAI 2021 *COMET-ATOMIC 2020: On Symbolic and Neural Commonsense Knowledge Graphs*，两篇不混为同一版本。

| 候选 | 已核实可复用内容 | 仍待验证 |
|---|---|---|
| COMET / COMET-ATOMIC 2020 | 本文指常识生成器，非同名机器翻译评价器。[AllenAI 官方仓库](https://github.com/allenai/comet-atomic-2020) 提供 COMET-BART、COMET-GPT2XL 权重链接。可作为事件关系候选基线；代码 Apache-2.0，数据声明 CC-BY。 | 本轮没有下载或加载权重；权重本身条款、精确文件哈希、运行兼容性和当前任务覆盖仍未验证。`xNeed` 是事件前提关系，不自动等于当前用户想获得的帮助。 |
| COMET-M — *Reasoning about Multiple Events in Complex Sentences*，Ravi、Ng、Shwartz，Findings EMNLP 2023 | [作者代码](https://github.com/sahithyaravi/comet-m) 与[模型元数据](https://huggingface.co/api/models/sahithyaravi/comet-m)确认公开 BART checkpoint，revision `73ec308e56840e056640766945c1753e99da446d`。作者区分人写 MEI、银标 NLI、GPT-3.5 Mimic 三种 checkpoint；不可混作同一模型。 | 代码库 MIT 不自动覆盖权重/上游数据全部条款；模型 metadata 无 license card。未加载权重，未测多轮人物、时间及条件保持。 |
| DIALeCT — Shen 等，*Multiview Contextual Commonsense Inference: A New Dataset and Task* | [作者仓库](https://github.com/declare-lab/CICERO)链接[公开 T5-large 模型](https://huggingface.co/declare-lab/dialect)，revision `fabdab425cea19ad7316e98107f523532492ed91`；API 确认非 gated，列出权重、tokenizer 和配置，模型卡标 MIT。 | 元数据/文件列表可访问不等于运行复现。论文与模型卡对训练数据的表述有歧义，须保留版本差别；未核实发布权重的训练清单、依赖或自然行为收益。 |

COMET-M 的[原文 §3–4](https://arxiv.org/html/2305.14617v2#S4)以 COMET-BART 为起点，标记复杂句中的目标事件，生成前提、前后事件、原因、结果和阻碍六类推断。它已把“目标事件＋上下文”纳入训练；这支持认真考虑复用，但其 MEI 结果不是当前用户需求准确率。

DIALeCT 的[原文 §4–5](https://arxiv.org/html/2210.02890v2#S4)明确从 CICERO **训练集**构造继续预训练任务；CICEROv2 是多正确答案数据，四类问题不含 prerequisite。模型卡却在 datasets 段展示 v2，不能据此改写论文训练协议，也不能据论文推断发布权重一定完全对应。另有[DOCTOR 论文附录](https://aclanthology.org/2023.emnlp-main.342.pdf)将其 CICERO-v1 / OPT-1.3B 重实现也称 DIALeCT；这与原始 T5-large checkpoint 必须分开。

## APRICOT 与 U-Define 提供什么证据

[APRICOT](https://proceedings.mlr.press/v270/wang25e.html)是 Wang 等的 CoRL 2024 工作，PMLR 卷发表年为 2025；本轮细节核对采用 [arXiv v1 §3–6](https://arxiv.org/html/2410.19656v1)，不声称与最终 PDF 逐字一致。它从示范产生多种偏好解释，用信息增益选问句和贝叶斯更新，并以可行计划的低期望劣势决定何时停止追问。候选覆盖真实或价值等价偏好是重要假设；100 个程序构造案例使用模拟用户，不能当真实用户心理金标。作者也不保证规划满足全部硬约束。

这给 GCU 的可复用启发是：多个解释可能都符合观察，能够安全帮助时未必需要先唯一确定偏好；候选缺失不能靠对现有候选重新排序解决。这是本项目的分析，不是 APRICOT 已验证了我们的模块。PMLR 链接的[作者仓库 main](https://github.com/portal-cornell/apricot/tree/main)本次只列 README 与 .gitignore；虽然 README 自称 official code release，实际算法实现和可复用模块尚未核实。

[U-Define](https://arxiv.org/html/2605.02765v1)是 Lee 等 2026-05-04 预印本。用户定义并区分硬规则与软偏好；系统分别使用模型检查和 LLM 评价，并让用户核对规则翻译。其评估承认作者制作的形式翻译参照不一定是真值；软约束星级也可能不符用户判断。因此可借鉴类型分离和可纠正解释，不能直接把该系统的规划评价迁移成隐含需求金标。实现使用 GPT-4 和另行微调的 LLaMA 7B 规则翻译器；论文链接的 OSF 补充材料本次访问失败，未核实可下载 checkpoint。

## 用户理解应当保留的区别

下面是本项目的解释契约建议，不是已实现模块，也不是上述论文的原始标签体系。

| 项目 | GCU 应表示什么 | 不能仅凭什么推出 |
|---|---|---|
| 当前目标/请求 | 当前希望完成的事、问题焦点及明确表述 | 旧兴趣或情绪词不能替代本轮目标 |
| 需求 | 当前需要何种帮助的来源支持判断；明确、合理推测与未知分开 | 常识 `xNeed`、某条回复更受欢迎或助手策略都不能证明用户真实需求 |
| 意愿/授权 | 谁允许什么、在何时与哪些条件下成立；可明确拒绝或撤销 | 有需要不等于愿意接受该服务；过去许可不自动延续 |
| 硬约束 | 来源支持的不可违反要求、范围与解除条件 | 模型觉得重要、低置信推测或一般偏好不能自动升级为硬约束 |
| 软偏好 | 可权衡倾向及条件；允许多个合适选择 | 未采用偏好不是自动违规，条件偏好不能去掉条件 |
| 状态/资源证据 | 当前事实、主体、时间、来源和适用范围 | 证据相似不等于同一主体；记录顺序不自动证明时间顺序 |
| 未知/有争议 | 哪个槽位缺证据、存在何种可兼容解释 | 未观察不等于否定，也不应因能写出合理故事就填为事实 |

候选接口至少应保留：候选文本、生成模型与版本、所针对事件/话语、来源 ID、主体、时间范围、成立条件、关系类型，以及 `source_determined / inferred / unknown`。明确记录“由模型提出”与“已由来源确认”的区别。对仅为 plausible 的动机/情绪候选，可以保留并呈现不确定性；不要求所有隐含推断都被字面蕴含才有价值，也不把合理性当个人事实。已证伪、主体错配、时态错配或条件丢失应单独记录。

## 分开看理解与自然行为

先利用已存在的材料建立可复核比较，不新增本轮训练或生成：

1. **候选覆盖**：固定候选预算后，是否至少含有来源相容、任务相关的解释；记录漏项和多种可接受解释，不用唯一参考惩罚合理多样性。预训练候选未覆盖与后续选择丢失分别记账。
2. **来源与修正**：候选是否对准人、时间和条件；新证据支持、削弱或推翻了什么。需要保持的无关变化与真正应改变的理解分开；原始候选及修正均可追溯。
3. **用户理解**：单独判断当前目标、需求、意愿、约束和未知；不看 Generator 是否碰巧写出好回复来反推理解正确。
4. **Generator 行为**：在模型、正常输入和资源一致时，分别看有/无状态辅助和有/无需求辅助的自然输出。辅助内容不得写入最终行动答案；理解正确但遗漏必要行动、理解不确定但给出合适帮助都要保留。
5. **实际帮助与成本**：必要行动、事实、完整性、自然帮助及不必要追问各自核查；部署价值还需另测延迟、显存和维护成本。本轮均无新结果，不宣称单独模块必胜或必败。

PR76 已登记 D²RCU、CASE、IntentionESC、KnowAct 等近邻。这里沿用其已标注的核验等级，不将旧注册表变成本轮重新读完原文的声明。当前贡献应以真实理解和行为证据决定；候选生成、独立认知模块、显式解释或上下文修正本身均不足以自动构成新方法。

私有来源摘录/元数据哈希和一次性 PR76 更新包放在 `conditional_information_learning_20261204/a/gcu_literature_v1/`。没有新生成、模型权重下载、训练、GPU、正式测试、confirmation 读取或 GitHub 写操作。
