# B 对研究者第六号决定的执行回执（进行中）

2026-12-03 JST | B（Claude）| 代码 `c62052b9`（训练执行树 `Metacom5_3-naa-rl-exec-train1`，干净）| 决定已逐字记录（sha256 543f3e17…）

## 1. Ddiag：按原批准继续运行，没有中断或修改

- Qwen35 会话正在运行。截至 00:45 JST，已完成 1,588/2,896，平均每次调用约 1.3 s，预计约 3,770 s，单模型上限为 5,000 s。没有失败或停止记录。
- G0e 会话在 Qwen 结束后自动开始，全部预计 03:40 JST 前后完成。

## 2. 177 条 G1/Gclean 匹配数据：B 独立核对，全部通过

| 项目 | 结果 |
|---|---|
| check-reader（B 代码，上限 12,000） | 两侧都编码 177/177 条，拒绝 0 条。149 条由 B 渲染，与 A 的 messages 逐字节一致 |
| 训练 token（2 epoch） | G1 1,980,196，Gclean 223,168，与 A 报告一致 |
| 序列长度 | G1 p50 8,263 / max 8,468；Gclean p50 631 / max 1,340 |
| 配对（`validate_clean_pairing`） | 177 行，其中证据不同 115 行、完全相同 62 行；任务、目标、组、owner、来源类型都相同 |
| 匹配（新增 `check-matched`） | 带种子的 epoch 顺序相同（`08ed9372…`），步数计划相同（12 步/epoch，共 24 步，warmup 2），训练配置 sha 相同（`57c5b876…`），所以学习率曲线也相同 |
| 初始化 | 两侧都从原始基座加同一种子的 LoRA 初始化开始。`train-reader` 只为完整的正式训练写推理身份，SMOKE_ONLY 权重没有身份，无法被任何评测 manifest 绑定 |
| 隔离 | 177 行的 owner 和 family 与 census_v4 的 diag/select/tune 交集为 0，与 Ddiag/Dselect 的 owner 交集也为 0 |

**隔离名单需要 A 确认**：旧的 `handoff_v2/forbidden_owners.txt` 有 704 个 owner，也就是 census_v4 中所有非 fit 的 owner（早期只用 fit 的合同），它会拒绝第一行（pm2:434）。`reuse_release_v2` 的名单（126 个 owner 加 family）完整覆盖 diag/select/tune。B 用后者核对，并另外直接按 split 核对了一遍。已请 A 在全量交付中写明当前有效的隔离名单。

**177 条训练预算（仅在全量编译明确受阻时作为有限先导）**：
- 计算方法：烟测实测 1,483.9 tok/s，加上加载和首步开销；最坏时长 = 1.25 × 计划 + 300 s。
- G1：计划 1,542 s，最坏 2,227 s，建议上限 2,300 s。
- Gclean：计划 358 s，最坏 747 s，建议上限 800 s。
- 合计上限 3,100 s。
- G1 最长序列比烟测长 138 token（8,468 对 8,330），显存预计增加不到 1 GiB（烟测实测 24.9 GiB，上限 46 GiB）。

## 3. 全量训练数据：等 A 的全量 CPU 编译

- A 的编译在 00:18 JST 开始，CPU 硬上限 3 h。完成后，B 用同样的 `check-reader` 和 `check-matched` 核对，并按真实行数和长度提交确切预算。
- 按 first500 的比例粗估（不作为申请）：
  - 主样本约 1,420 条，补充不超过 20%，合计约 1,775 行；
  - G1 计划约 13,600 s，Gclean 约 1,700 s。
- 按决定第 3 条：Ddiag 结束时如果全量数据已就绪，就直接申请全量 G1/Gclean 匹配训练，不做 177 条先导。

## 4. 训练后的 Dselect 同证据比较：已准备

- **G0 基础请求**（`dselect_v1/manifest_g0`）：Qwen35 × N/C/Cn/B1/E0，使用完整渲染规则。
  - ready 共 1,438 条：N、B1、E0 各 300 条，C、Cn 各 269 条；C/Cn 各有 31 条不可评估。
  - 输入 p50：N 460、C 883、E0 6,560、B1 8,568、Cn 8,586。
- **新增 `manifest-adapted`**：沿用 W4-E 规则，把 G1/Gclean adapter 绑定到与 G0 逐字节相同的输入上。
  - 只接受完整的正式训练 adapter；
  - 用 `validate_matched_comparison` 核对基座、初始化、配置、实际步数和学习率曲线；
  - 不可评估行也保留，三个生成器共用同一分母。
- **预算参考**：按 Ddiag 中 Qwen 各臂的实测耗时（N 0.55、B1 1.99、E0 1.67、C 0.51、Cn 1.97 s/次），每个生成器约 2,000 s，三个合计约 6,000 s，建议上限 8,000 s。Qwen 会话结束后用完整账本更新。

## 5. 训练执行准备（未运行）

- `train_v1/TRAIN_QUEUE.sh`：
  - 检查 Ddiag 已结束；
  - 先训练 G1，再训练 Gclean，每侧有独立的批准和输出目录；
  - 结束后在 CPU 上运行 `validate_matched_comparison`。
- `train_v1/make_train_approvals.py`：拿到研究者批准后才写批准文件，绑定执行树 HEAD、数据 sha、配置 sha、步数、运行环境 sha、基座 sha 和上限。
- 本轮没有启动 G2、MemCalib 或 Selector 训练，正式测试没有开封。
