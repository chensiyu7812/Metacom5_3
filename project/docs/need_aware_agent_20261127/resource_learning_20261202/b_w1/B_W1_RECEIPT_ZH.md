# B 第一批实施回执（PR #55 W1，CPU）

2026-12-02 JST | B（Claude）| 方案 a8852ac1（研究者已采用，仅授权 CPU 准备）| 代码 `e7cc049a` | 未使用 GPU、未训练、未付费、未开封正式集

这是实施回执，不是新方案。所有数字来自本机实测或历史账本，私有文件只在 B 私有目录 `/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/`。

## 1. 共同执行树

- a8852ac1 的代码 = B 实际执行 d9da8c52 去掉 WP2 在线 R2A（`r2a.py`、`rc_wp2_b.py` 及其测试）和 runner 的 `consecutive_start`（可选参数，默认关闭）。其余文件逐字相同（`git diff --stat`：4 个文件，删除 2,065 行）。
- 方案已停止在线 R2A，因此没有需要 cherry-pick 的内容。B 分支 `work/naa-resource-learning-b-20261202` 从 a8852ac1 建立，只新增 B 层。等 A 的数据/评价模块合入、双方签署联合配置后，再固定唯一共同 SHA。

## 2. 新增内容：复用旧代码，只加一个薄层

| 文件 | 内容 | 复用 |
|---|---|---|
| `agent/resource_learning.py` | `provide()`→SourceBundle、`render()`（短答 MCQ / 自然回复）、`trace()`。arm id 分为 `diag:*` 与 `method:*` 两个命名空间，`diag:C` 和 `method:C` 不会混用 | WP3 `select/pack_windows/with_background`、W4 `mcq_messages`（N/O）、`behavior.build`（训练输入） |
| `runtime/selector_training.py` | S1/S2：分数 = z_yes−z_no（与 E0 同一尺度）；条目为 (x,w+,w−)；翻转组的两个条目放在同一步；组项 softplus(0.5−(m_a+m_b)/2) 直接用已算出的分数，**不需要额外 forward**，S1/S2 计算量完全相同 | E0 官方提示词与截断、LoRA、TrainGuard |
| `runtime/training.py`（只追加） | `train_reader` G1/G2：2 epoch，每个 epoch 的组顺序固定且两臂相同，warmup 取 5%，配对项按“有效对数”求均值。G1 也执行负例 forward，只是系数为 0。另加 `validate_fit_rows`、`validate_reader_comparison` | `_reply_logp`、`native_encoder`、`encode_reply`、`evaluate_smoke`。`train_reply`（U2/U3）不改 |
| `scripts/need_aware/resource_learning_run.py` | `inventory / estimate / prepare-stores / materialize / plumbing-reader / check-reader / check-selector / train-reader / train-selector`；两个训练命令没有 `naa-rl-train-approval-v1` 时，在取锁和访问设备之前就拒绝 | `naa_wp3 supply`（原样使用）、runner 请求格式 `requests.make` |

两处 B 的实现选择（方案未写明，已在配置草稿中标注）：
- S1 基础 pairwise 采用 RankNet `softplus(−Δ)`。
- S0 直接使用 E0 缓存中的原排序。原因：缓存分数取整到 6 位后会出现并列，若重新排序，140 题中有 6 题的打包结果会和 W3 不同。

## 3. 实测核验

- **CPU 回归**：89/89 通过。范围包括新测试 11 项，以及 WP3 供给、WP4 后端、agent、runtime、reply、W4 修订、v11。
- **接线等价**：用 140 个已暴露的 WP3 confirm 题跑新的 `materialize`，所有可比请求与历史 W3 manifest `be1a4b97` 的 `request_sha256` 逐字节一致：Qwen B1 140、E0 140、C 131、Cn 131；G0e C 55；不可评估集合也一致。这只是接线检查，不作为 Ddiag。
- **训练长度**（80 个训练侧合法 owner，回复用 PLUMBING 占位，不用于训练）：
  - 证据按 8192 打包：训练序列 p50 8,402，**80/80 超过 `initial_max_train_sequence=4096`**。方案禁止截断，因此全部拒绝。
  - 证据按 3400 打包：p50 3,612，0 条超限。

## 4. 设备与预算（实测，非批准申请）

**设备**：A6000 48 GiB 与 A4500 20 GiB 均空闲；根盘剩余 28 GB，数据盘剩余 186 GB；24 核，135 GB 内存；运行环境 torch 2.7.1+cu128、transformers 5.17。Qwen35 与 G0e 的小文件 sha 全部一致，大权重由 runner 在运行时校验。读者 LoRA 为 40 个模块、覆盖 32 层、r8 下 3.47M 参数；重排器为 Qwen3 28 层，q/v 共 56 个模块、1.15M 参数。

**估算依据**：W3 账本（1,377 次调用）和 W4-0 账本（1,360 次）按臂统计的单次时间；WP2 prefill 5,298 tok/s；E0 缓存中 380 题的 CPU 重排时间。

| 阶段 | 调用 | 计划 s | 最坏 s |
|---|---:|---:|---:|
| T1 Ddiag Qwen | 2,800 | 3,774 | 5,605 |
| T1 Ddiag G0e | 2,800 | 8,624 | 23,972 |
| 匹配干扰 Qwen / G0e（3 类×200 组×2 臂） | 1,200 / 1,200 | 2,433 / 5,783 | 2,958 / 7,662 |
| Dselect 7 臂 Qwen | 2,100 | 4,663 | 7,237 |
| 正式 A/E/B/D 4×5000 Qwen | 20,000 | 35,650 | 48,135 |
| 读者训练，每臂（2 epoch，3000 正例 + 1600 负例） | — | 4.8 h（平均 2.5k token）/ 6.8 h（3.5k）/ 12.5 h（6.5k） | 由 20 步 smoke 实测 |
| E0 CPU 重排（p50） | — | Ddiag 9.8 h；Dselect 5.9 h；正式 98 h；fit 约 51 h | — |

## 5. 需要在联合配置中一次决定的事项（均在方案范围内）

1. **训练序列上限**（12-02 研究者已决定：生效上限 12,000，4,096 只作旧诊断对照；见 B_W1_SUPPLEMENT_ZH.md）：保持 4096，则训练证据须 ≤ 约 3,400 token，比评价时的 8k 包短（方案 §7.2 已预见）；或批准 ≤ 8.5k，与评价同长度，显存由 20 步 smoke 确认，训练时间约翻倍。
2. **E0 重排是 CPU 瓶颈**：正式 5000 题约 98 h CPU。方案 §11 允许“获准独立 GPU 重排缓存”，可选方案是使用空闲的 A4500。这需要批准，并先做 S0 等价核验。
3. **选择器 target modules**：提议 q_proj,v_proj，需在联合配置中固定后才启用 S1/S2 的 GPU 训练（当前 CLI 拒绝执行）。

## 6. 下一步

- A 导出 `runtime_dev / direct / explicit / train_fit / selector_fit / forbidden_owners`，合同见 `B_RL_W1_INTERFACE_FOR_A.json`。
- B 收到后执行：`prepare-stores` → `naa_wp3 supply`（CPU）→ `materialize` → 用 50 条代表性请求形成实测预算 → 写入联合配置 → 由研究者一次批准。
- 在此之前不占用 GPU。
