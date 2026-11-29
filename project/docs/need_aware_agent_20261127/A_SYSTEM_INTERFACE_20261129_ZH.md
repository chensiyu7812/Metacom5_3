# A：完整 Agent 数据与评价接口（CPU，2026-11-29）

依据 b4b2fd15；共同代码包含 a0242b85。本次新建 work/naa-system-a-20261129，不回写旧结果。仅 CPU 实施，未获得新 GPU/训练授权。

`data/runtime_isolation.py` 导出 `naa-legal-history-v2`；RuntimeTask 字段不变，但 history_ref/hash 和任务摘要更新。history 的 messages 仅含 user/assistant、原 message_index、原文及原文 SHA。原 cutoff、source_family、owner 保留，不压缩编号；每个文件严格对应自身 cutoff。`data/history.py` 支持新格式并保留历史格式的可复现读取。旧隐藏 system 原文不进入新 runtime；来源映射放在 evaluation。B 执行路径仅接受新格式，实际 OS 访问隔离由 B 实现。

本机新材料 `/opt/tokkio-data0/naa/20261129/a_system/`：`isolation/{development,training,wp3,w40}` 和 `system_release`。原 300 开发任务、4,000 训练候选、140 WP3、272 W4-0 题均保持请求、选项、owner、cutoff 和合法原文坐标；新身份不得冒充旧请求身份。

`prepare_system_v2.py` 复用原 60 PM 开放任务及 24 J06，J06 原 memory_only/RS_only/both/neither 各 6。PM 的 60 个 owner，J06 的 6 个 owner；J06 是已暴露构造开发任务。PM 四臂 240 终局，J06 六臂 144，另 4 个明标构造的三轮写回 episode 两臂 24；总 408 终局、最多 96 控制位置。多轮使用 recent_turns=2（B当前四个脚本；第1轮信息在第3轮离开近期窗）、各臂独立历史、每轮重载；不把 followup_ready 当作读取成功。

`evaluation/system_v2.py` 和 `score_system_v2.py` 将机械检查与语义分开；未审阅值 unknown，不转成成功。事实、任务完成、约束、记忆误用、必要澄清、技能执行和帮助质量分别留证据。原有 J06 逐项事实/约束沿用；PM 原官方回复是参考候选，允许其他合理回答，不以黄金偏好作为原文事实。资源必要性待同题反事实与充分性证据，任务 stratum 不充当路由真值。

从已有 review60 列表预固定 18 PM +12 J06，共 30 对/60 回复，主要配对分别是固定 B1 对自主选择、固定 MS+RS 对自主选择。来源与原分层内 hash 选取；盲包去掉臂名、轨迹、控制文本与成本，保留独立 key。未获得独立人评，不声称双人盲评。全部任务保存原文和机械检查。

终局导出接口见本机 `handoff/A_SYSTEM_RESULT_INTERFACE.json`。每个 terminal 以 `digest([task_id,arm,turn])` 为 cell_id，必须显式报告 completed/failed/timeout/not_executed。封存需要 results、attempts、cost 文件 SHA；核对 material freeze、policy、运行代码和 manifest。多轮核对 reloaded_head 与同臂前一轮 history_head。语义评分支持带真实 reviewer/method、回复 SHA 和逐项证据的输入；不能只凭完成 trace 算帮助成功。

当前 CPU NAA 整合回归 153 项通过。全对/全错仅评分器合成测试，没有模型能力结果。最后一次监督修复已完成，详见 [实际交付](A_SYSTEM_DELIVERY_20261129_ZH.md)。最终执行身份、原生 token/成本、安全约束及双方事前回执须与 B 实际 manifest 合并，候选 550 尝试/12,000 GPU 秒不构成授权。

实际B导出通过 `adapt_system_export.py` 与原始账本/持久化文件核对后进入A评分接口；保留model/plumbing类型。当前规范版本为 naa-system-evaluation-v2.1。`system_v2` 等旧CPU草案保留但不作为当前运行输入。最新交接为 `handoff/A_SYSTEM_EXPORT_ADAPTER_READY.json`，最终双方事前签收尚未完成。

B f6f06f63 已安全整合，执行冻结HEAD 72b21008；最终bundle/manifest及唯一申请见 [SYSTEM_RUN_REQUEST](SYSTEM_RUN_REQUEST_20261129_ZH.md)。model适配要求 `--approval` 绑定B实际已使用的批准文件，以实际批准/manifest较小上限核对成本，不只核对12,000秒候选上限。B旧回执仍不可用于新包。
