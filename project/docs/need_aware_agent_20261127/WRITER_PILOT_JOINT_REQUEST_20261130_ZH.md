# Writer pilot 共同资源申请（B 唯一执行包；A 回执附于本文件）

2026-11-30 JST。依据研究者对 PR #42／#43 的指令：采用 A 冻结的验证范围（PR #42，`81b7c7e1`，FREEZE `c837700c`），由 B 做必要接线和一次 CPU 验收。本文件是**资源申请**，本身不构成批准。截至本文件，没有启动 GPU、训练或正式集，也没有新的模型调用。

B 原先 24 调用的独立候选（manifest `a9f19f12`）已作废，不会运行。本包首版（`94d3a008`／manifest `b2454558`）在交给 A 之前，为满足 A 22:21 的事件合同（见第 7 节）而被取代，从未交付、从未运行；现行唯一版本为下文的 `968f7e7c`。

## 1. 范围（与 A 冻结一致，未扩大）

| 状态链 | 执行顺序（实际 ledger 必须一致） | 起点 |
|---|---|---|
| subject_constraint（T26） | W04 → C0 G0 → W05 → C1 G1 → W06 → C2 G2 → W07 | 真实空 genesis；原短历史 1 块完整初始化 |
| preference_change（T27） | C0 G0 → W22 → C1 G1 → W23 → C2 G2 | 原运行记录的 W22 实际前态：0 个条目，5 个未处理区段 |
| withdrawal_prefix | W38 → W39 | 真实空 genesis；只处理原 5 块中前 2 个连续块 |

- 合计 8 个 Writer（3 次初始化、5 次更新）、6 个 Controller、6 个 Generator，共 **20 个逻辑调用**。
- C/G 指 `state_adaptive` 臂的 Controller 和 Generator。只运行这一个候选，不做多臂比较。
- W07 发生在最后一次回复之后，不声称它带来后续收益。T27 最后一轮之后的更新（W24）不在 A 的范围内。
- 以下继续沿用，均未修改：state v2 Writer（`state_ops_v2`）、共同 Generator 模板 v2、Qwen3.5-9B 原权重、B1、RS，以及三种 decode（control 8／reply 384／writer 1536 token）。

## 2. 唯一的方法外适配：电影链的真实起点

原 `subset_plan` 要求对话组之前跑完整个历史库。这一轮只增加一种来源绑定的起点：selection v2 允许某个历史库以 0 个块开始，起点是一份**已记录的旧快照**。

- **manifest 构建时检查（不通过即拒绝构建）**：
  - 文件 hash 与快照 hash 一致，并通过 `verify_snapshot`；
  - owner 和 history_family 与该历史库相同；
  - 快照的 cutoff 等于该库最后一块的 cutoff（即覆盖整库）；
  - origin 为模型产出；CPU 参考状态会被拒绝。
- **来源核对（`SEED_ORIGIN.json`）**：
  - 该快照正是 B 旧运行 c6000aa0 在此库最后一块（Writer 序号 21）之后记录的状态；
  - 原 W22（序号 22）读取的也正是这份状态；
  - 原 6 块的处理结果：1 次 operation 失败、4 次 parse 失败、最后 1 次被接受但为空。
- **使用方式**：
  - 照原样使用，不补任何条目，也不删除 unknown 区段；
  - 快照契约同为 `naa-valid-state-v1`，所以**不需要、也没有做 schema 迁移**；
  - 运行时 0 次模型调用，ledger 记一条 `STATE_SEED_LOADED`；
  - 不重跑这个 6 块的历史库。
- **解释边界（沿用 A 的限制）**：
  - 偏好链里没有旧的 active 偏好可替换，因此“替换已存旧偏好”这一点仍未被测试；
  - 撤回链只处理了 2 块，不能说整库已经初始化。

## 3. 六项接线要求的落实情况

| 要求 | 构建前约束 | 运行后检查（`state_v2_verify.py` v2） |
|---|---|---|
| 1 三条链的顺序、来源、起点 | `PILOT_BINDING.json`：A 运行时文件 hash 与冻结一致；链顺序（用 A 的 W/C/G 记号）、起点 hash、owner、cutoff、用户轮次一致；8 个 Writer 的交付记录（source_id／order／原文／hash）和 cutoff 一致；历史记录与 bundle 一致 | `pilot_chain_order_and_roots`：按 ledger 中实际的首次 attempt 顺序逐链比对。如果运行被记录为停止，实际顺序必须是计划顺序的前缀 |
| 2 每个新 Writer 用本次真实前态 | 计划只引用本次运行产生的快照，或上述已记录起点 | `real_state_chain`：每个 Writer 的 previous_sha256 等于本次运行中上一步产生的快照。另外，请求按前态和交付消息重建后必须逐字一致，状态转换用同一解码器重放后必须一致 |
| 3 后续回复接收新状态和同链新对话 | — | 每一轮：Controller 和 Generator 都收到 `render(当时快照)` 的完整状态文本，并使用共同模板。同一轮里两者的 recent 消息都必须等于本次运行同链上一轮的用户消息加上**本次生成的回复** |
| 4 撤回不泄露原值 | render 不显示撤回条目的原值，只显示“WITHDRAWN topic” | 所有交付的状态文本和 Writer 视图中都不得出现撤回原值。CPU plumbing `echo-retract` 在实际管线中演示了“原值可见 → 撤回 → 不再出现” |
| 5 机械接受不等于语义成功 | — | 导出中 `protocol_acceptance` 与 `semantic_status=not_judged_by_B` 分开记录；语义由 A 判定 |
| 6 保留所有失败位置和完整成本 | 全部 20 个位置写入 manifest | 每个位置的状态必为以下之一：completed、failed、stopped（已发出调用，但该步被停止截断）、not_executed。成本另含 GPU 时间拆分（加载／生成／teardown／其他会话内时间）、各类调用的 token、CPU 计时（重载、渲染、状态转换、持久化） |

**限制（照实保留）**：

- 撤回的**原值**不会进入状态文本。
- 但原始合法历史仍然可能经由 B1 检索或 recent 上下文被读到。
- 每个回合都会记录 B1 读取的内容是否含有被撤回条目的来源（`limitation.cells_whose_raw_history_read_contains_a_withdrawn_source`）。

**失败处理**（沿用已冻结的规则，未改动）：

- 模型输出 parse 或 operation 错误：整步作为原子失败处理。保留上一个真实快照，把本次交付的区段记为 unknown，链继续往下走。
- 调用失败：最多再技术重试 1 次，仍失败则记为 `call_failed`，链继续。
- 输入超过上限：记为 `NOT_EVALUABLE`。
- 可信数据完整性错误：`GlobalStop`，整个运行停止。
- 不按语义重试，不注入参考状态，不按输出质量挑选结果。
- **技术 smoke 窗口为前 16 次 attempt**。窗口内只要出现任何失败的 attempt 或空输出，在第 16 次时触发 `MODEL_STOP`；其余位置记为 stopped 或 not_executed，不会自动重跑。所以 4 次技术重试实际上只在最后约 4 次调用中有用；窗口内出现故障时，需要研究者重新批准才能再跑。

## 4. B 的一次 CPU 验收（执行 HEAD `968f7e7c`，干净执行工作树）

- **测试**：need_aware 共 286 项通过（原 274 项，加上 pilot 新增 12 项，其中 1 项针对 launcher 的 A 回执检查）。
- **CPU plumbing**：三次全部通过 `state_v2_verify` v2，输出均为合成文本，不是模型结果。
  - `echo`：20/20 完成，8 个 Writer 全部 validated；
  - `none`：20/20 完成，8 次 parse 失败均按原子失败继续；
  - `echo-retract`：在 W38 注入调用失败。结果是 19/20 完成、1 次技术重试，W38 记为 `call_failed`，W39 在真实的失败快照上继续；有 3 个撤回到达了后续交付，都只显示主题、不显示原值。同一次运行中，有 2 个回合的 B1 检索读到了含被撤回来源的原始历史，这正是第 3 节所述限制的实际例子。
- **篡改探测**：5/5 被检出，包括改状态文本、改上一轮回复、改 Writer 前态、改 Writer 输出、重新插入撤回原值。
- **沙箱 canary**：通过。A 的 pilot 目录 `/opt/tokkio-data0/naa/20261130`（含 runtime 副本与 evaluation）已列为沙箱禁止根，canary 确认沙箱内不可见。
- **8 个旧输出的 CPU 重放**（`writer_pilot_replay.py`，用 B 自己的运行记录；每个输出在其真实原前态上独立重放，**不是修复后的模型轨迹**）：
  - 冻结 v1 解码器复现了 8/8 原记录的转换和快照；
  - v2 运行时解码器 0/8 接受：旧输出是 v1 wire，与新 wire 不兼容，属预期，已如实披露；
  - v2 宿主合同读 v1 wire 接受 5/8：W04 得到 8 个 active、W06 和 W07 为空、W22 和 W23 各 1 个 active；W05 缺 slot、W38 超过 8 个操作、W39 不是 JSON。
  - 宿主接受只代表协议层面被接受，不代表语义正确。
- **披露**：
  - B 读过 PR #42 公开的 `prepare_writer_pilot_a.py`，其中内嵌了来源要点的评价标准文字；
  - 这一轮代码没有修改任何 Writer 或 Generator 提示词，提示词与 `173c2364` 相同；
  - B 没有打开 A 的 `evaluation/` 目录。

## 5. 预算（依据 A 的材料重新核算）

吞吐数据取自上一次真实状态运行 c6000aa0：prefill 5,133 tok/s，decode 21.46 tok/s，每次调用额外开销 0.275 s，加载 31.7 s，teardown 1.42 s。计划值中 control 和 reply 的输出长度取该运行各类调用的中位数，**每个 Writer 都按 1536 token 的上限计算**。

| 调用类型 | 数量 | 计划 GPU 秒 | 最坏 GPU 秒（输出达上限、输入达上界） |
|---|---|---|---|
| Writer | 8 | 578.5 | 578.5 |
| Controller | 6 | 5.4 | 7.2 |
| Generator | 6 | 55.0 | 118.3 |
| 加载 + teardown + 10 s | 1 | 43.1 | 43.1 |
| 4 次技术重试（每次按最贵的位置计） | — | — | 290.4 |
| **合计** | 20 | **682** | **1,038** |

- 按 A 建议的上限（24 次物理尝试、4 次技术重试、1 次加载、1,000 GPU 秒）计算，严格最坏情况为 **1,038 秒，超过 1,000 秒**。超出的约 38 秒，来自第 4 次重试恰好落在一个 Writer 上并输出满 1536 token（72.6 秒）。
- **B 的候选上限**（已写入唯一 manifest）：**24 次物理尝试、4 次技术重试、1 次加载、GPU 硬上限 1,100 秒**（最坏值 1,038 秒向上取整到百位）。计划值约 682 秒。
- 如果研究者坚持 1,000 秒：只需把技术重试改为 3 次（23 次物理尝试，最坏约 965 秒）。这只改 manifest 的上限字段，但必须重建 manifest，A 也需要重新出具回执。B 没有为此另建竞争版本。
- 输入长度：
  - manifest 中的动态上界：T27 回复最高 11,906 token（通用输入上限为 12,000），Writer 最高 3,891 token；
  - CPU plumbing 的实际值：回复最高 8,893 token，Writer 最高 2,127 token。

## 6. 唯一身份

| 项目 | 值 |
|---|---|
| 执行 HEAD | `968f7e7c3d46ab739198b350fc6d7a59847ffa83`（分支 `work/naa-state-v2-20261130`，PR #43；干净执行工作树 `Metacom5_3-naa-exec-writer-pilot2`） |
| manifest | canonical `5175f2556254877e33f3f7fdeeea148f76f6b2bb96ad01a55587ef812dce816a`；文件 `01c048bf89e832f50241718530c28409667486bf8bc845aa3f7ccf1ed0587948` |
| plan／positions | `2a9b5c47…`／`487e43e1…` |
| PILOT_BINDING／SEED_ORIGIN／SELECTION | `57b3c044…`／`c5ad2594…`／`0b281f09…` |
| bundle | `4f0e45bfdaa72fd24f218855f269b537f52e3e8ba98fdd1b6eb859abcdf27458`（未改） |
| 模型 | Qwen/Qwen3.5-9B，revision `c2022362…`，g_id `naag:Qwen35:8ab8d77b…`；不新增任何权重 |
| decode | control 8／reply 384／writer 1536，greedy；按调用类型绑定 |
| A 冻结 | handoff `649ed06d…`；事件合同 `39839a69…`；FREEZE `c837700c…`；policy `f48e705a…` |
| B 预运行回执／launch 配置候选 | `95a2a89d…`／`e2eae976…`（候选中研究者字段为空，launcher 拒绝启动） |
| 外层 launcher | 同一 HEAD 内 `project/scripts/need_aware/b_conditional_launch.py`，sha `6e1cee27…` |

私有包：`/opt/tokkio-data0/naa/20261129/agent_b/writer_pilot/package_v2/`（manifest、三份 plumbing 封存、B_VERIFY、REPLAY8.B、TAMPER、SANDBOX_CANARY、receipts／B_PRERUN_RECEIPT、launch／LAUNCH_CONFIG.CANDIDATE）。公开统计：[writer_pilot_b_20261130/](writer_pilot_b_20261130/)，均不含原文。

## 7. A 事件合同的对应（`A_WRITER_PILOT_EVENT_CONTRACT_FOR_B.json`）

- **A 回执 → 启动条件**：launcher 以 `handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json` 作为 A 的就绪文件。它必须满足：protocol `naa-a-writer-pilot-receipt-v1`、side `A`、`accepted: true`、`gpu_authorized: false`，并逐字等于以下 6 项：`execution_head`、`manifest_file_sha256`、`manifest_canonical_sha256`、`bundle_sha256`、`selection_freeze_sha256`、`policy_sha256`。任一不符即不启动。
- **B 封存事件**：运行结束后，launcher 原子写入 `handoff/B_WRITER_PILOT_SEALED_FOR_A.json`，protocol `naa-b-writer-pilot-sealed-v1`。包含 A 要求的 12 个字段，另加 `run_status`（finished／stopped／failed／failed_no_export）和 `stops`。运行停止或失败时同样写出，不会丢失。
- **导出内容**：
  - Writer：实际消息与原始输出、完整前态与后态、交付记录（source_id／order／hash）、请求和 token 身份、失败原因；
  - 回合：Controller 消息与原始动作、Generator 消息与回复、交付的状态文本和完整快照、B1 读取与 RS、recent 消息、两次调用各自的 token 与身份；
  - 成本：每次 attempt 的类型与请求、按类型统计的 token 和时间、加载／生成／teardown／其他会话内时间、CPU 计时、原始 ledger 的字节副本，以及 `RESOURCE_RECEIPT.json`（批准上限对照实际用量）。
- **CPU 演练**：
  - launcher 用合成的 A 回执和研究者记录 dry-run，全部条件通过（含 admit：manifest、bundle、上限、模型、干净 HEAD、运行环境、两份回执）；
  - 研究者字段为空的候选配置被拒绝（`refused_no_recorded_researcher_approval`）；
  - 用 plumbing 导出测试封存事件写入，12 个字段齐全。
  - 以上均未写入批准文件，也未启动任何作业。
- **A 的 8 个旧输出回归**：入口为 `writer_pilot_replay.py --a-cases`，规则见第 4 节。

## 8. 批准后的执行（批准前不做）

1. B 把研究者的批准记录写入 launch 配置（只填研究者字段，其余不变）。
2. 外层 launcher 启动一次：执行 HEAD `968f7e7c`，manifest 文件 `01c048bf`，导出命令 `state-v2-export`。
3. 由独立程序完成运行、导出和封存，并写出封存事件；B 运行 `state_v2_verify.py` 后交给 A。
4. 失败、停止和成本全部保留，不重跑。

## 9. 请 A 完成的事项

1. 对**本版本**做一次独立 CPU 验收：
   - `writer_pilot_replay.py --a-cases <old_outputs8.private.jsonl> --bundle <bundle> --manifest-dir <manifest>`；
   - 核对 `PILOT_BINDING.json`；
   - 用 A 自己的检查核对三份 plumbing 封存里的状态传递和 6 个回复位置的输入接线。
2. 出具 `handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json`（字段见第 7 节），只绑定执行 HEAD `968f7e7c` 和 manifest 文件 `01c048bf`，并在下方附上回执。
3. 如对预算上限（1,100 秒，或改为 3 次重试／1,000 秒）有意见，请写入回执，由研究者决定。

## A 回执

已完成本次有限 CPU 验收。A 接受上文唯一执行包 `968f7e7c3d46ab739198b350fc6d7a59847ffa83`／manifest 文件 `01c048bf89e832f50241718530c28409667486bf8bc845aa3f7ccf1ed0587948`。这份回执不授权 GPU；B 仍是唯一执行代码及 manifest 负责人。A 安全合入 B 交付，仅新增独立验收代码、证据及本节，没有修改 B 执行器、模型、三种 decode、20 个位置或评价合同。

- 实际交接：[A_WRITER_PILOT_RECEIPT_FOR_B.json](writer_pilot_a_20261130/A_WRITER_PILOT_RECEIPT_FOR_B.json)，本机 `/opt/tokkio-data0/naa/20261129/handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json`，SHA256 `eb734eb50c8d8f26815238992ba4fd9246f554466e7fdbc0669f80d6258b912c`。已直接调用冻结 launcher 的 `check_a_writer_pilot()`，收到零错误；未实例化或启动 launcher。
- 8 个真实旧输出在各自真实原前态上重放一次：**8/8 复现冻结转换与快照；新运行 wire 接受 0/8；声明的旧 wire 宿主兼容读取接受 5/8**。没有改输出、补人工状态或串接为“修复后轨迹”。见 [重放摘要](writer_pilot_a_20261130/REPLAY8.A.SUMMARY.json)。
- [三份 CPU 封存核验](writer_pilot_a_20261130/ACCEPTANCE.A.json)：echo 20 次／0 重试；none 20 次／0 重试、8 次解析失败继续；echo-retract 21 次／1 次注入重试，W38 调用失败后 W39 继续，19/20 逻辑位置完成。每份均有 6 条终局回复；模型调用完成与状态协议接受分别统计。
- A 逐字重建实际 Controller 与 Generator 消息，包括当时状态、同链本次新回复、实际读取的历史及 RS；重新分词、计算模型输入和逻辑请求身份，与真实 CPU ledger 比对。Writer 输入另与 A 冻结的 **67 条合法来源**核对。三条链顺序与实际前态连续，电影根保持 **0 条目、5 缺口**。没有把 hash 存在当成实际输入送达。
- active、unknown 和撤回由同一宿主渲染；协议接受不等于语义正确。撤回值不再出现在后续状态视图，但 echo-retract 有 2 个回合经 B1 读到其原来源，限制保留。电影链仍不能验证替换已经存入的 active 旧偏好；撤回链仍只覆盖两个连续历史块。
- [成本独立复算](writer_pilot_a_20261130/COST_CHECK.A.json)：请求身份计数、token、加载、会话时钟拆分、Writer 转换/持久化、状态及历史恢复均对齐；完整回合计时仍在封存内。重叠计时不能相加；CPU 替身的 `gpu_seconds` 字段不是实际 GPU 消耗；缺失首次可见内容时间仍为 unknown。
- 在原执行 HEAD 下运行两份相关测试，**35 项通过**。最初运行环境没有 pytest，转用已有 CPU 环境后通过，未修改执行环境。A 接线检查开发中的字段适配错误已修正，仅涉及 A 的读取代码。实际命令与普通失败记录见 [COMMANDS.A.json](writer_pilot_a_20261130/COMMANDS.A.json)。B 所述 286 项不冒充 A 重跑结果。

A 同意保留 B 的 **24 次尝试／4 次技术重试／1 次加载／1,100 GPU 秒**这一份候选，交研究者决定，不另建 1,000 秒版本。先前 1,000 秒只是 A 的建议。682／1,038 秒是使用既有吞吐测量的计划／满长度情景估计，**不是运行时间的数学保证**；实际硬上限仍为 1,100 秒。前 16 次技术 smoke 的失败停止规则保持原样，不能据本回执自动重跑。

后续只接收 `/opt/tokkio-data0/naa/20261129/handoff/B_WRITER_PILOT_SEALED_FOR_A.json`（`naa-b-writer-pilot-sealed-v1`）。[评价接收绑定](writer_pilot_a_20261130/EVALUATION_BINDING.A.json) SHA256 为 `33d29ad7ef76b5616f8a6266d041c96163cab67f6e659f25c0aea1bfdd8f45cb`；结果目录固定为 `/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1/seal-<完整 export summary SHA256>`，完成事件为 `A_WRITER_PILOT_EVALUATION_DONE.json`。不复用旧系统或状态实验事件。当前没有真实模型结果，也没有运行或声称运行 watcher；实际语义评价留待本包获批运行后，使用原冻结规则并保留 unknown。

审查者：Codex A，AI 辅助工程验收。未完成独立人类语义审查；原 12 组人评材料、所有旧评分和负结果保持不变。B 已披露读过 A 公开脚本内的评价要点；A 核对 Writer／Generator 源码自 `173c2364` 未变。本包继续属于已暴露开发诊断，不能解释为独立泛化或多臂因果收益。
