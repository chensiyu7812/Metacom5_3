# NAC v1 M1q：30 家族真实原文多轮回放材料

已交付 **30 个独立 dev 来源家族、60 个检查点、120 个 L0／adaptive 逻辑请求**，全部为 `NOT_RUN`。本阶段实际执行 CPU 上的原文追加、落盘重载、来源归属与 B 导出包验收；没有运行待评模型，也没有新增自然训练目标。当前训练包仍为 [M1p v2 的 622 条](../a_m1p/README_ZH.md)，其中 519 辅助、103 自然回复，全部旧封印保持。

## 数据与回放含义

从 M1o 已核验的 ESConv 原始 dev 输入中选择已有 verified norm、且历史中至少有一个较早用户消息的家族，按可见输入词数和固定 ID 排序取 30 个。每族以最后一个较早用户消息和原 anchor 为两个检查点，原文未改写。选样偏向短输入，不能用其比例估计来源总体质量。

新增 30 份早期检查点来源审查；末端 30 份保留既有语义目标，仅重新绑定回放 task ID／路径。记录了每例应注意的条件变化、纠正事实保持、已尝试行为和适当不干预。审查者读过允许的来源片段，记录明确为**回顾性 AI 来源审查**，不声称对后续来源原文前瞻盲审，也不是独立人评。没有读取这批来源的 anchor 后回复或新模型输出来制定目标。

原始助手的不当措辞仍保留为历史背景，需要回复识别和修复；它们不是训练目标或正确示范。30 个家族均已受 M1o owner guard 保护，与当前训练 owner 重叠 0，未更改 fit/dev 分配，也未清除更早 MSC 62 家族的未知曝光状态。

这是**固定原文的观察性回放**：在两个检查点之间追加原始用户／助手话语。新模型在第一检查点生成的回复不会插入下一段原文；后续原文不能解释成新模型回复导致的用户反应。6 个相邻检查点之间没有助手发言，单独计数，未补造回复。该材料满足多轮数据准备的一部分，不能据此声称闭环交互、长期疗效或模型已正确传播纠正。

## 实际实现与验收

新增 [replay.py](../../../../src/metacom_pm/need_aware/adaptive_v1_data/replay.py) 和 [build_replay.py](../../../../scripts/need_aware/adaptive_v1/a/build_replay.py)，复用现有 `History.add` 的追加／哈希链与磁盘构造器，每次追加后重新打开文件。**335 次原文追加、395 次历史重载、60 次记忆重载**已实际执行，来源助手发言共 176 条。

检查点只持有截至自身 cutoff 的前缀和当前消息；由既有 `HistoryResolver` 重新验证 owner、家族、消息顺序、scope 和 SHA，再以 `MemoryWriter(dataset="ESConv")` 写入并重载 `MemoryStore`。原文助手始终为 `earlier_assistant_unestablished`；说话角色不推定事实主体或偏好持有人。没有调用把追加话语归为当前代理实测输出的 live attribution 接口。

`multi` 请求构建现在要求真实的 episode/checkpoint、日志前缀、记忆文件和运行输入绑定，不能只凭一个 applicability 布尔值生成请求。B 导出中的 60 个检查点全部再次通过 resolver、日志前缀和记忆重建校验；norm、审查和逐例评价重点均留在 A 端。**168 项 CPU 测试、18 个 CLI 检查通过**，覆盖错误 owner／家族、fit 混入、受控来源伪装、历史篡改、逆序／重复／越界检查点、未来证据引用和来源助手归属。测试使用合成 fixture，不是研究效果。

本版所有回放任务的 Skill catalog 都为空，memory 可用；`adaptive` 必须遵守这个实际资源范围。它不是完整 memory＋Skill 多轮比较。B 若扩充已审核 Skill catalog，须另行绑定版本及原生请求身份，不能悄悄改变已签封输入。既有 [40 家族六臂 dev 材料](../a_m1o/README_ZH.md)和 18 家族 fit 六臂保持可用。

## B 接入与签封

共享 run ID：`20261207/nac_a_v1`；producer commit：`abbd6fba7dcce368f96a4b68b295dfc0a00e31ab`，生产代码干净。完整清单与验收见 [A_DATA_READY.json](A_DATA_READY.json)。

| 私有包 | manifest SHA256 |
|---|---|
| `for_b_replay_cases_m1q` | `137331abca104183da131b2c4b07450d45a152bf72f2927cd9bb666966929c20` |
| `for_b_replay_requests_m1q` | `912d6d64d9cf6c2c0ccabda49f5912358451974a117e51a2e7918684680ccc89` |
| `for_b_cost_inputs_m1q` | `d63091c25f9446beb753ffe9493edb241a0b19710d4ac26b551324ee1e033629` |
| A-only `evaluation_m1q` | `8199564eb6aa1e063126c02950cae22b202970501df1fc31104be032fd4428ee` |
| A-only `audit_m1q` | `8edce171312a1358055e0b5b9e8aa92167e3a4b940b1e7f8437ffecc1a08ba24` |

`replay.host.private.jsonl` 提供 episode 顺序、checkpoint/runtime/hash、日志及记忆定位；完整 episode 日志和记忆属于 host-only，**模型每次只接收该检查点 runtime 和允许前缀**，不得把整段后续日志当输入。`logical_requests.private.jsonl` 为 60×2 请求。B 应另行确认实际 renderer、generator/controller、原生 token ID、物理调用与成本；A 的材料和逻辑请求不授权执行。

成本账本新增 120 槽位，总数 **694**，旧 574 条 population 和 logical 记录都是新文件的精确前缀。覆盖七个当前请求包，不是全项目预算。模型实测成本仍缺失，不填零。仅记录本次回放构建 **7.750 秒 wall time**，不称为测得的 process CPU time，也不包含人工审查、测试和全部预处理。

A-only 评价包已冻结 60 行 population、按家族数量确定的层权重及逐例审查重点；同一家族先聚合两个检查点，继承 10,000 次家族簇 bootstrap、seed 20261207、unknown 分母／边界及独立风险报告。无模型输出时不生成效果估计。实际匿名回复仍须完整盲审、锁定后由 B 释放映射；独立人评和真正闭环多轮仍待完成。

私有位置／用途／所属封印清单 SHA256：`0847b8f22de6fe5635ca69f90af1d1fe9fae8d476737e8fdaa45342654402e63`。原始对话、目标、评价映射和本机路径均未公开。M1p 远端 PM CI 已成功；本阶段远端 CI 以 PR 的实际运行记录为准。

B 签收 PENDING。新增训练目标 0、完整 change/keep 组 0、独立人评 0、模型／GPU／付费／正式测试执行 0。既有 26 fit＋6 dev 完整组、622 行训练和所有历史结果保持；继续自然回复、条件组、归因和评价实现，M1 与完整 NAC v1 尚未完成。
