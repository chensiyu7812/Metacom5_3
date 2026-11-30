# NAA 状态实验最终执行包与有界资源申请（2026-11-30 JST）

A 已完成研究者指定的最后一次有限修复、两套 CPU 封存、完整评分转换及 READY 接线。**未运行 GPU；本文件不是批准。** B 原 PR #40/11d74636 的集成已快进进入 A 分支。唯一替代包如下；原 material_v4、评价 overlay、历史结果及旧执行工作树全部保留。

## 唯一执行身份

| 项目 | 最终值 |
|---|---|
| 执行 HEAD | `b02ed65476a9734be7498ffb76e3c8ca254914f8` |
| 执行工作树 | `/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-state-final-v1` |
| manifest canonical SHA256（批准/预算绑定） | `e85611f99568a3fbbe896462b6f563ff2aa6993173023e284fa8c9864a1a4984` |
| manifest 文件 SHA256（封存/评分绑定） | `33cb28f1e52b6721ede60526d024f19cc56010ae13d6b336aa0ea907d579ef9d` |
| bundle SHA256 | `4f0e45bfdaa72fd24f218855f269b537f52e3e8ba98fdd1b6eb859abcdf27458` |
| material_v4 FREEZE SHA256 | `123f4c0c07823a446b6e0b8d0f7b16934958c21f7a5c97371b949b80b70d85dc` |
| overlay FREEZE SHA256 | `d7e82e747cfbe6e5b1626b37aaafc5257e8c4a7093c619d2444362b392c4f089` |
| 评价政策 canonical SHA256 | `fdad18d7f1451e0ebcb161ea0c3f4f7db978e34b95f6e4832d669702b0f85e05` |
| Generator | `naag:Qwen35:8ab8d77bb4e7d2b741e1f4582a659d874cdecb49e704f03202d1598bae513ceb` |
| runtime SHA256 | `c3e1919e150dd3402e109410e06bcd68c174ab98578e19cb415c718802badc7b` |

manifest 位于 `/opt/tokkio-data0/naa/20261129/a_state/joint_final_v1/manifest/MANIFEST.json`。bundle 原样复用 `/opt/tokkio-data0/naa/20261129/agent_b/state_joint_v4/bundle`；没有重新抽题、计算新向量或重建数据集。新旧包的全部320个计划位置、模型/权重清单、tokenizer、decode、运行环境、状态机制、来源材料及政策字段逐项相同。新身份由本轮代码修复和新 manifest 形成。

`9275cc6f` / manifest文件 `23460f329b835d86a5514372baf460b0ed1ecbe20699695c3027a19880de01a2` 废止为**未执行的旧候选**。其 CPU 封存与日志保留，不作为新包结果。

## 有限代码修复

接受 B 的 `bounded_decoder`：最多12个 usable 状态条目，含 unknown coverage 的可见文本最多1536 tokens；超限按原子失败处理，不由宿主挑选。运行与 A 重放调用同一个 decoder。接受 B 的 `render_with_gaps` 范围/数量渲染。

Writer 现在也使用同一紧凑 gap 视图，只接收原因、起止消息序号、数量和 unknown 标记，不重复传送完整 source_id/hash 列表。完整来源数组、请求身份、快照链及失败事件保留。重复失败的固定 unknown_reason 前缀确定性去重，保留原始不确定性说明；未改变旧有效快照保留、unknown、后续继续及禁止按语义重试的政策。

模型 operations/entry/subject 等 JSON 类型显式检查；`operations=["NONE"]`、非对象 entry/subject 及错误字段类型进入 `model_operation_invalid`。可信来源/快照校验发生在模型解析前，完整性错误以 `RuntimeError` 向外抛出，不由模型失败分支吞掉。没有增加宽泛异常捕获。

新增接收适配只重放真实原始 writer 输出、重建合法模型输入并调用原冻结 `state_seal.score` 与 joint policy。原评分器、统计政策及24+4任务合同均未修改。

## 实际 CPU 验收

| 项目 | echo | 全 Writer 失败 |
|---|---:|---:|
| 新回复完成 | 116/116 | 116/116 |
| 控制位置 | 116/116 | 116/116 |
| Writer 实际调用 | 88/88 | 88/88 |
| Writer 转移 | 88 坐标合法占位状态 | 88 model_parse_error |
| Writer input_capacity 未发出 | 0 | 0 |
| 最大 Writer 输入 tokens | 3312 | 2820 |
| 最大更新 Writer 输入 tokens | 2310 | 1049 |
| 实际 messages/IDs/decode/身份核验 | 320 | 320 |
| 完整输入重建的终局位置 | 116 | 116 |
| 三状态臂同状态/预算/RS的完整组 | 36 | 36 |
| 旧回复复用（不重跑） | 28 | 28 |
| 比较位置语义质量 | 144 unknown | 144 unknown |

54项针对性测试通过。B 原样编写的 verifier 由 A 在两份新封存上执行，全部检查通过；A 再独立调用完整评价转换。全失败模式较旧包不再出现6个由失败来源列表膨胀造成的未发出 Writer。

这些是合法开发材料上的 **CPU 替身工程结果**，不是 Generator 状态抽取或帮助能力结果。底层通用账本字段 `gpu_seconds`/`model_loads` 在 plumbing 中记录替身 session 墙钟/加载事件，不能当作 GPU 消耗；两套真实 GPU 使用均为0。CPU 回执明确并列记录这些字段。

合法原文、本人/第三方身份、当前请求、自己的前序交互、共享技能和重放状态用于重建实际输入；核验不止检查状态 hash。未评价记忆选择语义充分性。原12组人评材料保留；独立人评数仍为0。真实新输出未知，绝不因机械通过而计语义成功。

## 候选资源与失败处理

固定24个主任务＋4个三轮回归，共144个比较位置；28个旧原自主回复复用。新执行为116终局＋116控制＋52初始 Writer＋36更新 Writer＝320逻辑位置。

Qwen3.5-9B 不变；三种 decode 分别为控制8、终局384、Writer1536，均沿用原确定性参数。候选上限为 **360次物理尝试、40次重试、2次模型加载、12000 GPU秒**。本次重算预计7866秒，保守估算11906秒，未扩容；估算仅比上限少94秒，不能保证全部完成，实际超限必须停止并保留未执行位置。5个 Writer 位置的保守输入上界可能超12000，实际输入超限仍按冻结 input_capacity 政策处理；CPU 两种路径均未发生。

原主要比较与 State Only→State+Adaptive 次要比较冻结；无新语义测试、训练、旧408重跑或正式集访问。RS沿用共同合法供给及相同适用规则。

## 双方交接及自动接收

- A 回执：`/opt/tokkio-data0/naa/20261129/a_state/joint_final_v1/A_PRERUN_RECEIPT.state-joint-final.json`。
- READY：`/opt/tokkio-data0/naa/20261129/handoff/A_STATE_JOINT_READY_FOR_B.json`，protocol `naa-state-joint-ready-v1`。
- 最终 B 事件：`/opt/tokkio-data0/naa/20261129/handoff/B_STATE_JOINT_SEALED_FOR_A.json`，protocol `naa-state-joint-sealed-v1`。
- 自动评分配置：`/opt/tokkio-data0/naa/20261129/a_state/joint_final_v1/receiver/CONFIG.json`。真实启动 PID548746 已核验 `/proc` 命令、cwd、启动标识与 STATUS；交接时状态为 `waiting_for_final_seal`。这是交接时观测，不保证未来进程一直存活。
- 预绑定 B run root：`/opt/tokkio-data0/naa/20261129/agent_b/state_joint_final_v1/runs/state-joint-final-1`；封存仅接收其 `export`。run_id 由该目录实际账本首个哈希链事件推导，并核对封存末尾 ledger hash、成本、执行身份和事件，不猜测未来 run_id。
- 两份实际 CPU 封存已通过相同事件接收校验；错误 manifest 事件被拒绝。真实 READY 已调用 B 的 `check_a()`，通过；没有调用 B 启动、设备或批准方法。

[B 原回执](state_joint_receipts_b/B_STATE_INTERFACE_FOR_A.json)只绑定旧9275包，保留作集成来源，**不冒充对替代包的签名**。A 已提交最终包给 B；B 只需采用本唯一身份并出具其最终回执。A 未代签 B，也未把研究者当前 CPU 指令当作 GPU 批准。B 的惰性候选配置 [B_LAUNCH_CONFIG.CANDIDATE.json](state_joint_final_receipts_a/B_LAUNCH_CONFIG.CANDIDATE.json) 不含 B 最终签名或研究者批准，因此不能直接启动 GPU。这沿用已有双边回执及具体实验批准要求，不增加资格阶段。

## 可复算证据

[CPU 验收汇总](state_joint_final_receipts_a/CPU_ACCEPTANCE.json)、[实际命令](state_joint_final_receipts_a/COMMANDS.jsonl)、[实际退出码与耗时](state_joint_final_receipts_a/CPU_STEPS.jsonl)、[A 回执](state_joint_final_receipts_a/A_PRERUN_RECEIPT.state-joint-final.json)、[真实 READY 接口核验](state_joint_final_receipts_a/READY_VERIFICATION.json)、[最终交接](state_joint_final_receipts_a/A_STATE_FINAL_PACKAGE_FOR_B.json)。本机两个封存分别为 `/opt/tokkio-data0/naa/20261129/a_state/joint_final_v1/plumbing-echo/seal` 与 `plumbing-none/seal`，评分材料分别为 `A_SCORED.echo` / `A_SCORED.none`。

复算时沿用命令文件中 scorer/verifier 的参数，`--out` 使用新的目录；不得覆盖旧封存或复用 GPU 运行命令。本轮8个 CPU步骤退出码全部为0。没有新增模型运行失败；保留旧包的6个容量失败记录。原始对话、替身/模型输出、评分私有行及人评身份不上传 GitHub。
