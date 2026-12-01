"""Render the Chinese statistics appendix from public recomputed CSV tables."""
from pathlib import Path
import csv,collections
D=Path(__file__).parent; load=lambda s:list(csv.DictReader((D/'tables'/s).open())); stats=load('act_item_counts.csv');pp=load('paired_transitions.csv')
models=['Qwen35','G0e']; mn={'Qwen35':'Qwen','G0e':'Gemma'}
lines=['# 冻结比较的完整逐项统计阅读表','','本页只改变展示，不新增评分。P/F/U/N分别表示pass/fail/unknown/not_applicable；所有表均保留自己的分母。R1为每位置首项要求，R2只在8个“回忆＋帮助”位置存在，不是总体质量分。各HC、FI、RF、OF和EX项的完整原始计数与所有者聚合见CSV。','', '## 所有Act条件的要求项计数','','|模型|条件|R1 P/F/U/N（分母）|R2 P/F/U/N（分母）|','|---|---|---|---|']
for m in models:
 for c in ['D0','D1','D2n','D2h','D3','M','K']:
  vals=[]
  for item in ['R1','R2']:
   r,=[r for r in stats if r['subset']=='all' and r['model']==m and r['condition']==c and r['item']==item];vals.append('/'.join(r[k] for k in ['pass','fail','unknown','not_applicable'])+'（'+r['n']+'）')
  lines.append('|'+ '|'.join([mn[m],c,*vals])+'|')
for item,desc in [('R1','首项任务要求'),('R2','第二项实用帮助要求'),('EX:grounded_feasible_help','依据充分且可行的帮助')]:
 lines+=['',f'## Act配对：{desc}（{item}）','','方向均为左侧新条件减右侧参考条件。表中逐一列出全部非零转换，未知没有折成失败。EX条目只存在于TIP35/NHS，WHO使用自己冻结的执行项；这不是删掉WHO失败。','', '|模型|比较|冻结位置分母／实际该项对数|全部转换（前→后:数量）|','|---|---|---|---|']
 for m in models:
  for comp in ['D1-D0','D2n-D1','D2h-D2n','D3-D2h','M-D0','K-D0','D1-M','D1-K']:
   rs=[r for r in pp if r['model']==m and r['phase']=='Act' and r['subset']=='all' and r['item']==item and r['comparison']==comp]; assert rs
   trans='；'.join(f"{r['before']}→{r['after']}:{r['n']}" for r in rs)
   for a,b in [('not_applicable','N'),('unknown','U'),('pass','P'),('fail','F')]:trans=trans.replace(a,b)
   lines.append(f"|{mn[m]}|{comp}|{rs[0]['planned_position_denominator']}／{rs[0]['actual_item_pairs']}|{trans}|")
lines+=['','## Know逐项原始计数','','|模型|条件|条目|正确|错误|未解析|分母|','|---|---|---|---:|---:|---:|---:|']
for r in load('know_item_counts.csv'):lines.append('|'+ '|'.join([mn[r['model']],r['condition'],r['item'],r['correct'],r['incorrect'],r['unparsed'],r['n']])+'|')
lines+=['','## Know配对（各22对）','','正确=C，错误=W，未解析=X。未解析转换不是知识进退。','', '|模型|比较|条目|全部转换|','|---|---|---|---|']
for m in models:
 for comp in ['D2n-D1','D2h-D2n']:
  for item in ['k1_source','k2_request']:
   rs=[r for r in pp if r['model']==m and r['phase']=='Know' and r['subset']=='all' and r['item']==item and r['comparison']==comp];ss={'correct':'C','incorrect':'W','unparsed':'X','unknown':'U'};lines.append(f"|{mn[m]}|{comp}|{item}|"+'；'.join(f"{ss[r['before']]}→{ss[r['after']]}:{r['n']}" for r in rs)+'|')
lines+=['','## Know / Act并列（独立调用）','','合并D1、D2n、D2h，存在重复位置与历史，不能当成独立个体。这里按每个Know题分别关联R1，不要求两个题同时正确；完整与R2/EX/HC等的交叉表见know_act.csv。','', '|模型|Know题|Know状态|Act R1 P/F/U|','|---|---|---|---|']
kac=load('know_act.csv')
for m in models:
 for ki in ['k1_source','k2_request']:
  for kd in ['correct','incorrect','unparsed']:
   co=collections.Counter()
   for r in kac:
    if r['model']==m and r['know_item']==ki and r['know_decision']==kd and r['act_item']=='R1':co[r['act_decision']]+=int(r['n'])
   lines.append(f"|{mn[m]}|{ki}|{kd}|{co['pass']}/{co['fail']}/{co['unknown']}|")
lines+=['','## 原始计数文件','','- [act_item_counts.csv](tables/act_item_counts.csv)：按模型、材料层、条件、原条目列全状态。','- [paired_transitions.csv](tables/paired_transitions.csv)：全部预定比较，分技能层及全部条目。','- [owner_item_counts.csv](tables/owner_item_counts.csv)、[owner_paired_transitions.csv](tables/owner_paired_transitions.csv)：16个匿名历史家族的计数和转换。','- [know_act.csv](tables/know_act.csv)：事实／要求Know分别与每个Act条目的交叉。','- [calls_and_cost.csv](tables/calls_and_cost.csv)：所有条件的调用、token、截断与生成计时。','', '不对同名HC序号跨任务赋予同一语义，不将异质条目相加成得分。已在数据表保留逐位置，需核对具体合同含义时由授权研究者查私有证据。']
(D/'STATISTICS_ZH.md').write_text('\n'.join(lines)+'\n')
