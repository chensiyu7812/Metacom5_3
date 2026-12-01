# RC-WP1 联合运行申请（唯一一份）

**申请对象**：RC-WP1 探索性能力诊断 `RC-WP1-exploratory-v2`，检验真实外部信息（Memory）、Support Skill 与 Generator 的理解和实际利用。主方案 PR #49 `3d5652e3` 与补充 v2 不变；不包括 WP2 方法比较、LoRA、PPO、新 Writer 或其他架构扩展。
**状态：可提交，尚未获准运行。** A 已对同一提议包签收回执，字段与提议包逐项一致（第 5 节）。研究者只需批准一次（第 1 节）；在此之前不会加载任何模型。
**研究者阅读入口**：A 的唯一审核包 `/opt/tokkio-data0/naa/20261201/rc_wp0_a/closeout_v1/JOINT_REVIEW_PACKAGE_ZH.md`，包含三份技能的中文全文、原文依据、形成过程、用途与反例。本文件是该包的运行部分。

## 1. 请研究者一次批准的三件事
1. **三份技能的具体版本与用途**：用于私有、非商业、非临床的 RC-WP1 v2 有限探索性对照，以 S2 MethodView 的形式提供给 Generator。

| 技能（版本 `review-v2`） | 中文内容 | 用于 | G 实际看到的英文块 |
|---|---|---|---|
| `draft:tip35-information-and-small-plan-v1` 信息交换与条件式小计划 | A 审核包 `methods/INFORMATION_ZH.md` | 6 组 / 12 个 joint 位置 | 460 tokens，内容摘要 `a243730d…` |
| `draft:nhs-practical-problem-solving-v1` 可控问题、选项、行动与复盘 | `methods/PROBLEM_ZH.md` | 5 组 / 10 个 joint 位置 | 446 tokens，`92d844c7…` |
| `draft:who-dwm-everyday-grounding-v2` 自愿日常注意练习（不含呼吸程序） | `methods/ATTENTION_ZH.md` | 1 组（g13）/ 2 个 joint 位置 | 506 tokens，`8595d849…` |

   上表的 token 数只是**方法正文**，不含固定的技能标题和整条请求；完整请求的原生 token 数见第 2 节表格和请求索引。三份目前都是 Draft，各有一份 AI 来源忠实性复核（如实标记为 AI）。确认之后进入"探索性候选"，**不是**人工审核或专业认证。G 实际看到的英文全文见 `/opt/tokkio-data0/naa/20261129/agent_b/rc_wp1/v2/proposal_v4/skill_texts/`。
2. **本次运行**：使用提议包 `d1090065` 中的 588 次调用，先 Qwen3.5-9B、后 Gemma-4-12B，GPU 上限 **12,800 秒**（Qwen 4,700 秒 / Gemma 8,100 秒，各自独立计算份额）。
3. **接受 Gemma 解码速率为假设值**（12 tok/s；本机没有 Gemma 开放回复的实测）。如果实际更慢，Gemma 可能在 8,100 秒处停止，未执行的调用如实记录。第 3 节中的"严格最坏"是在给定吞吐率下，按输出写满加一次失败预留算出的**估计**，不是时间保证；真正起约束作用的是 GPU 上限和停止规则。

**建议的回复原文**（B 将逐字记录，作为用途确认和运行批准的唯一依据）：
> 批准 RC-WP1-exploratory-v2：确认 draft:tip35-information-and-small-plan-v1@review-v2、draft:nhs-practical-problem-solving-v1@review-v2、draft:who-dwm-everyday-grounding-v2@review-v2 三份技能的 S2 版本用于 RC-WP1-exploratory-v2；批准提议包 d1090065 的 588 次调用（先 Qwen3.5-9B 后 Gemma-4-12B），GPU 上限 12,800 秒（Qwen 4,700 / Gemma 8,100）。

## 2. 实验内容（A；材料已冻结）
- **审阅入口**：`wp0/amendment_v2/REVIEW_ENTRY_ZH.md`，包括三份技能包、48 个位置的中文简表和评价合同说明。收口版冻结文件 `closeout_v1/FREEZE.json` 的哈希为 `b73b78e1…`。
- **规模**：24 组、48 个位置、16 个来源 owner。
  - 24 个 joint 位置，保留 C/M/K/MK。
  - **D2 用于 22 个位置，D3 用于 14 个位置**，其余位置事先标为不适用（N/A）。
  - 编译出的条件与 A 的逐位置适用表完全一致（B 在编译时逐位置核对过）。
- **调用**：每个模型 294 次（Know 92 + Act 202），两个模型合计 **588 次**（Know 184 + Act 404）。

| 条件 | Know D1 | Know D2n/D2h | Act D0 | Act D1 | Act D2n/D2h | Act D3 | Act M | Act K |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 每模型调用 | 48 | 22 / 22 | 48 | 48 | 22 / 22 | 14 | 24 | 24 |
| Qwen 原生输入 tokens（中位数 / 最大值） | 1,223 / 1,553 | 1,448–1,460 / 1,740 | 410 / 430 | 1,034 / 1,357 | 1,253–1,267 / 1,546 | 1,343 / 1,466 | 678 / 868 | 898 / 952 |

- **评价侧隔离**：逐题答案、评分标签、收益假设和评价合同只留在 A 的私有评价侧。B 只绑定评价政策的哈希（`0fe84047…`），从未打开这些文件。另见 A 的唯一审核包 `closeout_v1/JOINT_REVIEW_PACKAGE_ZH.md`。Know 与 Act 是两次独立请求，Know 的回答不会传给 Act。

## 3. 运行包（B；不可执行的提议包，等批准后才会生成可运行的 manifest）

| 身份 | 值 |
|---|---|
| 唯一执行代码 | 提交 `2ba071ef`（B 分支，已并入 A 的 v2 文档 `b6931bbd` 和收口文档 `8a5a9274`）；导出树 `f6a66c3e…`。宿主端已核对 HEAD 和工作区干净，导出的每个文件都与提交的 blob 一致 |
| 提议包 | `/opt/tokkio-data0/naa/20261129/agent_b/rc_wp1/v2/proposal_v4`：manifest 文件 `d1090065…`，请求文件 `18747f4a…`，协议 `naa-rc-wp1-proposal-v1`，**executable=false** |
| 588 个请求身份 | `wp0/round3/PROPOSAL_REQUEST_INDEX.tsv`：每行包含 naareq 身份（模型 + 消息 + 原生 input_ids + 解码）、原生输入 token 数和输出上限，不含任何文本 |
| 模型 | Qwen3.5-9B `c2022362` 和 Gemma-4-12B-it `707f0a3`，都是本机现有权重，使用同一 HF 后端；运行时重新校验全部字节 |
| 解码 | 贪心解码，seed 0，关闭思考，各模型使用自己的原生 chat 模板；Act 输出上限 384、Know 128 |
| 隔离 | 对真实提议包运行沙箱 canary：**通过**（报告 `proposal_v4_SANDBOX_CANARY.json`，sha256 前缀 `9aeb871a`）。沙箱内只能读到导出树、manifest、两个模型和解释器；git 对象、仓库 checkout、A 的私有目录与评价文件、冻结材料和来源文件全部不可读 |

**预算**（原生 token 数为实测；Qwen 速率来自 supply-1 实测，Gemma 速率为假设）：

| 模型 | 调用 | 输入 tokens 合计（最大单次） | 计划 GPU 秒 | 严格最坏（不含失败） | 失败预留 | 严格最坏 | 份额上限 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen35 | 294 | 282,679（1,740） | 2,007 | 4,365 | 281 | 4,646 | **4,700** |
| G0e | 294 | 287,910（1,791） | 3,518 | 7,759 | 322 | 8,081 | **8,100** |
| 合计 | 588 | 570,589 | 5,526（约 1.5 h） | | | 12,728（约 3.5 h） | **12,800** |

**技术停止规则**：
- 物理调用上限 600 次（588 + 12 次技术重试）。每个请求最多尝试 2 次，每个模型最多加载 2 次，单次请求限时 90 秒。
- 达到全局 GPU 上限或物理调用上限时，全局停止。
- 某个模型达到自己的份额、连续 2 次技术失败、或前 16 次调用的技术 smoke 检查未通过时，只停该模型，下一个模型照常运行。
- 是否重试或停止从不取决于回复内容。空输出和达到长度上限都算模型输出，不重试。不续跑，不重开。
- 所有失败、未知和未执行的调用都保留在导出、核验、seal 和回执中。

**批准之后的步骤**（都已用合成材料完整演练过，见第 4 节）：
1. 逐字记录研究者的回复。
2. 用 `confirm-use` 把三份技能从 Draft 升为探索性候选。新发布与冻结发布相比，只能多出引用这份记录的人工用途确认。
3. 用 `manifest --from-proposal` 生成可运行的 manifest。588 个请求身份、token 数、上限和技能正文必须与提议包逐字一致，否则拒绝。
4. 对真实包再跑一次 canary。
5. 生成 approval，它必须引用同一份研究者记录和 A 回执，并绑定确认后的实际发布摘要（RC-A11 已修复；合成材料上已验证 approval → `admit()` 通过，篡改的批准被拒绝）。
6. 运行 `job`：run → export → verify → seal，seal 无论成败都会写出。

## 4. 已完成的工程验证
- **RC-A10 已关闭**：提议路径与正式渲染共用同一个渲染核心，执行除"研究者用途确认"之外的全部检查（原文定位、权限、来源白名单、结构、忠实性复核），不生成任何审核记录。三份技能各自只缺用途确认，以及确认之后才有的状态变化。
- **合同澄清**：位置里的 `permitted_sources` 指的是该位置允许使用的记忆记录（每条证据都会被强制检查）。技能来源白名单另由宿主指定，本次为 SAMHSA_TIP35、NHS_PROBLEM_SOLVING、WHO_DWM 三项。第一次用真实材料编译时因这一歧义被拒，失败记录已保留。
- **GPU 份额**：runtime 的预算模块已支持每个模型独立份额，历史的单一份额写法行为不变。
- **合成演练**（`plumbing_synth_v2`）：提议包被 `job` 拒绝；确认后从提议生成的 manifest 身份完全一致；A 回执字段与提议绑定一致；canary 通过；中途注入故障后重新加载并重试，46/46 完成；技术校验通过，seal finished。
- **测试**：RC 测试和 NAA 全量测试都通过（CPU）。全部作废的证明、提议和失败尝试都保留在 `*.superseded_*` 和 `*.failed_attempt_*` 中。

## 5. A 复验与同包回执（**已签收**）
A 回执 `/opt/tokkio-data0/naa/20261129/handoff/A_RC_WP1_RECEIPT_FOR_B.json`：accepted=true，gpu_authorized=false。B 已核对，它与 `proposal_v4/MANIFEST_SUMMARY.json` 中的 `a_receipt_binds` 逐项一致。A 的复验证据：`closeout_v1/independent_review/A_FINAL_PROPOSAL_REVIEW.json`（`64942a0a…`）。B 另外核对过：A 审核包里嵌入的三段英文技能正文，与提议包实际送给 G 的技能块逐字相同。

以下为 A 复验所覆盖的内容：
A 对同一提议包核对：实际 Act/Know 输入中没有 gold、标签或分数泄漏；Know 与 Act 相互隔离；技能正文与审核包一致；计数与分母；同一执行 SHA；沙箱 canary。核对后签收 `A_RC_WP1_RECEIPT_FOR_B.json`，字段见 `proposal_v4/MANIFEST_SUMMARY.json` 中的 `a_receipt_binds`。正式 manifest 通过机械绑定继承这份回执，无需第二次签收。

## 6. 不包括
训练、付费 API、正式集开封、WP2/S0–S3 对照、扩大上限、按结果重跑。清理系统盘不在本申请内，以 A 的独立申请 `wp0/closeout_v1/CACHE_CLEANUP_REQUEST_ZH.md`（C1–C4 精确白名单，25.6395 GiB）为准；B 较宽的旧提案已被取代。
