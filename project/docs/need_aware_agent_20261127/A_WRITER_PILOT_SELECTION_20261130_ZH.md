# A：8 个 Writer 与 6 个后续对话位置的事前冻结

2026-11-30 JST。依据研究者对 PR #41 的收口指令。A 只选择现有位置、冻结评价和核验 B 的唯一实现；B 独占执行代码、共同 Generator 修改及唯一 manifest。此文件不是新研究方案，也不是资源批准。

## 已完成材料

复用 material_v4、原真实状态实验及 PR #41 证据，固定如下位置。W 编号与原 88 条 Writer 顺序相同，不是新生成的状态或新任务。

| 状态链 | Writer 位置 | 真实连续性与覆盖 | 后续真实验证位置 |
|---|---|---|---|
| 本人约束／第三方 | W04→W05→W06→W07 | 原短历史完整初始化；本人恐高与姐姐偏好；中间词义问题的合理空操作；最终请求后写回。重要性检查含既有相机及摄影目标，不能把每个历史问题长期化 | 原 T26，t0/t1/t2 的 Controller 与 Generator，共 6 次调用 |
| 偏好变化 | W22→W23 | 从原 W22 真实前态开始：空 entries、5 个未处理缺口。处理明确的新旧电影偏好及当轮煮蛋问题 | 原 T27，t0/t1/t2 的 Controller 与 Generator，共 6 次调用 |
| 撤回／信息取舍 | W38→W39 | 同一历史从空 genesis 开始的前两个连续块；含跨块撤回、草稿边界和朋友主体。没有跳过中间块 | 只检查真实状态生产；不新增问题，不声称完成后续整库初始化 |

合计 **8 Writer（3 初始化、5 更新）＋6 Controller＋6 Generator＝20 个逻辑调用**，3 条状态链、2 个原有三轮案例，67 条原 user 来源交付记录。没有重建24题、重评分144位置或重审全部88 Writer。

偏好链的前态并没有成功存下旧偏好，因此只能检验明确变化的理解与后续遵循，不能宣称成功替换了已有 active 旧条目。撤回链只处理原前两个初始化块，不代表整段历史已消化。W07 在最终回复后发生，没有后续收益观察。三个限制均进入机器可读合同。

本机材料位于 `/opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1`：

- `runtime/`：仅合法对话、原 owner/cutoff/坐标及真实起始快照；当前 Writer 只接收本步来源，不能提前读取未来用户消息。
- `evaluation/old_outputs8.private.jsonl`：8 个真实旧输出、实际旧前态与来源，供一次 CPU 回归；不得放进新推理输入。
- `evaluation/replies6.contracts.private.jsonl`：直接复用两个原三轮案例的6份有效合同，逐份 hash 绑定，不改评分要求。
- `evaluation/source_targets.private.jsonl`：仅针对本次8位置的21个来源要点。这是本次预定检查表，不是重新审查原实验的21个来源点；同时必须检查真实新状态的其他有效条目，不能只查目标关键词。

[公开选择与身份](writer_pilot_a_20261130/WRITERS8.jsonl)、[状态链顺序](writer_pilot_a_20261130/CHAINS.json)、[冻结清单](writer_pilot_a_20261130/FREEZE.json)均不含原始回复。

## 评价规则与可解释范围

完整政策见 [POLICY.json](writer_pilot_a_20261130/POLICY.json)，canonical SHA 为 `f48e705ab621de34835bb4138f70a7843ce8d6659c109e29f081537450f8f371`。

分别记录协议接受、来源忠实、主体/范围/时效、必要信息保留、错误长期化、更新撤回、unknown/gap；通过宿主仅代表协议接受。所有被维护、变更、撤回的实际条目均按真正交付的来源核查。合理空操作可以通过，不要求出现特定动作字符串；也不能因返回 NONE 就认定维护正确。

对6条新回复复用原任务完成、事实、约束、误用、必要澄清、技能执行及实际帮助合同。核对 Controller/Generator 的实际消息和原生 token，确认状态内容送达，再审查是否落实为回复；hash 或关键词出现不等于成功。各步使用新模型生成的真实前态和同链前序回复，不注入参考状态，不拼接旧输出为修复成功链。不得因语义错误重试。

分开报告模型调用失败、协议拒绝、完整性致命错误、未执行、语义失败及 unknown；计划分母固定为8与6，后续失败保留。该小包只有一个修复候选，不是四臂效果比较；旧输出仅作历史参照，提示变化后的差值不当作状态贡献。三个刻意选择的开发链不用于显著性、等效或泛化主张。

完整成本包括初始化、更新、控制、原文读取、状态组织、生成、写回恢复、加载关闭及所有重试；分别计 token、GPU墙钟及可得端到端计时，不只计算最后一次 Generator。原8个旧 Writer 的生成时间为222.67秒，可作为 B 核算的历史参考，不能承诺新紧凑 Writer 的真实成本。建议由 B 在同一申请内核算至多24次物理尝试、4次技术重试、1次加载和1000 GPU秒是否足够；不足时如实说明，A没有创建或批准该资源包。

## B 唯一实现的接收与一次 CPU 验收

本机已原子交付 `handoff/A_WRITER_PILOT_SELECTION_FOR_B.json`。统一回传文件是：

1. B 提供 `handoff/B_WRITER_PILOT_INTERFACE_FOR_A.json`：唯一已提交执行 HEAD、干净工作树、manifest/bundle/运行环境/模型/decode 身份、失败与后续处理、实际 CPU 回归入口及回执、唯一联合申请路径。
2. A 针对该唯一版本运行上述8个真实旧输出的 CPU 回归，逐项保留原 bytes、实际旧前态和来源；核对新实现的实际状态传输及6位置的输入接线。旧输出与新 wire 不兼容时明确记录，不要求把全部旧输出宽松接收。合成接线结果只能叫 plumbing，不能叫模型能力。
3. A 出具 `handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json`，只绑定实际验收过的版本。共同资源申请由 B 在 `WRITER_PILOT_JOINT_REQUEST_20261130_ZH.md` 中维护，A 回执附于同一文件／包；不另建 A manifest，也不使用旧 STATE_JOINT 的 READY/SEAL。

截至本次材料冻结，尚未收到 B 的本轮修复代码与接口，**没有签发新实现验收通过或 GPU READY**。原 `B_STATE_INTERFACE_FOR_A.json` 属于已结束的320调用包，不能替代本轮交付。只有 B 实现实际交付后才能完成第2、3项；这不是新的研究方向审批或额外资格阶段。

## CPU 材料检查与保留

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' \
  /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python \
  project/scripts/need_aware/prepare_writer_pilot_a.py \
  --out /opt/tokkio-data0/naa/20261130/a_writer_pilot/selection_v1 \
  --public project/docs/need_aware_agent_20261127/writer_pilot_a_20261130

PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' \
  /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -m pytest -q -p no:cacheprovider \
  project/tests/test_need_aware_writer_pilot_selection.py
```

第一个命令已经执行，目录存在时拒绝覆盖；需复算时使用新的私有临时输出目录，勿覆盖现有冻结材料。材料检查不等于 B 新实现验收。构建时遇到一个 Python 保留字参数名错误，在创建输出前修正；没有影响任何冻结资产。

本轮5项材料测试通过，8个旧输出与原前态、3个起始快照、67条来源及6个原任务位置身份一致，私有与公开冻结文件 hash 均通过。[实际材料回执](writer_pilot_a_20261130/A_MATERIAL_CHECK.json)和[交给B的接口文件副本](writer_pilot_a_20261130/A_WRITER_PILOT_SELECTION_FOR_B.json)明确保留 `B_new_cpu_acceptance=pending`，没有以材料测试替代新实现回归。

旧任务、评分、12组独立盲审包与所有历史负结果保留。当前没有新增模型结果，没有 GPU、训练或正式集访问；没有向 B 工作树写入执行代码，也没有启动自动等待或实验程序。

## 研究者采用20调用方案后的接收约定

研究者已采用本材料，要求B适配PR #43。A未改任务、来源或评价合同。当前可见的PR #43提交 `ec407ce8f435f651fb0d0a3d6a5a4ac31264bb13` 仍交付原24调用候选；本机尚无 `B_WRITER_PILOT_INTERFACE_FOR_A.json`，因此没有对旧候选执行本轮验收，也没有生成通过回执。

已将[本轮事件与接收字段](writer_pilot_a_20261130/A_WRITER_PILOT_EVENT_CONTRACT_FOR_B.json)交给B，要求其唯一新接口回显以下路径：

- B最终封存：`/opt/tokkio-data0/naa/20261129/handoff/B_WRITER_PILOT_SEALED_FOR_A.json`，protocol `naa-b-writer-pilot-sealed-v1`。
- A验收回执：`/opt/tokkio-data0/naa/20261129/handoff/A_WRITER_PILOT_RECEIPT_FOR_B.json`；只在实际验收后写出。
- A结果目录：`/opt/tokkio-data0/naa/20261130/a_writer_pilot/model_evaluation_v1/seal-<完整export-summary-SHA>`。
- A评价完成事件：`/opt/tokkio-data0/naa/20261129/handoff/A_WRITER_PILOT_EVALUATION_DONE.json`。

全部绑定新run_id、执行HEAD、manifest文件与canonical SHA、bundle、固定selection和policy SHA；不复用旧实验事件，不接收错包。B回显前只表示A已发出约定，不能宣称双边已完成。收到唯一20调用包后，再进行一次8个真实旧输出CPU回归及实际接线验收，回执加入B维护的同一份资源申请。当前没有等待进程，没有后台验收或GPU授权。
