# PR79 认可后的交接与独立理解诊断材料

2026-12-04 JST。**唯一 G1 fit 保持原字节：212 行、28 步，SHA256 `cce156cee5aab37ad868e514a0b17645c482780e983d6108060708fa87ac6a43`。没有重新选择、编译或增加训练目标。**

## B 的实际训练交接优先

已接收并核验 B 自己生成的 `verify_3578acf3/FIT_VERIFY_SUMMARY.json` 与 `CHECK_READER.3578acf3.v21.json`：均绑定上述 fit，212 行、28 步、零超长拒收。B 的兼容执行提交为 `3578acf3df47e3cfbb9795d299f8295f494a2973`；保守 T1 worst 2077 秒，沿用 2100 秒配额，未改变训练参数。

本轮新增优先交接 `/opt/tokkio-data0/naa/20261129/handoff/A_PR79_ACCEPTED_G1_PRIORITY_FOR_B.json`，明确研究者已认可 PR79、目标禁止再变，直接按既有批准执行 B 自有 T1，再做同104输入的 D2K。它是 A 的交接记录，不能冒称 B 训练回执。当前尚未收到真实完整 T1、adapter 或 D2K 封存，不能声称训练或 G0/G1 效果比较完成。新理解/文献/联合场景材料均不成为前门。

原 J0 的96条、32/64来源隔离、真人页面及锁定64不变；旧AI可供有限调试参考，独立可信主观评价仍未认证。原 M0 保持18组、每模型80评分格，严格必要行为改变只有两个旧组。

## 固定48次，而非新增48次

复用 PR79 原六个正常输入、来源和24个 S×N 单元的字节身份。六任务为 N24、E25-H2、E30-H0、E35-H0、E45-H0、N16，均为已暴露 fit 侧诊断；它们不是独立泛化样本。独立探针只判断理解，不输出最终回复，其结果不回填自然生成。

| 组别 | 次数 | 每次输出上限 | 输入 token 合计 |
|---|---:|---:|---:|
| 原G0四格：状态辅助有/无 × 需求辅助有/无 | 24 | 1024 | 17514 |
| G0正常输入思考模式对照 | 6 | 1024（含思考） | 3479 |
| G0独立 Understanding Probe | 6 | 2048 | 6049 |
| G1独立 Understanding Probe | 6 | 2048 | 6049 |
| G1正常自然生成 | 6 | 1024 | 3491 |
| 合计 | 48 | 总输出上限61440 | 36582 |

以已存在的本地 Qwen35 原生 tokenizer 完成 CPU 编码，单输入最多1371 tokens，无截断，无权重加载或下载。正常消息逐字相同；思考模板因打开 `enable_thinking` 而原生输入比关闭模式少2个控制 token，这是模板差异，不是删减来源。其余解码条件沿用原greedy/seed/stop配置。

6个 G0 思考调用只改模式开关；总输出上限含 thought，可能挤占最终答案。记录实际 thought/final tokens（后端可分时）、无最终答案、截断和失败，不追加续写/重试。12个探针采用更长2048以容纳十维带证据JSON；因此探针不是自然回复成本/质量的同任务直接对比。

本轮只交预算材料，不启动48次调用。B 需根据相应推理速度、模型加载、adapter切换和模式支持核算保守耗时，不能拿训练吞吐换算推理时间。当前通用 manifest 检查默认禁止 thinking，B 应显式核对这六条的模板/运行绑定；不能静默丢弃开关或普遍放松检查。G1 的实际执行身份必须等真实完整 T1 回执及 adapter/config/init/hash绑定，当前均为 pending，无虚构模型身份。

## 评价和人工核验

[评价合同](EVALUATION_CONTRACT_ZH.md) 将规范正确、实际观察正确、CPU比较正确分层。十维理解与七维行为/帮助评价分开；硬约束、用户需求、软偏好、事实证据和不确定性不混用。AI参考含逐维原英文来源，不向模型暴露。

G0/G1各报告固定六项的理解×行为四格、unknown/not_scored、各维证据及错误类型/严重度。缺失结果保留分母，不伪造准确率。独立探针不是自然生成内部认知的直接观测；也不能将正常输入探针结果复制到辅助/思考条件。探针本身可能有测量负担及表达效应，本轮用于定位可见理解和行为之间的差异。

本机中文核验页：`understanding_probe_v2/REVIEW_ZH.private.html`（相对于私有新A根目录）。完整原英文正常输入、来源及A侧参考可见，实际输出全部NOT_RUN；两位真人仍pending。本轮没有把AI审核包装为独立人评，也未要求研究者立即完成全部人评。

## SupportNeed、联合场景与GCU

[SupportNeed追溯](SUPPORTNEED_TRACE_ZH.md)：16/16条定位到完整合法原对话、来源身份和实际可见窗口，重建fit-only包精确命中旧SHA。4条窗口不是完整连续前缀；旧界面曾显示的 situation 仍受诊断专用限制，不能自动进入新输入。旧A/B原始人评文件未找回，来源匹配不等于独立人评认证或真实需求金标。没有打开8条confirmation。

[联合场景](JOINT_SCENARIOS_ZH.md)：从12个旧overlap组选4个，准备16个已知需求方向×可行状态主格和8个unknown格；另附16个同方向/状态的隐含表达变体。40份文本是后续可审查材料，全部不占本轮48调用、不入G1、不取得运行批准。允许多个正确行为，不强制反转。

[GCU证据稿](GCU_EVIDENCE_ZH.md)：认真保留独立部署及COMET/COMET-M/DIALeCT预训练复用的可能，分测候选覆盖、来源支持、主体/时间/条件修正及自然帮助贡献。未下载或训练。APRICOT、U-Define及必要资产澄清已一次性更新 [PR76](https://github.com/chensiyu7812/Metacom5_3/pull/76)，提交 `4bda574b70b58a92f2f63c75a32b89ff55e16cd2`，无逐篇提交。

## 交付身份

私有新A根目录：`/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/`。

- 当前探针材料 `understanding_probe_v2/DELIVERY_SEAL.json`：`fce5257f40aaaa0dd6868a617b929745d9dff818fb51669cde01624ed894d262`。v1为被交叉核读纠正的历史草稿，保留不覆盖；当前B包只引用v2。
- B白名单包 `understanding_for_b_v1/DELIVERY_SEAL.json`：`9fba545c63a4e1f35fafd837935e26c2d1b5e1185fde4c6d6c5a6c34216e9805`。仅正常输入、48逻辑请求、模板、原生预算及汇总，不含A参考、旧回复或标签。
- B预算交接 `/opt/tokkio-data0/naa/20261129/handoff/A_PR79_UNDERSTANDING_CPU_BUDGET_FOR_B.json`。`execution_authorized=false`；不改变已经批准的G1训练授权。
- CPU构建入口 `project/scripts/need_aware/understanding_probe_materials.py`；合成测试覆盖输入隔离、无答案回填、模式/预算、missing/unknown、规范争议、观察引文与输出哈希绑定。复建与收口见 `CPU_VALIDATION.json` 和 `CPU_COMMANDS.sh`。

没有新生成、GPU、模型下载、完整训练框架、M1/RL、第二论文执行线或正式测试访问。D1/D2实际回复本轮仍未读取。
