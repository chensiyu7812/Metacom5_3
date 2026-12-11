# Codex B 执行指令：系统、Assessment、训练与真实运行

把本文件和主方案一起交给负责B的Codex。持续推进到可验证的工作包完成；不要只报告能做。已有授权范围内自动完成CPU开发、准备、运行和封存；新的模型执行需要真实有限预算绑定，不伪造批准、不挪旧额度。

## 0. 当前起点与职责

读取 `Journal_Execution_Masterplan_ZH.html` 和本包工程/训练审查。固定核对起点：B `e1dbbe7496168237e6535c2b6bd8997b95e79074`（PR110）；A `aaa8687b10ea86f41826f147cdfb38d92b9eb132`（PR119）；共同设计PR87 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`。

实际开工先核对远端、本地worktree、未提交文件和新增receipt，接续新进展，不reset回旧点。B写 `project/src/metacom_pm/need_aware/adaptive_v1/` 与 `project/scripts/need_aware/adaptive_v1/b/`；A写adaptive_v1_data与评价。新 `work/journal-b-*`，独立integration工作树整合；不修改运行中的旧checkout、不合main。

当前R1三G训练与2688逻辑槽输出已经完成。A的2456唯一评分与120归因槽已经全锁。你的第一个交付是按原承诺释放，而不是再运行模型。R2-Core未训练；新方案不能当新GPU授权记录。

## 1. 第一个工作包：释放旧结果、修断点、验收监督

### B0.1 旧结果的原协议释放

核验原队列、响应、锁链、父seal与A签名回执。GEVAL两阶段：

```bash
git status --porcelain --untracked-files=all
git rev-parse HEAD
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/b/eval_exec.py --help
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/b/eval_exec.py \
  unmix --plan "$NAC_SHARED/b/batch8_eval_exec" \
  --held "$NAC_SHARED/b/batch8_eval_exec_HELD" --out "$NAC_OUTPUT/geval_unmixed"
```

变量从真实handoff/manifest解析后设置，输出为新目录。unmix后A核验复用并锁8个原人口，你再释放原map/salt/release。ATTR分别释放原ATTR96与GE2/E24并保留joint commitment。不得重新生成包/盐/映射来冒充原承诺。

公开文档提到的私有 `gpu/release_map.py` 未出现在当前可见Git追踪树；核验你本机原脚本/哈希和接口，或把相同协议封装为可移植入口，不能猜参数。不要读取A_only金标或在锁前自行选择结果。A负责分人口效果统计，你复核运行身份与成本。

### B0.2 立即处理已复现的续段回归

本包有真实复现：原 `prepare_run.materialize` 新运行默认state v2，`--prev`续段默认v1；默认synthetic replay报不同请求错误。不能关掉hash检查。补丁从冻结MANIFEST/STAGE继承完整NACConfig，拒绝显式冲突、混合前段和缺provenance。

先在未改的B基准副本复核补丁：

```bash
PYTHONDONTWRITEBYTECODE=1 python /PATH_TO_PACKAGE/implementation/verify_staged_resume.py \
  --repo /PATH_TO_UNMODIFIED_B_E1DBBE74 \
  --patch /PATH_TO_PACKAGE/implementation/staged_resume_config.patch \
  --out /NEW_OUTPUT/resume_verification
```

`--repo`必须是原基准checkout；脚本临时复制/应用，原树不改。随后在你自己的新实现分支检查/应用两个独立补丁：

```bash
git apply --check /PATH_TO_PACKAGE/implementation/assessment_contract_guards.patch
git apply /PATH_TO_PACKAGE/implementation/assessment_contract_guards.patch
git apply --check /PATH_TO_PACKAGE/implementation/staged_resume_config.patch
git apply /PATH_TO_PACKAGE/implementation/staged_resume_config.patch
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python /PATH_TO_PACKAGE/implementation/verify_contract_patch.py --repo .
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python /PATH_TO_PACKAGE/implementation/test_bridge.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/b/replay.py \
  --synthetic --backend mock --out /NEW_OUTPUT/nac_runtime_mock
```

当前提供的收据为13项strict patch、14项Bridge、5项续段诊断；后者0模型调用/0私有输入。它们是不同检查，不能算语义准确率。先前原/补丁版41可移植测试均40通过、同一mock计时失败，保留记录；不要把本次新增检查写成全部旧测试已绿。若新HEAD已修改相关文件，则人工移植等价修复，保留基准/增量，不强行套旧patch。

### B0.3 验收A最新修订

12条替换（7write+5FM）、5条去重新增Skill、3条group替换/mask、22个输入—chosen依赖。沿PR118/119父链处理，不按摘要盲目相加。M1ac844已在Core，不重复追加325条。保持source-group原train/val。

运行实际 `compile_data`、native tokenizer reader、pair输入依赖与group资格检查；删除错误父目标的所有派生用途，重新封存/分词/核算steps。旧3490/326和451/293步在修订后可能变化，不能照抄。只通过CPU schema不等于训练成功。

### B0.4 此包验收

- 既有合法释放文件交A且原承诺匹配；缺失具体列出，CPU修复继续。
- 续段配置复现、修复与新旧身份保护。
- 精确修订包的reader与依赖收据。
- R1结果分析所需的真实模型/调用/成本资料。
- 下一小批实验可运行manifest，尚未授权的模型调用标NOT_RUN。

## 2. 第二个工作包：把 Assessment 真正接到系统里

优先固定证据的post判断，再补pre获取；先证明读与判断的作用。复用已有HistoryResolver、MemoryWriter、EvidencePool、StateLog、技能provider和runner，避免重写完整memory框架。

| 文件/范围 | 必须实现的行为 |
|---|---|
| state.py / feedback.py | strict opt-in接线；不能仅应用patch却仍调用legacy默认；主体/事件/范围语义另有验证 |
| 新assessment薄接口 | pre/post/post_expansion/write观察绑定；模型状态有observation_sha与来源角色；recent映射为可引用合法units |
| agent.py | 真正消费Assessment；新的evidence后重算state/applicability/plan；原L0/L1/L2保留方法身份 |
| render.py / skills.py | 有依据goal/need/constraint/unknown进入提示与技能查询；消费trace可追溯，NONE合法 |
| applicability.py | 当前任务下constrain/contextualize/offer/background/defer/none/unknown，与旧状态validity枚举分开 |
| slowstate.py | 真实写后调度、缓存身份、NOW重绑、空/失败/撤回失效，reload可重建 |
| contracts / run | 每个版本独立schema/预算，失败与回退/重试全部入账；norm/gold/future禁入 |

正确性边界：Host验证身份、权限、时间、hash、引用和预算；模型/独立审查验证引文是否支持主体/条件/需要。Bridge原型未解决语义蕴含，不得宣传为可信心理判断。

当前需要既可多种也可unknown；明确用户任务优先于无依据的心理推断。ordinary任务无需固定情绪支持。局部例外不永久删除旧偏好；临时没时间不等于永久拒绝；建议不等于用户接受/完成。不同事件无法确认关联就unresolved。

合成工程测试只验证字段实际进入consumer、snapshot变化、权限和故障路径，不断言大模型一定判断正确。真实语义结果由E1和A独立标注决定。

## 3. 第三个工作包：最小真实实验，先定位收益

收到A合法dev输入和规范摘要后，按已有批次授权情况执行；没有新授权则先完成所有准备，给出一次具体上限和比较请求。当前真实prepare入口本来就是准备，没有 `--dry-run`：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/b/prepare_run.py \
  --a-requests "$A_REQUESTS" --a-runtime "$A_RUNTIME" --a-identity "$A_IDENTITY" \
  --generator "$FROZEN_GENERATOR" --state-version v2 --out "$NEW_STAGE"
```

先读本机help，保留原native参数；新Assessment功能是待实现配置，不能用改名称伪装已支持。需要模型embedding的准备步骤也按真实模型执行计账；纯mock验收显式BM25，不把CPU神经推断叫无模型。

同证据E1最小四臂：强直接D0、预测Assessment D1、独立审核状态D2（oracle诊断）、相近总计算预算的直接自检D3。用同G/同evidence/同回答上限，现有ATTR能回答的不重跑。公开原始输入差异、物理调用和token，不通过减少基线提示质量制造提升。

D1语义与帮助均无优势时先看A的原因；最多有限两轮定向修复，不扩大到数千标签逃避零信号。若D2也无帮助，排查消费者、任务和G；若所有臂都对则样例没有收益空间；若所有臂都错则不是router能解决。

A2配置最多两次pre+final；A3最多三次pre+final，前提路由合入/宿主执行且无额外checker/retry。实际开启任何额外模型调用必须进入总预算；原L2不能偷偷改cap冒充旧路径。

## 4. 第四个工作包：正确训练与消融

先用A释放后的R1质量/风险/退化选择起点，保留G0、G-SFT、G-task、G-adapt原adapter和结果。不要先宣布G-adapt最好。

两条有条件路线：

1. 状态是主要可修复错误：先训练Assessment适配器，G暂固定，验证状态变化能否带来回复收益。
2. 状态与回复执行都需要改善：用现有多任务框架做相同目标Core/nosem。若负迁移再考虑分适配器/分阶段，不先重写训练器。

复用旧LoRA/template/reader，完整身份从原manifest读取，不用短模型名替代revision。所有对照同起点：从G0重训或从同一R1checkpoint继续都可以，但不能混比。历史r8/alpha16/lr1e-4/accum16/2epochs只是可复用基线，新包先核实显存与token计划。

Core/nosem：当前nosem移除request/write和notes-conditioned，是包级消融。G-adapt Core必须对G-adapt nosem，或只宣称组合效果。纯状态标签消融要保留notes回复不变。旧计划451/293步不等算力；现实配方与等预算敏感性分开报。

pair/group：chosen必须独立合格；unknown/多答案不强造序；cross-view候选只在同一实际输入下重评后准入；同chosen NLL只计一次。keep不要求字面一样，form2两端不同chosen的logprob不强制相等。当前margin ranking不是DPO，不改名宣传。若主张group有效，需同数据G-task→G-adapt-nogroup→G-adapt，必要再拆change/keep。

训练mask必须token对齐，错误值先从teacher-forced文本删除/纠正，不能只屏蔽loss。unlabeled不监督；确实资料不足则监督unknown。记录每桶和source-group的例数、tokens、实际梯度/更新、重复与长目标贡献；现有1/n_family再token归一并不严格家族均权。

先用少数嵌套family规模看学习曲线；最终候选做预定多seed，不将seed×样例数当独立N。选择看独立dev的语义、H_help、material/severe、普通任务保持、无必要追问、成本，loss仅训练诊断。

## 5. 第五个工作包：机制、完整路径与时间

2×2固定A0/A1×G0/G1：A0定义为相同原始证据强直接生成；A1的状态checkpoint/prompt/输出冻结，两种G消费相同状态。共享LoRA造成状态模型也变时另列联合整栈，不能叫纯G因素。

需要学习PM前，先固定G和合法候选路径，算best fixed与后验oracle余量。无余量就用简单路径；有余量再比较规则/BC/预测状态router。旧15维词频特征不能辨别关键语义时可用合法Assessment输入，不能用A gold。换G/状态/skill后旧路径效应要验证能否转移。

Skill真实送达、适用和落实分别记录；DG空库不解释为Skill。关闭失败的Skill Gate，只有匹配的独立修复证据才重选。成本包括未采用候选、失败、重试和离线状态写入。

接续m1q 30族/60checkpoint真实回放；按最终G和annotator重新绑定计划，记录59写+120final结构是否变化。每次write/reload/append/撤回可追溯，空缓存不能压制合法重试。固定源下一轮不能用作当前生成的因果反馈。

RL为可选分支：奖励独立校准且动作存在可识别收益才开；有限GET/STOP不是用户心理长期MDP。完成论文不要求PPO一定运行。

## 6. 最终执行、授权与交付

在A确认未见自然来源/人力和正式协议后，冻结完整stack与最强基线，执行一次预定正式比较。保留失败/截断、fallback、unknown固定分母。对照使用可比硬件、服务负载和完整client延迟；L2先前前置13–16s不是数字人实时性已达标，不能提前承诺语音体验。

现有 `adaptive_v1.run.stage_approval` 支持真实研究者有限总包内自动派生后续阶段批准，并检查累计GPU预算。复用它，不为每段重复询问；无真实decision不能自授，HEAD/manifest/model/fit/config变更遵守原绑定规则。先把预算、模型、inputs、最大调用、重试策略及分支条件做到可审阅，再提出一次必要批准。已有明确覆盖则直接继续。

B唯一占用A6000运行队列，A并行处理CPU。不要频繁轮询长任务，按现有runner/watch规则封存与交付。没有实际模型调用就不能写已验证效果；模型训练结束不等于新主张成立。

每包输出：commit/patch、模型与data身份、实际命令、所有attempt/耗时/token、结果/失败、A接收回执、未决项、下一行动。公开交付只含可公开代码/config/汇总，不含私有原文/映射/凭据/weights；按既有授权整批同步独立分支/draft PR并读回，不自动main merge。

最终论文复现包须能从原seal跑出表图；A写评价/统计，你写方法/工程/运行事实，互审而不篡改对方结果。无可靠正效应时执行主方案预定回退和主张收缩，不为了“成功”改评分或打开新测试反复挑。

## 追加执行约束（2026-12-10 v1.1）
先读同目录 `README.md` 与 `EVALUATION_PROTOCOL_ZH.md`。这份增量协议对外部基准、指标与裁判资格、S1 数据可行性和确认性测试具有优先效力；其他原合同不变。此目录为研究方案，不授权模型/GPU调用。源码补丁与私有工件仍由原交付及实际运行身份管理，不把文档同步当作实施或验收。
