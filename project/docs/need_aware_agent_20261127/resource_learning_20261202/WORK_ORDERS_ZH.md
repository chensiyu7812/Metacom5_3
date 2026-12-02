# A / B 共同实施说明（NAA 可靠资源利用学习）

状态：研究者审阅稿。先阅读同目录 [MASTER_PLAN_ZH.md](MASTER_PLAN_ZH.md) 与 [EXPERIMENT_CONFIG.json](EXPERIMENT_CONFIG.json)。本文件是执行分工，不是第三套研究方案，不允许各线改写 RQ、主要对照或自行增加工作包。研究者明确采用后，开始本轮 CPU 数据与代码准备；GPU/训练/付费/正式测试必须有一次具体预算授权（遵守现行根 AGENTS.md 的通用研究完整性、安全及机器限制）。旧实验、旧权限、原始锁与数据不变。

## 0. 共同起点和工作树

本方案所在分支从 PR #54 A 分析固定提交 `7fb27c10d4b916a7b1bad89b9d25e1de344cf2e4` 建立，文档与历史结果一致，**不保证包含 B 最后所有运行修复**。B先核对实际本地与远端状态、PR#53 `5210b0a0...`、真实执行`d9da8c52...`和已有分支，只读检查 ancestry 和必要差异。给 A 一次性共同实施起点，使用非破坏性集成/最小 cherry-pick 复用有效模块；不恢复RC在线规划为主路径、不force/reset、不自动merge main。A/B从同一采用后的固定提交分支，各自独占负责路径；B最终集成与执行。研究者保留最终决定。**公共 GitHub 只传方案、代码、脱敏统计与可复现入口，原始个人历史/生成记录/隐藏标签/受限技能/模型不上传。**

建议本地数据与运行目录在研究数据盘现有 NAA 私有目录的独立 `resource_learning_20261202/` 子目录（实际路径由 B 验证，不写根盘或创建无权限目录）；不要复制整个历史数据盘。训练可见 fit labels 与运行测试隔离。新结果不可覆盖原工作包。

## 1. 职责边界（整个研究周期保持一致）

| 工作 | A：研究/数据/评价 | B：唯一方法/训练/运行 |
|---|---|---|
| W1 | 查MemCalib/ConMem正文和公开数据；真实训练/验证划分及曝光 census；L2双向组 census；500题及受控干扰材料；联系研究者安排独立人评 | 核对代码身份、模型、显存/磁盘；复用现有WP3候选、短答、runner；接收无gold材料并实测/核算预算；并行准备训练后端 |
| W2 | L1/L2/L3证据与标签、正负例审查、组隔离、拟合/选择数据；统计标签接纳而非生成数 | 训练G1、具备合格配对时G2；训练S1/S2；保存真实权重与实际更新、原生token和计量；无另行自造数据 |
| W3 | 固定Dselect，分析各方法及双向误用/漏用；计算功效/选择依据，提出一次有限修订或收口 | 2×2及强消融运行；统一代码身份；实测重排和G吞吐 |
| W4 | 只在正式批准后开封评价域；固定最终测试，统计主要两个差值及外评 | 按同manifest运行A/E/B/D优先，次要臂按配置；不得读gold、使用Direct作为部署输入 |
| W5 | RealPref/ESC原始评测、独立人评安排与锁定；Skill边界/误用核查 | 复用固定系统、ESC-Role/Rank接口，None/M/K/MK；真正测在线等待与成本；无新PM训练 |
| W6 | 完成论文结果与论证，准确表述未知、失败、贡献 | 复算/复现与图表、必要代码整理；不隐藏负结果 |

A 不维护另一个 Selector/Generator/R2A；B 不改变语义标签、评分器、拆分或从 gold 选择证据。A 可写纯数据和评价脚本及单测；B 可写训练/推理接口及单测。若两个模块需共同签名，先按主方案§4.3固定字段，一次共同提交兼容测试即可。CPU工作并行；B是唯一GPU执行者，A可同时做CPU评价，不两个agent同时监督一个GPU。需要外部付费教师/评委时不默认获得批准。

## 2. A 立即执行的第一批任务

不是再写一份总体方案。直接在 CPU 范围产出以下实际材料：

1. 从已固定 PersonaMem-v2 文本 revision、本地源清单和历史 manifest 复核来源：运行/复用 `project/src/metacom_pm/need_aware/data/personamem.py` 的 `load_rows/census/match_snippet` 等实现；统计 train/val persona、history及源族重叠、旧开发暴露、正式test可用独立性（不打开正式答案）。现有 `prepare_personamem.py` 旧样本选择器固定240题，不要简单重跑旧样本；薄扩展成新的 owner/group disjoint 划分。保存 source revision、数据行数、独立owner、hash 与排除原因。先从当前已下载合法 train/val 和既有资产核对；正式数据权限不因下载可用而改变。
2. L2真实 census：先读取全部合适的**训练侧** source spans，用 who/updated/prev_pref 等找候选，核查完整原文及相关角色。输出每类（主体/时效/当前边界）可双向推导、仅单向、无法定位、证据不足、歧义和敏感排除的数量，保留具体可核验例子（私有）。`updated` 在旧 revision 曾与 ask_to_forget 重合，禁止机械产生更新标签；不人为扩张成800个重复变体。小于500组按主方案§5.2唯一备用分支；仅拟合源族、不把开发错误改写成训练题。
3. 冻结 Ddiag 500（共同代表性，若需参考配对按主方案补至最多700）和 Dselect≥300的任务ID/源族。生成无gold的N/O/B1/E0、Direct/Cn诊断材料，三个受控背景类型的匹配材料另列合法构造资格和失配；参考诊断C在运行包中仅作为诊断输入，不能出现在部署arm里。保留长度、位置、原文hash和背景来源，先按资格确定，不看模型结果。提前写评分与严格解析规则，复用现有短答协议。
4. 完成 L1/L2/L3 的第一批真实例，按主方案§5.3训练目标字段；不要求先等所有独立评审才能进行结构性可核验正例准备。训练目标按实际送达内容审计，teacher非必需，普通ESConv train 对话可用作L3但非专家金标。提供真实统计与固定80例抽查表；不得直接把旧234条/2对、旧493弱目标或旧开发样本当作本次合格数据。独立评审邀请由研究者本人确认，未获得授权不代发邮件或招募。
5. 核查 MemCalib/ConMem 全文与官方实现，最多两工作日；给出与本候选真正重叠与可比较点/许可/可复现限制，报告缺失。RealPref 官方 repo/data/evaluator 可用性/成本、ESC本地已可用资产的只读盘点同步完成。不新增第二个外部benchmark竞赛，不把数据卡摘要称全文。
6. 交付 `data_census.json`、`splits.json`、`l2_census.json`、`runtime_dev.jsonl`、`eval_dev_private.jsonl`（隔离）、`training_fit.jsonl`（fit-only）、`training_tune_private.jsonl`（评估侧）、`data_manifest.json`、一页 `related_work_delta.md`。命名可映射现有格式，必须说明映射；公开仅聚合、hash及受许可的去标识短例。共同配置只填写真实取得的值，不做虚构通过率。

第一批即使L2规模不足也把实际L1、L2数量交付，不因此停止所有SFT准备。A同时准备主统计脚本、真实簇功效和盲评界面，不建立复杂新Judge训练。

## 3. B 立即执行的第一批任务

1. 核对当前两线HEAD、实际运行身份/工作树，选择共用执行树；验证仓库关键模块已存在，不重复实现：`agent/evidence.py` 的 QwenReranker/pack_windows，`agent/arms_wp3.py`，`data/short_protocol.py`，`runtime/lora.py` 与 `runtime/training.py` 的 train_reply/reply_loss，`naa_train.py`、`naa_wp3.py`、`runner.py`、`ledger.py`、`TrainGuard`、已有owner/cutoff隔离。不要改旧冻结 WP3 runner/scorer 的默认行为。
2. 在CPU实现最薄的新实验入口（以下文件名是建议，先复用现有模块；**未实现**）：

```text
project/src/metacom_pm/need_aware/data/resource_learning.py   # A: 数据契约/离线构造
project/src/metacom_pm/need_aware/evaluation/resource_learning.py # A: 统计与评价
project/src/metacom_pm/need_aware/agent/resource_learning.py  # B: 候选/打包/arms
project/src/metacom_pm/need_aware/runtime/selector_training.py # B: S1/S2
project/scripts/need_aware/resource_learning_prepare.py       # A: census / materialize
project/scripts/need_aware/resource_learning_run.py           # B: manifest / run
project/scripts/need_aware/resource_learning_score.py         # A: score / aggregate
project/tests/test_naa_resource_learning_*.py
```

共同接口：`prepare(source_root, splits, seed)`→冻结私有材料；`provide(runtime_task, legal_store, candidates, selector_id, budget)`→source-bundle；`render(runtime_task,bundle,protocol)`→native messages；`train_reader(fit_only,method,cfg)`→adapter/receipt；`train_selector(fit_pairs,method,cfg)`→adapter/receipt；`run(manifest)`→trace；`score(sealed_predictions, private_eval_contract)`→结果。具体CLI沿用实际 `--help`/代码，**不能假装以上命令已存在**；提交时给准确可运行命令及示例。
3. CPU自测：owner/cutoff正确、原文和引用保持、无gold及无选项进retrieval；NoMem/OptionsOnly定义；C和Cn参考原文完全一致；匹配背景长度/位置；同候选同packing；G0/G1/G2推理相同模板、native input IDs；训练数据的禁止跨组/重复、实际目标/EOT/no truncation；G1/G2匹配positive序列/步数与negative forward；S1/S2匹配数据，loss/gradient有限；adapter reload/merge; runtime 无授权 fail closed；技术失败/预算未执行可完整导出；score可复算，不以测试通过数宣称方法有效。复用必要旧回归，不新增大规模重复单元测试。
4. 实际盘点：本地显存、GPU独占/其他进程、数据盘/根盘、现有模型权重与tokenizer/chat template hash、精度/依赖；不要下载巨大Teacher作为必要条件，不迁移整个框架。无GPU批准时只做CPU/meta-device/已有日志预算，随后由研究者在一份联合配置中批准预定的代表性50条实测及必要技术烟测/阶段预算；无批准不自行启动。重排候选128 CPU慢，优先获准GPU batching或离线预计算缓存，必须区分线上实测。使用历史W3实测参考但如实估算长序列训练及多轮ESC成本。
5. 准备真实运行manifest，从 A 的导出构造输入并核对固定配置；实际运行只读输出，不能读取 `eval_*_private` 或访问test gold。运行物理尝试、原生token、时间和终止原因、模型文件/adapter SHA、GPU秒数；如果某臂失败，按预算和预定技术重试规则处理，不补跑不利语义结果。训练由现有 guard 保护，预定20步技术验证与实际训练匹配；权重不能覆盖旧adapter。

第一批 B 输出：唯一代码/执行 SHA、实际接线和命令、CPU回归结果、预算与设备实际状态、`run_manifest.json`。不要写一整套新的理论方案或以“已做测试”替代真实训练。所有科学标签来自 A；不要用 PLUMBING 训练。

## 4. 交接与最少批准流程

一个配置、一个 manifest、一次共同签收、一次相应阶段批准、一个结果表。共同配置从 `EXPERIMENT_CONFIG.json` 复制为带版本的实际执行JSON；补入数据集与split hash、模型及native模板、实际arms、训练配置、预算、统计方案、已批准的执行范围和日期，原稿不改。A核对数据、关键对照和身份，B核对可执行、资源与隔离；无重复审核项目，不另立几层门禁。若模型/实验定义改变，保留新版本；普通不改变科学输入的技术修复记录ledger/commit。

GPU阶段可以按独立批准范围连续执行，不每个请求等待人为签字。固定旧工程的安全guard、日志与独占锁；B获准启动后检查runner运行和自动封存，再返回控制，不持续占用交互AI等待；原每小时状态检查规则保持。真实失败/结束及时交付。A在 sealed 完成后复算。
  
首个共同决策点：第一周真实 L2 census、文献差异和Ddiag 结果；第二周普通 G1 真实训练与Dselect结果。若数据不足、干扰不复现、G1近上界或保护项退步，按主方案§12一次决定，不自动创建下一个架构。正式test之前确定最终部署方案、对照、样本分母、两个主要比较、统计规则、真实硬预算。旧授权一律不继承，正式集不自动解封。

## 5. 给两个 Codex 的直接启动提示词

### A（研究与数据）

> 以本目录 MASTER_PLAN_ZH.md、EXPERIMENT_CONFIG.json 和 WORK_ORDERS_ZH.md 为唯一待采用的新研究实施稿。研究者采用后，先完成 §2 实际CPU数据和评价工作：用现有PersonaMem-v2训练/验证原件及历史manifest统计真实owner/历史/曝光重叠和L2双向可用组；核查MemCalib/ConMem及RealPref正式来源，固定500新开发题、Dselect及匹配干扰，准备来源充分的L1/L2/L3材料。输出实际可复算计数、fit-only和无gold开发运行材料；不为凑800组伪造标签，不再重新设计架构或自建万能评分。和B仅一次核对共同身份/配置；GPU、付费、训练、正式集不由本提示自动授权。现在优先开始真实数据盘点/构造而不是写新方案。

### B（方法与运行）

> 以同目录 MASTER_PLAN_ZH.md、EXPERIMENT_CONFIG.json 和 WORK_ORDERS_ZH.md 为唯一待采用的新研究实施稿。研究者采用后，先完成 §3 CPU实施：核对A分析树和真实B代码身份；复用现有NAA WP3证据供给、短答、Qwen重排器、原生tokenizer/LoRA/train_reply、runner和guard。只做一个新研究入口，支持固定诊断和S0/S1/S2×G0/G1/G2对照。并行准备实际显存/吞吐与预算估算，待A真实材料后形成一份共同执行配置。不得擅自扩大Skill、重开在线R2A/Writer/RL、读取gold、训练PLUMBING、改旧结果或占GPU；获得明确批准后真实执行，输出模型权重、全部请求/失败及实际成本。不要先写另一套研究方案。

## 6. 最终收口要求

T1诊断、T2主要方法、T3开放及ESC、T4轻量系统的真实证据与可复算统计（见主方案§10）是交付目标。尚未完成的臂/人工/数据写明NOT_RUN/UNRESOLVED，不填虚构数据。第一篇期刊必须有方法或足够明确的分析贡献，而非仅凭合格工程。若主学习机制在充分样本及一次有限修订后不成立，停止该假设；不再把下一版Writer/PM变成新前置条件。完整博士系统愿景继续保留，但不允许它无限扩大这一篇的必要实验。
