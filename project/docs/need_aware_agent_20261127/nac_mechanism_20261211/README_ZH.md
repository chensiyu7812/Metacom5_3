# NAC：E1 准备、机制证据与数学方法审查

2026-12-11，Codex A。[draft PR #123](https://github.com/chensiyu7812/Metacom5_3/pull/123)，[首批发布与读回收据](GITHUB_INITIAL_PUBLICATION_RECEIPT.json)。本包接续 PR #120/#121/#122；研究者已更正 **E1 尚未运行**。本轮完成可独立推进的证据复核、专项数据、数学审查及人工试标准备，未启动模型、未修改旧结果，也未选定核心创新。

|交付|实际状态与入口|
|---|---|
|E1|[状态、冻结规则与复算入口](E1_RESULTS_ZH.md)；0 输出，效果／成本为 null；等 B 实际匿名交接|
|状态—行为证据|[24 行私有矩阵的公开结构与分析](STATE_BEHAVIOR_EVIDENCE_MATRIX.md)；[原 ATTR 复算](ATTR_RECOMPUTED.json)、[CSV](ATTR_EFFECTS.csv)、[SVG](ATTR_EFFECTS.svg)、[PNG](ATTR_EFFECTS.png)|
|数学先行研究|[18 项对照矩阵与关键公式](MATHEMATICAL_RELATED_WORK_ZH.md)，含 ESCA、D²RCU、MemCalib、MemAdapter；[来源收据](LITERATURE_SOURCE_RECEIPT.json)|
|专项监督|[v0.2 pilot1-r3 数据卡](MECHANISM_DATA_CARD_ZH.md)：32 fit 家族、136 候选、14 条修订、6 条计划边；[质量收据](PILOT_QUALITY_RECEIPT.json)|
|方法候选|[数据可行性、竞争基线和否证条件](MATHEMATICAL_CANDIDATE_FEASIBILITY_ZH.md)；[对 B 97fe21b7 的数学与协议回应](A_B_MATHEMATICAL_REVIEW_ZH.md)|
|人工试标|[20 家族双评审材料](HUMAN_EVALUATION_PREPARATION_ZH.md)；[0 真人／0 评分收据](HUMAN_PREPARATION_RECEIPT.json)|
|验证与断点|[CPU、封存与隐私检查](VALIDATION_RECEIPT.json)、[B 原生 CPU 编码](B_NATIVE_CPU_RECEIPT.json)、[下一实际工作断点](RESEARCH_BREAKPOINT_ZH.md)|

旧 ATTR 的审核状态增量为 +3.33 pp，区间跨 0；审核计划增量为 +23.33 pp，95% 家族区间 [3.33, 46.67]。这支持检验条件如何进入具体行动，但不能认定 Policy 为唯一根因。既有 GEVAL/ATTR 仍为 AI 评价；新银标数据亦未经过独立语义验收。普通 SFT、masked 多标签和决策损失均有成熟先例，本包不把它们重新命名为原创算法。

公开仓仅含报告、代码、聚合统计、图表和脱敏收据。原文、gold、逐例评价、私有矩阵与盲评映射保持在 [私有制品索引](PRIVATE_ARTIFACTS.json) 指向的共享根；公开材料不包含这些文件。旧 v0.1 保持原封存。`pilot1`、`pilot2` 为已封存审计版本，最终使用 `pilot3`，不得拼接计数。

全部新增程序位于 `project/scripts/need_aware/adaptive_v1/a/`，契约位于 `project/src/metacom_pm/need_aware/adaptive_v1_data/`。图表复算只读取公开 CSV：

```bash
python project/scripts/need_aware/adaptive_v1/a/plot_mechanism_attr.py \
  --csv project/docs/need_aware_agent_20261127/nac_mechanism_20261211/ATTR_EFFECTS.csv \
  --out /tmp/nac-attr-figure
```

原文与逐例复算须由有相应私有权限的研究者执行；公开数据不能独立重建全部私有评分，这一限制不以伪造脱敏样本弥补。
