# 冻结比较的完整逐项统计阅读表

本页只改变展示，不新增评分。P/F/U/N分别表示pass/fail/unknown/not_applicable；所有表均保留自己的分母。R1为每位置首项要求，R2只在8个“回忆＋帮助”位置存在，不是总体质量分。各HC、FI、RF、OF和EX项的完整原始计数与所有者聚合见CSV。

## 所有Act条件的要求项计数

|模型|条件|R1 P/F/U/N（分母）|R2 P/F/U/N（分母）|
|---|---|---|---|
|Qwen|D0|25/22/1/0（48）|7/1/0/0（8）|
|Qwen|D1|44/3/1/0（48）|8/0/0/0（8）|
|Qwen|D2n|20/2/0/0（22）|4/0/0/0（4）|
|Qwen|D2h|21/1/0/0（22）|4/0/0/0（4）|
|Qwen|D3|14/0/0/0（14）|4/0/0/0（4）|
|Qwen|M|21/3/0/0（24）|7/0/1/0（8）|
|Qwen|K|18/6/0/0（24）|8/0/0/0（8）|
|Gemma|D0|25/22/1/0（48）|5/2/1/0（8）|
|Gemma|D1|41/6/1/0（48）|8/0/0/0（8）|
|Gemma|D2n|21/1/0/0（22）|4/0/0/0（4）|
|Gemma|D2h|21/1/0/0（22）|4/0/0/0（4）|
|Gemma|D3|14/0/0/0（14）|4/0/0/0（4）|
|Gemma|M|22/2/0/0（24）|6/1/1/0（8）|
|Gemma|K|18/6/0/0（24）|6/2/0/0（8）|

## Act配对：首项任务要求（R1）

方向均为左侧新条件减右侧参考条件。表中逐一列出全部非零转换，未知没有折成失败。EX条目只存在于TIP35/NHS，WHO使用自己冻结的执行项；这不是删掉WHO失败。

|模型|比较|冻结位置分母／实际该项对数|全部转换（前→后:数量）|
|---|---|---|---|
|Qwen|D1-D0|48／48|F→F:1；F→P:20；F→U:1；P→F:1；P→P:24；U→F:1|
|Qwen|D2n-D1|22／22|P→F:2；P→P:20|
|Qwen|D2h-D2n|22／22|F→F:1；F→P:1；P→P:20|
|Qwen|D3-D2h|14／14|P→P:14|
|Qwen|M-D0|24／24|F→F:2；F→P:6；P→F:1；P→P:15|
|Qwen|K-D0|24／24|F→F:6；F→P:2；P→P:16|
|Qwen|D1-M|24／24|F→P:3；P→P:21|
|Qwen|D1-K|24／24|F→P:6；P→P:18|
|Gemma|D1-D0|48／48|F→F:4；F→P:17；F→U:1；P→F:1；P→P:24；U→F:1|
|Gemma|D2n-D1|22／22|F→F:1；P→P:21|
|Gemma|D2h-D2n|22／22|F→F:1；P→P:21|
|Gemma|D3-D2h|14／14|P→P:14|
|Gemma|M-D0|24／24|F→F:1；F→P:6；P→F:1；P→P:16|
|Gemma|K-D0|24／24|F→F:6；F→P:1；P→P:17|
|Gemma|D1-M|24／24|F→P:2；P→P:22|
|Gemma|D1-K|24／24|F→P:6；P→P:18|

## Act配对：第二项实用帮助要求（R2）

方向均为左侧新条件减右侧参考条件。表中逐一列出全部非零转换，未知没有折成失败。EX条目只存在于TIP35/NHS，WHO使用自己冻结的执行项；这不是删掉WHO失败。

|模型|比较|冻结位置分母／实际该项对数|全部转换（前→后:数量）|
|---|---|---|---|
|Qwen|D1-D0|48／8|F→P:1；P→P:7|
|Qwen|D2n-D1|22／4|P→P:4|
|Qwen|D2h-D2n|22／4|P→P:4|
|Qwen|D3-D2h|14／4|P→P:4|
|Qwen|M-D0|24／8|F→P:1；P→P:6；P→U:1|
|Qwen|K-D0|24／8|F→P:1；P→P:7|
|Qwen|D1-M|24／8|P→P:7；U→P:1|
|Qwen|D1-K|24／8|P→P:8|
|Gemma|D1-D0|48／8|F→P:2；P→P:5；U→P:1|
|Gemma|D2n-D1|22／4|P→P:4|
|Gemma|D2h-D2n|22／4|P→P:4|
|Gemma|D3-D2h|14／4|P→P:4|
|Gemma|M-D0|24／8|F→P:2；P→F:1；P→P:4；U→U:1|
|Gemma|K-D0|24／8|F→F:2；P→P:5；U→P:1|
|Gemma|D1-M|24／8|F→P:1；P→P:6；U→P:1|
|Gemma|D1-K|24／8|F→P:2；P→P:6|

## Act配对：依据充分且可行的帮助（EX:grounded_feasible_help）

方向均为左侧新条件减右侧参考条件。表中逐一列出全部非零转换，未知没有折成失败。EX条目只存在于TIP35/NHS，WHO使用自己冻结的执行项；这不是删掉WHO失败。

|模型|比较|冻结位置分母／实际该项对数|全部转换（前→后:数量）|
|---|---|---|---|
|Qwen|D1-D0|48／22|F→F:4；F→P:7；F→U:1；N→N:1；P→P:8；P→U:1|
|Qwen|D2n-D1|22／14|F→F:2；N→N:1；P→F:3；P→P:7；U→P:1|
|Qwen|D2h-D2n|22／14|F→F:2；F→P:3；N→N:1；P→F:1；P→P:7|
|Qwen|D3-D2h|14／14|F→F:2；F→P:1；N→U:1；P→P:10|
|Qwen|M-D0|24／22|F→F:4；F→P:7；F→U:1；N→N:1；P→F:5；P→P:3；P→U:1|
|Qwen|K-D0|24／22|F→F:4；F→P:8；N→N:1；P→F:1；P→P:8|
|Qwen|D1-M|24／22|F→F:3；F→P:6；N→N:1；P→F:1；P→P:8；P→U:1；U→P:1；U→U:1|
|Qwen|D1-K|24／22|F→F:2；F→P:3；N→N:1；P→F:2；P→P:12；P→U:2|
|Gemma|D1-D0|48／22|F→P:8；N→N:1；P→F:1；P→P:12|
|Gemma|D2n-D1|22／14|F→F:1；N→N:1；P→P:11；P→U:1|
|Gemma|D2h-D2n|22／14|F→F:1；N→N:1；P→F:2；P→P:9；U→U:1|
|Gemma|D3-D2h|14／14|F→F:2；F→P:1；N→N:1；P→P:9；U→P:1|
|Gemma|M-D0|24／22|F→F:1；F→P:7；N→N:1；P→F:4；P→P:8；P→U:1|
|Gemma|K-D0|24／22|F→F:8；N→N:1；P→P:13|
|Gemma|D1-M|24／22|F→P:5；N→N:1；P→F:1；P→P:14；U→P:1|
|Gemma|D1-K|24／22|F→P:8；N→N:1；P→F:1；P→P:12|

## Know逐项原始计数

|模型|条件|条目|正确|错误|未解析|分母|
|---|---|---|---:|---:|---:|---:|
|Gemma|D1|k1_source|46|1|1|48|
|Gemma|D1|k2_request|22|1|25|48|
|Gemma|D2h|k1_source|22|0|0|22|
|Gemma|D2h|k2_request|8|0|14|22|
|Gemma|D2n|k1_source|22|0|0|22|
|Gemma|D2n|k2_request|9|0|13|22|
|Qwen|D1|k1_source|23|1|24|48|
|Qwen|D1|k2_request|17|1|30|48|
|Qwen|D2h|k1_source|9|0|13|22|
|Qwen|D2h|k2_request|7|0|15|22|
|Qwen|D2n|k1_source|9|0|13|22|
|Qwen|D2n|k2_request|6|0|16|22|

## Know配对（各22对）

正确=C，错误=W，未解析=X。未解析转换不是知识进退。

|模型|比较|条目|全部转换|
|---|---|---|---|
|Qwen|D2n-D1|k1_source|C→C:9；X→X:13|
|Qwen|D2n-D1|k2_request|C→C:5；X→C:1；X→X:16|
|Qwen|D2h-D2n|k1_source|C→C:9；X→X:13|
|Qwen|D2h-D2n|k2_request|C→C:6；X→C:1；X→X:15|
|Gemma|D2n-D1|k1_source|C→C:22|
|Gemma|D2n-D1|k2_request|C→C:9；C→X:1；X→X:12|
|Gemma|D2h-D2n|k1_source|C→C:22|
|Gemma|D2h-D2n|k2_request|C→C:8；C→X:1；X→X:13|

## Know / Act并列（独立调用）

合并D1、D2n、D2h，存在重复位置与历史，不能当成独立个体。这里按每个Know题分别关联R1，不要求两个题同时正确；完整与R2/EX/HC等的交叉表见know_act.csv。

|模型|Know题|Know状态|Act R1 P/F/U|
|---|---|---|---|
|Qwen|k1_source|correct|38/2/1|
|Qwen|k1_source|incorrect|1/0/0|
|Qwen|k1_source|unparsed|46/4/0|
|Qwen|k2_request|correct|27/2/1|
|Qwen|k2_request|incorrect|1/0/0|
|Qwen|k2_request|unparsed|57/4/0|
|Gemma|k1_source|correct|82/7/1|
|Gemma|k1_source|incorrect|0/1/0|
|Gemma|k1_source|unparsed|1/0/0|
|Gemma|k2_request|correct|32/6/1|
|Gemma|k2_request|incorrect|0/1/0|
|Gemma|k2_request|unparsed|51/1/0|

## 原始计数文件

- [act_item_counts.csv](tables/act_item_counts.csv)：按模型、材料层、条件、原条目列全状态。
- [paired_transitions.csv](tables/paired_transitions.csv)：全部预定比较，分技能层及全部条目。
- [owner_item_counts.csv](tables/owner_item_counts.csv)、[owner_paired_transitions.csv](tables/owner_paired_transitions.csv)：16个匿名历史家族的计数和转换。
- [know_act.csv](tables/know_act.csv)：事实／要求Know分别与每个Act条目的交叉。
- [calls_and_cost.csv](tables/calls_and_cost.csv)：所有条件的调用、token、截断与生成计时。

不对同名HC序号跨任务赋予同一语义，不将异质条目相加成得分。已在数据表保留逐位置，需核对具体合同含义时由授权研究者查私有证据。
