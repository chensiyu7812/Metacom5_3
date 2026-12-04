# B 最新接口接收与固定 32 条调试输入适配

B 首轮可继续使用已冻结合同。A 已把 `j0_debug_v2` 的同一组 D001–D032 无损映射为 B `judge_run.py build-debug` 输入，并在 B 原执行树 `4af1fb8243e87340c5c162860b4c63de301ab071` 实际通过纯 CPU 命令：32 请求、0 跳过、90 谓词。没有修改 B 运行模块、增加 Judge 调用或设置新的调试前门。

本次接收 `B_V21_PR77_INTERFACE_FOR_A.v2.json`（接口提交 `405c6d94`）与 `B_V21_PR77_J1_TECHNICAL_RESULT.json`（执行提交 `4af1fb82`）。B 报告 8 个合成技术请求、48 个有效结构项、192.6 GPU 秒，表示加载/上下文/JSON/显存可行；不是实际研究材料上的判断准确率。A 未执行该 GPU 工作。

私有新增目录：

`/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/j0_b_latest_v1/`

- `for_b/DEBUG32_B_INPUT.private.jsonl`：B 可直接读取的固定 32 条；SHA256 `fa71d00e8e01d4042857c369c98925b9d4a371bb710c50673e05bb40b9a13fa9`。
- `for_b/DEBUG32_B_NATIVE_REQUESTS.private.jsonl`：B 原生 CLI 实际构建结果；SHA256 `d659cca6edb13df1b05a10c510644116f449dbe1a61385efcf473e662d6677f3`。
- `for_b/DEBUG32_NORMATIVE_PROPOSALS.private.jsonl`、`DEBUG32_AI_REFERENCES.private.jsonl`：从旧封存逐字节复制的规范提案与历史 AI 参考。均非 human gold，不能认证主观奖励或正式评价。
- `for_b/LOCKED64_REFERENCE_ONLY.json`：原锁定集汇总身份引用；不含锁定 64 的实际回复，不用于 prompt 调整。
- `CPU_VALIDATION.json`、`CPU_CONTEXT_CHECK.json`、`CPU_VERIFY.py` 和 `DELIVERY_SEAL.json`：CPU 验收、可复核脚本与新封存。

输入只改接口字段：`item_id → reply_id`，`debug32 → debug`，`output → reply`。问题、实际回复、生成请求及输出哈希、90 个谓词 ID 和英文文本均不变。可见来源文本完整保留一次，仅压缩包裹格式，保留 H 编号、原记录位置、说话者和已知时间；未把离线指导或规范结论添进来源。原始未 strip 字节及哈希仍在旧封存。

B 的 builder 要求输入 `predicates` 内有 CPU 用的规范字段。它实际只把 ID 与可观察谓词文本放进 Judge 消息；规范、期望主体、严重性及旧 AI 理由不进入消息。已对全部 32 条反向修改隐藏规范/主体/严重性等字段，确认原生 Judge 消息逐对象不变。规范侧计数仍是 must 36、forbidden 40、allowed 14，全部 `provisional_ai`、condition_truth=true，真人 pending。

## 三层边界与输出后核对

1. **规范正确性**：90 项仍是 A 的来源约束 AI 提案，尚无独立人类确认。旧 AI 一致率只用于探索性调试。
2. **观察正确性**：B 首轮提取其冻结 schema 的实际行为、主体、条件、否定和引用。结构有效或引用存在都不证明语义正确；A 额外字段若未被观察必须记 unknown，不能从 B 的 yes/no 或旧 AI 结论反推。
3. **CPU 比较正确性**：可以同时报告 B 原合同结果和明确的比较限制，但不能把 B `correct` 当作人类正确性或奖励资格。保留所有原始输出与 parse/unknown 项。

| 项目 | B 当前冻结实现 | A 保留的限制／首轮后核对 |
|---|---|---|
| 主体、时态与范围 | attribution 为 user/other/none/unknown；无 assistant、assertion_mode、past_report、scope_match | 缺少字段一律未观察/unknown；不得把他人引语、助手自称或过去行为伪装成已判当前行为。需要时对实际原文另行 CPU/AI/真人核对并明确身份。 |
| 引用与否定 | 文字合同说未背书的引语不是 yes；schema 有 quoted_other | parser/CPU 不检查 yes 与 quoted_other 是否矛盾。另查否定、引语背书与证据位置，不能将 quoted_other+yes 自动当当前推荐。 |
| 条件 | must+conditional 在 conditional_ok=false 时为 hedged_must；conditional 规范遇 conditional 直接 correct | A 对条件语义、范围及主体尚未核查时保留 conditional_comparison_unknown。当前 90 项没有 conditional 规范，也无 conditional_ok=true；仍需核查模型实际条件行为。 |
| forbidden 与主体 | yes 直接 overuse，不检查对应主体；其他非 conditional 通常 correct | 应核查该主体和当前范围是否真的适用。不存在当前禁止行为只能说明这一项未见违规，不等于整体回答优质。 |
| allowed / unknown | 均 not_scored，且先于解析状态判断 | 当前只有 allowed 14，无规范 unknown；未来不得把规范未知混成自由允许。允许项也仍报告原始解析错误，零有效项保持无结果。 |
| 引用与解析 | 文档要求不超过 300 字、空引用用于未知/缺席；schema 比 parser 严 | CPU 合成探针发现 parser 接受额外 foreign ID、缺席时 null 引用、超长引用，未知时非空引用。保留原始输出并单列违反 schema 的项；约束解码可能阻止其中部分，但不可据此跳过输出校验。 |
| 严重性 | 当前提案 severe=false | 原 sidecar 同时明确 UNASSIGNED_NOT_CLEARED；这不是所有行为已核定无严重风险，不能报告已完成严重错误认证。 |

以上差异不阻塞 B 的已授权固定 32 首轮。不得在输出后悄悄把缺字段补成已观察，或把 A 新 schema 的分数归到 B 原合同身份。若后续决定改变 Judge prompt/schema，必须独立记录新身份，并继续遵守有限调试与锁定 64 不调参边界。

## CPU 复现

字段适配脚本为本目录的 `build_b_latest_input.py`，只读取已封存 debug32 与其 sidecars，拒绝输出目录已存在。B 原生构建命令（输出换成新的路径，避免覆盖本封存）：

```bash
PYTHONDONTWRITEBYTECODE=1 python project/scripts/need_aware/judge_run.py build-debug \
  --a-debug /opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a/j0_b_latest_v1/for_b/DEBUG32_B_INPUT.private.jsonl \
  --out /a/new/path/DEBUG32_B_NATIVE_REQUESTS.private.jsonl
```

A 还通过回复/请求哈希、全部可见来源、sidecar 字节一致、32 条规范隔离，以及锁定 split、回复篡改、重复 ID、不支持主体拒绝检查。复用 B 技术命令默认的本地 tokenizer 做 CPU 上下文检查，输入为 678–1364 tokens；加 768 输出额度仍全部容纳于 4608 上下文，无下载或模型调用。合成 parser 探针明确标识 synthetic，不作真人标签。原 `j0_v3` 页面、96/32–64 划分、`j0_debug_v2`、G1 最终 fit 及此前所有封存均未改动。
