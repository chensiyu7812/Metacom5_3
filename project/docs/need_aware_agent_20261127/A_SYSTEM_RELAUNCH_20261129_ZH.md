# A：decode 修正包事前回执与隔离接线（2026-11-29）

研究者本轮明确批准：B 在新 A/B 回执一致后可直接启动修正包，不需要再次申请批准。只使用剩余 9,859 GPU 秒、544 次物理尝试、1 次加载、40 次重试。A 不使用 GPU。U2/U3 继续收口。

## 核查结果

已读取 PR #37 最新提交 `2123366e`、修复 `535d00e08931ef92759bd537c1bf8440a09739d4` 和私有 `B_SYSTEM_FIX_FOR_A.json`，安全合并到 A 分支；不修改 B 执行树。运行路径只改 `naa_system.py`、`runtime/backend.py`、`runtime/hf_worker.py`：

- 放行加载时由 manifest 声明的 control decode，且仅允许较小的 max_new_tokens；其他 decode 字段必须与绑定相同。reply=384/control=8 原值未变。
- CPU plumbing 使用相同准入规则，拒绝后模拟真实 worker 退出。
- manifest 可绑定剩余加载次数，成本估计随剩余预算计算。

对新旧 manifest 所有顶层字段逐一核对，仅 UTC、执行 HEAD、caps 及其派生 scope SHA 改变。完整 positions.jsonl 文件字节一致，504 个位置、请求 hash/候选、模型绑定与13文件清单、decode、bundle、checkpoint、tokenizer、运行环境、版本、任务顺序和比较条件均不变。实际执行解释器的环境身份复算一致；不加载模型、不查询 GPU。运行时原材料、84题/4个三轮测试/30组盲审及全部评价材料文件 hash 均一致。

| 身份 | 固定值 |
|---|---|
| 执行 HEAD | `535d00e08931ef92759bd537c1bf8440a09739d4` |
| 新 manifest canonical SHA | `b25120928c7323792849250e84cde5717d706107330e521a547c3e9102f777e2` |
| positions 文件 SHA | `74d782e5a06982fb65f95ce569acfb2da0f3d585fc2059441f8f01df5026d8b0` |
| bundle SHA | `3e6ac3921318072364ff843b97734502c2d77338d066e192825d41ea8b9d712d` |
| runtime SHA | `c3e1919e150dd3402e109410e06bcd68c174ab98578e19cb415c718802badc7b` |
| policy SHA | `be3baf2ae64c1a98fc545ce831d8f937aeffa4e424fd3662e21b39fc1ec61d9b` |
| 冻结评分器 HEAD | `b8837be693f62aa33287b1e8e45bb68d7b77b237` |
| B 回执 SHA | `7da22994ff5fdd1814307bec18d02d9937971a703d75c740b6d20b381ffaa37a` |
| A 新回执 SHA | `8ecbf1665c689b15410867086e250396425adab4d7212e9a405ac8f70810247c` |

A 回执：`/opt/tokkio-data0/naa/20261129/a_system/joint2/A_PRERUN_RECEIPT.joint2.json`。同目录 `A_RELAUNCH_CHECK.json` 保存逐字段差异和核对证据。它是 A 的 CPU 一致性回执，研究者授权来自本轮指令，A 不代签 B 或研究者。

## 首次失败保留及新事件隔离

原等待进程 PID 325180 已退出，无需发停止信号。其最后状态是 `sealed_scored_semantic_review_pending`：原自动程序在 08:48:48 UTC 完成，早于 B 08:50:02 UTC 的 STOPPED 说明。原报告、评分、日志、封存和3条实际回复均保留；没有继续审阅这3条回复。

新增 `joint2/FIRST_LAUNCH_TECHNICAL_ONLY.json` 绑定原封存、账本、各输出和旧自动报告文件 hash，明确它们仅作技术停止证据，排除于主要科学比较。没有删除或回写旧报告。

首次账本复算：**6次尝试、3次失败、3条完成回复、140.6139477728866 GPU秒、1次加载**。修正包的主要统计只读取修正包；新 `CAMPAIGN_COST.json` 和 `CAMPAIGN_COST_ZH.md` 分列首次失败、修正包实际消耗及总计，累计约束仍为550次/10,000秒/2次加载。

新等待程序目录：`a_system/model_evaluation_joint2/`。必须使用新的完成事件：

- B → A：`handoff/B_SYSTEM_JOINT2_SEALED_FOR_A.json`
- A → B：`handoff/A_SYSTEM_JOINT2_EVALUATION_DONE.json`

B 事件保留 `manifest`、`bundle`、`export`、`gpu_rc`、`export_rc` 字段，建议显式附 `approval`、`run_root` 和 `manifest_sha256`。不覆盖旧 `B_SYSTEM_SEALED_FOR_A.json`。新程序在读取实际回复前核对事件路径、完整 manifest SHA 及原封存身份；把旧 STOPPED 事件复制到新路径也会拒绝。

自动接收层不再把550/10,000/2硬编码为本次额度。它同时核对新 A 回执 SHA、manifest、配置中的完整 caps 和实际批准文件；旧额度及46次重试均被拒绝。首次失败只进入独立成本表，不与新回复合并。评分仍调用原 b8837be6 冻结代码，评价政策和统计规则不变。unknown 保留，不从机械 trace 推断实际帮助。

## 有限验证及复算

在修正后的冻结执行树运行6项 decode 回归测试，通过；A 自动化13项测试通过，包含旧额度拒绝、旧事件/旧导出拒绝、输入/decode漂移拒绝，以及两次成本单列。它们是 CPU 合成工程测试，不是模型能力结果。没有重跑历史资格验证。

初次运行 A 核查脚本时误用 A 的 CPU Python 检查 B 环境，因环境身份不同而正确报错；已改为调用 manifest 指定的执行解释器，仅检查依赖元数据。修正后完整核查通过，没有修改环境或 frozen manifest。

```bash
PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' PYTHONPATH=project/src \
 /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -B -m pytest -q \
 project/tests/test_need_aware_system_automation.py -p no:cacheprovider

PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' PYTHONPATH=project/src \
 /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -B project/scripts/need_aware/verify_system_relaunch.py \
 --old-A-receipt /opt/tokkio-data0/naa/20261129/a_system/joint/A_PRERUN_RECEIPT.json \
 --B-handoff /opt/tokkio-data0/naa/20261129/handoff/B_SYSTEM_FIX_FOR_A.json \
 --scorer-root /opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-score-system-frozen \
 --old-automation-root /opt/tokkio-data0/naa/20261129/a_system/model_evaluation \
 --out /path/to/a/new/private/recheck-directory
```

实际等待参数、配置 SHA、进程 PID、提交身份写入新目录 CONFIG.json 和 LAUNCH.json。确认独立程序启动后 A 结束交互，不等待 GPU、不主动轮询。
