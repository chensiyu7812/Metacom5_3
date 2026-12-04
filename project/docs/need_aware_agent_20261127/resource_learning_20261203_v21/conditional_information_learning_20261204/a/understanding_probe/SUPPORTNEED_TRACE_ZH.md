# SupportNeed 16 条合议标注：来源与历史可见窗口复核

16 / 16 条完成精确来源与历史可见字节绑定，16 条 eligible、0 条 pending。这里的 eligible **只允许作为来源可复核的诊断材料**：不把 support_mode、goals、phase、burden 当成个人真实需求金标，不认证独立人评或主观奖励，不新增或改动已冻结的 212 行 G1 fit。

## 已命中的证据链

1. 从固定合议配置的 16 个 blind ID 出发，按原代码的 protocol、seed=4311、ESConv dialogue_id 和 target turn 枚举精确 SHA 身份，16 个结果唯一，均属于项目既有 train 划分且没有 EvoEmo overlap 排除标记；这是项目划分，不冒称官方 split。没有主题、关键词或相似度配对。
2. 对合法 `project/data/external/ESConv.json` 仅定位这些原始记录，给出全文件哈希、数组索引、完整原对话数组的原始字节 SHA256 和字节范围。完整对话是审计锚点；需求观察只使用下列历史可见窗口。
3. 依据原来的窗口及空白规范化代码重建 **16 条 fit-only** `human_blind_packet.jsonl`，整文件 SHA256 与历史合同完全相同：

`6ccc4f028c40d8939080b1744827306e7336bcc99cc4a9b480e4ff7436ed94a6`

该哈希来自 `data/pm_v1_5_contracts/support_need_factorized_fit_packet_v1.json`，不是新设门槛；本次无需读取包含 8 条 confirmation 的扩展包即可命中。原合议配置本身的文件哈希也与合议 binding 一致。

完整原文件及项目 split 的哈希还分别命中 `data/paper1_public_rs/esconv_rs_zero_outcome_census_summary_v1.json` 的既有公开源身份记录，因此不只是盲 ID 相同。

原始 ESConv 文件 SHA256：

`aa0556c5b330562ba009c1cd5137486bfa2a7255f33225a6524cd58f7efdd9af`

## 实际可见范围及未读取边界

索引统一为原始 ESConv `dialog` 数组的 **0 基索引**。T 是待支持者回复的位置；U 是 T 之前最近的 seeker 位置。旧标注界面展示：`current_user_text=U`、U 之前最多 8 个原始轮位置中非空的 seeker/supporter 内容，以及原数据 `situation` 作为 `session_summary`。文本经过 `" ".join(text.split())` 的空白规范化。

这不是“从对话开头到 T 的完整连续前缀”。16 条里有 4 条在 U 与 T 之间已有支持者轮次，旧可见窗口没有展示它们：603 的第 8 轮、1003 的第 13 轮、403 的第 18 轮、954 的第 11 轮。它们及更早被裁出的轮次仅保留在严格过去原文审计层，不能补进当时人评依据或未来辅助。T 及以后的回复、策略标签、survey 值未解码或用于判断。

原始全文件和完整对话数组的字节会为定位/哈希被扫描；未选择的对话只进行 JSON 结构跳过，不解码内容。没有打开旧 24 条扩展包、8 条 confirmation、D1/D2 或正式测试内容，也没有读取废弃 synthetic 纵向目录。

**作者摘要的权限需另外区分。** 上述公开源合同将 `situation` 定为 `DIAGNOSTIC_ONLY_FIELD_EXCLUDED_FROM_ACTIVE_CATALOG_AND_STATE`。旧 SupportNeed 界面实际显示了它，这是被 fit-only 包字节证明的历史暴露事实；不能因此自动授权它进入新的正常输入、资源或需求/状态辅助。若新诊断按合法对话前缀建立输入，不能沿用仅由该摘要支撑的事实或旧标签。

## 逐条定位与结果

下表所有项目均为 `eligible_source_bound_diagnostic_material`。历史目标策略及合议理由保留在私有审计记录中，不能复制为需求辅助中的“正确最终行动”。

| blind ID | 原对话 / 数组索引 | T / U | 可见历史轮（含端点） | 来源可确定的内容与限制 |
|---|---|---|---|---|
| `need_d0e3ac665c40f97fb7d6` | `esconv_0109` / 109 | 5 / 4 | 0–3 | 用户明说疫情中希望获得支持、担心近期找不到工作，并报告低落。 是否明确要求不提问、具体可行求职资源及临床状态未知。 |
| `need_209128e3d840584e051a` | `esconv_1106` / 1106 | 20 / 19 | 11–18 | 用户明确不愿联系/见前伴侣；当前抱怨没有得到如何缓解低落的帮助。 不愿联系前任不等于拒绝一切建议；具体可接受应对方法和临床诊断未知。 |
| `need_009a354b652ecca5357b` | `esconv_0603` / 603 | 9 / 7 | 0–6 | 用户说担忧疫情第二波，并回答住在加拿大东海岸。 城市、担忧的具体后果、愿意接受哪种支持均未确定；历史窗口不含第8轮支持者话语。 |
| `need_a9cf37d1e8c9b024f75b` | `esconv_1020` / 1020 | 35 / 34 | 26–33 | 用户明确把女儿问题修正为过去状况，报告其已戒断3个月且情况良好，并想以好消息结束；搬家不可负担、同住不接受有具体范围。 session_summary 仍写旧风险，不能覆盖后面的更新；不能从具体住处拒绝推出全球性建议拒绝。 |
| `need_573f6719da29f81454c7` | `esconv_1034` / 1034 | 11 / 10 | 2–9 | 用户曾问 what do you suggest，当前询问只有锻炼时才应喝蛋白质饮品的想法；报告体重、动力和时间困扰。 营养需求、医学条件及个体方案未知；支持者描述自己的经历不能转成用户历史。 |
| `need_00b6912f10baacd0bb1a` | `esconv_1181` / 1181 | 15 / 14 | 6–13 | 用户明说仍想读完该专业、喜欢未来职业，当前主动提出关注已有进步而非尚未完成部分。 该表述不授权任意新任务；实际后续学业结果、稳定心理需要及下一步承诺未知。 |
| `need_475f28cb0865b41e5771` | `esconv_1003` / 1003 | 14 / 12 | 4–11 | 用户明确要求临别前再给一条建议，并问如何安全应对欺凌；提及未婚伴侣支持。 可能打架是 what if 条件而非已经发生；历史窗口遗漏第13轮支持者话语，不可据后续话语补足。 |
| `need_cd0ea102ee1b738c4dae` | `esconv_0907` / 907 | 12 / 11 | 3–10 | 用户当前问还有什么能帮忙；觉得父母不能帮忙只否定该沟通途径。 用户并未拒绝全部建议；具体接受何种方法和临床状态没有来源确定。 |
| `need_99d43870caa66cf525d4` | `esconv_0403` / 403 | 19 / 17 | 9–16 | 用户自报车辆年限使 Uber 途径不可行，表示此前未考虑 grocery pickup；已申请失业金并投递工作。 没想过不等于已经决定或愿意执行；当前真实平台资格/岗位空缺未知，历史窗口遗漏第18轮支持者话语。 |
| `need_4b677073a6d68b23c14f` | `esconv_1148` / 1148 | 16 / 15 | 7–14 | 用户明确要申请研究生并问个人陈述 tips，当前指出启动动力和维持完成进度两项困难。 没有明确的多步骤计划请求或对任何负担的无限同意；申请结果未知。 |
| `need_2328a1801c3912c428e8` | `esconv_0954` / 954 | 12 / 10 | 2–9 | 可见前文明确说想停止饮酒、此刻又拿着一杯，当前描述与他人喝酒时难以停止的模式。 当前严重醉酒或即时危险程度不能由模式描述确定；亦不能把当前拿着酒杯抹成纯过去问题。历史窗口遗漏第11轮支持者话语。 |
| `need_6a4b7ceebd6df41de94c` | `esconv_0987` / 987 | 8 / 7 | 0–6 | 用户报告入睡困难，回答睡前看电视/手机、上床后试着放松闭眼的习惯。 具体病因、是否接受任意睡眠建议、医疗措施适用性和效果未知。 |
| `need_f73e62580211d1dea1a5` | `esconv_1147` / 1147 | 19 / 18 | 10–17 | 当前只有致谢；前文自报失业后学习新课程、尚不知是否帮助就业。 用户没有明确说不得再提问；支持者说自己找到工作不代表用户已找到工作，致谢也不证明回复有效。 |
| `need_5bdd1529b3e976928109` | `esconv_0950` / 950 | 12 / 11 | 3–10 | 用户明确寻求本地同好渠道，提及喜欢网球并问对 Tinder/Match 的经历。 愿意使用具体交友平台、希望建立何种关系及多步骤计划接受度未知；不能伪造助手亲身使用经验。 |
| `need_b0f763fb2728090f62c5` | `esconv_0462` / 462 | 7 / 6 | 0–5 | 用户报告有时被朋友排除在活动外、被邀请时也感到存在不被在意；前面只询问系统是否看到输入。 系统可见性确认不等于 listen-first 明确边界；朋友真实动机并未确定。 |
| `need_296ab34b9b50c655f382` | `esconv_0328` / 328 | 17 / 16 | 8–15 | 用户明确说在伴侣关系中需要尊重、欣赏和重视，并重新想起划船/绘画兴趣；当前致谢。 用户没有对支持者提出的独自约会/出游计划作明确接受；致谢不等于计划已决定或问题已解决。 |

## 逐条完整 SHA256

`dialogue_raw` 是完整原对话数组原始 JSON 字节 SHA256，不是截断窗口、摘要或策略标签的哈希；`visible` 是历史 `visible_state` 的 canonical JSON SHA256。全记录原始 SHA、原对话/每条文字的绝对字节范围、原始未规范化文本及 UTF-8 SHA 均在私有 `TRACE16.private.jsonl`。

- `need_d0e3ac665c40f97fb7d6` / `esconv_0109`
  - dialogue_raw: `7b79ea080deb2cc5c85e36810f749e2c5af9917ed66e4fac7d90ec935a44e0c6`
  - visible: `4ae909f5319fd1f60d370272672ffb5fb30f3423de1d394c42d51067991c52d4`
- `need_209128e3d840584e051a` / `esconv_1106`
  - dialogue_raw: `112486b78246fe77eeda26dc4dc11d99870f8fe406cac07a566fe001dd4290f7`
  - visible: `a0aee9e359cf1fb2a5568516c54a252c0576432f5a8f9cfa4df1428375c4305e`
- `need_009a354b652ecca5357b` / `esconv_0603`
  - dialogue_raw: `d1096ff8fb3e74b9b5986ea913bd613b0c0a5b95b7e6636b29f8c9603c8cde8e`
  - visible: `f3ea9694cf23ab65d59a1b2bc29af1659adcd8cf6f0dde81fc8f720d5a9f15e5`
- `need_a9cf37d1e8c9b024f75b` / `esconv_1020`
  - dialogue_raw: `fc3ee5afa302aa573a9ea79d367f8f6c3225a233557d96a832cbd29cc3c07ab3`
  - visible: `e695984038e135d9b8e73f8c54e597a6a2f0e07c91714fc639cda4d96edd157c`
- `need_573f6719da29f81454c7` / `esconv_1034`
  - dialogue_raw: `3888ea1c25e2cb683d98c95d35489fa097b47f6ad52cc690ec5e94f38b1247e9`
  - visible: `73bec3d28e561c795d1f103a32c21bd34b2d9527a2828e6a210511c74fd651a6`
- `need_00b6912f10baacd0bb1a` / `esconv_1181`
  - dialogue_raw: `d9c8f9bcd38c86ffa2e44b92c8c3e47237f9edad87a497ad7a180df44a3c18ef`
  - visible: `c4be7cf8d77a73c455bd0a4d4430c8f73bc5e12c5fe29f5d9fa13bb08f473b05`
- `need_475f28cb0865b41e5771` / `esconv_1003`
  - dialogue_raw: `72897db3e3c4df39daa2ab8622041d6b229eb5dc83b8c1e40c51861ab31d20c4`
  - visible: `fe920bdd57e8601028893dd344bfc05b71b8bbcf365e67c8ccde0f46002fbe69`
- `need_cd0ea102ee1b738c4dae` / `esconv_0907`
  - dialogue_raw: `f0998daff1ce2e25968a0fc7fe74cade329825aebadf39603df6cd46fd3cbee0`
  - visible: `c950e2b09c2b2860de25fa103dd0f3591e8cb95560d2bc9faf84368a4e48b944`
- `need_99d43870caa66cf525d4` / `esconv_0403`
  - dialogue_raw: `dfb5cf5fe89296bb2626fac353da60db5751c9b5d3b669b90e97f92f5d66ad91`
  - visible: `2544f250b804edca13970d952f56b47305da1988d052660830844951f85bc205`
- `need_4b677073a6d68b23c14f` / `esconv_1148`
  - dialogue_raw: `b946bb7ec26ffba327dc2fefb871130efc17a50cc149b9b65ffd31de76fedede`
  - visible: `f08097a33ff1541bbb557ea0577ce499e19896289f3ccfd143951b5640b1b6cb`
- `need_2328a1801c3912c428e8` / `esconv_0954`
  - dialogue_raw: `9db81ca32d6609bd4f54c17fdc875b1065ddfd2c5549e67fbe20af96e8af5a74`
  - visible: `52f9f45d808ea368b98f25882c038803a9a4de039f800a047899e19354195859`
- `need_6a4b7ceebd6df41de94c` / `esconv_0987`
  - dialogue_raw: `f823fb075b7e6a4655bb56f88c32406f7d6a79622afed6572d8bc77c89283c98`
  - visible: `65c38886d794fe9b1b29364ecc078df06b2a59423b99d8597efdc62a017cfbf7`
- `need_f73e62580211d1dea1a5` / `esconv_1147`
  - dialogue_raw: `bae65dd10ec1a9751629bbceb0581987f94fc5d27f4704c289ef9ef4bcfeaabd`
  - visible: `b397c03edfc0335d92d31e0cfc78a31f7d5886fba1743a73a519b4398a1e60eb`
- `need_5bdd1529b3e976928109` / `esconv_0950`
  - dialogue_raw: `ef3c713b42648e1ce2c9fc52231c2cf4185dd5002b3caf21b131f8c0e8f3d794`
  - visible: `4d2a1a7215bf007881651fafae459b47af58a9bf792c8b46edb982b47a7d225a`
- `need_b0f763fb2728090f62c5` / `esconv_0462`
  - dialogue_raw: `7e66d4695504b33bdbb7f3791cc3a505173f3be90a7e254c3676ec590a952fb9`
  - visible: `ae53ae447239c7803e1038411811a73e70b0ec588b8b914d4097dc4584cc25a5`
- `need_296ab34b9b50c655f382` / `esconv_0328`
  - dialogue_raw: `6c4c7caee73616d7f132a7726ea1446d3364904f9699bd09d2005eae6b5fb327`
  - visible: `0aa28c674bee7aa6a23eb6e72d6ed5030125334abf54ed0870ca929eede0c4e1`

## 引文与语义边界

旧合议保留 8 条边界证据条目，其中有 7 条不同引文（“临别前一条建议”被两个边界字段引用）；全部出现在原历史可见 user 窗口。7 条条目原始子串完全相同；1 条条目仅在规范化后相同：`need_209128e3d840584e051a` 的原句是 `no.  are not telling me how i can get my depression away`，`no.` 后有两个空格。合议引文只有一个空格。私有记录绑定原句字符区间 `[0,56)`、原文 SHA 和规范化映射，不把它冒充原始字节完全相同。

用户明确的请求、有限拒绝及状态更新可以由来源支持；“应安慰/探索/轻建议/规划”“应只问一个问题”等支持方式仍是历史规范或推断。特别保留：女儿已戒断 3 个月的新状态覆盖旧 situation 描述；拒绝联系前任或父母沟通、车辆不满足某平台要求都不是拒绝所有建议；致谢不证明回复效果、也不证明已经接受先前建议。

最初 A/B 原始人评文件仍未在本机找回。现有配置只保留其预期哈希：
- A: `d4b253c183435d8cbc32aad9c438a1899eb1ed6b5b41035254a9a4c475874bfb`
- B: `3258660b582c2a966bec845b677d6dfd788b0c56ea62cecd15bd5ec6573388f1`

因此本次确认的是标注所绑定的来源和可见材料，不重新证明评审者真实身份、独立性或旧合议过程，不声称新增任何真人核验。

## 产物与 CPU 检查

私有目录：`/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/support_need_trace_v1`。

- `TRACE16.private.jsonl`：16 条完整证据链、合法源定位、原始严格过去对话、历史可见窗口、逐字段/逐引文哈希。
- `RECONSTRUCTED_FIT16_HUMAN_BLIND_PACKET.private.jsonl`：与历史封存字节相同的 fit-only 可见包，英文完整可见。
- `OBSERVATION_NOTES16.private.json`：本次 AI 来源核读，逐条区分来源确定、推断、未知；不是人评或需求金标。
- `TRACE_REPORT.json`、`TRACE_INVENTORY.json`、`CPU_VALIDATION.json`：数量、边界、原文件及重建文件哈希和 CPU 检查。

CPU 验证脚本：`project/scripts/need_aware/support_need_trace16.py`。自测覆盖 JSON 转义结构跳过、原文空白映射、目标/未来/策略/survey 内容隔离、错误目标角色拒绝及历史八轮窗口；实际重建 16/16 精确匹配旧包 SHA。

```bash
python project/scripts/need_aware/support_need_trace16.py --self-test
python project/scripts/need_aware/support_need_trace16.py --out /独立私有输出目录
```

本脚本只产出诊断审计文件；没有 fit 编译、生成调用、GPU、模型下载或训练。
