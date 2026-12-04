# J0：32条有限 Judge 调试接口已对齐

2026-12-04 JST。研究者认可 PR78 后，允许用旧 AI 审读作探索性参考，先支持 B 的有限 Judge 调试；两位真人仍 pending，不阻止该调试。本次只有 CPU 合同和材料，没有 Judge／生成／GPU 调用，没有启用主观奖励或正式评价。

旧 `j0_v3` 的96条、32/64分割、双人页面、全部封存不变。新的最终交付为私有 `conditional_information_learning_20261204/a/j0_debug_v2/`，完整前缀 `/opt/tokkio-data0/naa/resource_learning_20261203_v21/`。早先构建保留；v2 修正旧 renderer 的确定性首尾空白归一识别，未读取新的模型结果或使用验证回复调参。

## 给B的实际材料

`for_b/DEBUG32_REQUESTS.private.jsonl` 仅含原32条调试回复及90个行为观察对象：原回复、实际可见来源、当前请求、观察提示、JSON schema、请求／回复／提示哈希。来源逐项核对实际生成输入；只复现旧 renderer 的首尾 `.strip()`，保留原始记录和实际可见文本。离线状态／行为指导不作为真值或额外应然答案发给 Judge。

`DEBUG32_NORMATIVE_PROPOSALS.private.jsonl` 单独保留90项既有规范提案及本次明确标为 AI 的主体绑定；全部 `provisional_ai`，真人 pending。`DEBUG32_AI_REFERENCES.private.jsonl` 单独保存旧AI原始评语，明确非 human_gold、非新观察标注、非Judge输入、非奖励认证；不把综合旧评语自动拆成每谓词的假“标准答案”。

`LOCKED64_REFERENCE_ONLY.json` 只交64条集合及身份哈希，没有回复或规范标签正文。B只能将32条debug文件用于有限调试；锁定64不得用于调整prompt。一次有界修订及B具体执行／成本批准仍按PR77及实际授权记录，CPU交付不创造额外GPU调用权。真实人评以后独立完成，不能用这些AI参考认证主观奖励或正式评价。

## 核查 B 672243d7 后的版本化修正

实际读取 B 的 `judge_contract.py`，保留其源文件快照；新增独立 `j0_debug_contract.py`，不覆盖B旧模块，也不改旧J0协议或页面。新的 `naa-pr77-j-debug-observation-v2` 在第一次实际 Judge 调用前由 B 绑定。

|问题|新接口行为|
|---|---|
|allowed 与 unknown 合并为 not_scored|allowed 才是非必须行为；未知规范为 normative_unknown，不能变成无评分或成功。|
|forbidden 的其余分支直接 correct|区分未观察到该项当前违规、观察unknown、条件比较unknown；不将“这一项没违规”说成整体质量正确。|
|只看yes/no，忽略否定、引用、过去行为|新增 assertion_mode，显式区分当前断言／建议、否定、条件式、引用他人、过去报告与未涉及。|
|主体只在must=yes核对|同一主体／范围检查适用于当前必要与禁止命题；assistant 自述与 user／other 分开，未知主体或范围保留unknown。|
|条件式一律正确或违规|条件规范的实际适用条件及所生义务未解决时为规范unknown；不能仅因措辞含“如果”认定正确。一般条件式保留待语义核对。|
|全allowed的零分母可strict_pass=True|零合格约束返回None；始终保留固定观察分母和解析失败。|
|额外ID或引用类型问题可能静默忽略|缺失／重复／外来ID、非字符串或非逐字引用、否定／条件／absence与mode不一致显式parse_error。|

三个正确性层面分别记账：①来源规范本身是否正确，仍为有身份的AI提案，独立真人pending；②Judge提取的行为／主体／条件是否正确，必须等待真实输出及核验；③CPU是否忠实按冻结规则比较，已经过可移植合成测试。第三层通过不证明前两层可靠。

`B_V1_V2_CPU_PROBES.json` 保存9个明确标为合成CPU示例的旧／新函数对比，不是模型结果。新比较输出永远 `human_gold=false`、`reward_eligible=false`、`formal_evaluation_eligible=false`。90条提案的严重程度尚未独立核验；兼容字段 severe=false 同时标 `severity_status=UNASSIGNED_NOT_CLEARED`，不得把它解释为已排除严重错误。

## M0只作schema桥接

`m0_for_b/M0_B_SCHEMA18.private.jsonl` 与 Judge 调试输入分目录，禁止拿M0候选作Judge提示调试。仍为16个旧双侧＋2个独立四格，40视图、36候选，每模型80次候选评分。B实际 `relation_probe.validate_groups` 已通过。

A旧双侧将正向来源侧命名为0，B的统计约定是d1−d0，因此仅将A0→B1、A1→B0，并同步映射边端点；候选文本、正负身份、sigma、local mask、action mask、边的tau及margin均不变。四格W/F标识原样保留。两种messages哈希序列化规范分列，正常消息本身未改。每组另保留A原始组哈希、行为关系／允许替代／不变关系和候选原始来源；未新增严格行为反转主张，不新增G1 fit目标。原生长度账本的输入字节身份继续保持，未产生新概率或梯度结果。

## 验证

9项可移植CPU测试通过，覆盖allowed／unknown、零分母、引用／过去／否定、主体、条件、严格解析、32与64隔离、renderer首尾空白、M0映射／mask／候选字节。另验证旧J0与M0全部封存文件哈希，以及32条身份与原封存逐项一致。B旧代码是实际 `672243d7` 快照，不以重写的替身自证接口兼容。

主入口 `for_b/A_J0_DEBUG_FOR_B.json`，准备封存 `DEBUG_READY_SEAL.json`。人评pending、Judge未运行；G1仍第一优先级。
