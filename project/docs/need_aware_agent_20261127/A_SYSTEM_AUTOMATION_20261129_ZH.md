# A：条件批准后的交接与自动评价（2026-11-29）

研究者已针对 b8837be6 的共同申请给出条件性批准：408终局、96控制、最多550次物理尝试、10,000 GPU秒、最多2次加载，原始Qwen3.5-9B，仅B执行。A已核对自身条件；B核对共同身份并写新回执后，可按这次批准直接启动，**不需要再次申请研究者批准**。旧A回执的“等待批准”文字保留为当时记录，由本次指令更新状态，不能回写历史回执。

最终CPU作业已成功：run/export/adapter退出码均0，408终局位置、504 plumbing调用；CPU_CLOSURE在2026-11-29 06:15:03 UTC（15:15:03 JST）记录passed。它没有模型能力结果。`A_PRERUN_RECEIPT.json`和`handoff/A_SYSTEM_FINAL_FOR_B.json`实际存在，回执SHA为`010061807d195ffb102ed9cce3d723a3ec45a301b2d1b8de09affc416cfa4a47`。

| 共同身份 | 固定值 |
|---|---|
| 执行HEAD | `72b2100842ac46c57e79a35050f5f5a1569dfb1d` |
| manifest canonical SHA | `b268c0490bd6c7b9f79b2a5388a1fb428381431045eaa79d419986383b68550e` |
| bundle SHA | `3e6ac3921318072364ff843b97734502c2d77338d066e192825d41ea8b9d712d` |
| A材料FREEZE SHA | `be9bdfae4e647cb2b21be2228812d43a515d09f1770e5335559d967035f73c6a` |
| 评价POLICY SHA | `be3baf2ae64c1a98fc545ce831d8f937aeffa4e424fd3662e21b39fc1ec61d9b` |
| 冻结评分器HEAD | `b8837be693f62aa33287b1e8e45bb68d7b77b237` |

本次重新计算上述manifest、bundle各文件、原84题/4个episode/30组盲审的冻结文件及评分器文件hash，均与回执一致；执行工作树干净。新建独立只读使用的评分工作树`Metacom5_3-naa-score-system-frozen`，固定在b8837be6。本次**不修改任何冻结任务、提示词、原评分器、主指标、缺失处理或选择规则**。

## 给B的实际接口

共享通知：`/opt/tokkio-data0/naa/20261129/handoff/A_SYSTEM_CONDITIONAL_APPROVAL_HANDOFF.json`。B需使用新共同包，不能套用旧sys-v1回执。B新回执应绑定共同manifest/bundle/执行HEAD，及A回执SHA或冻结policy SHA。A没有代签B，后续验证还会检查双方回执时间早于实际执行。

完成事件沿用`handoff/B_SYSTEM_SEALED_FOR_A.json`，原字段`export`、`manifest`、`bundle`、`gpu_rc`、`export_rc`不变；可附`approval`、`run_root`、`B_receipt`。若未附批准文件路径，A程序只解析记录的`RUN.sh`中`--approval`参数，不执行这个shell文件。GPU失败但能封存的部分结果仍进入缺失/失败报告，不自动重跑。

## 独立CPU程序

`watch_system_seal.py`只等待最终model封存事件，不读中间模型输出、不查GPU、不启动模型或训练。程序每60秒检查一个事件文件，AI不持续在线；最多等待48小时，超时只写状态，不重新运行实验。收到事件后：

1. 核对共同冻结文件、实际批准文件、A/B回执、原始账本链、B记录的13个模型文件SHA及运行依赖身份、静态请求/自主选择候选身份；动态位置由冻结适配器核对同臂历史及合法来源。A不重复读取模型权重，也不声称独立重放了每个动态输入。
2. 调用b8837be6原有`adapt_system_export.py`与`score_system_v2.py`，不改变规则，保留原始模型输出、技术失败、未执行、unknown及未评价回复。
3. `analyze_system_seal.py`按已冻结的同题/聚类口径整理主要质量配对、端到端/首次内容P50/P95和配对成本、物理尝试/token、真实资源选择、写回轨迹及技术归因。J06固定RS对STOP、固定MS+RS对固定MS属于原固定条件比较，用于区分调用与实际帮助。聚类bootstrap沿用2,000次、seed20261129；不从不显著推出非劣或等效。
4. 输出原30对/60条盲审材料及未填写模板。没有真实审阅时语义项保持unknown，模板不算已完成评分；不自动伪造AI或独立人评。单独形成“自主选择收益、资源漏取/误用、RS实际帮助、多轮更新利用、质量与效率证据”的结论入口，只有证据充分后才填写实质结论。

目录为`/opt/tokkio-data0/naa/20261129/a_system/model_evaluation/`。程序写`STATUS.json`、逐事件日志，以及`seal-<事件hash>/`中的封存、冻结评分、配对/成本报告和盲包；完成通知为`handoff/A_SYSTEM_EVALUATION_DONE.json`。若源/接口/封存错误，保留ERROR与原文件，程序不改分、不重启GPU。技术失败不是答案错误；工程完成和机械检查通过不等于真实语义帮助。

U2/U3路线按研究者本次指令正式收口，所有监督资产保留，不再重构、申请训练或由程序提出新模型/检索/规则研究。完整结果出来后由研究者统一决定下一步。

## 验证与复算

本次仅新增事件编排和结果整理。5项CPU测试通过，验证共同完成集合、缺失时延、无额外批准路径解析、旧B回执/超范围预算拒绝，以及未审阅语义保持unknown。这些合成测试不是模型结果；没有重复历史资格验证或启动新推理。

```bash
PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' PYTHONPATH=project/src \
  /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -B -m pytest -q \
  project/tests/test_need_aware_system_automation.py -p no:cacheprovider
```

自动程序使用私有`CONFIG.json`，绑定上述SHA、b8837be6评分工作树及本次自动化脚本SHA；独立进程启动记录在`LAUNCH.json`。真实回复与逐题审查信息不上传GitHub。后续真实语义审阅仍使用b8837be6原评分器和新输出目录，旧自动报告保留。
