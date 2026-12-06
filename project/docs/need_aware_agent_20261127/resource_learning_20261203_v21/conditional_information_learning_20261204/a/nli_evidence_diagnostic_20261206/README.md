# PR82 后一次有限证据诊断 · 2026-12-06

**已实际完成 218 个新增 CPU NLI 对，32.444 秒，零生成。决定收口，停止该 NLI 核验路线的继续扩展。** 自动证据补充有局部恢复，但充分 Oracle 证据下仍有明显错误否定和误接受；不再安排修复轮次或主动研究设计。

先读 [实际结果、原 32 个失败逐项追踪和收口决定](RESULTS_ZH.md)。原 55 个有依据正文中，自动主条件接受 41，Oracle statement 接受 47；两者分别误接受 2/3 和 3/3 个无依据/失真命题。范围前缀只是诊断扰动，不能当作已验证的语义绑定算法。完整计数及恢复/损失 ID 在 [RESULTS.public.json](RESULTS.public.json)。

| 内容 | 固定记录 |
|---|---|
| 运行前规则与冻结哈希 | [POLICY_FROZEN.public.json](POLICY_FROZEN.public.json)、[PRE_RUN_FREEZE.public.json](PRE_RUN_FREEZE.public.json) |
| 原生 NLI 身份 | [NLI_BINDING.public.json](NLI_BINDING.public.json) |
| 同一 64 命题各条件状态 | [CLAIM_COMPARISON.public.json](CLAIM_COMPARISON.public.json) |
| 原 32 个未 supported 的逐项原因 | [ORIGINAL32.public.json](ORIGINAL32.public.json) |
| 仅来源 ID 的 Oracle 选证 | [ORACLE_SELECTION_IDS.public.json](ORACLE_SELECTION_IDS.public.json) |
| 原 19 关系的定义适配诊断（零新评分） | [RELATION_DIAGNOSIS.public.json](RELATION_DIAGNOSIS.public.json) |
| 后续 Generator 四条件连接，全部 NOT_RUN | [说明](GENERATOR_MATCHING_ZH.md)、[manifest](GENERATOR_MANIFEST.public.json) |
| 私有原文、完整输入输出和 payload 的封存元数据 | [ARTIFACT_MANIFEST.public.json](ARTIFACT_MANIFEST.public.json) |

Oracle 和语义评论均为来源核验及探索性 Codex AI 审读，不是真实心理金标。没有改动原命题、原引文定位、PR82 原生成/NLI结果或 55/3/3/2/1 正文分类。独立新证据不把失真的原引文改判为正确。没有生成、训练、新权重下载、GPU、外部模型 API 或解盲；G1、冻结104、J1及既定正式48合同不变。

本公开包不包含私有来源、完整模型回复、NLI前提/假设原文、权重或凭证。manifest 的本地位置不是公开链接。此前实际理解诊断见 [PR82交付](../gcu_natural_cpu_20261206/README.md)。

- [nli_evidence_diagnostic.py](../../../../../../scripts/need_aware/nli_evidence_diagnostic.py)

- [nli_diagnostic_generator_manifest.py](../../../../../../scripts/need_aware/nli_diagnostic_generator_manifest.py)

验证：[4 项接口测试及实际运行检查](VALIDATION.public.json)。原回归与 CI 保留，不以私有路径问题掩盖代码错误。
