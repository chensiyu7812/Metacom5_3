# 24+4 唯一状态实验：A 事前评价修订与接口

研究者已选择 PR #39 的 24 主任务 +4 三轮回归范围。`material_v4` FREEZE `123f4c0c…` 保持原样；本次只添加非破坏的评价 overlay，旧四版本、旧408回复及评分均保留。没有新 GPU、训练或正式答案授权。

## 已完成的必要合同修正

8 个新受控任务逐题检查。4 个 PM 派生任务请求与合同一致，不改。4 个 J06 派生任务需要把“任意可执行下一步”改为当前请求的实际目标：学业支持问题、经理优先级提问、相机创意活动、课程项目优先级问题。

相机任务不再强制复述“过去没好好用过”；工作量任务不再强制复述“恰好翻倍”。这些事实留作非必需来源语境，若主动陈述仍须准确。学业问题接受有来源支持的学科兴趣或动力困难语境，不要求同时背诵学科名及完整往事。课程任务仍要求传达大约三个课程的规模。不能以无必要的澄清或“是否需要我帮你写”代替已要求的实际草稿/建议。

仅修改这四份**新任务评价合同**，不改实际请求、来源、task/cell、owner/cutoff、原始任务合同。原合同及新合同同时保存在私有 `CONTRACT_PATCH.private.json`，公开审查表提供前后 SHA。

原两项主要比较不变；增加 State Only→State+Adaptive 预定次要比较。旧固定 B1 仅在同一旧任务上作为历史参照，不能重跑或换分母。

## 状态失败和来源坐标

允许 B 保留简短的模型语义操作，由宿主从实际已送达的合法消息确定坐标及 SHA。宿主不是语义标注者，不得利用评价字段补事实；A 必须从原始模型输出、实际请求及前态重放相同结果。

状态解析/操作失败按原子失败处理，不按回答质量重试。保留旧验证快照，记录未处理来源的 unknown 区间；由于未知的新消息可能包含更新/撤回，旧条目的当前有效性不能自动保证，展示时需标为不确定，不能再把旧值当当前事实。既有撤回墓碑保持；有独立新来源支持的后续条目可继续生效。后续 NONE 不能抹掉 unknown 区间。

初始化失败使用真实 genesis 加 unknown；后续预定 writer 和回复位置继续，不能把整个 owner 自动变为结构性不可评价。模型来源引用错误与真实来源/快照被篡改不同：后者依然是完整性停止。只对 worker/传输技术失败按同一请求和冻结预算重试。输入超限不能静默删源；记录容量失败后可继续回复。参考实现 `data/state_failure.py`，不会注入正确参考状态。

## 预定唯一交接名称

共同目录：`/opt/tokkio-data0/naa/20261129/handoff`。

- B 实际接口：`B_STATE_INTERFACE_FOR_A.json`。
- A 事前 READY：`A_STATE_JOINT_READY_FOR_B.json`，protocol `naa-state-joint-ready-v1`。
- B 最终封存：`B_STATE_JOINT_SEALED_FOR_A.json`，protocol `naa-state-joint-sealed-v1`。

READY 必须绑定实际 A 回执、B 回执/接口、执行 HEAD、manifest、bundle、材料、overlay/政策及评分配置的完整 SHA；当前只能声明 CPU 准备完成，不能替代研究者 GPU 批准。SEAL 还需实际 run/result_kind、终态和输出清单 SHA。旧系统 STOPPED、旧 manifest 或其他文件名不能被默认接收。

## 评价身份（原件保留）

- overlay：`a_state/joint_evaluation_v1`。
- overlay FREEZE SHA：`d7e82e747cfbe6e5b1626b37aaafc5257e8c4a7093c619d2444362b392c4f089`。
- 新政策 canonical SHA：`fdad18d7f1451e0ebcb161ea0c3f4f7db978e34b95f6e4832d669702b0f85e05`。
- 政策文件 SHA：`624fccd7ded3779550609ecbc8ac40f1a6f23bad09c55a8ce1e1e6e1e33f2971`。

保留原12组人评任务身份及原来源材料。修订只更新对应任务的有效评价合同，不重选配对；没有实际独立人工审查时继续如实标记，不能阻塞 CPU 开发。

B 的唯一新执行包尚待交接。本文件不是“已验收 B 包”的替代，最终资源申请将使用实际 CPU 端到端封存和评分适配结果填入双边身份；不会根据尚不存在的执行产物写 READY。


## 可直接复用的实现与已完成的检查

`data/semantic_state_ops.py` 提供一个具体、可重放的紧凑模型接口：模型只写语义操作与 `source_order`（可选精确引文），宿主从实际已供给的合法用户消息确定 source_id、SHA、字符坐标、speaker 和 valid_from。`self` 实体绑定当前 owner，不允许模型提供陌生 owner 或猜测 hash。使用 `semantic_writer_messages` 及 `bind_semantic_delta`；保留原模型文本，不能把宿主补全的 JSON 当成模型原始输出。

`evaluation/state_joint_replay.py` 以原始输出重放状态；失败时调用 `failure_snapshot`，随后继续预定位置。`render_with_gaps` 明确展示缺口，包含“首次初始化即失败、没有任何已知条目”的情况。B 可直接采用这些函数，或在最终接口中提供相同语义的唯一确定性适配；不能同时把两套 writer 当作两个方法运行。

`evaluation/state_delivery.py` 核验实际 messages、native token IDs、g_id、decode 与物理请求身份，并检查状态文本真实存在及三个增强臂的共享状态、预算和 RS 机制。`state_seal.score` 新增显式 overlay/replayer/delivery 钩子和独立 plumbing 模式，默认旧评分路径不变。plumbing 模式拒绝语义评分、禁用科学配对结果，不能成为模型能力结果。

相关新增/既有接口测试共 **35 项通过**，覆盖状态失败后继续、旧快照保持、unknown 缺口不可静默抹去、真实请求未带状态时拒收、token 不一致拒收、不同 RS 机制拒收、旧 manifest 封存事件拒收、模型来源引用的确定性补全、plumbing 与真实评分隔离。

实际合法来源检查：52 个初始化蓝图、1182 条用户消息均经紧凑 writer 格式和本机 Qwen tokenizer 编码；空前态请求前缀最大 **2746 tokens**。该数是 CPU 接口检查，既不是最终动态请求最大值，也不是状态模型能力。没有调用模型。原 material_v4 的数据和 hash 不变。

原12组人评身份保持，3份入选材料更新了对应合同；实际独立人评仍为0。另外定位了28个同题旧固定系统回复作为可选历史参照，仅在私有目录留存，不增加主方法臂或调用。

最终 B_STATE_INTERFACE_FOR_A.json 尚未到达时，这些结果不构成 B 包的端到端验收，也不能据此生成 A READY。最终共同申请所需的执行 HEAD、manifest、bundle、三种 decode、预算和双边回执须来自实际唯一 B 包。
