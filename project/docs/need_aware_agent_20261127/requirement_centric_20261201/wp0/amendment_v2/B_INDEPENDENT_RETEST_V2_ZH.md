# A 对 B 第二轮实现的独立复验

实际复验与远程 PR #50 均为 `b61efd13dcc094f16a23dc2994fe6b3b6f3044c6`；A 不修改 B 实现。下述是 CPU 结构、接口和命名空间证据，不是模型或临床结果。

| 问题 | A 实际检查与结论 |
|---|---|
| RC-A5 Git／评价隔离 | 新 RC runner 只挂已核对的代码导出树，不挂 checkout 或 Git 对象。实际 bwrap 合成测试证明允许的代码和 manifest 可读、Git/外部金标 canary 不可读；额外合成 `/proc/<host>/root` 路径返回 PermissionError。未读取真实私有内容。最终真实运行包仍需同身份 canary。历史 `naa_system` 路径不被改写。 |
| RC-A7 来源接口 | 实际 v2 的 raw bytes／extracted text 文档清单经 `release-audit --documents-manifest` 成功；4 文档、10 源块均 verbatim。 |
| RC-A8 已确认技能编译 | 使用 B 明确标 SYNTHETIC 的测试材料与审核记录，实际 CLI 携摘要、来源、实验名和状态后编译成功。真实 Draft 尚不能编译，另见 RC-A10；合成记录不代表任何真实人审。 |
| RC-A9 非法关系字段 | `cid` 为列表时返回 `(None, relation_field_types)`，不再未捕获异常。 |
| RC-D1 来源定位 | 新抽取保持原字节、词与非空白字符顺序，v2 十块全部定位。v1 缺失/规范化结果按旧身份保存，不覆盖为新结果。 |
| 探索性状态与条件 N/A | B 已实现三状态；当前三份实际方法保持 Draft、零用途确认。新 PositionMaterial 接受预先空 D2、非答案 D3，实际解析 48 位置与排程 588 一致。 |

一次改变代码后的 RC 套件：**59 passed，0 failed，0 skipped**。没有重复全量 NAA 套件，也没有加载模型。原始 XML、CLI 命令／stdout／stderr 和 canary 均在 A 私有 `amendment_v2/engineering/`，由 [A 回执](A_RECEIPT_V2.json)绑定。

## RC-A10：完整审批材料的编译顺序

实际已定位、已绑定的三份 Draft 方法进入 `compile-wp1` 时，在首个 joint 位置被拒绝：`ValueError: unqualified, unauthorized or revoked skill/source`。这是当前已确认技能准入路径的预期保护，但它使最终联合申请所需的完整原生请求和预算依赖事先用途确认。单个技能的 `preview` 尚不能补齐整个实验申请。

验收要求已交 B：提供不可执行的 CPU 申请预览路径，复用唯一 renderer/compiler、继续核查真实来源与权利、不伪造 human review；固定方法正文及完整请求。真实确认后，执行材料须与预览请求逐字相同，另绑定真实确认记录和运行批准；发生实质内容变化则重新呈现。A 不写第二套编译器。

最终申请还应如实说明预算：当前 B 代码 `per_model_gpu_seconds` 取两模型估计上限中的较大值，不能在文案中写成各自较小的独立份额。精确调用和预算应以 v2 实际请求重算。G0e 解码速度仍为假设，不能伪称开放回复实测。

PR #50 的旧正文仍保留第一轮“双人硬门槛／44 项测试／5 段缺失”等描述；已交 B 按第二轮最终状态更新描述，历史证据文件仍保留。A 未修改 B PR 或发出运行批准。
