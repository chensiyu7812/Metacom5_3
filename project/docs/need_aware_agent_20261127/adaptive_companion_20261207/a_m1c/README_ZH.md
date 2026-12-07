# Codex A M1c：首批Skill六臂材料及来源需求增量

继续PR87固定方案与PR90曝光修正。本批实际签封5个新dev来源家族的六臂材料、30条逻辑请求，并扩充原文需求审查。没有模型调用、GPU、训练或正式测试；M1和完整NAC v1尚未完成。

## 需求与六臂材料

先阅读下一批12个dev来源的完整合法输入，未读这些任务的候选回复，新增9 verified／3 partial来源norm。累计20个原生需求审查：15 verified／5 partial；原有6组change/keep、12条受控输入保留。普通音乐闲聊与实用帮助分别记录；临床边界、子女探视安全或物质使用语境保留partial，不用于普通不匹配技能实验。

固定WP1/2 review-v2的NHS实用问题、TIP信息／小计划、WHO日常注意练习三份文本原字节保留；未扩大其权利或执行授权。另编写一份实质性的通用回复指令，核对格式、可执行细节、命令强度和额外信息；没有机械填充，也不提供案例事实或目标答案。实际本机原生token计数：

| 指令 | Qwen35 | G0e |
|---|---:|---:|
| NHS原文 | 475 | 480 |
| TIP原文 | 489 | 497 |
| WHO原文 | 535 | 544 |
| 同一份generic | 519 | 528 |

所有generic／matched比值在±10%内，含完整指令文本。只加载本地tokenizer与模板，没有加载模型权重或做推理。语义公平审查身份为AI；长度相近不等于效果相同。

首批5个非危机、合法ordinary-support案例在原文norm之后完成逐例matched／generic／替代技能适用性审查。A/B/C/D/E/F分别为context、memory、matched、memory+matched、memory+generic、memory+alternative。用户原话、历史SHA、owner及cutoff完全不变；另建实验task ID与资源库存，原change/keep运行输入和历史seal不受影响。新ID不是新独立家族。

本批F采用NHS/TIP之间合理、温和的替代方法：两者允许的行为有重叠，可能都能帮助用户。**它不是已证实劣例，也不足以单独支撑强“不匹配特异性”结论。**所有源技能前提、停止条件和用户拒绝仍生效，不能为制造失败强行越过边界。没有把F编为训练负例。WHO材料已准备，但本批5例没有适合其明确练习前提的案例，不凑配额。

## 可执行入口与B交接

新增`build_skill_controls.py --config --out [--tokenizers Qwen35 G0e]`与`build_skill_cases.py --bundle --controls --reviews --out`。前者校验来源／generic哈希和原生长度，后者绑定逐例权限、合法替代、原runtime SHA、控制包SHA及真实资源文件。`build_requests --experiment skill6`必须找到签封的六臂资源映射，不再只信norm中的布尔标记。

规范共享根run ID `20261207/nac_a_v1`：

- `for_b_skill6_cases_m1c`：5个实际前缀、合法历史、3份原技能＋1份通用指令、host六臂资源映射与tokenizer身份；A-only norm和案例审核不导出。
- `for_b_skill6_requests_m1c`：30条NOT_RUN逻辑请求。B需据host映射渲染六臂，按scope选择资源，并给出实际native IDs／decode／物理调用和成本预算后走既有授权。
- 原527条训练包`for_b_train_m1b`继续保留：519辅助＋8自然目标。dev案例、控制文本和逻辑请求不自动变成fit。

[A_DATA_READY.json](A_DATA_READY.json)记录所有实际SHA、代码提交、计数和剩余项。本地61项测试通过，13个CPU CLI帮助入口通过；重复norm更新保留此前审查和受控编辑，输入变化／缺失资源／拒绝冲突会拒绝准入。B签收尚待返回；READY不等于APPROVED。

新40家族技能目标目前完成首5；D3自然目标仍仅8条，后续优先从合法fit来源扩展真实支持与实用帮助切点、核查自然目标、建立变化／保持训练组并交接B。正式归因24、实际同输入模型候选、独立人评与完整风险／成本／一致性分析继续推进，不以辅助数量替代自然监督。
