# G1 当前接收状态与 PR77 有限接口修正

研究者已采用 PR77 固定提交 `356b12087fc2968c912f7ffdce2b162d1780622d`，并认可 PR75 交付封存 `e7af902a`。四个原方案文件逐字保留；本目录 `ADOPTION.json` 只记录本次采用与执行范围，不重新设计总体方案。

本次核查尚无 B 指定的 `handoff/B_V21_L1024_SEALED/{l1,l2}` 实际恢复封存。最后可用 B 交接仍标 CPU prepared、尚无新 GPU run。固定请求不是实际结果：70 项旧新比较、恢复 AI 审核、最终 fit 和 G1 训练均未因此完成。未读取 D1-384/D1-1024 实际回复。J0/M0 材料及真实人核 pending 均不阻塞 G1。

已核验原交付封存完整 SHA 为 `e7af902afdce1168660401ad69ad3ed8c2e87c2d8a52271dcc07dddbebc8d779`，其中六个组件封存哈希未变。B `675ca0e3` 的 CPU 验证器重验通过：129 个审核身份、8 个修订重放、135 辅助、7 支持保护、84 个合格版本。84 版本仍覆盖64视图、16,581目标tokens，仍是未去重候选池，不能当最终 fit 数量。

仅修正两个 A 侧准入接口，不改训练核心：

1. 新恢复审核采用 `naa-v21-ai-natural-review-v2`，由实际审读者分别填写 source / behavior / facts / completeness 的 status 与 basis。行为、事实、完整性不再从总理由自动复制；每项结果和依据绑定原始 note。历史129条 v1 记录按原字节核验，不追改旧评分。
2. 最终选择按来源支持、必要行为、事实、完整性、实际帮助逐项比较同视图合格版本。同等质量时优先正常输入下完整原始生成（通过实际 messages 字节判断）；质量更好的既有修订可以被选中。没有 H2、27B 或短答案的自动优先级。全部合格视图保留，每视图至多一个自然目标；显式拒绝为旧预算代理漏选合格视图。

最终编译仍要求 B 的70项完整封存记账，不要求70项都成功。失败、未执行和再次截断分别保留；没有实际输出不可能被记为成功或自然目标。定向CPU测试已实际覆盖“1项再次截断、1项失败、68项未执行”的完整记账及禁止把失败标成功。该测试是合成工程fixture，不是本实验结果。

31项定向CPU测试通过；实际候选与 B 验证器的兼容检查见 `G1_CPU_VALIDATION.json`。最终 fit 上限92自然视图、234行、30步；实际步数由冻结原训练配置与原生编码计算，不截断目标、不减少epochs迁就旧预算。未写最终 fit，不产生训练批准。

私有接收记录：`/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/g1_readiness_v1/`；独立CPU重验：同层 `g1_cpu_check_v1/`。B 真封存到达后，沿原 `mixed_final_fit.py --admission ai` 接口完成逐项比较、独立恢复审核、质量选择与最终编译，直接交 B；不再等逐条人工签字。

新恢复 note 仍含 `decision` / `reason`，另外必须提供 `checks`，四项均为 `{status, basis}`。最终选择每项含 `review_id` / `reason_zh`，以及所有同视图合格替代的 `comparisons`：`other_review_id`、`selected_quality=better|equal`、`basis={source_support,necessary_behavior,facts,completeness,actual_help}`。这些是实际AI审读依据，不能按模型、长度或字符串相似度自动填写。
