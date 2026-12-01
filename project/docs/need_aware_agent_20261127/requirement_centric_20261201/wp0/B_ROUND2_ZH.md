# RC-WP0 第二轮（B）：三状态技能、隔离修复与唯一运行包

**依据**：研究者 2026-12-01 补充指令；A 的版本化补充 `wp0/amendment_v2/AMENDMENT_V2_ZH.md`（研究定义以该文件为准）。主方案 PR #49 `3d5652e3` 不变。
**状态**：B 侧工程与运行包已完成，并用合成材料走通全流程；联合运行申请**未提交**，等待 A 冻结材料和研究者对具体技能的用途确认（见 `RUN_REQUEST_DRAFT_ZH.md`）。本文不授权 GPU、训练、付费 API 或正式集开封。

## 1. 本轮代码（B 分支 `work/naa-rc-wp0-b-20261201`）

| 提交 | 内容 |
|---|---|
| `393dadcf` | 技能发布 v2，三种状态；RC-A7/A8/A9/D1；D2 不适用的位置事先省略 D2n/D2h/D3；运行包 `rc_wp1_b.py`；RC-A5 只挂导出树的沙箱 |
| `320b37c6`、`31dc6f93`、`0bba33cf` | 合成演练中发现的 3 个运行包小问题（行字段、canary 目标、plumbing 替身模拟进程退出），失败与旧证明均保留在 `*.superseded_*` |
| `b568cd22` | `confirm-use`：只能依据逐字记录的研究者指令，把 draft 升为探索性候选 |
| `59ae5cd9` | 并入 A 的 WP0 文档 `399b5a72`（A 只改动 `wp0/` 下的文档） |

测试：RC 测试 59 个，NAA 全量 365 个，均通过（只是 CPU 结构测试，不代表语义）。

## 2. 三种技能状态在代码中的含义（发布协议 `naa-rc-skill-release-v2`）

| 状态 | 进入运行的条件（宿主强制） | 可交付给 G 的实验 |
|---|---|---|
| `draft` | — | 不交付；只能 `preview` 给研究者看 |
| `exploratory_candidate` | 原文片段全部可定位（字节 SHA 与抽取文本 SHA 分开）；研究、推理、改编权限明确；进入/排除/停止条件非空；风险类别为低风险文本支持；至少一条来源忠实性复核为 accept（可以是 AI，按 `kind=ai` 如实记录）；**研究者对该版本、该实验名称的用途确认**（`kind=human`） | 只有声明接受这一状态的实验，例如 RC-WP1 探索性诊断 |
| `reviewed_research_skill` | 上述全部条件，再加两名不同的人工审核者（来源审核 + 独立复核） | 正式确认阶段（另行批准） |

此外：
- AI 记录不能担任任何人工角色，代码会直接拒绝。
- 用途确认绑定实验名称；换一个实验，就需要重新确认。
- 每条输出都记录交付技能的状态。
- 临床或专业干预内容无法以运行发布的形式表达，因为风险类别只接受低风险文本支持。
- v1 发布只用于审计，在运行时一律不合法。

研究者的用途确认如何落地：确认随联合申请一次完成。B 把研究者的原话逐字记录下来，再用 `rc_prepare.py confirm-use` 生成新的发布（新摘要），并写入 manifest。没有逐字记录就不会产生任何确认，代码不会推断或补造。

## 3. A 评审问题的状态

| ID | 状态 | 证据 |
|---|---|---|
| RC-A5 沙箱可读 git 对象 | **已修复** | 宿主端 `attest`：核对 HEAD 与工作区干净，然后 `git archive` 导出执行树，逐文件核对 blob id。沙箱只挂载导出树、manifest、模型、解释器和运行目录，不挂仓库、不挂 git 目录。在真实命名空间里的 canary 结果：git 对象、仓库 checkout（包括其中的 `project/data`）、A 私有目录、A 冻结材料与来源文件全部不可读；导出树哈希与证明文件一致；代码确实从导出树导入 |
| RC-A7 | 已修复 | `release-audit --documents-manifest` 直接读取 A 的文档清单格式（原文件字节 + 抽取文本） |
| RC-A8 | 已修复 | `compile-wp1` 和 `rc_wp1_b.py manifest` 必须带冻结摘要、文档清单、实验名称和接受的状态，无法绕过 |
| RC-A9 | 已修复 | 非法字段类型返回 `(None, reason)`，不再抛异常 |
| RC-D1 | 已修复 | 规范化 v2 只去掉标点两侧的空白。A 草案的 18 个片段全部可定位（逐字 17、规范化 1）；**历史 7 条记录的 23 个片段也全部可定位**，此前的 5 个"找不到"都是 HTML 标签边界造成的，原文措辞没有改动 |

## 4. 运行包 `scripts/need_aware/rc_wp1_b.py`

1. **流程**：`attest` → `manifest` → `sandbox-check` → `approval` → `job`（run → export → verify → seal，seal 无论成败都会写）。
2. **模型顺序**：先 G0（Qwen3.5-9B），再 G0e（Gemma-4-12B）。两者沿用同一个 runner、HF 后端和 worker，都是本机已绑定的权重，不下载新模型，不更换后端。
3. **解码**：每个模型只声明自己的两个解码变体（Act 384 / Know 128 tokens）；Know 与 Act 不共用输出上限。
4. **停止规则**：
   - 达到全局 GPU 上限或物理调用上限时，全局停止。
   - 某个模型达到自己的份额、加载超过 2 次、连续 2 次技术失败、或前 16 次调用的技术 smoke 检查未通过时，只停该模型，下一个模型照常运行。
   - 每个请求最多尝试 2 次。是否重试或停止从不取决于回复内容；不续跑，不重开。
5. **合成演练**（`/opt/tokkio-data0/naa/20261129/agent_b/rc_wp1/plumbing_synth_v1`，材料全部标记 SYNTHETIC，不是任何研究材料）：
   - 3 个位置，每模型 23 次调用，共 46 次。
   - 后期注入一次技术故障：触发重新加载和一次重试，46/46 完成，技术校验通过。
   - 在 G0e 的 smoke 窗口内注入故障：G0e ModelStop，Qwen 不受影响，技术校验通过。
   - 两次运行的 seal 都正确写出。

## 5. 给 A 的内容反馈（看的是 preview，即 G 实际会看到的文本）

预览文件位于 `/opt/tokkio-data0/naa/20261201/agent_b_rc/preview/`（PREVIEW_INDEX.json 带 Qwen 原生 token 数）。两份草稿的 S2 视图分别是 649 和 663 tokens，S1 视图是 815 和 690 tokens。
- 步骤正文中带有 `Source-derived action:`、`Research application rule:`、`Research guardrail:`、`EPE cycle` 等研究内部标签，会原样出现在 G 的输入里。来源类别已由 `kind` 字段记录，建议从正文中去掉这些标签，只保留动作本身。
- TIP35 草稿第 13 步（"A decisive feasibility fact is missing; …"）是条件陈述，不是动作，建议并入停止条件或缺失输入的处理。
- 两份草稿目前都没有 `quotation` 类步骤（只有 adaptation 和 guardrail），而且 guardrail 占步骤的大多数，S2 视图约 650 tokens。这本身不是错误，但在 S1/S2 同源对比中会更多体现"护栏加压缩"的差异，A 在审核包中说明即可。

## 6. 系统盘
只读调查报告：`/opt/tokkio-data0/naa/20261201/agent_b_rc/disk/DISK_SURVEY_ZH.md`。与 A 的 `amendment_v2/DISK_READONLY_AUDIT_ZH.md` 结论一致：可重建缓存约 26 GB，主要是 HF xet 19 GB 和 pip 7 GB；conda 只计压缩包。B 另外列出了其他用户目录的占用（约 463 GB，系统盘最大的占用来源），以及可迁移到 `/opt` 的历史 worktree 和模型（约 50 GB）。没有删除或移动任何东西。
