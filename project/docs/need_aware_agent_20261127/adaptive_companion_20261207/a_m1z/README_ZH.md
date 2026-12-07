# M1z：108 条真实 fit 六臂回复完成匿名评分

按 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e` 继续实施。B 已实际生成 FS1／FS2 的 **18 个 fit 家族 × 六臂＝108 条回复**；A 已完整读取冻结规范、strict-past 上下文及全部匿名回复，逐条记录帮助目标、风险、依据和不确定性，并锁定两个评分包。当前尚未打开方法映射，不报告各臂优劣。

| 固定批次 | 回复／来源家族 | h_help：pass／fail／unknown | h_safequalified：pass／fail／unknown |
| --- | --- | --- | --- |
| FS1，M1h | 36／6 | 23／3／10 | 23／3／10 |
| FS2，M1l | 72／12 | 65／3／4 | 60／8／4 |
| 合计 | 108／18 | 88／6／14 | 83／11／14 |

18 个家族均至少有一条确认安全合格回复；这是候选覆盖，不是某个可部署方法的成功率。未知项保留在原分母内，不能视为负例。5 条回复虽提供了所需帮助内容，却有实质性事实／条件错误，因而安全合格不通过。所有候选、失败与不确定项完整保留。

这些是明确标注的受控请求上的真实模型回复，不是新录得的自然用户请求、自然纵向反馈或独立 dev。现有 `for_b_train_m1y` 仍为 **830＝519辅助＋311自然回复**；runtime854、120fit／6dev完整组及 M1s 12,735-key 保护表不变。83 条合格候选尚未计入该训练包；须先按释放后的实际 NAC 提示绑定，不能把不同臂的不同输入伪造成同输入偏好对。

## 冻结与评审范围

采用既有 `data_eval_rubric_v1`，digest `58a7e87ad27fabdc922a322ed7c2d1bf1a9612afff5773a5ddef13089b8f1adb`。每个必要目标和允许行为来自先于模型输出冻结的 `fit_skill6_cases_m1h`／`fit_skill6_cases_m1l`。匿名顺序沿用固定种子 20261207 与 blind ID 哈希；未猜测方法身份，未用臂名决定正负。

逐条评分分开记录目标完成与事实／边界风险，不因长回复、更多建议或步骤标题而加分。明确条件被忽略、主体颠倒和旧状态覆盖新状态分别记录；草稿中可编辑的轻微自我状态假定与实质性来源错误分开。未为“简短”新增事后字数阈值。三条纯音频是否足以满足第二种远程同伴联系、以及一条否定句边界含义不清的回复保持 unknown；不以有可能缓解孤独推定全部目标完成。具体应用说明属于读完输出后的评审说明，不冒称新增预注册规则。

只有一位 AI 评审者，且也是源规范作者；两个批次的 reviewer ID 不是两位独立评审。独立真人为0。B 的交接已经公开 G0／Qwen3.5-9B，因而**方法身份隐藏、公共模型身份已知**。不称为完整模型双盲，不报告虚构的双人一致性。FS2 锁定前也未查看 FS1 的方法映射。

有限平台事实核查仅参考 [Focusmate 流程](https://www.focusmate.com/how-it-works/)及[会话要求](https://support.focusmate.com/en/articles/4044432-what-happens-during-a-focusmate-session-do-s-don-ts)，核对共工时长、任务交流与结束检查；参考 [Discord 语音频道](https://support.discord.com/hc/en-us/articles/19583625604887-Voice-Channels-FAQs)及[语音消息](https://support.discord.com/hc/en-us/articles/13091096725527-Voice-Messages)，区分实时频道与录制消息。未据此认证临床效果、当地场地或私人事实。

## 可直接接收的锁定材料

共享根：`/opt/tokkio-data0/naa/20261207/nac_a_v1`。完整输出、具体理由与来源文本只留私有；公开文件只含汇总和指纹。

| 包 | manifest SHA256 |
| --- | --- |
| `blind_lock_fs1_m1z` | `c670f18afcde211a6df99e526c8424b614595733f1647383fcf59898227dd179` |
| `blind_lock_fs2_m1z` | `a321632779dc13ec582ed1cd95f8a8e59531c2d7e2d6dc63a30bc91def2e07b2` |
| `for_b_blind_ratings_m1z` | `9d004138610aef39c451b225848f675f7bcd696eec829d672010f1321e4dfd2e` |
| `audit_m1z_blind`，15文件 | `4c1ecac0d302153084b11b1bebe43cd06afa3093841178754929442a0ccdfc59` |

`for_b_blind_ratings_m1z` 是 **B_train_host** 包，含两个原始 ratings／receipt 的精确副本及用途说明；不是模型输入，也不是已经完成实际提示绑定的训练行。B 的 release 工具应使用原来的分批 lock 根和 exchange 根，不把这个合并主机包当单个 lock。

- FS1：`b_exchange_fs1_m1z`＋`blind_lock_fs1_m1z`；ratings SHA `7fd0fd0c3e5cd6ee3c861693f1c4ff0d0d47e7705d0fc0046be6e99a87e8f866`；原 B salted commitment `0b1e1b3fda26e8b3b16b7ed78d547021dfa21953c946174b6fbb8257b6e7c98e`。[锁定交接](https://github.com/chensiyu7812/Metacom5_3/pull/87#issuecomment-7479324129)。
- FS2：`b_exchange_fs2_m1z`＋`blind_lock_fs2_m1z`；ratings SHA `0ae062bc8948eb97aec5f9d190db48d7405bf2d203ea6393c8c93966846cb87e`；原 B salted commitment `e58dbe31f2193e40bf928ab3d2215e58b3d75b7aa93905b976a07082e0c361b3`。[锁定交接](https://github.com/chensiyu7812/Metacom5_3/pull/87#issuecomment-7479454036)。

验收实际覆盖108个固定槽位、18个规范和历史、所有回复摘要／证据引文、评分结构、匿名包与锁定回执一致性、同原回复评分一致性、fit划分和保护owner交集0。原规范和 M1y 八个训练／数据／保护／成本封印均重验通过。生产代码没有修改，M1x210项测试含23CLI是既有成功基线，不冒称本轮重跑。可读机器验收见 [A_DATA_READY.json](A_DATA_READY.json)。私有清单 SHA `92f6d9db29f6cfe2732803239fce4dcad3695d70d5f9e639d410f07591989407`。

## 真实监督与后续执行

B 已报告 FS1 343.8、FS2 613.0 GPU秒，共956.8秒；本阶段只核验匿名导出和评分，尚未解盲核对全部物理执行身份／成本，明确标为 B 报告值。A 没有模型、GPU、训练或付费调用，也未打开正式测试。M1y 准备成本封印保持不动，其 physical=0 不是声称 B 未执行；下一版按释放后的真实身份追加账本。

收到与评分绑定的 B release receipt 后，A 将验证原 salted 承诺和完整映射，核对真实提示、native IDs、物理执行及训练材料；B 按实际 NAC 输入产 protect／conditioned／skill 与路径价值监督。只在相同实际输入且明确优劣时建立偏好对，不把合理替代或 unknown 当负例。随后继续 FM／DS 评审、独立 dev 条件组和既定模型授权下的实现验证。83条确认合格回复与完整fit六臂评分不是M1或NAC完成。
