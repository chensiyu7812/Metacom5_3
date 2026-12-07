# NAC v1 M1p：自然回复监督增至 103 条

当前交接包为 **`for_b_train_m1p_v2`：622 条＝519 条辅助监督＋103 条自然回复，135 个来源家族**。本批新增 7 条已发布 WildFeedback 原始回复；自然目标按来源分为 79 条 ESConv 人类回复和 24 条已发布模型回复。旧 M1m 的 615 条 fit 与 reader 文件都是新包的完全一致前缀，未改写、删去或重新生成既有目标。

## 审查与实际产物

从已通过来源／曝光和家族隔离核验的 WildFeedback fit 池中，选取 24 个尚未审查的来源家族，每族一条完整候选。完整输入至少四条消息、不超过 1,100 个空白分隔词，目标只按 10–500 词长度筛选；以输入长度和固定 ID 排序。这是方便审查的样本，不估计来源总体质量比例。数据版本 `8b1a3e530b949d6aacfad6ba8912e209a05bc846`、ODC-By 许可及原来源绑定沿用 [M1f](../a_m1f/README_ZH.md)。

逐例完整读取允许输入、先冻结所需目标，再查看原始回复。最终 **7 条合格、9 条明确失败、7 条内容／完整性无法确认、1 条任务类型排除**；后两类在现有 admission 接口中合计 8 个 unknown，并保留具体原因。累计源审查 350 条：103 合格、137 失败、110 unknown。发布数据的偏好排名不作为正确性标签。

新增可用目标覆盖具体排错、接受用户纠正、有限推荐、明确的假设性示例、转向创作任务和简化已有文本。软件示例依据原文、官方文档和静态检查审查，没有宣称在用户应用中运行成功。六项有界机械检查包括 VBA 参数重复、Python 语法、序列计数和历史索引反例；都不是模型实验或研究效果。

明确缺陷保留原回复，例如配置迁移仍使用已弃用命名空间、付款流程混淆 ID 与 client secret、重复 VBA 命名参数、以及未回答输入中的引号区别。参考 [VS Code 官方迁移说明](https://devblogs.microsoft.com/python/python-in-visual-studio-code-november-2023-release/)、[Stripe PaymentSheet 文档](https://docs.stripe.com/payments/mobile/accept-payment?platform=react-native&type=payment)、[VBA 参数规则](https://learn.microsoft.com/en-us/office/vba/language/reference/user-interface-help/named-argument-already-specified) 和 [Lua 字符串语法](https://www.lua.org/manual/5.4/manual.html#3.1)。逐例判断和来源链接保持私有审计记录。

## 一项入库修正，历史全部保留

首次暂存曾把一条有来源支持的选项式医学考题算作自然回复，得到 623 条。最终任务类型检查按既有 [DATA_EVAL](../DATA_EVAL_ZH.md) 的 MCQ／辅助与自然帮助区分，将它移出 D3 自然监督；未把“答案可能正确”当成开放式回复资格，也未把它改成自然语言任务。

修正发生在 GitHub／B 交接前。初始 `train_m1p`、`for_b_train_m1p`、`audit_m1p` 的封印和原审查完整保留，标为 **superseded staging，不用于训练**。新审查版本绑定旧／新 review SHA 和原因，原始目标文字未变；只交接下面的 **622 条 v2**。这是已有任务定义的落实，不是增加研究批准门槛。

## B 交接与验收

共享 run ID：`20261207/nac_a_v1`。producer commit `499b0183808877e74915918a015659fe9b5c32dc`，生产代码干净。

| 私有产物 | manifest SHA256 |
|---|---|
| 当前 `train_m1p_v2` | `5cfaac6818f8aef7ec03e4b9d0bbb2bebec11ab0db9ab1cdf9876aa507a7dae6` |
| 当前 `for_b_train_m1p_v2` | `3ce292a560ceb9b00278bed1641716236a93dab207f6755f7cf02e9e7b475bfb` |
| 当前 `audit_m1p_v2` | `f00a6bf95b2a4091e27edb7c45aa4adfbc288db9bd5d3678889626c1e5c0d29a` |

训练配套使用 M1o 的 `for_b_exclusions_m1o`（12,711 个保护 owner key；manifest `82ecea30fe0237e984d0e907a4564d1b6ca3594149879aa38bfd7b6a9ee020fd`）。新包保护 owner 重叠为 0；新增 7 个家族与原训练家族不重复，全部来自 fit。A-only 目标审查不会进入 B 运行输入。

**622/622 原生 tokenizer reader 通过**，超长拒绝 0，token p50／p95／max＝541／1094／1669，训练与推理聊天 token ID 一致。未执行训练，reader 输出的步数／时间预测不等于授权或实测成本。本阶段未改代码，沿用 M1o 的 146 项 CPU 测试／17 CLI；对新数据实际重做封印、精确前缀、source/target/hash、家族及 owner 保护检查。M1o 两项远端 CI 均已成功。

完整验收见 [A_DATA_READY.json](A_DATA_READY.json)。含暂存修正历史的私有位置／用途／所属封印清单 SHA256：`8307793ec7766e6a403a122b1224b84e2ed9ba49fee2de13e850dc6f1b2ab1e0`。

[40 家族 dev 六臂材料](../a_m1o/README_ZH.md)、18 家族 fit 六臂、26 fit＋6 dev 完整条件组、574 个 NOT_RUN 成本槽位及所有旧结果保持。自然监督仍少于首批目标，继续扩充，519 辅助不替代自然任务；归因、多轮、真实候选及完整评价继续实施。B 签收 PENDING，独立人评 0，模型／GPU／训练／付费／正式测试均未执行，完整 NAC v1 尚未完成。
