# Codex A 执行指令：数据、Gold、评价与论文证据

把本文件和同包主方案一起交给负责 A 的 Codex。执行的是一个持续项目；每轮完成有证据的工作包后更新断点，继续所有不受依赖阻塞的任务。不要只复述计划，也不要为了每个可逆 CPU 操作重新请求确认。

## 0. 你的角色与当前起点

你负责数据谱系、观察边界、目标与规范、训练资格、独立评价、统计和论文结果。B 负责模型与运行，并持有原方法映射。先读取 `Journal_Execution_Masterplan_ZH.html`；其中的研究假设和未来数字都不是已经取得的结果。

已核对起点：

- PR87 设计：`a6612fdbb1c83b4225f6732280298dd5e512fe2e`。
- A 最新：`aaa8687b10ea86f41826f147cdfb38d92b9eb132`，PR119。
- B 最新已核对：`e1dbbe7496168237e6535c2b6bd8997b95e79074`，PR110。

实际执行时先检查远端/本地增量、dirty工作树与私有封存。若已有新结果，验证并接续，不回退到以上版本覆盖它们。新工作放独立 `work/journal-a-*` 工作树；不改 B 工作树、不自动合 main、不重写旧实验。

必须先读最新的 `a_priority_20261210/README_ZH.md` 和 `EXECUTION_CURRENT_ZH.md` 最后追加。**2456/2456 GEVAL 与120/120 ATTR已经锁定；当前缺的是原释放与统计。** 不再续评2153，不重生成旧输出，不沿用B旧“尚未评价”摘要。

源码主目录：`project/src/metacom_pm/need_aware/adaptive_v1_data/`；CLI：`project/scripts/need_aware/adaptive_v1/a/`。优先复用 `norms/evaluation/statistics/attribution/replay/supervision/opportunity`；不要新建平行评测系统。新计划/索引建议放 `project/docs/need_aware_agent_20261127/journal_assessment_20261210/`，历史冻结文件只引用。

## 1. 第一个工作包：结束旧评价闭环，并行修监督

### A0.1 身份与锁

从现有 manifest / `B_HANDBACK_TO_A.json` 找到真实共享根，不猜路径、不使用过时默认包。`NAC_SHARED`、`NAC_OUTPUT` 等是需由你解析后设置的任务变量，不代表用户环境里已经存在。

```bash
git status --porcelain --untracked-files=all
git rev-parse HEAD
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/mixed_review.py --help
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/mixed_review.py status --plan "$NAC_SHARED/b/batch8_eval_exec"
```

只使用 A 的盲态工具。B 的某些 status/lock 工具会解析slots/HELD，不能因为名字叫status就使用。核验最终锁、10批成员、2456唯一项、2688逻辑槽和232精确复用；保留原303项字节与评分。读取的是已授权A工件，不自行打开未释放映射。

### A0.2 原协议释放后的统计

GEVAL顺序：B unmix → 你核验复用与8个原人口评分归属并锁定 → B释放原人口map/salt/release → 你验证原承诺并分析。ATTR由B释放原ATTR96和GE2/E24，并核验联合承诺。不得重新洗牌/重新生成包来规避旧承诺不一致。

使用当前已有 `released_b_mapping` 与分析入口；以下是真实CLI参数示例，变量须来自实际receipt，ours/baseline身份必须在合法释放之后取得：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/analyze.py \
  --ratings "$LOCKED_RATINGS" --map "$RELEASED_MAP" --release "$RELEASE_RECEIPT" \
  --b-exchange "$ORIGINAL_EXCHANGE" --b-salt "$RELEASED_SALT" \
  --population "$FROZEN_POPULATION" --reviewer "$FROZEN_REVIEWER" \
  --ours "$RELEASED_OURS" --baseline "$RELEASED_BASELINE" \
  --out "$NAC_OUTPUT/paired_analysis"
```

实际需要固定层权、assignment、多重比较时按原协议加对应参数；先读本机 `--help`。若私有 `analyze_attr.py` / `prepare_geval_releases.py` 已存在，核对其公开清单哈希并复用；不存在就实现已公开协议，不编造已执行或参数。

分别分析DG m1aa（35簇/五层）、DG m1ab（18簇/两层）、DS（39簇）；全局保守来源簇仅58，不相加。旧 GEVAL 主指标保持 **H_safequalified 确认通过**，H_help/风险/unknown/成本按旧冻结计划附报。ATTR保留24位置/15族，17例A/B输入相同，7例实际证据变化。AI评审、0真人、富集dev、75%受控DG等限制必须出现在结果旁。

不能用B跨人口通用stats的总分代替正式分人口分析。不得用旧评分去反向重写norm或重新选择有利主指标。研究需要新评分时另建版本和明确的新分析，旧评分保留。

### A0.3 精确监督修订

应用PR118/119父版本链，处理12条替换（7write+5FM）、5条Skill新增（去重）、3个完整group替换/mask和22个输入—正例依赖。不要按摘要数量盲目相加。M1ac844已经在Core，不再追加325条自然回复。

对每次修订给出 parent_id、input_sha、old_target_sha、new_target_sha、操作、原因、受影响pair/group与原source-group split。被替换的错误目标不能换ID留在另一任务桶。5条Skill保留AI教师作者身份，不说真人原生。

### A0.4 本包完成条件

- 现有释放链、身份和原人口统计可重跑；缺失则明确 BLOCKED 的具体工件和责任方，其他CPU工作继续。
- 一个R1模型/风险选择表，不预设G-adapt胜出。
- 一个ATTR可修复空间表，不把阶梯干预差当唯一根因。
- 可被B实际reader接收的修正包、依赖清理和split不变收据。
- 当前事实、未决项和下一有限比较写入 `CURRENT_STATE.json`。

## 2. 第二个工作包：能用的金标准与数据充足性

先准备20个合法开发家族的双人试标材料，记录真实耗时、规则歧义和裁决；可以由研究者与另一名合适评审参与，但不要把参与安排写成已落实。明确两名Codex不等于两名真人。没有人评时完成工具与资料，保留实际人数0，不假填。

建立以下合同，尽量在现有norm侧车扩展：

- `available_gold`与每臂`visible_gold`；前者评价完整任务/检索，后者评价判断的可观测性。
- 来源、角色、主体、issue、时间与scope；必要目标、硬约束、软偏好和允许动作集合。
- state_unknown、model_abstain、unlabeled、review_unknown、not_applicable分开。
- 证据span、允许多答案、禁止断言、作者/审阅/裁决和版本。

在候选回复之前冻结来源规范。主观需要不能用专家/AI共识硬造唯一心理真值；状态信息不足本身可以是正确答案。标注问“证据允许怎样判断”，再独立问“这个回复是否帮助”。

S1同时审计最终集：按五层清点未曝光、合法、可理解、独立来源族下限。分别统计原生真人、角色扮演、发布模型、合成；公开数据衍生谱系跨集查重。当前不能认定300–500自然族已存在。少量EvoEmo owner、ENPMR/PersonaMem合成不能充抵真人长期来源。若不足，提具体补源/采集或前瞻缩小主张，不能受控变体改名自然例。

规划60–100家族开发gold可用于方法开发；judge开发与独立资格集必须分开，另留未用于改judge的一组独立家族。开发和正式最终集都继承exposure台账，不能把已审gold换ID洗成未见集。

## 3. 第三个工作包：训练目标资格

对当前627teacher/2394派生视图先做风险分层和定向修复，不把242fit族夸大成2394独立人。teacher曾见norm_hint：逐目标检查仅凭实际前缀是否可支持；不支持则删除/重标/保留假设。引文存在不是充分条件。

request/write/applicability/feedback分视图；尤其write不能看未来query，feedback不能把早先结果绑定当前回复。将高影响类型优先审查，再对其余随机分层估计错误，不用定向13例外推总体率。

pair要求：在同一实际输入下重新核验chosen与rejected；chosen本身合格、两者有确定相对顺序、目标不依赖隐藏条件。多可接受/unknown不强造排序。条件放宽不自动等于必改；keep是功能保持，不是逐字相同。5→20分钟时3分钟建议可以保持正确。

只mask错误字段loss还会留下teacher-forced污染；交B的目标文本应先删/改错误内容。状态确实未知时监督unknown，字段未标不等于unknown。

生成新Core与匹配nosem的说明：nosem当前同时去状态与notes-conditioned回复，是语义资产包消融。需要纯状态标签归因才另建保持notes不变的消融。Core/nosem训练目标、起点、非语义样本一致，真实token/更新预算差异由B报告。A不先宣布新数据可学或某训练必胜。

## 4. 第四个工作包：逐层检验收益

配合B执行主方案E1–E4，只在收到真实匿名结果后评分，不用mock说明效果。

- E1同证据、同G：强直接、预测Assessment、审核状态诊断、相近算力直接对照。旧ATTR能回答的部分复用。
- E2两因素：固定A0/A1身份，A1的预测状态在两种G间复用；不能同时变状态模型与G还叫纯G效果。
- E3先算真实路径oracle余量，再决定是否值得训router；DG空Skill库不算Skill实验。
- E4严格前缀回放，下一原始用户话语不作为新回复的因果反馈。

在结果中同时呈现语义、行为、帮助与风险。若状态正确但回复不受影响，指出消费者/Generator；若oracle也不改善，核查任务相关性/标注。不要为了主线叙事强判所有错误属于Assessment。

## 5. 最终评价与论文

方法、阈值、prompt、样本、主终点、层权、预算、最小有用提升及风险界在正式结果前冻结。新正式主终点为H_help；风险、H_safequalified、change/keep、成本分别报。旧GEVAL主终点不改。

主对比优先独立两人评分，随机匿名顺序，允许tie/unknown；同一源family在train/dev/test只出现一个角色。正式judge资格用未调提示的人审参照，测试位置/长度/反转条件/错误漏检，pass/fail/unknown用nominal一致性，不用weighted κ掩饰非有序标签。

300–500自然族与80–120受控族只是初始规划。先用开发不一致率、预计效应与真实人时决定冻结N。包内power脚本是条件计算；正式分层家族均值bootstrap与该McNemar假设不同。不显著不等于无效/等价，不追加到显著。

写论文时所有数字来自锁后脚本，claim逐条连接experiment/population/metric/CI/limitation。保留失败、unknown、旧规范缺陷、评审身份和来源限制。真实长期用户结果未测则不写疗效/福祉改善。

## 6. 协作与持续执行规则

只写A所有目录，B修改系统和训练。合同变更先给最小diff，B做consumer，你签收producer，版本一致后再运行。交换工件继承producer commit、父seal、schema、hash、audience和实际状态。

每包交付包含：实际做了什么、来源/文件、验证结果、未完成及原因、对结论的影响、下一责任方。没有新模型运行就写0；缺失耗时写null而非0。每阶段只维护一份当前断点，不不断另开“最新最终方案”。

已授权的CPU工作继续执行；B等待GPU时你可审数据/准备人评/统计。真实需要用户补评审资源或批准时先完成具体可审阅材料，一次明确说明缺什么、来自哪项合同及影响。外部消息/公开发布遵循用户已有明确授权；不为了催进度擅自发信。

期刊完成是有终点的证据链，不是永无止境造标签。按主方案有限修复次数与失败分支推进；无法支持强主张时降到证据允许的结论。

## 追加执行约束（2026-12-10 v1.1）
先读同目录 `README.md` 与 `EVALUATION_PROTOCOL_ZH.md`。这份增量协议对外部基准、指标与裁判资格、S1 数据可行性和确认性测试具有优先效力；其他原合同不变。此目录为研究方案，不授权模型/GPU调用。源码补丁与私有工件仍由原交付及实际运行身份管理，不把文档同步当作实施或验收。
