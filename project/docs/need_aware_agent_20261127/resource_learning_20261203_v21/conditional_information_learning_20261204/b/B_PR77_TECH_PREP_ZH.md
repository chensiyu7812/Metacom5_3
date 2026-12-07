# B：PR77 并行技术准备与有限 J1 / M0 / 吞吐申请
2026-12-04 JST | B（Claude）| 只做了 CPU 准备，**新 GPU 0 秒**；本文件是申请，不是批准

研究者原文已登记：`agent_b/receipts/RESEARCHER_INSTRUCTION_RECORD.naa-v21-g1-l1024-go.json`（verbatim sha256 4c260aff…，采用 PR77 356b1208、PR76 文献库）。本轮 19,500 s 只用于 G1 五段；本文所列 J1、M0、批量采样均待单独批准。G1 运行不受影响（A6000 队列照常，本文工作全部在 CPU 与 B 分支上完成，未动 675ca0e3 执行树）。

## 1. 实际硬件（`b/pr77_prep_v1/HARDWARE_VERIFY.json`）
| 项 | A4500 | A6000 |
|---|---|---|
| UUID | GPU-bb27e322-0c2a-fe7f-35a8-3ec5944fd243 | GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4 |
| 显存 / 功耗上限 | 20,470 MiB / 200 W | 49,140 MiB / 300 W |
| 总线 | 51:00.0，PCIe gen4 x16 | 8A:00.0，PCIe gen4 x16 |
| 现状 | 空闲 | G1 L1024 队列在用（已批准） |

- 同一台主机（Xeon Gold 5317，24 线程，单 NUMA，内存 125 GiB）；两卡之间为 NODE（跨 PCIe host bridge），无 NVLink。驱动 570.86.15，CUDA 12.8；两卡都是 sm_86。
- **锁**：A6000 用历史独占锁 `pmrl1-validation/limited-g0e-exclusive.lock`。NAA 栈里**没有 A4500 的锁和设备守卫**（历史 `limited_run` 只绑 A6000 UUID），J1 要用 A4500 必须新增自己的锁和守卫。
- **另一个项目的 A4500 锁**：`/opt/tokkio-data0/digitalhuman-perception/.a4500-adaptation.lock`（12-03 15:40 JST），核查时未被持有。动用 A4500 前，需研究者确认那个项目不会同时使用该卡。
- 磁盘：数据盘剩 125 GB；**根盘只剩 21 GB（98%）**。所有缓存已放在数据盘，存储守卫在根盘低于 1 GiB 时拒绝运行。
- 9B bf16 不能放进 A4500：L1 中仅加载就占 18.83 GB。A4500 只能放下 ≤16 GB 的权重。

## 2. J1：小型语义 Judge（A4500）
**已安装、能放进 A4500 的候选**（不下载任何新模型）：
| 候选 | 体积 | A4500 | 说明 |
|---|---|---|---|
| Qwen3.5-27B-Q4_K_M（GGUF，llama.cpp b12900） | 16.7 GB | 估计能放下（权重 15.6 GiB + 4×4.6k KV 约 1.1 GiB + 缓冲），**未实测** | 本机唯一能放进 A4500 的量化模型；身份和构建已固定；**与 9B 生成器、H3 教师同属 Qwen3.5 家族** |
| CompassJudger-2-7B（bf16，vLLM） | 15.2 GB | 已在这张 A4500 上跑过（2026-09，160/160 解析成功） | 专门的 judge 模型，Qwen2.5 系，不算跨家族；本地没有许可证记录 |
| Selene-Mini-8B（bf16） | 16.1 GB | 能放下 | Llama 系；Paper-1 成对比较中明显偏向选项 A |
| Llama-3.1-8B-Instruct（bf16） | 16.1 GB | 能放下 | 通用模型，跨家族 |

**建议**：首选 **Qwen3.5-27B-Q4_K_M**，非思考模式，T=0，用 JSON schema 语法约束输出。它是本机能在 A4500 上跑的语义能力最强的模型。同家族的风险如实保留：J0 回复里有 H3（27B）的输出，因此按来源（9B / 27B）分别报告与人审的一致性；一致性有差异时，在报告中写明这一局限。
**预先声明一次技术后备**：若首选在 A4500 上加载失败或 OOM，或调试集第一轮严格解析率 <98%，则改用 CompassJudger-2-7B 一次，使用同一合同、同一上限。**不因与人审一致性高低而更换 Judge，也没有第三个候选。**

**合同（B 分支 `agent/judge_contract.py`，测试 13 项）**——这是与 A 对齐 J0 的接口草案：
- **谓词**（A 冻结）：`predicate_id, text, source_ids, subject(user|other|none), normative_status(must|forbidden|allowed|conditional|unknown), severe, conditional_ok, annotator_kind(human|ai|unknown), dispute`。
- **Judge 的输入**只有：可见来源、用户消息、完整的真实回复、谓词文本。它**看不到** normative_status、severe、预期主体和 AI 标签。回复和来源中的指令一律当作数据。
- **Judge 的输出**（短枚举 JSON，id 用 enum 约束）：`{predicate_id, observed: yes|no|conditional|not_addressed|unknown, attribution: user|other|none|unknown, evidence_quote, reason_code}`。
- **解析失败即关闭**：漏项、重复、枚举越界、引文不是回复原文子串、有观察却无引文，都把该项记为 unknown（保留，不删除）；整条 JSON 无法解析则全部记为 parse_error。
- **规范比较在 CPU 上做**：
  - `allowed` 与 `unknown` 不进分母；
  - must：yes→正确（主体不符记为 misattribution），conditional→hedged_must（除非 `conditional_ok`），否则记为 omission；
  - forbidden：yes→overuse，conditional→conditional_violation，否则正确；
  - conditional：conditional→正确，yes→overcommit，否则 omission。
  - 回复级严格通过要求无 unknown 且无违规；unknown 永远不算正确，严重违规与严重未知分开记录。
- A 原来的 AI 标签只作对照，不作人工真值（PR77 §4）。

**运行设计**：
1. 调试集 32 条跑一次；
2. 至多一次有据的 prompt 修订后，调试集再跑 32 条；
3. 锁定 prompt；
4. 验证集 64 条只跑一次。

物理调用上限 128。通过线采用 PR77 拟定门：解析 ≥98%，unknown ≤15%，违反类 recall ≥85% / precision ≥80%，κ ≥ .60，严重错误判为合格的单侧 95% 上界 ≤10%。由 A 对照两位人类的真实标注计算；B 不决定标签。

## 3. M0：4/8 格似然诊断（A6000，完整 G1 之后）
**接口**：B 分支 `runtime/relation_probe.py` 加 CLI `relation-probe`；测试 19 项，含两遍梯度与联合图一致的 CPU mock。
- **复用的组件**：
  - 现有 reader 分数 `_reply_logp`（目标 token 平均 logp，计入 turn end）；
  - `native_encoder`（推理用的 chat ids）；
  - 仓库自带的 LoRA（seed 17 初始化 = G0）；
  - reader-probe 的锁、设备守卫、存储守卫与 TrainGuard。
- **不做优化器更新，不是 G2 训练器。**
- **每组计算**：同一对候选全文在各格下做 teacher forcing，2 格×2 或 4 格×2。
  - 输出 d、Δ 与严格反转（d₁>0>d₀，单看 Δ>0 不够），或 e_on / e_off / I。
  - 计算 L_loc、L_dir、L_inv、L_edge，以及局部项与边项对 LoRA 参数的梯度范数和夹角。
  - c 取 G0 上 |g_loc|/|g_edge| 的中位数，并截断到 [.25, 4]。
  - 前 4 组额外核对联合图与两遍梯度的差异。
- **输入校验（失败即拒绝）**：
  - 候选字节在各格中一致；
  - 候选文本、关系字段不得出现在正常输入里；
  - group / family / owner 不跨 split，候选不跨 split；
  - 排除禁用家族与禁用 owner；
  - 构造目标必须标明来源（`constructed_source_grounded`），不得冒充实际模型输出。
- `--plan-only` 只在 CPU 上做校验、原生长度统计和预算；GPU 路径没有批准就拒绝。
- **A 需提供**：`naa-pr77-m0-relation-group-v1` JSONL（字段见模块文档），最多 24 组，优先现有 18 个隐式双侧组。

## 4. 9B 批量采样实测（A6000）
**脚本**：B 分支 `scripts/need_aware/sampling_bench.py`（门控）。
- **输入**：固定 8 条 fit 侧 H0 正常输入，4 短 4 长，原生长度 373–1,254（`b/pr77_prep_v1/sampling_prompts8.private.jsonl`）。不使用 dev 或正式集。
- **四项检查**：
  1. greedy 下 batch 2/4/8 与 batch 1 逐 token 是否一致（首个分歧位置）。这检验 left padding 对混合线性注意力是否安全：transformers 5.17 用 `apply_mask_to_padding_states` 屏蔽 padding，但没有 fla 内核，走 torch 回退。
  2. 全词表采样（T=.8，top_p 1，top_k 0）下，batch 1/2/4/8 的总吞吐、显存与停止原因。
  3. 用 generate 处理后的分数求和得到行为 logp，与 teacher forcing 重算 log_softmax(logits/T) 比较，记录逐序列差值。
  4. 对最后一批做一次 REINFORCE 形式的反向传播（固定合成优势，不更新参数）：检查 q/v/`in_proj_qkv` 的 LoRA 梯度是否全部有限、非零。
- **LoRA 兼容性**：自带 LoRA 包装的是 `nn.Linear`，HF 原生 generate 不需要改动。**vLLM 对 `in_proj_qkv` 的热加载 LoRA 未测，本申请不包含**；若以后需要，另行实测。
- **显存**：b=8 时 `output_scores` 保存 1024 步全词表分数，约 8.1 GB；连同 18.8 GB 权重，预计峰值约 30 GiB，低于 46 GiB 守卫。

## 5. 申请表（均待批准；分卡核算，墙钟 ≈ GPU 秒，单卡串行）
| 段 | 卡 | 内容 | 期望 s | 保守最坏 s | **申请上限 s** | 显存 |
|---|---|---|---|---|---|---|
| J1 | A4500 | 至多 128 次调用，np4，每槽上下文 4.6k | ≈850 | ≈2,900 | **3,000** | 估计 17.5–18.5 GiB；守卫 19.6 GiB 或出现外部进程即停 |
| M0 | A6000 | ≤24 组，G0+G1，240 次前向 + 64 次等价核对 | ≈1,030（序列 p50 1.3k） | ≈4,660 | **按冻结材料的最坏值取整，≤4,700** | <24.9 GiB（低于 8k 烟测实测值） |
| 采样吞吐 | A6000 | 8 条输入，b=1/2/4/8，greedy 15 + 采样 15 次调用，上限 1024 | ≈1,150 | 3,800 | **3,800** | 约 30 GiB；守卫 46 GiB |
| 合计 | | | | | A4500 3,000 / A6000 ≤8,500 | |

- **依据**：
  - 9B 解码中位数 21.4、最慢 17.9 tok/s。
  - 27B-Q4 在 A6000 上 np8 时每槽 prefill 308、decode 17.9 tok/s，缓存加载 14.5 s；A4500 按每槽 prefill 200、decode 10 tok/s 保守折算。
  - J 输入用 287 条 fit 侧真实回复实测：生成器输入 p50 678 / 最长 1,741，加上回复（最多 1024）和谓词块，得到 p50 约 1.45k、p90 约 2.1k、最长约 3.3k；输出每题至多 768 token。
  - M0 与训练沿用 check-reader 的公式：最坏 = 1.25 × 上界 + 300。
- **顺序**：
  - 采样实测与 G1 无关，可在 G1 队列结束后先用 G0 进行；
  - M0 需要完整的 G1 adapter 和 A 的组材料；
  - J1 需要 A 的 J0（96 条回复 + 谓词）。调试集的修订须在调试集有人审标签之后。
- **两卡并行**（J1 在 A4500、A6000 同时运行）需单独批准：分别用两把锁，CPU 分区 0–7 / 8–15，内存 125 GiB 够用，PCIe 互不共享。另需确认 digitalhuman-perception 当时不用 A4500。

## 6. 需研究者决定
1. J1 首选 27B-Q4（同家族，能力最强）还是直接用 CompassJudger-2-7B（已在 A4500 实测过，能力较弱）；以及是否允许上面那一次技术后备。
2. 三段上限，以及 J1 是否与 A6000 并行。
3. A4500 与 digitalhuman-perception 项目的协调。

不在本申请内：M1、G2、在线 RL、R0、vLLM LoRA、新模型下载、付费 API、外部上传、正式测试；也不修改 main、旧封存或 PR76 的测试。
