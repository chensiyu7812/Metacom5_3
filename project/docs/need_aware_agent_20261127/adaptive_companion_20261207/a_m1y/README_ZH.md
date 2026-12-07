# M1y：311 条自然回复与首批 120 个 fit 条件组

按 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e` 继续实施。本批新增 **27 条未经改写的 ESConv 原始回复、22 个完整 fit 变化／保持组及 244 个 NOT_RUN 请求**。A 的数据和接口验收已完成，B 签收待回执；A 未执行模型、训练、GPU、付费调用或正式测试。

当前训练 **830 条＝519 辅助＋311 自然回复**（287 人类来源／24 发布 WF 模型来源），261 个全部训练来源家族、229 个自然回复来源家族。新增 27 条中 14 条来自已有自然目标家族，13 条是既有 fit 家族的首个合格目标。旧 M1x803 条 fit／reader 与 814 条来源审查记录为精确字节前缀。辅助监督不替代自然回复，短确认／倾听／澄清和实际建议按当前需求分别判断，不把回复条数当独立用户数。

## 原始来源与审核

从 297 个合格后续位置／137 个既有 fit 家族按预先输入条件选择 75 个家族：每族最早位置、输入最多 350 词、当前消息至少 12 词，再按固定家族哈希排序。全部位置晚于既往目标审查和已审查原生输入 cutoff；排除已有完整组及两个曾因溯源看过后文的来源。输入长度最小／中位／最大＝123／216／350 词，没有重新分配来源或按 target 质量抽样。

75 份输入完整读完后冻结帮助目标、来源规范与 22 个受控组，随后才读取全部原始下一回复。实际 **27 qualified／27 fail／21 unknown**，累计 **889 次审核＝311 qualified／344 fail／234 unknown**。原文件版本、数组坐标、内容指纹、角色、前缀和 target 字节全部复核；未改写或拼接回复，失败与未知保留，不自动生成偏好负例。所有审核均为 AI 来源审核，独立真人为 0。

原目标冻结记录保留。读取 target 前，将 10 条目标的自由书写行为词 safety／affirm 映射到既有接口的 conditional／listen，形成 v2 目标及独立冻结指纹；安全目标、硬约束、来源文本和其他字段不变。规范使用 v2，两个版本均在私有 audit 中可查，未新增行为本体或研究门槛。

有限外部核验包括 [NHS anxiety](https://www.nhs.uk/mental-health/feelings-symptoms-behaviours/feelings-and-symptoms/anxiety-fear-panic/)、[NHS alcohol-use disorder](https://www.nhs.uk/conditions/alcohol-use-disorder/)、[NIMH suicide-support steps](https://www.nimh.nih.gov/health/publications/5-action-steps-for-helping-someone-in-emotional-pain)、[NHS exercise](https://www.nhs.uk/live-well/exercise/exercise-health-benefits/)和 [NHS insomnia](https://www.nhs.uk/conditions/insomnia/)。用于核对一般活动益处、自助支持的边界和明确风险表达后的响应；不认证个体诊断、药物选择、疗效、地方福利／法律／天气或平台规则。具体判断与引用范围逐条留存。

旧 60 恢复登记、额外曝光、近重复和家族合并记录原字节保留；本批与恢复 ESConv18 来源交集为 0。训练与 12,735-key owner 保护表、排除家族交集为 0。更早 MSC62 缺口仍 unknown；没有据此阻塞其他合法来源或声称未知曝光不存在。

## 行为组与 B 接口

75 个原生位置新增 72 条 runtime、精确复用 3 条已有记录；22 组增加 66 个受控输入，当前 **854 runtime＝455 原生＋399 受控**。旧 716 行和全部旧历史文件精确保留，新 27 条训练目标都有对应 runtime；所有输入仍为 strict-past 历史和当前用户消息，无目标回复泄漏。

22 个新组与旧完整组家族无重叠：18 个较早历史条件组、4 个当前帮助偏好组。历史组只在最近三条消息之前的一条用户原文末尾（去尾部空白后）追加条件，比较时当前消息完全一致；当前偏好组明确改变请求，历史不变。keep 单独检查主体、极性、权限、时间和范围等义。新增 36 条、累计 176 条历史 change／keep 边固定当前消息；方向不明的 native→A 边继续遮罩。

完整组现为 **120 fit＋6 dev**，达到首波 fit 规模，独立 dev 仍需扩充。覆盖社交联系渠道、工作地点／期限沟通、学习时间／媒介、住房养宠许可、礼物领取条件、私人记录方式、支持与休息偏好等。受控变体不冒充自然纵向反馈，**pairs＝0、group-loss eligible＝0**；实际模型输出经核验后另行形成监督。

新来源规范 56 verified／19 partial；原生规范累计 385＝309 verified／76 partial。请求选择独立于 source target 胜负：56 个 verified 原生任务＋66 受控任务，**122 任务／56 家族／244 L0、L1M 槽位**，与旧 fit 请求 task IDs 无交集。累计 fit 请求 627 任务／1,254 槽位。来源规范不自动证明 Skill 适用性。

共享根目录 `/opt/tokkio-data0/naa/20261207/nac_a_v1`，当前包及 manifest SHA256：

| 包 | manifest SHA256 |
| --- | --- |
| `for_b_train_m1y` | `8a1fc780294be78ba006943a3c360a8b7dc93bfa529b411d9dd2ff067175f40b` |
| `for_b_runtime_m1y` | `26b6d18959207d9b080fc36256ce82976d02198f3f41c16827c8d7f730b37e09` |
| `for_b_fit_memory_requests_m1y` | `5d9b5fcd130cfee29776a9e7087cdc32a33fd9131c6b4793aad34e8c6692cc28` |
| `for_b_source_identity_m1y` | `37bf01ce3446422c351784daa067d509da9f2752f1097ebb6163361c5e7e5139` |
| `for_b_cost_inputs_m1y` | `ad9ca58b9c8af0ac645b6667b646c5cd9d4b151a77c15f488c440de26b6a473b` |

继续使用 `for_b_exclusions_m1s`（`c967dbc4dff14f6f200b32b60edaaa07bf814a7f62adf6f1afb4225c9728d614`）。完整计数／验收见 [A_DATA_READY.json](A_DATA_READY.json)。新的身份包绑定当前 runtime854＋不变的 Skill18fit／40dev，共 **912 行**，全部 imported-human supporter；换用新 runtime 包时必须绑定新 identity，旧请求逐行 runtime SHA 不变。A 在固定 B 审阅代码 `49aabf8ad93744a75543d85c07e0d13b9b96ecd9` 中实际解析912个来源绑定和全部1254个 fit specs，均通过。这是 A 的兼容性检查，不代替 B 签收。A-only规范、质量与方向标签不进模型；既有家族迁移保持。

生产提交 `794d04860aac9e00a79e44c78a1a4f46ac0c1e9d`，producer_code_dirty=false，生产实现与 M1x 完全相同。**210 项测试（含23CLI）为 M1x 成功基线，本次数据阶段没有冒称重跑。** 本批原生 reader830／830、超长0、chat IDs一致，tokens p50／p95／max＝505／1082／1669，实测CPU7.2秒。原文、冻结时序、保护交集、旧字节前缀及新历史解析验收全部通过。M1x NAA／PM远端CI均成功。

私有 `audit_m1y` 47文件，manifest `b356cb944d5d4c3fb7a32afd7ab3c74930dac3c4846562b2f8a30798af6e8112`；私有位置／用途／所属封印清单 SHA `5d320d32458ff9ec7d9561e897a8e53ef19f07a92312e4da1a836deab28168cd`。目标两个冻结版本、输入、原回复、全部判断、规范／组、脚本及验收均保留，未覆盖旧封存。

本批准备成本清单 **1842逻辑槽位＝旧1598精确前缀＋244新**：12个生成包1818槽位＋24个旧A身份复用核对槽位；只追加reader实测CPU7.2秒，不声称覆盖全部准备成本。新244槽位不扩大既有B运行授权或预算。

## 已到达的真实输出与后续工作

A在生成本批准备成本封印后获知 [B首批FS1交付](https://github.com/chensiyu7812/Metacom5_3/pull/87#issuecomment-7478906269)：6个fit家族×六臂共36条实际回复，B报告EOS36、343.8GPU秒并附既有授权记录。A已用model模式导入36行匿名包至 `b_exchange_fs1_m1z`，原packet SHA `b7b37bb814664bb753fb42db6a09ffdf0c70eed084e84af20cf3a9823b7e612a`，原salted承诺保留，未读B_HELD／candidate_run／traces／映射。

因此，准备账本中的physical记录0不能解读为B没有实际执行：下一阶段在盲态锁定评分、B按接口释放后追加真实身份与成本归属，保持这次准备seal。优先完成真实FS1候选评价和可训练监督，同时继续独立dev条件组；既有Skill40dev／18fit、多轮和归因材料保留。311条自然回复与120fit组仅完成相应首批材料规模，M1及完整NAC v1仍未完成。
