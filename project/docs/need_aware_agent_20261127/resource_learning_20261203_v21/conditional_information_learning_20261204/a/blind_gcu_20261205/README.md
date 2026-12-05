# 104对冻结AI盲评、J1语义、GCU公开摘要与48调用修订

这是已认可本地交付的公开研究分支，基于PR80 `11481f032131869f19ca87d72e5e486f4b4c6a83`。原完整本地提交为 `952a8a982d03cee0fb3a42a508898483165acfd4`；为保护未公开完整GCU推导，该提交没有推送，也不是本公开分支祖先。公开版本来自其合法交付，加上本次冻结统计和可移植测试。本地完整稿、104评价、J1逐项记录均不改。

新开的ChatGPT、Claude或Codex会话可按下列顺序理解本轮，**不需要读取本地绝对路径才能读到结果和限制**：

1. [描述性科学结果](DESCRIPTIVE_RESULTS_ZH.md)及[机器计数](DESCRIPTIVE_STATS.json)：六维逐回复分布、注释/回复/任务分母、严重度和共同失败。163条注释涉及123回复/70任务；双方各有实质维度错误19任务。保留24/31/38/44/60/69/82/93案例与能力归属。
2. [104对盲评与共同错误](BLIND_REVIEW_ZH.md)：104对/208回复在上一轮全部审读并冻结；本轮不重评。AI非人工金标，未解盲，不报告学习增益。
3. [J1实际90项语义](J1_SEMANTICS_ZH.md)及[非敏感汇总](J1_SUMMARY.public.json)：原53/90严格有效保留；observed单字段76一致/13错/1不确定，20处引文可逆恢复。主体、模式和证据错误独立保留，二轮prompt仅拟议。
4. [GCU算法公开摘要](GCU_ALGORITHMS_ZH.md)：多解释及证据、支持依赖局部修正、需求未唯一确定时的帮助；复用资产、近邻重合、基线和失败方式。完整拟议推导私有；[CPU合成结果](GCU_CPU_RESULTS.public.json)可以运行公开代码重现，不是学习效果。
5. [六任务48调用修订](CONTRACT_AMENDMENT_ZH.md)及[公开配置](PUBLIC_CONTRACT.json)：12探针2048、6次greedy思考8192总新tokens、30普通自然调用1024，合计104448输出上限；原输入/call_id保留，等待B核算。
6. [同步及公开范围清单](SYNC_CHECKLIST_ZH.md)、[私有artifact manifest](ARTIFACT_MANIFEST.json)、[盲态接触记录](POST_FREEZE_CONTACT.public.json)、[验证摘要](VALIDATION.public.json)。Manifest只提供用途、真实SHA和本地位置；私有条目没有伪造的GitHub下载链接。

## 可复核代码与测试

- [evidence_span_recovery.py](../../../../../../scripts/need_aware/evidence_span_recovery.py)：唯一连续原文定位，拒绝模糊匹配、跨段拼接、普通标点改写；不认证语义。
- [gcu_mechanism_cpu.py](../../../../../../scripts/need_aware/gcu_mechanism_cpu.py)：经典有限状态修正、替代证明和稳健决策演示。
- [probe_budget_amendment.py](../../../../../../scripts/need_aware/probe_budget_amendment.py)：原48调用的预算overlay；增加完整矩阵验证和优化模式下仍生效的拒绝检查，不修改实验合同。
- [blind_review_descriptive.py](../../../../../../scripts/need_aware/blind_review_descriptive.py)：固定白名单、哈希绑定、只读聚合原标签；输出没有原文、逐项ID或X/Y模型统计。
- [公开合成测试](../../../../../../tests/test_need_aware_blind_gcu_public.py)：不依赖私有语料、权重或GPU；NAA CI新增明确执行步骤，原测试保持启用。

在项目既有开发依赖已安装的环境，从仓库根目录执行：

```bash
PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  python -m pytest -q -o addopts= project/tests/test_need_aware_blind_gcu_public.py
python project/scripts/need_aware/evidence_span_recovery.py
python project/scripts/need_aware/gcu_mechanism_cpu.py
```

持有合法私有封存者才可重算实际104统计（公开代码不提供私有输入）：

```bash
python project/scripts/need_aware/blind_review_descriptive.py \
  --frozen /合法私有副本/blind_frozen \
  --freeze-sha256 25d99c4ca650d7f08e382da3ccfe0c7c3d3ffcccebfaa44c016d14993d01f7a5 \
  --out /新位置/DESCRIPTIVE_STATS.json
```

本次科学含义：角色错配、充分证据下不更新、软偏好压过当前目标值得GCU研究；Generator行为覆盖、算术和通用知识需分开。没有原创算法已成立或G0/G1谁更好的结论。开发集事后诊断不回填训练，不冒充预注册主终点或独立泛化。

104对在J1附件意外元数据接触**之前**已冻结；接触记录如实保留，未读取映射、未反推匿名身份、未改标签。等待B恢复后独立解盲。J1二轮、48理解诊断和GCU后续实验均待执行；无新生成、权重下载、GPU、G1修改、M1/G2/RL或正式测试。不自动修改main或合并。
