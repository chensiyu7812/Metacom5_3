# NAC v1 M1j：新增 18 条实际支持回复

承接 [M1i](../a_m1i/README_ZH.md)，继续审查两个各 24 家族的 ESConv fit 批次，新增 **18 条未经改写的自然支持目标**。训练包现为 **610 条＝519 辅助＋91 自然回复**，123 个来源家族；自然目标为 74 条 ESConv 人类原文＋17 条 WildFeedback 发布模型回复。全部为 AI 审查，独立人工审查为 0。D3 和 M1 仍未完成。

本批接收内容包含实际沟通和任务帮助：澄清工作反馈后练习回应、询问课程期限支持、探索托育、协商付款时间、预算受限时考虑交换，以及适当的倾听和连接。并非所有接收项都是多步骤计划；来源策略标签不替代实际支持质量判断。

## 审查与隔离

本批使用来源 `Information`／`Providing Suggestions` 标签作检索，完整输入 80–500 空白分词、目标 15–200 空白分词，按输入长度和候选 ID 选择，每个未审查 fit 家族一条。第二批排除第一批及全部此前审查家族。先读取各批完整输入、冻结任务目标，再读取目标原文。该便利样本不用于总体质量比例推断，策略标签也不决定用户是否需要建议。

| 结果 | 本批 48 条 | 累计 298 条 |
|---|---:|---:|
| 合格 | 18 | 91 |
| 明确不合格 | 15 | 120 |
| 尚不能确认完整合格 | 15 | 87 |

完整候选与父包 `data_m1h_fit_skill` 一致，全部 fit，家族分配未改；与此前审查家族、dev／locked 家族及 12,655 个保护 owner 的交集均为 0。沿用恢复旧 60 家族及额外曝光排除；MSC62 的恢复缺口保持未知。曝光结论仅覆盖已核对清单和来源组件。

原文中的服务功能、法律语境和一般减压建议检查了 [Zoom 官方视频功能](https://www.zoom.com/en/products/virtual-meetings/features/video-calls/?page=1)、[CFPB 租户权利说明](https://www.consumerfinance.gov/housing/housing-insecurity/help-for-renters/your-tenant-debt-collection-rights/)及 [NCCIH 冥想证据与限制](https://www.nccih.nih.gov/health/meditation-and-mindfulness-effectiveness-and-safety)。服务功能不证明优越性，地区性法律资料不裁定源用户个案，研究证据不保证单次练习的效果。具体核对与排除理由保持私有。

## 实际验收与 B 交接

- 旧 592 条训练文件和 reader 文件逐字节保留；新增 18 条输入、目标原文及先验任务目标哈希绑定通过。所有旧包继续封存。
- B 原生 CPU reader：610／610，超长拒绝 0；序列 token p50／p95／max 为 541／1090／1231，轮末 ID 248046，prompt 与 inference chat IDs 一致。
- 未修改实现；保留 M1h 的 75 项测试通过记录，本阶段实际执行了新数据断言及 native reader，未将旧测试冒记为新测试。
- 没有新模型推理、训练、GPU、付费调用或正式测试。实际负例对和 group-loss 可用标签仍为 0。

共享 run ID：`20261207/nac_a_v1`。B 的训练包更新为 **`for_b_train_m1j`**，继续配套 host-only **`for_b_exclusions_m1f`**；排除清单不进入提示。接收状态 PENDING，READY 不表示运行授权。

| 私有产物 | manifest SHA256 |
|---|---|
| `train_m1j` | `6d90874d611ae86b143fc55f115e867bd489ce2c3955db2d322976b084d793ee` |
| `for_b_train_m1j` | `67025e1f71f140e3a3a8b6b2b11729775ec2e23bb7d3c7bf43e1da10367c947f` |
| `audit_m1j` | `50c0f566e6a91c991a901504e8f84738767bc4849cd652168760d52ce11fd37c` |
| 沿用 `for_b_exclusions_m1f` | `e72662b1a843172bd140c1e30601b75a16a8c7e4f1ee7b22bcba1526e7936116` |

reader SHA256：`f4e471698fde53d8341062b030de48daaa92c98306bf0e6bc8ae12052c17b579`。producer commit：`900b61d0ba5122fef9452f32f8b00256b978b18b`，生产代码无未提交修改。[机器验收摘要](A_DATA_READY.json)列明检查和保留的接口。

完整输入、目标、来源坐标、AI 理由及位置清单保持私有。`EXCLUDED_INVENTORY_M1J.private.json` SHA256 为 `57124c1be3e333fc042b4b9ab909c7dcb609cabce13a10b7d80e056e2808fe39`，逐项列出用途、位置、文件哈希与归属封印；无虚构公开数据链接。选择时点的未读标记保留为历史记录，当前完成状态见审查与验收记录。

既有 M1e runtime／60 条 fit L0-L1M、M1g 13 个 dev 家族／78 条 Skill 请求、M1h 6 个 fit 家族／36 条 Skill 请求保持不变，仍 NOT_RUN。不同资源目录不直接假定 prompt 相同或输出可复用。继续扩充自然回复至首批 300–500，推进变化／保持组、Skill 六臂、归因及风险／成本／一致性统计；519 辅助监督不计入自然目标。
