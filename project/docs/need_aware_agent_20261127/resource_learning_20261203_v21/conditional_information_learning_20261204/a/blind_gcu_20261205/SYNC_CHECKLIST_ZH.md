# GitHub同步范围与后续交接

公开仓库：`chensiyu7812/Metacom5_3`；remote：`git@github.com:chensiyu7812/Metacom5_3.git`。原本地分支 `work/naa-blind-gcu-a-20261205`、完整SHA `952a8a982d03cee0fb3a42a508898483165acfd4`，同步前工作区干净；当时GitHub不存在该分支。

本次采用独立发布分支 `research/naa-blind-gcu-public-20261205`，从远程已核实的PR80头 `11481f032131869f19ca87d72e5e486f4b4c6a83` 开始，批量提交公开版本。原952含完整未公开GCU稿，保留本地，不推送其commit对象或旧分支。检查公开分支新增历史，不以“最终文件已删”代替历史内容审查。

## 已纳入公开批次

| 类别 | 文件及用途 |
|---|---|
| 入口 | 根README、README_FOR_REVIEW及本目录README，供新会话定位当前结果 |
| 原交付公开部分 | BLIND_REVIEW_ZH.md、J1_SEMANTICS_ZH.md、CONTRACT_AMENDMENT_ZH.md |
| GCU摘要 | GCU_ALGORITHMS_ZH.md；只公开通用机制、资产/基线、结果边界，完整推导留私有 |
| 新描述性结果 | DESCRIPTIVE_RESULTS_ZH.md、DESCRIPTIVE_STATS.json；原标签只读派生 |
| 通用CPU代码 | evidence_span_recovery.py、gcu_mechanism_cpu.py、probe_budget_amendment.py |
| 聚合代码 | blind_review_descriptive.py；白名单输入、封存SHA核对，不读映射 |
| 对应测试 | test_need_aware_blind_gcu_public.py；全部使用合成输入 |
| 公开配置及汇总 | PUBLIC_CONTRACT.json、J1_SUMMARY.public.json、GCU_CPU_RESULTS.public.json、VALIDATION.public.json |
| 接触及私有索引 | POST_FREEZE_CONTACT.public.json、ARTIFACT_MANIFEST.json |
| 持续交付规则 | AGENTS.md写入GitHub批量同步、真实远程核验、隐私及CI规则 |
| CI | NAA workflow显式先运行新公开测试并保留结果；现有测试不关闭、不降级 |

以上为公开内容清单，不把未经验证的URL冒充已上传。实际公开完整SHA、PR URL及逐文件远程读取证据由本轮PR说明和最终交付给出；GitHub上的本文件内容属于该实际提交。

## 私有保留

[ARTIFACT_MANIFEST.json](ARTIFACT_MANIFEST.json)逐文件记录用途、SHA256、所属封存（若无原封存则明确standalone hash）及本地路径，`github_url=null`。包含104逐项评价/证据、J1逐项观察与原始输入输出、真实48调用overlay、完整GCU稿及原封存。公开的是非敏感汇总，不是对这些材料的开放下载许可。

本次未读取/哈希解盲映射、权重、G1 adapter或正式测试材料；也没有递归同步私有目录。不得为了补齐manifest而突破这些访问限制。凭证和个人信息不属于交付文件。

## 核验与状态解释

公开22项CPU合成测试独立验证新代码，不把全仓CI中已知私有路径缺失当作新代码免检理由。原NAA/PM测试保留，远程通过与失败按真实运行报告；CPU测试不是GCU模型能力或实验完成证明。预算脚本本次检查修正只是拒绝错误任务/解码输入，不改变48合同。

新统计不改旧标签。两种共同失败数（双方均有实质错误19；双方均有注释53）有不同定义，不能替换或相加。第24/31/38/44/60/69/82/93组的角色、理解、行为与算术边界保持原判。

J1第二轮、48理解诊断、GCU后续实验待执行；G1 fit/adapter不变，M0负面诊断保留，M1/G2/RL及正式测试继续关闭。原104冻结及接触记录等B独立解盲，不提前推断模型身份。没有新增总体计划或重复实验。
