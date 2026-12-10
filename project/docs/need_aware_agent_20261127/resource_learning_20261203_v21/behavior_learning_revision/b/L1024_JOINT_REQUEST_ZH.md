# B：384→1024 有限长度修正的有界联合 GPU 申请
2026-12-04 JST | B（Claude）| 仅完成 CPU 准备；本文件是申请，不是批准

研究者原文已登记为 receipt：`agent_b/receipts/RESEARCHER_INSTRUCTION_RECORD.naa-v21-length1024.json`（verbatim sha256 2c0197b0…）。本决定替代此前在 384 条件下尚未执行的 T1/D2 安排；E1、D1-384 及全部历史结果与额度原样保留，不转移。

## 1. 执行身份
- 新执行 SHA **675ca0e3**，执行树为 `Metacom5_3-naa-v21-exec-l1024`（干净）。E1 与 D1-384 仍记在 009310c1 下。
- **训练核心未变**（`b/l1024_v1/CORE_UNCHANGED_PROOF.json`）：
  - `009310c1..675ca0e3` 之间，`src/metacom_pm/need_aware/{runtime,memory,agent}` 与 `naa_agent.py` 的差异为空。
  - 运行脚本中只有 `verify_fit_v21`、`cmd_verify_fit_v21`、`load_sealed_by_view` 和命令行入口有改动，其余都是新增函数。
  - 按 AST 逐函数比对，训练、推理、请求构造相关的 20 个函数全部未变（`cmd_train_reader`、`reader_cfg`、`train_admission`、`cmd_check_reader`、`runner_manifest`、`cmd_manifest_adapted`、`cmd_materialize_dev_natural` 等）。
  - 27B 后端 `semver_run.py` 只改了 `cmd_natural`，并新增 `h3_mode`。
- LoRA、LR、epochs、accumulation、seed、损失、`--plan v21` 均未变。
- 测试：483 项通过（B 的 NAA 与 need_aware 测试，加 A 的 admission 和 final_interface 测试）；semver 16 项通过。

## 2. 兼容变更（只为长度修正和 fit 核验）
| 变更 | 内容 |
|---|---|
| `materialize-length-recovery` | 从原始封存清单中，挑出 finish 为 length 的自然输出。<br>只把 `max_new_tokens` 从 384 改为 1024；messages、原生 input_ids、模型绑定与 revision、greedy、non-thinking、seed、其他解码参数逐项断言不变。<br>新请求有独立的 request_sha256 与 logical_id（arm 后缀 `:L1024`）。<br>`LENGTH_RECOVERY_MAP` 绑定原 384 请求与原输出的哈希。<br>物理调用上限等于请求数，不重试。 |
| `length-recovery-report` | 运行后逐条记录新旧输出的前缀关系：新输出是否以旧输出开头、公共前缀长度，以及停止原因和 token 数。按实际观察记录，不假定是续写。 |
| `semver_run natural` | 新增 27B 长度恢复协议：上限 1024，每条恰好一次尝试，传输错误记为失败、不重试。<br>启动前检查 `max_model_len` ≥ 最长输入 + 1024。<br>原 384 H3 模式不变；两种协议不能混在同一文件。 |
| `verify-fit-v21` | 准入分两类，分别核验：<br>• `human`：必须是实际人工导出（`naa-mixed-human-review-v1`）；<br>• `ai`：必须是声明为 AI 的导出（`naa-mixed-ai-review-v1`，`reviewer_kind=AI`），且 `human_judgement=false`、带明确来源依据。<br>两类不能互相冒充。<br>长度恢复目标（`target_origin=length_recovery_1024`）只能匹配它自己封存的 1024 输出，并绑定被恢复的 384 请求；384 原始目标永远不会匹配恢复输出。<br>其余原有检查不变：8 个修订的重放、135 条辅助行、7 条 support、owner 来自冻结视图、每视图一个目标。 |

## 3. 固定请求（CPU 实测）
| 段 | 请求 | 身份 |
|---|---|---|
| L1 9B | **50** 条：GUIDANCE 38（H0 11 / H1 12 / H2 15）+ E1 12（H0 5 / H2 7）；输入 p50 615、最长 1,187 token | requests 0d6ff5ae…；清单上限 3,100 s / 50 次 |
| L2 27B | **20** 条 H3 截断（与 H2 消息相同）；输入 p50 746、最长 1,187 token | requests b34f69a5…；协议 `naa-v21-length-recovery-h3-requests-v1` |
| D1-1024 | 104 个视图，208 条逻辑请求、104 次物理调用；与 D1-384 相比，消息、input_ids、除 `max_new_tokens` 外的解码参数 208/208 相同 | requests f95a6cf5…；清单上限 2,800 s / 104 次 |
| D2-1024 | T1 完成后，在 D1-1024 的 base 清单上用 `manifest-adapted --methods G1` 生成：同一 input_ids、同一解码，只换成合并后的 adapter | 待生成 |

另外 217 条正常结束的回复不重新生成，也不设第二个长度上限。

**27B 能安全容纳 1024**：最长输入 1,187 加 1,024 共 2,211，远小于 `max_model_len` 12,288。vLLM 按 0.92 比例预分配显存，与输出上限无关，实测峰值 44.4 GiB。4 路并发约需 2.2k×4 的 KV，余量充足。

## 4. 预算（依据实测，不沿用 384 的估算）
实测依据：
- **9B**：GUIDANCE、E1、D1 三个账本共 343 次调用。解码中位数 21.4 tok/s，最慢 17.9；首次调用的首 token 延迟最长 34 s；加载 30–39 s；会话固定开销约 25 s。
- **27B**：h3 账本，48 次调用、4 路并发。单请求 19.9 tok/s（最慢 15.7）；总吞吐约 77 tok/s；缓存加载 84 s，冷启动 264 s。
- **期望值的假设**：一条 384 截断输出改为 1024 后，平均长度取 704 token（384 与 1024 的中点）。greedy 下已自然结束的回复会原样重复。

| 段 | 调用/步 | 期望 s | 最坏 s | **建议硬上限 s** | 最坏值的依据 |
|---|---|---|---|---|---|
| L1 9B | 50 | 1,751 | 2,973 | **3,100** | 每条都写满 1024，且按最慢 17.9 tok/s |
| L2 27B | 20 | 287 | 620 | **800** | 写满 1024，最慢单流速度 × 4 路，冷启动加载 |
| D1-1024 G0 | 104 | 1,478 | 2,057（greedy 重复）；物理最坏 6,079 | **2,800** | 87 条原样结束；17 条写满 1024；另留 10 条可能分叉而写满 1024 的余量 |
| T1 G1 | 最终 fit | 约 423–489 | ≤ 2,516 | **按冻结 fit 的最坏值取整，≤ 2,600** | 原规则：最坏 = 1.25 × 上界 + 300 |
| D2-1024 G1 | 104 | 1,784 | 6,109 | **6,300** | G1 的回复长度未知，按 104 条都写满 1024 计 |
| 合计 | | 约 5,700 | | **15,600** | |

- **T1**：若 77 个候选视图全部准入、自然目标都写满 1024，则为 219 行、28 步，每次训练 447,672 token，最坏 2,516 s。因此此前 2,500 s 的建议不够，**实际最多需要 2,600 s**。若按期望长度，则为 343,248 token，最坏 2,187 s，取整 2,200 s。最终上限按冻结 fit 计算，不改 epochs，不截短训练。最长序列不超过 1,187 + 1,024 加模板 token，远低于 8k 烟测的 8,330 token（预留 24.9 GiB）。
- **烟测**：fit 行数 ≥145 时计划步数 ≥20，训练器在真实运行的第 20 步评估技术烟测；不复制数据。
- 规则：
  - 每段单独绑定自己的身份和批准，串行执行，独占 GPU。
  - 一次尝试，不重试。
  - 触及硬上限即停止，未完成的调用记为 NOT_EXECUTED，不冒称完成。
  - 未用完的额度不转移。

## 5. 顺序
1. **L1 → L2**：封存为 `B_V21_L1024_SEALED/{l1,l2}`，附长度恢复报告，交 A 核验恢复输出。
2. **D1-1024**：可以紧接着运行，结果由 B 持有，fit 冻结前不交 A。
3. **A 最终 fit**：A 完成核验（AI 准入或人工准入）后编译；B 依次运行 `verify-fit-v21` 与 `check-reader --plan v21`，写出冻结记录，释放 D1-384 与 D1-1024。
4. **T1** → **D2-1024** → 封存，交 A 做 G0-1024 与 G1-1024 的匹配评价。G0-384 只作历史参照，不作为主要比较。

不在本申请内：G2、旧 500 条、旧 1700 修复线、新模型下载、付费 API、外部上传、正式测试，以及其他实验或训练框架。
