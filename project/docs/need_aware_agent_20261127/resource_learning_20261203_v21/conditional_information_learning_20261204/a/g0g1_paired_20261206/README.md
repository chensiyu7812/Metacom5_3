# G0/G1实际配对分析：104视图，92来源家族

**固定G1有局部行为改善，但没有建立整体可靠性提升。** 行为落实12对改善／5对退化；事实任务帮助13／9。至少一个维度存在实质错误的回复25→27，严重错误回复3→3。错误注释91→72与可靠性不是同一个指标。

B已在原104评价冻结后合法释放映射和原始封存。本轮只读归属、聚合原104对AI评价和163条注释，没有重评或新模型调用。完整输入、208条原回复、原标签及映射承诺均已核验，两个系统的原始输入token IDs和decode相同。不是人工金标、正式测试或独立泛化结论。

- [实际结果、六维变化、来源差异与能力证据](RESULTS_ZH.md)
- [全量公开聚合统计](PAIRED_STATS.public.json)：六维5×5迁移、原等级计数、按来源的家族配对区间、错误类型／严重度／注释与回复分母。
- [固定分析规则](ANALYSIS_CONFIG.public.json)：事后探索性，不冒充预注册；unknown保留，双视图家族先聚合。
- [降级机制的有限讨论](FALLBACK_DISCUSSION_ZH.md)：仅复用既有证据，不实现路由或新增实验。
- [核验摘要](VALIDATION.public.json)、[私有artifact manifest](ARTIFACT_MANIFEST.json)：私有可读页包含完整104对证据；原文、完整回复和逐项模型对应均不公开。
- [只读配对统计代码](../../../../../../scripts/need_aware/g0g1_frozen_paired.py)与[5个可移植检查](../../../../../../tests/test_need_aware_g0g1_frozen_paired.py)。代码验证B释放和哈希后才读映射，不访问权重或调用模型。

公开代码验证（已有开发依赖即可，无模型依赖）：

```bash
PYTHONPATH=project/src python -m pytest -q -o addopts= \
  project/tests/test_need_aware_g0g1_frozen_paired.py
```

持有合法私有封存的研究者可复算；输出必须为新位置，不覆盖旧封存：

```bash
python project/scripts/need_aware/g0g1_frozen_paired.py \
  --handoff /合法私有副本/handoff \
  --frozen /合法私有副本/blind_frozen \
  --config project/docs/need_aware_agent_20261127/resource_learning_20261203_v21/conditional_information_learning_20261204/a/g0g1_paired_20261206/ANALYSIS_CONFIG.public.json \
  --private-out /新位置/private --public-out /新位置/aggregates
```

原B交接和seal内绑定的是本机原绝对路径；原机可直接复算，异机须保留对应合法路径挂载，不能声称仅凭公开汇总就能重建私有来源。公开仓库不提供私有内容下载链接。

原G1、J1、104冻结评价及冻结后接触记录不改；PR80/81正式48理解诊断与PR83另一份48槽位Generator匹配清单均保持待执行。当前NLI路线及GCU后端继续收口，没有新生成、训练、GPU、下载、外部模型API、正式测试访问或router实现。不自动合并或修改main。
