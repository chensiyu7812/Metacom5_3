# NAC v1 M1m：固定当前请求的历史条件组

本阶段新增 **7 个 fit 家族、21 个受控版本**。每组的 A、B、等义 A 使用相同的当前消息与最近上下文，只改变更早的一条用户历史证据。14 条变化／保持比较固定当前请求；原生→A 因同时明确了历史条件和当前帮助请求，保留 masked，不强推原生方向。全部受控版本明确标记，不能称为真人纵向反馈。

主 runtime 从 359 增至 **380 条**，旧行完全保留；完整变化／保持组累计 **26 fit＋6 dev**。另交付 **31 个任务、10 个 fit 家族、62 条 NOT_RUN L0／L1M 请求**，与 M1e、M1k 请求的 task、logical ID 及家族无重叠。源家族分配不变，版本数不计为独立样本数。

## 实际输入与实现

12 个尚未审查目标的原生 fit 输入按既定前缀长度规则选取、完整读取并签封规范：10 verified、2 partial。7 个可构造明确条件比较的家族覆盖联系渠道、工作地点可行性、纪念偏好、联系边界、经济约束、朋友帮助范围、既往请求结果。变化的方向由明确条件及允许帮助集合决定；保持版本只等义改写新增的历史条件，不要求最终答复字面相同。

每个受控版本保留原生当前话语作为前缀，再追加该组共用的具体帮助问题；并非声称当前话语完全原生。三条最近历史消息不变，早期用户原话保留并追加标记为受控的条件。未改变 owner、家族、cutoff、source ID 或分配，未把助手建议当作用户行动，未加入未来回复。

A 的 `review_norms` 现在接收显式历史编辑，核验坐标、原文 hash、用户角色及当前上下文边界；使用既有 `naa-legal-history-v2` 和 B `HistoryResolver`，没有修改 B 算法或共享 runtime schema。旧编辑的 task ID 规则不变；新任务身份绑定编辑内容，历史文件按内容寻址。未确认条件或改变当前请求的起始比较保持 masked。

**相同 source ID 可以对应不同受控版本的文本。** 缓存／证据身份必须绑定 task/runtime、history 及 text SHA，不能仅按 source ID 复用。现有 B `HistoryResolver` 在同一个缓存实例中解析不同版本的测试已通过；模型侧 state／plan／renderer 的实际绑定仍由 B 验收。完整映射仅在 A-only 历史编辑 sidecar 中。

## 自然回复监督

历史组与 CPU 验收签封后，才读取这 12 个原生切点的回复。2 qualified、5 fail、5 unknown；明确失败包括输入未支持的助手自传、用户平台活动或确定的未来效用判断，原文均保留。未改写回复，未把原生失败回复作实际模型负例，也未将其用于受控版本的目标。

当前训练交付为 **`for_b_train_m1m`：615 条＝519 辅助＋96 自然回复，128 来源家族**。自然回复中 79 条为 ESConv 人类来源、17 条为 WildFeedback 已发布模型来源；全部是 AI 原文审查，独立人工审查为 0。累计原生候选审查 326 条：96 qualified、128 fail、102 unknown。旧 613 条训练行及 reader 行逐字节保留。

## 验收与交接

- **99 项 CPU 测试、15 个 CLI help 检查通过**，包括旧行为、新旧历史混合、缓存身份、源 hash、未来/重复坐标、助手/最近上下文编辑拒绝、固定当前请求和继承封存。
- 实际 33 个任务的 B resolver／owner／cutoff／scope／文本 hash 通过；14 条受控比较的当前消息相同，其余历史逐字节不变。
- 家族分配、原生候选池、旧运行行与所有历史封存不变；本批与 12,655 保护 owner 重叠 0，A-only 规范和编辑映射未导出。
- B 原生 reader **615/615** 编码成功，超长拒绝 0，序列 token p50／p95／max 为 **541／1090／1231**，原生推理 prompt IDs 一致。reader 的 78 step 预测仅是旧默认参数下的诊断，不是训练审批。

共享 run ID：`20261207/nac_a_v1`。训练必须使用独立的 `for_b_train_m1m`；runtime 导出中的 519 条辅助 snapshot 不能代替它。机器验收见 [A_DATA_READY.json](A_DATA_READY.json)。

| 私有产物 | manifest SHA256 |
|---|---|
| `data_m1m_history_groups` | `962ad4813ea41b514cf262d62e74953a0b0117bf2a98a31e53f9b88da93346c8` |
| `for_b_runtime_m1m` | `e3f8ab3be1c2b801664faae751dbafda48fe0c2a8b0dacb4e92f00d2ff134e92` |
| `fit_memory_requests_m1m` | `d5087deeb588bd76a9f42d0a94cd4710e28bc39c4121b73ed6cd8f09952280bf` |
| `for_b_fit_memory_requests_m1m` | `49cdfa4cc84ef5ff9ecc7dc9eee846b2372f267f4b2b01d0bc220dddad066155` |
| `train_m1m` | `a1d54deb10199dcdbae86dda63b0689b85615eaa6dad04c039ef242063a6c77a` |
| `for_b_train_m1m` | `f5892bded1d13ee016d3bce172c1320be3bdca3951d2efe9dba55660d13e5171` |
| `audit_m1m` | `89b1e2b5cce243a653fb745938c294a12afce57333df2211b5fa987556626cd6` |

producer commit：`6995e1782faa5716545c405063a14cb31aeae79f`，生产代码干净。外部私有位置／用途／归属封印清单 SHA256：`6657b9faa5f2888bca0bcb488aaba1edb2744266bb9172fe7787b84766ab7a87`。完整输入、目标、原始坐标及逐条理由保持私有。

[M1l](../a_m1l/README_ZH.md) 的 fit Skill 六臂累计 18 家族／108 请求、[M1g](../a_m1g/README_ZH.md) 的 dev 13 家族／78 请求保持。旧 M1e 60 条和 M1k 104 条 memory 请求均保留。当前上下文相同的 L0 请求可能可复用，但必须由 B 核对实际 renderer／native IDs／模型／解码；62 是逻辑输出数，不能直接当独立物理调用预算。

没有新增模型、GPU、训练、付费或正式测试，所有请求 NOT_RUN，B 签收 PENDING。源回复审查与条件签封不是实际模型变化／保持正确率；pair 和 group-loss 标签仍为 0。继续自然回复、更多 fit/dev 组、40 dev Skill 家族、归因与统计实现，完整 NAC v1 尚未完成。
