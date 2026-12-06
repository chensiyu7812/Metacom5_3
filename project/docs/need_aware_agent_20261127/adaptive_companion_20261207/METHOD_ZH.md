# 方法规范：NAC v1（建议采用）
同 README。符号/接口在 CONTRACTS_ZH.md；先用已有代码建立端到端，再比较组件。不要新建大图谱/新的训练框架或全局心理分类器。

## 1. 双层适应、可见状态与动作

时刻 t 合法观测 o=(当前用户输入 u、最近上下文 h、已知反馈 f、已缓存可用状态摘要、合法资源库存/预算)。不可见未来回复、目标标签、人工指定证据、完整未取得历史。风险规则始终在所有路径可用，安全需要时直接走安全响应，不由RL探索。状态是决策相关 belief，不是真实心理诊断。
b_fast = (goal, situation, affect, need, readiness, constraints, gaps, uncertainty)；
b_slow = (本人/第三方属性及长期偏好，目标，现实限制，事件/行动/用户报告结果，反馈，版本)。
goal 表示用户当前正向目标；need 可为 ordinary, emotional_listening, clarify, cognitive_analysis, practical_help, continuity, mixed, unknown 的集合（非互斥策略标签），affect/readiness 可以 unknown。scope=turn/session/topic/persistent/unknown。推断的 needs/affect 不写成确定个人事实。

动作两个层面：a=(level, evidence selection, skill selection, behavior plan)。level 是计算路径，behavior 是给用户的实际帮助；同一行为可出现在任意路径。L0 可倾听、澄清或直接回答；L2 可最后只回答一句。技能可以为 none。

- L0 DIRECT：仅当前对话和对话必需系统/安全指令（已有短上下文；不读外部历史、skill、无额外模型调用）。路由计算计入延迟。若当前已经要求/具备安全处理，直接执行。缓存的长期内容不可偷偷喂给L0，否则另称 cached-state baseline。
- L1 CONDITIONED：根据可观察需求选择 M、K 或 MK；每类最多一次固定合法召回与打包；使用同一公共短状态格式/简短行为指导（可从当前和缓存、实际送达原话构造；G一次最终生成，若加模型理解调用必须明确计费并称额外计算版本）。子臂 L1M/L1K/L1MK 用于学习与消融；无合法候选则合法退回 L0 或澄清，不产生假资源。
- L2 DELIBERATE：最多两次模型前置调用（状态/规划可合并；允许一次复核/扩展），最多一次额外证据 GET/EXPAND（在第一次送达之后）。短计划指出目标、有效条件、未知、可行行为及应避免错误；生成器最终自然回答；不得无限反思、调用工具或泄漏内部字段。若未取得足够证据，允许直接回答已知部分+必要澄清。
统一模型/基础提示词/解码条件；有能力差异的强教师单列。路径复杂度不对应情绪强度，不默认 L2 优于 L1。

## 2. 状态、证据和冲突的可实施算法

复用 HistoryResolver→MemoryWriter→OwnerIndex/BGE→reader.pack；原始完整消息、speaker、owner、cutoff、hash 永远保留。来源证据 E 与从中提取的命题 p 分离；p 有 subject/attribute/value, assertion_kind, source_ref, report_order/time, event_time(optional), scope, status, uncertainty。事实、用户报告、模型推断、未知必须可区分。时间未知保留 unknown；不能把消息序号当日期。别把支持者的说法当用户自述。写回只记录用户表达与助手动作，不把助手建议当已完成或用户接受。

初始实现为短 evidence-conditioned extractor：同一冻结 G 或强教师在合法前缀中抽取 <=8 个决策相关命题及 <=3 个需求假设，输出短语+可验证来源索引/精确 span。校验器只证明身份/时间/引用权限及格式，不证明语义；无法唯一绑定时保留 unknown，向 G 保留原话。避免 WP2 的 ID 强制歧义：计划用自然语言，证据链接由宿主核对；非法引用不能强行映射。先实现 LLM-only 和 Cognitive Schema（Intent/Need/Want/Effect/React）；COMET 适配器独立可选，调用模型/版本需授权。COMET xNeed 指事件常识前置需要，并非互动需求真值。比较三种输入相同/计算分开：原LLM、LLM+schema、LLM+COMET候选。COMET/常识输出仅 hypothesis，不写回长期事实；没有收益就不部署。CASE/D2RCU/ESCA 的认知与状态设计作为参考，沿用已有 PR76/80 文献与资产索引，需验证许可/版本；不重新训练 COMET。

状态更新 U(b,o) 不采用“最新永远覆盖”：同主体+属性+适用范围且有直接更新证据才能 supersede；临时例外并存，事实纠正与状态变化另记，第三方不覆盖本人，失效历史仍可作过去事实，撤回/权限边界优先。推断/相互矛盾/范围不明记 unresolved；只有它影响当前帮助才澄清，不因未知到处追问。原话索引追加，派生状态可重建。用户提出忘记/撤回需要在交互内禁止相应访问并保留合规删除接口（现有 writer 不是真正删除实现，实验只模拟允许的范围，不称完成生产隐私删除）。

当前适用判定：对已取得每条候选，用 scope+current goal 得到 direct/use, background, ignore, uncertain；将证据通过具体行动约束连接到行为（例如“异地”→不得提出需要本人到场的已知不可行行动）。非所有记忆都必须说出口，保持也允许自然改写。先做短自然语言呈现（例如“用户明确报告 X；Y 仍未知；当前要求 Z”）与同原文 U0/U1+对照，禁把答案注入自然输入。

## 3. Conditional Support Skill

复用 requirement_centric/providers.py SkillProvider 及既有审核私有三份 skill；先保持原样验证，不直接把仅 inference/research 授权的文字做 SFT。每个技能：purpose、when_to_use、when_not、prerequisites、procedure、stop_conditions、optional move、known limits、source locator/hash、rights、status。技能库用 ESConv train 人类策略/正反反馈、ESCA等授权 train、现有来源型方法建立候选；先以 6–8 行为族做检索索引：ordinary、listen、clarify、analyze、practical、experience/continuity、repair、conditional/uncertain。可组合，非硬分类金标。安全边界不从普通策略库学习；不声称提供临床治疗或代替专业判断。

检索：先以当前 goal、实际约束和需要的帮助方向构造查询，复用 BM25/BGE；再短名单适用性判定。排序分数不是适用性，默认有 none；只有许可且前提满足才可执行，未知前提可条件化或澄清。对照 A–F 详见 DATA_EVAL。F 合理但不匹配，仅离线非危机场景，不能故意提供危险/越界方法。用户反馈 accept/reject/correct/update/report_result/unknown 只存实际观察；“谢谢”不是疗效。先用现有方法库少量可靠技能做正控制，不能无休止扩卡。

## 4. Generator训练：训练真正的行为、保护原有能力

固定 G0=实际现有 Qwen3.5-9B 绑定（B 从 models inventory/现有原生模板核验全身份）；Gemma 既有模型作第二基座开发对照；27B/强模型只在许可后作教师上限。禁止从名称推定 checkpoint 或性能。每个版本固定 messages、template、decode、adapter SHA、结束原因。复用 runtime/training.py/lora.py；若需要新目标函数，在新命名空间包装其编码/adapter/guard；不改历史方法语义。

G-A 语义辅助：对训练合法前缀抽取/判定主体、时间、scope、变化、当前目标、source/unknown；不同数据任务用明确 task prompt，assistant-only supervision；选择题/原子和自然生成分别评价。
G-B 行为条件化：给原话、运行时状态/可用技能、自然语言计划，学习高质量自然回复（多种合理答案可接受）；也含直接回答、不查史、不提无关史、合理澄清、过去条件不再适用。训练计划不能一直是 oracle；后半训练混合从真实 fit 预测得到且审核过的状态/计划，包括不确定/冲突和错误计划示范（正确拒绝错误条件），同样记录来源。禁止按目标答案倒推运行时计划。
G-C change/preserve：只用同一 anchor 下确实优/劣的实际候选，反转/保持家族通过共同动作含义约束。DPO不是必选，先比较等数据/预算普通SFT、SFT+paired margin、grouped+preserve；不把已有 reference-free margin 称为 DPO。只有 DPO 实现确实有固定 reference logprobs 时可称 DPO。

推荐初版：
G0 不训练；Gpref 是独立已准备好的标准 SFT 正对照；G-SFT 新同数据普通SFT；G-adapt 同一 G0/训练样本、相同LoRA可训练参数、步数和 seed，增加 paired/grouped/preservation loss（若成本不同实报）。第一小批分阶段而非一次混杂，A 按任务明确标识，B 可用同一 adapter sequential 或交错训练，但主对照必须共享同样阶段/数据/顺序；决定方法冻结后，正式选择只用 dev。初始 r=8 alpha=16 dropout=0, q_proj/v_proj/in_proj_qkv，AdamW lr=1e-4, micro=1 accum=16, 2 epoch, seed17，继承 Gpref 模型可用性；B按原生token和显存预算核算，参数不是运行承诺。不得无通知裁掉长目标，长度上限预定，训练与推理模板相同，所有历史/背景 mask，EOS/turn_end 核对。训练强度优先小规模一次，后续有确定的数据/损失原因才在独立dev做一次扩充；不要扫几十个超参。

L_G = L_resp + α L_ground + β L_preserve + γ L_pair/group（αβγ初始 proposal 0.25,0.1,0.1，仅dev小范围选择；按各损失有效样本归一；missing mask）。L_ground 为语义辅助目标 token NLL，不把模型自己生成状态当 gold；L_resp为自然目标NLL；preserve 在人工/来源核查确认原G0正确的 fit 样本上采用 replay（基本版）或固定G0 teacher-forced token KL（可选消融；仅同 prompt/相同 teacher token prefix），不保护已知错误，KL与SFT成本记录。若只做replay，明确 L_preserve 为正确旧目标 NLL。每组原始/变化/无关条件在同一训练批或累积组，家族权重相同，避免某族变体多就权重大。辅助样本的独立子任务不当完整自然回复监督。使用同样的 replay 数据作SFT对照，区分“增加数据”和“loss”的贡献。

## 5. 数学主方法：条件化价值、改变与保持

先实现可解释 CPU learner，复用 sklearn/scipy 和 existing selector 的组训练原则；再考虑把同样原则用于 G。对可比较的行为或路径 a,b，学习 Vθ(x,a)，dθ(x;a,b)=Vθ(x,a)−Vθ(x,b)。特征由可见文本/合法证据、候选计划或路径特征生成；禁止评审答案、人工关系、未来反馈、数据集/variant ID、事后是否胜出作为输入。事前路由看不到未生成候选；事后选择可以看两个实际回复但计全部成本，另设清楚比较。基础 V=共享线性/小 MLP（CPU先线性，L2/LBFGS）；交叉验证按家族。

Pair loss = softplus(-s*d) 对有可靠方向 s∈{+1,-1}；等价可用 tolerance 内的 tie loss；unknown、合理备选不做负标签。真正反转家族 x,x' 共享两类可比较动作，先评审两个情境，确认相对偏好有反转（不能强制所有变化都反转）：
L_change = relu(m-s*d(x)) + relu(m+s*d(x')) + η relu(2m-s*(d(x)-d(x')))。
前两项是普通pair margin，第三项是共享组方向约束（若冗余由消融证实，不宣称单独数学新颖）；非反转但有效差异用已核验方向/允许集合，或 mask。保持家族 x, x~ 只有无关记忆/等义表达变化，L_keep = relu(|d(x)-d(x~)|−ε)^2；不要求输出同字、同级别（等价更省的路径可换）。对相同合法动作/相同价值尺度比较，不把不同上下文的完整答案生硬交叉当负例。家族均权 loss：L_pair + λc L_change + λp L_keep + λ2||θ||²；初始 λc=λp=0.1、m=0.2、ε=0.1（提案，若 logit 标度变化需在dev固定）；比较仅pair、+change、+keep、both（同样数据和特征）。G侧可按同一 prompt 的 mean response logprob 差做 pair，再对真实可比较行为组做组损失；若答案不具备合法可比性，只用 pair/replay，不伪造组信号。DPO扩展是同anchor参考比率的 log-sigmoid；参考 G0 不含未来。核心是否有效由自然回复、成组改变/保持及净收益判断。

路径价值（pre-router）：离线同一合法前缀分别运行 L0/L1M/L1K/L1MK/L2 的候选并封存。A盲评各实际回复，拟合可观测 x 下的每条路径预期合格概率 Q_l、实质错概率 R_l、成本 C_l；仅使用运行前可见信息。小样本先配对相对分/共享回归，多模型作为独立对照。约束选择：max E Q subject to E C<=B, P(material risk)<=δ；用dev冻结 λ、风险阈值及最小改进门限 τ（只在dev估计，并允许 fallback）。实际在线采用最小合格路径，若增量估计不足/不确定则直接/合法简单路径或必要澄清，明确缺史时不盲 STOP。安全硬约束和成本预算由 host enforcement，预测风险不等于安全保证。阈值只在dev选，不根据正式结果改。先比较普通路由/强同模型prompt/同预算 random/always simple/deep，报告各级选择率、遗漏与过用、regret、总成本，检查 all L0/all L2 塌缩。后选 reranker 如保留，以同候选的 blind score、matched random/oracle 上限及额外生成成本单列，不把生成两个答案后的择优叫低成本预路由。

## 6. 强化学习的正确位置（实现接口+可选实跑）

第一版学路径价值和行为，离线 full feedback 可直接监督（bandit形式不冒称长程RL）；这是必做。若取得实际中间证据会改变后续行动价值，复用 rl1/rl1v3 的 GET/STOP、DP/BC/PPO 资产实现有限轮内 MDP：state=(可见 b,已取证据,可选技能,剩余预算,步数)，动作 GET_M/GET_K/EXPAND/STOP或clarify，最多3取用步；执行后更新观测，终局实际生成回复的 Q，cost 逐步记录，risk guard独立。明确只有终局反馈、无真实用户状态转移；离线封存终局可做 DP oracle 或 fitted value/BC/小PPO，不能把未知终局赋0或假奖。缓存同请求身份下重用；不同状态/提示或G要新结果。不为终局穷举指数动作：限定可达前缀、状态图、预算，至少固定路径、贪心、DP/BC、PPO在相同终局反馈比较，3 seeds（17,23,42）。若序贯 oracle 相比固定级别无实质上限空间或可靠标签不足，保留可测试实现、选择简单策略，论文不声称RL成功。跨轮用户反应真实长期RL、POMDP用户心理转移和多模态留下一阶段：反馈写回/跨轮回放必须有，不把模拟反馈等同真实疗效。

## 7. 必须比较的近邻

引用/复用前先核对版本、许可、task/split。CASE (ACL2023)、D2RCU (SIGIR2024)、ESCA (AAAI2026)、ES-MemEval/EvoEmo、ESC-Eval、RLFF-ESC 是现有项目文献；官方仓库 ESCA outsider-lj/ESCA, ES-MemEval slptongji/ES-MemEval, PrefEval amazon-science/PrefEval。已有 MemCalib、PersonaMem、MemSyco/MemAdapter 的导入或 bridge 保留为近邻对照，不能说记忆适用性、冲突、成组反事实从未有人研究。RouteLLM/已有选择式计算及 context-aware preference reversal 作为数学近邻；A核对具体版本、实现可行性后用至少一个相近公开后检索或记忆校准基线（优先已有 memadapter_bridge）及同任务普通 pair/DPO。ESCRAG-R1/MemCalib-RL 等此前讨论线索仅在核验代码/任务/许可后接入；不能以未复现结果当自己的性能。无需复现所有论文，必须有同证据、同模型强基线及一个近邻、明确适配而非原论文复现。创新在用户历史/需求引起真实帮助行为变化、保持及计算决策的共同学习证据，而非重新命名旧组件。
