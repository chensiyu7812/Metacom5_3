# NAC-Data 2026-12-11 交付

**Data-R2 v0.1 已封存且 B 已实际验收**：1,508 训练行、530 个保守来源分量（兼容旧训练器的 531 个 family ID）；157 验证行、33 分量。CPU 原生 reader/tokenizer 接口通过，未训练。不是全 R2-Core 的资格证明，也不是完整 Assessment 效果证明。

- [DATA_CARD](DATA_CARD.md)：数量、来源、标签范围、未满足能力、许可和曝光边界。
- [TRAINING_MANIFEST](TRAINING_MANIFEST.json) / [B 验收](B_ACCEPTANCE_SUMMARY.json)：实际可读入口与封存。
- [来源清单](source_inventory.json)、[供给矩阵](supply_matrix.csv)、[pilot 审查汇总](pilot_review.json)、[分布](task_distribution.json)、[质量审计](quality_audit.json)。原始／逐例资料位置与 SHA256 见 [私有工件索引](PRIVATE_ARTIFACTS.json)。
- [历史实验结果](HISTORICAL_RESULTS_ZH.md)：GEVAL 八人口映射和 ATTR 原协议释放结清，旧分数、主指标及人口不变。
- [METRIC_REGISTRY](METRIC_REGISTRY.json) / [BENCHMARK_REGISTRY](BENCHMARK_REGISTRY.json)：18 个指标定义、6 个外评登记；ESC-Eval、ES-MemEval QA/DG 保留默认要求，尚无本轮新模型外评分数。

私有工作根：`/opt/tokkio-data0/naa/20261211/nac_data_a`。人工材料在 `human_pilot20/reviewer_1.html` 与 `reviewer_2.html`，各 20 例，当前真人数／完成数均为 0。表先锁输入标注再显示待评回复，无 AI 参考标签或方法身份；两人评分后用 `nac_human_pilot.py compare` 检查完整性并计算初步一致性。试标不是独立资格集，后续需补专门状态冲突、盲偏好和负控制；正式资格阈值不在看到结果后自定。

生产脚本位于 `project/scripts/need_aware/adaptive_v1/a/`：`nac_data_inventory.py` → `nac_data_requests.py` → `nac_data_release.py` → `nac_data_audit.py`。来源扩展为 `nac_data_census_extended.py`，人工材料为 `nac_human_pilot.py`，历史统计为 `nac_geval_analyze.py`。复用原有 `adaptive_v1_data` 的家庭划分、输入／标签契约、reader、manifest、seal 和聚类统计；没有另建训练体系。输入和输出路径由 CLI 指定，已封存目录禁止覆盖。执行设置 `PYTHONPATH=project/src`，使用已有 CPU Python 环境；原生 tokenizer plan 由 B 当前 `train.py --plan-only` 完成。

继承 A 代码 `aaa8687b10ea86f41826f147cdfb38d92b9eb132`；方案来自 PR120 固定提交并原样导入。B 在工作中继续前进至独立 journal 分支；最终验收摘要和工具修订收据一并保留。数据产生时源码尚未提交，因此封存记录 `producer_code_dirty=true`，同时绑定逐个生产源码 SHA256；发布提交再绑定全部代码和统计，不伪造先前干净提交。

本次不自动合并 main；私有来源、Reason/Reaction、训练行、gold、逐例评分、人工表和解盲映射不上传 GitHub。
