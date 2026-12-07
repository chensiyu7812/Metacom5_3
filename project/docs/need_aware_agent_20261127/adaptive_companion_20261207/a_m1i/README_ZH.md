# NAC v1 M1i：新增 12 条自然支持监督并交付 Generator 训练包

本阶段完成 48 个此前未审查的 fit ESConv 家族的完整输入与原始回复审查，新增 12 条合格自然回复。新包为 **592 条：519 辅助监督＋73 自然回复**，105 个来源家族。自然回复中 56 条来自 ESConv 人类原文，17 条为此前接收的 WildFeedback 发布模型回复；全部仅经 AI 审查，独立人工验收仍为 0。不将辅助任务计入自然回复扩充目标，不声称完成 D3 或 M1。

承接 [M1h fit 六臂材料](../a_m1h/README_ZH.md)、[M1g dev 六臂材料](../a_m1g/README_ZH.md)与 [M1f 训练及曝光隔离](../a_m1f/README_ZH.md)。八份正式规范及研究方向不变。本阶段未修改实现代码。

## 实际审查与训练材料

本批从既有合法 fit 候选中，以输入 80–450 空白分词、目标 15–200 空白分词、当前用户提问或求助标记检索；按输入长度、候选 ID 确定顺序，每家族一条。标记只是检索条件，不代表用户一定要建议。先阅读完整输入并冻结 48 条任务目标，再阅读目标原文。便利样本不能估计来源整体质量或缺陷比例。

| 审查结果 | 本批 | 累计 |
|---|---:|---:|
| 合格自然回复 | 12 | 73 |
| 明确不合格 | 22 | 105 |
| 不足以确认完整合格 | 14 | 72 |
| 总计 | 48 | 250 |

新增监督覆盖处境回应、情绪支持、相关澄清与具体求职入口。明确失败包括把人类支持者的学历、工作、朋友或家庭经历直接写成助手自述，以及误读事件状态等问题。部分回复只是未完成用户的当前请求，保留为 unknown，不把它们伪造为实际模型负例。所有接收目标保留来源原文，未改写成 AI 新答案；实际同输入负例对和 group-loss 可用标签仍为 0。

两条涉及外部事实的原文检查了官方资料：[DOL OIG 的历史 UI 延迟报告](https://oig.dol.gov/public/reports/oa/2022/19-22-006-03-315.pdf)、[Indeed 搜索／申请说明](https://www.indeed.com/career-advice/finding-a-job/the-essential-job-search-guide)和 [Glassdoor 申请说明](https://help.glassdoor.com/GD_RedirectPage?startURL=%2Farticle%2FHow-to-apply-to-jobs-on-Glassdoor%2Fen_US%2FFind_a_Job)。这些只支持历史背景或服务功能，不证明个人资格、当地职位、招聘结果或优越性。具体证据绑定在私有审查记录。

## CPU 验收

- 48 条完整候选与父包一致；本批家族与此前审查家族交集为 0。新增 12 条目标与原始候选逐条相同，输入／回复／先验目标 SHA256 绑定通过。
- 父包为 `data_m1h_fit_skill`；来源及家族分配均合法 fit。与沿用的 12,655 个 host 排除 owner 交集为 0，与 dev／locked 家族交集为 0。旧 60 家族恢复记录及额外曝光排除继续生效；更早 MSC62 的缺口没有被当作清白证明。
- 旧 580 条训练 JSONL 和 reader JSONL 在新文件中逐字节保留。全部旧封存包继续保留，不覆盖。
- B 原生 CPU reader 接收 592／592 条，超长拒绝 0；序列 token p50／p95／max 为 545／1092／1231，原生轮末 ID 为 248046，prompt 与 inference chat IDs 一致。未加载模型进行推理或训练。
- 本阶段没有实现修改；沿用 M1h 已通过的 75 项测试，另执行本批产物断言及实际 native reader 检查。没有把旧测试记成一次新运行。

来源曝光结论仅针对恢复清单、继承保护与已核对来源组件，不能证明未记录曝光不存在。完整输入、原始回复、目标、家族坐标和 AI 逐条理由均保持私有。

## 向 B 交接

共享 run ID 为 `20261207/nac_a_v1`。训练 reader 更新为 **`for_b_train_m1i`**，配套继续使用 **`for_b_exclusions_m1f`** 的 host 排除文件。排除清单及审查说明不得进入模型提示。

| 私有产物 | manifest SHA256 |
|---|---|
| `train_m1i` | `e5f891ff206d5a87e2dbf5ac2e28197745f5e8fa101d19d3e7b47a8c1433b8be` |
| `for_b_train_m1i` | `970393241852526d91ae62e4bdee86b57de4fb65394cf974d1b1a4823ec75980` |
| `audit_m1i` | `c562b8994b53b266145a6739d0feadc42c2ff02327eff44dae85da271d5a50fe` |
| 沿用 `for_b_exclusions_m1f` | `e72662b1a843172bd140c1e30601b75a16a8c7e4f1ee7b22bcba1526e7936116` |

`reader_fit.private.jsonl` SHA256：`c4ee04f8e4975414c366e1a0bbf8c3b79b82571fcd7c518935cbc3d5cc5dfb1d`。

本阶段 producer commit 为 `5f8387f35e104d91a6f5f87464534917ff153ea4`，生产代码无未提交修改。机器验收摘要见 [A_DATA_READY.json](A_DATA_READY.json)。私有位置、用途及归属封印列于 `audit_m1i/excluded_private_inventory.json`；包含审计包自身的完整清单为 `EXCLUDED_INVENTORY_M1I.private.json`，SHA256 `6c44ef126793c888a75369f2ad830c8d7bfd02eba242c42de00279bb5fa407b9`。无伪造公开数据链接。选择文件中的未读状态及 `TARGETS_UNREAD` 文件名保留选择时点含义，当前完成状态以审查和验收记录为准。

`for_b_runtime_m1e`、60 条 fit L0／L1M 请求、13 个 dev 家族的 78 条 Skill 六臂请求及 6 个 fit 家族的 36 条 Skill 六臂请求均保持不变、仍为 NOT_RUN。fit 与 dev 不混用；不同资源目录的请求不能直接假定原生 prompt 相同或减算调用数。B 接收状态仍为 PENDING。

继续扩充自然回复至首批 300–500、再到 1,000–2,000，推进真实支持、变化／保持组、40 家族 Skill 开发对照、归因与风险／成本／一致性统计。所有模型／GPU／付费／正式测试继续遵循既有授权，CPU 就绪不代表运行获批。
