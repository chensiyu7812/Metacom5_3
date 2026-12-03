# B：GUIDANCE_READY（PR #69 修订）
2026-12-03 JST | B（Claude）| 仅 CPU 准备；本文件含一次有界 GPU 申请，不是批准

## 1. 采用与停止
- 研究者采用 PR #69 fc76a0ee（原文记录 `agent_b/receipts/RESEARCHER_INSTRUCTION_RECORD.naa-v21-behavior-adoption.json`，verbatim sha256 78ebcce3…）。
- 旧 1700 语义修复线停止：不跑剩余 60 条校准与阶段 2；stage1 账本 1,856.9/8,000 GPU 秒原样保留，剩余额度不转移（`semver/STOPPED_BY_PR69.json`）。旧 RefChecker/MiniCheck/J/R 结果只作历史证据。
- 旧 500 行不默认两臂完整训练；`train_v1/TRAIN_QUEUE.sh` 仍处于 decision-7 暂停状态，未改动。

## 2. 共同执行 SHA
- 分支 `work/naa-v21-b-20261203`：169bab51（B 接线）→ 73423358（非破坏性合并 fc76a0ee；它已包含 PR68 7f7f52d9，自 4e275662 以来两侧没有共同改动的文件，B 接线文件零差异）→ **5e4d0b38（共同执行 SHA，本次接线）**。
- 干净执行树：`/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-v21-exec-guidance1` @5e4d0b38，无 untracked 文件，也无 ignored 可执行文件。
- 测试：新增 12 项；NAA 186 项与 semver 15 项全部通过。reader 的 R0/R1/R* 字节自 169bab51 起未变，A 的 PR68 渲染无需重做；A 编译脚本绑定的 B_SHA 需改为 5e4d0b38，并复验一次。

## 3. H0/H1/H2/H3 接线（复用，不新建系统）
- `agent/guidance.py`：A 的视图经 `behavior.natural_messages('U0')` 和 `memory.reader` 渲染，与 A 的 PR68 编译器使用同一渲染路径。
  - H0：R1 正常输入。没有真实元数据时，与 R0 字节一致。
  - H1：在 H0 证据轮后追加 R* 状态注记。没有注记的视图记 N/A，并计入固定分母。注记中出现 Ignore/Bound/Control 等适用性标签会被拒绝。
  - H2：在 H1（无注记时为 H0）证据轮后再追加一段离线行为指导（must/may/must not/unknown）。只能引用实际交付的记录，不得包含参考回复、选项字母或 gold 措辞，且至少含一条 must 或 must not。
  - H3：与 H2 完全相同的 messages。27B 与 Qwen35 的 tokenizer.json 和 chat_template 字节一致，因此原生 ids 也相同。
  - 不变量（程序断言）：各条件只有证据轮不同，且只以后缀追加；system、当前轮和请求逐字节相同。完整证据先渲染，raw 与 meta 都必须 ≤8,192，超出则全条件 N/A，绝不截断。指导段超过 512 个原生 token 时，H2/H3 预先标为 N/A。全输入 ≤12,000。解码一律为 greedy、seed 0、非思考、384 新 token。
- `resource_learning_run.py materialize-guidance`：生成 W3 runner 清单（Qwen35 H0/H1/H2），可选生成 H3 请求，并写出 `NORMAL_INPUTS.private.jsonl`（每个视图的 R0/R1 学生输入及 sha）。之后的 fit 只能从这些正常输入重建。
- `materialize-preflight`：A 固定的 preflight40 G0 调用按 as_given 原样使用（校验 A 的 messages sha），另为每个 raw 行为锚点加一条无记忆对照：同一 system、请求和选项，记录轮替换为 reader 的空块。
- `semver_run.py natural`：H3 复用现有 27B GPTQ-Int4/vLLM 隔离后端（守护、独占锁、字节核验、GPU 采样），不调用 E/P/J/M/R。它使用独立批准协议 `naa-v21-guidance-h3-approval-v1`，没有批准时在任何锁或设备操作之前拒绝。
- 训练侧：`refuse_rstar` 现会拒绝任何含 R* 或离线指导头的训练/探针输入。训练核心与 `--plan v21` 数值配置不变。
- 自然回复的烟测沿用 naa_system 先例：384 token 的长度截断属于观测结果，不算技术失败（smoke_max_length_stops=16）；空输出或无效输出仍判为烟测失败。

## 4. 48 视图：输入合同与当前状态
- 合同：`GUIDANCE_VIEWS_CONTRACT.json`（naa-v21-guidance-views-v1）。记录格式沿用 A 的 PR68 `unit()`，另加 state_notes、guidance 和 provenance。
- 状态：**A 尚未交付 48 视图**，`guidance48_v1` 清单尚未生成。A 交付后，B 运行一次 `materialize-guidance --expect-views 48 --h3 --gpu-seconds 4000`，按实际 token 重算，若超出本申请上限则先报告，不运行。
- 接线验证：用 PR68 fit 侧 18 个真实组（6 个 MemCalib、6 个 T/S 双侧）构造 PLUMBING 视图（占位注记，从不送模型）。R0/R1 与 A 的 messages_by_representation 18/18 字节一致，runner plumbing 48/48 通过。
- 需研究者知悉（A 侧，仅提一次）：现有 MemCalib 只有 10 个 fit 源，3,305 个在 Cconfirm source reserve。28 个 MemCalib 视图需要按 §5 有限预分配，并由研究者明确允许；B 只做 owner/family 拒绝检查。

## 5. Preflight40 与无记忆对照（已就绪）
- `b/preflight_v1`：清单 sha **0a28b88c…**，请求 sha 5cacf1aa…，A 固定 40 组（I/T/S/U 各 10）。
- 400 条 A 固定 G0 调用：raw/meta × behavior/state 各 80，rstar × behavior/state 各 40（T/S 组）。另加无记忆行为对照 80 条。共 480 条物理唯一调用，输入最长 505 token，输出上限 64。
- B 不读 Cdev gold。天花板与记忆依赖由 A 在导出结果上计分。

## 6. 有界运行申请（一次）
| 段 | 调用 | 输出上限 | 计划 s | 最坏 s | 申请上限 s | 物理上限 |
|---|---|---|---|---|---|---|
| Qwen35 preflight40 + 无记忆 | 480 | 64 | 325 | 1,881 | **2,000** | 496 |
| Qwen35 H0/H1/H2（48 视图） | ≤144 | 384 | ≤2,883 | 3,227 | **4,000** | 148 |
| 27B H3（可选，单独批准） | ≤48 | 384 | 730 | 1,371 | **1,800** | 96 次尝试 |

- 依据（`GUIDANCE_BUDGET.json`）：
  - Qwen35 HF 解码 p50 21.4 tok/s，最低 20.2（4 个账本，共 1,533 次长输出）。8–10k 输入的 TTFT p50/p95 为 1.59/1.66 s。384 token 每条 p50 17.9 s。加载 38–51 s。9.2k 输入峰值 reserved 20.0 GiB。
  - 短答类比 Ddiag Qwen diag:N：0.30 s/次（全口径 0.55 s），0 截断。
  - 27B 来自 semver 账本：缓存后加载 78–120 s，冷启动 264 s；单流 19.5–21.3 tok/s，并发下每请求 4.6–8.8 tok/s；峰值 45.9 GiB。按 np=4、max_model_len 12,288 计，KV 足够。
- 计划值按全部 8k 输入、全部打满 384 token 估算，属于上界；实际输入在生成清单时重算。H1 的 N/A 行不耗 GPU。
- 顺序：preflight → H0/H1/H2 →（若批准）H3。在独占锁下串行执行，不与任何 GPU 任务并行。每段只有存在自己的批准文件才运行。
- 不在本申请内：训练、G1/G2、7,440 次完整 Cdev 调用、旧 500 行两臂训练、下载、付费、上传、正式测试。

## 7. 批准后
1. 将研究者原文登记为 receipt，再运行 `b/gpu/make_guidance_approvals.py <record> <quote> 2000 4000 [1800]`。它会绑定 5e4d0b38 和各清单 sha，且永不覆盖已有批准；已在副本上用现有 `authorize()` 和 `h3_approval_check` 验证可以准入。
2. 运行 `b/gpu/GUIDANCE_QUEUE.sh` 一次。固定请求，不改提示，失败、未执行和截断全部保留。之后导出，用 `run_report.py` 写成本报告，`seal_guidance.py` 只读封存到 `handoff/B_V21_GUIDANCE_SEALED` 交 A。不依据部分成绩调整任何东西。
3. 之后由 A 盲评，研究者决定 fit。B 只复用 check-reader、train-reader、reader-probe 和 manifest-adapted（`--plan v21`）做匹配的 G1/G2；学生输入只用 `NORMAL_INPUTS`，绝不含 H1/H2/H3 或 R*。
