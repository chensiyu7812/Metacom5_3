# PR80 六任务/48调用预算的有限修订

依据2026-12-05本次用户指令。原PR80合同、材料和1024思考设置保留作为历史版本；本修订只覆盖待运行解码预算，不改变任务、输入、探针内容或辅助。原计划 SHA256 `954dd68eb4317f64ef1563c27bf5e835e7126d19f77d777bc8ae2ab1eae7fb3b`。

| 原调用组 | 数量 | 新token上限 | 本次变化 |
|---|---:|---:|---|
| G0 S0N0/S0N1/S1N0/S1N1 | 24 | 1024 | 无 |
| G1 NORMAL | 6 | 1024 | 无 |
| G0/G1 PROBE | 12 | 2048 | 保持PR80已有2048 |
| G0 THINK | 6 | 8192总新tokens，greedy | 从1024提高，thought与final共用总上限 |

合计仍为6任务、48次、最多1次尝试/调用，新增调用0。输出token上限总和由61,440变为104,448，增加43,008。这是上限算术，不是实际GPU秒数或已经批准的预算。30次普通自然生成仍为1024，探针不回填自然回复。

`CALL48_OVERLAY.jsonl` 位于 `/opt/tokkio-data0/naa/20261205/a_blind_gcu_v1/contract_amendment/`，逐条绑定原call_id、原logical identity和messages hash；另给amendment hash，不冒充旧运行身份完全未变。原48个call_id与输入字节不变，只有6条decode.max_new_tokens变化。新运行请求须由B合并overlay后重新绑定；此处不是可执行请求。

六次THINK现在属于**额外计算预算诊断**，同时改变模式和允许计算量。不能把与1024非思考的差值解释为同预算模式收益或纯内部因果推理改善。B需逐条核算input tokens+8192的上下文容量；原上下文若不足，不能截断输入或减少总预算来悄悄跑。分别记录thought/final tokens、wall time、GPU秒、终止原因、无最终答案；失败不自动重试。

待B恢复核算并执行原合同允许的工作；当前不取得GPU批准、不运行模型、不读取G1 adapter身份。已完成G1训练的用户说明被接受，旧材料中的PENDING历史字样不推翻该事实；运行绑定仍由B负责。

M0原负面诊断及封存不动；M1、G2、在线RL继续暂缓，不再围绕近共线关系损失调参。四联合场景及GCU候选都不自动添加到48次调用。

复建只用标准库且只产出overlay：

```bash
python project/scripts/need_aware/probe_budget_amendment.py \
  --original /opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/understanding_probe_v2/PLAN48.private.jsonl \
  --out /新的私有输出目录
```
