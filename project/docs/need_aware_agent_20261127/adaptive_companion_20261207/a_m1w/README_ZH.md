# M1w：B 实际提示核验、来源身份补充与盲评接口

本阶段实际交付 561 个来源身份绑定、B 盲评包接收器、释放验证、提示审计代码及回归测试。直接核验 B 已物化的 946 条请求，没有生成新回复。现有训练、runtime、曝光表、六臂包及历史结果均保留原封；这不是新的研究资格门槛。

实施依据仍为 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`。A 修改仅在数据/评价命名空间；未修改 B 实现或执行树。B PR110 核对 head 为 `31b25b359a8d4f0c94dd1dd61918ad8c3b9e73bd`，首批 stage 的 producer 为 `3b5e65909806d34565313e47bb3e3ec83b3f1a4e`；二者 NAC B 实现及脚本内容一致。B 接收 M1u 的 19 个包哈希与本地一致；M1v/M1w 尚待 B 接收。

## 实际问题与可用修正材料

A 旧历史 JSON 只有 messages/owner/source_family，没有 dataset。B `evidence.resolve()` 将其默认标为 `nac-continuation`，`build_store()` 再用 `assume_same_agent=True` 分类。因此，不能仅凭“来源有 assistant role”认定为当前 AI 的历史。共享 `semcap/identity.py` 已明确 ESConv 是先前人类支持者；role 不是主体身份。

新增私有包 `for_b_source_identity_m1w` 不改旧 runtime/history 字节。每行以 **runtime 包 manifest SHA + task_id + runtime SHA + history SHA** 绑定来源 dataset、revision、原始内容 SHA、输入 origin、source situation 与 basis。561 行覆盖 runtime M1t 的503条、fit Skill M1h/M1l 的18条、dev Skill M1o 的40条，全部来源 ESConv；输入仍区分303 native_human与258 controlled_variant。该文件是 `B_host_only`，不得把来源 ID、家族标签等整行送进模型。

B 需在 host 绑定此清单，沿用已有 `A_imported_human_supporter` 契约，同时修正系统提示、可见历史及 memory 说话者归属。当前 `render.final_messages()` 原样展开 recent 的 assistant role，不能只改 memory 标签。可以复用已有 `identity.render_current_dialogue()` 的归属化转录；先前人类支持者不应作为当前 AI 的原生 assistant 输出。身份归属应跨臂一致。保留旧 stage，修正后新建 stage 并重算 messages/native IDs/physical identity 与预算；A 旧数据包无需重建。模型运行仍走原授权。

| 已物化请求检查 | 实际结果 |
|---|---:|
| 请求 / 任务 | 946 / 357 |
| native token IDs 完整复现 | 946 / 946 |
| 与来源不符的 same-agent 系统声明 | 946 |
| imported supporter 仍用 native assistant role | 940 |
| memory 中出现“当前 AI 的先前发言”标签 | 522 |
| Skill 六臂家族 | 58（18 fit、40 dev） |
| B/D/E/F 去掉各自方法文本后逐字相等 | 58 / 58 |
| 六臂共用 prefix / decode / generator | 各58 / 58 |
| E/D 方法 token 比例在±10%内 | 58 / 58，范围0.9700–1.0928 |
| C 去掉方法后与 A 提示相等 | 0 / 58 |

B `TextLibrary` 对文件首尾空白使用 `.strip()`；上述逐字检查按这一明确规则比较，未改正文。方法 token 长度相符不等于已经观察到支持效果。

D−B、D−E、D−F 的非方法提示一致性已核验。C−A、B−A 及交互式 `D−C−B+A` 在当前实现中还包含 L0/L1 状态与固定指导差异，不能解释成纯 K/M 因子效应。可用公共提示骨架的六臂专用渲染来隔离资源因子，并保留原 L0/L1 路径实验；若维持当前实现，需保留这一解释限制。该项不改变主比较或研究方向。

## 可直接使用的盲评交接

新增 `a/import_b_packet.py` 接收 B 的 `blind_packet.for_A.jsonl`、FINAL_EXPORTED `STAGE.json` 和原 A 请求包。它检查 packet SHA、固定任务/槽位分母、匿名字段白名单及 result_kind，计算 A 规定的 canonical response SHA，并保留原状态与原承诺。真实输入默认要求 model；工程 mock 必须显式指定。

| B status | A status |
|---|---|
| completed | completed |
| length | length_stopped |
| not_run | NOT_RUN |
| failed / missing / capacity_exceeded / not_evaluable | failed（原状态留在审计包） |

所有失败和缺失槽位保留；接收器不会将失败转换为质量标签。输入行不得混入 arm、generator、logical_id 等揭盲字段。

```bash
PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/import_b_packet.py \
  --packet <B-final>/blind_packet.for_A.jsonl --stage <B-final>/STAGE.json \
  --requests <对应原A请求包> --out <新的A交换包>
```

随后将交换包的 `anonymous.private.jsonl` 交给既有 `blind_review.py --mode prepare`，按原规范评价、冻结。接收阶段不读取 candidate_run、traces 或 B_HELD。B 原承诺是 canonical `{map, salt}` 的 SHA256，与旧 A 的裸映射文件 SHA 方案不同；新接口保留该原承诺，未伪造“之前已经承诺过转换映射”。

B 收到 A `BLIND_RATINGS_LOCKED` receipt 后，再释放原 map、`SALT.private.json` 和包含以下字段的 receipt：

```json
{
  "status": "B_MAPPING_RELEASED",
  "commitment_scheme": "nac-b-map-salt-v1",
  "ratings_sha256": "A冻结receipt中的ratings_sha256",
  "mapping_sha256": "原B映射文件SHA256",
  "blind_packet_sha256": "原FINAL_EXPORTED中的packet SHA256",
  "prior_mapping_commitment_sha256": "原FINAL_EXPORTED中的blind_commitment"
}
```

原 `analyze.py` 新增 `--b-exchange <A交换包> --b-salt <释放后的SALT文件>`，与原 `--ratings/--map/--release` 配合。释放记录先与冻结评分及此前捕获的承诺绑定，之后才打开 B map/salt；验证 salted commitment、完整 logical ID 集合、task/arm 对应关系，供既有家族统计使用。旧裸 SHA 接口继续保留。这是证据绑定，不是独立数字签名。

另外，当前 B `candidate_row()` 在 completed mock 导出中仍把 `native_input_ids_hash`、`attempt_id` 填成 null。B 真实导出需从 staged request/runner ledger 补齐，保留复用及实际调用来源；不要由 A 猜测。此处未声称真实输出已经丢失，因为尚未读取任何真实 NAC 输出。

## 验收与签封

A 全套203项CPU测试、22个CLI帮助检查通过；B固定代码28项CPU测试通过。A全套在 `ee37617d`，其后仅修正审计器匹配B首尾空白规则，两个相关回归测试再次通过，当前实现 `4ef8b03b`。另直接调用 B 的真实 `candidate_row/blind_packet` 代码，7种状态的合成工程行完成“导出→接收→盲评准备→冻结→salted释放”全过程。无真实模型输出、真实人工评分或真实B盲映射读取。该工程结果不能用作研究效果。

[A_INTERFACE_READY.json](A_INTERFACE_READY.json) 记录全部签封哈希与验收。私有根目录沿用 `20261207/nac_a_v1`；原文、逐请求审计、脚本、XML及工程映射均不提交GitHub，另有排除清单与SHA。主要交接：

| 包 | manifest SHA256 |
|---|---|
| for_b_source_identity_m1w | `3267bf1b291c00c34f02b00d40ed95ea9ddb12b99436b83ae8847223880e0fa6` |
| for_b_cost_inputs_m1w | `41fd916d8b995c1b9abbaa003d0cdf8da3fc17ed19290ce7e5cee559b0729190` |
| interop_m1w（A工程验收） | `dd0bbfed1e155f65250bf11d43fb348a2ca0f8ef1e16d7628c188def2deac3ab` |
| audit_m1w（A审计） | `41606987f398aca469849509a4c3d7c67f92997aa43bbbfa74f1c6ded4f51da6` |

成本账本1186槽位的population/logical/physical文件与M1v精确相同，仅追加6.141秒已测 native提示审计CPU时间。该时间不覆盖全部准备工作；模型、GPU、训练、付费调用均0，正式测试未打开。M1v PM远端CI已成功。

当前训练仍 `for_b_train_m1v`：769＝519辅助＋250自然（226人类来源、24发布模型来源），203自然回复家族。当前runtime503，完整组58fit＋6dev；本阶段没有新增自然目标、组或请求。旧60家族核查及MSC62恢复缺口的既定处理不变。继续扩充自然支持回复与条件变化/保持组、交付Generator监督；实际输出的盲评与统计待B按既有授权产生结果。M1和完整NAC v1尚未完成。
