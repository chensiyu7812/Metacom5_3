# NAA 基座完整 Agent：B 的实施、CPU 验收与执行包（2026-11-29）

依据：[SYSTEM_EXECUTION_DECISION_20261129_ZH.md](SYSTEM_EXECUTION_DECISION_20261129_ZH.md)（研究权威 `b4b2fd15`）。本文只记录实际做了什么、真实 CPU 证据和缺口。**没有任何 GPU 调用；本文不是批准。** 资源申请见 [SYSTEM_RUN_REQUEST_20261129_ZH.md](SYSTEM_RUN_REQUEST_20261129_ZH.md)。

## 1. 集成起点

- 新分支 `work/naa-system-20261129`，独立工作树 `Metacom5_3-naa-system`：
  - 起点是 A 的 `a0242b85`（已含 B `59962cc2`）；
  - 合入研究权威 `b4b2fd15`（合并提交 `95dbd0ac`，无冲突）；
  - 旧工作树、旧分支和旧结果均未改动。
- 代码提交 `98c48e03`。
- 冻结执行工作树 `Metacom5_3-naa-exec-sys`（detached，`98c48e03`），检查结果干净：没有改动，没有未跟踪文件，也没有被忽略的可执行文件。
- 本文中的 CPU 验收全部从这个冻结执行树运行。

## 2. 系统接线（companion v3，薄修）

- **默认证据视图是 U0 原文**（W4-0 中规则层没有建立总体增益），U1/U1+ 保留为可选参数。
- **所有臂共用同一系统提示**：
  - WP2 基础提示；
  - 按来源确定的身份契约；
  - 历史 J06 renderer 的资源说明 `NOTES`，原文复用。
- **STOP 不做任何历史处理**：不建 store，不做嵌入，有测试覆盖。
- **B1**：沿用 WP3 的 dense BGE 全角色排序和 reader 打包，预算 8192，复用已缓存的向量；新写入的 live 记录只增量编码。
- **visible_rule**：原样保留，不做修改。
- **base_self_select**：
  - 只做 1 次控制调用；
  - 输入与其他臂相同：当前请求、近期对话，再加一份不含 gold 的能力目录（只列合法可用的动作，技能只给标题和它自己的“Enter only when”）；
  - 输出只允许 8 个 token，整段输出必须恰好是一个合法动作名；
  - 无法解析、动作不可用或调用失败时，退回固定 Memory（不退回 STOP），并记录原始输出和原因；
  - 预算停止和安全停止不会被吞掉；
  - 控制调用的物理次数、token 和时间全部计入成本。
- **RS**：
  - 技能来源是 A 的 `skills.private.jsonl`（J06 的 TIP35 procedure，含进入条件、步骤、停止条件；来源 hash 与 TIP35 文件一致）；
  - 只有当动作要求 RS、且该任务的合同把它列为合法可用时才交付；
  - 不再用关键词重合判定适用，是否适用由回复按 procedure 自己的条件处理；
  - 没有合格技能时如实记录 `RS:unavailable` 并丢弃，不制造能力。
- **持久化**：
  - 每轮追加写入 hash 链文件；
  - 回复后用一个新对象重新读取文件、校验链条，并把新记录重新导出成本 owner 的合法记忆单元（source_id、顺序、角色、文本 hash）；
  - 这一步通过后才发出 `followup_ready`。
  - live 的助手轮标为“you (this AI companion, earlier)”，来源依据是 host 自己的部署日志，不把模型自己的话当成用户事实。
- **近期窗口**：所有臂统一为 2 条消息。
  - 一次性任务（PM60、J06）的合同本身没有当前会话消息，窗口为空，所以 B1 的候选池与 WP3 完全相同。
  - **与 W4-0 的唯一差别**：证据预算只按 Qwen 原生 tokenizer 计数，而 W4-0 取 Qwen 与 Gemma 计数的较大值，因此交付内容可能略有不同。它是新身份，不声称与 W4-0 输入相同。

## 3. 实际材料（bundle `b07f3dd0…`）

| 项 | 实测 |
|---|---|
| PM60 | 60 个合法 store 从 A 的运行侧副本重建，与 WP2 store 60/60 一致；system profile 只保留 hash；60 题都没有当前会话消息 |
| J06-24 | 来自历史 AsOf registry 和原始 TASK_ENVELOPES：同 owner、`personal_history`、cutoff 之前、未失效；prefix 运行身份已校验；不使用 Direct、参考片段或 stratum。合法池 12 题含 1 个历史会话，12 题含 2 个 |
| RS | 1 个 procedure，24 个 J06 合同都可用，PM60 不可用（A 的合同如此） |
| P4 | 4 个**构造**的三轮 episode，只有脚本化的用户输入，覆盖新记录、显式更新、第三人偏好、拒绝建议与无需长期资源。基础历史按 task_id 顺序取 PM60 前两位 owner 和 J06 前两位 owner，不按结果选择 |
| 计划 | PM60×4 = 240；J06×6 = 144；P4×2×3 = 24；共 408 个终局，加 96 个控制调用，共 504 个位置；各任务组连续执行，臂的顺序逐组轮换 |
| 泄漏扫描 | bundle 字节中：system 角色单元 0，persona 标记 0，60 份 profile 原文命中 0，评价键 0，私有目录路径 0 |
| sidecar | J06 单元到 registry 的映射、合法池、P4 构造说明，放在 bundle 之外，供 A 使用，不挂载进运行 |

扫描规则的一次修正：第一版扫描把一道 PM60 用户请求里的 `/home/<用户名>/...` 路径和对话中的 “golden”、“goldfinch” 判为泄漏。两处都是正常对话文本，于是改为按具体私有目录和 JSON 评价键匹配。被拒的那次输出改名保留为 `bundle-v1.REJECTED-coarse-scan`，没有删除。

## 4. visible_rule 的实际选择分布

| 集合 | STOP | MS | RS | MS_RS |
|---|---:|---:|---:|---:|
| 272 道已暴露开发题 | 240 | 5 | 27 | 0 |
| PM60 | 48 | 3 | 9 | 0 |
| J06-24 | 0 | 18 | 0 | 6 |

- 这是选择行为，不是正确率。
- 这条规则只在 J06 那种明确写着 “earlier conversation” 的措辞上请求记忆。
  - 在 PersonaMem 开发题上，只有 5/272 请求了 Memory。
  - 其余 267 题是“漏取候选”。W4-0 中 U0 110/272、No-memory 67/272，历史总体上有价值，但每一题是否真的需要历史，由 A 结合反事实结果判断。
- PM60 上规则请求 RS 的 9 题没有合格技能，实际执行为 STOP，所以本实验里 PM60 的 visible_rule ≈ STOP（57 STOP / 3 MS）。这是规则本身的性质，不做调整。
- J06 的分层由 A 交叉统计，B 不读分层标签。
- 逐题决定在 `rule_stats/rule_decisions.private.jsonl`（只在本机）。

## 5. 执行器、隔离与给 A 的导出格式

- **驱动器** `agent/system_run.py`：
  - 复用 Ledger、smoke、`validate_output`、预算停止类型和 teardown；
  - 静态位置必须重现 manifest 中的输入 hash，否则全局停止；
  - self_select 的终局输入必须是 manifest 列出的候选之一；
  - P4 第 2、3 轮只能作为已批准的动态位置执行，ledger 记录父结果和重新加载后的 head；
  - 每个逻辑位置对应一个独立的物理身份，不跨臂复用；每个位置最多 2 次尝试；
  - 不按输出内容停止或选择。
- **沙箱**：bubblewrap，同一账号下的文件系统和网络命名空间。
  - 只读挂载：Python 环境、模型、BGE、执行树（含 git common dir）、bundle、manifest、批准与回执文件；
  - 读写挂载：运行目录和独占锁；网络为空。
  - Canary 负例：在白名单外放置的 canary 文件、A 的 `a_response`（含 evaluation、joint_release）、`20261127`、`a_v11`、`tokkio_runs` 和 `/home`，在沙箱内全部不存在；bundle 和模型可读。
  - 在沙箱内实测了真实路径会用到的检查：存储 guard、设备 guard（只读查询）、独占锁、git HEAD 与 clean、运行时摘要、代码导入位置，都能正常工作。
  - 模型运行如果发现自己不在沙箱内（能看到任何一个禁止目录），会直接拒绝。
  - 限制：这不是独立的 OS 账号；为了让设备 guard 能识别自己的进程，保留了宿主 PID 命名空间；沙箱内根目录是 tmpfs，真实根盘的剩余空间在启动前于沙箱外检查。
- **导出**：每个格是 `family|policy`，共 12 个文件。
  - 每行字段：`task_id, unit_id, turn, status, run_id, request_sha256, output, finish_reason, executed_arm`；
  - 另有 `episodes.private.jsonl`，含完整 trace、事件、各阶段计时和决策记录；
  - 还有 `COST_RECEIPT.json`（物理调用、GPU 秒、按 kind 的 token 和长度截断、按格的 P50/P95、self_select 解析统计）和 `EXPORT_SUMMARY.json`（各文件 sha、ledger head）；
  - 所有导出文件封存为只读。
  - A 现有的 `score_agent_system.py` 每次只评一个 84 题的格，需要改成适配 12 个格（含 P4 的逐轮行）。

## 6. 真实 CPU 验收（全部从冻结执行树运行）

- **测试**：145 个 NAA 测试通过，其中新增 18 个，覆盖：
  - U0 默认；STOP 不做历史处理；
  - self_select 的严格解析和回退；
  - 技能按可用性交付；
  - 写回、重载和跨轮读取；
  - 驱动器的范围完整性和失败记录；
  - F1/F2 的篡改测试；
  - 评分 100%/0% 的健全性；
  - 沙箱负例。
- **沙箱内完整 plumbing**：504/504 个位置执行，392/392 个单元完成，0 失败，smoke 通过，全部导出封存。
  - P4 第 3 轮 8/8 实际读到了第 1 轮写回、重新加载后才增量编码的 live 记录。
  - CPU 阶段实测：整次会话的 CPU 工作 110.4 s（约 0.22 s/位置）；B1 读取 P50 为 PM60 167 ms、J06 22 ms；重载 P50 0.9 ms。
  - 证据 token P50：PM60 8,185（预算有约束），J06 1,549（合法历史短，基本整段交付）。
- **真实输入长度**（Qwen 原生 tokenizer）：
  - 回复：P50 1,595，P95 8,427，最长 8,553；控制调用最长 350；
  - P4 的动态位置按上界 9,833 计。

## 7. 审计 F1/F2（B 负责部分）

- **F1**：
  - `lora.merge` 现在同时校验 adapter 权重字节、`adapter.json` 自己声明的权重 hash、实际 config 的 canonical 摘要，以及 rank 与张量形状是否一致；
  - worker 和 backend 都比对绑定中的 config 摘要；
  - `manifest-adapted` 会读取实际的 `adapter.json` 并核对。
- **F2**：
  - 训练和推理的 clean 检查都改为严格模式，未跟踪文件和被忽略的可执行文件也会导致拒绝；
  - 训练准入必须绑定：精确的批准步数（等于数据和配置实际产生的步数）、配置摘要（lr、warmup、累积、seed、LoRA、步数、trainer 版本）、运行时与依赖摘要、基座 inventory 摘要；
  - 训练前重新计算基座的全部文件 hash；
  - 每一步记录实际使用的 lr、梯度是否有限、adapter 更新的 L2 量；遇到非有限值即停止；
  - receipt 记录 `approved_steps`、`complete`、命令和运行时；
  - 比较器拒绝以下情况：未完成训练、实际步数不等于批准步数、两个 adapter 字节相同、两组 lr 曲线不同。
  - 都用 CPU toy 测试验证过：篡改 config、篡改权重、改 lr 或步数、改环境、出现未跟踪依赖。
- 当前不训练；旧的 U2/U3 申请按决定不再执行。

## 8. 需要 A 核验或完成的事项，以及已知限制

- **A 在运行前需要完成**：
  1. 对 bundle 字节做 gold/参考答案的 canary 扫描（只有 A 能读 gold）；
  2. 核对 J06 分层和合法 prefix；
  3. 冻结评价合同：指标、从 review60 中取约 30 组主要配对（18 组 PM、12 组 J06）、P4 的评判标准（构造说明在 sidecar）；
  4. 把评分器改成按格评分；
  5. 写 A 的事前回执，绑定 SHA 和时间。
- **F3 属于 A**：A 的 `agent_system/runtime` 中的 PersonaMem 历史文件仍含 persona 形式的 system 消息。本实验的执行路径只读 bundle，已验证不含这些内容；沙箱内这些文件不可见。若 A 的 F3 新版本改变了合法证据，B 会重建 bundle，作为新身份。
- **MP/ME**：本实验没有 MP/ME 角色调用，trace 中如实缺失，不补造。
- **J06**：属于已暴露的构造开发材料，合法历史很短；这次运行不代表独立的自然陪伴证据，也不涉及临床效果。

