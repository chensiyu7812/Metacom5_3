# NAC v1 M1v：自然支持监督继续扩充

实际新增 **66 条 ESConv 原始人类自然回复**。当前 Generator 训练包共 **769 条＝250 条自然回复＋519 条辅助监督**；自然回复为 226 条 ESConv 人类来源、24 条已发布 WildFeedback 模型来源，覆盖 203 个来源家族。全部训练记录涉及 235 个家族。辅助监督仍单列，不替代自然回复。

沿用 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`。生产实现为 `61ccd04fba716d0cda31fbd5ab166412b8248c11`，六个新包均记录 `producer_code_dirty=false`；本阶段仅开展 CPU 数据准备与验收，没有新增研究模型推理、训练、GPU、付费调用或正式测试访问。

## 实际来源与监督

本批选取 150 个既有合法 ESConv fit 家族的后续回合，没有新分配来源。选择只看输入：目标晚于该来源全部先前已审查 target；当前用户消息至少 12 词、完整输入最多 600 词，每家族取最早合格位置，再以固定家族哈希和 seed 20261207 取前 150。可选范围为 1,002 个位置、312 个家族；没有用策略标签、回复质量或模型表现挑选。这种长度限制与既有 fit 范围不代表自然总体分布。

150 个完整输入均逐条阅读，帮助目标全部冻结后才阅读原始下一条助手回复。核验其目标回合也晚于已审查原生规范的输入截止点；此前因家族溯源看过更晚用户文本的两个来源继续排除。全部原始来源坐标、版本、内容指纹、角色、输入前缀及回复字节核对通过。只解码这 150 个已准入 train 来源，未打开正式测试内容。没有改写 target、拼接下一条助手消息或生成替代答案。

本批 **66 qualified／53 fail／31 unknown**，累计 714 条审查为 **250 qualified／282 fail／182 unknown**。准入包含适切的倾听、澄清、自然收尾，以及尊重不愿联系、已尝试无效、独立学习、照护及收入限制的支持。明确拒绝后的重复施压、虚构助手个人经历、误读已发生事件、未处理明确安全信号、无依据政策保证等保留为失败或未知。审查单位始终是单条完整原始助手消息；未完成的片段不与后续消息拼接补全。

涉及可核查外部事实的少量目标，参考了 [NHS counselling](https://www.nhs.uk/tests-and-treatments/counselling/)、[NHS coping guidance](https://www.nhs.uk/mental-health/self-help/tips-and-support/cope-with-depression/)、[NCCIH yoga evidence](https://www.nccih.nih.gov/health/yoga-effectiveness-and-safety)及 [BLS 职业分类](https://www.bls.gov/soc/2018/major_groups.htm#35-0000)。只支持有限的可选帮助方向及职业类别存在；不证明个体疗效、服务可及性、当前职位空缺、经营许可、收入、考试成绩或疫情安全。

全部判断均为 AI 来源审查，独立真人审查为 0，不冒充临床认定或正式模型评价。输入帮助目标仅用于 D3 审查，不自动成为 runtime 规范或 Skill 适用性标签。新增 66 条中，28 条来自以前已有合格目标的家族，38 条是已分配家族的首条合格目标。250 条自然回复按 203 个来源家族统计，不将回复数量计作独立家族数。

## 旧包保留与接口

恢复的旧 60 家族登记、额外曝光和组件排除保持；本批与恢复 ESConv18 原始来源交集为 0。当前全部训练与已排除家族、12,735-key owner 保护表交集均为 0。这只覆盖已记录曝光和可核查组件；更早 MSC62 仍为 unknown，不阻塞其他合法来源建设。

旧 M1u 的 **703 条 fit／reader 行、564 条审查行均是新版本的精确字节前缀**。新包继续从 `data_m1t_fit_support` 的 519 条辅助快照和累计审查构建，避免把扩充后的训练包重复当成辅助输入。所有旧封印及历史研究结果保留。

新增训练记录自带完整原生 `messages` 和来源版本／哈希／回合绑定。66 个新目标中，5 个 task 已有 runtime anchor，61 个没有；无需补造 runtime 才能读取这些训练输入，也不升级旧 runtime 审查状态。A-only 规范、质量判断和完整候选池没有进入 B 模型运行输入。

本阶段新增 runtime、受控组及模型请求均为 0；继续使用 M1t 的 **503 条 runtime、58 fit＋6 dev 完整组及 70 条固定当前消息的历史变化／保持比较**。已有 fit memory、Support Skill 六臂、归因和多轮请求保持。`pairs=0`、`group_loss_eligible=0`；输入组方向不等于尚未取得的真实模型输出偏好。

## B 交接与验收

共享 run：`20261207/nac_a_v1`。计数、生产提交及全部新包封印见 [A_DATA_READY.json](A_DATA_READY.json)。原文、目标、判断和映射留在私有共享资产目录。

| 当前包 | manifest SHA256 |
|---|---|
| `for_b_train_m1v` | `b02e3f429dc711bfa4d774feac4f3dc4f897ed43682a1f5b380f4cc583c8653e` |
| `for_b_cost_inputs_m1v` | `68015a10f4e0cb80a6b076fcf3a8121d5b0119f27935f4b4df6fdb79935615fe` |
| 沿用 `for_b_runtime_m1t` | `2f0f3c2f7cd779a62e5921eea52cf72d503108862ae3f8c08a64af42e66b80e9` |
| 沿用 `for_b_exclusions_m1s` | `c967dbc4dff14f6f200b32b60edaaa07bf814a7f62adf6f1afb4225c9728d614` |

原生 tokenizer／训练 reader **769／769 成功、超长拒收 0**，chat IDs 与推理模板一致；token p50／p95／max＝530／1089／1669，CPU 实测 7.2 秒。训练步数估计不是执行结果或授权。原始来源、审查时间顺序、精确前缀、保护交集和接口验收均通过。192 项 CPU 测试／20 CLI 是实现未变的 M1s 成功基线，没有宣称本阶段重跑。M1u PM 远端 CI 已成功；M1v CI 以实际 PR 状态为准。

成本仍是 **1,186 个逻辑槽位**：十个生成包的 1,162 槽位，加 24 个旧 A 身份复用核对槽位。population／logical／physical 文件与 M1u 逐字节一致，仅追加本批 reader CPU 7.2 秒；这不是全部离线准备成本。NAC physical execution 为 0，未知模型成本为空；旧 SA 有历史执行，但复用身份和成本归属待 B 核对，逻辑槽位不代替实际运行预算。

私有 `audit_m1v` 包含选择、输入、目标冻结、原始回复、逐条判断、脚本、包绑定和验收等 32 文件。封印为 `19c4f5e3e866600e86a6dc46cd9d3adafe128529ad7f5a2a8ca26995ecf10feb`；私有位置／用途／所属封印清单 SHA 为 `b757f1b48c035210370fa373d41d9c2715d4f71386d9628b2865de8f97fa80a6`。

B 签收为 PENDING。[M1o 六臂](../a_m1o/README_ZH.md)、[M1q 多轮](../a_m1q/README_ZH.md)、[M1s 归因](../a_m1s/README_ZH.md)和 [M1t 成组数据](../a_m1t/README_ZH.md)继续保留并按既有授权接入。自然回复 250 条仍低于首批 300–500 条；继续扩充真实支持与变化／保持材料，并在收到 B 的合法实际输出后完成对应评价。M1、模型收益和完整 NAC v1 尚未完成。
