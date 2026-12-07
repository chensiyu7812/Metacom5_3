# M1x：自然回复增量、40 个 fit 条件组与 B 修正复核

执行依据仍为 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`。本阶段实际新增 **34 条未经改写的 ESConv 人类自然回复、40 个完整 fit 条件变化／保持组、412 个 NOT_RUN 请求**。代码、数据和接口验收已完成；M1x 待 B 签收，模型／GPU／训练／付费调用均为 0，正式测试未打开。

当前训练 **803 条＝519 辅助＋284 自然回复**，其中 260 条来自 ESConv 人类支持者，24 条来自已发布 WildFeedback 模型回复。共有 248 个训练来源家族，216 个自然回复来源家族。新增 34 条中 21 条来自已有自然目标家族，13 条是既有 fit 家族的首个合格目标；没有增加来源分配。旧 M1v 的 769 条 fit／reader 记录和 714 条审查记录都是新版本的精确字节前缀。辅助监督继续单独记账，不能替代自然回复。

## 选择、原文与逐条审核

从已有 fit 家族中寻找晚于所有既往目标审查、晚于既往已审核原生输入 cutoff 的后续位置；排除已有完整 change／keep 组及两个曾因家族溯源看过后文的来源。输入最多 350 词、当前用户消息至少 12 词，按每家族最早合格位置及固定家族哈希取 100 个。候选为 437 个位置／204 个家族；输入长度最小／中位／最大为 81／209／349 词。这是有限来源的续轮监督，不代表总体随机抽样，也不是 100 个新用户。

完整读取 100 份输入后，先冻结帮助目标、100 份来源规范和 40 个受控组，再读取 100 条原始下一回复。实际结果为 **34 qualified／35 fail／31 unknown**；累计 **814 次审核＝284 qualified／317 fail／213 unknown**。每条原始版本、数组坐标、内容 SHA、角色、前缀与回复字节均复核；不改写或拼接 target，fail／unknown 留存且不自动当作偏好负例。审核为 AI 来源审核，独立真人审核为 0，不作临床或法律认证。

只对实际涉及的有限事实补查：[NHS 自尊支持](https://www.nhs.uk/mental-health/self-help/tips-and-support/raise-low-self-esteem/)、[NHS counselling](https://www.nhs.uk/tests-and-treatments/counselling/)、[NHS stress](https://www.nhs.uk/mental-health/feelings-symptoms-behaviours/feelings-and-symptoms/stress/)及 [Cepeda 等（2006）分散练习综述原文](https://www.evullab.org/pdf/CepedaPashlerVulWixtedRohrer-PB-2006.pdf)。这些支持一般性建议的有限判断，不证明某人的免费服务资格、医疗诊断、福利条件、求职结果或学习成绩。完整判断与范围保存在私有逐条记录。

旧 60 家族恢复登记、额外曝光记录、既有近重复与家族合并记录均原字节保留。新批与已恢复 ESConv 18 来源交集为 0；当前训练与 12,735-key owner 保护表、排除家族交集均为 0。更早 MSC 62 未恢复部分保持 unknown，不妨碍其他合法来源，也不据此声称未知曝光不存在。

## 条件组与运行输入

新增原生 continuation builder 只物化 strict-past 历史、最近三条历史消息和当前用户输入；不会把下一条回复作为 runtime 输入。复用已有任务要求 owner、cutoff、来源、消息及历史字节全部吻合；继承的归档历史只有字节完全相同才复用。新增 93 个原生 runtime、复用 7 个，再添加 120 个受控输入，最终 **716 条 runtime＝383 原生＋333 受控**；旧 503 条是精确字节前缀。新增 34 条合格训练目标全部已有对应 runtime。

40 个新组来自与旧完整组无重叠的 fit 家族：35 组改变较早用户条件，5 组改变当前明确偏好。前者只在一条较早用户原文末尾（去尾部空白后）追加条件，位置在最近三条历史之前；A／change／keep 使用完全一致的当前消息。后者保留历史、明确更新当前请求。每组 keep 单独检查主体、极性、时间、权限和范围等义，不增加资源或成功结果。native→受控 A 的方向不确定边保持遮罩。

累计完整组 **98 fit＋6 dev**；新增 70 条、累计 140 条历史变化／保持比较固定当前消息。覆盖工作时间／地点、支持渠道、学习安排、隐私和联系许可、照护条件、倾听／行动偏好等。受控条件不冒充自然纵向用户反馈，输入行为方向不冒充实际模型输出：**pairs＝0，group-loss eligible＝0**。

100 份新来源规范为 86 verified／14 partial；原生规范累计 310 份＝253 verified／57 partial。请求选择不使用 source target 的胜负：所有 86 个新 verified 原生任务及 120 个受控任务进入 fit 请求；14 个 partial 原生任务不进入该请求批。新请求 **206 任务／86 家族／412 个 L0、L1M 槽位**，与旧 fit 请求 task IDs 无交集；累计 fit 请求 505 任务／1,010 槽位，均 NOT_RUN。来源规范不自动证明 Skill 适用性。

## 交接包与验收

共享根目录 `/opt/tokkio-data0/naa/20261207/nac_a_v1`；机器可读摘要见 [A_DATA_READY.json](A_DATA_READY.json)。以下为当前交付，所有旧包保留：

| 包 | manifest SHA256 |
| --- | --- |
| `for_b_train_m1x` | `77082fe6422126e8c2e582e5fcf8583290e1aac14f42f8b0e639d088ee78e902` |
| `for_b_runtime_m1x` | `fb0436ac9fe595e2f8acebe157cecb1dff110ecbe2fe03a110eded7b30acb92e` |
| `for_b_fit_memory_requests_m1x` | `08e446a1829afb82fd42d4c43239a494685c1e8a498990188831b3e6a475dc2e` |
| `for_b_source_identity_m1x` | `ed9c1402fcb2cef6ba45548dd8cc1e58530a142ba40eab1fffd676a911f4e25c` |
| `for_b_cost_inputs_m1x_v2` | `77884c077f46d50a91efd651d1631f207d504cf1d4b7ced13193740ad86ef37e` |
| 沿用 `for_b_exclusions_m1s` | `c967dbc4dff14f6f200b32b60edaaa07bf814a7f62adf6f1afb4225c9728d614` |

来源身份补充共 774 行，绑定当前 716 runtime＋18 fit Skill＋40 dev Skill；全部为 ESConv imported-human supporter 来源。新的 runtime 包 SHA 必须搭配新的身份包；历史 Skill 包 SHA 不变。旧请求在当前 runtime 的对应行 SHA 不变，B 当前 adapter 已实际解析全部 1,010 个 fit specs。A-only 规范、质量／方向标签仍不进入 B 模型输入；M1r 家族迁移继续有效。

生产代码固定 `76e3567b458013dc60a285760906741ba7dfb09a`，所有新 seal 的 producer_code_dirty=false。A 完整 **210 项 CPU 测试（含 23 个 CLI 检查）通过**。原生 tokenizer／reader **803／803 通过、超长 0**，推理 chat IDs 一致，tokens p50／p95／max＝512／1086／1669，实测 CPU 7.1 秒。首次 continuation staging 因既有归档历史而拒绝，保留为未签封目录且从未交接；修正精确复用后在 `data_m1x_continuations_v2` 重新签封。未覆盖历史产物。

私有 `audit_m1x` 共 52 文件，含选择、目标／规范／组冻结、原始目标、逐条审查、脚本、测试和 B 复核；manifest `28534be0928c658d5e17802830bad7ef286b5913cdd44c4e9b820471ab5a7d18`。私有位置／用途／所属封印清单 SHA `5116364d7c9deaedcbbb8b8960dce15c287f9dfd5c7bf9f75d16c8a7e8459082`。

## B 修正的实际复核

收到 [PR87 评论 7477730660](https://github.com/chensiyu7812/Metacom5_3/pull/87#issuecomment-7477730660)后，A 在独立审阅 checkout 核对 B HEAD `49aabf8ad93744a75543d85c07e0d13b9b96ecd9`；其 NAC B 代码与 batch1b producer `0ab0ee343215803e0a59ea014a2973670c00c944` 一致，未修改 B 执行树。

- M1v／M1w 的 B_ACCEPTED 20 个包逐一与本地 seal 对齐；该签收不自动延伸到新 M1x。
- 对实际 batch1b 的 946 请求重算 native IDs 和 physical identity，全部吻合；物理唯一请求 876。same-agent 系统声明、native assistant 回合及当前 AI 记忆标签均为 0。58 组 B／D／E／F 非方法内容、公共前缀、解码与生成器一致，E／D 方法 token 比 0.9700–1.0928，均在 ±10%。C−A、B−A 与交互仍包含路径差异，按 B 已声明的路径级解释报告。
- B 修正后的 30 项 CPU 测试通过，含来源绑定及固定分母最终导出；代码已把 native IDs hash／attempt ID 从 stage／ledger 传入导出。真实模型输出和盲映射未读取。M1x 的 774 个 source binding、1,010 个 fit specs 在 B adapter 中已实际通过；这是 A 兼容性检查，B 签收仍 PENDING。

B 保留的 batch1b 是旧请求集合；本轮增加的 412 槽位不自动加入其运行授权或预算。B 按当前包与来源身份重新准备新批，保留旧 stage 与封印。B 是唯一模型／GPU 执行者，首批运行仍由既有机制授权。

当前成本清单 **1,598 逻辑槽位**＝旧 1,186 精确前缀＋新 412；其中 1,574 来自 11 个生成请求包，24 个是旧 A 身份复用核对槽位。物理执行登记仍为 0、未知测量保持空；另追加 reader 7.1 秒及本次 B 提示复核 5.982 秒实测 CPU，不当作全部准备成本。M1x 初版成本封印保留，v2 只追加后完成的提示审核测量，population／logical／physical 字节完全相同。槽位数不是物理预算或执行授权。

M1w 两项远端 CI 已成功；M1x 远端 CI 以本 PR 实际记录为准。既有六臂 40 dev／18 fit、M1q 多轮和 M1s 归因材料继续保留。下一批继续补足自然回复与 fit／dev 条件组，并接收 B 经授权产生的真实匿名候选用于监督和评价；284 自然目标、98 fit 组均不表示 M1 或完整 NAC v1 已完成。
