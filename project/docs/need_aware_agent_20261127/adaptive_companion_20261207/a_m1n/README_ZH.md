# NAC v1 M1n：风险、一致性及实际成本实现

本阶段交付可执行统计代码和绑定已有数据包的成本账本。`analyze.py` 在既有盲评锁定／B 映射释放后增加独立风险报告，可接入固定评分分工表和次要比较；`audit_cost.py` 核对固定逻辑请求与实际执行记录。没有模型输出或新评分，也没有把工程测试当研究效果。

## 已实现的计算

**风险**：严重错误与 material-or-severe 分开报告绝对数、来源／层内家族簇 bootstrap 差值与区间。先族内平均，unknown 留在固定分母并另报赋值上下界，不以帮助得分抵消风险。默认 10,000 次、seed 20261207。另报“家族内任一事件”的 Wilson 区间包络；它是不同于逐回复风险的估计量，近似、未加层权，不能拿来替代主风险差或安全证明。零观察可能导致 bootstrap 退化，但不代表零风险。[NIST Wilson 公式与示例](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)。

**评分一致性**：pass／fail／unknown 使用名义尺度 Krippendorff α，不虚构等级距离。实现多人及缺失评分的 coincidence 权重，报告原始一致率、混淆表、已知二元子集、分歧 ID，以及缺一人／双方缺失的覆盖。单一类别导致 α 不可定义时返回空值。AI、人类和混合结果分列；元数据不能证明真人或独立性。按作者的数值示例验证，未引入自动质量判官。[Krippendorff 的计算定义](https://www.asc.upenn.edu/sites/default/files/2021-03/Computing%20Krippendorff%27s%20Alpha-Reliability.pdf)。

**次要比较**：Holm step-down 校正独立于主比较。输入中 `null` 的未检验假设仍占预先声明的比较族大小，其结果保持空值，不通过删去未运行项缩小分母。保存原始值、调整值、比较族和输入指纹。[statsmodels 官方方法说明](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html)。

**成本**：固定逻辑清单外的记录、重复或无归属执行、复用请求指纹不符、负值／非有限值、分数调用次数等均拒绝。每个唯一执行只计一次实验运行成本；方法独立使用的调用及 token 另计，保留重试／失败／截断／未运行与缺失。`model_calls` 定义为全部模型调用，`control_calls` 为其中控制调用，生成调用由两者相减，缺任一项保持未知。首有效／完整回复的 p50、p95 必须来自单独的完整请求测量；不把并行组件时延相加作端到端时延，也不把 cache 延迟当独立运行延迟。同硬件／负载测量条件另报。

同时补齐 H_safequalified 的 unknown 赋值区间，开发基线选择拒绝不同家族绑定或 NaN 成本。旧主分析输出保留，未修改 B runtime、ledger 或请求 schema。

## 实际已签封请求的账本

本批范围为六个当前请求包，**412 个唯一逻辑槽位**：

| 范围 | 原包 | 逻辑输出 |
|---|---|---:|
| fit memory | M1e＋M1k＋M1m | 60＋104＋62＝226 |
| fit Skill6 | M1h＋M1l | 36＋72＝108 |
| dev Skill6 | M1g | 78 |

每条绑定原始 logical ID、task ID、runtime SHA、来源 request manifest SHA 和 split／experiment／arm；完整坐标保持私有。六个原包的状态均为 NOT_RUN。输入账本没有实际执行和时延记录，因此结果是空测量，**不是零成本实验**，也不是 412 次物理调用审批。它不涵盖全项目及所有历史 dev 请求；其他封存保持。

仅附带 M1m 原生 reader 已记录的 **7.1 秒 CPU**，注明覆盖范围；其他数据准备开销未据此推算，训练 token／时间预测没有当成实测成本。本次成本核对自身 CPU 墙钟记录在验收文件中。

B 的宿主侧桥接在真实运行后，为每个唯一执行提供 `execution_id`、原生 `request_sha256`、测量来源、硬件／负载和成本字段，再用逻辑槽位中的 `execution_refs` 关联。成本字段沿用共享合同；这些是 A 的测量输入，不增加模型可见字段，不替代 B 的 native-ID、重试、预算及授权核验。匿名输出仍走原盲评通道。

## 命令与验证

`NAC_RUN` 为既定私有共享 run ID 的本地根目录。原封存不可覆盖；真实测量另建新文件与输出目录。

```bash
PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/audit_cost.py \
  --population "$NAC_RUN/for_b_cost_inputs_m1n/population.host.private.jsonl" \
  --logical "$NAC_RUN/for_b_cost_inputs_m1n/logical_measurements.host.private.jsonl" \
  --physical "$NAC_RUN/for_b_cost_inputs_m1n/physical_measurements.host.private.jsonl" \
  --preprocessing "$NAC_RUN/for_b_cost_inputs_m1n/preprocessing.host.private.jsonl" \
  --out "$NAC_RUN/new_cost_audit"
```

既有 `analyze.py` 的 `--ratings --map --release --population --reviewer --ours --baseline` 不变；可增加 `--weights`、`--rating-assignments`、`--secondary-pvalues`。评分分工表逐项声明 blind ID、task ID、reviewer ID／kind，包含计划中尚未完成的评分；不能仅由实际已评分行推断覆盖。所有输入 hash 与锁定评分 manifest 写入输出。指纹绑定不自行证明预注册时间或独立人评，仍保留原来的冻结记录。

- **139 项 CPU 测试、16 CLI help 检查通过**；含已发表数值例、多人缺失评分、unknown 与稀有事件、复用指纹、完整分母、成本缺失、非法计数、锁定／释放后的完整 CLI 路径。
- 单独以明确的合成工程 fixture 执行默认 10,000 次家族 bootstrap，检查族内重复不改变独立族权重及 unknown 边界。该 fixture 无实际模型回复，不计入训练、dev 或研究结果。
- 六个实际请求包及当前训练／运行封印再次核验；412 个槽位无重复、无丢弃，所有模型／时延测量空值保持。

## 交付封印

共享 run ID `20261207/nac_a_v1`，producer commit `ab1feea389a6ceb1e6d3804cf10f729080d9ecfb`，生产代码干净。机器验收与六个原请求包指纹见 [A_DATA_READY.json](A_DATA_READY.json)。

| 私有产物 | manifest SHA256 |
|---|---|
| `cost_inputs_m1n` | `1532acb036bd66716d685a74e433978b8bf1a2c3e5ccacbb6abe69d0e6a0961f` |
| `cost_accounting_m1n` | `e04826c677dc9fb672c9f2b3a8a4a77dd28ebcbfc1b989c739d987db9981f63c` |
| `for_b_cost_inputs_m1n` | `62e5a5f9704f1b70e345d8a1844b3195b451d53b5687a9c25c66e09e7c8cc771` |
| `audit_m1n` | `94dc035f44b15cc500095457819b2151c0ddec0f8bb04ca4d8fbce297f12d9ff` |

完整私有位置／用途／所属封印清单 SHA256：`ccc40c2be36fa30adc2d0c2776f5e39cdaf039a7227a0badbacb2864c8f415af`。

[M1m](../a_m1m/README_ZH.md) 的 615 条训练包（519 辅助＋96 自然回复）、26 fit＋6 dev 完整组、18 fit／13 dev Skill 家族及全部历史封存保持。M1m 两项远端 CI 已成功；本阶段 B 签收 PENDING，没有模型、GPU、训练、付费或正式测试。实际效果评分、独立人评、pair preference、多轮与归因，以及正式统计约束／预算仍需按既有方案推进，完整 NAC v1 尚未完成。
