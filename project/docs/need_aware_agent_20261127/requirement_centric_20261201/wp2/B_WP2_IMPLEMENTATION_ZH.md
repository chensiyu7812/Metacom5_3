# RC-WP2 B 线：最小自动 R2A 行为绑定（v2，A01–A05 已修复；不可执行预览包已生成，**未申请、未运行**）

**依据**：
- 研究者 2026-12-01 的决定：进入 RC-WP2，研究对象是同证据条件下的"要求—来源角色—行动依赖"绑定。
- 研究者 2026-12-02 的决定：认可 PR #52/#53 的进展；B 修复 A 提出的 WP2-A01 至 A05；P 必须是有竞争力的对照；保持 Qwen3.5-9B、48 个位置、S/P/SA 三个条件、240 次逻辑调用。

B 是唯一的实现、集成和运行负责人。

**状态**：
- 已用 A 的真实材料生成唯一一个**不可执行**预览包（第 4 节）。
- 没有加载模型，没有 GPU 调用。
- 下一步：A 复验同一提交和同一预览包，签收后由 A/B 提交**唯一一份**联合运行申请。
- GPU 运行和三份 Skill 在 WP2 中的具体用途，仍需研究者另行批准。

**代码**：分支 `work/naa-rc-wp2-b-20261201`，执行提交 `d9da8c52`，导出树 `edeb2310…`（774 个文件）。分支已并入 A 的 PR #52（`7966c7b6`）。

## 1. 三个条件（A 的命名：D = S，P = P，R = SA）

| 条件 | 最终回复看到什么 | 额外调用 |
|---|---|---|
| **S / D** 直接供给 | 已选原始历史（＋该位置的 Skill），格式与 RC-WP1 的 D1/MK 逐字相同 | 0 |
| **P** 普通规划 | S 的全部输入，外加模型自写的**自由文本**计划 | 1 次规划，上限 384 |
| **SA / R** R2A 绑定 | S 的全部输入，外加宿主由模型的**紧凑 JSON** 规划确定性生成的绑定说明 | 1 次规划，上限 384 |

**P 与 SA 获得相同的指导**（A03）：
- 两者的规划指令都以同一段 `PLANNING_GUIDANCE` 开头，字节相同，内容包括：
  - 当前要求和受益者；
  - 来源身份：谁说的、关于谁；
  - 事实状态：陈述、已完成、计划、建议、不确定、不成立、非字面；
  - 现实限制；
  - 行动只是"使用内容"还是"依赖前提为真"；
  - 未知时用条件式帮助或简短提问；
  - 回复方式。
- P 之后只加一句"写成自由文本，不写回复本身"。P 原有的"约 150 词"软限制已取消。
- SA 之后加紧凑 JSON 格式说明。SA 指令因此比 P 多约 237 个原生 token（共享指导 257 / P 指令 272 / SA 指令 509）；没有为对齐长度做机械填充。

**两者共用的部分**：
- 每次 1 个额外调用，输出上限 384；
- 计划块放在当前请求之前的同一位置，用同一个标题。标题现在写明这是"可能有误、未经证实的规划辅助，历史原文和当前请求优先"。

**三条件一致性**（代码强制，在真实材料的 48 个位置上逐一检查通过）：
- S 等于固定部分；
- P/SA 的规划请求 = 固定部分 + 各自指令；
- 系统提示、历史原文、Skill 块和公共安全要求完全相同。

## 2. SA 绑定（A02：三件事分开）

区分三件事，不靠全面禁止某类信息：
1. **来源身份**：由宿主按记录元数据给出（用户 / 早先的支持者 / 当前请求，第几条消息），不信模型自报。
2. **事实状态**：由模型给出，宿主不改写。
3. **事实对某个行动的作用**：
   - **内容使用**（`uses`）：行动只处理这段内容，例如概括草稿、回忆或归因一条已存在的助手建议、把计划写成询问或待办。任何状态都合法，不限制行动。渲染时保留"谁说的"和状态。
   - **前提**（`needs`）：行动成立要求它在现实中为真，例如已拥有某物、已做过某事、已决定某事。

**宿主的确定性规则**（只做身份和结构判断，不判断语义真假）：
- 前提成立，仅当内容为 `stated` / `done`，**且**来自用户本人的报告（用户记录或当前请求）。
- 前提为计划、建议或不确定；或是支持者的报告；或没有任何来源提到 → 行动只能条件式提出或先确认。
- 前提为 `not_true` / `not_literal`（例如把草稿当成真的会议）→ 不能当作可行提出。
- 模型选了直接帮助、但存在条件式行动时，降为条件式帮助；选了不执行时，不渲染任何行动。
- 同一事实既列为内容又列为前提时，按更严格的"前提"处理并记录，不算解析失败。
- 未知的来源、事实或要求 ID，或非法枚举 → 整份绑定作废。

**示例**（测试中的合成材料）：

| 情况 | 结果 |
|---|---|
| 概括草稿提出了什么 | 直接 |
| 提及"支持者曾建议 X" | 直接 |
| 把未完成的计划写成询问 | 直接 |
| 把"打算买"当成"已买" | 只能条件式 |
| 把草稿里的会议当成真的要开 | 不能当作可行提出 |

**表示保持紧凑**：
- requests 只有 need/for；facts 五个短字段；actions 中 `uses` / `needs` / `unknown` 都可省略。
- 上限：3 个要求、6 个事实、4 个行动，每段文字少于 15 个词。

所有解析失败、截断、回退和复用 S 都计入方法的真实表现，不筛除。

## 3. 两段运行与停止规则（A05）和预算（A04）

**运行方式**：一次批准，一个账本。
- 第一段：S 最终回复、P 规划、SA 规划，共 144 次静态请求。
- 第二段：冻结代码从规划输出派生 96 条 P/SA 最终请求。
- 回退规则：P 计划为空、SA 绑定无效、计划块超过 640 token 或整条输入超上限时，最终请求**恰好等于 S 请求**，记为复用 S 回复，不产生新调用。

**A05 修复**：
- 第一段出现任何 ModelStop 或 GlobalStop（包括技术 smoke 失败），第二段整段跳过，不再加载或调用模型。剩余位置记为未执行，并写明原因。
- 第二段**只能执行派生的最终请求**：
  - 第一段没有结果的静态请求，在第二段不可执行；
  - 回退目标（S）没有结果的最终请求，也不可执行。
- 连续技术失败的计数跨段累计。为此给 runner 加了一个可选参数，默认值不变，早先所有调用方不受影响。
- `verify` 新增停止语义检查：
  - 停止后没有任何加载或调用；
  - 第二段只在第一段干净结束后才开始；
  - 派生之后没有静态请求被执行；
  - 派生之前没有派生请求被执行。

**A04：三个数分开**（速率取 RC-WP1 中 Qwen 的实测：解码 21.1 tok/s，加载 38.4 s）：

| 项 | 秒 | 含义 |
|---|---:|---|
| 估算 | 2,556 | 按计划输出长度估算（最终回复 169、规划 250 token），是假设，不是保证 |
| 实测速率下的最坏（无故障） | 4,649 | 240 次全部写满 384；派生请求按输入上界计；含两段加载 |
| 允许的故障余量 | 760 | 5 次技术重试，每次失败按 90 秒请求时限计；再加两段加载之外唯一的 1 次加载机会，按 300 秒加载时限加 10 秒拆卸计 |
| 实测速率下的最坏（含全部允许的故障路径） | 5,409 | 仍是基于速率的估计，不是保证 |
| **硬上限** | **5,500** | 由 runner 强制。速率更慢时在上限处停止，未执行的位置如实记录，不延长 |

其他上限：
- 物理调用 245（240 + 5 次重试）；每个请求最多 2 次尝试；
- 模型加载最多 3 次；
- 前 16 次调用做技术 smoke 检查；连续 2 次技术失败即停止该模型；
- 从不依据回复质量重试、停止或回退。

## 4. 不可执行预览包（A 的真实材料）

**材料与身份**：
- 位置：A FREEZE `40017fd2…`。
- Skill 发布文件 `563a135f…`，与 WP1 逐字节相同；三个 Skill 块与 WP1 实际英文输入逐字相同（3/3）。
- 评价政策只绑定哈希 `73b4783f…`，B 未打开评价文件。

**预览包**（私有目录 `/opt/tokkio-data0/naa/20261129/agent_b/rc_wp2/v1/proposal`）：
- manifest 文件 `cf0e1941…`，请求文件 `476904e7…`，派生上下文 `b965bf03…`；
- 协议 `naa-rc-wp2-proposal-v1`，`executable=false`。

| 内容 | 数量 / 值 |
|---|---|
| 位置 | 48（joint 28，personal 20）；Skill 投放 NHS 14 / TIP35 10 / WHO 4 / 无 20 |
| 静态请求 | 144 条，全部可展开，带原生 input_ids 和请求身份 |
| 派生请求 | 96 条：每条有固定部分身份、父规划请求、回退请求和输入上界；运行时才填入，**没有用假规划冒充实际输入** |
| 原生输入 token（中位数 / 最大值） | S 1,037 / 1,370；P 规划 1,310 / 1,643；SA 规划 1,547 / 1,880；派生最终上界 1,739 / 2,072 |

**请求索引**：`wp2/PROPOSAL_REQUEST_INDEX.tsv`，共 240 行，只有身份和 token 数，不含文本。

**沙箱 canary**（`proposal_SANDBOX_CANARY.json`，`08c7df80`）通过：
- 不可见：A 的私有根目录、评价目录、FREEZE 和运行时文件、仓库 checkout、git 对象；
- 可见：manifest 和 Qwen 模型；导出树校验一致。

**同一提交上的合成演练**（`v1/plumbing_synth`，只用合成材料）：
- 两段 15/15 完成：注入的 1 次故障经重载后重试成功；1 条 SA 计划按规则回退并复用 S 回复。
- B_VERIFY 20 项检查全部通过（`c2e26012`）。

**测试**：WP2 共 44 项；NAA 全量 413 项通过。

## 5. 对 A01–A05 的逐项答复

| 编号 | 修复 |
|---|---|
| A01 | `WP2Position` 分别拒绝 task 与 scope 的 owner 不一致、cutoff 不一致；A 的 48 个真实位置照常接受 |
| A02 | 见第 2 节：来源身份、事实状态、内容使用与前提三者分开；不全面禁止任何一类信息；宿主不再改写状态 |
| A03 | 见第 1 节：P/SA 共享同一段规划指导；取消 P 的 150 词软限制；保持 1 次调用和 384 上限 |
| A04 | 见第 3 节：估算、实测速率下的最坏、硬上限三者分开；故障余量覆盖上限所允许的全部故障路径 |
| A05 | 见第 3 节：停止跨段保留；第二段只执行派生请求；连续失败计数跨段；verify 检查停止语义 |

## 6. 不包括

- Gemma；
- LoRA、PPO、训练；
- 复杂 Writer 或新架构；
- 扩展或修改 Skill；
- 付费 API；
- 正式集开封；
- 增加实验臂；
- 补跑或按结果调整。

## 附：模型实际看到的方法文本（英文，原样）

**共同标题**（P 和 SA 相同）：
> Plan written before this reply from the records and the request above. It is an unverified planning aid and may contain mistakes: the records and the current request take precedence, and the reply must not mention the plan or its labels:

**共同规划指导**（P 和 SA 相同，`PLANNING_GUIDANCE`，sha256 `9c514d67…`）：
> Before writing any reply, plan it. Work out what the user asks for now and whom the help is for. For each record that matters, note who said it (the user, the earlier supporter, or the current request), whom it is about, and its status: stated as true, already done, only planned or considered, only suggested, uncertain, not true or withdrawn, or not literal (a figure of speech, example, quote or draft). Then choose actions that fit the request and the user's real situation and limits. For each action, separate content it only works with (for example summarising a draft, recalling or attributing an earlier suggestion, turning a plan into a question or a to-do list) from facts that must really be true for it to work (for example something the user owns, did or decided). Content that is only planned, suggested, drafted or uncertain can be used as content, but it is not something the user already has or did. Anything an action needs that no source states is unknown: offer the action conditionally or ask one short question instead of assuming it. Decide whether the reply should help directly, help conditionally, ask one short question first, or give no advice or plan because the user does not want one now.

**P 结尾**：
> Write the plan as free text. Do not write the reply itself.

**SA 结尾**：紧凑 JSON 格式说明，全文见 `requirement_centric/r2a.py` 中的 `SA_INSTRUCTION`。
