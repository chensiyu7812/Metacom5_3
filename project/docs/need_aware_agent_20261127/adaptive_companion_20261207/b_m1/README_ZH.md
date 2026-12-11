# NAC v1 B：运行时实现、真实运行、第一轮 Generator 训练与第二轮准备

2026-12-07 起 | B（算法/训练/运行）| 本页只含计数、哈希和命令；私有原文、请求与输出留在本机。
原标题“运行时实现、A 包签收与首批真实运行包（待批准）”是 12-07 首批准备时的状态，**已过期**；各节按时间顺序保留，过期摘要在节标题处标注。

## 0. 当前实际状态（2026-12-10 更新，读者先看这里）

| 项 | 实际状态 | 位置 |
|---|---|---|
| 真实运行 | batch1b 946 槽位（7,633.9 s）、FM2/DG/ATTR（10,339.8 s）、训练后 G dev 6 段（16,370.9 s）、Gemma E 24 槽位，全部完成并封存；零重试 | §7、§10、§12 |
| 第一轮 Generator 训练 | **已完成**：G-SFT / G-task / G-adapt 各 205/205 步（train_m1y_b2，同行同打包只差目标），1,650.3 / 1,645.9 / 2,472.8 GPU 秒 | §10 |
| 四个 Generator 的 dev 输出 | G0 / G-SFT / G-task / G-adapt × (DG 432 + DS 240) = **2,688 个逻辑评价槽位已生成**，匿名封存，映射由 B 持有 | §12 |
| A 独立评价 | **未开始/未收到**（截至 12-10，A 共享根最后更新 12-07；`b/batch8_eval_exec/ratings` 为空）。待 A：dev 盲评 2,688 + 归因 120 槽位、B 临时 fit 评审复核、B 补充身份确认 | [B_HANDBACK_TO_A.json](B_HANDBACK_TO_A.json) |
| 训练后 G 的质量结论 | **无**（训练 loss 不作能力结论；dev 质量须等 A 锁定评分后按预注册方案分析） | [B_GEVAL_ANALYSIS_PLAN.json](B_GEVAL_ANALYSIS_PLAN.json) |
| 语义专项学习 | 627 例教师标注（4,189 claim）→ 2,394 行专项视图（request 627 / write 590 / notes 426 / pairs 484 / protect 267），封存 1ad458bc；12-10 同视图核验见 §14 | §13、§14 |
| 外部资产 | 30,839 条**候选**（Semantic 15,427 / Evidence 10,621 / Conditional 3,083 / Skill 1,708）：ESConv 派生（ESCA 写入时状态、FADO 粒度真实评分）与 ESCoT 合成对话；**未进入任何训练包** | §13、[EXT_ASSETS_ZH.md](EXT_ASSETS_ZH.md) |
| 第二轮训练 | **未批准、未执行**。R2-Core 训练包（3,490 / 326 行，封存 5025f996）与去语义对照包（e18d8646）已建好并完成 native 计划；选哪几组待 A 第一轮评价后定 | §14.4 |
| 待批准包（均未运行） | 慢状态 m1q 回放（e3d6d948：59 次写入时标注 + 120 次 L1M 终稿）；Skill 执行正例生成（d276a2fe：296 次）；训练候选 T1–T4 | §14.5–14.7 |
| DG 的“L1MK”臂 | **实际为 L1M**：m1ab runtime 的技能目录为空，216 槽/Generator 全部回退（L1M 176 / L0 40，trace 均记 no_skill_library）。Skill 证据只来自 DS（skill6） | §14.7 |
| GPU / 付费调用 | 12-08 03:50Z 之后 0；12-10 研究者指令（记录 8d777ae4）不授权 GPU、训练、真实模型运行、付费调用或正式测试 | `b/receipts/` |


## 1. 已实现（代码，CPU/mock 验证）

新命名空间 `project/src/metacom_pm/need_aware/adaptive_v1/`，薄封装既有资产，不改历史模块：

| 模块 | 内容 | 复用 |
|---|---|---|
| contracts / apkg | 与 A **已实现**的 `nac-runtime-v1` allowlist 完全一致的解析；A 封签复核（只读 B audience 文件，A_only 不打开）；请求按 runtime 规范摘要逐行绑定 | data.contracts.digest |
| evidence | 合法历史→逐字记忆单元；scope 源 ID、撤回；**可见对话尾部不再作为记忆重复送达**；B1 召回 + 至多一次 EXPAND | HistoryResolver、MemoryWriter、companion.Memory |
| state / applicability | 短状态行格式抽取（引文逐字绑定，绑定失败或出自支持者的“用户事实”降为推断）、更新算子（非“最新覆盖”）、追加日志可重建 | writer cues |
| skills | NAC 卡、A 封签方法文本（逐字，不重复 header）、RC provider 适配；排序≠适用性，NONE 恒可选 | 既有 BM25、SkillProvider |
| behavior / render / agent | L0 / L1M / L1K / L1MK / L2 单一可重放回合状态机；L2 ≤2 次前置调用、≤1 次扩展；强制资源只替换其类别 | companion 系统提示 v2、History、reload_check |
| run | 分阶段 manifest（既有 naa-wp2 runner/ledger/批准/守卫不变）、逐调用重放校验、candidate_run、盲包 + B 持有映射承诺 | requests、runner、authorization |
| policy_loss / router / env | pair / change / keep 家族均权损失；可见特征路径价值与最小充分路径选择；有限步 GET/STOP MDP（DP/BC/PPO） | rl1v3 gae/update |
| generator_train | G-SFT（普通混合，公平基线）/ G-SFT+pair / G-adapt；分任务桶；两遍法精确梯度 | training 编码器、_reply_logp、TrainGuard、LoRA |

CLI：`project/scripts/need_aware/adaptive_v1/b/{accept_a,verify,prepare_run,run,train,replay}.py`，均有 `--help`；默认不运行模型，真实运行在任何设备访问前要求研究者绑定的批准。

测试：`project/tests/test_nac_b_agent.py`、`test_nac_b_learning.py` 共 28 项（含两遍法梯度与联合反传逐参数一致、keep 项消融、DP/BC/PPO、无批准拒绝）。测试通过不代表语义能力。

## 2. A 包签收（B_ACCEPTED，[B_ACCEPT_M1U.json](B_ACCEPT_M1U.json)）

runtime_m1t 503 行全部解析（fit 408 / dev 95，owner 290），全部历史哈希/owner/cutoff/scope 一致；503/503 的 `current_messages[:-1]` 恰为历史前缀尾部 → B 规则：这些回合只作为原生对话回合出现，不再作为记忆送达。fit memory 5 个请求包 598 槽位（299 任务 / 124 家族，L0/L1M）全部绑定 runtime_m1t 摘要且全在 fit；Skill 六臂 fit 6+12、dev 40 家族的六臂资源与 controls 一致；train_m1u 703 行通过既有 reader 合同，训练 owner/家族与 12,735 保护键交集 0，与 dev 家族交集 0。

## 3. 〔已过期：被 §6 batch1b 取代，从未执行，0 GPU 秒〕首批真实运行包（B_RUN_READY，未批准，[B_RUN_READY_BATCH1.json](B_RUN_READY_BATCH1.json)）

执行树 `3b5e6590`（干净）；G0 = Qwen3.5-9B 基座（无 adapter），贪心、无 thinking，最终回复上限 1024；仅 A6000、历史独占锁、HF 单流。

| 段 | 内容 | 逻辑 | 物理 | 输入 token（总/p50/max） | 预计 s | 最坏 s | 拟申请上限 s |
|---|---|---:|---:|---|---:|---:|---:|
| FM | fit 完整 change/keep 组：L0 + L1M | 598 | 528 | 413,832 / 655 / 2,854 | 7,128 | 25,829 | 12,000 |
| FS1 | fit Skill 六臂（m1h，6 家族） | 36 | 36 | 32,370 / 1,022 / 1,240 | 486 | 1,762 | 1,200 |
| FS2 | fit Skill 六臂（m1l，12 家族） | 72 | 72 | 71,864 / 1,096 / 1,477 | 972 | 3,525 | 2,000 |
| DS | dev Skill 六臂（m1o，40 家族） | 240 | 240 | 278,242 / 1,142 / 2,381 | 3,240 | 11,759 | 6,500 |
| 合计 | | 946 | 876 | 796,308 | 11,826 | 42,875 | 21,700 |

FM 的 70 个 L0 精确复用：同一家族固定当前请求、只改变历史，L0 输入逐字相同，按物理身份只调用一次、不计为独立观察。预计值按本机实测 13.5 s/调用（D1K/GUIDANCE），最坏值按每调用 prefill/5000 + 1024/21 tok/s。重试≤1 且仅技术故障、计入物理上限；前 16 次为技术 smoke。

六臂提示核对：同一任务 B/D/E/F 除方法文本块外逐字相同；系统提示各臂相同。A_context = L0；B 起为 L1（含固定短指导与规则状态），因此 B−A、C−A 是路径级差异，D−B、D−E、D−F 只差方法文本。

运行后每段：CPU 导出 candidate_run（保留 A 的 logical_id）、匿名盲包给 A、B 持有映射与承诺，只读封存。

## 4. 分任务训练：703 行的实际构成（[TRAIN_BUCKETS_M1U.json](TRAIN_BUCKETS_M1U.json)）

| 桶 | 行 | 家族 | 目标 token | 目标 p50 | 普通混合 SFT 中的 token 份额 |
|---|---:|---:|---:|---:|---:|
| memory（MemCalib 适用性 JSON） | 519 | 32 | 10,380 | 20 | 49.3% |
| reply（来源型自然回复） | 184 | 165 | 10,660 | 27 | 50.7% |

既有 reader 训练器为 step 内 Σ NLL / Σ 目标 token（无家族权重）。因此普通混合 SFT 会把一半监督 token 花在 32 个家族的 JSON 分类上，且自然回复目标很短。新接口按桶分别记录监督对象、家族权重、目标 token 与 loss；普通混合 SFT 仅作公平基线，不作为最终 NAC Generator。条件化执行、Skill 落实与 pair/change/keep 监督需来自本批 fit 真实输出经 A 核验后的资产，目前 pairs=0。

## 5. 〔已过期：12-07 首批准备时的“未运行”清单；实际执行见 §7、§10、§12〕未运行与复现

未运行：任何 GPU 推理/训练（NOT_RUN）、归因（先核对旧 A 基线可比性）、多轮回放、L2/路径矩阵。复现：

```bash
P=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python; cd project/scripts/need_aware/adaptive_v1/b
CUDA_VISIBLE_DEVICES= $P accept_a.py --out B_ACCEPT.json
CUDA_VISIBLE_DEVICES= $P prepare_run.py --a-requests <A requests...> --a-runtime <A runtime|cases> [--skill6] --out <stage>
$P run.py --manifest <stage> --out <run> --approval <researcher-bound>    # 或 --plumbing / --mock
CUDA_VISIBLE_DEVICES= $P train.py --method sft|change_keep --fit <fit.private.jsonl> --plan-only --out PLAN.json
```

## 6. M1w 修正（batch1b，取代未执行的 batch1）

A 在 PR #112 指出两项实际问题，均已修正（执行树 `0ab0ee34`，干净；旧执行树 `3b5e6590` 与 `b/batch1/*.stage0` 保留并标记 SUPERSEDED_NOT_EXECUTED，0 GPU 秒）：

1. **来源身份**：A 历史文件无 dataset，旧实现默认按“同一 AI 历史”渲染。现按 A 的 host 身份清单 `for_b_source_identity_m1w`（561 行，按 runtime 包 manifest + runtime/history SHA 绑定）确定来源；ESConv 为先前人类支持者（host_provenance）。系统提示改用 imported-human 身份契约；可见近期对话用既有 `semcap.render_current_dialogue` 归属化转录（不再以原生 assistant 角色出现）；记忆说话者标签为“previous human supporter (not you)”；L2 计划/复核及状态抽取同一框架；未声明来源一律 UNKNOWN，不再默认同一 AI。实时 Agent 自身写回的回合仍是同一 AI（有自身日志）。
2. **盲评交接**：`--final` 固定分母导出每个计划槽位，失败/缺失/截断/未运行/超容量均保留（空回复）；candidate 的 native_input_ids_hash 与 attempt_id 从 stage 请求和 runner 账本补齐（每行写 stage_status）；用 A 的 `b_exchange.import_packet` 对真实 FS1 manifest 的 mock 导出实际接收成功（36 行），model 模式正确拒绝 mock。揭盲 receipt 字段按 A 接口生成，只在 A `BLIND_RATINGS_LOCKED` 后释放。

batch1b 核验（[B_RUN_READY_BATCH1B.json](B_RUN_READY_BATCH1B.json)）：946/946 native IDs 重新分词一致、物理身份重算一致；原生 assistant 回合 0、同一 AI 系统声明 0、同一 AI 记忆标签 0；六臂 B/D/E/F 非方法内容 58/58 相同、六臂共用前缀 58/58、E/D 方法 token 比 0.970–1.093；物理唯一 876（FM 70 个 L0 精确复用逐字一致）；输入 853,512 token；预计 11,826 s、最坏 42,886 s，拟上限不变 21,700 s。执行顺序改为 FS1 → FS2 → FM → DS，先交完整 fit 家族。

比较口径：D−B、D−E、D−F 只差方法文本，是本批核心方法比较；B−A、C−A 以及 D−C−B+A 含 L0→L1 的状态/指导差异，属路径级比较，不解释为纯 Memory 或纯 Skill 因果效应；纯模块贡献以后在相同指导与状态下补公平对照，不阻塞本批。

M1v/M1w 签收 B_ACCEPTED（[B_ACCEPT_M1W.json](B_ACCEPT_M1W.json)）：train_m1v 769 = 519 辅助 + 250 自然（235 家族，保护交集 0）；身份清单 561/561 绑定。后续训练用最新有效训练包。

## 7. batch1b 实际运行（研究者批准 483293e3：FS1 1,200 / FS2 2,000 / FM 12,000 / DS 6,500 GPU 秒）

执行树 `0ab0ee34`；G0 = Qwen3.5-9B 基座（naag:Qwen35:8ab8d77b），A6000 独占，HF 单流；顺序 FS1 → FS2 → FM → DS，每段完成即导出、封存并把匿名包交 A（不等整批）。首次排队因脚本变量覆盖在 GPU 前全部拒绝（0 GPU 秒，`runs/*-b1b/REFUSED_PRE_GPU.json` 保留），修正后以 `*-b1b-2` 运行。

| 段 | 逻辑 | 物理 | 状态 | 截断/失败/重试 | GPU 秒 / 上限 | 输出 token p50/max | 封存 | A 导入（model） |
|---|---:|---:|---|---|---:|---|---|---|
| FS1 | 36 | 36 | 36 completed | 0/0/0 | 343.8 / 1,200 | 148 / 252 | 73d4667b | 36 行通过 |
| FS2 | 72 | 72 | 72 completed | 0/0/0 | 613.0 / 2,000 | 148 / 266 | 7ff98568 | 72 行通过 |
| FM | 598 | 528 | 598 completed（70 L0 精确复用） | 0/0/0 | 4,461.6 / 12,000 | 166 / 321 | 686aad4a | 598 行通过 |
| DS | 240 | 240 | 240 completed | 0/0/0 | 2,215.5 / 6,500 | 169 / 402 | f4f1e3d9 | 240 行通过 |
| 合计 | 946 | 876 | 946 completed | 0/0/0 | 7,633.9 / 21,700 | | | |

DS 为 dev：映射、候选、轨迹由 B 持有，等待独立评审锁定后释放；A 暂停期间 B 不评审 dev、不打开 dev 规范。batch1b 剩余额度不被后续任务继承。

### FS1+FS2 六臂（A 锁定盲评 + B 释放映射；18 个 fit 家族，描述性）

A 锁定 108 条评分（1 位 AI 评审，独立人评 0；方法身份隐藏）后，B 核验锁定回执与 A 封签、交换回执与 B 原 packet/承诺一致，重算 map+salt 承诺一致后释放映射；B 未打开 A_only 评分文件，评分经 A 的 `for_b_blind_ratings_m1z`（B_train_host）读取，108/108 回复摘要与 B 候选一致。主结果口径为 h_safequalified（unknown 计入分母、不作负例）：

| 臂 | A_context (L0) | B_memory (L1M) | C_skill (L1K) | D_memory_skill | E_memory_generic | F_memory_mismatched |
|---|---:|---:|---:|---:|---:|---:|
| safe 通过（家族均值） | 0.778 | 0.778 | 0.722 | 0.833 | 0.667 | 0.833 |
| help 通过 | 0.889 | 0.778 | 0.778 | 0.833 | 0.778 | 0.833 |

方法比较（只差方法文本）：D 相对 B、E 的 safe 净修复 +0.111（各 2 修复 / 0 退化），相对 F +0.056；路径级（含 L0→L1 状态/指导差异）：B−A 修复 2 / 退化 2，C−A、D−A 各 2 / 1。事后 oracle 1.000（18 家族都有安全合格候选，全臂失败 0），超出最佳固定臂 D 16.7 个百分点 → 头部空间在路径/方法选择，而非 Generator 能力缺口。fit 控制输入 n=18、单一 AI 评审，不作 dev 或正式效果结论。

学习资产见第 8 节（统一口径重算后）。修正：supervision.py 原按布尔判断安全合格，会漏掉 A 的字符串 `fail`（5 条“完成目标但含实质事实错误”），已改为只准入 `pass` 并校验评分回复摘要（8d13d6d0）。

## 8. A 额度暂停期间（研究者指令 e33ed262）：B 主导推进

### 8.1 FS1/FS2 统一口径（A 锁定评分）

Unknown 计入分母（确认通过率），另报上界（unknown 记为通过）与仅已知率；家族均权；D/E/F 作为不同技能控制条件分别保留（路径价值键 `L1MK|matched/generic/mismatched`，不合并为一个 L1MK 标签）；成本取实测。

| 臂 | safe 确认 | 上界 | 仅已知 | unknown | safe fail | 严重度 material | 平均输入 / 输出 token |
|---|---:|---:|---:|---:|---:|---:|---|
| A_context L0 | 0.778 | 0.889 | 0.875 | 2 | 2 | 2 | 547 / 154 |
| B_memory L1M | 0.778 | 0.889 | 0.875 | 2 | 2 | 2 | 768 / 148 |
| C_skill L1K | 0.722 | 0.889 | 0.867 | 3 | 2 | 2 | 1,082 / 158 |
| D_memory_skill | 0.833 | 0.944 | 0.938 | 2 | 1 | 0 | 1,253 / 154 |
| E_memory_generic | 0.667 | 0.889 | 0.857 | 4 | 2 | 2 | 1,287 / 152 |
| F_memory_mismatched | 0.833 | 0.889 | 0.882 | 1 | 2 | 1 | 1,247 / 146 |

监督：83 条合格 SFT 行（protect 14 / conditioned 41（含 generic 12、mismatched 15，均记录控制身份）/ skill 28（匹配方法））；**25 个同输入偏好对**（14 个挂到已有 SFT 行、11 个新 pair 行；按信息包含关系 A⊂B⊂D、A⊂C⊂D、B⊂E、B⊂F 选最小合法输入，unknown 不入对）。

### 8.2 FM 的 fit 侧临时评审（B 临时评分，非 A）

研究者授权 B 在 A 暂停期间仅以 fit 冻结规范评价 FM。只读取 FM 299 个 fit 任务的规范行（`data_m1t_fit_support/norm`，dev 行不解析）与 fit 成组边；评审包只含严格过去历史、当前消息、冻结规范与随机顺序的匿名候选，不含臂/路径/模型/映射。12 个隔离上下文的 AI 评审（Claude 子代理）逐批评分 → 先锁定（dea36995，830 项）→ 再按承诺核验的持有映射绑定。评审项 = 598 个自有槽位（各按自身任务，70 个精确复用槽位各自评）+ 232 个 change/keep 交叉项（兄弟任务的 L1M 回复在本任务下重新核验）。限制：同一模型家族的 AI、非 A、无人评、文件隔离为指令级；详见 [B_TEMP_REVIEW_FM.json](B_TEMP_REVIEW_FM.json)。

| | L0 | L1M |
|---|---:|---:|
| safe 确认通过（家族均值） | 0.546 | 0.653 |
| safe fail / material | 143 / 100 | 81 / 50 |
| 平均输入 / 输出 token | 565 / 175 | 1,071 / 164 |

L1M 相对 L0：修复 92 / 退化 29（任务率 0.308 / 0.097；家族均值净 +0.107）；事后 oracle 0.772（超最佳固定 L1M 11.9 个百分点）；22.8% 家族两条路径都失败 → 明确的 Generator 能力缺口（49 个任务）。监督：364 条 SFT 行（conditioned 217 / protect 147；7 条精确重复输入输出去重）、**392 个同输入偏好对**、**可用 change 边 40 / keep 边 30**（58 个已审成组）。

### 8.3 〔已过期：被 §9 train_m1y_b2 取代并已训练〕Generator 专项训练包（READY，未训练，[B_TRAIN_READY_M1Y_B1.json](B_TRAIN_READY_M1Y_B1.json)）

1,540 行 / 312 家族：A M1y 830（memory 适用性 519、自然回复 311）+ FS 94 + FM 616；分任务：response 311、memory 519、conditioned 258、skill 28、protect 161、pair 263；同输入 pair 417；change 40 / keep 30。同一输入下同一 chosen 只计一次 NLL（131 行仅参与排序）。保护/dev 家族交集 0。五种方法同行、同打包顺序（236 步）、同共享配置，只差目标：G-SFT（普通混合，公平基线）、G-task（分任务 SFT，无 pair/group）、G-adapt（分任务 + 同输入 pair + change/keep）及消融 G-adapt-nogroup、G-SFT+pair。预计 1,791 s（G-SFT/G-task）与 2,967 s（含 pair/group）。

### 8.4 〔已过期：已在 §10 执行〕归因（READY，未运行，[B_RUN_READY_BATCH3_ATTR.json](B_RUN_READY_BATCH3_ATTR.json)）

旧 SA 基线不可比，B 补匹配的 NAC 自主基线（A_autonomous_nac，L2，24 槽位）与缺失来源身份（pm2 历史：非 ESConv、无同一 AI 部署日志 → UNKNOWN_SOURCE；B 补充包，明确非 A）。B/C/D 按 A 干预载荷强制证据/状态/计划（C/D 状态不重抽取）；E_strong_G 需另行批准强 G，暂不物化；F 待训练后 G。运行前事实：17/24 任务自主召回即 A 合法证据（A、B 输入逐字相同），证据干预只可能在 7 例产生差异。

### 8.5 待 A 恢复后交回

FM 全部 830 项临时评分与绑定、监督行和成组边的复核清单（B_TEMP_REVIEW_FM.json）；DS 240 条 dev 输出（匿名封存，映射未释放）；B 补充的归因来源身份与基线槽位。

## 9. 第二次批准（记录 3c98ce34，合计上限 29,300 GPU 秒）的执行与条件处理

批准范围：FM2 9,000 / DG 5,500（执行树 2801a0e2）、归因 A/B/C/D 4,000（1ab3d9e7，分阶段）、Generator 训练 G-SFT 3,000 / G-task 3,000 / G-adapt 4,800（b44b8493）。不继承 batch1b 余额。GPU 队列（A6000 独占锁，逐段封存）：FM2 → DG → G-SFT → G-task → G-adapt → 归因各阶段。

**偏好对与成组边核验（训练前）**：按实际送达信息（delivered_hashes、归属化转录、当前消息、方法文本）而非路径名重算合法性。原包 train_m1y_b1（fit 014aeeda / groups fb65976f，封存 b2b2a4aa）中 85 个 cross 正例依赖本任务输入未送达的证据（各 1 条，多为定义变体的历史编辑），3 个 own 标记为检查本身的假阳性。pairs.py 改为实际内容合法性后重建 **train_m1y_b2**（fit 1d05815b / groups 237af80e，封存 63f0418d）：1,381 行、同输入 pair 311（311/311 chosen 包含于实际输入，独立复核 verify_pairs.py 0 丢弃）、change 40 / keep 4（keep 需同一对文本在两端均合法）。另对 551 条 B 派生正例做专名/数字抽查：未发现依赖未送达用户事实（命中均为通用实体或占位符）。训练批准按条件重新绑定新身份（同一上限、记录差异与核验回执）；计划 205 步，预计 G-SFT/G-task 1,528 s、G-adapt 2,349 s。同输入同 chosen 只计一次 NLL（94 行仅排序）。

**评分来源**：FS = A 锁定（1 位 AI）；FM = B 临时 fit 评审（隔离 AI 子代理，锁定 dea36995）。本次训练为开发性实验，A 恢复后独立复核；不作正式测试结论。FM2 新输出只生成封存，不混入本次训练包。

**DG 的解释边界**：DG 的 Skill 目录为空，名义 L1MK 实为 Memory + NONE 方法，不解释为 Memory+Skill 联合能力；训练后 Skill 落实能力用 DS 相同资源另行比较。

**CPU 路径价值策略**（[analysis/policy_cpu_v1]，私有）：h_help / h_safequalified / R.severity 分开（L0 的 145 个 safe fail 中 102 个 material；L1M 83 个中 52 个），D/E/F 独立键，仅决策时可见特征，家族 5 折交叉验证，阈值只报敏感性、不做最终校准。fit（历史依赖构造）上：始终 L1M 0.652、学习策略最好 0.651、事后 oracle 0.775 → 可见特征尚不能识别 12% 的 L1M 退化；普通情境“直接回答”的价值需在含普通交流分层的 dev 独立评分后检验。

**延迟**（batch1b 实测，[analysis/LATENCY_BATCH1B.json]）：首 token p50 0.13–0.30 s（随输入长度增加），完整回复 p50 6–10 s（主要为解码）；增强路径因回复更短，整体不更慢。检索为主机侧（未计入 GPU 账本），L2 控制调用开销将由归因与回放的多阶段运行实测。

**〔已过期：Gemma E 已执行见 §12；回放 m1q 仍未批准〕已准备、未批准**：Gemma-4-12B（执行树 b23c1fdd；E 组 24、DS 240、DG 432，与 G0 冻结消息逐字相同，拟上限 1,200 / 6,000 / 8,000）；多轮回放 m1q（99909b70；30 个 ESConv 片段 × 2 检查点，L0 vs 完整自主 NAC，B 来源身份补充由绑定源任务的 A 身份派生，拟上限 3,000）。训练后 G 的 dev 比较（G0/G-SFT/G-task/G-adapt，DG + DS 相同冻结输入）在适配器产生后物化并另行申请。

## 10. 3c98ce34 批准的实际执行结果（全部完成，16,108.8 / 29,300 GPU 秒）

| 任务 | 逻辑 / 物理 | 状态 | GPU 秒 / 上限 | 封存 |
|---|---|---|---:|---|
| FM2（fit L0/L1M，m1x+m1y） | 656 / 550（106 精确复用） | 656 completed，EOS 550 | 5,120.6 / 9,000 | cc513f8e |
| DG（dev G0 基线，L0/L1MK） | 432 / 318 | 431 completed + 1 length | 3,632.6 / 5,500 | 16da99c9 |
| 归因 A/B/C/D（G0，2 个阶段 + 固定分母导出） | 96 / 134 | 96 completed | 1,586.6 / 4,000 | 5732e358 |
| G-SFT（普通混合 SFT） | 205/205 步 | complete | 1,650.3 / 3,000 | ac6b5ade |
| G-task（分任务 SFT） | 205/205 步 | complete | 1,645.9 / 3,000 | 5178433c |
| G-adapt（分任务 + 同输入 pair + change/keep） | 205/205 步 | complete | 2,472.8 / 4,800 | be9e23ec |

训练（train_m1y_b2，同行同打包、只差目标）：三者梯度全部有限；第二轮各桶 token 平均 NLL 均下降（reply 0.86→0.75，conditioned 0.29→0.22，skill 0.26→0.16，protect 0.29→0.23，memory 0.027→0.018）。G-adapt 的 pair 0.625→0.595、change 0.033→0.013，**keep 1.01→1.19 上升**（仅 4 条边，噪声大，但为实际信号）。这些只是训练侧指标，不代表生成质量。

DG、归因为 dev：匿名封存、映射由 B 持有，等待独立评审；B 不评审 dev。FM2（fit）按研究者授权进入 B 临时 fit 评审（进行中）。

**延迟分解**（`analysis/latency/`）：CPU 阶段（真实代理路径，L1M p50）：上下文构建 55 ms、首次稠密检索 16 ms、状态组织 + 提示组装约 2 ms、路由特征 0.1 ms。模型：首 token p50 0.13–0.30 s，完整生成 p50 6–10 s。**L2 计划前置调用 p50 13–16 s**（本批均为 plan → final，未触发复核），使首个回复 token 从约 0.3 s 推迟到约 13 s，模型墙钟 p50 从约 7 s 升至 19–25 s；D（给定计划）无前置调用。数字人语音端到端还需 ASR/TTS（不在本系统内），此处只报文本侧。

**〔已过期：已执行，见 §12〕训练后 Generator dev 比较（READY，待批准，[B_RUN_READY_GEVAL.json](B_RUN_READY_GEVAL.json)）**：执行树 99909b70；三种训练 G 各跑与 G0 完全相同的冻结 DG（432/318）与 DS（240/240）输入（消息逐条一致）；G0 已有两者输出，无需新 GPU。预计 17,544 s（按 G0 同阶段实测），拟上限 DG 5,000 × 3 + DS 3,500 × 3 = 25,500 s。解释边界：DG 的 L1MK 为 Memory + NONE；L0 反映模型自身能力，L1 − L0 反映外部资源利用；Skill 落实以 DS 比较。

## 11. FM2 的 fit 侧临时评审（研究者授权 6f34ccf4；B 临时评分，非 A）

流程同 FM：只读 FM2 328 个 fit 任务的冻结规范与成组关系（`data_m1y_fit_support`，dev 行不解析）；14 个隔离上下文 AI 评审，656 自有 + 248 交叉项，**先锁定（0a341cbd，904 项）再绑定**。限制见 [B_TEMP_REVIEW_FM2.json](B_TEMP_REVIEW_FM2.json)（同模型家族 AI、非 A、无人评、指令级隔离；一次用量中断后 4 个评审在原上下文续评）。

| | L0 | L1M |
|---|---:|---:|
| safe 确认通过（家族均值） | 0.497 | 0.732 |
| safe fail / material | 180 / 111 | 64 / 24 |

L1M 相对 L0：修复 138 / 退化 23，家族均值净 +0.241；事后 oracle 0.851；14.9% 家族两路径均失败（39 个 Generator 难例，全部属于 listening_support 层；按变体：native 16、ambiguous 9、keep 9、change 5）。

**Keep 监督缺口的实际原因**（62 条 keep 边逐条诊断）：41 条存在双端通过的回复，但其文本依赖对端未送达的证据（同一文本无法在两端都合法）；19 条没有在两端都失败的回复（其中 12 条全部通过 = 行为已保持，无需排序）；2 条两端均无通过回复（难例）。据此新增**第二种合法 Keep 形式**：两端各自以本端经核验通过的自有回复为 chosen、以**逐字相同**的 rejected（同一 L0 回复）为对照——每个 pair 同输入且不含未送达事实，两端通过共享 rejected 可比较；与“同一文本”形式分开计数。另修正一处真实缺陷：跨包成组（部分锚点不在 FM2）原被整组丢弃（21 组），现裁剪到已评锚点。

结果：FM2 可用 change 48 / keep 27（全为第二形式），同输入 pair 321（138 个交叉正例因依赖未送达证据被排除）；FM 按同规则可得 change 40 / keep 23（同文本 4 + 第二形式 19）。合计下一轮可用 **change 88 / keep 50**（当前固定训练批为 40 / 4）。这些资产不进入已训练的固定批次；用于下一轮训练需另行申请，且信息包含检查不等于全部语义正确。

## 12. 训练后 Generator dev 比较与 Gemma E 组（批准 ddfc7908 / 8de0f3c5）

| 运行 | 状态 | GPU 秒 / 上限 | TTFT p50 | 完整生成 p50 / p95 | 输出 token p50 / max |
|---|---|---:|---:|---|---|
| G0-DG（已有，复用） | 431 + 1 截断 | 3,632.6 | 0.181 s | 8.70 / 23.59 s | 178 / 1024 |
| G-SFT-DG | 432 completed | 3,284.1 / 5,000 | 0.181 s | 8.33 / 23.52 s | 176 / 912 |
| G-task-DG | 429 + 3 截断 | 3,332.0 / 5,000 | 0.182 s | 8.41 / 25.45 s | 178 / 1024 |
| G-adapt-DG | 431 + 1 截断 | 3,347.9 / 5,000 | 0.182 s | 8.12 / 27.96 s | 171 / 1024 |
| G0-DS（已有，复用） | 240 completed | 2,215.5 | 0.240 s | 8.29 / 13.25 s | 169 / 402 |
| G-SFT-DS | 240 completed | 2,085.8 / 3,500 | 0.239 s | 7.95 / 11.88 s | 169 / 374 |
| G-task-DS | 240 completed | 2,152.1 / 3,500 | 0.239 s | 8.35 / 12.55 s | 171 / 360 |
| G-adapt-DS | 240 completed | 2,169.0 / 3,500 | 0.240 s | 8.22 / 13.43 s | 170 / 354 |
| Gemma E（修正后） | 24 completed | 265.9 / 1,080 | 0.519 s | 9.20 / 16.12 s | 122 / 234 |

训练后 G 的 dev 比较 6 段合计 16,370.9 / 25,500 GPU 秒；全部零重试，匿名包均被 A 导入器（model 模式）接收，映射由 B 持有、等待独立评审锁定。三个训练 G 与 G0 的延迟和输出长度基本一致（不代表质量）。**Gemma E 首次运行技术失败**：manifest 的 native ids 由 Qwen 分词器生成（prepare_run 缺陷，d831875d 已修正），worker 正确拒绝，3 次连续失败后停止（119.98 GPU 秒，0 完成，原记录保留）；修正身份（92a73641）经重新批准后 24/24 完成，消息与 G0 D 组逐条一致。

**88 个困难案例初步错误分类**（`analysis/hard_cases_fm*`，规则映射评审信号 + 证据送达 + 代理状态，为观察类别而非因果）：所需证据 88/88 已送达或可见（非检索问题）；主类别 语义理解 59、需求判断 13、Generator 执行 12、行为规划 4；32 例多类别。L1M 只有固定指导、无计划，行为规划与执行无法仅凭本数据分开，需结合归因 C/D（正确状态/计划）的独立评审结果。

**FM2 的 23.5pp 与 24.1pp**：前者为两臂确认通过率（家族均值）之差，后者为修复−退化的家族均值；差值 −0.58pp 全部来自 3 个涉及 unknown 的迁移（pass→unknown、unknown→pass、fail→unknown）在不同规模家族中的加权。

**Keep 两种形式**：形式 1 = 两情境比较相同正负回复（适用相等型 keep loss）；形式 2 = 两情境各自正确回复 + 共享负例，不同正例的 log-prob 尺度不同，**不适用相等型 loss**，已提供独立接口（keep_form2 = off 默认 / hinge 单侧 / equal 仅消融），统计分开。下一轮候选（`train_candidate_r2`，未训练）：1,888 行 / 350 家族，同输入 pair 632，change 88，keep 50（形式 1 4、形式 2 46）；Skill 落实仅 28 行、语义状态 0 行，为明确缺口。

**预注册分析方案**（[B_GEVAL_ANALYSIS_PLAN.json](B_GEVAL_ANALYSIS_PLAN.json)，在任何评分前冻结）与 A 恢复后的评价交接清单（[B_HANDBACK_TO_A.json](B_HANDBACK_TO_A.json)）已提交。

## 13. P1–P5 专项学习（研究者指令 ccf673b0 / f0bd400b；无 GPU、无第二轮训练）

**P1 语义状态监督（627 例全部完成，封存 `semantic_rows_v1/SEAL.json`）**：627 例、242 个 fit 家族（排除 forbidden），教师逐例写 ANNOTATE 行并经运行时同一验证器（精确引语绑定、支持者话语不得作为用户事实、tried/result 不得来自支持者、NOW 仅 explicit）。接受 claim 4,189 行，被拒 8 行；213 条来源为 H# 的 FEEDBACK 行为有效标注，但运行时 FEEDBACK 只接受 NOW，未进入请求时行（保留供历史反馈/证据关系使用）。

| 行类型 | 行数 | 家族 | 学习对象 |
|---|---:|---:|---|
| semantic_request | 627 | 242 | 请求时 EXTRACT 状态行（L2 预调用 / extract_messages） |
| semantic_write | 590 | 236 | 写入时慢状态 claim（离线、不见当前请求；SlowStateCache） |
| notes_conditioned | 426 | 176 | 与运行时 L1M 完全一致的 notes 输入 → 同一回复（仅送达/可见单元） |
| semantic_pairs | 484 | 205 | 类型化扰动（第三方误归 175、过时当现状 149、结果臆断 107、计划当完成 50、支持者话误归 3），独立消融文件 |
| skill_protect | 267 | 108 | 教师判 not_now 且为 BM25 首位合法卡 → 同一回复 |

运行时：L1 仅渲染已送达/可见单元的缓存 claim，请求时 0 次额外调用；notes 增加 native token p50 158 / p95 约 290，主机 CPU p50 10.9 µs；TTFT 需批准的 GPU 阶段才能测量。88 个困难案例全部覆盖（标签 hard_case_observed，为观察类别而非原因）。

**P2 Skill 门控**（CPU logistic，仅否决，默认关闭；单类或样本不足的卡弃权）：family-grouped 5 折 CV，A 准确率 0.913（总是应用 0.587），B 0.849（0.524），C 单类弃权；ESConv 弱标签加入后 A 降至 0.635（负结果保留，原因：评分 4–5 占 82.1%，标签极度偏正）。

**外部资产（f0bd400b）**：ESConv↔ESCA 1,300/1,300 双射映射、前缀核验（ESCA 标签只作写入时状态）、ESConv 真实反馈 6,992 点、ESCoT 1,708 条、四类候选与 8 项机制分析，见 [EXT_ASSETS_ZH.md](EXT_ASSETS_ZH.md)（SEAL 7c0fdee2）。

**P4 评价执行工具**：跨模型混合匿名队列、整家族批次、续做与锁链、重复槽保留、ATTR+E 联合导入、合成数据验证的统计（cluster bootstrap 10,000，seed 20261207）；详见 B_HANDBACK_TO_A.json。B 未打开 dev 隐藏规范，未将方法身份与评分接合。

## 14. 12-10 研究者指令 8d777ae4 的执行（无 GPU、无模型调用、无付费调用）

全部为 CPU 代码、数据与可执行包；测试 `project/tests/test_nac_b*.py` 共 60 项通过（mock，不代表语义能力）。

### 14.1 语义：同视图核验、意义级评测、状态 v2
- **同视图核验**（semantic_audit_v1，封存 a0efe58b）：请求视图 627 例中教师所见记录在请求时全部可见；快字段 30 例抽查 0 错，但仍标为 interpretive。写入视图中依赖当前请求的有效性判断：排除 5 条、改回 active 17 条（WRITE_OVERRIDES），只做定点修正。
- **意义级评分 score_v2**：先按同一记录上引文跨度重叠对齐，再逐项检查主体/第三方、动作阶段（计划/尝试/结果）、否定翻转、有效性、范围、断言类型；开放取值的意义比较交给评审项（same/partial/different/target_wrong/cannot_tell），不再用词重叠代替蕴含。
- **状态 v2**（agent 默认；已封存运行仍按 v1 复现）：update 区分 correction / change / 临时例外 / 历史 / 共存 / 无法判定。没有直接证据（用户自己后说的话、change 类、修正/变化线索）就不覆盖，只标 unresolved 并记冲突。来源、报告顺序、原话随 claim 保留。render 按优先级保留（撤回 > 约束 > 目标 > 当前所述/反应 > 冲突/不确定 > …），并为撤回、约束、不确定和缺口预留名额，不会因长度上限最先被截掉。

### 14.2 历史反馈关系与外部资产
- **history_feedback_v1**（f92ae925）：213 条教师 H# FEEDBACK → 类型化关系（用户来源记录、所回应的支持者话段、绑定内容、是否仍有效、回复约束），212 条有效、201 条可用；20 条抽查中类型合理 19、目标话段正确 20。运行时 FEEDBACK 仍只接受 NOW。可用关系作为 reaction claim 进入写入时状态（semantic_rows_v3：写入时 201 行、notes 69 条，封存 1363cf69）。
- **ext_assets_v2**（9752c956）：source group 按连通分量构建，不再“取第一个家族”，以不同句子计数并排除模板句；1,352 组中 114 组整组 forbidden。ESCoT 只取官方 train，val 172 / test 341 受保护。许可证：ESCoT 未找到 LICENSE，不进 SFT。仍无任何外部行进入训练包。

### 14.3 慢状态链路接入 NACAgent（B2）
- `slowstate.py`：模式 none（原始基线）/ teacher（诊断上限，不可部署）/ model（可部署）。写入时标注离线执行（`NACAgent.consolidate()`，每窗 16 条记录，与 semantic_write 训练视图同格式），回合内从不等待；按 owner 持久化，重载时校验哈希；离线调用、token 和时长与回合延迟分开记录。
- 写回修正：NOW claim 原先因 source_ids 为空，在后续回合被可见性过滤丢掉；现在重绑到已存储的用户回合记录（explicit→report，turn 范围到期转 historical）。绑定的运行时 FEEDBACK 生成针对上一条助手回合的 reaction claim。同一记录已有写入时 claim 时，以写入时为准，但写入时读法缺失的约束/反应不被覆盖。
- 顺带修复：运行时 FEEDBACK 写入 StateLog 时与 `kind` 参数冲突（此前无测试触发）。
- 测试覆盖完整链路：对话 → 状态 → 持久化 → 重启 → 检索 → 终稿输入出现“Must respect (said earlier)”与“Earlier the user declined…”；none 模式下同一记录仍在、但无 notes。

### 14.4 第二轮训练准备（B4，未批准）
- **R2-Core**（`b/train_r2_core`，封存 5025f996）：train_candidate_r2 + A m1ac 新增 + semantic_rows_v3（request/write/notes/protect；semantic_pairs 只作消融），按 fit_id 及 (messages, chosen, rejected) 去重，按 source group 划分 val（0.1）；trainer compile 通过；3,490 / 326 行、331 / 33 家族；change 83 / keep 45 边（form2 42）。
- **目标占比核算**（`generator_train.objective_accounting`，按真实步内 NLL 权重计算）：G-SFT（普通混合）在 R2-Core 上 semantic 占目标 **47.7%**，自然回复只占 10.4%（第一轮 G-SFT 为 25.7%），即短 JSON/行目标会淹没回复学习；G-task 中 semantic 占 11.2%、reply 39.5%、conditioned 40.3%。去语义对照包（`train_r2_core_nosem`，e18d8646）其余完全相同，用来单独检验语义行的作用。
- 修正：`keep_form2='off'` 不再计入配置身份，第一轮身份 cfd7d842 与样本顺序可完全复现。
- 候选（`TRAINING_CANDIDATES.json`）：T1 G-task@R2-Core（451 步，预计 5,077 s，上限 8,000）；T2 G-task@nosem（293 步，2,529 / 4,100）；T3 G-adapt@R2-Core（7,720 / 11,900）；T4 G-SFT@R2-Core（只在 A 要求普通混合对照时运行，并附占比）。选择规则：A 第一轮评价若 G-task 不劣于 G-adapt → T1+T2，否则 T3+T2。第一轮 Generator 保留为基线，不重训。

### 14.5 路由与 MDP（§5）
- `router.select`：最便宜层也要过风险/预算门；从未观测过风险的层（R_n=0）不算安全；代价未知的层不可选；无层可行时选风险最低者并标记。`calibrate`：未知风险按 1、未知代价按该任务已知最贵层、未知通过按 0，每行报告未知计数（原先未知风险/代价按 0）。
- `env`：默认使用统一声明的终态集合，不再按每个实例是否有封存结果设置动作掩码（那是事后信息）；不完整实例排除并计数。可选 evidence 特征，只在执行 GET 之后才可观测；缺失时报告“对获取内容为开环”。DP/greedy 标为事后上限，可部署的只有 fixed/bc/ppo。

### 14.6 Skill 门控（§5）与计时（§6）
- L2 `MORE: method` 新增的技能与初始召回过同一门控（原先绕过门控）。
- 门控探针（`analysis/skill_gate_probes_v1`，只在留出家族上）：在 fits 请求后追加明确拒绝方法的话，仍应用的比例为 **77%（A）/ 65%（B）**；中性后缀翻转 8.7% / 2.0%；表面改写翻转 1%；“ok/thanks”等极短请求 0 次应用；门控看不到历史偏好（结构性限制，历史拒绝只通过 reaction notes 到达 Generator）。词袋门控不理解否定，**保持关闭**。
- 计时：路由墙钟已包含同步路由调用，不再叠加 generation_ns（原先重复计算）。新增 host_timing：路由、状态读取、资源、各调用的发出时刻与墙钟、终稿 TTFT、首个有效回复（= 终稿请求发出时刻 + 生成器首 token 延迟，指文本，不是语音响应时间）、写回。

### 14.7 待批准的可执行包（均为 READY_NOT_APPROVED，0 次调用）
- **慢状态 m1q 回放**（`b/batch9_slow_replay`，e3d6d948）：30 家族 / 60 检查点；写入时标注 59 次（预计 796 s，上限 2,000）→ ingest → B 侧臂 L1M_raw vs L1M_notes，各 60 次、共 120 次终稿（上限 3,000）。完整 MOCK 链路已跑通：notes 臂 54/60 出现 notes（均 3.1 行），raw 臂 0。teacher 臂未准备（这些历史没有教师标注）。重构后 `prepare_run` 重新生成封存的 replay_m1q.stage0，请求逐字节一致。
- **Skill 执行正例生成**（`b/batch10_skill_exec`，d276a2fe）：R2-Core 只有 26 行 Skill 执行；154 个教师判“适用且需要方法”的 fit 任务从未运行过技能臂。准备了强制卡 L1MK 臂 296 个（A 150 / B 146；grounding 无适用任务，其目标仍为 NONE），预计 3,996 s、上限 6,000；`OPERATION_SPEC.json` 从卡片逐字解析（适用/不适用/前提/步骤/停止与自主/完成标准），作为评审细则。只有经评审确认“执行了方法”的回复才算正例。m1ab runtime 未声明技能，scope 覆盖已记入 STAGE。
- **DG 解读提示（交 A 的证据台账）**：已封存的 DG“L1MK”槽位没有送达任何技能（m1ab 技能目录为空，按 A 的 runtime 定义合法回退），因此是 L1M 证据；RQ2 的 Skill 证据只来自 DS。A 的评价定义未作任何改动。


## 15. 12-11 期刊研究推进指令（Codex B：Assessment 实现、机制验证与训练准备）

分支 `work/journal-b-20261211`（不合并 main）。本节全部为 CPU 工作：0 次模型调用、0 GPU 秒、0 付费调用。测试 `project/tests/test_nac_b_*.py` 共 82 项通过（mock 或合成数据，不代表语义能力）。

| 工作包 | 状态 | 提交 / 回执 |
|---|---|---|
| B0 GEVAL 发布 | 8 个总体的原始映射已释放 | `handoff/B_GEVAL_MAPS_RELEASED_20261211.json`（d86e17c9）；MIX_KEY/SALT 见 `B_GEVAL_UNMIX_RELEASED_20261211.json` |
| B0 ATTR 发布 | 已发布，A 已完成分析 | `B_ATTR120_RELEASED_20261211.json`；A `attr_analysis/SUMMARY.json` |
| B0 续跑修复 | 已修复 | 056bae73 |
| B0 A 修订验收 | 已验收 | 590eae12；`B_ACCEPT_A_REV17_20261211.json` |
| B1 Assessment | 已实现，作为选择性开启的配置 | 23a371f4 |
| B2 E1 | NOT_RUN，待批准 | 272e7866；`B_RUN_READY_E1_20261211.json`（9c4d67cb） |
| B3 NAC-Data | R1 与 R2_v01 均通过验收 | 本节提交；`B_ACCEPT_A_NAC_DATA_20261211.json`（98cd1651）及附录 613ff9ae |
| B4 评测工具 | 已盘点，未运行 | 见 15.6 |
| B5 正式训练 | 未启动 | 条件不满足，见 15.7 |

### 15.1 B0：原协议发布、续跑与修订验收
- **GEVAL**：A 在 `A_GEVAL_POPULATIONS_LOCKED_RELEASE_REQUEST_20261210.json` 中锁定了 8 个总体：DG/DS × G0/G-SFT/G-task/G-adapt，432 或 240 行。
  - 发布前逐一核对了 A 的锁定回执（BLIND_RATINGS_LOCKED，ratings_sha256 与请求一致）和交换包，确认它们绑定 blind_packet 与 blind_commitment。
  - 然后用原工具 `gpu/release_map.py`（scheme nac-b-map-salt-v1）发布到各 `final/RELEASE/`。B_HELD 未改动，也没有重新生成任何内容。
  - 配对统计由 A 负责。
- **ATTR**：A 的分析结论是 C（已验证状态）− B（合法证据）h_help = +0.033，95% CI [−0.167, 0.233]，与 0 无显著差异；D（已验证计划）− C = **+0.233**，CI [0.033, 0.467]；A − B = −0.033。
  - 这说明在旧的 v2 渲染下，已验证状态本身没有带来收益，收益出现在计划层。
  - 对应地，代码排查发现 v2 渲染器从未渲染 NEED、affect、readiness，也没有给出回答方式的指导。E1 要检验的正是这一点。
- **续跑**：`prepare_run.inherited_config` 会从前一 stage 的 STAGE.json 重建冻结的 NACConfig，并校验身份。它拒绝以下情况：混合配置、链不完整、缺少溯源、输出被改动、显式参数与冻结值冲突。（056bae73，测试 6 项）
- **A 修订**（`b/r2_revise.py`）：按精确父行执行 12 条替换、5 条排除、10 条 hold、5 行 Skill、3 组分组替换、22 条依赖。
  - 结果：train 3468 / val 326，331 个家族，change 80 / keep 45。
  - 原生 reader 显示 prompt 等于推理时的 chat ids，over_cap 为 0。G-SFT 共 451 步，预计 5,044 s。
  - 尚未完成：6 行 notes 的重新渲染，以及 10 条 hold 正例。

### 15.2 B1：Assessment a1（`adaptive_v1/assessment.py`，23a371f4）
- **Observation**：绑定 task、截止 turn、检索到的记录、最近未入库的话段 R#、阶段（pre_retrieval / post_retrieval / post_expansion）和 observation_sha。观察与 Envelope 不一致时抛出 `StaleAssessment`，状态不会被静默复用。
- **严格解析**：`state.parse_extraction(strict=True)` 丢弃未绑定或无原文引用的 CONSTRAINT，以及引用无法绑定的 CLAIM，并在回执中记录。截断时回退为无 Assessment。
- **对 Turn 的影响**：配置 `assessment=post` 时，在固定证据上增加一次 assess 调用。合并后：
  - 用评估出的 goal/need 重新查询 Skill；
  - a1 渲染器给 Generator 的输入包括：用户明确要的内容；推测的需求，标为“轻量确认”；仅在明确陈述时才写入的 affect 与 readiness；约束。
  - guidance 规则：有缺口时只问一个短问题，否则直接回答。`NEED: ordinary` 时明确写“不要转成情绪支持”，因此普通对话不会被强行归入心理类别。
- **其他模式与审计**：
  - `post_expand` 模式下，L2 扩展后会在 post_expansion 观察上重新评估状态，而不只是重写计划。
  - `self_check` 模式用于 D3 的算力对照。
  - 每回合的 `assessment_trace()` 记录评估出的字段被哪个下游组件实际消费。
- **默认值**：`assessment=none`、`self_check=false` 不进入身份哈希，已封存运行的身份不变（caaa2961 / f83ac045）。

### 15.3 B2：E1 同证据机制对照（NOT_RUN）
- **臂**（`b/e1_arms.py`）：位置为 24 个 ATTR 位置，均为 L1M，证据 id 与 ATTR B_legal_evidence 完全相同。
  - D0：直接回答（caaa2961）。
  - D1：Assessment → a1 渲染（f896f46b）。
  - D2：A 的已验证状态经 a1 渲染，作为 oracle 上界（f896f46b）。
  - D3：草稿 + 自检修改，与 D1 算力匹配（00ec4039）。
  - ATTR 的 A/B/C/D 直接复用，不重跑。
- **stage0**（执行树 `Metacom5_3-journal-b-exec1` @272e7866，干净）：

  | stage0 | manifest | 调用 |
  |---|---|---|
  | D0 | cfbc1f62 | 24 |
  | D12 | 77668092 | 24 次 assess + 24 次 D2 终稿 |
  | D3 | f8ccfe3e | 24 次草稿 |

  - 第二阶段为 D1 终稿 24 次、D3 修改 24 次，全程共 144 次调用。
  - GPU 时间：预计约 2,250 s（含 5 次加载），最坏约 6,700 s，**提议总上限 4,000 s**，三段共享。
- **执行**：`gpu/E1_QUEUE.sh` + `gpu/make_e1_stage_approval.py` 需要研究者逐字记录，其中 `segment_caps.E1 = 4000`。每个 stage 的上限 = 4000 − 此前所有 E1 运行的实际 GPU 秒数。
  - 队列会等待 A6000 上没有其他用户的进程，最长 12 h，超时则停止，不会结束他人的任务。
  - 审批脚本已在 scratch 中试运行：成功生成 3 份审批，引用不符、manifest 不符、覆盖已有文件这三种情况都会被拒绝。
- **当前阻塞**：一是没有批准；二是 A6000 被其他用户占用约 21 GB，device guard 会拒绝启动。语义层面的结论只能来自真实输出，并经 A 盲评。

### 15.4 B3：NAC-Data 验收（`b/accept_nac_data.py`，测试 3 项）
- **只读文件**：只读取 manifest 中 audience=B_training 的文件。val、reader_val、family split、admission ledger、norm review、pilot review 等 A_only 文件不打开，B 的验证集留在 A 侧。
- **R2_v01**（6bf37c07）：fit 1508 行、531 个家族，验收通过。
  - compile_data 与 validate_fit 全部通过。
  - 在训练字段上，A 的 reader_fit 与 B 编译结果 1508/1508 一致。
  - 与 R2 的 val/forbidden 家族重叠为 0；被替换、排除或 hold 的父行（27 条）没有重新出现。
  - 747 行继承行保留 R2 的 fit_id，训练内容一致，只有 origin 中新增了 admission 溯源。
  - 原生 reader：over_cap 0，seq p50 512 / 最大 1989，206 步，G-SFT 预计 1,169 s。
- **R1 请求**（27434872）：200 行，验收通过；这 200 行在 R2_v01 中全部存在，且内容一致。
- **交给 A 的发现**：
  - 新增的 ThoughtTrace silver 中有 7 份重复，分 3 组：5 字问候语在不同家族下对应同一个 ordinary 目标。compile 对同一组 (messages, chosen) 只计一次 NLL，不拒收。
  - groups 为空，因此在 v0.1 上 G-adapt 没有 change/keep 对比，G-adapt 与 G-task 的比较检验不到分组目标。
  - 目标占比：G-SFT 为 semantic 0.687 / memory 0.201 / reply 0.102；G-task 为 reply 0.689 / semantic 0.194。

### 15.5 工程项：PR #120 CI（单独处理，不删测试）
- **现象**：PR #120 基于 main，CI 结果为 1762 passed / 60 errors，全部来自 `test_rl1_task_reference.py`（28）和 `test_rl1_relation_reference.py`（32）的 setUpClass。它们读取 `/opt/tokkio-data0/tokkio_projects/Metacom5_3/...` 下的绝对路径输入，在 GitHub runner 上不存在。
- **根因**：这两个测试的门控修复（`_has_original_frozen_tree`：只有当原始绝对路径输入全部存在时才运行历史集成，否则 skip；轻量接口检查仍在 `test_rl1_reference_contracts.py` 中）在提交 b0a1c9e4、9fba9fb4、fa52e74d 中，这三个提交在功能分支谱系上，但**不在 main**。
- **建议**：另开一个只含测试的小 PR，把这三个提交 cherry-pick 到 main。本机原树存在时，这些测试仍然真实运行，也不会屏蔽真实错误。本分支已包含这些修复。

### 15.6 B4：评测工具盘点（不运行）
- **ESC-Eval**：本地克隆 `tokkio_external/ESC-Eval`（9ad46e7）。ESC-RANK 权重在 `tokkio_models/huggingface/hub/models--haidequanbu--ESC-RANK`，环境为 `paper1-esc-rank-py311`。paper1 已有 01（overlap）和 26（24 GiB 运行时鉴定）两个脚本，可复用。
- **ES-MemEval / LongMemEval**：本机只有 LongMemEval 的 LICENSE 元数据，没有数据或评分器。
- **Ragas / NeMo**：任何环境都未安装。
- 获取这些资产需要下载或安装，下载新外部资产应先获得批准。原生基准改编后的结果一律标为“改编”，不当作官方成绩。

### 15.7 B5：正式训练的前提（当前未满足）
1. A 对 NAC-Data 的监督验收（v0.1 的 human_reviewers 为 0，A 自己标为 silver / 来源级审阅）。
2. Assessment 证明存在可实现的收益空间：E1 中 D2 − D0 > 0 且 D1 能达到其中一部分；ATTR 已显示状态本身在 v2 渲染下没有收益。
3. 研究者对具体训练包给出批准（身份 + 上限）。

在此之前不启动训练或 RL。

## 16. 12-11 第二条指令：E1 结算、机制验证与核心数学方法

详细文档见 `docs/need_aware_agent_20261127/journal_b_20261211/`：
- `EXISTING_MATH_AUDIT_ZH.md`：现有数学方法审查；
- `MATH_CANDIDATES_ZH.md`：候选方法的形式化设计；
- `MINIMAL_EXPERIMENT_AND_A_INTERFACE_ZH.md`：最小实验与 A 数据接口；
- `ASSESSMENT_MECHANISM_ANALYSIS_ZH.md`：Assessment 机制分析；
- `MATH_CHECKS.json`：CPU 验证结果。

### 16.1 E1
- **核查结论**：在收到研究者批准之前，本地没有任何 E1 运行工件：没有 runs/e1_*，没有队列日志，没有批准记录。A 在 00:56 JST 的交接中也写明 “E1 remains unrun”。此前“E1 已完成”的说法没有工件支持。
- **批准**：研究者在 12-11 的批准原文已逐字记录在 `receipts/RESEARCHER_INSTRUCTION_RECORD.nac-e1-approval.json`（instruction 85193b31）：G0，执行树 272e7866，D0 cfbc1f62 / D12 77668092 / D3 f8ccfe3e，144 次调用，GPU 总上限 4000 s，GPU 等待上限 12 h。
- **队列**：`gpu/E1_QUEUE.sh` 于 01:31Z 启动。为与“等待上限 12 h”一致，等待改为全程累计 12 h（原来是每个 stage 12 h）。
  - D0 s0 审批已生成，上限 1500 s。
  - A6000 被其他用户的进程占用，队列在等待，不会结束他人进程。
- **实际运行（结算，`E1_RUN_RECEIPTS.json`）**：对方进程退出后，03:05:48Z 首段开跑，03:32:48Z 队列结束。
  - 144/144 次调用完成，重试 0，失败 0，全部 eos 结束；固定分母 96/96 completed。
  - GPU 1473.3 s（上限 4000），GPU 等待 5822 s（上限 12 h）。
  - 5 段台账哈希链完整；8 个 SEAL 重算一致；3 个分段承诺与 B_HELD 映射 + salt 重算一致。
- **交给 A**：`handoff/B_E1_COMPLETION_TO_A_20261211.json`，对应 A 的请求 `A_REQUEST_E1_COMPLETION_20261211.json`。
  - 主评分包是用原协议工具 `eval_exec.py joint-attr` 生成的联合匿名包：96 行跨段打乱，联合承诺 8f4214f5。
  - 3 个分段包同时列出。D0 和 D3 的分段包各只含一个臂，所以评分应使用联合包，并对评分者隐藏分段名。
  - 映射、salt、traces 未释放，等 A 锁定全部 96 个评分后再按原协议释放。
- **机制实测**：见 `ASSESSMENT_MECHANISM_ANALYSIS_ZH.md` §3。
  - D1 与 D3 计算量相近但不相同（生成 425 vs 430 s，输入 token +12.6%）；四臂实际送达内容 24/24 相同（`E1_EVIDENCE_RECONCILE.json`）。
  - 批准绑定、硬件与负载条件见 `E1_RECEIPTS_ADDENDUM.json`：5 段 RUN_START 的批准摘要都与批准文件一致。
  - 主终点引用已更正为 A 锁定的 H_help D1−D0（`ASSESSMENT_MECHANISM_ANALYSIS_ZH.md` §4）。
  - D3 草稿与 D0 24/24 逐字相同。
  - D1 的 Assessment 24/24 报告缺口，D2 24/24 被告知直接回答，因此两者的实质差别在澄清决策。
  - Assessment 有 17/24 是部分解析后被消费。
  - 和臂绑定的回复表面计数由 B 保管，A 锁定评分后再公开。

### 16.2 数学审查要点（详见审查文档）
- **change 第三项**：被前两项蕴含，只作用于条件对比 Δ，单独使用时不保证反转。生成器定向形式下三项梯度同号，不提供新的约束方向。
- **第一轮 G-adapt 的实际作用**：change 只在 10/79 个 step 中非零，占总损失 0.006%；pair 占 2.5%。因此成组目标实际未被检验。
- **成组数据的作用**：辨识因果靠的是反事实锚点这份数据，不是 change 项（C2）。
- **keep 等式**：只适合信息等价的锚点。
- **pair**：只能辨识到一个平移。
- **family weighting**：实际与平均目标长度成正比；bucket λ 按 step 生效，稀有 bucket 被放大（skill 行占 0.33%，目标份额 3.5%）。
- **router**：calibrate 的文档与代码不一致。

### 16.3 候选方法（详见候选文档，未训练）
- **核心**：可接受集合与决策相关商 κ，加上 EVPI 澄清规则。
- **已验证的有限性质**：
  - P1：行为监督只能辨识 κ；
  - P2：行为标签的梯度只在 κ 类之间移动质量，不会制造决策无关的心理类别；
  - P3：决策遗憾 ≤ 2·TV(κ 上的误差)；
  - P4：只依赖观察的权重保持校准，依赖标签的权重使后验偏移，Judge 偏差会因此变成状态偏差；
  - P5：单字段干预会漏掉字段间的交互。
- **合成机制演示**（不代表 NAC 数据）：
  - 集合监督的回退正确率为 0.36，单一最优为 0.23；**（此句已撤回：口径错误，更正见 §17.5，原值保留）**
  - 与使用相同数据的对照相比，商结构把不必要的澄清从 0.147 降到 0.076；
  - joint 与 pipeline 基本相同；
  - 在伪相关漂移下，top-1 没有优势。

### 16.4 新增代码
- `adaptive_v1/acceptability.py`：参考实现，未接入 agent。
- `b/math_checks.py`。
- `b/e1_mechanism.py`：E1 实际记录汇总。
- `tests/test_nac_b_math.py`：10 项测试。
- `tests/test_nac_b_e1_mechanism.py`：3 项。修正了 e1_mechanism 的键冲突（D0 终稿与 D3 草稿共用 request_sha256，原来是和自己比较），并测试按臂回复表面计数不进入公开汇总。
- B 测试合计 95 项通过。

## 17. 12-11 v1.2 指令：证据条件下的状态修订与计划调整（Codex B）

本节所有文件都在 `docs/need_aware_agent_20261127/journal_b_20261211/` 下。全部工作 0 次新模型调用、0 GPU。

### 17.1 E1（B1）
- **运行**：144/144 次调用，GPU 1473.3/4000 s，没有重跑。额外 48 次 D2 拆分调用没有启动。
- **释放**：A 锁定全部 96 条后，B 核验每段锁的评分与联合锁逐行相同，用原 `release_map.py` 释放 D0、D12、D3 的映射和 salt，并重算联合承诺 8f4214f5，与原值一致（`E1_MAPS_RELEASED.json`）。
- **解封**：锁定前暂存的回复表面计数已公开（`E1_REPLY_SURFACE_AFTER_LOCK.json`）。
- **分析**：由 A 按 E1 锁执行（主终点 H_help D1−D0）。D2 与算力上限的注意事项保持不变。

### 17.2 模块契约与 a2（B2）
- **契约**：`MODULE_CONTRACT_ZH.md` 和 `.json`，覆盖 Assessment、Memory、PM、Skill、Policy、Generator、Feedback 七个模块。
- **a2**：`assessment.py` 新增 a2，修正 a1 的五个问题：NEED 混用、空 gap 当作“无缺”、unknown 当否定、主体/话题/范围关键词冲突、状态未被正确消费。
- **版本与可重放性**：`agent.py` 新增 `assessment_version` 字段，默认 a1，取 a1 时不进入身份，因此 E1 与所有旧运行的身份不变，a2 的身份不同。

### 17.3 修订与依赖（B3/B4）
- **修订**：`revision.py` r1，模型判断 8 类关系，宿主用 G1–G7 校验后执行。6 种禁止错误都有单测。
- **依赖**：`dependency.py` d1，实现 D_ij = g(p_i, a_j, c)，含 Direct、Stacked、Dependency 三种打分器和 masked BCE/CE。未标注 ≠ 无依赖。

### 17.4 数据验收（B6）
- **pilot3**：`PILOT3_ACCEPTANCE_ZH.md` 和 `.json`。身份 32/32 通过；作为 X2 监督不合格：只看位置准确率 0.963，D 退化，37 个负例中 33 个是稻草人负例，输入里 E# 标签 0/546 可见。B 的 AI 语义复核有 3 处分歧，原标签保留。具体行动接口 v1 见第 4 节。
- **feedback_reader_r1**：manifest 把全部文件标为 A_only，B 没有读取内容，只确认 sha 与行数 9/9 一致，并已请 A 发出 B_training 副本。

### 17.5 数学（B5）与更正
- **文档**：`V1_2_METHOD_MATH_ZH.md`，附 `MATH_CHECKS_V2.json`（新增 c10–c16）。
- **更正一**：§16.3 中“集合监督回退正确率 0.36 vs 单一最优 0.23”口径错误。按条件口径（top-1 失败时第二名可接受的比例），单一最优为 **0.716**，集合为 **0.509**，集合并不更好。
- **更正二**：此前“推断 δ≈0.37”的说法撤回（C16）。

### 17.6 X1/X2（B7）
- **X2**：在 pilot3 上用 CPU 跑了 TF-IDF 留一家族实验。只看位置的 AUC 为 0.992，高于 direct 0.972 和 dependency 0.967；dependency 相对 stacked 的 CI 包含 0。测到的是数据伪影，依赖结构的主张在这份数据上不可检验。
- **X1**：NOT_RUN。阻塞是缺少合格的关系数据和 GPU 批准。
- 有限运行申请见 `RUN_APPLICATION_X1X2.json`（未批准）；状态说明见 `X1_X2_STATUS_ZH.md`。
