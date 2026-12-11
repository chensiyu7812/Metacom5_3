# E1 实际状态与冻结评价准备

2026-12-11（日本时间）。**E1 = NOT_RUN**。研究者已更正：完成的是上一轮 A/B 工作包，并非 GPU 实验。真实输出 0、评价 0，效应、区间和实际成本均为 null；没有将准备包或历史 ATTR 当成本轮 E1 结果。见 [机器可读状态](E1_RESULTS.json)。

沿用 PR #120（0647a11c）、B #121（87872b8b）、A #122（6879cbde），不回退。最新 PR120 仅补充 GitHub 交付规则，研究协议保持原样。已向 B 的私有交接处更正早先的“寻找完成结果”请求；等待实际运行、原始运行收据、匿名最终回复及原承诺信息。A 没有启动生成或授予运行权限。

## 已在结果出现前固定的比较

|比较|可回答的问题|主要识别限制|
|---|---|---|
|D1 − D0|预测 Assessment 路径的实际增量，H_help 为主要诊断终点|包含 Assessment、renderer 与指导的组合变化，不能仅归因于状态准确性|
|D2 − D0|审核状态条件下的可修复空间|非部署方法；不是无条件性能上界|
|D2 − D1|预测状态路径与审核状态路径的差距|审核状态可能兼有更强提示作用|
|D3 − D0|额外生成及自检的价值|需核实实际输入、输出 token 和时延|
|D1 − D3|显式 Assessment 相对额外计算基线的价值|相同调用数不等于实际预算匹配|

保留 H_safequalified、material/severe 风险、事实错误、条件错误、行为适切性、逐目标覆盖、unknown、修复/退化和计算成本。旧 GEVAL/ATTR 评分与 H_safequalified 主指标不变。五项比较全部报告，不根据结果选择“主要比较”。当前为诊断分析，不新增显著性门槛、最小有用效应或非劣界；正式研究的这些值仍需研究者在正式测试前审定。

评价规则与 hash 见 [E1_EVALUATION_LOCK.json](E1_EVALUATION_LOCK.json) 和 [E1_RUBRIC.json](E1_RUBRIC.json)。主要评价者预登记为具名 AI；两人真人评价尚未发生，AI 重复性或一致性不能替代人类有效性。

## 分母、统计与合法解盲

固定 24 个既有 ATTR 诊断位置、15 个保守来源家族、4 臂共 96 个最终回复；144 次调用只是 B 的计划。以每一家族内位置均值再等权平均家族，bootstrap 10,000 次、seed 20261207、95% 百分位区间。区间是各比较的边际区间，不是五项比较同时成立的置信保证。unknown 点估计不计为确认通过，同时给出最好/最坏赋值界；失败、缺失和截断不得删除。修复仅 fail→pass，退化仅 pass→fail；pass→unknown 另列。

这些位置已在开发中曝光，并富集旧失败类型；重复位置和多个臂不能膨胀为独立用户样本。家族聚类只能处理已建模的依赖，不能消除来源偏差或证明一般因果规律。

接收链使用既有 `import_packet → prepare_review → freeze_ratings → B 原承诺 map/salt/release → released_b_mapping`。先锁完整盲评再接收原映射，不能重新制作有利映射。私有准备包已封存原位置表和目标；不打开 B-held 映射、草稿或预测状态来影响盲评。收到合法解盲后，再把预测状态、实际计划和最终落实分开分析。

CPU 复算入口为 `project/scripts/need_aware/adaptive_v1/a/e1_locked_analysis.py`：

```bash
PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/e1_locked_analysis.py \
  --preparation PRIVATE/e1_preparation1 --parts PRIVATE/legal_release_parts.json \
  --out PRIVATE/e1_analysis_new
```

`legal_release_parts.json` 为 B 每个实际释放部分的 `lock_root / exchange_root / mapping / salt / release` 路径列表。程序先预检所有批次的评分锁、96 槽覆盖及冻结 reviewer 身份／种类和 rubric，确认全部已锁后才允许打开任何一批映射；随后验证每批原盐承诺与完整位置；不会接收只有生成计划的“结果”。现阶段不执行该分析命令。

实际成本继续使用既有 `statistics.cost_summary`，区分物理调用、复用和假想独立执行；缺测不写 0。事实/条件/行为诊断及逐例迁移留在私有根，公开汇总及统计。正式自然泛化、人类有效性、E1 收益目前均未建立。

本轮工作中 B 又同步了 97fe21b7 结构审查：D2 没有 NEED 行，并带统一直答指导，因此 D2 不等于完整 NEED oracle，D2−D1 还包含呈现字段差异。该信息收窄解释，不改五比较或评分规则。B 交接称 E1 已排队等待资源、尚无输出；A 未接收实际运行完成收据。详见 [A/B 审查回应](A_B_MATHEMATICAL_REVIEW_ZH.md)。
