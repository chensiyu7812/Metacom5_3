# A/B 完整文本 Agent 开发实验：单次资源申请（2026-11-29）

这是 b4b2fd15 §3 的一次有界系统申请，不是新研究方案或训练申请。A 已完成真实材料、评价及对 B 实际导出的接线；B 运行器已有本机 CPU 实现与测试输出。**当前未获得 GPU 批准；执行 SHA/数据/评分已明确，双方针对新包的事前回执未齐，不可启动。** 不沿用旧授权，不执行旧 U2/U3 申请。

## 固定工作量和资源

| 项目 | 本次候选范围 |
|---|---|
| Generator | 原始 Qwen3.5-9B，固定 revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| PM60 | STOP / 固定B1 / visible_rule / base_self_select，240终局 |
| J06-24 | STOP / 固定MS / 固定RS / 固定MS+RS / visible_rule / base_self_select，144终局 |
| 写回 | B已构造的4个3轮脚本，两臂各自合法历史，24终局；近期窗2条消息 |
| 总量 | 408终局、96控制，504逻辑位置；最多550物理尝试，失败/重试/烟测均计入 |
| GPU | 单张A6000，最多10,000秒，含加载、控制、终局、重试和关闭；最多2次加载 |
| 单请求 | 最多2尝试；总重试最多46；前16次技术烟测计入；不能按语义质量停止/挑题 |
| 解码 | greedy，do_sample=false、thinking=false、seed=0、num_beams=1；终局cap384，控制cap8 |
| 容量 | B1 dense all@8192；input cap12,000、backend cap16,384；截断与技术失败分报 |
| 排除 | 不训练、不付费API、不正式集、不私人数据传输 |

所有臂相同安全、权限、合法目录和U0式最终供给规则；固定资源请求不强迫使用不适用信息。STOP不暗中检索；自主动作严格解析，失败保守回退并保留记录。控制调用全部计费；缓存/CPU plumbing 不冒充真实等待。静态84题无虚构近期会话，写回使用同臂真实生成的新记录。B的最近窗排除与旧WP3输入差异必须在执行回执明确。

新共同manifest实际构造504个位置：392 static、88 candidates、24 dynamic。终局事前计数最大8,957 native tokens；动态终局上界10,237、控制上界1,651，均在容量内。按B已冻结的历史prefill 5,298 tok/s、decode 21.17 tok/s、全部回复384 token、46次最长重试、2次加载/关闭和每位置0.5秒CPU开销估计9,014秒，因此沿用B提出的较低10,000秒上限，已同值写入manifest。**估计不是本轮实测GPU时间或完成保证**；既有W4-0极短回答耗时不能直接当开放回复耗时。若触及上限，未执行位置完整保留，不追加预算或删题。

## 已有实际包与运行接线

A系统根：`/opt/tokkio-data0/naa/20261129/a_system/system_release`。

- FREEZE：`be9bdfae4e647cb2b21be2228812d43a515d09f1770e5335559d967035f73c6a`
- POLICY：`be3baf2ae64c1a98fc545ce831d8f937aeffa4e424fd3662e21b39fc1ec61d9b`
- CPU回执、来源/类别统计、153项整合测试和最后一次监督停止决定：[A交付](A_SYSTEM_DELIVERY_20261129_ZH.md)。

共同执行代码已冻结：`72b2100842ac46c57e79a35050f5f5a1569dfb1d`，干净独立工作树 `/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-exec-system-joint`。其中包含B f6f06f63/98c48e03和A数据、评分及必要接线修复；未改B原树。

| 最终共同材料 | SHA / 位置 |
|---|---|
| runtime bundle | `3e6ac3921318072364ff843b97734502c2d77338d066e192825d41ea8b9d712d` |
| manifest canonical | `b268c0490bd6c7b9f79b2a5388a1fb428381431045eaa79d419986383b68550e` |
| manifest目录 | `/opt/tokkio-data0/naa/20261129/a_system/joint/manifest-final` |
| bundle目录 | `/opt/tokkio-data0/naa/20261129/a_system/joint/bundle` |
| runtime依赖摘要 | `c3e1919e150dd3402e109410e06bcd68c174ab98578e19cb415c718802badc7b` |
| A来源核查 | `joint/A_BUNDLE_CHECK.json`：60隐藏profile、60参考回复均0命中，评价key 0，共同目录差异0 |
| 新沙箱核查 | `joint/SANDBOX_CHECK.json`：新旧评价/监督路径不可读，runtime/model可读；同uid文件命名空间，不声称独立账号或对抗性认证 |

A已核对B实际合法池和原脚本。必要修复包括新合法history导致store_id变化时逐单元核实后复用向量，以及统一PM/J06/P4合法技能目录；未改变原84请求、官方答案、历史合法文本、B的四个P4脚本、解码或比较条件。旧 `bundle-sys-v1`、B旧回执及其CPU结果完整保留，不能套用于本新包。

A最终CPU接线程序自动执行并封存；`joint/CPU_DONE.json` 是运行状态，`joint/CPU_CLOSURE.json` 是只读核对结果。全部通过后自动产生 `joint/A_PRERUN_RECEIPT.json` 与 `handoff/A_SYSTEM_FINAL_FOR_B.json`；不伪造模型结果，所有产物保留plumbing标记。A不依赖交互会话等待或频繁轮询。

启动前仅剩同一次联合收口：B核对并更新其针对这些共同SHA的回执；研究者针对本包明确批准。A不能代签B，自动A回执也不是研究者授权。批准文件必须绑定本manifest、bundle、执行HEAD、运行时、g_id、10,000秒/550次上限，以及两份新回执。B运行器已有 `naa_system.py launcher/run/export`，A已有 `adapt_system_export.py --approval ...` 与 `score_system_v2.py`；不需另建实验平台。

## 事前评价和执行后动作

主要配对：PM固定B1 vs self-select、J06固定MS+RS vs self-select，其他固定/规则臂为预定对照。任务/事实/约束/误用/澄清/技能实际执行/帮助质量分别核查；资源必要性结合同题反事实与来源，unknown保留。所有408位置报告完成/失败/超时/未执行、token、物理调用、端到端及首次可见内容P50/P95。30对盲审按旧review60预先选定；独立人工不可得时如实写单一AI/单人开发审查，不编造独立评审。

旧−5pp非劣、10%时延改进是候选实际意义界限；本次开发样本小且部分选择性审阅，不用不显著证明等效。按owner/family配对聚类报告差异及未知界限。机械trace成功不等于语义帮助。

批准后B独立程序运行、自动停止和封存，AI每小时最多主动检查一次，启动后结束交互。A读取最终封存包执行本轮冻结评分并核对来源与成本。若没有可靠增量，如实保留固定简单系统；不临时修改提示词、挑题或扩大预算。
