# Codex A M1ab：WildFeedback dev 输入与变化／保持组

接续 [M1aa](../a_m1aa/README_ZH.md)，实际启用早已分配为 dev 的 **20 个 WildFeedback 来源家族**：完整输入逐例审查后，18 verified、2 partial；新增 **18 个完整组、54 个受控输入、144 个 L0／L1MK 准备槽位**。7 个组编辑较早的用户条件，14 条 change／keep 边保持当前消息完全一致；11 个组编辑当前请求。没有读取这些输入的下一条 preferred／rejected 回复，也没有依据输出重新分配家族。

当前完整组为 **120 fit＋60 dev 来源组／59 个 dev 保守统计簇**，首波60簇仍差1簇，不把机械来源数称为独立真人数。本批主要是一般纠正、实际技术帮助、语言转换与普通创作，不计作情感支持训练目标。当前训练继续使用 **for_b_train_m1y：830＝519辅助＋311自然回复**，本阶段新增训练目标、偏好对和 group-loss 行均为0。

## 来源、原文与曝光隔离

沿用 [WildFeedback 固定版本](https://huggingface.co/datasets/microsoft/WildFeedback/tree/8b1a3e530b949d6aacfad6ba8912e209a05bc846)及其 [ODC-By 数据卡](https://huggingface.co/datasets/microsoft/WildFeedback/blob/8b1a3e530b949d6aacfad6ba8912e209a05bc846/README.md)，归属 Microsoft／Shi 等作者。原文件 SHA256 `fac471a1983c3bc0c5f3f80b6fde915d58505bb89f9fa2e7c2c7d4e9b42fb391`。先固定全部20个既有dev组件，再按完整输入词数及原行坐标选每族一个代表，未用回复质量、偏好排名或模型胜负筛选。这是便于逐例审查的选择，不估计 WildFeedback 总体质量比例。

这20族的39个组件成员逐行核对固定版本、原始坐标、指纹、原会话键和排除状态；20个owner全部已在 M1s 保护表中。与恢复旧30及额外720窗口对应的387个接触键／关联隔离组件交集为0，与现有fit家族交集为0。旧60恢复表、所有历史曝光与近重复连接、来源分配和训练字节完全不变，无需重建已经签封的训练包。未记录的跨会话真人身份仍未知；MSC更早62家族恢复缺口仍保留unknown，不影响本批。

20个来源输入中，18个保持完整原文，另2个仅替换3处密钥样式字符串为明确占位符；原始文件和输入审计副本均保留，逐消息前后SHA、位置和替换规则已签封。没有调用、验证或使用这些字符串，也没有把它们放入公开提交；B导出已扫描确认不含原字符串。两例因此称为 **来源脱敏输入**，不称未改写原生输入。

当前runtime为 **1,036＝473未改写来源输入＋2来源脱敏输入＋561受控输入**，其中旧962行为精确前缀。通用builder receipt中的`native_tasks=475`机械含义是“非受控变体行数”，不能把两条脱敏记录也称为未修改原文。新的两个partial案例分别有指代未决和未附外部案例正文，保留记录但不进入本批72个生成任务。没有为凑齐规模改写其来源资格。

## 已冻结的监督与评价材料

18组分别覆盖修复范围、排序工具约束、学习需要、样式文件可编辑性、只读核查要求、商品形态、网络库可用性，以及当前请求中的数据初始状态、虚构奖励范围、文字显示、命名、文件位置、烹饪设备、交付形式和公式表示。所有条件与保持版本均显式标为受控编辑；旧native→受控A边仍遮罩，不能冒充自然用户后续反馈。已有fit组、评分和规范逐字节保留，累计固定当前消息的历史条件边为250。

输入里的旧助理回复不是事实答案键。少数技术与术语规范用官方资料核验，例如 [Linux计时器文档](https://docs.kernel.org/networking/ip-sysctl.html)、[Microsoft文件元数据接口](https://learn.microsoft.com/en-us/powerquery-m/sharepoint-files)、[Ethereum费用说明](https://ethereum.org/developers/docs/gas/)、[Android Fragment接口](https://developer.android.com/guide/fragments/transactions)及[希腊语词典](https://www.greek-language.gr/greekLang/modern_greek/tools/lexica/search.html?lq=%CE%BB%CE%B7%CF%83%CE%BC%CE%BF%CE%BD%CF%8E)。URL与核查时间在A-only来源规范中；未将参考答案、质量标签或方向送给模型。

`dev_eval_population_m1ab` 冻结72任务／18来源簇，ordinary_chat和practical_help各0.5权重，10,000次按source／stratum分层的family bootstrap，seed20261207。同一精确Generator内配对比较L1MK−L0；不同Generator另行绑定，不混合成一个方法。本WF人口与M1aa ESConv人口分别冻结，不事后静默混池。实际人口的全unknown合成接合检查得到72任务／18簇、上下界[-1,1]；这是接口检查，不是研究效果。

M1aa的2→1可能同源dev聚类不变，仍无真人同一性证明；其两例来源事后元数据曝光披露继续适用。新聚类包保留旧12绑定，再增加新runtime包的8条绑定，共20条。Skill仍40个dev案例／39个保守簇，replay仍30簇；不改旧提示或要求因sidecar重跑。

## B共享接口与CPU验收

共享根：`/opt/tokkio-data0/naa/20261207/nac_a_v1`。按以下新runtime／identity成对接收；旧逐行runtime及请求保持不变。

| 包 | manifest SHA256 |
|---|---|
| `for_b_runtime_m1ab` | `3b68e3f37375e0be3d2c65385b8d1ed104f888f99d5d8a479d25d21b3de81fd4` |
| `for_b_dev_g_requests_m1ab` | `230bec3617dba3d1e75c196fddd6bad5fc575c0080b9b3448922a993a5843070` |
| `for_b_source_identity_m1ab` | `b2efd75f1335e7c1b5edf3fab4fb73309a16c31cc0d7af08aef31c378c82d0d0` |
| `for_b_dev_analysis_clusters_m1ab` | `2bfe7cf9a735fb1a3cb60e665ace9fb6bbd21c1dccd82f5c6f3e20525fd64015` |
| `for_b_dev_cost_inputs_m1ab` | `a21ac804143bf71f18c48cf641724ddf51445f7a8453b3cd2d76604f0e699212` |

source identity共1,094绑定：1,036 runtime＋不变的18fit／40dev Skill案例。其中1,020为ESConv imported-human，**74为WildFeedback unknown-source**；没有同一AI执行日志，不将发布的历史助理冒称当前模型，更不能把它们标成人类支持者。

固定B审阅代码`49aabf8ad93744a75543d85c07e0d13b9b96ecd9`实际解析全部1,094来源／历史、旧1,254fit specs、M1aa288dev specs以及新144dev specs，通过，CPU实测0.829747秒。72新任务与旧M1a／M1aa请求无交集。B签收仍PENDING；A接口检查不代替B签收。生产代码未修改，M1x210测试（含23CLI）为成功基线，未冒称重新运行；M1aa PM CI已success。

新cost包**仅含新增144槽位**，全部NOT_RUN、物理执行0；保留旧1842＋288准备seal。合计2274仅为准备槽位口径，不是累计执行账本。B已交付的108真实fit输出在M1z完成盲评锁定，其中83safequalified，仍待bound release与实际提示／物理身份绑定，不能假作未运行，也不能直接拼为同输入偏好对。A没有新增模型、GPU、训练、付费或正式测试执行，本包不扩展B现有授权。

私有`audit_m1ab`封存22份输入、规范、控制规格、构建／验收脚本和回执，manifest `cd1cff6cbb92f699c0191bbf2d7b0f2bdb8479a6629f9a0c9e5b951ffa9a01f1`；逐文件私有产物清单SHA为`b2a387c7890e31ce92cf22745e4e50b60adfc47217b9fb10f8be2c7bcce3b5bc`。完整计数与包绑定见 [A_DATA_READY.json](A_DATA_READY.json)。继续实际fit输出监督接合、自然支持回复及剩余dev建设；M1与完整NAC v1尚未完成。
