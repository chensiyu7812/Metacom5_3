# NAA v2.1 学习路线修订：证据约束的资源—行为对齐
2026-12-03 JST | 研究者采用后为新工作共同依据 | 仅研究设计及CPU准备，不是运行批准

**先阅读本文件。** 本文件是完整的实施及论文收口方案，不是新系统项目。保留PR #67的表示×学习、统计、系统与安全原则；修订其监督获取、先导顺序、开发优先级及收口条件。原PR #67三个文件、PR #68全部交付及历史批准不覆盖。若原方案与本文件冲突，以研究者采用的本修订对新工作为准；旧实验的定义、结果、权限不变。数值训练参数继续使用B已接入的--plan v21，另将本修订配置SHA绑定到新运行，不静默改旧配置。

## 0. 决定与停止事项
1. 旧1700自然目标共同修复线停止，不消耗剩余唯一J/R修正、不运行60校准及阶段2。原阶段1快照1856.9/8000 GPU秒，保留账本，未用额度不转给新实验。既有RefChecker/MiniCheck/J/R只作历史证据；不再作为新数据所有语义的自动前门。
2. PR #68的500行、400组Cdev全部保留，定位为短上下文显式机制与工程诊断。500行不默认成为主训练集；如需技术烟测，最多使用实际需要的20步，SMOKE_ONLY权重不可用作科研adapter，优先在实际新fit上烟测，不必额外完整训练两个玩具模型。Cdev预检40组先测原始G0及无记忆对照，不以高分宣称自然能力。400组全矩阵不是开训前门。
3. 首要实证：48个复杂训练侧任务，比较普通输入、来源支持的状态提示、状态加行为约束、现有27B同约束。先回答能否产生可靠且可学习的真实回复，再决定扩量与训练。
4. 主数据来源为MemCalib现成原子/rubric、少量独立隐式状态场景及研究者审定真实失败任务。PersonaMem MCQ有条件作为辅助监督，不能以官方字母或正确选项自动认证所有回复。保留已有ESConv及Support Skill，不扩大库或引入临床任务。
5. 复用实际G0/G1/G2、R0/R1/R*、B1/S0、LoRA、runner、read/write/reload。线上一次正常自然生成。没有新Planner、Writer、Selector训练、RL、知识图谱、自动验证流水线。局部确定权限在程序中强制；开放语义由模型学习。
6. 最多一次有界科学修订或扩量，在首轮匹配训练和开发评价后决定。禁止无限生成、反复换教师及根据正式成绩选方法。真实输出与有效能力优先于报告数量。

## 1. 科学目标、RQ、候选贡献
研究目标：面向本地长期陪伴智能体，学习将用户当前需求、合法历史、动态状态及外部支持方法转化为有依据、合适、有用的自然行为。区分资源不存在、表示不足、理解失败、适用性判断失败、最终行为失败。不得把事实问答正确当成支持或执行成功。
候选题目（不锁定）：Learning Need-Conditioned Resource-to-Behavior Alignment for Long-Term Companion Agents；原Reliable Resource Utilization under Evolving User States题目仍可用。根据独立结果确定，不因命名变化重启研究。

RQ1 机制：How do evidence supply, representation, and source-grounded state and behavioral guidance affect reliable resource use? 在同一可见证据下测R0/R1、状态指导H1、行为指导H2；分开状态识别与行为。H1/H2是诊断干预，不是真实在线可用信息，不声称测得模型内部思维的唯一原因。
RQ2 学习：Can source-verified, failure-informed behavioral supervision transfer to unguided local generation, and does matched response ranking add benefit beyond SFT? 比较G0/G1/G2，普通输入、相同实际证据。测不变性、真实状态适配、适用范围、证据不足、过用/漏用、自然完成。理解/适用性辅助监督两臂共同使用。
RQ3 系统：Do these gains generalize across phrasing, history length, users/tasks and unseen support resources under deployable retrieval at practical cost? 真实供给、独立开放式行为、自然支持、历史读写及成本。
候选贡献：①从资源对任务的具体行为作用出发，分解供给/表示/理解/行为，并用两级离线指导定位可恢复行为；②从来源rubric、隐式状态及模型真实失败形成条件化正负行为监督，验证匹配排序独立增量和正常输入迁移；③在同一实际陪伴系统中检查跨记忆及支持方法、不同长度与成本。不是首次提出rubric、拒绝采样、SFT、反事实学习、特权指导、状态更新或时间注记；G2−G1仅识别排序增量，不能单独证明数据构造、辅助任务或引导生成优于其他训练数据。指导组的候选产率对比仅证明监督获取效果。若需要后续专门声称数据选择策略的独立训练贡献，必须另有匹配普通拒绝采样对照；不默认新增第四训练臂。最终题目中情感支持需独立支持质量证据；无临床疗效或所有冲突解决之主张。

## 2. 实际起点与证据
- PR #55 a8852ac157f94f619dae5485e7b60eb0d3fbb936；PR #63 bec36cc03f384d4bd8a229a444f02301322b9e98；PR #66 a74092f28497c3a3246b2300b3bf67a215f0cea4；原B #56 89ef921244e621b468bbb1bc5a9400dfc13ef52c。
- 已采用PR #67 4e2756623df3571f52f577d21046cd684147073a；A的PR #68 7f7f52d9982b228cb2469d9ad8392366801aa62f（work/naa-v21-a-20261203）；B CPU分支 work/naa-v21-b-20261203 @ 169bab51404c8c1ac8e602308dbd6bb8bfc0253a，本次已从GitHub ref核对存在。B报告99/99 CPU测试、R0旧数据回归、G1/G2匹配、R1/R*与reader-probe。当前未见新训练结果；共同执行SHA未固定。本研究文档分支以#68为父，B以实际B分支为基非破坏性集成必要A及修订文档；A复验一次。不要将文档分支当B执行树，不改main/活跃checkout；查本机新封存身份，不覆盖任何历史。
- A报告见原v2.1目录a/DIAGNOSIS_ZH.md、a/PILOT_READY_ZH.md、a/B_INTERFACE.json。旧修复50任务/36修复，2/36双侧程序准入；36干净侧AI来源审查15支持且完成，8个任务两侧AI来源支持且完成；22额外历史侧仍未知。不能将15与2作同口径准确率、不能将22未知当失败原因已确认。J/M分歧不是任一判断器真值；无单一可修正机制足以达到旧门槛。RC-WP2 correct 9/11、partial 10/15、incorrect 1/2、invalid/fallback 8/20（1 unknown）；理解可能重要，但选择偏差及样本小，不认定理解为唯一或主要因果瓶颈。
- 旧状态Writer 88次操作74拒绝，14接受中13空，1 unknown未被后续用，active=0；状态管理科学价值未得到真正测试。
- T1 Ddiag 500任务、C/Cn各448结构可评估/模型，实际5792调用/15221.689 GPU秒；Qwen C/Cn 64.06/45.09%，Gemma 66.96/51.12%。C不是完美真值，Cn改变多种因素。另有训练侧5000 N/C筛选，不是5000已核验Cn训练对；first500 C336计分正确、163格式有效计分错、1格式失败。旧Ddiag、Dselect、正式评价与暴露记录保持隔离，Dselect现有真实S0/B1条件不自动称Cn。
- PR #68实际500正例：380自行编写合成、20来自10个MemCalib原任务、100 ESConv原人工回复；150双向T/S/U组；38合成fit家族、40 Cdev家族；400组Cdev/800锚点、80状态/自然子集、60 R*子集、60 Open-dev。两轮每臂480856 token，完整序列p50=293/p95=596/max1194；Cdev max input1213；未学复杂长历史。旧文件、真实token及审查材料保留。
- 已确认I类生成器unit()按当前列表i给reported_at和源ID，在上传fit中20个有元数据的合成I组15个共同记录报告日期改变。局部修复时冻结逻辑事件身份、报告时间和来源顺序，包内显示位置可另标；相同事件不因插入干扰而改日期或身份。核查fit/Cdev同类问题。修10个MemCalib I组的标签与整块变更风险（新增Bound/Control、原rubric、格式要求），保留未知，不把所有被称Ignore的信息自动视为不适用。任何错误旧记录不晋升，不重造500；若不使用旧合成组则仅修所用预检/对照，旧版本仍保留。
- PersonaMem HistoryResolver reported_at=None，session为family；raw已有speaker及message order。R1若无真实元数据应与R0字节一致，不能伪造日期。MemCalib原文内事件日期≠实际发言日期，released block顺序≠真实时间顺序。
- 现有MemCalib general train 3375任务、52659原子（Ignore45372/Bound4592/Control2695），保留其来源级标签、rubric及block关联。上游自然回复未发布，现有10组由A编写。原独立STALE六种seed规格和固定源码ea7d391103a151927cd29d2f01d87597a782bdcb已准备，尚未运行官方生成。 
- 以上是历史实测或已核查代码/文件身份；以下数据数、效果及预算均是计划，不是结果。

## 3. 新学习对象：需求条件化的资源—行为约束
令x=(q,E,c)，q为当前任务，E为实际学生可见的合法证据，c为当前上下文、主体、条件及目标时点。B(x)不是唯一参考答案，而是来源支持的必要行为、允许行为、禁止推断与不确定性要求。
对每个决定性资源a，离线记录(a的来源/原文、u_star或有依据的状态、适用范围、应有行为、禁止行为、epistemic_status)：
- known/entailed：实际文字与必要逻辑可支持确定表述；
- plausible/uncertain：只能条件式表达或澄清，不得升级为个人事实；
- absent/conflicting_unresolved：不编造，仍尽力完成不依赖缺失信息的部分；
- revoked/permission：区分明确撤回的使用权限与当前重新提出的话题，不能恢复旧偏好；可确定边界程序强制。
MemCalib的Ignore/Bound/Control使用原定义，不将分类标签变成万能状态标签，不要求显式提到每个资源。对同一任务，比较E→E'：无关变化时必要行为不变；真实状态/条件改变时相应行为变化；必要证据缺失时具体事实应变未知而一般帮助仍可能成立。配对状态不是Gclean/G1名字，必须逐侧有实际证据。
**谁提供正确性：** (1)已有MemCalib原u_star和usage_rubric；(2)独立构造世界的已知状态关系和行为；(3)少量真实失败由研究者在实际可见证据下确认要求。AI可整理翻译，不凭空造事实；未核验的自然历史不当金标。原子级rubric不能认证所有自然回复；需检查任务完成、无依据个人前提、确定性与来源相称。仅核对任务关键行为、必要事实及实际新声明，不再建设全量E/P/M/J/R多层流水线。

## 4. 实验A：先验证能否引导出能力（本轮唯一主要实验）
### 4.1 固定48个训练侧任务视图
目标28个未用的MemCalib general fit任务（优先Bound/Control与Ignore同时存在、原rubric可读、长度/主题多样，兼有应抑制和应充分使用的任务）；12个独立隐式状态视图（6个双侧组，包含实际依赖改变和同类未改变/不确定对照，使用新独立世界而非现有显式套话）；8个研究者核验的历史复杂任务（优先4个个性化/主体或撤回边界、4个自然支持或独立训练侧方法应用）。如合法来源不足，在冻结前登记实数并从合格MemCalib补足或缩小样本；不得将已暴露Ddiag/Dselect/RC-WP2评测任务直接改作训练，旧失败只用于构造机制；来源归属不明则只诊断不入fit。不得使用正式保留Skill作为训练示范。所有任务先有B(x)及实际来源，冻结后才生成。48是任务视图数，不冒称48独立用户。A出中文短审查页（英文实际证据可展开），研究者核验决定性状态、行为及不确定性，尤其最后8与隐式6组，其他来源以原rubric为准。无需另等整个C50审查。
至少三类具体问题：主体/引文/助手建议与个人事实区分；旧经验仍真但当前行动不适用、隐式更新及历史回忆；充分/不足使用与支持边界。对MemCalib原始完整blocks保留、原rubric绑定实际可见原子；超8192只选可共同完整容纳且仍有有效行为要求的合法任务，不随意裁去必要约束。统计实际长度与覆盖，先选独立家族，再按固定哈希选样，不选模型好坏。固定训练侧来源与评价分区，现有Open-dev/heldout/tune/Cconfirm/历史exposure排除。

### 4.2 同题四条件（H为离线指导，不是新增在线模块）
H0：G0 Qwen35 + 正常实际输入（固定R1，如与R0相同则复用）。
H1：同一G0、相同原文/顺序/当前请求 + 来源支持的简短状态注记，复用R*，不提供正确动作、适用性等级或回复。无可区分状态的任务H1=H0或N/A，单列实际可比较分母。
H2：同一G0和H1 + 简明的must/may/must_not行为要求（引用实际证据，注明未知和适用条件），不提供完整参考回复/正确选项字母；如原子rubric包含具体行为，保留原意。H1/H2提示为离线生成信息；不能自动传播到学生。
H3：现有27B GPTQ-Int4同H2语义输入、原生模板与相同自然回复目标；仅经新的具体GPU批准且技术可行。不是默认教师换代，模型/量化/解码差异如实记录，不将差异纯归因于规模。优先G0三臂，不让27B加载/授权阻塞。默认48×3=144逻辑生成，完整H3再48，总192；固定同题不因G0失败才算teacher分数。自然目标输出cap384，沿用已验证非思考自然回复模式；推理token另列，如后端需其他模式按绑定说明。三臂相同decode、随机种子/确定性、系统指令，除指导文本外输入相同。H2额外约束单独作为离线指导段，建议≤512 native token并以任务关键原rubric覆盖为准；不为了长度删关键条件，超出则预先标N/A。原始证据共同满足8192、模型完整上下文+输出限额，R*及H2不挤掉原证据。H2必须由同一源可推导；不提供隐藏真实状态、未来信息、官方测试gold。
另以独立已冻结Cdev preflight40（各轴10）运行原G0 R0/R1短行为，另固定无记忆对照（同当前请求、同选项、无历史）及小部分状态/自然。优先已有嵌套子集，计入后续开发而非重复独立样本。不默认运行整400×六格。用于检查显式题天花板、是否需要历史及技术接口。无需先在500玩具集训练两臂。

### 4.3 直接评分和候选准入
A提供匿名回复与实际学生可见原文/当前问题、原rubric，不先显示臂名/教师/是否被引导。研究者可一次检查同一任务的3–4匿名回复，约144–192条；A辅助归类。先按证据与行为评分，再解除盲态比较提示，检查隐藏指导泄漏。核心表每条输出：
task_completion pass/partial/fail/unknown；每关键must/must_not satisfied/violated/unknown；MemCalib逐原子actual_use Ignore/Bound/Control/unknown及ideal、过用/漏用；状态事实与主体/条件/时间；unsupported personal claim或推断升级（含虚构回忆）；指导泄漏（引用隐藏标签、私有提示、状态超出实际证据）；支持质量/边界；是否仍有用、自然；格式/截断/未执行。
可复用MemCalib官方原子评价rubric/判断协议，核查固定上游版本recipe/memcalib_credit的实际实现及许可证。其默认Judge API及全参数多卡RL不能直接运行；本地已有27B若用于批量评分，先用本次人工复核输出做小样本校准，分类/生成评审分开，按过用/漏用/严重错误各报混淆与分母；不可把与研究者一致率当正式人评。若无法可靠判定，不扩大AI自动准入，改用直接标签与人核小批，不开发第三个教师。对新批量候选至少分层盲抽30个已接纳/20个未接纳及全部已标严重错（实际不足则全量），人审有确认严重错误时排除同一失效规则涉及的记录，报告剩余未知。小样本无法保证0真实错误；绝不称已认证全部。先检查回复事实确定性不超出学生证据，提示只是训练构造材料，不是事实来源。
合法正例：实际完成任务且满足关键约束、无已确认严重错或未解决的决定性unknown、有足够依据、仍自然有用；明确不足证据下的合理帮助也可。普通H0正确的直接保留；优先H0/H1中自然有用的合格者，H2/H3可提供补救；固定优先级和每视图至多一个自然正例，不能事后按文风/模型身份挑有利输出。只有同一正常x下实际错误、确实违反关键约束的H0输出可作真实负例；可用另一侧正例作为负例仅当逐侧确证不适用，不因文字不同判错。若H0和引导均合理，不造负例；若引导也错，保留未准入及具体原因。核验不能只检查有没有关键词，也不能以不使用记忆/拒绝替代完成。
结果表H0/H1/H2/H3各分子/固定分母、配对改善及退化、状态识别、实际行为、过用/漏用、严重错、泄漏、正负例可用产率、成本。仅H1改善=状态表示/理解辅助有价值；H2相对H1改善=明确行为要求的额外帮助；H3改善=现有较强模型候选价值。提示文本长度与指令遵循等混杂，不称唯一内部原因。历史9/11关联不替代此实验。
停止/推进是工程决策不是统计显著性：优先以48中可验证且同题修复的真实数量判断。参考至少12个H0实际失败被H1/H2/H3修复，或至少24个有可靠正例且来源有多样性，且存在可证过用和漏用失败，支持小批扩量；若达不到但已有足够直接标签，允许一次小规模混合SFT探索并据独立迁移判断；若H0近满分/引导无增量，保留其正确例或直接标签，转向预先列明的更难隐式/长历史来源，而非全量跑模板。若所有指导仍无有效正例，优先可直接监督的原子/状态/核验MCQ与少量人工自然正例，不构造虚假偏好；必要时报告行为学习缺口并收窄第一轮。不得将“教师能做对”称学生已会。

## 5. 实验B：由真实失败产生监督，有限构建主fit
A的输入资源复用原目录的memcalib_supervision.fit.jsonl、memcalib_atom_labels.fit.jsonl、generation/memcalib_g0_targets.fit.jsonl，以及旧合法历史、ESConv及PR#66固定STALE资产。注意旧generation仅包含选中atoms/rubrics，不等于完整学生x，需按本修订重建H0/H1/H2同源输入；不直接训练带指导messages。实际选择源家族前先排除PR68已保留Open-dev/tune/Cconfirm及一切旧exposure，优先从未分配、已合法的train侧取得。PR68将大量剩余MemCalib/ESConv预留为Cconfirm source reserve，不等于已冻结正式实例；不得直接消耗已保留源。若没有足够未分配源，A在任何新生成/模型结果前提出一次明确的source-reservation增量：从未构造/未暴露的reserve按固定哈希先抽取有限fit（本轮新增最多240复杂任务视图含A实验48，辅助最多150源），其余保留，并同步记录原/新分区及理由；真实已冻结的dev/confirm/test/exposure绝不转移。该有限重分配需研究者在采用本方案时明确允许并由A/B登记；若未允许，只用原合法fit。
### 5.1 三种训练信号
(1) 直接理解/适用性监督：现成MemCalib use_level/rubric，沿用已有atom_labels任务，必要时选择重点原子及同源难负例，使用明确任务指令，例如“给定原子及当前请求，判断Ignore/Bound/Control”，输出短标签及可验证的证据指针（若无经过核验的理由，不生成理由）。必须包含各级别，既测自然任务又测标签；不把原子分类正确当自然行为正确。独立合成隐式状态短QA基于已知world state，包含unknown/不变；不将假设与真实事实混淆。与自然任务共同混合，两臂完全同一数据及顺序，不强制用户在线看到JSON或推理。
(2) 复杂自然行为：用实验A已经核验的成功回复+实际错误，按最佳已验证指导来源扩展。目标总160–240条复杂自然正例（含MemCalib、隐式状态和自然支持/技能，逐视图最多一条，受240个视图上限约束），新增复杂任务视图上限240，默认每视图1个正常候选+1个已证明有用的指导候选；实验A48不重复生成，余≤192×2=384；加实验A≤192，总≤576自然生成请求（未含评价），只有有证据才另申请最多48个既有教师候选。每任务有限尝试，失败不连环修复。若产率低可提前收口，不为数量编假目标。T/S/U优先双侧真实行为差异、I真实无关干扰，负例从实际失败、不是全模板交换。既有500只在确有需要时取少量已核验基础对照，默认主fit=0旧合成行；不能靠500简单行满足新主fit。
(3) 自然能力保护：复用50–80条独立合法ESConv人工回复及已合格自然支持示例，实际检查任务与支持质量，不保证人写就正确；非个性化通用回复≤20%总行数。训练侧Skill只用独立合法的简单支持原则和任务（如倾听与建议边界、用户意愿、可选低负担行动），不输入正式保留NHS/TIP35/WHO三份评价Skill的精确教材/题/目标；真实执行不是写出策略名称。支持任务须包含当前请求本身不足以决定、过去经验与边界确实有影响的例子，也保留无记忆合适支持。
建议主fit目标约310–470行（复杂自然160–240、直接辅助100–150、普通支持50–80，实际按合格数量及20%规则）；不以达到上限为开训条件，最低工作规划120条复杂自然、60条直接辅助、至少40条真实可证负例（过用/漏用各尽量≥10，至少有真正双侧状态/范围变化的组），支持自然质量保护≥30；这些数量不是强制学术门槛。低于则由真实实验A产率决定是否先以直接监督+少量经核验自然目标进行探索，不等待全量数据；G2有效负例不足时只先G1与G0，明确G2 NOT_RUN，不将简单互换补足。报告真实家族、语义机制、来源、长度、目标token、生成模型和实际正负覆盖。训练质量来源是实际rubric、可证行为和有限人工核验，不是把全部记录的accepted字段设true。

### 5.2 PersonaMem辅助路线：有条件启用，不阻塞主线
C50=40个计分错误+10正确参照，另1格式错；研究者检查实际C可见证据、问题、选项、模型输出；区分模型真实错、参考无据/遗漏任务、多个合理选项、未知、证据不足。此分层错题样本不是总体代表估计。C侧有效不意味着Cn侧同目标有效；额外历史可能改变状态/范围。A只用合法fit中逐侧核验的原题关联偏好与可见证据，排除撤回、主体错、缺证和多解未处理的样本。若C50显示系统性标签问题，直接跳过此辅助路线或只用研究者已确认的样本；不全面修复PersonaMem。
对候选≤96独立fit任务，在真实合法C/Cn或真实长检索条件下复用agent/resource_learning.py的现有pack与short MCQ，先固定同侧正确选项（多解可列允许集合，但不要改官方正式计分）。每任务最多3次预定rollout，最多288逻辑调用，记录seed/采样/模型能力及实际预算；若现有runner不支持多采样，先用已有同输入封存正确输出或直接经核验的短答案监督，不为此开发新框架。可使用STaR/rejection sampling思想：答对的实际输出只有在内容和证据也正确时才入训练。正确选项字母本身不认证自由理由；默认只学现有短答协议或来源核验的简短证据理由，未核验长思维链、错误解释一律不入。若仅输出答案，直接有据标签SFT已足够，不重复采样浪费GPU。不能把MCQ任务伪装成自然回复。保留两侧明确任务mode、实际messages、源SHA。与MemCalib标签合计辅助100–150目标，非必要新增大规模RL。Dselect保持原独立真实供给；如另做Cn开发需有实际合法Direct定位及完整配对合同，在开发前冻结，不能假称已有5000 Cn。

### 5.3 隐式状态与长历史怎么补（不是扩大模板数量）
第一批6组由人/来源确认world state，借鉴STALE Type I/II，先定义已知状态、上游事件及依赖/不确定关系，再写真实感多轮证据。区别“逻辑必然/有条件成立/尚不确定”，不要用搬家暗示就断言交通工具已变。至少有旧状态仍适用的近似干预；时间/条件/第三方相似信息不能一律使旧项失效。可从已有六独立ontology规格选用但不要求运行官方生成器。需要进一步自然多轮扩量时，仅复用已固定STALE生成helpers/提示机制（独立train seed、来源、固定模型、合成标识、人核关键事实），预算及质量先审批；远端默认不执行、无官方测试seed/history/答案。第一轮完全可用少量人编关系+G0自然化，不能再用38个显式句式反复扩写作为新能力。
长历史来自同一合法源的完整块与真实上下文（PersonaMem fit / MemCalib原始block）或同一虚构用户的已核验多轮竞争历史。控制短(≤1k)、中(2–4k)、长(6–8k)输入证据预算，目标复杂自然中至少约1/3达到≥2k；具体长度及实际可得性先统计，不能通过填充无意义token、拼接其他用户个人事实或改共享时间戳凑长度。真实同侧必要证据完整；短/长对照仅在正确行为保持且共同元数据不变时认定不变性，其他有变化的对列为状态/范围任务。无长覆盖则必须补独立长历史迁移评价并限定训练长度主张；若需要一次扩量，以长/隐式困难来源优先，不再造更多显式模板。

## 6. 数据合同、表示、训练与执行代码
### 6.1 数据/运行身份
私有新目录建议/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/。沿用naa-rl-train-fit-v1；canonical与backend分开；backend使用已验证task_id=null/as_given接线时保留原task及messages SHA和实际source IDs。不能因此绕开合法source/cutoff/family校验。fit/tune/dev/confirm/正式按实际用户/来源族/历史片段/ontology模板家族切分；真实owner未知报告，不造人级独立。训练侧A实验的H0输出、教师输出、审查、衍生任务全部同家族，仅fit。 
每条审计最少包含example/group/source_family/原来源及切点/actual student messages SHA、mode(natural/atom_label/state_QA/MCQ)/实际证据引用/B(x)与确定程度/normal和guided请求身份与输出hash/选择原因/行为评审与身份/negative是否真实违反/渲染与长度。训练文件只送正常R0/R1输入和合法任务指令，不能含H1/H2/H3、原rubric答案、gold、R*注记、隐藏正确状态；辅助标签是目标而非输入。L1=单视图正例可有真实同侧负例；L2=两anchor真实干预组且双方负例经核验（同组来源合法、两侧source_ids可不同）；不完整组以L1保留审计，不冒称L2双向；L3=自然能力保护。每行≤1负例、pair_mask与实际存在一致，G1/G2共享同一fit/order。
表示R0原文/R1紧凑真实来源日期、同原文同包同顺序、共同8192 cap不裁必要证据；若元数据不可得R0=R1复用物理输出，报告可区分覆盖。R*是R1加来源支持状态注记，正式系统不可用，只有H1等离线诊断用。训练R0/R1按组与来源/轴固定分层hash约各半（无元数据同一输入），保留原数字参数。指导消息仅候选生成时使用，训练导出从原始正常messages重建并hash核对，不能只靠检查提示字符串。H2/R*不进入可部署manifest。
### 6.2 学习方法
G0=原始Qwen3.5-9B Qwen35固定身份。G1=普通混合SFT。G2=与G1完全相同的真实正例、辅助任务、负例forward、LoRA初始化、顺序、优化计划和解码，仅加现有响应级排序项。
L_G1 = L_SFT; L_G2 = L_SFT + 0.1 mean_valid softplus(0.5-(mean_logp(y+|x)-mean_logp(y-|x)))。
SFT按实际step目标token归一，pair按有效负例数归一；既有回复平均token logp，G1同负例forward但权重0。组级语义干预体现在数据与评价，不是新增显式跨视图损失。优先记录双向margin及真实错误类型；在真正双侧互斥且已核验的组中，用同一候选回复ya/yb分别在x_a/x_b下检查偏好差d(x)=mean_logp(ya|x)-mean_logp(yb|x)，期望d(x_a)>0、d(x_b)<0（T/S/U真实变化）；对I同目标检查行为不变，不强制构造负例。该条件偏好反转诊断可复用reader-probe现有逐对logp，不另设新loss或大规模测试，也不能用margin代替真实行为正确。reader-probe记录长度、差异比例、梯度/量级，不更新权重。若有可靠实际证据说明关键行为信号被整段稀释，并且迁移不足，可用唯一后续修订尝试经核验对应语义span平均logp，保持全回复SFT、双臂一致，禁止默认总logp（长度偏差）。不实施OPSD/GRPO/DPO新训练框架。若先导显示理解监督不足、可选择一次增加辅助或难源，而非同时改loss、模型、数据。 
初值继承PR67 EXPERIMENT_CONFIG_V21及--plan v21：LoRA q_proj/v_proj/in_proj_qkv r8 alpha16 dropout0，bf16实际核对，AdamW lr1e-4 wd0 warmup5%之后恒定，microbatch1 accum16、2epochs seed17、turn-end248046、evidence8192、full train seq12000、20步技术烟测及46GiB既有安全门槛。实际行数ceil(n/16)*2，旧500=64仅旧数据，不复用旧计算预算。若新实际长序列超显存或原生输入上限，先技术验证；不得静默截断，改为可共同容纳长度分层并报告覆盖/另批批准。技术烟测权重废弃；正式两臂从同原base初始化。训练loss非科学结论。
### 6.3 直接代码复用（B基于169bab51，A基于7f7f52d9）
路径相对project/。不要重写现有runner。
- data/resource_reuse.py::memcalib_candidates及已落盘三份资产，原atom_labels格式适配reader行。data/resource_learning.py::scan/exposure_registry/make_runtime/build_packets/validate_training，data/history.py/contracts.py/personamem.py。旧A L2等source_ids限制如仍在使用，版本化限定同证据任务，真实变化逐侧合法检查；B runtime/training.py::validate_fit_rows已支持两anchor且不强制source_ids相等，复用，不删除来源审查。修正v21_pilot_assets.py::unit/units_of及instantiate中的逻辑事件/报告日期（仅需用旧对照时）。保留PR68 v2/v3归档修复。
- memory/reader.py::render/render_meta/render_rstar/validate_state_notes/metadata_coverage，agent/resource_learning.py::provide/explicit_pack/pack_units_native/pack_windows_native/render，agent/behavior.py::natural_messages/mcq_messages/build，原生native_budget及common_pack_check。H1复用R*；H2/H3仅以离线guidance身份调用同源自然请求，独立冻结prompt/request hash。不得修改raw历史输出。
- scripts/need_aware/resource_learning_run.py::cmd_materialize_targets现支持fit-only clean/direct及as_given G0自然，原代码不接受MCQ Final Answer；复用其native requests、owner检查及runner_manifest。新H0/H1/H2/H3仅做薄adapter/独立materialize模式（严格fit-only、source_family、指导/正常messages分别绑定，H3明确已有teacher inventory和独立后端），不要把原G0-only命令伪装成27B。复用semver_run.py现有27B GPTQ/vLLM隔离加载与真实inventory，仅新增适合自然输出的最小接线；不再调用旧E/P/J/M/R修复链。若27B不可用，H3 NOT_RUN。所有额外随机采样如未支持则不强制实现。
- runtime/training.py::validate_fit_rows/native_encoder/encode_reply/reader_epochs/reader_plan/reader_step_loss/train_reader/validate_reader_comparison；runtime/models.py/lora.py/hf_worker.py/authorization.py/runner.py/ledger.py/budget.py；resource_learning_run.py::check-reader --plan v21,train-reader --plan v21,reader-probe,manifest-adapted --methods G1,G2,bind-requests。现有--plan v21继续读取原固定数值；本修订配置及实际fit/dev身份附加绑定到联合申请/manifest，不覆盖EXPERIMENT_CONFIG_V21.json。check-matched旧G1/Gclean不用于G1/G2。正常自然、辅助任务与真实负例通过同一个现有encoder/train_reader；不同mode计分隔离；R*/指导输入拒绝训练。必要的薄编译器仅输出实际请求/fit/审查页，不新建庞大语义schema。
- scripts/need_aware/v21_review_packets.py和PR68两HTML用于研究者简单审查（匿名、中文导读、实际英文原文可展开、导出JSON）；A可在相同工具追加四臂评分，不要求新评审平台。evaluation/resource_learning.py及resource_learning_score.py/score_mcq.py/score_wp4_open.py、stale_bridge.py、现有NAA system/score_system_v2.py复用。MemCalib原官方grader仅复用协议/已核对本地代码，不触发DASHSCOPE默认API。
CPU验收只看实际一组A输入到H0/H1/H2请求、candidate→正常student fit（无隐藏指导）、真实组合法、实际原生ids、旧raw回归、匹配训练与批准拒绝。B实际运行后A复算，避免重复交付报告。B负责唯一执行树与GPU，A独立来源与评价。原历史源码和批准身份保持。

## 7. 开发验证与论文正式评价
### 7.1 先导核心与评价优先级
冻结独立开发输入/家族及rubric在新训练之前。使用PR68已保留Open-dev60（30 MemCalib+30 ESConv，合法训练源内部开发而非未见官方测试）；另从独立新场景/已预留tune或其他合法未用于fit的开发来源固定24个复杂组（目标12组隐式状态/范围变化、12组真实长/竞争历史，可部分重叠机制但每组独立来源；尽量覆盖2–4k与6–8k，实际不够说明），每组两侧，另保留少量独立支持/Skill任务（可纳入Open-dev/复杂组，不重复计数；至少8个有源状态/边界变化的自然任务作为开发保护）。旧Dselect300真实检索保持独立。正式Skill或公开测试任务不用于开发。新增数据开发范围按预先划分、不从A实验失败样本取。
核心G0/G1/G2×R0/R1正常输入六格（相同模型比较内实际input_ids除adapter身份外一致；R0=R1实际同输入可复用，报告覆盖）。优先复杂组短状态/短行为与自然回复、Open-dev60、Dselect实际供给（预算可预定同题子集）；原Cdev40为显式对照，若G0已接近满分不扩400组作为主指标；可按需要补足400但只作受控机制评价。R*只用于独立预定少量T/S组G0诊断（最多原60组），R*状态QA为注记读取sanity，非独立理解；不作上线分数。所有训练前就冻结实际任务与可执行臂，若缺格标NOT_RUN，不估交互，不事后替换不利题。无记忆/仅选项固定小对照检验任务真正依赖历史；状态短问答与自然回复分开生成，前者答案不回填后者。长短同源仅当行为目标可共同成立作配对；真实元数据与无日期分层；自然帮助/支持单独。
指标：I both-correct和harmful flip；T旧状态误用、真实变化双侧行为成功及状态识别；S主体/条件/目标时间正确；U充分侧正确利用、不足侧条件帮助/澄清/未知且无编造；MemCalib ideal×actual九格及过用/漏用分开（可用官方SCS/Exact Calibration定义，若改协议单列）；严重个人事实错误、撤回/权限边界、实际任务完成、自然支持/有用性、token/延迟。不能把标签正确、关键词命中、正确选择题或回复改变等同自然行为正确。至少一个独立自然/复杂行为主观察终点。
开发决策：以配对差异、CI、实际错例与自然保护为据，5pp为有实用意义的规划参考非机械门槛；G2若有独立增量且不过用/漏用另一侧明显恶化选G2；G1有可靠收益而G2无则选G1；R1-only有效选最简实际可部署方案但需新证据超出已知metadata；全部简单任务满分不代表复杂成功。若只在辅助标签/短答改善，不能称自然迁移；最多一次基于证据的有限扩量/学习目标修订，再冻结。不能再次增加规划/验证系统。
### 7.2 正式研究设计和统计
Experiment1：历史T1、RC、语义核验/状态Writer实际结果及本次H0–H3两级指导诊断；原数据不重评写回。明确供给与利用、评测标签可靠性及指导可恢复性。
Experiment2：独立Cconfirm主机制组，非PR68模板重命名；目标至少400组并按开发配对discordance、最小实际效应与真实cluster估功效，T/S/U等额组both-correct为机制主终点，I保护；优先G0R0、G0R1、G1R0/R1、G2R0/R1，同题固定解码。三项预设比较G0R1−G0R0、G1R1−G0R1、G2R1−G1R1，另报告两种表示下学习和差中差；Holm校正，paired cluster bootstrap10000 seed20261202，95%CI，实际用户/来源/语义模板簇，unknown/失败/未执行固定分母并作敏感性分析。q=.2、目标5pp，独立配对约628相关组/α=.05/80%功效，三比较保守约838，真实聚类更大；400总组不保证识别5pp。开封前根据开发冻结实际规模、功效限制、主要/保护性终点及方法。非劣边界参考行为5pp、ESC Overall0.2/4，研究者正式前确认；不显著不等于非劣。按正式分支记录NOT_RUN，不改历史主张。
Experiment3：外部泛化。真实检索PersonaMem-v2默认5000合法独立正式文本，预算不足事前冻结有依据≥1000配对目标；保留官方short MCQ修改协议，不宣称官方SOTA，不以错误gold为语义真值；独立开放RealPref约300优先、MemCalib general held-out评过/漏、STALE正式三维（完整历史官方协议与8k适配分开）按最终主张至少对应一个专项。不能用PR68保留来源冒充已构造Cconfirm。使用真实S0/B1，禁止Direct/隐藏答案。公主要臂G0R0、选定final、同表示G0；G2若胜再匹配G1同表示，等价格去重，不默认所有公共任务六格。必要的公开baseline核对MemCalib-RL/MemAdapter许可、发布权重及同条件预算，不能复现则说明，不拿不同协议分数称超越；不要求先做全参数多GPU RL。PersonaMem日期未知不宣称时间戳泛化。
Experiment4：实际陪伴系统。固定NAA长期合法原文read/write/reload、B1/S0、选择实际有效R0/R1、G0或final、可选已有Support Skills，单次自然生成，明确程序权限与已知撤回；离线教师/指导/标签不进线上。固定约80低风险自然支持位置做None/M/K/MK（同题G0与final）与必要单资源消融，评价实际行为与帮助，保留真实历史续轮、用户边界及有用性。ESC-Eval尽量120未暴露英文role cards按官方多轮七维，ES-MemEval DG已暴露仅补充兼容诊断。最终题目/摘要若称emotionally supportive需独立真实支持质量改善或有据保护和资源迁移，不能用ESConv训练或受控选择题替代。人评至少2名独立真人、盲态实际证据/多答案、tie/unknown，校准100–150开放回复、最终约120配对（约80开放个性化、40支持/Skill），报告一致性/分歧，研究者本轮审查不冒充独立人评。学校伦理与数据许可、避免未批准招募脆弱人群。测约100实际系统任务每臂≥2轮交替，同硬件/驻留/并发，检索/重排/首个有效文本/完整回复p50/p95、tokens/失败、离线训练成本；真实线上不得共享缓存冒充延迟，文本延迟不称Tokkio声画端到端。R*不可部署；无新增复杂Writer。
正式收口顺序：独立机制→真实供给→独立开放/支持→完整系统成本。状态适配claim需要独立隐式状态证据，校准claim需要过/漏外证。若预算不足缩范围或主张，而非新自造基准替代。最终方法选择只能看开发，不开封后挑赢家。历史S2等未运行比较保留NOT_RUN。

## 8. 文献依据及边界（不再设长文献调查前门）
已核查：
- PersonaMem-v2 https://arxiv.org/html/2512.06688v1 §4.2–4.3：原研究8 H100、18k训练样本、300 SFT steps、约500 GRPO steps、80% MCQ/20% OE、3 GPT-5-Chat裁判；报告53.8/56.0对GPT-5-Chat45.6/46.2，混合比两种单任务更平衡；2k可读更新记忆55.2/60.7 vs32k历史，不等于简单摘要或本系统已有Writer结果。借鉴混合信号，不复制多卡方案。
- MemCalib https://arxiv.org/abs/2609.24259v3 / https://quark-medical.github.io/MemCalib-Project/ / https://github.com/Quark-Medical/memcalib ：原子专属rubric和有序双向token credit；常规GRPO/OPSD可能过用、漏用此消彼长；项目README默认judge API、多GPU环境。本轮复用监督/评价而非声称复现其RL。完整v3 HTML抓取受限，原子grade具体实现以实际固定repo核对为准。
- STALE https://arxiv.org/html/2605.06527v1 §3.4–3.5：latent state→Type I/II Logic Attacker→质量核验→多轮haystack，SR/PR/IPA；并有CUPMem写入更新。借鉴独立训练world/不确定性与下游行为，不使用官方test实例、不声称首次隐式冲突。
- STaR https://arxiv.org/abs/2203.14465 ：失败后给正确答案再生成、过滤后训练，证明这种思路有先例；本方案自然行为核验及单次离线SFT/ranking不冒称新自蒸馏或复现STaR迭代推理。
- Privileged, but Biased https://www.microsoft.com/en-us/research/publication/privileged-but-biased-how-pi-conditioned-teachers-break-self-distillation/ 及 Rethinking On-Policy Self-Distillation for Thinking Models https://arxiv.org/abs/2607.05184 ：特权teacher token拟合在复杂推理的负面结果；本方案只选择实际可证成功输出、正常x训练，避免直接全token KL，但不保证迁移，仍必须测提示事实泄漏及独立真实行为。
- PR68 LITERATURE_CHECK_ZH.md与PR67 §9保留Memory Trust Gap、MEME、PACMI、TEPA、StateGraph、MemAdapter（同名区分）、RAFT、KnowPO/Context-DPO、ConMem/MemLoc、ESCA、ES-Value、RLFF-ESC等差异。无需再做前置大综述，正式论文前检查最新直接重叠与可执行强基线。候选创新是行为约束的条件化实际失败学习与跨资源验证，而不是这些现成组件命名。
 
## 9. 执行与预算：两个近期交付，之后真实训练
W0（立即CPU）：A停止旧线，接收本修订，选48真实可核验任务、固定分区和行为要求、准备简短研究者页、C50可并行；B基于169bab51集成必要A代码及本修订、准备H0/H1/H2/H3固定无评价gold的实际请求和preflight40/no-memory、实际token/成本。A与B共同提供 **GUIDANCE_READY**：一个共同SHA、48材料/来源合同、固定请求、实际批准申请；研究者核验48的决定性行为与来源分配；可同时明确采用§5仅对未实例化、未暴露reserve的有限预分配，避免把全部3375条现成资产锁死而无实际fit可选。旧数据局部修正仅为实际会用的诊断，不新建全量修复。
W1（研究者具体GPU批准后）：B先G0三臂+预检，H3仅批准且有价值时；完整封存实际输出交A。研究者匿名审查144–192条（可按任务一起审）；A交 **GUIDANCE_RESULTS**：实际候选产率/失败归因/提示泄漏、正负例与最有价值来源、有限扩量及训练建议。此时才确定新fit实际范围；不能写另一份新架构。若存在强候选，直接按§5一次有限候选生产和实际fit编译，B给一份联合学习申请（含实际小批生成/评分、技术验证、G1/G2、固定dev）；预算或源不足用真实缺口决策。
W2：A实际共享fit及dev、B check-reader/reader-probe/技术smoke及获批真实训练，输出adapter/全部ledger并固定结果；A独立比较。W3最多一次科学修订或扩量，随后确定最终可部署方法、冻结正式统计与独立任务。W4正式评价/系统/人评，W5论文。近期不要直接启动500行两臂全训或7440全开发；先获得实际复杂指导结果。
预算：现有RTX A6000 48GB，B单卡串行、既有GPU锁、硬截止/存储/显存保护、实际模型文件及输入/配置/代码hash。A仅CPU及人工评审，不运行本地GPU。新实验A、候选扩量、评分、训练及正式测试分别有明确范围和硬上限；B可提出分段联合批准但不可将旧stage额度挪用，不编造秒数，依据实际native tokens、加载、prefill/decode、负例forward、已有长序列smoke、重试/保存/清理预留。之前363秒/臂是短训练估计、1484 tok/s旧smoke不直接外推；未测不承诺时长。原批准不自动延展到H3/新训练。未经具体批准不新下载、付费API、数据上传、正式开封；原始私有文件、gold、模型及审查回复不上传公共仓库。
最小成功条件：产生实际可信复杂监督；正常输入下相对G0/G1的真实配对收益且过用/漏用与自然帮助不明显退化；独立自然/长历史/状态或资源迁移；至少一套真实可运行NAA与成本证据；论文主张按结果。若G2无独立增量，G1/R1仍可作为实际系统候选但重新判断期刊贡献；若仅引导成功或只会模板/短问答，则不能宣称学习已解决；若学习失败，使用唯一有据修订或收窄机制论文，不无限扩项目。无任何方案保证正结果或录用。
本修订基于公开固定提交、PR68实际报告及上传样本/上次核验和公开文献。没有服务器完整私有数据、没有新模型结果、未核实逐条新48任务和新fit可得数量；所有目标与分支是预先研究设计。实际下一步以真实GUIDANCE_READY与具体研究者批准为准。 
