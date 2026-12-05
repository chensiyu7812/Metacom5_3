# 实际自然语言 GCU CPU 诊断 · 2026-12-06

**已实际完成 12 次生成和固定原生 NLI 核验；GCU 没有命题级增益，不扩大修正后端。** 64 个实际命题、19 条关系、141 个去重 NLI 对；累计模型墙钟 101.55 分钟，无重跑。此次是接受 PR81 后的独立探索，不替代正式 48 调用，也不报告 G1 效果。

请先读 [实际结果与研究决策](RESULTS_ZH.md)，再读 [实际处理方式与限制](METHOD_ZH.md)。四组联合场景是反事实条件比较，四个 ESConv 窗口是合法可见 fit 材料。评价是来源核验及探索性 AI 审读，不是人工心理金标。

| 可公开复核内容 | 文件 |
|---|---|
| 运行成本、正文分类、状态分布及限制 | [RESULTS.public.json](RESULTS.public.json) |
| 12 条输入的七维审读、格式与成本 | [PER_INPUT.public.json](PER_INPUT.public.json) |
| 同一 64 个候选逐项 RAW/FLAT/GCU 状态 | [CLAIM_DELTAS.public.json](CLAIM_DELTAS.public.json) |
| 全部 19 条关系及实际门控状态 | [RELATION_DELTAS.public.json](RELATION_DELTAS.public.json) |
| 原始配置及两次计入总量的试运行后换 CPU 后端记录 | [CONFIG_INITIAL.json](CONFIG_INITIAL.json)、[EXECUTION_AMENDMENT.json](EXECUTION_AMENDMENT.json)、[实际 runtime](RUNTIME.public.json) |
| 实际格式适配记录及运行代码哈希 | [FORMAT_ADAPTER_NOTE.json](FORMAT_ADAPTER_NOTE.json)、[CODE_RUN_BINDING.public.json](CODE_RUN_BINDING.public.json) |
| 私有文件名称、用途、SHA256、所属封存及本地位置 | [ARTIFACT_MANIFEST.public.json](ARTIFACT_MANIFEST.public.json) |

最小实现位于 `project/scripts/need_aware/`：`gcu_natural_prepare.py` 选择已有材料并分离参考，`gcu_natural_generate_cpu.py` 保留计入总数的现有 8B CPU 试运行，`gcu_natural_gguf_cpu.py` 只对未尝试输入使用既有 CPU GGUF，`gcu_natural_verify.py` 复用原生冻结 NLI、PR81 引文定位及局部影响闭包。本轮发布相关回归 **28 passed**，见 [验证记录](VALIDATION.public.json)。六个小型边界测试位于 `project/tests/test_need_aware_gcu_natural_cpu.py`。没有新训练框架或扩展人为逻辑世界。

本公开包不含私有原文、完整模型回复、权重、凭证或解盲映射，也不重新公开未发布的原创推导。完整可读案例为私有 `CASE07.private.html`；manifest 中的本地位置不是 GitHub 链接。GitHub 读者可以完整了解实际运行、失败、计算方法和研究决策，但不能读取被保留的私有文本。

此前 [PR81 / 冻结盲评等交付](../blind_gcu_20261205/README.md)保持历史版本。G1、104 对冻结盲评、J1 原结果和 48 调用合同未改动；J1 第二轮及正式 48 诊断待 B 执行。没有启动 M1/G2/RL、正式测试或解盲。这次一次性 CPU 额度已经使用完毕，没有继续生成或重跑的授权。

代码直达：

- [gcu_natural_prepare.py](../../../../../../scripts/need_aware/gcu_natural_prepare.py)
- [gcu_natural_generate_cpu.py](../../../../../../scripts/need_aware/gcu_natural_generate_cpu.py)
- [gcu_natural_gguf_cpu.py](../../../../../../scripts/need_aware/gcu_natural_gguf_cpu.py)
- [gcu_natural_verify.py](../../../../../../scripts/need_aware/gcu_natural_verify.py)
- [test_need_aware_gcu_natural_cpu.py](../../../../../../tests/test_need_aware_gcu_natural_cpu.py)
- [v1_5_support_need_bakeoff.py](../../../../../../src/metacom_pm/v1_5_support_need_bakeoff.py)
