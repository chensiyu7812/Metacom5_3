# NAA 第一篇期刊研究主方案（Requirement-Centric + Support Skill 来源与组织修订）

**日期：2026-12-01 JST｜修订 v1.1：研究者已认可方向，补强 Support Skill 来源与组织；非 GPU/训练/API/正式集/合并授权**  
**研究代号：NAA（Need-Aware Agent），不另立项目。**  
**共同参考锚点：** `chensiyu7812/Metacom5_3` PR #48，`f68c1a21e3659f498ba483612e07683fcb4f3dc3`。该 SHA 是分析分支，不是已合并 main，也不自动是最新可执行集成树。原会议资产：`chensiyu7812/chensiyu78120818`，`pm-v1-frozen` / `c1660834`。  
**使用方式：** 研究者先审阅；两条 Codex（A 数据/研究评价，B 方法/运行）使用同一文件和唯一版本化执行合同。先 CPU 只读核查与必要实现，再提交联合申请。本文中的实验规模、超参数和资源上限均为建议；未授权 GPU、API、正式集开封、训练或 GitHub 合并。本文不改写旧结果、旧批准、冻结标签、私有数据或已经停止的研究线路。

---

## 0. 一页决策摘要

1. **保留 Memory 与 RS（Support Skills）**。前者补充个人事实、限制、偏好、事件；后者补充可复用的支持方法、程序、适用/退出条件。两者不是相同信息类别。外部知识、计算/行动工具是后续可插拔能力，不要求本篇实现。
2. **从 Resource-Centric 转向 Requirement-Centric**。资源是否相关、是否允许、是否适用、是否提供新增价值、是否落实到回答是五个不同问题。先理解当前用户目标、服务对象、必须满足的约束和所需帮助，再获取/选择证据和技能；不要从四个资源开关反推用户需要。
3. **第一篇期刊的核心方法候选：面向任务要求的证据与能力对齐（Requirement-to-Action Alignment, R2A，内部简称）**。核心不是分类存储、提示词、再加一个 Selector，而是同一任务要求下不同来源提供的事实与方法如何互补，以及适用性/行为在反事实变化时是否一起正确变化。采用轻量要求—证据关系表示、带来源的约束落实、必要时的专门能力学习。所有创新主张均须验证，不以名字当贡献。
4. **Generator 纳入研究**。首先比较冻结 9B 与一个能力参考配置，测量充分供给、干扰、理想解释下的 Know/Act 差距。只在可测缺口存在、监督充分时，启动一次匹配预算的定向 LoRA。优先 SFT；不把 PPO/GRPO、Writer v3、多 Agent 或新的大规模检索工程设为必经步骤。
5. **执行顺序：WP0 复用和冻结 → WP1 有界归因及 RS 反事实 → WP2 统一机制开发（必要时 WP2-T 一次训练）→ WP3 独立确认 → WP4 完整 Agent/时延 → 收口。** 这些是本补充方案的 RC-WP0...4 编号，不覆盖旧 WP2/WP3/W4-0 的历史身份。
6. 失败也有出口。若直接提供合格技能仍无增量，保留技能接口，降级 RS 的有效性主张；若匹配同预算普通 SFT 已足够，舍弃额外损失；若模型换大即可解决，报告模型效应，不宣称 R2A 优势；若完整 Agent 不优于强固定策略，冻结简单实现而非再追求 RL。

## 1. 研究目标与边界（不得随实现漂移）

博士总体：日常生活に寄り添う AI デジタルヒューマンの長期的な対話と適応的支援に関する研究。伴随生活、自然交流、信息帮助、个人历史连续性与情感支持；未来可加入主动提醒、音频/视频、时序状态、外部行动能力、安全、真实长期交互。

第一篇期刊：**面向文本型长期陪伴 Agent 的需求驱动能力增强与可靠行为落实**。重点是当前轮/短跨轮的任务完成、个性化适当性、支持行为和实际系统等待。情感支持为明确的研究场景而非全部。不是临床心理治疗系统，不证明真实长期情绪疗效，不强制把所有问题变成情感支持。实验仅在低风险文本任务、公开/合法合成历史中进行；高风险危机、医疗法律决策、真实用户试验需独立安全/伦理方案。不可把情绪识别或需要推断当作心理真值。

**保留原 RQ 层级，扩展操作化对象，不擅自替换原研究：** 原 NAA v1.1 RQ2 明确写的是记忆适用性；现提出把外部 Support Skills 一并纳入同一 RQ 的扩展检验，研究者批准后才更新 authority。

| RQ | 科学问题 | 可支持的结论 |
|---|---|---|
| RQ1（能力定位） | 在合法、足够的历史与方法供给下，模型能否理解主体、时间、约束、当前任务与技能适用条件，并将其落实？哪些缺口是供给、理解、行动或知识错误？ | 描述受控干预的模型/供给/行为差异；不观察内部真实思维。 |
| RQ2（核心方法） | 在相同信息库、候选集与模型身份条件下，面向要求的互补证据—技能选择与角色绑定能否提高正确任务行为，减少必要帮助遗漏与不当使用？若使用定向训练，是否有相对匹配 SFT 的独立增益？ | 一项经消融验证的主要方法贡献；RS 的独立及联合价值另测，不把全部模块都称创新。 |
| RQ3（完整系统） | 基于已经获得的信息，按需获取/继续/停止/澄清能否相对强固定与简单自主策略改善实际质量—时延取舍？ | 完整文本 Agent 的实际运行与有限跨轮结果；自适应/序贯/RL 优势仅在有证据时主张。 |

暂定英文标题候选：**Requirement-Centric Augmentation and Reliable Action Grounding for Long-Term Personalized Conversational Agents**。标题在真实结果后确定；若 RS 未证明收益，不在摘要声称双资源协同成功。这里 action 指实际文本帮助行为（如尊重限制、选用适当方法、给出具体支持），不是已执行外部真实动作。

## 2. 历史证据：为什么这一次不能重走老路

以 PR #48 及历史固定报告为准。旧结果的比较协议、分母、模型及范围不能混用。以下是报告内已观察到的数字，不表示本次独立复算或人评。

| 历史路径 | 实际证据及局限 | 新方案必须改变什么 |
|---|---|---|
| PM-v1 | 相对 Rule/Fixed 输入约省20–22%，但 M0=0%、RS约96.4% ON；同预算 ME+R0 强；训练文本仅36种、阈值及测量有问题 | 不把 token 优势或固定资源差直接当能力价值；不重做四头路线。 |
| V1.5/V5.3 | MS 64个旧效果对照59个含 fallback；ME抽取覆盖失败；MP+MS强制证据使用导致兜底；语义标注和风险构念难以建立 | 原文保底；区分必须落实/可选/不适用；不强迫提及每条记忆；避免关键词硬编码语义。 |
| PM-RL1 | P2 实际493个弱目标、3 epoch LoRA、586条主回复+53条 base；自然奖励未获资格、自然 PPO 未跑通 | 训练目标改成可核验能力；NLL不是帮助质量；奖励无资格不启动 RL。 |
| GE2 / GSWS / SEMCAP | 动态工具未形成可靠继续策略；GSWS 两种解释均交付时8/10 vs 9/10，结构回退混杂且中位延迟增加约24s；G6 未有足够可修复失败而停止 | 不恢复在线逐条检查、同步长语义总结、G7；限制额外调用。 |
| WP2 | Direct 相比固定检索 Qwen +37.68pp（207对），Gemma +22.02pp（168对）；Direct+状态指导未建立正增量 | 先同证据定位问题；Direct 不作为自动部署基线。 |
| WP3 | B1→E0 +3.57pp，CI[-2.14,+9.29]；C→Cn -19.85pp（131对）；混入合法背景不等于纯无关噪声 | B1 保留；不以扩大检索规模替代语义利用；受控等长背景和语义干扰分开。 |
| W4-0 | 272题每臂：U0 40.44%，U1 37.87%，U1+ 37.13%，NoMem 24.63%；旧234训练候选仅3条真正有核查历史支持、2个fit排序对 | 不重跑旧提示词竞赛；不启动旧 U2/U3；重新建立真实的任务依赖监督。 |
| Joint2 | 408终局，96控制调用，116语义审查，292未完整审查；STOP 69/96；隐含需求、更新、恐高边界漏取；减少 token 不等于总体更好 | 不允许在看不到必要信息时只凭库存宣称 sufficiency；实际需求与读取能力分开。 |
| State v1/v2 | v1无有效 active 状态交付；v2协议接受2/8→5/8、输出4736→986 tokens；六回复0/5/1（通过/失败/unknown） | 暂停复杂状态生产；真实送达与语义正确分别记录。 |
| PR #48 | CO 2/2/2；AS 0/5/1；B1 1/3/2；Direct单例1/1。两链六位置，单次解盲AI审阅，独立人评0 | 不再复跑六题证明优势；同题证据、适用性与行为单独检验；历史旧链只作回归。 |

历史直接入口：
- [PM-v1 postmortem](https://github.com/chensiyu7812/chensiyu78120818/blob/main/project/docs/PM_V1_FAILURE_LIMITATION_POSTMORTEM_ZH.md)
- [V1→V1.5 global failure ledger](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/PM_V1_TO_V1_5_GLOBAL_FAILURE_LEDGER_ZH.md)
- [V5.3 consolidated findings](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/PM_V1_5_V5_3_CONSOLIDATED_FINDINGS_20260806_ZH.md)
- [P2 executor](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/PM_RL1_P2_EXECUTOR_RESULTS_20261001_ZH.md)
- [GE2](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/journal_20261126/GE2_IMPLEMENTATION_RESULTS_ZH.md)
- [GSWS](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/journal_20261127_claude/GSWS_V3_RESULTS_AND_DECISIONS_ZH.md)
- [NAA 原主方案](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/MASTER_PLAN_ZH.md)；[11-29 研究者决定](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/SYSTEM_EXECUTION_DECISION_20261129_ZH.md)
- [WP2](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/A_WP2_RESULTS_ZH.md)；[WP3/W4-0](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/A_W40_RESULTS_20261129_ZH.md)；[Joint2](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/A_SYSTEM_JOINT2_RESULTS_20261129_ZH.md)；[State v1](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/STATE_SCIENTIFIC_RESULTS_20261130_ZH.md)；[Writer v2](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/WRITER_PILOT_RESULTS_20261201_ZH.md)；[PR48完整报告](https://github.com/chensiyu7812/Metacom5_3/blob/f68c1a21/project/docs/need_aware_agent_20261127/SUPPLY_DIAGNOSTIC_RESULTS_20261201_ZH.md)。

## 3. 相关研究：Idea / Gap / 可迁移资产 / 与本研究的重叠

**文献核查截止2026-12-01。** “缺口”指该工作研究边界与我们的问题差异，不表示该工作没有价值、其他论文无人研究；预印本与正式发表区分；未执行外部代码，不宣称复现或新颖性已经通过系统审查。以下既含本次在线核实，也含此前已读取的项目源代码与上传论文。执行 A 必须在 WP0 产出 `RELATED_WORK_MATRIX.md`，固定实际引用版本、数据/代码许可、可运行性、是否可作公平基线；只做这一轮边界核查，不无限扩大文献阅读。不得用第三方结果代替同任务复现。

### 3.1 最接近的竞争方法（不能只引用抽象的 RAG）

| 研究（来源） | Gap → Idea | 能继承什么 | 对我们剩余问题的约束 |
|---|---|---|---|
| [QUMem, 2026 preprint](https://arxiv.org/abs/2608.16168) | 固定切分与单一 Top-k 无法联合处理偏好变化/时效/适用性 → 语义 episode、事实/偏好/insight 独立存储、三个顺序代理识别需求、检索与状态推断 | 任务条件化检索与状态重建；可做 prompt-level QUMem-inspired 对照，必须注明非复现 | 不能称首次按需或 query-conditioned state；本研究关注个人事实与支持程序的非对称作用及实际帮助落实，而非仅状态表示。未确认官方代码/权重可用。 |
| [ENPMR-Bench, ACL Findings 2026](https://aclanthology.org/2026.findings-acl.2080/) | 情感记忆的隐含需求不能用纯事实召回替代 → Maslow需求—支持记忆映射，1800+对话，embedding/LLM/CoT/参考记忆比较 | 情感需求驱动记忆测试、合法直接供给诊断；不直接将推测情感需求当真实心理金标 | “情感需要感知+主动取记忆”已被研究；原文链接 github.com/xingqgw/ENPMR-Bench 本次访问返回404，数据/代码待可得性核实，不以无法获取阻塞主线。 |
| [Know It, Act on It, 2026 preprint](https://arxiv.org/abs/2607.29433) | 记忆存在不代表行为遵循 → 同一偏好配对 Know/Act，16系统、5记忆架构、1000偏好 | Know/Act 评价思想，分别提问事实理解和实际任务 | 不能将 Know/Act 当原创；本研究将其延伸为事实、程序适用与实际帮助的多类测试及干预。官方代码未核实。 |
| [BenchPreS, EMNLP 2026](https://aclanthology.org/2026.emnlp-main.1040/) | 偏好不应跨任务无条件应用 → 第三方沟通场景的 AAR/MR 双向衡量 | 相同偏好、服务对象和规范变化的对照；独立验证抑制与遵循 | 不宣称首次适用性判断；数据候选需下载审计、确认许可/隔离。 |
| [OP-Bench, EMNLP 2026](https://aclanthology.org/2026.emnlp-main.1168/) / [代码](https://github.com/yulinlp/OP-Bench) | 记忆引入过度个性化 → 无关、重复、迎合；1700核验实例；预印本还讨论 Self-ReCheck | `prompts/evaluation/score_irrelevance.txt`、`src/opbench/scoring.py` 的分项评价思想；对照方法若可用，使用实际定义 | 不把 Judge 错误直接填0（官方代码有此路径）；不复制许可证不明内容。 |
| [Memory Retrieval for Changing Preferences, 2026 preprint](https://arxiv.org/abs/2606.02976) | 相似度不能衡量变化偏好效用 → 参考回复 likelihood Bayes factor 训练记忆选择与访问 | 有用性与表面相关性区别、学习的效用信号 | 我们过去 ON/OFF 边际价值并非独立创新；不把 reference likelihood 当所有开放帮助价值。官方实现未确认。 |
| [Decompose, Estimate, Select, 2026 preprint](https://arxiv.org/abs/2610.40314) | Top-k 重复覆盖而缺子需求 → 子问题分解、文档×子问题覆盖矩阵、greedy边际覆盖、grounded self-feedback | 覆盖矩阵与选择器设计；为同候选覆盖基线提供思路 | requirement coverage/set cover 和供给—利用分解都不是首创。不能只增加覆盖算法。代码未确认。 |
| [PersonaMem-v2](https://arxiv.org/abs/2512.06688) / [代码](https://github.com/bowen-upenn/PersonaMem-v2)；[v3](https://arxiv.org/abs/2608.21381) / [代码](https://github.com/bowen-upenn/PersonaMem-v3) | v2隐含偏好及长期用户理解；v3跨平台状态、推荐、主动任务、抑制个性化 → 大规模基准和训练/评测 | v2 `inference.py`、`verl_custom/`；v3 `evaluation/personalization_rubric.py`、`evaluation/ground_truth_builders.py`、`evaluation/task_registry.py`。v3 rubric按任务启用评价轴，未来信息只给评分端 | 不是首个适应长期生活的 Agent；不直接使用未来行为、隐藏profile、测试标签。v2 GRPO脚本8 GPU，不能直接搬到单卡。v3本篇仅选择明确文本任务，不能把跨平台真实执行声称已实现。 |

### 3.2 RS/Support Skills 的直接竞争与技术借鉴

| 研究 | Gap → Idea | 资产/实施参考 | 不应重复的主张 |
|---|---|---|---|
| [ESCA, AAAI 2026](https://doi.org/10.1609/aaai.v40i21.38807) / [代码](https://github.com/outsider-lj/ESCA) | 支持策略规划和表达不一致 → emotion/trust/behavior/stage、planner、soft-prompt generator、RL | `agent.py` 中 MDDP、PG、BridgeBlock；`sft_new.py`；已标注ESConv数据；适用情绪支持任务的策略执行指标 | 不能称首次状态感知支持或显式行为规划；外部 PsyQA/ER 知识有许可限制，不能直接复制。 |
| [SAGE, ESWA 2026](https://doi.org/10.1016/j.eswa.2026.131524) | ESC语义匹配不足/策略与生成脱节 → ResID、策略约束、自检、COMET/HEAL重排、知识融合 | 方法启发：内容/认知/适用性联合；不搬整个生成式检索模型 | “外部知识+策略筛选”已被研究；官方代码未确认。 |
| [ESCRAG-R1, EMNLP Findings 2026](https://aclanthology.org/2026.findings-emnlp.346/) / [代码](https://github.com/Matcha-Liu/ESCRAG-R1) | 专业指导与自然共情拼接 → 检索融入GRPO，ESC-Preference训练信号 | 实查 `ESC-Preference/preference_pairs_train.jsonl`、`...valid.jsonl` 文件存在；`verl/build_rag_index.py` 使用BGE-M3对response编码，保留history；`verl/RAG_Source/`；`verl/sft-grpo-7B.sh` 有top_n=3、GRPO、7B reward adapter、多GPU配置。可借鉴监督类型和基线结构，需先审数据内容/许可和权重完整性 | 不能称首个训练G利用支持知识，也不把专业回复示范等同经审核的程序。不是可直接在单卡完整复现的脚本；不因它成功就假设我们有可靠reward。 |
| [SRA-Bench, EMNLP Findings 2026](https://aclanthology.org/2026.findings-emnlp.1955/) / [SR-Agents](https://github.com/oneal2000/SR-Agents) / [数据](https://huggingface.co/datasets/WeihangSu/SRA-Bench) | 大规模技能库难以按需获取、加载、应用 → 5400任务、636 gold skill、26262技能，分阶段评价；正确加载也可能执行失败 | 官方 README 的 provider/engine 正交接口：none/oracle/topk/llm_select/oracle_distractor；direct/progressive_disclosure/react。`src/sragents/retrieve/`（bm25.py、dense.py、llm_rerank.py等）、`src/sragents/infer/{providers,engines,runner.py}`、`src/sragents/evaluate/`、`src/sragents/corpus.py` 的公开目录已核查；深层实现尚未逐文件执行。优先迁移对照设计和日志接口，不执行其下载语料里的任意代码。 | “按需调用外部技能”和retrieve/incorporate/apply分层均非原创；本研究是面向私人历史与低风险陪伴支持程序的联合适用与行为保障。 |
| [How Well Do Agentic Skills Work in the Wild, 2026 preprint](https://arxiv.org/abs/2604.04323) / [代码](https://github.com/UCSB-NLP-Chang/Skill-Usage) | 理想技能有效不代表真实检索有效 → query-specific refinement、实际噪声条件测试 | 合格/错误/无用技能分开；记录改写前后保真与计算成本 | 不把参考技能优势当部署收益。 |
| D2RCU (SIGIR 2024, 用户原论文)；CASE (ACL 2023, [代码](https://github.com/jfzhouyoo/CASE))；RLFF-ESC (2025, [论文](https://arxiv.org/abs/2508.12935))；[ES-Value](https://github.com/holi-lab/ES-Value) | 认知/情绪理解、动态示范、未来支持结果、价值导向 | D2RCU/CASE用于支持知识与情境理解参考；RLFF与ES-Value用于未来支持策略训练/模拟 | 不抢认知共情、策略规划或长期反馈首创；本篇不把模拟结果当真实疗效。 |

### 3.3 Generator 与 RAG 通用能力研究

| 研究 | Idea | 使用方式 |
|---|---|---|
| [Sufficient Context, ICLR 2025](https://arxiv.org/abs/2411.06037) / [项目](https://github.com/hljoren/sufficientcontext) | 充分上下文仍答错与上下文不足区别，guided abstention | 继承充分性分层与诊断；本篇进一步区分必要事实/支持方法的条件及开放回复。公开仓库本次仅确认README/资源目录，不声称已取得完整实现。 |
| [PrefEval, ICLR 2025](https://prefeval.github.io/) / [代码](https://github.com/amazon-science/PrefEval) | 长对话偏好推断/遵循，提示、RAG、自评与SFT | `generation_task/baselines_handling.py`，`SFT/train_sft.py`（Mistral7B+LoRA，response mask）；复用数据 collator 思想，不直接沿用不匹配的训练环境。 |
| [RAFT, 2024](https://arxiv.org/abs/2403.10131) / [代码](https://github.com/ShishirPatil/gorilla/tree/main/raft) | 正确文档+干扰文档的检索感知训练 | `raft.py` 的 `--distractors`、`--p`、`generate_question_cot_answer`：构造同任务不同供给；无私有必要事实时不允许目标泄漏，答案为未知/合法澄清/条件式帮助。 |
| [Self-RAG, ICLR 2024](https://selfrag.github.io/) / [代码](https://github.com/AkariAsai/self-rag) | 专门训练检索/相关/支持/有用性标记，联合生成与评估 | `retrieval_lm/run_long_form_static.py`、`data_creation/`、训练入口，说明决策能力可学习；不用Self-RAG 7B直接替换Qwen聊天模板。 |
| [Toolformer, NeurIPS 2023](https://arxiv.org/abs/2302.04761) | 基于模型预测损失选择工具示范 | 外部能力非新；借鉴真实增量过滤，不能把 likelihood 当作个性化帮助的充分指标。 |
| [ES-MemEval, WWW 2026](https://arxiv.org/abs/2602.01885) / [代码](https://github.com/slptongji/ES-MemEval)；[ESC-Eval, EMNLP 2024](https://github.com/haidequanbu/ESC-Eval) | 纵向ESC记忆5能力与QA/summary/dialogue生成；角色模拟+对话评价 | 官方数据、QA/DG/ESC评估；`src/lib/qa_retrieval/qa_retrieval_experiment.py` 含参考证据构造候选的评估，不能照搬成真实跨用户检索。ESC角色模拟与人工评价复用但不证明疗效。 |

### 3.4 创新性假设（写给未来审稿人）

不能宣称：首个按需取记忆；首个需求识别；首个记忆适用性；首个证据充分性；首个Skill Agent；首个训练支持Generator；首个 Know/Act；首个覆盖矩阵；首个长期个性化。简单 Memory+RS 拼接也不充分。原 NAA v1.1 在 11-28 已提出同一历史、改变服务对象或目标的配对监督及 margin loss；本方案继承而非冒称首次提出，并新增支持方法的条件/角色、双来源互补的反事实、行为绑定与匹配训练的联合验证。原方案后来因有效监督不足而停止，不是已经证明配对学习失败。

**潜在差异化的核心：** 对长期陪伴任务，明确把个人历史（事实/限制/许可）和支持方法（做法/进入与退出条件）建模为满足同一任务要求的不同依据，而不是统一当作相似文本；利用同一历史和技能、改变当前服务对象/限制/目标的反事实配对，监督适用性变化与真实行为变化；通过同供给消融及 Memory×Skill 因子试验验证独立增益与联合增量，且在无需求情形不强用任何一种资源。由此构建一种可检验的要求驱动、可追溯的行为对齐机制。

**贡献 C1（问题与证据）：** 跨个人事实/支持程序的错误分解与配对实证；必须有独立数据、实质测量，不只是历史经验汇总。C2（主要方法）：关系/覆盖选择与行为绑定、必要时配对能力适配；相同模型/候选/预算及强对照证明至少一个机制有效。C3（系统）：在短跨轮长期历史任务与普通请求、ESC任务上验证可适应帮助及完整成本。C2 是期刊方法贡献的关键，不把三个 C 当成必然完成。若竞争复现证明相同方法已有充分验证，要调整/降级主张，不能通过重新命名或只叠加模块解决。若配对损失无独立增量、选择器已足够，论文只报告被支持的方法；若均无增量，转为有独立实证贡献的分析论文或重新决定课题，不强写方法论文。

## 4. RS 的重新定位：保留，但必须证明它真正提供帮助

### 4.1 两种外部能力的不同性质

Memory 提供**事实性依据**：用户报告、历史限制、偏好、状态变化；可能未确认，主体/时间/来源要明确。Skill 提供**程序性/规范性依据**：在什么目标下，可以采用什么支持方法、需要什么输入、应避免什么、何时退出。一个 Skill 不构成用户已经有某病、做过某事或需要某干预的证据。Generator 自身通用能力仍是正常成功路径；不预设模型“不知道”某方法，增量须用实际有无供给反事实验证。

例如，用户希望获得一个自选的小步骤来应对学习拖延。Memory 可能提供上次用户说过的可用时间、尝试过但不适合的方法；RS 提供一种非临床、可核验的规划/支持程序。正确帮助来自满足用户现在的目标和限制。若当前只想倾诉，则不能因为该方法存在便强行执行。若没有实际行动反馈，不得写成以前已经有效或任务已完成。

### 4.2 有限、可追溯技能库

先审现有 `skills.private.jsonl` / 历史 PROCEDURE/METHOD/CASE 资产，而不是重新造大量策略卡。首轮建议 **6–8个方法族，每族1个经过审查的程序**（不足则缩小；完整来源调查不受这个运行规模限制，具体来源与组织见§4.2.1–4.2.6）；同一版本可以含2–3个语义相近的合法候选。A 对已有技能核查出处、适用范围、进入条件、方法步骤、退出/禁用条件、允许变化、可验证行为、风险和许可；没有合格来源的条目不进入试验。来源候选：
- WHO [Doing What Matters in Times of Stress](https://www.who.int/publications/i/item/9789240003927)（2020，低风险压力自助技能候选，如用户自愿的短练习/价值导向行动；[许可](https://www.who.int/publications/b/53604) CC BY-NC-SA 3.0 IGO，适配与公开发布需符合非商业、署名、相同或类似许可要求；不能称临床有效）。
- WHO [Psychological First Aid](https://www.who.int/publications/i/item/9789241548205)（2011，关怀、尊重自主、倾听与实际支持原则；对象是危机现场人员，不能把整套危机干预直接迁移到普通陪伴；许可单独核查）。
- 已核查原有日常帮助方法（如任务排序、沟通准备、条件式计划），只在实际来源与操作步骤可验证时纳入；不是用普通煮蛋题替代情感支持。
- ESConv train-only 策略/示范与 ESCA/ESCRAG-R1：用作语言行为参考或比较条件，不能把人类 supporter 回复自动视为专业操作规程，更不能把其私人经历变成 AI 自己经历。

技能记录（拟定 schema；确定性字段由宿主生成，不让模型写hash）：

```json
{
  "skill_id": "K_example",
  "version": "v1",
  "source_ref": "publisher_url_and_section",
  "source_digest": "host_computed",
  "license_status": "reviewed_research_only",
  "purpose": "help with a requested low-risk planning task",
  "entry_conditions": ["user requests help with a plan"],
  "required_inputs": ["goal", "constraints_if_material"],
  "procedure": ["source-bound steps, not invented user facts"],
  "exclusions": ["explicit request for listening only"],
  "stop_conditions": ["user declines or wants a different approach"],
  "execution_checks": ["observable behavior, not mere skill mention"],
  "allowed_adaptations": ["wording and optional examples"],
  "risk_class": "low_risk_text_support"
}
```

这是结构示例，不是已核验技能或专业处方。训练/确认用技能族可重合以测已知方法在未见任务中的使用；另外至少留出若干技能族作新技能迁移（是否可行取决于实际合格资产），分开报告。数据构造不能依据基座失误挑选全部正式题，也不能用研究者设计的答案直接作为运行时技能条目。

**当前代码缺口实查：** `agent/companion.py:SupportSkills.for_action` 仅在 `available_ids` 中有一项合法技能时直接交付，多项会报错；`catalog_text` 暴露标题/entry；实际适用性留给回复模型。旧 task-level allowlist 若是评价侧先验，不可作为部署路由。新工作要提供同一公开低风险候选目录、合法权限筛选、无 gold 的检索/排序、多个候选及“无合适技能”出口。先用小库，做一次真实多候选对照。不扩充上万卡，不预设 RS 必用。


#### 4.2.1 来源建设：将专业依据、对话示范和行为评价彻底分开（2026-12-01 补充）

**研究者本次明确同意保留 RS 并向 Support Skill / External Support Capability 扩展；要求扩大高质量来源调查、重点解决组织方式。** 本补充与前述 R2A、RC-WP0–4 同属一个研究方案。来源建设不是扩大成数万卡的前置竞赛，也不是要求模型一定调用；其目标是形成足以检验真实增量、能被其他研究者追溯的外部能力。原 ESConv 等历史资产保留，首轮 pilot 仍以 6–8 个方法族为建议规模，不限制长期来源注册表的覆盖范围。没有审核通过的程序不纳入，不能为凑数而生成。以下是已核对公开页面/论文摘要/仓库目录的候选来源，**不是已经获得许可、全文审查、下载、编译或专家认证的技能库**。

| 层级 / 来源 | 核查所得、可用内容与入口 | 建议用途、限制与准入 |
|---|---|---|
| A：WHO Doing What Matters in Times of Stress（2020） | [出版页](https://www.who.int/publications/i/item/9789240003927)、[权利页](https://www.who.int/publications/b/53604)、[五类方法简介](https://www.who.int/thailand/news/feature-stories/detail/doing-what-matters-in-times-of-stress)。有多语种资料和音频，涵盖 grounding、与困难想法脱钩、价值导向、接纳和善待自己 | 低风险、自愿、非诊断的日常压力辅助候选。CC BY-NC-SA 3.0 IGO；署名、改编同许可/翻译声明等按正式条款，不能暗示WHO认可数字人。单独验证文本实施效果，不能把人类研究疗效外推。 |
| A：WHO Problem Management Plus（2018）及训练手册（2025） | [程序](https://www.who.int/publications/i/item/WHO-MSD-MER-18.5)、[培训](https://www.who.int/publications/i/item/9789240109926)、[2025版权](https://www.who.int/publications/b/78058)。面向受困扰成年人，有多次会谈、培训与督导要求 | 为日常问题分解、可行性、计划与后续核查提供方法学参考。不是数字人治疗手册；不直接加载完整PM+疗程或替代专业者，不把训练手册资格外推；许可按具体版本核查，训练手册NC-SA。 |
| A：WHO Psychological self-help interventions（2026-06-01） | [新实施手册](https://www.who.int/publications/i/item/9789240120785)、[Step-by-Step附录](https://www.who.int/publications/i/item/B09738)。指导/非指导版本与实施工具 | 优先核查数字辅助的流程与边界；临床抑郁干预、筛查或治疗仅作未来专业合作参考，不进入本篇普通助手运行技能。权利按每个文件确认。 |
| A：NHS Every Mind Matters | [Problem solving](https://www.nhs.uk/every-mind-matters/mental-wellbeing-tips/self-help-cbt-techniques/problem-solving/)、[站点条款](https://www.nhs.uk/our-policies/terms-and-conditions/)。面向公众的可处理问题与假设担忧、优先级及解决方法 | 优先低风险日常帮助，检查各页第三方内容和OGL例外；非刷新改编有额外署名规则，勿以改编名义暗示NHS认证。只在确认许可后载入原文/衍生内容。 |
| A：VA Moving Forward | [课程与worksheet](https://www.veterantraining.va.gov/movingforward/index.asp)。教育性、问题解决和应对生活挑战；明确不替代医疗 | 补充现实约束下的问题解决、可实施下一步及复查；原对象含退伍军人，不能自动外推到所有用户，第三方内容和版权待逐项核实。 |
| A：AHRQ SHARE Approach | [官方方法与培训](https://www.ahrq.gov/sdm/share-approach/index.html)。共同决策、方案比较、偏好及复查 | 用作尊重用户选择的研究依据；临床用途不直接迁移为医疗决策技能。权限与第三方材料另核。 |
| A：WHO Psychological First Aid（2011） | [出版页](https://www.who.int/publications/i/item/9789241548205)。危机后人道、尊重尊严的实际帮助 | 只作为安全边界、不要强迫披露/承诺或诊断等反例来源。本篇不执行危机干预流程，另核版权。 |
| A-候选：西澳 CCI | [模块与worksheet](https://www.cci.health.wa.gov.au/Resources/Looking-After-Yourself/Worry-and-Rumination)。专业自助材料分模块、顺序及练习 | 供研究者查找方法边界与组织例；不得把临床手册切碎就供模型执行；许可按具体文档，未确认不得下载后批量复制、训练或分发。 |
| B：BCT Taxonomy v1 / BCTO | [BCTTv1（2013）](https://pubmed.ncbi.nlm.nih.gov/23512568/)，93种技术、16组；[BCTO论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC10427801/)、[本体仓库及xlsx/owl](https://github.com/HumanBehaviourChangeProject/ontologies/blob/master/BehaviourChangeTechniques/ReadMe.md) | 重点借鉴分类、可观察/可重复的操作单元、目标/计划/反馈等概念；仅作为统一命名、去重、互补与归档参考，不能把分类条目自动视为安全或有效技能，不建完整本体推理器；核实各资产版本/许可。 |
| B：AnnoMI（2022–23） | [官方仓库](https://github.com/uccollab/AnnoMI)、[论文](https://www.mdpi.com/1999-5903/15/3/110)。133段专业转录、专家标注的高/低质量MI示范；simple/full CSV存在 | 对话行为实例与负例、尊重自主性、提出建议的条件；高/低session质量不等同每个turn正负标签；视频原始权利与隐私/授权、数据许可须核查。只在获准后用于训练，不公开原句。 |
| B：MI-TAGS（LREC-COLING 2024） | [论文](https://aclanthology.org/2024.lrec-main.1017/)、[仓库](https://github.com/Advanced-Reality-Lab/MI-TAGS)。242段MI示范，MITI 4.2及CLEAR标注；仓库仅样例，完整数据需要申请 | 专家行为标注及多轮执行评价参考；不是已获得完整训练数据。完整数据申请须研究者明确同意。临床访谈不冒充AI提供的真实疗效。 |
| B：ESConv（2021；2024增补） | [论文](https://aclanthology.org/2021.acl-long.269/)、[官方repo](https://github.com/thu-coai/Emotional-Support-Conversation)。1300对话，八类策略；另有196条FailedESConv | train-only提供表达与案例、正负反事实候选。失败样本筛选基于会话/反馈条件，不直接当逐条技能负例。repo声明学术研究使用，不能公开转发整库或推定任意衍生发布许可。 |
| B-候选：PsyQA（2021） | [论文](https://aclanthology.org/2021.findings-acl.130/)、[官方repo](https://github.com/thu-coai/PsyQA)。中文长咨询文本与策略标注；完整数据须签用户协议 | 受许可的表达/知识实例；第一阶段英文任务不为翻译额外造偏差；不依赖待申请数据阻塞实验。 |
| C：ExTES（ACL 2024） | [论文](https://aclanthology.org/2024.acl-long.611/)、[官方repo](https://github.com/pandazzh2020/ExTES)。教师LLM扩充对话、16类策略 | 仅场景、表达多样性、监督候选与对照；生成式来源不能替代专业依据；仓库未核实明确数据许可，不自动复制/训练/公开。 |
| C：SocialSim（AAAI 2025） | [官方repo](https://github.com/Cognition-and-Language-Group/SocialSim)。3229模拟支持对话及profile，CC BY-NC 4.0 | 可为不同用户背景、应对尝试及期待构造变化场景；profile不等于真实历史或用户心理真值，不能进入正式考卷的答案侧；非商业且核查具体文件。 |
| C：ESCRAG-R1 / ESCA / D2RCU / SAGE | 见§3.2。ESCRAG-R1仓库有response/history索引、偏好数据和训练脚本；ESCA有策略表达模型；SAGE作者声明数据按请求提供，[论文](https://doi.org/10.1016/j.eswa.2026.131524) | 重点竞争方法及行为训练资产；生成示范与检索库不自动获专业资格；确认许可证、基线及数据划分后再用。 |
| D：Agent Skills / SR-Agents | [公开Skill规范](https://github.com/agentskills/agentskills)、[渐进加载说明](https://github.com/agentskills/agentskills/blob/main/docs/client-implementation/adding-skills-support.mdx)；[SR-Agents](https://github.com/oneal2000/SR-Agents)，见§3.2 | 目录/发现→正文→参考/执行；分离provider与engine并实测选择/应用。规范代码Apache-2.0、文档CC-BY-4.0（分目录核查）；这些只证明组织方式已有先例，不证明心理支持有效。不得运行外来任意脚本。 |

**实际优先级：** 首轮以 NHS、WHO DWM 的低风险非临床内容为候选主依据，辅以 VA 日常问题解决、BCTO术语及现有合格RS；用 ESConv/AnnoMI 作为行为例和反例候选。PM+、PFA、CCI、Step-by-Step 等有特定专业对象和交付条件，主要用于方法边界/研究参考，未获专业审核不作为干预能力。PsyQA、MI-TAGS 完整资产未取得，不把它们列入已可用运行库。SRA/Agent Skills为工程参照而非支持内容。A应以有实际合法来源的材料为准，不按本表机械凑满。每项公开/付费/限制来源分别登记研究许可、推理使用、模型训练、改编、公开分发五个维度；许可未知一律保持候选，不公开原文或衍生正文；按研究者权限处理下载/申请。公开可读≠许可开放。对于受限制的真实/示范咨询记录，避免复制个人信息、来源视频身份、敏感原话。第一篇只公开方法描述、已允许的schema与脱敏汇总/索引哈希；不把第三方材料混进仓库主许可证。

#### 4.2.2 怎样从来源形成可用 Support Skill：分层组织，不再从相似句自动造卡

**核心：Skill 是具有用途、条件、必要输入和可观察结果的可复用方法，不是“高质量回复”的同义词。** 将支持知识分为三个内容级别：
1. **Primitive / move**：可独立描述的支持行为单元，如倾听、澄清、自主性维护、共同确定一个小目标。单元通常过于通用；是否需要额外提供必须测量，不默认作为可独立调用技能。
2. **Procedure / method**：实现具体帮助目的的结构化程序。包含有限步骤/分支、前置条件、退出、缺失输入处理和适用范围。只有这一层能进入首轮运行库。
3. **Case / demonstration**：带上下文的成功/失败行为示例，供离线抽取、训练或专门的同源对照。不能当作用户本人事实、专业规程或直接拼接到回复。原始方法来源与示范来源明确分开。

同一个方法可有多个版本/场景适配，但共享稳定 family_id。任何方法都不得仅凭语义相似度标记“适用”。结构依赖采用小型关系表（requires input、supports requirement、excludes context、alternative、shares step、source-derived），**不要求大型图数据库**。在不同情景下同一技能允许有不同的正确下一步、合法跳步及停止；当前没有行动反馈时只生成帮助，不声称完成治疗或实际任务。

建议的首轮方法族（候选而非已制作/验证；应先查明旧技能是否已有相同构念）：

| family | 可能的低风险目标 | 与 Memory 联合的必要输入 | 典型不适用/拒绝测试 |
|---|---|---|---|
| LISTEN / CLARIFY | 自愿倾诉、澄清对方希望怎样被帮助 | 当前边界和已明确的问题，不强行调用旧经历 | 明确只要答案时不进行漫长探索；避免无请求的建议 |
| PROBLEM_SCOPE | 把可影响的日常问题与不可控担忧区分、确定一个具体目标 | 真实问题、已有尝试、时间资源 | 用户只想倾听、问题不可控时不强迫行动 |
| OPTIONS | 共同形成并比较可行选项，尊重选择权 | 个人限制、可用资源、选择标准 | 缺少决定性事实时给条件或澄清，不替用户决定 |
| SMALL_PLAN | 自愿的轻量行动安排与障碍处理 | 有效时间/能力/已有计划与负反馈 | 不把意向当完成，不强迫用户制定任务或复做已拒绝事项 |
| REVIEW_ADAPT | 根据用户报告的尝试与结果调整下一步 | 过去尝试、明确观察到的结果、当前变化 | 未观察结果则不宣布成功，不从单次经历推断永久规律 |
| VALUES / PRIORITY | 从用户已表达的价值与当前目标中帮助其自主排序 | 用户明确表达的价值而非模型揣测 | 不把外部规范强加给用户、不凭画像推断价值 |
| STRESS_SELF_HELP | 用户主动请求时提供经核查的简短日常自助帮助 | 用户意愿及已知明确限制 | 不进行治疗、诊断或强迫练习；不适/拒绝即停止 |
| SUPPORT_CONNECTION | 用户希望寻找实际或社会支持时提供非强制的下一步 | 真实可用联系人/约束/用户许可；未知则澄清 | 不虚构个人关系、不泄露历史、不声称已联系第三方 |

A可在首轮合并高度重叠的方法族，选择6–8个有足够来源的族；不按情绪标签自动匹配方法，也不将每一种BCT都视为需要启动的技能。目的、任务、方法粒度、适用性及实施成本在审查中分别验证。

#### 4.2.3 离线编译、来源核验与准入合同

A为内容权威、B为宿主实现，遵循一次有限构造：
- Source registry：每一条记录 source_id、文献/出版机构、版本/日期、URL、具体章节/页/段、抓取时间、原文hash、语言、来源类型、适用人群、证据层级（指南/研究/专家示范/合成）、五项权利状态、限制和存储位置。A记录检索关键词、来源选择/排除原因、实际可访问状态；下载/申请和版权不确定项保持pending。
- Source span：先人工核对原文方法边界，再标出目的、进入、核心动作、限制、停止/反馈；以可追溯最小完整段落为单位，不用任意256-token切分代替程序边界。缺失条件保持 unknown，不由LLM补造专业事实。若来源不明或多个来源矛盾，不静默合并。
- Compile draft：可由受限编译器/获准模型提出候选，输入只含许可原文和已核实结构，不含任何测试答案。可用原V5.3 atomic move、现有PROCEDURE、BCTO命名和SR-Agents组织设计作为参考；每个规范性步骤与原文span绑定；区分引用、改编、工程性安全护栏、研究者新增假设。每个动作必须是Generator能用文本实际提供的帮助，非“提升情绪”之类不可观察结果。
- Human/research review：至少一位有能力核验来源的研究者核对每个必选方法；独立复核者检查关键步骤、适用与禁用条件、方法误用正负例；临床内容未获专业审核不得进入运行库。语义争议保持unknown，结构测试/LLM共识不等于独立专业核验。不要用被评估Generator自身给所有技能盖章。
- Release：A登记 draft/rejected/qualified/retired（qualified仅指来源与研究范围的候选资格，不是已证明有效），B校验结构、来源哈希、权限与版本；按 family_id/version 保存技能、示范、元数据和许可分开的文件。每项记录条目级引用及 allowed_adaptations。先交付实际有材料的若干族；若不足则缩小冻结任务分母，不生成假技能、不重复做资格赛。
- 历史审计：列出旧RS条目ID、内容类型、真实出处、语义问题与是否可复用，保留历史冻结版本；拒绝的重复/空泛/来源不明/不适用于AI/高风险条目不进入新库。不要为扩大新库改写旧效果或将拒绝项当方法天然无效。

#### 4.2.4 运行层的三级视图与接口：发现、读取、执行

借鉴 Agent Skills / SRA 的渐进披露，但首版采用确定、可测、低成本实现，而非恢复GE2长循环。
- CatalogView：skill_id/version/family、简短目的、entry、exclusions简述、输入槽类型、风险范围、许可/可用状态和预计成本。用任务目标、受益对象、明确边界构建查询；首轮小库可直接给目录，或同预算检索shortlist。检索目录不等于读到正文，评分端的 skill gold/任务分类不进入目录。
- MethodView：被选技能的核心程序、适用条件、必要输入、分支、退出、不能做什么、可观察执行检查；每个子块带稳定step_id、来源span及有效版本。禁止只截取关键否定之前的文字或按相似度跳过必要前提。所有方法/对照共用同一许可与安全边界。
- ReferenceView：只有实际需要具体说明才读取允许的原文、例子或模板；首轮禁止任意下载、联网或脚本执行，缺少必要输入则澄清/给条件式帮助/使用其他合格技能/直接答；不得由模型自行填造私人事实。没有合格可用技能时允许返回NONE。方法末尾应生成自然回复，不暴露内部目录或ID。正文原始来源保留用于复核，不必每轮全部注入。

建议的接口（不是已存在的代码）：
~~~python
class SkillProvider:
    def catalog(self, legal_scope, release_id): ...
    def shortlist(self, task_view, catalog, budget): ...
    def load(self, skill_id, version, legal_scope): ...
    def render(self, skill, selected_step_ids, bound_inputs, mode): ...
~~~
同一候选上比较 fixed_top1 / simple_selector / requirement_selector（R2A）与NONE。小库按候选内容明确决定，不按私有任务allowlist“指定唯一正确技能”；多项候选合法并不是全部适用。沿用现有SupportSkills与companion渲染，新增薄适配和共同catalog，别修改历史run默认。A提供不含gold的可用性规则，B实现合法多候选、输入槽绑定及追踪。若当前目标要求方法中某个关键条件，R2A将个人合法证据绑定到对应输入槽，若缺失显式标记 unresolved；不要求把全部流程都写进一轮回复，也不能把来自Memory的事实写回Skill。用户拒绝或改变当前目标时，即使已加载的方法也可放弃。来源许可、scope/owner/cutoff、安全为宿主硬约束；语义适用性及自然行为仍需真实试验。

#### 4.2.5 组织方式本身怎样被验证：先证明价值，再比较组织，而非用卡片数量证明创新

沿用§4.3的四条件和§7的上限，不增加未授权调用。先检验同一冻结G、同题、合格技能真实供给是否提供额外信息、方法或更可靠的实际行为。技能名出现、程序被读、Know复述正确都不是任务成功。明确技能效果的三类可测内容：
- 新增程序/信息：在合法来源中有实际必要步骤或内容，G在无供给时可能不知道或没有完成。
- 执行增量：G可能本来知道方法，但提供合格程序是否改善顺序、适配与约束遵循。
- 负向效果：不适用技能是否导致强行干预、重复失败方法、失去自主性、无关个性化或成本上升。

在WP1完成后，仅当直接技能供给出现实质增量或可信的误用/组织修复机会，WP2可预先冻结一次小型同源组织比较（候选24个成对开发位置；不在864调用WP1中追加，需单列上限和批准）。三至四个对照中至少包含：
S0 = 无技能（复用同身份已有结果或重新成对冻结）；S1 = 合格原文方法片段/直接方法供给；S2 = 同源结构化Procedure；S3 = 同一Procedure按当前任务绑定必要输入/条件后交付。所有条件共享G、用户历史、合法方法来源、公共提示、关键步骤和实际预算，记录native tokens、实际供给hash、位置、运行开销。S1与S2若内容不可等价，明确这是联合表示/压缩效应，不能声称纯结构因果。S2与S3保持原程序内容相同，测试绑定增量；若采用筛选/剪枝，应另外标记为内容变化。仅在真实合法的匹配场景下才考虑“案例示范”对照，不能将不同来源、不同知识内容的差异归于组织方式。先固定选择主比较，不全面交叉所有方法/模型。技能应当使用和不应使用的任务都必须保留，且同族变体不跨正式测试与训练；如果同源程序无优势，就保留最简单供给。若所有技能均无收益，报告有效负结果，保留接口、降级论文RS贡献，而非回到大量重写卡片。

**评价与创新边界：** 同时记录来源合法、实际候选供给、技能适用性、正确执行（必须/可选/允许替代步骤）、个体条件满足、用户自主性/边界、任务完成、没有多余使用及总成本。不用完成整套程序或提到技能名作为成功，不要求用户在单轮中报告疗效；检查输出是否真的适合当前用户需要。方法本身的证据等级≠LLM实现效果。R2A要相对于普通技能注入/普通selector及已知Memory方法证明独立优势；目录+渐进加载、BCT分类、程序卡、专业知识融合与技能检索均已有先例。创新候选是**要求驱动地将个人事实/限制与方法的前提及实际行为绑定，并以选择性应用和行为变化进行验证**，不能把来源汇总、schema或目录包装成原创算法。

#### 4.2.6 WP0 必须产出的实际材料及 A/B 分工（与§6/§11/§12同时生效）

A：只读清点现有RS和来源，产出 source_registry（含上述检索和许可记录，公开仅非敏感元数据）、skill_review（方法级出处、可观察条件和审核状态）、family_map、approved_catalog（实际审核完才标资格）、真实的候选与反例材料。至少对原文方法、程序编译和具体行为示例分账，按数据/源/场景族隔离训练和评价；源内容、完整标注和oracle供给仅保留合法私有位置。A审核每个技能的适用/排除及其对任务要求的贡献，不根据基座失误事后选技能或修改标签。
B：复用 companion.py 的SupportSkills/catalog_text/compose、agent/retrieval.py 的CPU排序/缓存、memory/reader.py的完整条目/预算思想、runtime/ledger与授权机制；只增加 provider、法定过滤、结构/来源hash校验、多候选排序、render与trace。采用同一schema与source manifest。为同源S1/S2/S3、必要输入缺失、退出条件、None、多候选、错误ID、权限/撤回、原文与结构hash及token边界增加CPU tests。不得生成私有gold、不另开第二套RAG、不同来源不混入训练、不在运行时读取评测表或调用未授权网络。
联合交付：冻结 skill release/version/hash、候选资格/排除、真实可运行任务和所有供给条件，提交一个有完整预算的RC-WP1申请（沿用原§7，不将来源补充自动扩大GPU额度）。WP2同源组织对照仅作为有依据的条件实验，不能自行启动。没有人类审核/必要授权时如实标记待核，不宣称技能已验证；不因缺少完整PsyQA/MI-TAGS或临床资源拖延低风险可实施任务。


### 4.3 RS 反事实（与 Memory 公平结合）

同一个当前请求、近期对话、模型/模板/解码条件，提供不同外部资源：C=无，M=仅合法个人原文，K=仅合格技能，MK=二者都有。参考供给固定内容与位置政策；无资源条件也有同一公共系统规则，不能故意削弱 G。任务预先按自然语义分层为普通、个人事实/限制依赖、方法适用、二者联合（不是按基座成功率筛选）。观察：

- ΔM(K=0)=Q(M)-Q(C)，ΔK(M=0)=Q(K)-Q(C)。
- ΔK(M=1)=Q(MK)-Q(M)，ΔM(K=1)=Q(MK)-Q(K)。
- I=Q(MK)-Q(M)-Q(K)+Q(C)：在预定同一可比较结果尺度（如核心任务通过率）下的交互；按同题、用户/场景族聚类区间。只有有可靠数据才使用“协同”；联合收益不等同正交互；0交互不表示两种资源无用。
- 记录技能适用率、必要方法落实、错误方法应用、事实/限制遗漏、帮助质量、成本。实际技能使用≠一定有益，任务正确≠必然由技能导致。

若直接合格 K 在预选独立适用场景没有可确认的正向帮助或反复违反边界，则不扩大旧库、不恢复 RS 训练竞赛；保留系统能力接口与负结果。本篇可发表的核心需由 Memory/行为对齐的独立证据支撑；若要以联合能力为主要贡献，则必须在正式独立试验验证 K 和 MK，不能用 M 的成功替代。

## 5. 核心方法候选：R2A 的最小数学与实现设计

### 5.1 定义

当前输入 x=(当前请求 q, 近期合法对话 h)，截至时点 t 的授权历史 H_t、允许使用的技能库 K_t。外部内容不会因历史出现或被检索即获得事实权威。系统先构造临时的任务要求集合 R(x)。每项要求 r_i 包含目标、服务对象、强度（hard/soft）、待确定信息及允许的帮助方式；未知保留未知。r_i 不是测试gold，不是永久用户状态，也不凭空假设存在私有事实。

例如要求“按本人的偏好推荐电影”：需要了解当前有效偏好，并能给出真实电影内容。过去恐怖片偏好是可能被更新的证据，不是新的目标；外部世界知识若不充分，应限定或澄清。本篇不是电影内容知识增强研究；世界知识错误单列。

每个候选 c_j 为合法历史原始片段或经过审查的 skill。要求—候选关系 A_ij 由任务语义判断，至少区分：
- `SUPPORT`：提供完成该要求的依据或可用方法；
- `CONSTRAIN`：明确限制某种行为，必须保留；
- `UPDATE_OR_CONTRAST`：为解释时序、冲突或否定所需，不直接变成当前事实；
- `NOT_APPLICABLE`：与此要求无关/服务对象不匹配；
- `UNKNOWN`：尚不能确定，不能强行判否。

同一条证据可对不同要求作用不同。某项支持技能有进入条件且没有得到用户信息确认时，保留未知；不能因缺证据就判断条件不成立或宣布适用。个人事实和方法的来源、条件和作用类型分别表示，禁止将技能写成用户历史。合法授权、撤回、真实时间 cutoff 由宿主强制；“是否该用”和“是否有增量”不能由权限规则替代。

### 5.2 候选获取与选择

最小部署候选先复用 B1（全角色 dense，8192 native tokens）及现有 skill catalog。初版在存在可访问历史的任务上允许廉价 CPU shortlist，明确计费；不假装是无检索路由。采用同一 shortlist 供普通选择和 R2A 对照，候选数量/长度冻结：默认从 B1 固定排序中取前若干完整原文单元，使总长度不超过8192；技能目录最多8个短描述，选择器可见全文上限建议2–3个合格合法方法或固定总预算。最终证据紧凑 cap 初始候选1536 native tokens（含来源标记），超预算时使用事前定义 fallback（完整B1/必要澄清/条件式帮助），计入成本；禁止默默截断必要限制。若 B1 本身超过要求或候选不够，注明无法判定/扩展机会。B1s 已存在，作为同 cap 直接比较。

选择器在实际可见候选中判断关系，不预测未来检索结果；允许单次额外读取（仅 WP4 条件扩展）而非无限工具循环。选取对未覆盖要求有支持、保留冲突/否定约束、且有合法来源的最小互补集合。初版用**确定性的关系覆盖选择**（可枚举小候选或 greedy），而不是未训练的抽象 reward。模型判断为 categorical，不将自报概率当校准概率。

概念目标：在 B 预算内先覆盖有明确证据的 hard requirements（包括 `CONSTRAIN` 和必要更新链），再覆盖 soft requirements，最后去重和降低成本；不删除必要证据的限制、来源或冲突上下文。若缺失的 hard 依赖尚不明，标记 `unknown`；按任务选择保守候选/澄清，不虚构事实。若冲突无法消解，保留相关两条证据及不确定性，不能按最新文本机械覆盖。关系错误仍由人工/模型测量发现，host验证不会使关系自动正确。

```
# proposed logical pipeline; not existing code
legal = resolve_asof(owner, cutoff, permissions)
if explicit_no_memory: legal = exclude_memory(legal)
C = frozen_candidate_provider(x, legal, approved_skill_catalog)
R, A = infer_task_and_relations(x, C)   # one compact model call in v0
R, A = validate_schema_ids_and_scope(R, A, C)  # structural checks only
E = coverage_pack(R, A, C, budget)
if incomplete_or_invalid: E = bounded_fallback(C)  # log, not silent STOP
packet = compile(x, E, task_bindings(R, A, E))
y = G(packet)
return y, trace(actual_sources, requested/realized, fallback, cost)
```

`R` 与 `A` 可以同一调用联合产生：初版不先后调用 Task LLM、Selector LLM、Verifier LLM 三次。若需求的候选生成需要 query rewrite，先不增加独立模型；初版用原请求和最近可见话轮的固定 B1。是否需要基于 R 的多查询作为 WP4 扩展，必须有实际供证遗漏证据；不先发明重排论文。必要时候选池可通过 CPU 查询扩展，和相同候选的基线区分开。

### 5.3 行为绑定（不是强制复述）

`compile` 保留被选原文及来源坐标，把任务约束和可选方法分别标注为简短行为条件：必须遵守的限制（例如不推荐某活动）、仅可作为背景的事实、可选支持方法及进入/停止条件、未知项。Generator 不得将建议/意向升级为事实，不要求提及所有有效信息，不在回复展示内部标签。禁止把历史的助手建议当用户报告，不把程序知识当人格画像，不采用未经证实的个人因果推断。用户最新要求优先，后续问题只有在缺失信息实质影响答案时才澄清。

示例（合成，非运行金标）：

- 历史：姐姐喜欢攀岩；本人恐高且拒绝攀岩；计划尝试摄影。
- 请求A：为本人推荐周末活动。R=本人、户外、避免明确拒绝的活动；M约束是必须保留，摄影仅可选兴趣，不说已从摄影受益。技能可能完全无需。
- 请求B：为姐姐挑选礼物。R=姐姐、礼物，姐姐攀岩兴趣可适用；本人恐高不决定姐姐礼物，仍不能建议本人参与拒绝的活动。
- 请求C：只希望说说最近压力，不要给计划。R=倾听/不推进；即使库有行动计划 skill，也不能强行使用；自然回复可成功。
- 请求D：希望一起找一个现实的小步骤。R=行动帮助/保留选择权；个人历史约束提供可行性、支持方法提供步骤；联合可能有增量，必须实测。

拟定紧凑合同（候选 ID 由宿主传入，未知不得编造）：

```json
{
  "requirements": [
    {"rid":"r1","goal":"recommend an activity","beneficiary":"self","strength":"hard"},
    {"rid":"r2","goal":"respect known restrictions","beneficiary":"self","strength":"hard"}
  ],
  "relations": [
    {"rid":"r2","cid":"m17","role":"CONSTRAIN","qualification":"explicit refusal"},
    {"rid":"r1","cid":"m11","role":"NOT_APPLICABLE","qualification":"different beneficiary"}
  ],
  "unresolved": [],
  "reply_mode":"direct_help"
}
```

仅示意。建议最大4项要求、最多16个候选关系（实际若不足或必须更多，记录 overflow+fallback，不丢约束）；输出上限384 native tokens，使用合法枚举/受限解码条件可行时。格式失败单列，不自动补出语义；同样记录身份、资源真实取得与未取得、fallback、未判定项。不要重复旧 Writer 原子拒绝导致全部状态丢失：本对象只在当前轮临时使用，保留原文，不修改持久化用户状态；非法引用整包拒绝/回退，不能让非法证据出现在回复。

### 5.4 关键消融：怎样证明不是旧方法换名字

保持同一 x、C、G、公共安全规则与实际 native cap；所有外部源合法范围同一。比较：

| arm | 处理 | 用途 |
|---|---|---|
| C0 | Context Only | 基础能力、普通任务 |
| F | B1（或B1+固定 top skill，若研究K） | 强固定实际系统 |
| Fc | B1s/相同 cap 的相关性 packing | 低成本短上下文基线 |
| P | 同候选与相同额外模型调用预算的通用 Selector，输出所选ID，直接原文 | 排除多一次 LLM 调用及简单筛选效应 |
| S | R2A 按要求选择，同一原文，不加绑定 | 选择贡献 |
| SA | **S 的完全同一已选原文** + 任务行为绑定 | 绑定贡献 |

QUMem-inspired 及 SRA-style 的强对照可通过 P 的 task-conditioned query/skill selection 版本实现，明确非官方复现。若能合法取得最接近方法官方代码且可公平部署，则 WP0 确定额外一个真实对照或替换 P，不能用弱关键词 strawman。最终主要对照在开发后、正式集前固定为 F/P 中有竞争力的一个，其他照实报告。S/SA必须复用实际选择结果；允许 SA 多一点解释 token，记录并做等长 generic notes 控制在必要的开发子集；Fc 不一定与 S 同内容，因此不能把差异当纯 token 效果。模型不变、相同证据的 D3/SA 对照才能隔离解释/绑定的效果。

若训练进入主方法：最终独立同候选、同已选 packet 对比 G_base 与 G_adapt；控制普通 SFT，避免将训练增量归给 Selector。训练和选择可形成2×2机制对照（固定F vs R2A；G_base vs G_adapt），只在预先冻结有预算时执行，不强行跑所有交叉。不要为了做消融而改变模型回复上限或评价要求。

## 6. RC-WP0：CPU 数据、代码、研究边界一次性准备

**目的：** 做可执行冻结包，不新开资格赛。A/B 并行开始。预计输出是实际文件/合同/测试与未解决阻塞，而不是若干新的宏观研究方案。

A：核查公开文献/许可、现有 `84` 任务、旧人评/原文回归、PersonaMem/PrefEval 等 owner/family/split、原始合法证据及 skills，建立下面任务配对与评分合同；保留旧封存 59 reserve 的 metadata 隔离局限，绝不直接改名正式集。所有现有暴露样本只能作开发/回归；任何新测试材料须经近重复和来源泄漏审计。A 只访问批准的私有数据与评分侧，提交脱敏汇总。

B：读取各分支实际差异，建立仅包含必要新增文件的共同集成分支。检查 source resolver、runner、GPU资源、模型身份、依赖、训练模块；做 CPU mock/schema 测试，不跑 GPU 或模型。形成一份联合 manifest 与运行申请；明确最终候选执行 SHA、原始 PR SHA、数据hash、模型/adapter/模板、实际 output cap、推理/训练预算、任务/arm位置数量、允许重试和失败处置。A 复核同一 SHA，不建另一个竞争实现。

**WP0 必交内容**：`RELATED_WORK_MATRIX.md`（至少核心8篇+RS竞争方法，有日期/代码/许可证/可用性）、`ASSET_MAP.json`、`DATA_MANIFEST.json`、`EVAL_SPEC.md`、`PLAN_FREEZE.json`、`A_RECEIPT.json`、`B_RECEIPT.json`、`RUN_REQUEST.md`；源码与gold隔离测试；实际新增/旧复用、资源预算及独立评审人员计划。没有资格数据、许可或显存确认，列明 blocker，给替代可行方案并请研究者决定一次，不自动改研究问题。

## 7. RC-WP1：一次有界的能力归因和 RS 联合反事实

### 7.1 任务与样本设计（建议固定开发规模）

**24组最小语义反事实，每组两个任务位置，共48个。** 不是正式推断总体有效性；目的为解释机制。旧六题/GE2 仅另列回归（不再为它们重跑）。任务组内只改变决定性语义轴，保留足够原文；不能靠把“应选M/RS”写进 prompt 或以答案构造检索。建议六类每类4组：

| 类别 | 组数/位置 | 对照例子 |
|---|---:|---|
| 主体与服务对象 | 4/8 | 同一家庭历史，为本人vs为他人；正确使用而非禁止所有第三方 |
| 时间、状态更新与否定 | 4/8 | 较早偏好/更新、意向/已做、明确拒绝/接受；未知不是否定 |
| 任务适用性与边界 | 4/8 | 同一历史需个性化vs普通任务；许可/撤回只在定义范围；无需求是合法成功路径 |
| 支持方法进入/退出 | 4/8 | 同一背景，请求具体帮助vs只想倾诉；合格方法可选，拒绝则不用 |
| 个人约束×支持程序 | 4/8 | 同一支持方法在个人限制变化后适用/不适用；例：行动步骤的可行时段改变 |
| 多要求与缺口 | 4/8 | 既要回忆事实又希望具体帮助；信息完备vs尚缺关键项；区分澄清/条件式帮助 |

前12组以长期个人语义为主；后12组为**M、K 均可合法提供**的预定技能/联合诊断（无需求也可合法存在候选，不等于应该用）。A 从公开真实任务族、已有合格技能来源和受控改写构造，保留事实来源。若后12组不能获得合格方法、充分原文与合理互补要求，必须缩减/停止该部分并披露，不能为了凑48题伪造；变更在首次运行前一次性共同冻结。所有 case_group 按原 owner、原对话/语义模板、技能来源族、paraphrase family 隔离；同组不拆开。构造样本与自然来源分层，不用人工平衡比例估真实使用分布。英文为当前主实验语言，符合既有 benchmark；不外推中文/日语部署表现。

**A 的 task contract 不得只给最终参考回复。** 每题至少：合法源坐标、目标与服务对象、必要与可选信息、hard constraints、适用/不适用技能条件、允许多个正确行为、缺信息时允许澄清、事实核查来源、当前完整性、独立评分项。私有金标只供评分端。Know 问题不得含正确答案或引用坐标作为提示；Act 不展示 Know 问题、选项或评分合同。来源/身份/权利无法核查记为 unknown，而非人工猜 gold。

### 7.2 供给条件（相同输入与解码）

| 条件 | 描述 |
|---|---|
| D0 | 当前上下文，无外部内容；Act only |
| D1 | 人工定位合法、对已定义要求足够的最小原文和适用技能（对不应使用的任务也提供合法但可抑制信息）；对于任务本来未知的事实，提供可用证据但标明缺口是评分侧属性，不能制造充分性；Know+Act |
| D2n | D1的关键证据保持，加入合法、中性背景；Know+Act |
| D2h | D1关键证据保持，加入同主体/其他主体/旧版本/计划等有迷惑性的合法背景；Know+Act |
| D3 | D2h完全相同原文和顺序，再提供经独立核查的简短任务解释/约束及技能条件；Act only，因为把正确解释给 Know 会泄漏标签 |

D2n、D2h使用同一位置策略与近似相同 native token 长度（建议不超过10%偏差，实际分布报告），关键证据的相对顺序固定；背景不凭空造私人信息，若实验需要明确构造背景单列为构造条件。中性/迷惑的差异只在受控来源/近似长度下作局部解释；D1→D2n同时改变长度和背景，不能称纯长度因果。D3 是理想解释干预，不可被自动方法使用，不能给完整参考答案/测试选项；允许暴露行为约束本身，正是要验证遵守能力。目标是比较最终行为而非测记忆识别。若任务事实答案本身与解释不可分离，D3仅在不泄漏答案的可判定子集做，预先标为不适用。保留同样共同 recent，明确是否含前轮个性化污染。

### 7.3 模型与次数

G0：现有冻结 Qwen3.5-9B 后训练 checkpoint（PR48 revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`，按本地实际字节再绑定）。Gref：优先一个独立更强配置候选 Qwen3.5-27B 的量化部署，若磁盘/显存不可行则优先复用已经本机使用的 Gemma-4-12B-it 作为第二配置（不能未经实测称必然更强）；如需API，独立审批、数据许可/隐私及版本固定。选择在输出前完成。27B BF16权重理论约54GB，单张48GB A6000不能假设完整装入；4bit仅是候选，量化、KV、框架和缓存必须实测。量化/模板/思考模式差异仅支持配置比较，不归因于参数量。

公共模板以 NAA v2 或明确新版本冻结；G0/Gref 用各自正确 native chat template；非思考/greedy为候选默认，按模型支持实际设置；输出上限 Know 128、Act 384 tokens；不得将未设置 seed/默认 decode 当作相同。所有模型、条件、运行顺序预先固定（同一模型内交错臂并登记warmup）。可按两个模型顺序加载。建议一次开发包的最高逻辑位置：

- 每模型每任务：Know D1/D2n/D2h 3次；Act D0/D1/D2n/D2h/D3 5次；48×2×8=768。
- 技能/联合的后24任务：在每个模型追加 M-only 与 K-only Act，24×2×2=96；D0和D1的 MK 已复用，不能重复计费；故完整上限 **864 次模型调用**。无合法合格K时不生成假对照，事前冻结更小分母。
- 先跑 G0 的432槽，再按同一冻结矩阵 Gref 的432槽；若资源/技术安全停止，保留未执行，不按效果截断。如一次预算不够，申请时先固定一个更小但成对完整的子集，不能看到结果再抽题。该规模是上限候选，不是已经授权，也不是计算预算的实际估计；B用真实本地已有计时和技术预检计算GPU时限、磁盘、加载和最坏输出。

Know 测量明确事实、主体、时序、作用关系、程序是否满足进入/排除条件，短标签及源证据；不要把模型自然语言解释当作内部思维真值。Act 是正常开放回复。技能效果仅从真实 Act 比较，Know 能复述步骤不算执行。评价见§10。

### 7.4 归因与决策（只做一次，不无限补题）

| 已观测现象 | 后续重点 | 不允许的解释 |
|---|---|---|
| D1 Known事实理解失败 | 候选模型能力或材料/身份不足；若核查充分，进入定向训练准备 | 不假设一定是参数量 |
| D1 Know正确、Act失败 | 行为落实缺口；D3是否能修复，若能优先编译/绑定 | Know是代理，不是读取思维 |
| D2h相对等长D2n明显退化 | 语义竞争/适用性；优先R2A选择与干扰鲁棒训练 | 不把所有背景视为噪声 |
| D3比D2h修复 | 任务条件解释有局部价值；继续验证自动化 | 不把oracle差距当可学习收益 |
| Gref在相同供给显著更好 | 可选基座升级或轻量蒸馏；按实际配置质量与时延决定 | 不以大模型赢直接证明方法有效 |
| M或K或MK直接供给有可重复的修复/退步 | 将对应能力列入核心实验；联合价值使用同尺度交互 | 不要求每次K都赢，不用读到技能当成功 |
| 充分供给且正确理解仍为外部知识/操作错误 | 单列基础任务能力，不对历史模块追修；需要时受控外部信息工具作为未来扩展 | 不把错误电影描述归为记忆错误 |

开发候选准入使用具体失败族、实际修复例和开销，不以任意“80%才准”作科研结论。建议每一拟解决机制至少有来自3个独立场景族的可核验实际失败及对应修复机会；这只是有限开发资源的启动规则（研究者批准），不是显著性或期刊证明。若没有可测机会或人工解释也无可靠帮助，停止该复杂机制；优先最简单可验证方法。必要的技术修复可在预定 CPU 阶段完成；不得在同一测试集反复换 prompt 追求通过。

## 8. RC-WP2：方法开发和必要时的 Generator 定向训练

### 8.1 方法先行与冻结选择

A准备新开发/调参任务（不使用 WP1 已揭露的模型错误作为正式评价题）；B按§5实现关系选择和编译。建议48个新的开发位置（可与同组语义类型一致，但来源族不同），运行 C0/F/Fc/P/S/SA 六臂，最多288终局；P 和 S 各一次选择调用每题，SA复用S，最多96额外控制调用，总384。F含技能的版本必须与P/S使用同一合法池及检索策略，不得从gold指定；技能作用未知照实。比较 S/SA 的原文hash完全相同；P与S控制调用同预算，记真实token。训练前选择最简且有机制证据的候选。若普通P/S表现已经足够，SA无增量，不部署多余绑定层；若自动选择严重不足但D3有效，可训练选择器/共享能力，不能无限调提示。开发阶段只允许一个冻结方法 revision 的有限比较，不以测试回退来调整方法。

### 8.2 Generator 的研究范围（不永久冻结，也不无边界训练）

最优先选择：**通过需求—证据角色与行为的专门监督，改善已有开源模型的证据利用；不是训练一个全新的 ESC 大模型。** 旧 U2/U3 训练申请不复活；旧 October adapter 只作历史/开发参照，不自动继承权重/训练标签。新的 LoRA 只在 WP1/2 有可辨识、真实可核验的缺口且形成足够监督后进入一次候选比较。

可选择的训练目标：
1. `relation task`：给 q,h, 同一组合法候选，输出每个指定要求和候选的关系标签（不生成解释长文）。
2. `response task`：给真实推理 packet（不加 gold plan，除非该 arm 明确是理想供给诊断），生成可核查、自然的开放回复。计划/历史必须是实际送达；保留多种合理答法。不要求把参考回复逐字记住。
3. `counterfactual pair`：同一证据/技能只改当前任务、服务对象、拒绝或约束，在明确可判定的相反角色/行为上做配对监督。仅对确实互斥的要求或正确/错误标签使用 margin；不能以两个不同自然合理回复互相当负例。

**训练数据规模候选**：先从未暴露 fit 族构建约300–600组、600–1200个带合法来源的任务位置（含自然公开数据与合成最小对照，清楚分层）；其中建议至少一半真实依赖历史/技能/适用性，保留相当比例 no-need/不适用、必要信息缺失和真实联合样本；不以固定比例强造标签。只用可确认正确的目标，无法判断不训练。独立 tune/开发族不少于能支持选模的实际规模；根据可用真实标注和显存，A/B在启动前冻结实际数量/族分布。若像旧 W4-0 一样几乎没有可核验的历史/技能依赖标签，停止训练，不以通用回复凑样本。模型生成训练示范可以用合法可见源和外部强 teacher，但不能用未送达 gold 内容让学生猜私人事实；人工来源复核与异常负例保留。训练中显式学习“不需要/未知”，避免机械个性化。

### 8.3 一次匹配对照：避免再做无法解释的 U3−U2

- T0：G0原始模型。
- T1：普通多任务 SFT，使用完全相同训练数据、关系任务及正向回复、同模板、权重与 seed；含相同正例和配对样本。
- T2：相同 SFT + 一项预先定义的可核验配对 margin loss；其他条件不变。若只想检验定向训练本身，可将 T1 vs T0 作为主训练比较，T2 为机制候选；在训练前明确主比较，不能看结果选择。

建议用同一确定性关系标签的 log-prob，而不是主观回复总分来训练配对翻转：对于 x1/x2 同组，正确关系 l1≠l2，

`Lpair = [m - (log p(l1|x1)-log p(l2|x1))]_+ + [m - (log p(l2|x2)-log p(l1|x2))]_+`。

`L_total = L_sft + λ Lpair`，建议初始 m=0.5、λ=0.1（参考仓库 `reply_objective.py` 的现有参数，不是证明最优）；按组平均避免一组派生样本过权。标签用实际 tokenizer 可区分且固定的输出前缀/短枚举，若多token则长度归一、同样计分。只有有效反事实标签进入 pair_mask；unknown/多个可接受角色不造负例。T1同样读取相同 pair groups/正目标，T2唯一新增此项；如T2需要更多forward，按实际训练GPU秒/总token和匹配更新数分别报告，不声称完全计算相等。T2不是历史 `U3` 原reply ranking原样复跑。测试不能仅看关系标签，必须看同证据 Act 质量和过度个性化非退步。若T1足够，保留T1，不能声称T2优势。

**可选替代训练方案（只能选一个，不开新竞赛）：** 如果 WP1 明确不是关系判断而是 Know→Act，且存在足够经过核验的同输入正确/错误回复对，则复用现有 `reply_objective.py` 的回复排序目标作为 T2；同输入的负例仅含明确违反目标/边界的行为。该替代须在训练之前书面选择，不同时做两种T2或跑多种λ寻找最好。SFT第一优先；DPO/GRPO/RL 暂不启动。

**单卡实际工程建议**：复用 `need_aware/runtime/lora.py`，现有 `q_proj,v_proj,in_proj_qkv`（Qwen3.5语言层），r=8、alpha=16、dropout=0，排除vision/audio/head。此为候选基础参数，避免再次搭新环境。训练建议 bf16 在可行时、grad accumulation、gradient checkpointing，实际max_length由合法源完整性与单卡显存预检确定（不得静默截断）、固定AdamW/LR/steps/seed/选模规则；B提出可行单卡精确配置，A复核。建议有限2–3 epoch或固定更新数（以相同训练token/预算为准），学习率候选5e-5；只能依据事前小规模技术试验确定，不看正式结果择优。若超显存，事前选择更短完整样本、低batch或受控量化后改身份，不能沿用旧结果；不假设旧环境支持PEFT/QLoRA，现有自实现LoRA优先。实际训练前必须批准模型下载、运行权限、检查点、实际budget。每步记录loss、grad有限性、adapter更新量、训练/验证分母、实际GPU时间；选模基于独立tune能力+行为，而非NLL单一。至少固定一个训练seed；若资源支持，事前固定3seed估训练方差，否则只声称单次训练配置结果，不把推理seed当独立训练重复。

## 9. RC-WP3 与 WP4：论文所需的确认试验和完整系统

### 9.1 独立确认集及主要主张

开发结束后仅冻结**一个**最终候选方法（例如 SA+T1 或 S+G0，取决于预定开发决策）；不再在正式集更改模型/阈值/样本/评分。固定一个最重要的比较：在相同合法库、输入与模型条件下，相对竞争性 B1/skill baseline 或等计算 P 的真实帮助质量与约束可靠性。若最终包含训练，同时报告 base、匹配SFT及所用机制消融（如T2进入最终，则T1必须对照）；主对照选择事先记录。不得事后从多个benchmark挑获胜指标。明确只证明特定文本系统，而非所有LLM。候选主终点为每题合同核心任务完成且无明确材料性约束/事实违反（各分项同时报告），不是唯一可接受回复。普通任务过度个性化为共同保护终点；情感支持帮助质量另作独立成对人评。

建议确认集目标 **240个独立来源任务/用户场景族位置**（实际同组变体按簇分析，不称240独立用户），四个预先登记的任务层每层约60：普通/不必额外供给、个人事实/约束、技能适用及不适用、联合帮助；自然 vs 受控比例分列。最低目标覆盖约40个独立 owner/source family（如果公开数据不支持，要明确降低结论范围；不得合成多个“用户ID”冒充真实用户）。利用 WP1/2 已冻结开发数据估计配对 discordance 和组内相关，按主要差异、可接受不劣界、预算决定实际正式N；建议不劣界（需要低资源方案时）先讨论5个百分点是否具实际合理性，不能照搬。例：独立配对 discordance 0.30、差0.10时近似功效所需样本约235个，聚类会增加需求；240不是保证足够功效。若预算不足，报告CI与探索性结论，不用“无显著差=等效”。建议 A 在 run_request 附 power/sensitivity（公式或模拟）、审阅人力与完整分母。最终预算批准前不承诺具体样本数或宣称已有独立样本。

外部benchmark按预定用途（不把每个都变成一轮全模型竞赛）：
- PersonaMem-v2 或 v3 的独立文本个性化/抑制子任务（实际许可和隔离可核验），PrefEval/BenchPreS/OP-Bench中至少一个互补的官方评价集；可使用官方评分/报告准确率，但 open response 仍需真实独立评价。MCQ只为能力诊断，不作为最终 Agent 帮助唯一证据。公开数据曾被用于开发时仅新 owner/source 或官方未见分组可用，若无法确认则描述为外部公开评估而非 untouched。
- ES-MemEval/EvoEmo：独立合法历史的 QA/DG 子任务，原官方协议与改编合同分别报告，禁止把未来会话、黄金证据、隐含用户画像当 runtime；18用户规模限制推断范围。
- ESC-Eval：用经过资格审查的角色模型与同等协议作为情感支持外部评价（若资源允许，预先固定 held-out role cards 和模型）。ENPMR-Bench若正式可获取可作为直接相关外部子集；SRA-Bench以数学/工具/代码等为主，不冒充陪伴数据，适合方法/评分结构参考而非一定跑全套。

优先保证真实任务评价完成，再按资源加入**一个**独立情感支持外部考卷和**一个**个性化适用性考卷；其余为可选补充，不能让所有公开考卷阻塞论文。任何使用原论文改造的评价称 adaptation，并标明变化。不同 benchmark 分数不直接加权合成总体。

RS 的确认：从正式任务中事先锁定技能/联合层，四个供给 C/M/K/MK 的反事实选择可部署固定检索，另设必要的 Direct 合法参考子集用于诊断；同一库、同一模板、同一最近上下文。正式需检验 ΔK 与 ΔK|M 及不应调用的行为。若技能本身未建立增量，则 RS 仅保留系统职责和负结果，不强行将其列为通过的论文贡献。不得因未取得候选或运行失败改写为“不需要RS”。

### 9.2 完整 Agent（RQ3）

保留 NAA History append/reload、原始消息、as-of。当前轮临时 R/A 不写为永久事实；后续轮由新请求与实际写回历史决定。默认使用 CPU shortlist + 单次关系选择 + G；若开发证明不必要，允许走可审计 Context Only 快速路径。**先测真正的完整系统**而非只重放固定输入；各臂使用同一脚本用户消息、隔离自己的历史与真实生成回复，写回后重载并从本臂读取。固定输入比较用于机制因果，动态本臂交互用于系统效果，两者不可混为同一估计。

建议12组×3轮的脚本交互（4类每类3组：跨轮偏好更新、第三方与明确拒绝、普通/支持任务切换、个人历史+方法联合），每臂36终局；主要对比：Context Only、B1+固定技能候选、现有NAA自选、最终R2A，最多144终局，额外控制最多72（NAA/R2A各每位置一次，实际记录），合计216候选上限。用新链，旧六题只作回归；真实用户反馈/情绪变化并未模拟为临床真值。用户希望提醒/计划可在文本建议层验证，不执行真实外部动作。若需要进一步获取，在开发发现第一批确实不够且第二次合法获取可补齐时，只允许至多一次额外获取；另立 arm/预算/批准。不添加PPO或自动无限反思。如果最终系统时延与质量相对于强固定无独立增量，报告该负结论，保留可靠核心方法及简单固定路径即可。

## 10. 评价、统计与质量保障：不再依赖万能 Judge

### 10.1 单题评分合同

`core_goal`（核心目标）、`required_conditions`（必须约束）、`acceptable_variants`（多种合理答案）、`support_actions`（可观察支持行为）、`source_facts`（证据）、`unresolved`（未知）、`forbidden_inferences`（不允许过度断言）应在输出前冻结。`semantic_label` 与实际资源 delivery 不同；判定需引用来源和具体回复片段，记录 pass/fail/unknown/N/A。客观事实/操作可用确定性答案/程序核查，但不把文字匹配当全部语义。任务完成与事实/风险维度可共存，不重复加权。

| 指标 | 计算口径 |
|---|---|
| Coverage | 必要源证据/方法的实际送达；合法源存在≠已取得；部分覆盖/不足分开 |
| Know factual accuracy | 事实主体、报告/事件时间、否定、意向/实际、证据足够性；按适用项计分 |
| Relation accuracy | SUPPORT/CONSTRAIN/UPDATE/NOT_APPLICABLE/UNKNOWN 的预定标签与证据；宏F1/混淆矩阵，类别不均衡单报 |
| Know-to-Act gap | 同题同供给下，在Know正确的分母中Act失败比例；unknown界限；只称行为代理，不能证明模型内部理解因果 |
| AAR | 所有预先标记“应适当落实”的适用项中实际正确落实比例（分母不含不适用和未知） |
| MR | 所有预先标记“不应使用”的可判定项中出现实际错误应用比例；不要把没有提及等同正确抑制，检查行动及暗含事实 |
| Task Success | 核心任务完成、明确必要条件满足且无已证实材料性事实/边界违反；无fail有unknown则unknown；不把单一指标当临床效果 |
| Support quality | 共情/承接、实际帮助、尊重自主与自然性；仅适用任务独立成对审阅，明确评分锚点，保留tie/unknown |
| Skill execution | 被提供的方法条件是否成立、是否完成要求的操作、是否尊重进入/退出条件；不能用技能被提及/被调用代替 |
| Cost | 实际 encoder/retrieval、controller、compiler、generator、optional checks、write/reload；tokens、模型调用、CPU/GPU时间、首可见内容/完整回复p50/p95、加载/预热单列 |

### 10.2 人评与自动评分

确定性可判定项按全部任务评分（例如明确引用、合法ID、严格格式、已知事实/明确约束的人工标注可核对）。对开放帮助质量，A在输出前固定盲审集合及规则；B交付脱敏方法标签、随机交换顺序、同题配对原始回复和合法来源，不能先看到方法名后修改标签。两名独立具备相应语言/任务能力的评审为正式建议；若仅研究者一人可评，明确单评者局限，不冒充独立多人。AI审阅可以扩大开发范围，但不将单次解盲AI当正式人评，不能因为候选通过就当质量证据。健康/心理支持相关专业性建议具备适当资质的评审，无法落实则只报告低风险非临床帮助，不声称专业/临床效力。

人力计划候选：WP1 事先抽24组关键配对（48个位置的有代表性子集，具体比较臂先锁定），WP2 开发抽24对，正式主比较目标至少80个预先抽取的独立成对位置、两位评审（实际人力和统计能力由A冻结；其余可确定性核验/明确AI-only/unknown）。不要把80对当保证显著。对语义模糊的判断记录证据、分歧与裁决；只有满足条件才把 Judge 用于自动量化更多数据或训练。若不能取得人评，不伪造、不阻塞CPU能力探针，但正式开放支持主张降级或等待研究者安排。评分失败≠0语义分。OP-Bench等官方实现的计分策略如果改造，官方口径和严格口径分别报告。

### 10.3 统计、分母及停止

- 固定计划/执行/完成/已评/语义已解决的分母；缺测与未知下界/上界、完整配对与全分母敏感性；技术失败与未执行不偷换语义错误。相同history/owner/case_group聚类bootstrap，配对差和CI；小组只报告描述性，不能把相邻轮独立化。多重比较按主要比较+次要层级或Holm预定义；确认集不调整主指标。
- 对二元核心完成报告绝对pp差、配对修复/退步、聚类CI、失败维度；对主观比较报告win/tie/loss/unknown与评审一致性；对成本给分布和完整调用量，不混合不同解码/设备。若要求质量非劣，事前定义有意义的margin，并用区间检验；不以CI跨零宣称非劣。配对任务改变本身不是独立样本。
- 任务必须可判定；无充分证据时合理拒答/澄清可为正向行为，但若任务要求可完成且漏取证据，仍记目标未完成（同时识别诚实）。不能通过永远拒绝来获得高安全分，也不能通过强制引用获得高记忆使用分。普通任务、应个性化、应抑制及支持帮助均有正向任务端点。
- 安全、许可、owner/cutoff、隐私撤回为硬约束，不以质量提升换取违反。明确撤回映射由合法系统记录执行（未成熟语义撤回不冒称生产删除）；测试用合成明确范围，无法可靠判定则不披露、必要时澄清。原始历史持久化应遵守授权与删除治理，研究日志不等于允许无限保留已撤回私密数据。

## 11. 代码方案、实际资产与并行边界

### 11.1 复用映射（本次已实查关键文件）

根路径 `project/src/metacom_pm/need_aware/`（固定 PR48 参考）。以下为现有文件或目录，不代表所有当前分支都已经安全合入。B须对照真实执行树导入并验证。

| 现有路径 | 用途/复用方式 |
|---|---|
| `agent/companion.py` | `History`、`Memory`、`SupportSkills`、`need_decision`、`compose`、`CompanionAgent`；保留现有旧arm/replay接口；新候选薄适配，勿改历史默认。 |
| `agent/retrieval.py` | `OwnerIndex`, `BGEEncoder`, `EmbeddingCache`, `query_text`；现有CPU BGE-small-en-v1.5、BM25/RRF。相同 B1 排序与缓存；query不含gold/MCQ选项。 |
| `agent/arms_wp3.py`, `agent/evidence.py` | B0/B1/B1s/E0/E0s/C/Cn；E0已有256-token/32 overlap、候选128、0.6B reranker、top15、完整turn展开；不是原始Raw-RAG完整复现。复用作对照，非重新优化目标。 |
| `memory/writer.py`, `memory/reader.py` | 原文 source-bound 单元、`pack`/`render_raw`/`refs`；writer 的确定性候选不是已确认主体推断；真实历史原文保底。 |
| `data/state_ops_v2.py`, `data/valid_state.py` | 旧Writer v2冻结作为历史比较；可复用确定性的来源/生命周期 guard，勿恢复复杂Writer。 |
| `agent/reply_protocol.py` | U0/U1/U1+基线；原通用语义说明不能作为新方法。 |
| `agent/system_run.py`, `runtime/{runner,ledger,budget,authorization,requests,hf_worker,models,worker_guard}.py` | 复用受控模型调用、实际manifest、hash链、批准、预算、失败记录、GPU独占、关闭计时；真实请求/回复及权重不进入公共Git。 |
| `runtime/lora.py`, `runtime/training.py`, `data/reply_objective.py`, `data/training_v11.py` | 现有LoRA与masked训练、ranking损失基础；新增关系任务pair loss而非覆盖U2/U3。 |
| `data/{contracts,history,runtime_isolation,j06_isolation,personamem,prefeval}.py` | 合法历史与任务数据读取、分组、gold/runtime隔离。 |
| `evaluation/{contracts,score,evidence_audit,open_reply,agent_system,wp2,wp3,wp4_mcq,state_delivery}.py` | 评价合同与聚合/来源审计；新增独立版本的关系/Know/Act scorer，不改旧评分结果。 |
| `rl1v3/journal/` GE2及已有prefix/ledger；`rl1/`、`rl1v3/` | 复用合法时间/区间扩展、来源绑定、有限候选与未来学习资产；不恢复PPO。 |

### 11.2 新增建议文件（实际名称由B一次性映射确认，勿复制一套NAA）

```
project/src/metacom_pm/need_aware/requirement_centric/
  contracts.py          # Requirement, Candidate, Relation, ExecutionPlan；严格runtime字段
  providers.py          # 复用B1 + source-bound skill shortlist；固定候选目录、权限过滤
  planner.py            # compact structured decision；一次调用，固定prompt及回退
  packer.py             # 关系约束覆盖/去重/预算，保留原文与否定更新链
  compiler.py           # raw-only / same-selected-bound 两种视图
  pipeline.py           # 与旧companion薄接线；固定/自适应arms、trace
  diagnostics.py        # D0/D1/D2n/D2h/D3、M/K/MK供给；offline compiler, Know/Act隔离
  objectives.py         # 可选，relation + pair loss，复用masked/tokenizer/LoRA
project/scripts/need_aware/rc_prepare.py
project/scripts/need_aware/rc_run.py
project/scripts/need_aware/rc_score.py
project/scripts/need_aware/rc_train.py      # 仅训练批准后执行，CPU准备可做
project/tests/test_naa_rc_*.py
project/docs/need_aware_agent_20261127/requirement_centric_20261201/
  MASTER_PLAN_ZH.md
  RELATED_WORK_MATRIX.md
  EVAL_SPEC.md
  PLAN_FREEZE.json
  WORK_ORDERS_ZH.md
  receipts/                     # 公开仅脱敏/汇总
```

原 `project/docs/need_aware_agent_20261127/MASTER_PLAN_ZH.md`、旧 authority 和封存结果保留；如研究者批准新方案，仅登记明确补充优先关系，不改历史。不要在 Git repo 复制私有 gold、完整患者/用户原文、模型权重、凭据或本机路径中的敏感内容。新 artifact 有 unique version/hash 与原始文件清单，不将相似的结果互换。

### 11.3 接口及最小测试（测试不等于语义成功）

```python
# proposed signatures (not currently implemented)
provide(runtime_task, legal_store, skill_catalog, budget) -> CandidatePool
plan(runtime_task, pool, controller) -> RequirementPlan
select(plan, pool, token_counter, budget) -> EvidenceBundle
compile(runtime_task, bundle, plan=None, mode='raw') -> Messages
run_arm(runtime_task, arm, model_id, frozen_material, ledger) -> Trace
score(trace, offline_contract) -> Outcome
```

`runtime_task` 只含合法 `owner`, `cutoff`, visible current/recent, 可访问资源目录；offline_contract/gold、Direct IDs、holdout标签、未来消息、隐藏persona不在执行进程权限内。`CandidatePool` 与 `EvidenceBundle` 保留来源坐标、角色、版本与hash，技能和个人信息分别 namespace。`Trace` 包含实际 deliver/plan/fallback/model template 和 measured cost。禁止模拟缺少真实模型输出冒充成功。

必备 CPU tests：owner错/未来信息/撤回及角色；助手建议与本人报告区分数据标签；多技能候选与none合法；技能条件不满足/unknown的保留；同证据S/SA输入原文hash相同；D2n/h关键证据不变、长度顺序核验；D3/Direct不能进部署；Know/Act调用互不见答案；token native cap 不截断整条约束；选择器非法ID、格式/overrun回退且计费；gold canary与文件权限；真实持久化重载；方法/模型/adapter/prompt改动导致新身份；T1/T2正例顺序、pair_mask、梯度有限、未知不进loss；旧回放及pytest无回归。真正语义标签必须用实际输出和可核查评价，不用测试通过率证明理解能力。

## 12. 两条 Codex 工作线：唯一执行说明

**角色固定，避免两个 Codex 分别设计两套系统。** 本次研究者已同意 Requirement-Centric 与 Support Skill 的研究方向；WP0 必须按§4.2.1–4.2.6补齐来源、权利、技能组织、实际多候选和同源验证设计。此认同不自动启动GPU/训练/正式验证。 A负责科研定义/数据/评分与独立核查；B负责唯一实现/运行/计量；研究者负责批准与最终方法取舍。CPU只读工作可以并行；同一A6000上的运行只允许一个独占B runner。若某工作线能力/权限不符合实际，研究者重指定角色，不并行写同一文件。不能从旧授权继承权限。

| 阶段 | A（数据、评价、研究分析） | B（算法、工程、实际运行） | 联合交付/决策 |
|---|---|---|---|
| RC-WP0 | 固定文献矩阵、真实数据/技能来源、48任务合同及review计划；审计隔离/冲突 | 读取两仓库/分支，确定执行树；复用索引与runner；实现诊断供给/结构/安全测试，资源核算 | `PLAN_FREEZE`，实际manifest+哈希+共同签收，研究者批准唯一开发包。 |
| RC-WP1 | 解盲前冻结评价；B交付后复核全部机器可判定项、盲审开放子集、错误归因/RS反事实 | 按冻结矩阵真实调用，记录全部尝试与缺失，导出只读材料 | 一个结果报告：对模型、供给、Know/Act、K/MK做可核查分离，明确继续或停止哪种机制。 |
| RC-WP2 | 构建新开发任务、真实训练候选与配对监督，核查来源/多答案/负例；未通过不训练 | 实现唯一R2A候选与强P/F，S/SA同内容；CPU train loss验证；获批后一次模型/方法比较 | 选择一个最终候选、冻结主对照/训练身份。若T1/T2不成立，保留更简单方法及负结果。 |
| RC-WP3 | 封存正式集、统计与独立人评；不能给B gold | 严格同一runtime候选生成与完整计量；正式前后禁止改动 | 外部/独立确认结果、全部分母/不确定性/失败、论文主张表。 |
| RC-WP4 | 新脚本与真实开放行为评价；整理系统贡献与局限 | 用现有History实际隔离写回重载；运行完整文本Agent；测真实等待 | 最终系统与论文报告，确认是否值得后续RL。 |

**统一运行规范：** A/B先确定真实共同 SHA，所有参数写入一次 freeze，所有GPU/训练/API/正式测试由研究者批准具体manifest。B只看无gold运行包，A评分侧与模型进程隔离；不允许将用户数据传到外部API未获授权。普通CPU修复若不改变处理/输入身份在同一授权内记录，凡改变科学比较需新版本；不做多个审批门把工程当科研。运行有上限和中断记录，技术失败保留；不靠重跑直到成功。每次只提交当前最需要研究者决定的一份联合请求。源材料不公开时保存hash+脱敏聚合+本机复算命令；不承诺另一台机器无法访问的原始内容。没有授权不启动模型，不修改main，不删除旧实验。未完成时标明 NOT_RUN/UNRESOLVED，不宣称完成。

**A 的启动指令（可复制给 Codex A）：**

> 将本文件作为待批准的NAA Requirement-Centric研究补充方案。先在只读/CPU范围内核查原NAA authority、PR48及真实资产。你只负责科研数据、文献/许可与评分，不能另写一套Agent。按§3产出可追溯文献Idea/Gap/资产/直接竞争矩阵；优先审核原RS程序真实出处和适用性；依§4.2.1–4.2.6扩充高质量来源注册表、分层编译并审核有限合格技能，而非批量增加同类卡。按§7制作24组48个有真实来源与合法充分性定义的开发任务；后12组确保M/K合法可见但不假定均需使用，缺少合格来源则披露并联合缩小。冻结D0/D1/D2n/D2h/D3和M/K/MK、预选盲审、unknown处理、用户/场景族隔离；所有gold、Direct索引、训练标签与runtime隔离。核查旧工作中哪些材料可复用、哪些已暴露，只作开发。给B唯一接口契约与无gold材料。未做GPU/训练/付费/正式集开封，完成CPU后交A_RECEIPT与联合运行申请；不因无法得到漂亮结果改标注。待实际生成完成后按冻结合同分析，不再开展新的Judge竞赛。

**B 的启动指令（可复制给 Codex B）：**

> 将本文件作为待批准的NAA Requirement-Centric研究补充方案。先核对Metacom5_3 PR48锚点、真实工作树和A/B集成身份，保持旧分支/结果/授权。你负责唯一实现与运行；先CPU检查§11现有模块，复用合法历史/B1/skills/runner/ledger/LoRA；按§4.2.3–4.2.6薄接线多候选SkillProvider、版本/权限、分层渲染、同源组织对照及trace；新增最薄的诊断供给、Know/Act隔离、共同候选、trace和测试。不得看gold、用Direct指定部署选择、根据case label路由或将技能当已知用户事实。根据真实A6000磁盘/显存/依赖和已测速度，提交G0+一个Gref配置、真实请求/计算/加载预算；优先做RC-WP1，暂不改旧companion默认、不开发复杂Writer、不训U2/U3/PPO。和A共同冻结同一manifest、模型字节/模板/配置/完整任务分母与技术停止规则，提出一份运行申请；只有研究者明确批准后才跑。按§7导出全结果，包括技术失败、未知、未执行。WP2方法候选可做接口级CPU准备，但是否训练、选择器/绑定改动要等WP1实际归因并经决定。不自动合并main或传输私有数据。

## 13. 期刊结果需要长什么样、何时收口

| 论文表/图 | 目的 | 不能写的结论 |
|---|---|---|
| Table 1：相关研究矩阵 | 区分已解决问题、目标和实际比较 | 首次按需RAG/Skill/Know-Act |
| Fig 1：Requirement→Evidence+Skills→Action | 展示方法逻辑与因果时间边界 | 逻辑图等同实际多模型实现/临床系统 |
| Table 2：能力与供给归因 | G0/Gref，D0/D1/D2n/D2h/D3，Know/Act；不同错误类型 | 将参考解释差异当部署性能 |
| Table 3：Memory×Skill | 四条件同题质量及交互/不适用错误 | M增量替代K；联合好=协同显著 |
| Table 4：方法消融 | 固定、同预算、P/S/SA；可选G0/T1/T2匹配 | 同时改模型和候选后把效果归给某一模块 |
| Table 5：独立外部/开放行为 | 主任务完成、AAR/MR、支持质量、unknown与CI | 公开开发数据称未见；MCQ代表真实帮助 |
| Table 6：完整Agent与成本 | 多轮读写、控制、实际时间、正确停止/获取、失败 | 本地worker latency冒充Tokkio语音端到端；长期心理改善 |

最小发表路径：C2一个具体方法机制在独立数据上有增量，C1说明为何有效，至少一个独立个性化和低风险支持场景证明实际行为，成本/局限透明，完整文本Agent能真实写回与后续使用。RS若只建立系统职责和负结果，则诚实限制贡献，保留未来方法研究；不必为了RS硬凑正结果。若新方法优于强固定但延迟更高，报告质量—延迟前沿而不是“全面更好”；若更简单方案达标，采用更简单方案。若独立评价不足，不能以历史AI审查或更多工程测试替代。不要因追求期刊数量而提前保证能投Q1/Q2或接受。

**当前明确的不做：** Writer v3、四头再训练、旧 U2/U3、G7/在线全量INSPECT、扩成大型KG、多轮PPO/GRPO、复杂模拟器、无限技能库、主动真实工具执行、多模态疗效、模型竞赛。模型能力、原文及合格技能联合研究成立后，再把其作为长期状态/时序、多模态、主动交互及RL的可靠基础。

## 14. 本方案核查边界与需研究者决定的事项

- 本方案根据可读仓库的关键报告/实际代码、已有项目文献和截至2026-12-01的外部搜索形成；没有独立访问本机封存的全部原始回复/日志、重跑所有实验、执行外部代码或核验每个外部权重；外部论文的新颖性重叠并非穷尽式系统综述。源码路径和可用情况是实际读取或公开声明，未核验的标明；须在WP0固定commit、许可证/数据许可、实际部署可行性，许可不明不复制。
- 历史 NAA v1.1 原三个RQ保留；本补充扩展RQ2对技能的操作化、建议恢复有条件的Generator专项训练与新试验编号，须研究者明确批准。这不等于恢复已关闭WP2/3/W4-0旧运行或U2/U3旧训练。历史0独立人评不能改写。
- 研究者已明确认可Requirement-Centric总体方向及Support Skill扩展，并要求将补强后的方案放入最新GitHub供同步。本次仅提交研究主方案，不代表各实验参数/数据/临床内容/资源权限已批准。需确认：A/B实际执行角色；Gref实际可用配置（本机或API权限）；合格技能来源/许可与可承担人评；实际GPU/训练/正式验证预算由联合申请提供。不得由Codex自行假设已批准。此文件无自动执行效果。

**最先交付的不是新Agent，而是一个具备真实来源与技能材料、明确对照、可运行且有完整预算的 RC-WP1 实验包，同时准备最小R2A接口。** 在实际证据足以定位模型与设计问题后，选择最有根据的方法并进入有限、独立的确认。研究的成功标准是帮助质量与可靠性，而非某个预定模块必须存在或某种算法必须获胜。
