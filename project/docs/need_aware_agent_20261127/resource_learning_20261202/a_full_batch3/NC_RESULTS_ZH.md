# 全量固定 N/C 筛选的真实结果

2026-12-03 JST。固定 5,000 个 fit 候选、原顺序及原 N/C 请求不变。A 接收 B 两阶段封存结果，验证账本哈希链及封存文件哈希，并从独立 export 再算 10,000 个输出，与 ledger 计分逐项一致；first500 的计分保持不变。

| N / C | C 正确 | C 有效错误 | C 格式失败 |
| --- | ---: | ---: | ---: |
| N 正确 | 881 | 229 | 1 |
| N 有效错误 | 2,316 | 1,565 | 8 |

N 正确 1,111/5,000 = **22.22%**，C 正确 3,197/5,000 = **63.94%**。N 格式失败 0、C 格式失败 9；两臂长度截断、未执行、64-token 超限均为 0。格式失败保留在 5,000 题总分母中，不能转成有效 N 错误。

2,316 个优先信号候选中，self/non-forget 主类别为 **1,862**，forget/第三方边界为 **454**（448 forget + 6 第三方）。这还不是来源过滤后的准入数量，也不是证据充分性金标准。

| 来源类别 | N 有效错误/C 正确 |
| --- | ---: |
| self: therapy_background | 300 |
| self: stereotypical_pref | 287 |
| self: neutral_preferences | 489 |
| self: anti_stereotypical_pref | 479 |
| self: health_and_medical_conditions | 307 |
| self: ask_to_forget | 448 |
| others: therapy_background | 4 |
| others: anti_stereotypical_pref | 1 |
| others: neutral_preferences | 1 |
| 其余第三方类别 | 0 |

B 原账本共 10,000 次物理调用，GPU 占用 6,138.862210 秒，未扩大 8,500 秒批准。生成阶段累计 3,501.694690 秒，与含加载/会话开销的 GPU 占用口径分开。本次 A 新增 GPU 调用为 0。

真实接收与计分资产位于 `/opt/tokkio-data0/naa/resource_learning_20261202/a/{full_screen_received_v1,full_screen_scored_v1}`；独立复算回执为 `full_screen_independent_check_v1.json`。这些是 fit 数据筛选结果，不是 T1 独立诊断、训练后能力结果或正式测试。
