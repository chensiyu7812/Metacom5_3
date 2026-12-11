# NAC-Data 工作包 v0.1：公开数据供给、训练资格与释放

日期：2026-12-10。接续 Journal Execution Masterplan / Evaluation Protocol v1.1（PR120），不是另起研究主线。本期不要求新招募纵向用户；真实长期体验/疗效不作本期结论。本文是可执行的增量数据工作包，数量为规划，不是已取得数据或训练授权。

## 1. 目的与依赖

构建按 source-family 管理的统一研究资产 NAC-Data（暂名），既服务 Assessment 的 request / write / applicability / feedback，也服务 Behavior、Generator 和 change/keep。原始数据、结构化候选、审核金标、可用训练视图分开。复用 A/B 既有 manifest、compiler、reader、gold sidecar、授权和 seal，不建平行训练框架，不覆盖已有冻结资产。S0/S1 CPU、R1/ATTR 解盲、E1 接线和真实开发实验可并行；R2 及新的监督训练只有合格 fit release 与原生 reader 验收、E1 支持相关训练假设、真实运行授权均满足时启动。RL 非前置。不能为了等完整最终测试而停止所有开发工作。

## 2. 首批原始来源（按实际 revision 和 SHA 核验）

|优先|来源/入口|原始单元/主要监督|限制|
|---|---|---|---|
|P0|https://huggingface.co/datasets/SCAI-JHU/ThoughtTrace  ; ThoughtTrace.jsonl；公开文件树指向 0420f3d8499e477098aac7771fe9c066f2340fb3，下载后核对全量版本|2,155 conversation/1,058 participant，id 如 user1_task1_conversation1；messages.type/content/id/timestamp/reasons/reactions|CC BY 4.0 数据卡；原模型回复条款另核对；私下 thought 和 post-hoc task_expectation/summary 永留标注侧；任务采集不是数月纵向生活日志。发现其他版本时不混计，需登记差异|
|P0|https://huggingface.co/datasets/HannahRoseKirk/prism-alignment ; 18ab5cfb37456f4ec8cbc00212ce54cf7b1239f6；conversations.jsonl，必要 metadata.jsonl / survey.jsonl|8,011 conversation trees/68,371 rated utterances；user_id、conversation_id、turn、role、score、if_chosen、within_turn_id；open_feedback 是会话级|人类文本 CC BY 4.0，模型文本 CC BY-NC 4.0 且受原模型条款约束。先 unguided 日常适用子域，保留全部排除理由。重建真实选中分支，候选未选回复不当作用户见过的上下文；评分差不自动等于可执行质量|
|P0|https://parl.ai/projects/msc/ ; ParlAI 原生 MSC train 及 root session 映射|日常跨会话、人类角色对话；约237k训练样例不是独立家族|原生分区与 persona/root 连通；角色设定不可当真实长期 AI 用户，摘要不是原文真值|
|P0|现有 627 teacher / 242 fit 家族、R2-Core、ESConv / ESCA / FADO|既有专项命题、情感支持、状态和实际反馈|先核验父行、实际可见证据及曝光；ESCA/FADO 等同 ESConv 根对话，严禁重复计家族；原生策略不等于用户需求|
|P1|https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2 ; benchmark/text/train.csv 及相应 chat_history，按原版本|偏好、适用性、他人、遗忘、长期结构化历史|全合成；官方 train/val/benchmark 需重新实查 persona 重叠（既有审计指出 ID78 与 train/val 共享等问题）；保护官方 test，不使用未来 QA/完整 profile 作在线输入|
|P1|https://huggingface.co/datasets/microsoft/WildFeedback |公开用户纠正、真实反馈对应的衍生偏好|LLM 生成的 chosen 与原始人类反馈分开；只录可复核反馈归属，不把所有 pairs 称真人比较|
|P1|ENPMR、ESCoT、MemCalib、MemAdapter 等原报告锁定的合法 fit 源|需求/历史用途、认知、过用与不足|构造与人类来源分别登记；官方 benchmark 保护；原始标签不自动视为本任务 gold|
|P1 辅助|https://huggingface.co/datasets/adugeen/personal-facts-msc ; 2,223 train/556 test|人工审核的主体、时态、时长、有效性、后续适用等事实维度|CC BY-SA 4.0；MSC 衍生，同族；必须溯源对话/保护 split，否则仅用于公开标注规则参考；不是独立多会话样本|
|评价候选|ESC-Eval / ES-MemEval / LongMemEval 原生协议；RealCompanion（申请后只按许可评价）|独立外部结果|不把外部测试转训练，不使用 RealCompanion 训练或生成衍生训练数据；申请不成功不阻塞本期|

取源时以实际合法文件、版本、sha256、行/用户数和来源谱系为准。公开 card 的总量不是 NAC 合格量；原报告版本与当前 card 有不一致时保留旧审计，重算新版本。不得把私有原文、用户 thought、敏感个人资料、标注/未揭盲映射提交公开 GitHub。不要收集不必要的人口统计字段，不尝试重新识别参与者。许可不清楚的模型回复用于训练前单独确认；合法用户侧证据可独立审查；无合格来源记 blocked。无需本期重新招募纵向用户。

## 3. 第一次实际数据交付（A0 supply census）

A 在本地/研究服务器获取 P0 原始文件；固定版本与 SHA；不把本工作包当下载成功的记录。优先 ThoughtTrace/PRISM（下载命令示例：hf download SCAI-JHU/ThoughtTrace ThoughtTrace.jsonl --repo-type dataset --revision 0420f3d8499e477098aac7771fe9c066f2340fb3 --local-dir "$PRIVATE_RAW/thoughttrace"；hf download HannahRoseKirk/prism-alignment conversations.jsonl --repo-type dataset --revision 18ab5cfb37456f4ec8cbc00212ce54cf7b1239f6 --local-dir "$PRIVATE_RAW/prism"；先核对 CLI 与下载版本；下载失败记失败）。现有原始资产用原 manifest，不重下载覆盖。MSC 从作者 ParlAI 原始导出，保留每个根对话的会话关系及 persona 来源。

先运行完整的机械普查，再根据尚未曝光的家族做随机资格抽查。每个来源目标100个候选家族（先 P0 ThoughtTrace、PRISM；MSC 与 ESConv 各先50–100，按原有审计复用），不是100个新增合格训练样本。对已展示的公开预览例及此前旧审计记录登记 exposure，排除正式未见集。先合并跨来源 root/derived/近重复/同 owner 与旧 split，预留正式 test，pilot 只来自开发/fit 允许家族。不能先读 test 后调规则。人工不足时 A 可做证据型机器初筛与 AI 辅助；另抽真正独立人工审核（先20个跨任务家族，试标后定正式量）；AI 标注明确 silver，不能冒称双真人。每条候选按下节判断能产生何种监督、拒绝原因、可观察性；不能只做关键词命中计数。

交付 source_inventory.json、family_graph/split_manifest（私有）、supply_matrix.csv（汇总）、pilot_review.jsonl（私有）、qa_report.md。每来源给总根家族数、可访问数、许可允许数、已曝光/去重/保护数、各能力合格独立家族与标签数、原因、样本审核比例、在代表性抽样下的估计区间；无随机抽样不外推。仅候选普查不算资格验收。

## 4. 一个根记录，多种合法训练视图

最小字段由现有 contracts/compiler 适配而非重写：source/version/raw_hash/root_family/owner/cutoff/observation_sha，实际 runtime messages 和已送达证据 ID，task_view，目标字段及证据 span，epistemic_status（explicit/supported_hypothesis/unknown/unlabeled/N/A），annotation_origin，license/use restrictions，review/provenance，split/exposure。sidecar 与输入物理隔离。目标必须可由实际输入支持，不能只遮罩错误字段而保留错误 teacher-forced 文本。以下为数据转换语义，不是新增独立模型/强制 schema：

- request：用户当前 utterance + 合法前缀；目标/明确约束、证据支持的需求假设；ThoughtTrace reason 作为外部自述标注，不可观察内容标 unknown/不可观察，不强制猜中。不得输入未来 reaction、私下 reason、post-hoc expectation。
- write/revision：截至当前的新用户证据 + 上个已合法状态；add/refine/retain/supersede/retract/local_exception/unresolved；未提及保持，区分报告/事件时点及局部范围。MSC 原生跨 session、PersonaMem fit 及真实纠正可作候选；不同 task 不自动共享个人信息，实际同会话/跨会话可见性需定义。
- applicability：同一当前请求、合法候选及旧信息；用/不用、限制、背景、条件式/未知；保留无关、过期、他人和明确不必要的正反例。相关不等于适用。先原生任务，后必要受控变化。
- feedback：当前已发生且实际可见反馈 + 所指回复/行动；不满意原因、纠正、接受、尝试、结果、未定；ThoughtTrace 私下 reaction 只作对已观测行为的评价标签，除非用户实际公开反馈，不写入在线个人状态。PRISM 总体反馈不能硬分到最近一句；真实评分仅针对原候选。
- behavior/response：多种可接受行动和自然回复，不硬指定唯一策略；正例需独立满足目标、事实、约束、安全、可行性；配对须同一实际输入、明确相对优劣。PRISM 评分/选中可做偏好证据，错误/空回复等先核对。ThoughtTrace 重写若依赖隐含且不可知信息，不能当正常在线确定性 chosen；有条件地提问/给选择是合法方向。
- change/keep：优先真实同源纠正，其次基于自然前缀最小受控变化（时间/资源、事件/主体、明确互动需求、旧行动结果、无关事实/语义等价、冲突/未知）；两端独立评合法行为集合；旧行为仍合法不能标必改；禁止简单词触发、对比标签泄漏。受控不是新真人/新家族。

## 5. 数量与质量规划（不是训练最低样本量）

以 500–800 个去重后 fit 根家族作为第一批供给目标（优先真实 ThoughtTrace 约200–300、PRISM/WildFeedback 约100–200、MSC/PersonaMem 约100–150、ESConv 系列及现有已合法家族约100–150；重叠去除后看总量，必要按实际能力分布调整，不机械凑配额）。在既有 fit 允许范围合格样本计入一次。初始任务监督预算：语义/状态800–1500、需求/反馈500–1000、适用性400–800、自然回复/支持500–1000、明确 change/keep 150–250组。任务可来自同一源根，行、任务、有效 token 与根分别计数。所有视图不需要同时具备全字段。后续是否扩大至1000+ fit 根、更多有效监督取决于学习曲线及实际缺口，不许把派生重复当数据增长。

实际合格率决定下载/审核预算。各源独立随机 pilot 估计 p，按剩余未曝光合法家族的保守比例估计供给并报告区间（定向难例另记，不外推；不能把候选率当训练通过率）。优先保证关键任务都有可用真实信号、正确反例、unknown、多可接受、普通能力保护；给每类正/负/不适用数量与不均衡情况。拒绝：无证据或主体/时间错、隐含真值不可见、候选只靠标签词区分、chosen 不合格、前缀偷看未来、污染/许可不合格。若关键类型稀缺，补对应公开原生任务和受控反例，限制适用范围；不造假平衡，不为了达到数量牺牲质量。

正式 dev 60–100 独立家族 + 独立 judge qualification（以既有协议为准）；正式自然测试 300–500 家族、受控80–120家族仅为原主方案初始规划，先保留候选身份，按实际效应、功效、人评可用性和家族供应在开最终结果前冻结。不同来源按用户、根对话、persona 或故事等可取得的最保守单位分隔；原生真人、真人角色、生成合成、受控分别报告。正式自然任务不是源人口发生率。无真人长期采集不意味着没有真人离线评审。

## 6. 三个明确释放点

R0 inventory：来源文件+hash+family census+供给矩阵真实存在；只有 P0 的 raw 访问检查与结构普查不称完成。R1 pilot：抽样审核可复核、明确缺口、数据角色和现有 compiler 小批验收；同时让 B 用已有合法 dev 运行 E1，不依赖全量 fit。R2 fit release：实际可用任务标签和 family 数、训练/val/测试隔离、所有祖先 provenance、人工/AI 资格、正例/pair/edge 审计、reader/token/mask/预算 receipts 均存在；A 签收，B 验证实际训练输入/哈希，与 E1 真实收益依据及批准绑定，才能训练。先小规模清洁 SFT 对同起点强提示/现有数据（必要等 token/step 和共同回复曝光对照），再评增加新数据的增量；用25/50/100%嵌套 family 规模及预定多 seed 判断学习曲线。质量不提高先分析监督和消费，不扩大训练。完整论文数据释放另需 test protocol 与外评结果，不要求 R2 训练前完成所有最终评价。

## 7. 当前核验状态

本次已读取 ThoughtTrace/PRISM 原生数据卡和公开预览、MSC 作者项目、PersonaMem-v2 资料；发现 Personal Facts (MSC) 候选。已尝试 ThoughtTrace 原始下载，但当前执行容器无法访问 HF 文件（网络/DNS），未获得全量原始数据、没有实际 fit 资格率、没有新训练样本 release。不得将卡片统计冒充本研究数据构建结果。A 的下一项实际交付为 P0 的真实下载/census 与逐源 pilot，而不是重复写调查报告。B 不等待全量新数据，继续 S0/S1 及现有合法 E1 准备。新增模型执行仍遵守现有有限授权。