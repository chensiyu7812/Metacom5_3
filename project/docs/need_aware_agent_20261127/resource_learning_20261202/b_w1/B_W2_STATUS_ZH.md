# B 第二批：Ddiag 推进、外部参照核查（CPU）

2026-12-02 JST | B（Claude）| 代码 `6b4deb9f` | 依据：研究者“优先复用已有语义理解与记忆利用研究”决定稿 | 未使用 GPU，未下载模型

## 1. 500 题 Ddiag：CPU 部分已在运行（不等训练数据）

- **输入**：A 冻结的 `runtime_dev.jsonl`，sha256 `b2634c40…`，共 800 题 = Ddiag 500 + Dselect 300；Ddiag 中 train 来源 458 题、val 来源 42 题。
- **store 与 BGE 向量**：800 题已建完，用时 310 s。
- **E0 候选**：冻结的 CPU fp32 重排器，即 S0 的定义本身。后台任务 `agent_b/ddiag_v1/JOB_CPU_SUPPLY.sh` 正在运行，先做 Ddiag。实测两个分片各单题约 133 s，总吞吐与单进程相同（约 66 s/题）。预计 Ddiag 约 9 h，Dselect 另需约 5.5 h，完成时写 `SUPPLY_DONE.json`。
- **不依赖 E0 的臂**：已为两个模型生成 N/O/B1 各 500、C/Cn 各 448 的请求（4,792 条）。与 A 的诊断输入逐条对比：N 500、O 500、Direct 448 完全一致；**Cn 448 中 37 条不同**。

**Cn 的 37 条差异是 A/B 定义不一致，需要 A 确认：**

- B 沿用 WP3 打包规则，逐个单元累加估算 token，上限 8,192。A 只对 Cn 另加了一步：按整块渲染文本重新计数，超过 8,192 就从尾部删整段背景对话。
- 实测按 WP3 规则打出的包，整块渲染计数超过 8,192 的情况：B1 为 65/500 个包（最多超 25 token），Cn 为 37/448 个包（最多超 23 token）。
- A 的规则只修剪了 Cn，每题删去 1–7 个原始轮次；B1/E0 仍按估算上限保留超出部分。这样 C→Cn 与 E0/B1 的长度口径不一致。
- **B 的建议**：所有臂统一使用 WP3 原规则（方案 §6.1 写明“保留原始协议身份”）。超出部分最多 25 token，远在 12,000 输入上限之内。如果 A 坚持按整块计数，就应该对所有臂一起修剪，并作为一个新版本，而不是只改 Cn。

## 2. PersonaMem 作者的 Qwen3-4B-PersonaMem-SFT（只读核查，未下载）

| 项目 | 实测 |
|---|---|
| 仓库 | `bowen-upenn/Qwen3-4B-PersonaMem-SFT` @ `23bef229`，公开、未设门槛 |
| 规模 | Qwen3ForCausalLM，4.41B 参数，bf16，2 个 safetensors 分片，共 8.84 GB；transformers 4.53.1 导出（本机 5.17 支持 Qwen3） |
| 许可 | **模型卡片没有声明许可证**（README 只有一行 datasets 字段）；基座 Qwen3-4B-Instruct-2507 为 Apache-2.0；PersonaMem-v2 的 GitHub 仓库也未声明许可证 |
| 训练方式 | 官方仓库 `verl_custom/scripts/run_qwen3_4b_sft.sh`：基座 Qwen3-4B-Instruct-2507，lr 1e-5，4 个 epoch，max_length 40,960；上传的是 global_step_400 |
| 训练数据 | `data_preprocess_rft.py` 读取 `data/benchmark/text/train.csv` 与 `val.csv`，SFT 在 train 上训练、在 val 上验证 |
| **污染** | Ddiag 有 458/500 题、Dselect 有 281/300 题来自 PersonaMem-v2 train，**这个模型可能在训练中见过原题和正确答案**。在 Ddiag/Dselect 上只能作为受污染的参照；干净的比较只能放在官方 benchmark split（正式集，开封前不可用），以及 Ddiag/Dselect 中来自 val 的 42+19 题（val 曾用于训练期的选点，属弱污染） |
| 原生协议 | 整段长历史（约 32k）放在上下文中；generation_config 默认采样（温度 0.7）。放进我们 8k 证据、贪心、64-token 的协议属于修改后的条件，需要单独标注 |

## 3. MemAdapter：确认对应论文为 arXiv 2610.05162

- **选定理由**：这是检索之后、无需训练的三次调用提示方法。官方 README 规定每个单元冻结一份检索记录，所有方法共用，正好就是“固定同证据”的对照。另一篇同名论文（arXiv 2602.08369）会替换检索步骤并需要训练，不符合同证据条件，不采用。
- **官方代码**：`DEEP-JLU/MemAdapter` @ `6b517dc9`，存在、**未声明许可证**。因此只放在私有目录 `agent_b/external/MemAdapter-6b517dc9` 中按提交固定，不纳入我们的仓库。
- **官方本地执行方式**：Qwen3-8B，4-bit NF4（需要 bitsandbytes 和 accelerate，本机运行环境均未安装），贪心解码，关闭 thinking，JSON 阶段输出上限 4,096，每阶段最多重试 3 次；只评测过 MemSyco-Bench、MemTrapBench、PersistBench，使用 top-10 记忆（PersistBench 为 4–16 条）。
- **官方缺失文件**：`stage3-only` 消融需要的 `stage3_only_direct_generation.txt` 在该提交中不存在，所以官方“只跑第 3 阶段”的直接基线无法运行。
- **B 已完成的桥接**（`agent/memadapter_bridge.py`）：官方 prompt、拆分与渲染、记忆规范化、JSON 解析和两个阶段校验器全部直接导入并核对文件 sha256；只把模型调用换成我们的 G0（Qwen35 bf16，贪心，同一个 runner）。贪心解码下重试只会得到相同输出，因此每阶段只调用 1 次，解析或校验失败计为方法失败。
- **对照臂**：在同一份冻结的 top-10 记忆上比较
  - M0：G0 使用我们的 WP3 渲染；
  - MA：MemAdapter 三阶段，最终答案仍走 64-token 短答协议。
- **在 WP3 接线集（140 题）上实测输入**：M0 p50 2,061 token；MA 第 1 阶段 p50 3,445 token。若改用约 40 条记忆的 8k 包，部分题会超过证据上限，第 1 阶段输出也会超过 4,096。所以这个方法只在官方的 top-k 规模下成立。
- **成本**：第 1 阶段要为每条记忆输出一张卡片，输出长度尚未实测。按 Qwen 实测解码约 21 tok/s，单题三阶段约 3 分钟（**仅为估计**）。必须先跑 5 题烟测，再决定样本量。

## 4. 需要研究者批准的 GPU / 下载项

| 项目 | 内容 | 上限 |
|---|---|---|
| ① GPU 批量重排实测（已提交） | 140 题 × 4 种配置，S0 和合并 LoRA 的 S1/S2 路径 | 2,400 GPU s |
| ② Ddiag 正式运行 | E0 供给完成后，生成完整 manifest，按实测 token 数提交确切预算。历史账本估计：Qwen 计划约 3,774 s / 最坏约 5,605 s；G0e 计划约 8,624 s / 最坏约 23,972 s | E0 完成后提交 |
| ③ PersonaMem-SFT 下载 | 8.84 GB 写入数据盘（剩余 186 GB）；只用于评测，不再分发 | 只占磁盘，不占 GPU |
| ④ MemAdapter 烟测 | 5 个 Ddiag 题，M0 加三阶段，实测输出长度与失败率 | 1,500 GPU s |

格式通过率不代表语义能力；重排器的语义理解能力也只看对照结果，不作预设。
