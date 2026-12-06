# 工程执行与两个 Codex 的接合计划

## 1. 复用地图（已核对 PR86 固定树）
不要照过去一份计划另起框架。以下均为已实际读取/列举的路径；精确导入函数签名以当前源码为准。

| 旧模块路径（project/src/metacom_pm/） | 新用途 |
|---|---|
| need_aware/data/contracts.py, history.py | RuntimeTask, EvidenceRecord, HistoryResolver.resolve；合法源和前缀、hash |
| need_aware/memory/writer.py, reader.py | MemoryWriter/MemoryStore, pack/render_raw/state_projection；原话、语境、缓存 |
| need_aware/agent/retrieval.py, evidence.py | BGEEncoder/OwnerIndex, dense/bm25/hybrid, pack_windows, rerank；固定召回基线 |
| need_aware/agent/companion.py | CompanionAgent, History, Memory, SupportSkills, need_decision, compose, run_episode；端到端及write/reload；旧STOP/MS/RS/MS_RS为历史基线，不原地改 |
| need_aware/agent/behavior.py | U0/U1/U1+ 同证据对照（不把U1+当新方法） |
| need_aware/agent/memadapter_bridge.py | 近邻后检索baseline候选，先核验现成桥是否支持目标任务 |
| need_aware/requirement_centric/contracts.py, providers.py | RuntimeTask/LegalScope/Evidence/SkillProvider, reviewed status、权限、源跨度/渲染；不动历史接口 |
| need_aware/data/semantic_state_ops.py, state_ops_v2.py, valid_state.py | 已有语义状态更新材料、失效类型；不可假定旧Writer成功，原话fallback |
| need_aware/runtime/models.py, hf_worker.py, backend.py, requests.py, runner.py, ledger.py | 模型绑定、原生消息ID、runner/attempt/latency、physical_identity/deduplicate；禁止缓存跨不同模型/adapter |
| need_aware/runtime/training.py, lora.py | native_encoder, encode_reply, reply_loss, train_reply, G1/Gclean/Gpref reader、TrainGuard；复用原生token/LoRA；新增方法身份而非改G1 |
| need_aware/runtime/selector_training.py | 已有 step_loss/组反转 evidence ranking；借鉴同batch pair，不能把原S2换名算创新 |
| need_aware/runtime/authorization.py, worker_guard.py, budget.py | 运行批准/clean HEAD/预算/硬锁；新训练使用现有guard和协议兼容 |
| need_aware/data/gpref.py, verifiable_training.py, personamem.py, prefeval.py | 已有公开数据导入与隔离；复用而不是重复下载 |
| need_aware/evaluation/open_reply.py, wp2.py, aggregate.py | 家族配对、exact_mcnemar、holm、盲审聚合；旧JSON action评分不能替代新自然语义 |
| rl1/, rl1v3/env, policies, train, judge, retrieve, render, generator, journal | 轮内状态图/GET/STOP/DP/BC/PPO既有工具；借其接口、独立身份/预算，禁用旧弱reward |

现存运行脚本入口 project/scripts/need_aware/prepare_gpref.py, gpref_handoff.sh, naa_train.py, naa_system.py, rc_wp1_b.py, prepare_wp2_manifest.py, evaluate_wp2.py, g0g1_frozen_paired.py, b_conditional_launch.py；既有测试 project/tests/test_need_aware_gpref.py, test_need_aware_agent.py, test_need_aware_memory.py, test_need_aware_runtime.py, test_naa_rc_wp1_b.py, test_need_aware_wp2_evaluation.py 及现有RL测试。先读原脚本 --help 和实际入口再调用，不凭文档猜旧命令。Gpref真实CPU交接：
bash project/scripts/need_aware/gpref_handoff.sh check /opt/tokkio-data0/naa/20261206/gpref_v1/build_final /path/to/B_cpu_receipt
训练入口见PR86 README；候选9500秒非授权，445 fit seal 0dab37f6ca86b0bfbe80cf9f4ffc755ab3223da1160e5227e11e23dff1a22c8a；单独审批；不要改 Gpref。B继续执行研究者已独立批准的旧任务，但新任务GPU不可并发或复用旧批准。

## 2. 新增代码建议（尚不存在，采用后创建；避免覆盖旧资产）
B独占 project/src/metacom_pm/need_aware/adaptive_v1/：contracts.py, state.py, applicability.py, skills.py, render.py, behavior.py, router.py, policy_loss.py, generator_train.py, env.py, agent.py, run.py。尽量薄 wrapper，必要时合并文件；A不修改B实现。
A独占 project/scripts/need_aware/adaptive_v1/a/：inventory.py, make_families.py, build_supervision.py, build_requests.py, blind_review.py, analyze.py, make_handoff.py；A需要实现纯数据/评价模块可在 project/src/metacom_pm/need_aware/adaptive_v1_data/，不改B算法。B独占 .../adaptive_v1/b/：verify.py, prepare_run.py, train.py, run.py, replay.py；两个CLI采用 argparse 和旧 guard，定义下列新命令（必须实现并--help测试，不表示现已可运行）。
A/B各自测试 project/tests/test_nac_a_*.py 和 test_nac_b_*.py；B负责 integration tests，A负责独立验收。配置放 project/configs/adaptive_v1/；A只改 data_eval*.json，B只改 model_runtime*.json，公共schema从 CONTRACTS_ZH.md 固定，变化双方签字、升版本。不得修改CI禁测；新脚本默认 dry-run，任何实际模型动作在设备访问前核验批准。

建议可执行入口（B实现，固定 path 实际核查）：
python project/scripts/need_aware/adaptive_v1/a/inventory.py --base <pin> --out <private>
python .../a/make_families.py --inventory <seal> --mode fit-dev --out <private>
python .../a/build_supervision.py --bundle <fit-seal> --candidate-receipt <B> --out <private>
python .../a/build_requests.py --bundle <seal> --experiment skill6|attribution|g_train_eval|route_matrix|multi --out <private>
python .../b/verify.py --bundle <A-seal> --out <receipt> --cpu-only
python .../b/prepare_run.py --bundle <A-seal> --experiment <name> --out <manifest> --dry-run
python .../b/run.py --manifest <sealed> --approval <researcher-bound> --out <new-run>
python .../b/train.py --fit <sealed> --method sft|pair|change_keep|router|bc|ppo --approval <bound-if-model> --out <new-run>
python .../b/replay.py --bundle <seal> --backend mock --out <receipt>
python .../a/blind_review.py --manifest <seal> --outputs <anonymous> --out <review>
python .../a/analyze.py --ratings <locked> --map <released> --out <report>
CLI输入输出需符合 CONTRACTS；路径/flags在实现中定为明确一致的最终接口、不得保留TODO shell。CPU线性router只读合法fit与已批准评价记录，不载权重，实验结果需真实训练输出。接口错误可单次修正版保留原记录。先跑 mock + CPU pure tests 再真实预算包。

## 3. 工作包（并行，不是十道资格关）
M0 共同接口：A清点合法数据/结果来源、保护集、实际版本；B核对本地模型与训练代码、磁盘和现有run（不访问GPU/读模型字节除授权），实现schema与mock end-to-end。二者在共同base发 A_READY/B_READY 及缺失，最多一次接口协调；无需再全仓库大审计。现成Gpref独立交接按既有批准推进。验收：至少合成例真实从输入→路径→合法证据/技能→自然reply→append/reload→评分→账本；模拟结果标MOCK。

M1 A数据、评价与skill；B运行链路并行。
A：建立源清单、数据划分、60dev及初始120fit家族（后续到240），D1–3小批，公开资产许可，原始/变体、blind rubric、E/F通用/不匹配对照材料；制作 private run bundles + 训练/评价 sidecar 分离。读PR51/54/84的授权记录只定位错误，不重评原封存。B：实现 L0/L1M/K/MK/L2、source-bound短状态、scope/update、skill检索/none/fallback、COMET可插拔（先schema、无权重时not_run）、原G0路径、同证据基线、强模型接口、日志。B先提供mock receipt，A核对。
M2 first actual evidence：经预算批准B执行WP1控制、归因、新fit候选（fit与dev分开），A锁定评价并直接产训练资产、正负例/保护；不只出报告。强老师只限合法证据，未授权记录缺口。此时训练数据足够就并行G专项，未完成40dev也不阻塞合法fit构建。A把确定pair/group/unknown分别交B；B初版CPU ranker立即训练。开发集可一次选择skill generic/specific、state schema/raw、G训练候选，不重复调整五版。
M3 Generator：Gpref标准对照（可独立）、G0+普通指令、G-SFT同数据、G-adapt同数据+pair/group+protect，先小批固定56–100优化步为预算提案，真实原生 token 核算；不把Gpref与新数据算法比较混成同数据。用同一G0与真实预测输入对照，若G-adapt提高行为且不增加不可接受严重错、保护稳定则冻结候选，否则保留G0/更好SFT；至多一次有明确数据/算法原因的扩充到240/480族并新dev检验。A盲评，B不看金标。验收：新训练器真实参数更新、loss可复算、adapter seal、回归保护、生成对比；训练结果没正增量不冒称成功。
M4 决策：B在冻结候选G上执行fit路径矩阵/已合法结果复用，A评分；B用可观察特征 fit CPU pairwise/组loss、route expected gain/risk/cost、dev校准；实现 pre-route（不需要先生成全部回复），可选post-rank独立计费；逐轮反馈状态更新。比较固定、匹配随机、同模型prompt、无组loss，计算后验择优上限/不可生成好候选率，检查全开全关；顺序RL环境和DP/BC/PPO小实现及synthetic测试并行，只有真实轮内终局数据和oracle空间存在、预算获批才实跑RL。G/skill/state若新版本变更，不复用不匹配效果标签；重新生成必要fit/开发候选或按明确定义固定模型，不能无限循环。
M5 正式端到端：A锁定测试family、主基线选择、端点、风险/预算、power、人评流程。B只在研究者允许后一次实际生成，A独立评分，release map后聚合；未开放正式集不得读取。系统演示用合法样例测实际文本/延迟、真实write/reload、不使用私密在线服务。Tokkio接口预留 text-in/text-out，暂不做整套ASR/TTS部署；如果部署授权，用现有系统测可用性，不把本地生成时间当真实语音时延。报告同模型自然效果、机制、风险和成本，公开安全代码/统计。

## 4. 初始实验矩阵与真实预算
B在授权前计算每批实际 request count/native input/output caps、模型+adapter、seed、GPU/CPU墙钟保守上界、磁盘和重试≤1仅技术故障且占预算（若现有guard更严，沿用），不得承诺总训练时间；无批准前 no GPU/no external API/no model download。A/B可同时做CPU准备；唯一B持GPU锁，正式test与fit分离。建议一次审批一个批（不逐条），运行总量上界以manifest为准。
- Skill old22补E/F（每模型44个逻辑输出，旧N/A仍在原口径）；新40独立dev×6=240逻辑最终输出/主模型，Gemma先D/B/E/F×40=160若获批，不必同时全面双基座；任何附加控制调用计入物理预算。旧请求完全一致才复用。
- Attribution24×B/C/D/E<=96最终输出；只取合法证据和状态/计划；同一旧A可复用，F后置；若输入来源无合法raw，先新dev可重建。实际前置控制另计，不能声称96总物理调用。
- D4 fit先120族×2–4视图、至少L0/一条适配候选（240–480视图，480–960最终候选）；再按D4第二波新增120族，优先选择需要反转和保持的缺口；完整路径矩阵每个视图最多5个终局，需分批审批，不默认全量同时跑；对不允许/缺资源路径登记非法，不造假输出。先在60dev跑固定路径，确定存在候选互补与生成能力；随后冻结模型/方法。SFT/DPO/G保护使用同一fit的合法目标，语义任务与自然回复分桶。控制/教师调用独立预算。
- RQ1 正式 G0/G0+指导/G-SFT/G-adapt，必要时加Gpref；RQ2六臂在独立支持切片（如果开发确认不匹配的控制不可安全使用，则该层仅实验室离线比较）；RQ3 主自然集预注册Ours vs最强同模型固定，另比较 Context Only、Fixed M、Fixed M+K/Generic、Always Deep、Strong Prompt、Matched Random、Trained G only，近邻至少一个已验证可实现。为控制成本，同请求在RQ/arm间复用但统计不重复；优先主比较及关键消融，额外臂在预定子集报告，不隐藏失败。最终样本数和预算在dev后按独立family power冻结，不能用test选baseline。至少一个第二模型验证关键方向，独立成本分列。
- RL若运行：固定小图同终局反馈、同预算、3seed；状态访问、停止条件、实际调用/缓存、reward版本记录；动态规划oracle不可见全部终局价值于runtime；PPO与BC/greedy比较，若无净增量只保留诊断。

## 5. 交付、冲突和验收
A/B共同从本计划提交分支，各建 work/nac-a-<date>、work/nac-b-<date>（名称可按本地规范，禁止互相改工作树）；PR叠加在计划分支，B为实现和运行唯一负责人，A为数据评价唯一负责人。先交 manifest/receipt，B只读A包，A只读B匿名输出；交互依赖通过版本化 schema 和共享seal，不依赖聊天记忆。每个里程碑一个批提交、draft PR，标明parent/sha/路径/测试/实际运行或NOT_RUN、预算、统计及隐私；交付相互签收，不等对方长任务才同步可用部分。集成在新独立 integration branch，双方核对 ancestry、接口和clean tests，研究者批准后才合并；main不动，不自动合并旧PR。只允许变更既有模块的最小兼容桥（独立测试），避免同文件双写。不同分支有最新B运行结果时保留绑定，单独迁移输出不重写历史。对私有输出不给GitHub假链接。按现有AGENTS检查所有新reachable commits、remote读回文件SHA和实际CI；未跑CI说明。

每工作包验收=代码可运行、明确输入/输出、样例及测试、源证据和结果，而不是报告/合同数量。最终工程Definition of Done：新CLI实跑dry-run/mock，实际许可后的G训练、路由学习、三路径真实运行、反馈update/reload、盲评价/复算、复现配置与端到端文本交互；对未运行项列原因与确切命令/审批包；不把通过CPU测试当真实模型质量。论文成功遵循DATA_EVAL，不提前宣称所有模块改善。若复杂方法没有增量，选择能运行且更简单的实现，保留完整适配任务与数据，研究目标不漂移。
