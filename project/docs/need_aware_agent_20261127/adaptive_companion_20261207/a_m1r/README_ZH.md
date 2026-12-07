# NAC v1 M1r：125 条自然回复与 38 个 fit 条件组

当前训练包为 **`for_b_train_m1r`：644 条＝519 辅助＋125 自然回复，157 个来源家族**。本批新增 22 条 ESConv 原始人类回复，自然监督按来源分为 101 条人类回复和 24 条已发布 WildFeedback 模型回复。旧 M1p v2 的 622 条 fit／reader 记录是新文件的精确前缀；所有旧包、初始暂存和排除修正封印保留。

同时新增 **12 个完整 fit 条件组、36 个受控输入**，累计 38 fit＋6 dev。11 个新组只在比较版本间改变较早用户条件、保持当前消息完全一致；另一组明确改变当前帮助请求。已准备 76 个 fit 输入／39 个来源家族、152 个新的 L0／L1M 逻辑请求，全部 `NOT_RUN`，不与旧 fit 请求重复。

## 真实来源审查与一次家族修正

本批固定 48 个此前未审查的 ESConv 原生 fit anchor，输入 100–600 个空白分隔词，按输入长度和固定 ID 排序；未按回复好坏选取。逐例完整读取允许输入后先冻结目标及条件组，再审原始下一条助手消息。48 条结果为 **22 合格、19 失败、7 unknown**；累计 398 条审查为 125 合格、156 失败、117 unknown。该方便样本不能估计来源总体质量。

在输入审查时发现两段对话共享一组具体情节，应按既有来源家族规则保守连接。两者均为未审查 fit，尚未进入任何已交接 chosen 目标。因此本批 48 个 anchor 按 **47 个来源故事组件**计数，不冒称同一个真实人。新版本记录来源行 SHA、连接依据、旧／新 family 映射；两个 runtime 的 family／scope／history hash 更新，原话、owner、cutoff 和当前消息保持，其他旧 405 个 runtime 完全一致。已有 622 条训练无需因这次连接重建；新训练扩展仍完整保留其字节前缀。

来源连接审查查看了这两个合法 fit 对话的后续用户话语，仅用于判断来源联系，没有语义审查后续助手目标；这两个 anchor 的规范明确标为回顾性来源审查，仍仅以各自截止点为依据，不声称未来盲审。其他规范也不把源策略标签当唯一正确帮助。

新增 [lineage.py](../../../../src/metacom_pm/need_aware/adaptive_v1_data/lineage.py) 和 [reconcile_family_links.py](../../../../scripts/need_aware/adaptive_v1/a/reconcile_family_links.py) 实现这次可复现修正。该路径只合并未审查 fit 组件，拒绝静默迁移受保护、已审查或已有训练目标的家族；原始输入／目标文本不做字符串替换。来源连接记录留在 A，B 获得必要的 host 映射。

## 自然回复与成组监督的范围

本次合格目标包含相关的倾听、澄清、普通聊天、告别、已有支持的延续和有限建议。并非每条都需要行动计划。部分原生情境的规范仍为 partial，但其中范围清楚的倾听／询问可单独通过回复审查；这不认证临床干预或完整问题解决。全部目标保持原始下一条助手消息，没有补写或拼接成理想答案，也不把合理备选当负例。

明确失败包括遗漏当前实质请求、添加第三方动机／关系事实、把原人类回复者的住处或生活经历直接迁移给 AI，以及无依据的结果保证或治疗频率建议。原人类自述不被称作撒谎；它只是不能原样成为具有虚假身份的模型目标。unknown 与明确错误分别记录。

有限外部核查只支持具体判断：存在不要求共同信仰的食物援助机构，但不因此确认该用户当地资格或可达性，参见[机构原始说明](https://www.salvationarmyusa.org/hunger/)。卫生服务可能承担暴力幸存者支持／转介职能，也不证明某个当地机构具备合适的同伴支持，相关简短源回复仍为 unknown，参见 [WHO 手册](https://www.who.int/publications/i/item/WHO-RHR-14.26)。无临床效果验证。

新增原生规范 40 verified、8 partial；累计原生规范 144＝117 verified＋27 partial。新条件组涉及联系许可、可用交流渠道、发型长度偏好、实际工作日、班次可用性、可支配预算、临时工作的驾驶条件、课程讨论方式和当前求助意愿。这些都是明确标注的受控编辑，不冒充观察到的用户反馈。

12 个组各有 change、keep 和 masked 原生比较边：共 12 change、12 keep、12 masked。新增加 22 条固定当前消息的历史条件比较，累计 36 条。keep 只改条件的表达，保留主体、极性、时间范围和权限。实际回复、pair、group-loss 准入仍待 B 生成及后续审查，当前 pairs＝0、group-loss eligible＝0。

## B 当前交接

共享 run ID：`20261207/nac_a_v1`。producer commit：`cb0196582dc11e9663882fdd7fd8f16c290cb713`，生产代码干净。完整产物和验收清单见 [A_DATA_READY.json](A_DATA_READY.json)。

| 私有包 | manifest SHA256 |
|---|---|
| 当前训练 `for_b_train_m1r` | `ac9a9dd6422c6e7af7acdc53bfc5977c5d3dea2e7de09bbec35eba452c0146c0` |
| 当前运行输入 `for_b_runtime_m1r` | `1f44f78a3feabf17e162704c629664fc73004881ddbdd030d0a96de5b0225e6f` |
| 新 fit 请求 `for_b_fit_memory_requests_m1r` | `b65a734bc9fd297f3748cfb190043eba5d0e96f2d60e99856def76ca441f2fab` |
| 当前成本输入 `for_b_cost_inputs_m1r` | `552bf341b3a143a2d4c358ef54083e6e0d5cdf7c165a9aab3dc6894203e80548` |
| A 审计 `audit_m1r` | `de0e972515652497ae9aa676456b871986aecb7f175d306736244a4acf3fca50` |

运行输入累计 443 行：旧 405 行完全一致、2 行仅更新家族绑定、新增 36 行受控输入。B 应读取 `family_link_migration.host.private.json`，对两个 task ID 重新核对 runtime/history hash，不能沿用按 task ID 单独缓存的旧家族信息。norm、完整来源候选、逐例目标审查和条件边不进入 B 推理输入。

训练继续配套 `for_b_exclusions_m1o` 的 12,711 个保护 owner key，manifest `82ecea30fe0237e984d0e907a4564d1b6ca3594149879aa38bfd7b6a9ee020fd`；本批没有新的 dev 分配，也没有解除保护。新 152 个请求可与既有 M1e／M1k／M1m fit 请求并用，按 logical ID 记录；原生提示、模型身份、物理调用和预算仍由 B 绑定及按既有机制获准。

当前成本账本 **846 个 NOT_RUN 槽位**，覆盖八个请求包；旧 694 行 population／logical 是精确前缀。没有实际模型成本记录，缺失值不填零。本轮 tokenizer reader 记录 CPU 时间 6.9 秒，不是训练成本；reader 的训练步数／时间预测不构成运行授权。

## 验收与后续

**177 项 CPU 测试、19 个 CLI 检查通过；644/644 原生 reader 通过**，超长拒绝 0，token p50／p95／max＝538／1093／1669，训练与推理聊天 token ID 一致，训练与保护 owner 重叠 0。48 个来源都与原始 ESConv 选定 train 行逐字核验；未解码其他混合容器记录。全部新受控历史从 B 导出经既有 resolver 验证。M1q 两项远端 CI 均已成功，本阶段远端结果以实际 PR 状态为准。

私有位置／用途／所属封印清单 SHA256：`8a3e2952d15f4eb480f5731fa18d6ec8acc1763222712aea1e66c5d8328bd436`。完整对话、目标、source ID、审查映射和本机路径保持私有。

[M1o dev 六臂 40 家族](../a_m1o/README_ZH.md)、18 家族 fit 六臂、[M1q 30 家族原文多轮材料](../a_m1q/README_ZH.md)和所有历史结果保持。B 签收 PENDING，独立人评 0，模型／GPU／训练／付费／正式测试执行 0。125 条自然回复与 38 个 fit 完整组仍未达到全部目标；继续扩充和完成归因、实际候选及评价，完整 NAC v1 尚未完成。
