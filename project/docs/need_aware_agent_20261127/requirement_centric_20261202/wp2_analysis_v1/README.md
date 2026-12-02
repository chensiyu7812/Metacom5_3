# RC-WP2-binding-dev-v1：完整分析交付

先读[中文研究报告](REPORT_ZH.md)，再按需要查看[完整统计](STATISTICS_ZH.md)、[有限机制诊断](MECHANISM_ZH.md)与[脱敏真实案例](CASEBOOK_ZH.md)。主比较始终为48位置，20份SA回退也在其中；28份有效绑定子集不替代主结论。

执行代码保持`d9da8c52d568cc025e6ffea37ddada3df28f0561`。本目录仅包含A的分析和证据，没有算法修改、生成器调用、训练或补跑。所有主评分在读规划前锁定；分数来自AI辅助评价，0次独立人工审核。事后诊断另列。

## 可复算文件

- `data/primary_scores.csv`：144条最终回复的H、五轴、实际错误标签及摘要；`critical_constraints.csv`保留全部C条款。
- `data/rating_rationales.jsonl`：每条评分理由和脱敏短引文；不是完整私有会话。
- `data/logical_calls.csv`：240条逻辑记录，包含复用、无效规划、长度停止及输出摘要。
- `data/physical_calls.csv`：220条真实账本调用的token和耗时，无完整文本。
- `data/valid_SA_diagnosis.jsonl`、`invalid_SA_diagnosis.csv`、`unknown_fact_references.csv`、`P_truncated_diagnosis.csv`：28有效、20无效及16截断逐条诊断。
- `data/case_index.csv`：全部48位置的三臂回复摘要与规划摘要，12例在案例册展开。
- `PRIMARY_LOCK.json`、`AUDIT.json`、`data/resource_provenance.json`：评分顺序、冻结合同、原密封输出及B成本更正身份。

在本目录执行：

```bash
python recompute.py /tmp/rcwp2-recomputed
python recompute_cost.py /tmp/rcwp2-recomputed
python recompute_mechanism.py /tmp/rcwp2-recomputed
python validate_analysis.py
```

三个复算脚本的输出应与`tables/`逐字节一致。主统计环境为Python 3.13.2、NumPy 2.3.2；bootstrap使用`numpy.default_rng`（PCG64）、seed=20261201、10,000次整族重采样和百分位区间。成本与机制汇总只需Python标准库。`render_tables.py`可从这些数据重建两份中文附表；`plot_results.py`用Matplotlib生成PNG/SVG，绘图不是统计复算的前提。

复算能检查标签合取、分母、配对统计、账本归属和呈现一致性，**不能把AI语义判断变成人工真值**。原始材料、初评/盲态更正、完整规划与回复留在私有审核包，通过摘要对应；无效规划没有事后修复版本。绘图依赖曾在本次私有分析目录单独安装，没有更改B运行环境。

## 研究身份与来源

本分析承接[PR #52 A材料与复验](https://github.com/chensiyu7812/Metacom5_3/pull/52)和[PR #53 B实现与密封运行](https://github.com/chensiyu7812/Metacom5_3/pull/53)。主方案仍是[PR #49固定提交](https://github.com/chensiyu7812/Metacom5_3/blob/3d5652e37ff23786769f7425496f798212960ce8/project/docs/need_aware_agent_20261127/requirement_centric_20261201/MASTER_PLAN_ZH.md)，后续研究者指令限定为此次S/P/SA同证据绑定比较。

历史来源为已有PersonaMem-v2开发资产，固定版本`ed956dea41521fc4499acbc63f966e0fd3c053ba`，CC BY 4.0，包含合成会话；公开引用与来源审核记录见[材料来源说明](../../requirement_centric_20261201/wp2_v1/README.md)。当前任务是研究构造，原三份Skill仍仅按本次批准的私有、非商业、非临床用途使用。本目录不再分发Skill全文或原始对话，模型短引文做了姓名/地名替换。
