# NAC Assessment 期刊方案 v1.1：Evaluation Protocol 与数据前门

日期：2026-12-10。此文件是对 Journal_Execution_Masterplan_ZH.html（v1.0）及 Assessment_Implementation_Spec_ZH.md 的增量约束；不改变 PR87 主线、E0–E5、旧 GEVAL/ATTR 终点、历史锁、A/B 所有权和权限。不属于新的模型运行批准。以下新要求是拟执行设计，实际 benchmark、校准、人评、训练均待各自收据。

## 1. 对照审查与真正新增内容

已有：H_help 主终点、H_safequalified 和 material/severe 风险、可接受行动集合、available/visible gold、unknown/N/A 区分、同证据同 G 与预算对照、E1 四臂/E2 两因素、家族聚类、双人盲评、Judge 偏差检查、条件功效、最多两轮定向开发修复。PR87 已明确外部能力评价；v1.0 E5 把外部资源写成建议。

新增：将外部验证变成有完成/阻塞条件的必备工作包；原生任务与改编任务严格区分；登记指标计算/分母/适用性/评分器身份；H_help 补充逐目标完成和盲偏好，不追溯更改旧终点；区分 Judge 重复性与有效性并验收误差对主效应的影响；S1 先核实数据与人评实际供给；明确真实数据获取与合成弱监督的边界；工具仅在适配与增量价值验证后使用。研究者审阅并在打开正式结果前冻结具体值，不由 Codex 擅自选取有利阈值。

## 2. 四层证据与核心主张

|层|任务|必须报告|不能证明|
|---|---|---|---|
|模块|合法证据、Assessment、更新、反馈、适用性|命题/字段级正确性、风险覆盖、未知、状态错误|真实心理、下游效用|
|机制|E1 D0–D3、E2 A×G、变化/保持、同证据消融|同条件效应及 CI、修复/退化、计算匹配|自由运行的检索收益；oracle 非可部署|
|端到端|独立自然家族、完整路径|H_help、H_safequalified、风险、逐目标完成、盲偏好、成本|真实长期因果/临床结果|
|外部|官方协议、独立或已披露曝光的数据|原生指标、版本、实际样本、CI/失败|所有 NAC 能力；通过 benchmark 不等于实际用户受益|

RQ1 语义与判断：同可见证据、同任务 schema 下比较强直接判断和 Assessment，不能用只生成最终回复的 D0 缺失状态字段当作零分；另建立强提示结构化提取基线。RQ2：真实预测状态对同 G 的最终回复效果，审核状态只是诊断；主比较预先选择最强可部署基线。RQ3：必须改变/应保持、合法前缀回放、跨来源与独立多会话外评。正式主终点保持 H_help；风险不作加权抵消。若只改进 QA，不声称情感支持改善；若只改进合成任务，不声称真人长期收益。

## 3. 外部 benchmark 执行矩阵

|优先|任务及原生协议|指标|评价责任|
|---|---|---|---|
|默认必跑|ESC-Eval 官方角色卡、ESC-Role、原生轮数/结束规则，ESC-RANK 或原始人工 rubric|官方七维原样报告，含 Overall、Empathy、Information、Skill 等；冻结实现字段与量表|支持表达与多轮交互；不替代长期记忆测试|
|默认必跑|ES-MemEval QA 与 DG；保持原生输入边界、history cutoff、模拟器与评分协议|QA F1/BERTScore/LLM 0–2，RAG Recall@k/nDCG@k（仅对应检索臂）；DG Observation Recall/Weighted Score、LT-Memory/Personalization/Emotional Support|时序、冲突、弃答及长期支持；18 owner/34 DG 场景不能当作数百独立用户|
|条件|ES-MemEval Summarization：若声称长期事件摘要/总结能力|ROUGE、Event P/R/F1、LLM 0–5|不能把摘要任务替代自然陪伴|
|优先专项|LongMemEval 原生 QA（oracle 与完整检索条件分别报告）|官方准确率及能力分类|知识更新、时间、拒答；不是用户需要真值|
|条件专项|ENPMR-Bench 原生需求/记忆任务；PersonaMem-v2 或 PrefEval 原生偏好任务；MemCalib 原生记忆影响任务|严格复核作者定义、复用官方 scorer；报告 over/under-use 或相应原生指标|对应最终实际主张。不得把改写任务的分数冒称原论文指标|
|工程专项|NVIDIA NeMo Agent Toolkit/Ragas，NeMo Evaluator 可选|AnswerAccuracy、ContextRelevance、ResponseGroundedness、ContextRecall 等按版本及参考字段选用|检索和证据支持诊断，不测隐含需求真值|

A 在 S1 生成 BENCHMARK_REGISTRY（source URL/commit、dataset revision/hash、license、original unit、population、原生输入/输出、scorer/checkpoint/prompt、scale、aggregation、cutoff、known exposure/overlap、held-out subset、eligible N、预算、担当、status、阻塞与替代）。B 先复用仓内已有 runner、固定旧版本，在隔离环境做小规模 parity/smoke（至少已知正确、错误、弃答或缺证、截断/失败；有作者公开样例则复现），保留原始 scorer 输出与实际日志，不把 mock 成绩写成结果。S4 前完成可运行 native adapter 和正式 manifest；S5 默认运行 ESC-Eval、ES-MemEval QA/DG。若数据泄漏、许可、权重、资源、接口不兼容导致无法执行，列出具体证据和独立替代、研究者决定是否缩小主张。只选已登记的合法未暴露单元，不根据模型胜负删题；原始题集被使用过则标 exposure/敏感性，不冒称独立考试。交互式协议同角色、种子/模拟器及预算，但各臂用户轨迹可不同；固定回放与交互结果不得混合。禁止 gold、未来、角色私有设定泄漏给系统。比较优先 Context Only、同资源强直接、原 NAC、最终 NAC，必要时增加已冻结的强外部方法；不机械复制不匹配的 ESConv 策略 Oracle。

参考（原生定义以固定论文和代码为准）：
- ESC-Eval: https://aclanthology.org/2024.emnlp-main.883/ ; https://github.com/haidequanbu/ESC-Eval
- ES-MemEval: https://doi.org/10.1145/3774904.3792143 ; https://github.com/slptongji/ES-MemEval
- LongMemEval: https://github.com/xiaowu0162/LongMemEval
- ENPMR-Bench: https://aclanthology.org/2026.findings-acl.2080/ ; https://github.com/xingqgw/ENPMR-Bench
- PersonaMem-v2: https://arxiv.org/abs/2512.06688 ; https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2
- MemCalib: https://arxiv.org/abs/2609.24259
- NVIDIA NeMo Evaluator: https://docs.nvidia.com/nemo/evaluator ; https://github.com/NVIDIA-NeMo/Evaluator
- NVIDIA NeMo Agent Toolkit/Ragas: https://docs.nvidia.com/nemo/agent-toolkit/latest/workflows/evaluate.html ; https://docs.nvidia.com/nemo/microservices/26.3.1/evaluator/metrics/rag.html
- LLM-as-judge bias: https://proceedings.neurips.cc/paper_files/paper/2023/hash/91f18a1287b398d378ef22505bf41832-Abstract-Datasets_and_Benchmarks.html (paper title Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena).

## 4. Assessment metric registry（初始规范，S1 试标后冻结）

每条样本分开保存 available_gold（全部合法资料）与 visible_gold（该臂实际收到的同一截止资料）。预测者看实际输入，不看 gold；标注者可见合法证据及来源规范。独立标注者先看输入，不看方法输出；允许多种合理解释，未确定不当负例，主观需要不是可直接观察心理真值。跨条件的目标变化不能自动当必改。

|构念|评价方式|特殊边界|
|---|---|---|
|goal / requested mode / need|显式目标、推断候选分别做语义匹配的 P/R/F1，多可接受答案；报告未覆盖与假阳性|无依据心理推断另报，不把自然原答等同唯一正确答案|
|claims|命题级 evidence-supported precision、必要命题 recall；subject、event、report/event time、polarity、scope 分别错误率|引用存在不等于蕴含；引用来源有效性 deterministic 与语义审查分开|
|revision|对 add/refine/retain/supersede/retract/local_exception/unresolved 可评价操作做混淆矩阵、macro-F1；完整状态保留/旧值错误|明确 transition gold 才评分；局部例外不能抹掉全局偏好|
|applicability|按当前任务判断可接受用途集合；over-use/under-use；无关信息与合法但不必要分开|不能以记忆提及/策略分类作为成功|
|unknown|已知/证据不足的拒判准确性，误断言/遗漏；若输出有定义的置信度，risk–coverage、Brier/ECE 与 reliability diagram|强制 unknown 也可能漏必要帮助；无概率不造概率分数；模型拒判、信息未知、评审未知、N/A 分开|
|feedback|action_ref、speaker、scope、时间及 acceptance/attempt/outcome/纠正等可观测类型|评分或谢谢不等同真实好转，后续固定原话不当新回复因果结果|
|behavior|必要目标逐项达成率、禁止动作率、适切 change/keep、过度追问、成组通过|不是字符串反转；多合法行动；合法但不必要不同于风险|
|final|H_help PASS/FAIL/UNKNOWN；H_safequalified、材料/严重风险、独立盲偏好、逐目标完成|保留原主终点；逐目标分数为辅助，不用加权总分取代；不强迫普通交流提供建议|

METRIC_REGISTRY 必填 metric_id、construct、原始文献/算法或 custom、原生/改编、unit、匹配算法和同义处理、numerator/denominator、适用/N/A/unknown、聚合、score direction、reference visibility、评审身份、边界例、版本、CI、相关 RQ/claim。字段级 F1 必须先定义语义匹配和分母，micro/macro 分开；对存在多种合法集合用已冻结匹配规则，不因模型输出修改 gold。先将 review_unknown 原因拆为证据不足/评分歧义/输出缺失；模型未输出不是 N/A。H_help 点估计固定分母、unknown 最坏/最好界、同一对的修复/退化迁移；必要目标逐项分开，不改变历史 GEVAL。风险单独绝对率与差值 CI，常规任务不劣界与成本上限由开发/用户使用意义预设。严重事件少时报告上界，不用未观察到作为安全证明。

Ragas 只在可识别的 factual claims/检索任务启用。根据版本输入 question, retrieved_contexts, response, reference；对无事实断言/纯倾听/礼貌交流标 N/A 而不是奖励机械引用；对相互冲突、时效性、第三方归属和合法推断使用专项语义审查。建议先在一个小型可审样本上比较官方工具与旧评分，确认方向、依赖、运行成本和版本。NeMo Evaluator 当前是框架，不自带 NAC ground truth；不重写现有 seal/盲评/家族聚类统计、不以工具自带 McNemar 替代实际聚类。独立 Python 环境，兼容性不通过则保留旧框架，报告原因。

## 5. Judge qualification 与统计

两名 Codex 不等于两名真人。训练 teacher、reward、开发 judge、最终 evaluator 分角色记录；独立模型家族不是充分条件。S1 先做 20 家族试标（可用开发）、形成共同评分说明、锚点与边界；再另取未用于调 prompt/阈值的独立家族作资格集，真人先各自独立评分，再保存裁决及理由。资格集必须覆盖普通任务、倾听、记忆冲突、具体帮助、unknown 与实质错误；按任务与来源分层随机，难例富集单列且不能估计自然率。随机匿名顺序与交换位置，长度/格式/措辞不变义的改写、条件反转、删除支持证据、负控制、双方正确/错误、equal/tie/unknown 检查。对 pass/fail/unknown 用 nominal kappa/alpha、混淆矩阵、类别 recall/precision、coverage 与错误方向/CI；全同类时 kappa 未定义。相同回复重复仅用于重复性，不增 N。外部 evaluator 同样抽验迁移，不能因作者验证过就跳过。

在测试前冻结资格阈值（特别是 material/severe 漏检、主终点对不同方法的差异性错判、unknown），根据试标和目标最小有用效应确定，不事后自设及格线。正式主对比优先两真人独立评；若只校准分层随机子样本，则分别报告人评与 AI 结果及抽样权重/区间，并做评审误差敏感性：若主效应与系统性错判处在相同量级，不宣称稳健正收益。不得用 AI 两次一致代替人类有效性；无真实评审就把当前结果标探索性。以独立 family 聚类 bootstrap 保留层权和配对；外部交互按 role/owner 聚类；同 owner 多轮、多 seed 和重复不膨胀独立 N。主比较、最小有用提升、非劣 margin、多重比较、分母与停止规则先冻结；300–500 只是规划，未知、聚类、来源构成与成本可能改变 N。

## 6. 数据前门与接续工作（不是已取得数据）

S0 继续既有解盲与工程修复。S1 数据准备以“学习哪项能力”而不是数据集名驱动：事实/主体/时间/范围、need/goal、revision、applicability、feedback、behavior、natural reply；分别登记可直接复用的原生监督、弱标/教师增强、受控变化、真正人类交互反馈。已有 627 teacher/242 fit 源家族/4189 命题/2394 派生视图及 R2-Core 候选不得重复计数或默认合格。source graph 连接 ESConv、ESCA、FADO、ESCoT、EvoEmo 等衍生来源；PersonaMem-v2/ENPMR 合成身份保留；同人/故事/反馈链不得跨 split；未知授权不训练。对每个字段建立最少标注、反例、可观察性与来源；按原生训练/验证身份保护外部评价。
A 先出 DATA_SUPPLY_MATRIX：源版本、独立家族/owner、可合法准入数量、每个监督类型的实际有效正/负/unknown/keep/change、已有曝光、训练/开发/正式角色、审核通过率（分层随机估计与区间）、补源与真实纵向采集缺口。先小批复用高质量来源，在开发评估学习曲线和 E1 真实效应后决定是否增加数据。任何人评/真实用户采集需要合适授权、同意、伦理与隐私管理；公开仓仅发汇总与代码，不发私有记录。真实支持与反馈、合成结构化训练、自然最终测试不可互相充数。真实用户实际需要/后续收益不能由 synthetic/teacher consensus 认证。独立自然集不足则先于结果调整范围/样本量或补合法数据，不继续凑派生行。详细训练数据目标与采集方法需基于实际普查和试标另行冻结；本文件不承诺样本量、训练正收益或投稿成功。

## 7. A/B 交付及阻塞

A：先解盲并保留历史指标；S1 同时提交 BENCHMARK_REGISTRY、METRIC_REGISTRY、DATA_SUPPLY_MATRIX、人评试标/资格协议、评价卡（原生/改编/内部），S2 出真实 E1 盲评与 gold 误差；S3 只清洁可学的监督；S4 冻结正式 benchmark 选择、预算和方法；S5 独立评估，输出 claim-to-evidence。
B：保持旧运行协议；S1 接线和 parity smoke，确认工具依赖/实际接口（不要为了引入 NeMo 重建全系统）；S2 真实同证据 D0–D3，消融/额外计算；S3 才按证据训练；S4 运行前冻结适配器和成本；S5 执行正式锁。每个外部基准保留 native vs adapted 记录。B 不访问 A_only gold；A 不改模型或映射。新 GPU/付费/API/人评仍需要已有合法授权，未运行写 NOT_RUN。若私有包/旧映射缺失，明确缺件并继续不受阻的 CPU 工作。
验收顺序：S0/S1 不等待完整外部跑分；正式 E1 之前固定开发评价及 gold；大规模训练前必须有独立可解释收益空间与合格监督；S5 前锁定全部主比较、数据、工具和 evaluator；不能在外部测试结果出来后调整训练并重复称最终测试。

状态：本文件为研究方案补充，不代表以上任务已执行。原 HTML、规范与 A/B 指令同目录保存。先前本地 zip 中的补丁/脚本及私有数据不在本次公开文档同步范围，不能假定此目录自带所有可执行工件。