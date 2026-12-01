# RC-WP0 相关研究与可用资产核查

核查日期：2026-12-01。研究权威为 PR #49 `3d5652e37ff23786769f7425496f798212960ce8`。本表只做主方案既定来源的一轮有限核查；论文信息、仓库文件可访问、代码可运行、数据有使用权限是不同状态。未运行任何外部模型或训练。Git blob 是本次读取的文件身份，不冒充整个仓库固定 commit；原文抓取及 GitHub 返回值保存在 A 私有 source_checks。

## 核心八项

| 工作与所核版本 | 实际取得/未取得 | 许可与可运行性 | 对本项目的直接约束、可公平比较的方式 |
|---|---|---|---|
| [QUMem](https://arxiv.org/abs/2608.16168)，2026-08-17 预印本 | 官方摘要页；query-conditioned episodic facts/preferences/insights。未确认官方代码/权重 | 论文网页可读不等于代码/训练数据授权；未可运行 | 不能称首次需求驱动记忆。可预注册同候选、同预算 QUMem-inspired 选择提示，须称 adaptation，不称官方复现 |
| [ENPMR-Bench](https://aclanthology.org/2026.findings-acl.2080/)，ACL Findings 2026；[实际仓库](https://github.com/xingqwq/ENPMR-Bench) | README blob `bf0f62790105eae3523b09f751eedf9811df7dc1`；既有资产记录 commit `f46921bc42c14c1cc57d68a364bee7a3a7dcc1d2`、50 personas/2692 dialogues/11846 memories。本次没有重读这些对话 | 许可证未确定；本轮不导入。主方案的 `xingqgw` URL 与实际 `xingqwq` 不同，不能因拼写404推断不可得 | 情感需求与支持记忆已有关联方法；隐含需求不是用户心理真值。缺结构化时间的目标不能假装具有真实 as-of。可作为以后获许可的 adaptation，当前不阻塞 |
| [Know It, Act on It](https://arxiv.org/abs/2607.29433)，2026-07-31 预印本 | 官方摘要页；16 systems、5 memory architectures、1000 preferences，配对 Know/Act | 官方代码、数据许可未确认；未可运行 | Know/Act 思想不是原创；本研究扩展到事实作用、方法进入及实际开放帮助。Know 是行为代理而非内部思维证据 |
| [BenchPreS](https://aclanthology.org/2026.emnlp-main.1040/)，EMNLP 2026 | 官方论文页；偏好适用/抑制、第三方任务、AAR/MR | 本轮未下载数据，具体许可与隔离待核 | “记住不等于应该用”已被测量；需要同时报告应遵循和应抑制的行为，不能只奖励个性化 |
| [OP-Bench](https://github.com/yulinlp/OP-Bench)，EMNLP 2026 | README blob `05893b16ef47a2dcf49318aac46a7cd64552cbc6`；既有审计 commit `44e7d0e526152997b04208218a8ad7362174dae4` | 既有 NOTICE 审计未给出可用内容许可证；不复制数据。评分代码不是独立人评 | 无关、重复、迎合分项可借鉴；保留解析失败/缺测，不把 judge 错误变0；Self-ReCheck 等必须按实际定义和相同预算比较 |
| [Memory Retrieval for Changing Preferences](https://arxiv.org/abs/2606.02976)，2026-06-02 预印本 | 官方摘要页；参考回复 likelihood/Bayes factor 作为选择效用 | 官方实现及数据许可未确认 | 相似度与帮助效用的区别已知；不能将 ON/OFF 或 likelihood 奖励声称新颖，更不能用其替代开放帮助评价 |
| [Decompose, Estimate, Select](https://arxiv.org/abs/2610.40314)，2026-10-29 预印本 | 官方摘要页；子问题×文档覆盖、greedy、grounded feedback | 官方实现未确认；不声称已复现 | 需求分解、覆盖矩阵、set cover 不是独立创新。R2A 必须体现私人事实/程序的不同作用和行为收益 |
| [PersonaMem-v2](https://github.com/bowen-upenn/PersonaMem-v2) / [v3](https://github.com/bowen-upenn/PersonaMem-v3)，论文 2025/2026 | README blobs v2 `ff354e9b0c20f1143fcdd1e0d04ce5a2b15e81fd`，v3 `7d831b08443112e5ba274ec9a5c4533e17a6a5b9`；v2 合成、v3 匿名真实用户须分层。v2 README 的“v3将来发布”不能覆盖实际已存在的 v3 仓库 | 未重新确认各数据文件权利；v3 未导入；旧已暴露 v2 只开发/回归。训练脚本不是单卡可行性证据 | 原 owner/history/source family 隔离；未来行为、隐含 profile 与 rubric 只评分侧。使用公开开发资产不能声称 untouched test |

## RS、组织方式与支持行为竞争项

| 工作 | 本轮依据/权利状态 | 使用边界与公平对照 |
|---|---|---|
| [ESCA](https://github.com/outsider-lj/ESCA)，AAAI 2026 | README `e1724180168433d7e9f533aea32ad2ee5cbe566a`；LICENSE `012cc8a25aaa31a6620f3b546df28a28b2411a02` 为 MIT。README 明确 PsyQA/ER 数据因许可不能随代码提供 | 策略规划/执行已有先例；软件 MIT 不能清除上游数据限制。未运行，不移植 RL 或软提示大架构 |
| [SAGE](https://doi.org/10.1016/j.eswa.2026.131524)，ESWA 2026 | 本轮 DOI 请求403；主方案已有方法概述保留为既有阅读，未伪称重新读全文。代码/数据未核实 | 语义检索、支持策略与应用已有竞争；当前仅文献参照，不作为已运行 baseline |
| [ESCRAG-R1](https://aclanthology.org/2026.findings-emnlp.346/)，EMNLP Findings 2026；[仓库](https://github.com/Matcha-Liu/ESCRAG-R1) | 论文页可读；本轮 README.md/LICENSE 路径探测404，不能推断整仓库不存在。主方案记载的 ESC-Preference/RAG_Source 为既有观察，非本轮内容审计 | GRPO/多GPU脚本不移植；示范回复不自动成为专业程序；数据许可/权重/单卡可行性未闭合 |
| [SR-Agents / SRA-Bench](https://github.com/oneal2000/SR-Agents)，EMNLP Findings 2026 | README `2048c2bbab76a1e75afa2665455aa8bd0533bcf4`；MIT LICENSE `d1a9f416d14b941fdb02f0c046f54e8029376dd2`；软件许可不自动覆盖所有技能语料 | provider 与 engine 分开、retrieve/incorporate/apply 不是原创。本项目复用同候选 fixed_top1/simple_selector/requirement_selector/NONE；SRA-style 必须标 adaptation。数学/代码任务不冒充陪伴效果 |
| [Agent Skills](https://github.com/agentskills/agentskills) | root Apache-2.0 LICENSE blob `a20f4476df158a57a68409015ea607c738856f57`；docs/第三方技能另审 | catalog/body/reference 分层为工程继承，不是算法贡献；不执行下载技能中的脚本 |
| [WHO/ITU DWM chatbot guidance](https://www.who.int/publications/m/item/implementing-doing-what-matters-in-times-of-stress-in-chatbots)，2022 | A 主会话通过官方 web 阅读2页 package guide 和3页 BHBM access terms；本地下载403，未声称本地全文hash；完整内容表/flowchart需申请，未申请 | 实际把输入、回复、媒体、翻译ID和后台指标分账；相关技能可独立但包含跨日/周练习，不能当单轮全流程。页面CC不等于 message library 权利；这是组织/交付先例，不新增运行方法 |
| [Skill Usage in the Wild](https://arxiv.org/abs/2604.04323)，2026 预印本 | 沿用主方案引用；本轮未重新审代码和数据许可 | 真实噪声/错误/无用技能与 oracle 有效性分开；当前不增开对照 |
| D2RCU、[CASE](https://github.com/jfzhouyoo/CASE)、[RLFF-ESC](https://arxiv.org/abs/2508.12935)、[ES-Value](https://github.com/holi-lab/ES-Value) | 沿用主方案既有文献；本轮不扩读取/运行，权利不推定 | 认知/情绪支持、动态示范、未来反馈均有先例；模拟结果不等于疗效，本轮不启动训练 |

## 方法来源、示范和通用能力分账

`SOURCE_REGISTRY.json` 是五项权利及实际可访问状态的逐源记录。实际低风险程序稿只有 NHS problem solving 与 TIP35 EPE/conditional planning 两项，均未获研究者与独立人审核；其源文本、派生步骤与审核表在私有 review 包。WHO DWM PDF 未成功取得，VA worksheet 未闭合项级权利，不能从概要编造步骤。WHO PM+/PFA、CCI、AHRQ SHARE 的临床/专业语境作为边界参照，不成为普通陪伴治疗卡。

[AnnoMI 作者的数据声明](https://www.mdpi.com/1999-5903/15/3/110#sec13-futureinternet-15-00110)明确给完整数据 Public Domain License；根 LICENSE 路径404不抹掉该证据，也不授权原始视频身份再发布。[ESConv](https://github.com/thu-coai/Emotional-Support-Conversation) 限学术研究；成功/失败为会话反馈层，不是每句专业正负例。MI-TAGS/PsyQA 需申请，未申请；ExTES 合成且许可未闭合；SocialSim CC BY-NC 仅作场景候选；BCTTv1/BCTO 只命名和去重，不建立 ontology 引擎或批量生成方法。

[PrefEval](https://github.com/amazon-science/PrefEval) README blob `e5e6cd9e4d308dafb61ccae49cc51ac6a90b03e1`、[Self-RAG](https://github.com/AkariAsai/self-rag) `8e4b13e6c64ca2cba48215eb718a01049e67725e`、[Sufficient Context](https://github.com/hljoren/sufficientcontext) `f872fca167e147f5524ca8d0688e4da59d12dfdc` 本轮读取；没有重新审其全部训练数据或实际执行。充分性、检索决策、偏好遵循已有思想，本轮只继承评价/接口，不把 README 可见当正式复现。RAFT/Toolformer/ES-MemEval/ESC-Eval 沿用主方案定位，未扩大成本或测试集范围。

## 冻结前的唯一比较边界

先在同模型、同用户原文、同公共规则、同预算上比较 C/M/K/MK 的实际帮助。WP2 若被另行批准，S1 原文、S2 同源程序、S3 同一程序加输入绑定必须有 source/step/hash 对账；内容不等价时只能称表示与压缩的联合效应。支持方法名称、加载成功或 Know 复述均不能证明新增价值。当前0个合格K、0次语义模型实验，不能宣称任何方法优于普通供给。
