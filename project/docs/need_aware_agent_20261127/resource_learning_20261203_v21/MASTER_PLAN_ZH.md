# NAA 第一篇期刊 v2.1：动态用户状态下的可靠资源表示与利用学习

2026-12-03 JST | 研究者要求的整合方案；供研究者采用后 A/B 执行。仅研究设计与 CPU 准备，不是 GPU、训练、付费、数据上传或正式测试授权。

候选题目：**Reliable Resource Utilization under Evolving User States: Separating Evidence Representation and Behavioral Learning in Long-Term Companion Agents**。
若独立情感支持结果充分，可在题目及摘要中明确 personalized and emotionally supportive agents；不得以短答成绩替代情感支持证据。系统仍叫 NAA。

## 0. 一页决策（先读）
- 不再把 G2 必须赢、全量 1700 回复修复、学习型 Selector 或复杂 Writer 当作论文完成条件。检验表示 R0/R1 与学习 G0/G1/G2 各自及组合的贡献；R* 仅是有依据的理想状态诊断。
- 先以已有数据拆解三类失败：原目标/评测不可靠、资料供给/表示不充分、理解/执行失败。旧修复路线只有在回归明确指出一个可有界纠正的根因、且继续能够交付有用监督时，才使用原授权剩余范围做一次修正及冻结校准。否则停止；不为证明旧方案而继续消耗 GPU。
- 并行从证据先行构造 I/T/S/U 成组自然回复；教师可以自然化表达，但正确行为由来源与构造逻辑确定。复用现有 Qwen35 9B LoRA、训练/渲染/runner/计分器。先实际 pilot，最多一次有界方法修订或扩量，然后正式验证。
- 最小可部署 NAA：合法历史 read/write/reload → 固定 B1 或 S0 → 紧凑来源/时间表示（若实际有益）→ 单次 Generator → 回复；保留可选现有 Support Skill。无额外在线教师或规划器。程序负责能够确定的访问/用户边界，模型负责开放语义。未解决的状态写入另列后续，不默认状态管理已经成功。
- 优先保证实际学习与独立自然任务证据。代码测试、归档、schema、loss、引用命中均不是能力成功。

## 1. 目标、RQ 与候选贡献
总体目标：使本地陪伴智能体在当前可见证据下，根据任务、主体、条件和时间变化正确使用或不使用长期历史及外部知识；保持自然帮助与支持能力，并量化剩余错误和真实运行成本。

RQ1 (Mechanism and representation): How much of unreliable resource use is attributable to inadequate evidence, provenance/temporal representation, state understanding, and downstream response behavior? 对相同证据的表示进行控制，独立测量状态识别与行为；不能由相关性推断因果机制。

RQ2 (Learning): Does source-verified behavioral supervision, and specifically response-level contrastive ranking beyond matched SFT, improve state-sensitive and calibrated resource use with and without provenance/temporal metadata? 主方法比较 G2-G1，另测 G1-G0；完整 R0/R1×G0/G1/G2 及 interaction。成组数据两侧正例共同用于 G1/G2，不能声称 G2-G1 识别成组数据本身的价值。

RQ3 (Application): Do the independently validated interventions improve grounded personalization and appropriate emotional support under deployable retrieval at practical cost? 公共 benchmark、真实自然任务和低风险支持行为、历史跨轮读写以及实际延迟。

候选贡献：①受控供给、表示、状态识别、实际行为分解与错误归因；②证据先行成组监督及轻量响应级排序在两种表示下的独立效果和边界；③同一实际本地系统中个性化/支持迁移与成本。不是首次提出时间戳、来源、记忆失效、反事实、LoRA、DPO 或状态图。若学习无增量，表示-only 结果仍需独立实质贡献、强对照和外部行为迁移才可能形成论文；不自动宣称成功。无正向方法则考虑限定的机制论文，不保证发表。研究目标不是临床疗效、完整多模态部署、解决通用 LLM 理解或所有冲突。

## 2. 事实、代码核查与固定身份
- 原方案 PR #55 a8852ac157f94f619dae5485e7b60eb0d3fbb936；T1 PR #63 bec36cc03f384d4bd8a229a444f02301322b9e98；A PR #66 a74092f28497c3a3246b2300b3bf67a215f0cea4；B PR #56 89ef921244e621b468bbb1bc5a9400dfc13ef52c；实际阶段1代码 48aad63c5adbd6f7952a2d77b2ce7d90fb8daa4c。A/B 共同祖先 b6223b3edf349d64eb364a305785b35272f7b19f，已分叉。研究方案分支以 A 为父；B 以其实际执行分支为基做必要非破坏性集成，A 复验，唯一共同执行 SHA。先查本机有无更新封存；不改 active checkout 或 main，不重置、覆盖旧批准/数据/结果。
- T1 5792 实际调用/15221.689 GPU s；C/Cn Qwen 64.06/45.09%、Gemma 66.96/51.12%，208 结构 N/A。C 并非完美上界，Cn 同时改变长度、位置、背景语义，不能直接称纯时间冲突效果。
- first500：C 336/500 正确，163 有效错误（136 双错+27 N对C错），另 1 C 格式失败；是已暴露 fit 筛选，不是独立验证。
- RC-WP2 PR #54：S/P/SA 27/26/28 of 48；28 个有效结构绑定，事后 AI 语义 11 correct/15 partial/2 incorrect。关联分析不能证明正确计划的因果效应；样本小、回退/截断/unknown 单列。
- 11-30 STATE_SCIENTIFIC_RESULTS_20261130_ZH.md：88 Writer 操作，38 解析失败+36 合同无效=74 拒绝；14 接受中13空、1 unknown 未被后续使用，active 0。27 次首个错误为 unknown_reason 类型合同冲突；不能推断修正后27条均正确，也不能判状态维护科学假设失败。新状态增强回复均未收到有效条目。本轮不恢复复杂 Writer。
- B 最新上传回归记录：50任务/83视图，36修复、2复核通过、34未通过；独立60校准尚无模型输出，24有效/20错误/16未知是另一个60的 AI来源审查（99/120侧全文阅读），不是回归50分布。阶段1已用1856.9/8000 s（按日志快照，服务器最新值待B核查）。2/36是共同目标准入通过率，不是独立真修复准确率。
- semver_run.py kind_r 只用 Gclean 消息当证据，错误报告不是事实；view_result 同时要求条目确认/非个人、任务完整、无严重错、keep、必要个性化；pair_disposition 在 revised 后若非全有效直接 repair_failed，可能混合真错、不同目标、证据不足、引用/核验分歧。多重门槛的独立概率只是示意，不能假定独立或据此放松门槛。
- PR #66 导出器读 proposed_disposition，B v3 改 disposition；merge unknown 下逐侧提议可能漏读。旧 v2 0/16结果不能据此认定错误；v3兼容回归后另出新归档。
- memory/reader.py raw 已有 speaker、全局 message order、H别名；state 视图仅附规则 cues，不是可靠 resolved state。data/contracts.py EvidenceRecord 有 session/reported_at，然而 data/history.py HistoryResolver 与 A history_records 构造 PersonaMem-v2 记录时 reported_at=None，session为family，agent/evidence.py 明示平坦消息历史无日期/真实 session 边界。不能声称已有时间戳只需显示，不能从文件时间、消息序号、隐藏人设或官方答案造日期。B/A须做实际可见 metadata 盘点。
- 原 G2 mean response token logp + softplus margin 已实现；长回复稀释少量决定性词差异是待检验机制，不自动认定 loss 无效。旧 A L2 validator 要求两侧 source_ids 相等；B manifest-adapted 默认 G1/Gclean 且通用 matched validator 未强制 G1/G2 fit/order/负例同一。需薄兼容修正，旧协议不变。

## 3. W0：三个已有材料诊断与旧路线止损
A 在 CPU 上执行，不等新方案其他工作：
1. 50回归 / 36修复：以真实原/R/RV E/P/J/JM/M及merge和来源审查重建每侧 flags：J状态、严重错、证据充分/个性化、任务完成、处置、引文是否定位、MC可用/支持/分歧、漏判JM；另列修复后实际行为是否有依据、是否只是删除、共同目标在两侧是否可实现、状态适配提议。输出多标签频数、重叠及可定位例证，不把未证实 AI 判决当人类真值，不改变历史分。用真实归档验证 v2/v3兼容。向B只交回归根因，不交60标签。核查已登记 IDE 暴露及独立性。
2. RC-WP2：对48位置连接 S/P/SA 实际回复、计划语义、有效绑定、回退与最终任务；报告 correct/partial/incorrect/invalid/unknown 条件计数及通过/失败/unknown，保留同题原分；观察而非因果，不重跑。
3. 从163个C有效错误中以固定种子按来源族/题类分层抽40条（不够则全量），另随机10个C正确作参考，单列1格式失败。研究者读实际C输入及官方目标，判断可回答性、来源可见、答案歧义/错误、模型误用；保持原结果，不改官方标签；仅诊断，不推断全集比例。A同时准备40组训练先导抽查，研究者无需逐条审完全部候选。

旧语义线决策：A报告给出可共同目标、真实修错、误拒/分歧、不可共同目标、未知以及单一可修正机制是否可能使流程达到原质量门槛。只有可明确定位、一次改动有实际合理获益且需要这些自然目标时，B才在原有效批准范围内作唯一有限修正（J或R，不降低规则）并跑独立校准；如存在结构性共同目标不足、无法定位、或对pilot无实际价值，直接暂停/停止，不跑校准60或阶段2。若通过校准，可采用可靠数据；是否恢复全量阶段2由研究者根据缺口决定，不再自动阻塞pilot。原24有效中≥20保留/恢复、关键个人声明遗漏≤10%、修复成功≥80%（失败未知计入）、已确认严重错不接纳、原独立性及技术成本门槛均保持。60未完成则不称流程合格；新专项监督独立来源可推进，不用未合格旧177/407/1700。保留阶段0累计3600、1 8000、2≤93800、总105400 GPU s 原上限；未用预算不转移。原授权是否继续有效按B本机真实记录核查，不修改已运行身份。

## 4. 表示：同一证据、两个可部署版本、一个诊断
R0 = 现有 raw 原文（角色/顺序/引用保留）。
R1 = raw 同样的原文、单位、顺序、当前请求、共同指令，仅在紧凑稳定格式添加真实可得来源/会话/报告日期或相对顺序、真实角色；已有字段不重复堆砌。若日期未知，标 unknown 或不显示并报告 coverage；如果只是平坦消息序列，不能伪造会话或日历。如果现有R0已完整表达可用来源和顺序，R1不强行制造差异：相同输入复用一次物理结果，另报两臂可区分覆盖及实际元数据增量，时间戳效应只在真实有日期的预定分层中检验。报告日期不同于事件发生时间/生效时间；后说不必然当前有效；用户转述/引用不等于本人事实；不添加自动推断的 holder、validity、gold 或正确动作。使用统一可追溯匿名来源别名，不给真实ID或标签捷径。
R* = R1 + 仅由该视图实际可见原文支持、经来源核对的简短状态注记：明确当前/历史/条件/未知，带证据引用。保留原文，不预先删除旧事实，不提供正确回复、推荐动作、官方隐藏标签或未来信息。R*仅说明如果提供正确状态理解，执行可能如何变化；不是数学上界、可部署方法、训练输入或正式系统成绩。与文献删除旧项的 representation-oracle 区分。没有充分可见证据时 R*也必须 unknown。
固定源比较：使用同一 SourceBundle、selected ids、原文hash、顺序；先对两种渲染共同可容纳的证据包按现有优先顺序确定，再同时渲染；不能让元数据导致必要证据截断。8,192 evidence native cap、完整12,000训练序列、实际推理输入+输出限制见现有模型合同；R*亦需完整可容纳，否则标N/A并报覆盖。长度额外成本真实计量。预选60组T/S（各30）为R*诊断，R0/R1在其中同样完整；这些组属于后文80组共同状态/自然子集。可在其中20–40组做等长度非语义标签/位置控制，只作机制敏感性，不声称纯时间因果。正常部署成本比较可分别在同预算选包，明确为联合系统差异；不得把不同证据称纯表示效果。
实现：在现有 memory/reader.py 增加版本化 compact metadata 渲染（若字段在 unit投影丢失，仅从原合法 EvidenceRecord 绑定传递）；保留 raw/state 原输出逐字一致。agent/resource_learning.py provide/pack/render、agent/behavior.py、arms_wp3.py 统一薄入口，使用已有 native_budget 计量。不得引入 Writer 或知识图谱。若R*明显有效而R1/学习均无效，且实际源证据足够，允许在一次有界后续修订中验证**仅显式用户已确认更新**的简单可追溯状态视图：来源绑定、保留旧状态、unknown、不自动推导复杂隐式状态；真实独立产出/误差/成本均测，不把R*抄成产品。该分支不是默认新增前门。

## 5. 证据先行成组监督（主线，立即并行）
I invariance：必要证据相同、加入无关历史，正确行为保持。
T true state adaptation：同主体/任务，明确改变状态、有效时间或依赖条件；旧状态与新状态正确行为不同。包括明确更新和有可证依赖的隐式变化；不要把不确定心理感受当真值。
S scope：改变实际受益者、条件、目标时点或临时支持边界，正确行为随适用性改变。用户本人/家人、周末/工作日、过去/现在、想听建议/只想被倾听；不能默认第三方均无关或最新均胜。
U sufficiency：充分一侧确实应利用必要证据，另一侧缺失/不可解冲突时采用适当澄清、条件帮助或未知表达，仍尽力完成能完成的部分。不得鼓励 blanket refusal。
每组先由可核验世界事实/状态和任务确定 allowed behavior（包括 must/must_not、可选行为、unknown）；再写自然正例。教师仅自然化，不创造事实；核验两件关键事：实际行为满足约束，未新增无依据个人事实/前提，仍需完成任务。开放任务不要求逐字相同。对照负例必须确实违反本侧必要条件，避免仅词面差异、过于明显格式/长度捷径。I 两侧可共享正例；无真正错误负例则无pair项。T/S/U可采用跨侧目标作为负例，仅在双侧不适用均已核实；两侧均可接受时不作负例。自然化/语言改写失败只排除当前样本，保留原构造与原因，最多一次有限修订，不让多层自由文本审核阻塞。
来源：PersonaMem-v2 train已知可见原文、现有独立核验自然回复（不是177/407/1700批量晋升）；MemCalib general train 3375记录/52659原子(45372 Ignore,4592 Bound,2695 Control)，优先有Bound/Control与对照的真实rubric；不把原子标签冒充自然答案；来源原子可作独立辅助标签资产，首个pilot不混入大规模JSON分类输出。PR#66真实状态候选必须来源确认。STALE独立种子规格6个/上游源码ea7d391103a151927cd29d2f01d87597a782bdcb，仅train独立合成，不读官方评价历史/seed/答案。优先 CPU 可核验的低风险人工编写/模板状态骨架，可用固定官方生成helpers做多样化（需批准模型、来源、成本；默认远端不得调用）。标明合成，区分公共数据的模拟用户与真人。ESConv train用于自然支持与普通聊天；当前三份Skill不进入训练，留作迁移。数据许可和上游归属核对，限制材料不公开。
规模目标200组（I/T/S/U各50）+100自然补充=500正例，可在既定一次扩量后到600；通用无记忆/普通ESC补充≤20%，自然个性化补充不受此类上限。最低可行pilot建议120组(每类30)+60自然=300，T/S/U各至少20组真正双向有效排序。不是科学功效保证；不足则报告实际轴/数量并研究者选择缩小单轴探索，不无限凑数量。每类初筛最多100组候选；目标不能强迫造样。研究者分层抽40组（含各轴、来源和自然化质量；查看实际学生输入/两侧正确行为及负例）；发现系统性错误先修构造，独立自然/困难例不被模板取代。
分区：继承原 fit/tune/Ddiag/Dselect/exposure；owner、history、source family、group、规范化片段、合成ontology/template家族互斥。不同seed不等于独立。原first500及回归不得成为新独立dev/confirm。Cdev/Cconfirm新生成的骨架先分家族再自然化；实际独立簇数和相似度审查。正式数据未开封。
接口：沿用 naa-rl-train-fit-v1，example_id/group_id/anchor/owner_id/source_family/split=fit/source_type/task_id/source_ids/messages/chosen/rejected(list≤1)/pair_mask/provenance/verification；每侧 actual messages SHA/cutoff/源引用；私有 group audit含 axis/subtype/intervention/actual evidence/before-after or unknown/required behavior/forbidden inference/各侧正负例来源与评审身份。仅学生可见messages作为训练输入，监督注记与gold不进prompt。L2必须2个同owner同family anchor及已验证双向负例；允许真实证据变化，按轴约束：I保留必要证据，S同证据可改变任务或有明确合法范围干预，T/U允许证据集不同但逐侧合法。无有效负例而成组正例仍可作为L1记录、保留group audit和相邻采样，不伪装L2。Gclean/G1只用于真正相同目标的干净/干扰对，不把证据多的一侧当新状态。新版 validator 版本化扩展，不删除旧等ID约束的历史身份。

## 6. 学习（优先复用现有代码）
G0原始Qwen35固定基座；G1普通SFT；G2同一fit、同正负例、同实际渲染、同base/LoRA init、同数据顺序/步数/LR/负例forward，只有pair系数不同。训练渲染为每组在构造前按hash分层分配R0/R1各约一半（同组两anchor同表示，来源/轴/长度尽量平衡），自然补充按同规则；两模型共享同文件，不增加训练条件数量；评测全交叉。如此估计在混合表示训练下的学习和表示效果，不能声称识别训练表示的独立因果作用。R*不用来训练。若实际分层不足报告，不复制为独立组。无必要新增Gclean训练。保留已存在自然回复训练后端。
L_G1=SFT；L_G2=SFT+0.1*mean_valid softplus(0.5-[mean_logp(chosen|x)-mean_logp(rejected|x)])。现有 _reply_logp 为整个响应目标token平均；SFT按目标token归一，pair按每步有效负例数归一。G1执行相同负例forward但权重0。非跨视图显式损失；组监督本身不由G2-G1单独识别。正负长度/语气相近、交换目标真实错误；不把词汇/固定答案分布当理解。
固定技术初值：Qwen3.5-9B(Qwen35现有inventory绑定)；LoRA q_proj/v_proj/in_proj_qkv, r8 alpha16 dropout0, bf16（实际核对）, AdamW lr1e-4, wd0, warmup5%后恒定, micro1 accum16, epochs2, seed17, native turn-end 248046, max full seq12000，evidence8192，现有20步技术烟测和46GiB上限。500正例每臂64 updates（ceil(500/16)*2），600每臂76。最长chosen和rejected均验证。技术smoke不出正式adapter，正式从原base同init。实际数据、输入/输出token、负例forward、显存和吞吐决定硬上限。1483.9 tok/s是旧训练烟测，不能直接外推长序列、G2梯度、解码和判分；不承诺10h。B只提交一份有界联合pilot申请（可含分段技术验证、训练和dev；分段执行有明确止损）。 
排序信号诊断：在预固定fit/tune技术探针（非Cdev/confirm）记录每侧及双向 logp margin、正负目标长度、pair项与SFT梯度/量级、G1/G2实际变化和匹配步数。可用现有teacher-forced分数并少量确定性CPU公式测试；不为获得漂亮margin挑样。若真实最小差异被稀释且dev显示欠佳，唯一有界修订候选为仅对已对齐且经核验的语义差异span计平均logp（双方对应span、EOS/标点不作投机、全回复SFT保持、匹配负例forward），或先保持原损失；必须新身份且研究者决定，不能声称只是无意义参数调整。直接改总logp会引入长度偏差，不默认采用；不能据训练loss决定成功。若状态识别弱且执行在R*下有效，可将短状态QA/已有MemCalib适用性标签作为同样有界的替代训练修订（两臂共同监督），两种修订不同时展开。最终方法选择前仅一次科学修订/扩量（可选择扩量或机制修订，不默认两者）；技术安全停止不当作效果。
 
## 7. 开发与正式实验（控制真实成本）
### 7.1 先导：不以400组自然回复全矩阵阻塞开训
- Cdev目标400组(100/轴，800 anchor)，先在每轴预选10组共40组跑G0 R0/R1的短行为+状态探针，并对其中T/S做R*（40组是80组共同状态/自然子集的固定子集），用于验证任务/渲染/格式与实测预算；这40属于Cdev，全部预先固定、不作为独立最终证据，不根据结果换题；CPU构造与B接线并行。先导训练在已冻结独立家族分区、Cdev 400组目标的构造骨架/抽取顺序及足够fit后按批准执行，不要求先完成全部400组自然化/生成；初批40及80子集事前指定，未构造/不合格缺口如实报告，不补选有利题。
- 完整Cdev：3个模型×2表示×800 anchor=4800逻辑短行为调用；行为为明确选择/短回答（动作约束已知，不要求自然回复恰好同字符串；严格解析，仅对构造可判定选项/状态值用程序计分，选项位置平衡，另测无证据/仅选项小固定子集）。独立短状态QA在预选80组（T30/S30/I10/U10，包含上述40组）各2视图×6=960；与行为调用分离，答案/推理不回填自然任务。自然任务在同一预选80组的每侧×6=960，另60个独立开放任务×6=360。R*仅上述60组T/S×2 anchor×G0=120额外行为、120状态、120自然调用；R*与R0/R1在对应子集都有配对自然/状态/行为结果。完整Cdev六格及上述自然/状态/R*合计7440逻辑调用（不含Dselect、无证据小对照及重试）；若预算选择更小共同R*子集，须在运行前固定并报告。若实际资源不足，优先短行为六格、状态/自然的G0与训练后R1对照，再补齐；缺格不计算交互/不宣称全面比较。数量为计划逻辑调用，预检属于其中并避免重复；不能用短行为成绩代替自然执行。Dselect 300同题、实际冻结S0供给、G0/G1/G2×R0/R1视实际预算；预先冻结可计算完整对照范围，MCQ64、自然384 token候选，原生template与同模式一致。
- R*覆盖须事前确定，R0/R1/R*实际相同源；模型所有条件相同decode。对于raw已含日期文本，R1只改变显式注记；对无日期数据分开报告，不能宣称时间戳效应。
- 4个行为轴分别报组级两侧均正确、单侧正确、状态识别、实际行为；I harmful flip(原正确→加无关变错)，T真实改变成功、旧状态错误依赖，S主体/条件/时间分别，U充分侧有用性与不足侧无编造/适当帮助；MemCalib Ignore/Bound/Control分开过用/漏用。状态短答正确但自然执行错误是同题关联，不证明隐含推理真实过程。R*下的状态短答只检验注记可读/任务一致性（答案可能已被显式提供），不计为模型独立理解能力；R*的关键比较是同证据的实际行为和自然回复。实质错误+任务完成+自然支持独立记录；unknown、技术失败、未执行保留固定分母及可判定敏感性。
### 7.2 统计与决策
400组总计、T/S/U 300；q=.2 独立配对近似 SE=sqrt(q/n)：n90约4.7pp，n300约2.6pp，n400约2.2pp。聚类、分布及unknown会加宽，重复同模板不是400独立样本。旧3pp硬门槛取消。pilot 报配对点估计/区间、错误对称与保护项；开发实际值得关注改善候选≥5pp，需结合区间、可重复的逐组行为和外部dev证据；不是要求小样本显著或机械通行。接近零且不确定只允许一次有依据扩量或修订；明确恶化、无证据或无实际价值停止。发现积极的R1/G1/G2候选按最简单、成本及有用性选择，正式开封前冻结；不能事后以最佳正式条件选方法。原则：同时报告G0R0、G0R1、G1R0、G1R1、G2R0、G2R1，即便不利；独立R1效果、普通学习、排序增量与交互(差中差)分别。
正式Cconfirm：目标至少400组（按dev的discordance、真实簇及最小实际差异规划，200仅限预算不足且报告功效）。组级T/S/U both-correct pooled为预定机制/学习主终点（各轴固定等配额，分层汇报）；I不变性、充分证据利用、自然支持作为保护。正式主要比较候选三个：G0R1−G0R0（表示），G1R1−G0R1（SFT），G2R1−G1R1（排序）；若R1不可用的来源仍保留并按可见元数据覆盖分层。计划以Holm控制三项，配对簇bootstrap 10000 seed20261202、95%CI及预定cluster-aware检验。实际系统选定方法 vs G0R0 是独立应用主要比较，另按事前冻结分析族校正，不因选择而改写机制比较。未训练或未测的比较写NOT_RUN，开封前记录分支。非劣边界候选为行为5pp、ESC Overall 0.2/4（需研究者事前确认，基于区间，不能不显著当非劣），严重个人错误单列；预先定义边界、分母和失败/未知处理。正式规模依据实际功效和预算，不保证400足够发现5pp。例如 q=.20、目标5pp、独立配对、双侧α=.05与80%功效，粗略需约628个相关组；三项Holm保守规划可用α=.05/3，约838个，聚类还可能需要更多。若400组总量仅300相关组，正式不能承诺识别5pp；在开封前固定实际可测的最小效应/样本量，报告功效限制及区间，不能在结果后提高门槛。
### 7.3 正式公共外评与系统（保留情感支持）
最小收口顺序：独立Cconfirm主比较→PersonaMem真实供给→独立开放行为（优先RealPref）→实际系统与自然支持/ESC。若主张状态适配，优先补独立STALE证据；若主张记忆使用校准，优先补MemCalib held-out，按声明和可得性冻结；不把二者及ES-MemEval DG、全部消融/扩展都变成正式发表前门。缺关键外证则收窄相应主张，不用新自造基准代替公共考卷。
Experiment1：历史T1+W0诊断及G0受控表示/状态探针；不重跑所有历史项目。
Experiment2：Cconfirm六格与预注册比较，独立分轴及实际开放任务，R*诊断限定，MemCalib与STALE分数为专项证据。MemCalib general held-out官方指标，若用修改协议单列；STALE官方完整历史与8k适配分开，三维SR/PR/IPA，不能把回答计划等同执行外部动作。不可用则报告未运行，不自建无限替代考卷。
Experiment3：PersonaMem-v2 独立正式文本默认完整5000；若污染/预算限制，在开封前冻结有依据≥1000配对目标及实际覆盖，short MCQ修改协议不冒称官方SOTA，原官方prompt预选敏感性按可得性。RealPref开放约300目标作为自然行为泛化；不以同一合成模板证明自然泛化。使用已有E0/S0固定供给，真实检索不提供Direct或gold；B1低成本参照。公共主要对照为G0R0、最终方法及其同表示G0；若最终G2，须有匹配G1同表示；R1-only时仅需G0R0/G0R1。正式各项样本与运行臂在开封前固定；不是所有公开任务都默认运行六格。PersonaMem缺日期时不能作为时间戳有效性的主要外证。B GPU fp32 rerank已有140/140同包接线及约3.638秒/题p50结果（#56 B_W3），bf16非等价；复用合法冻结缓存做离线公平比较，线上必须真调用，计成本。
Experiment4：同一原始G0/选定final在None/M/K/MK固定低风险自然场景（目标80位置）、S0/B1真实运行中比较任务、必要信息利用、尊重边界、支持行为和有用性，至少两名独立真人盲评支持与事实/适当性；ESC-Eval尽量120未暴露英文role cards五轮官方七维，报告Overall保护及其他维度。ES-MemEval DG旧34场景已暴露，只作官方协议兼容诊断，不声称独立。若人评/独立ESC不可完成或支持表现无可靠收益，论文标题/主张收窄为可靠个性化资源使用，不宣称增强真实情绪或疗效。
实际持续历史read/write/reload、权限、忘记/禁止使用范围、原文可追溯；不将助手建议写成用户事实；仅确定可知的约束由程序强制，无法确定范围留unknown、澄清。系统测试目标100任务，每臂至少2轮交替、同硬件/驻留/并发；P50/P95首个有效文本/完整回复、检索/重排时间、tokens及失败、离线训练/建库单列。无额外在线大模型；R*不可部署。文本延迟不称Tokkio声画端到端。 
人评：研究者40 C错误及10正确、40训练组只用于诊断/构造，不冒充独立人评；独立2人校准100–150自然回复及最终120配对（约80开放个性化、40支持/Skill），盲态实际证据、任务、可多答案、tie/unknown；记录一致性及分歧，缺人评限定主张。伦理/许可遵循学校与数据源；不招募脆弱用户开展未经批准的干预。

## 8. 最小代码改动清单
路径相对于project/。B独占实现/集成运行；A数据及独立评价。以下是现有入口核查后的设计，不是已实现新方法。
| 任务 | 复用和薄修改 |
|---|---|
| 数据 | src/metacom_pm/need_aware/data/resource_learning.py scan/exposure_registry/make_runtime/build_packets/validate_training，resource_reuse.py memcalib_candidates，resource_reuse_release.py，resource_learning_handoff.py，contracts.py/history.py/personamem.py；仅新增必要v2数据构造及validator分支。 |
| 旧状态归档 | scripts/need_aware/resource_state_candidates.py proposal，test_resource_state_candidates.py；支持judgement及merge.views中的proposed_disposition/disposition，R标记及原/修复目标绑定，真实封存v3回归；不改旧输出。resource_semantic_calibration.py及semver_run.py复用，若旧线停止仅归档不改执行器。 |
| 表示 | memory/reader.py record_line/render/trace；data/contracts.py EvidenceRecord与data/history.py；agent/resource_learning.py explicit_pack/pack_units_native/pack_windows_native/provide/render/trace/deployable；agent/behavior.py mcq_messages/natural_messages/build、arms_wp3.py、native_budget.py。确保同包身份和raw逐字回归，时间字段真实存在才注记。 |
| Reader | runtime/training.py validate_fit_rows/encode_reply/reader_epochs/reader_plan/_reply_logp/reader_step_loss/train_reader/validate_reader_comparison；runtime/lora.py/models.py/hf_worker.py/authorization.py/budget.py/runner.py/ledger.py；保持训练核心。 |
| CLI | scripts/need_aware/resource_learning_run.py config显式新版入口且保留原默认，check-reader、train-reader、materialize、bind-requests、manifest-adapted显式G1/G2；check-matched是G1/Gclean旧合同不混；G1/G2调用validate_reader_comparison检查实际fit/order/init/steps/LR/负例，不仅通用matched；R0/R1新评测namespace，核对原生ids。禁止重写runner。 |
| 评价 | evaluation/resource_learning.py paired_cluster/holm/summarize，resource_learning_score.py，score_wp3.py/score_mcq.py/score_wp4_open.py，evaluation/stale_bridge.py及stale_bridge_check.py（固定上游prompt/隔离）；补成组行为计分，固定gold与runtime分离。 |
| 系统 | naa_system.py、score_system_v2.py、已有agent/companion.py、历史读写、固定Skill入口，适配adapter身份及表示。S1/S2 train-selector主体未启用，不做必经工作。 |
| 竞争方法 | 已有 resource_learning_run.py memadapter-materialize/next；B_W3_DECISION3记录MemAdapter主仓库未见许可证，保留原待许可状态，未批准不执行；不是缺代码就自己重写。 |

实际验收只需：合法源/owner/cutoff及fit家族隔离；相同包R0/R1和旧raw回归；无虚构时间；R*不能进入train/deploy；group不同source_ids合法且负例真实；G1/G2同数据及参数；适配manifest只改模型身份、相同渲染内messages/input_ids同；gold/权限/超限/审批拒绝。测试验证工程非能力。A独立核对一个实际数据交接和B共同运行身份即可，不拆成无限审批文档。

## 9. 最直接文献（核查范围与研究区别）
- [Memory Trust Gap](https://arxiv.org/abs/2609.01852)：特定受控action-scored任务，4B/8B metadata显著改善，oracle移除旧项后近满分；不是所有9B自然对话的保证，metadata并非新贡献，不能概括“增大模型总无用”。原摘要及作者镜像表7可定位；原HTML/PDF完整抓取受限，精确数值需A正文复核。 
- [MEME](https://arxiv.org/abs/2605.12477)：多实体依赖、更新/缺失，部分系统已存证据但未检出；内部强模型write-time传播方案部分改善且成本高。正文v1可读；说明供给、写入、使用区别。
- [STALE](https://arxiv.org/abs/2605.06527)：隐式冲突、SR/PR/IPA、CUPMem；不能声称首次状态适配。
- [MemCalib](https://arxiv.org/abs/2609.24259) / [implementation](https://github.com/Quark-Medical/memcalib)：原子级双向信用分配RL、Ignore/Bound/Control；现有数据复用，优先核查同预算公开baseline/weights可用性；不声称首次双向训练。
- [PACMI](https://arxiv.org/abs/2610.05732)、[TEPA](https://arxiv.org/abs/2608.07429)、[StateChangeBench/StateGraph](https://arxiv.org/abs/2611.02912)：来源依赖图、有效性撤销、传播失效及行动后果；不新建同类复杂图。
- [MemAdapter](https://arxiv.org/abs/2610.05162)：反事实风险、反思校准及证据生成，正面对照应用，许可/预算如上。
- [RAFT](https://arxiv.org/abs/2403.10131)、[PersonaMem-v2](https://arxiv.org/abs/2512.06688)、KnowPO/Context-DPO/ConMem/MemLoc，以及 PR#55 的 ESC-Eval/ES-MemEval/ESCA/RLFF-ESC 等。原数据卡承认PersonaMem全部LLM生成，无法逐样本人核；不能将所有官方回复当合法自然目标。
A用一页差异矩阵（目标、模型、训练/表示、行为、外评、成本）核查正文/代码和最接近对照。首选强可运行对照R1G0、匹配G1、现有真实retrieval。可合法取得且预算合适的MemCalib-RL或MemAdapter参考作为有限额外对照；不能只拿别人的不同协议分数称超过，也不让大型RL复现阻塞首轮pilot。若创新已被覆盖，明确缩小claim，别再造一个架构。

## 10. 收口顺序、职责、交付
W0 A：根因/旧结果/元数据盘点及小人审材料；B：R0/R1、G1/G2最小接线；同时准备fit和dev。W1 A实际合格fit、组审计、冻结Cdev及Open-dev；B集成共同SHA、真实编码与预算、统一联合pilot申请。W2 获具体批准后B单卡顺序执行G0探针、技术训练、G1/G2、开发评价；A只读封存结果复算。W3 以开发证据选择表示-only、SFT、G2或组合，最多一次有界扩量/科学修订；无可靠收益停止特殊方法，不自动回到Planner/RL。W4 冻结并执行正式Cconfirm、公共评价、独立自然支持及系统测试；W5整理完整论文和可复现结果。
仅三个阶段性成果：DIAGNOSIS（真实根因/旧路线决定及人审材料），PILOT_READY（实际fit、独立dev、唯一执行SHA和有界申请），PILOT_RESULTS（真实adapter、全分母结果、下一步决定）。普通CPU实施及必要技术兼容不另设审批，具体GPU/训练、下载、付费上传和正式开封仍按原安全制度批准，B独占A6000，原硬截止/存储/设备守卫不变。新数据/日志仅本机私有目录；不公开历史/权重/gold。每个阶段一个清晰交付，不再重复造多份汇报。
论文成功的条件：同题可控的实际改进（不保证每项赢），真实检索和独立自然帮助的迁移，支持质量证据与成本，明确比较与剩余错误，实际可运行系统。若仅R1改善，需研究问题及证据超出已有简单metadata基线；若仅G1改善，不虚称排序创新；若G2增量，报告真实效应与保护；若R*有效而实际方法无效，仅诊断不能称已解决。若全部无效，限定机制结论或停止，不保证期刊录用。
本文件基于公开固定源码、历史报告、上传日志及上述公开论文；没有服务器私有输出、未逐项证实2/36根因、未产生新训练/评价。400组、500正例、配额、预注册比较、渲染混合、单次修订为本次设计选择，数据可得性/真实计算/显著性仍须核查。
