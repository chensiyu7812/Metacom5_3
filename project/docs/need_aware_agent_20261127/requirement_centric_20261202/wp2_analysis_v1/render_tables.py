"""Render complete Chinese companion tables from committed analysis data."""
from pathlib import Path
import csv,json
P=Path(__file__).resolve().parent
read=lambda folder,name:list(csv.DictReader((P/folder/name).open()))
def table(headers,rows):
 esc=lambda x:str(x).replace('|','/').replace('\n',' ')
 return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']+['| '+' | '.join(map(esc,r))+' |' for r in rows])
s=read('data','primary_scores.csv');b={(r['position'],r['method']):r for r in s}
lines=['# RC-WP2 完整统计附表','所有48位置均保留。P/F/?/—分别代表pass/fail/unknown/not_applicable；代码按T、F、A、C、U顺序。H不按加权平均，未知不改判失败。数据可由recompute.py逐项复算。','## 48位置完整主评分']
code={'pass':'P','fail':'F','unknown':'?','not_applicable':'—'}
rr=[]
for p in sorted({r['position'] for r in s}):
 r=b[p,'S'];rr.append([p.split('-')[-1],r['primary_failure_type'],r['skill']]+[b[p,m]['H']+' / '+''.join(code[b[p,m][a]] for a in 'TFACU') for m in ['S','P','SA']])
lines.append(table(['位置','事前任务层','Skill','S H/五轴','P H/五轴','SA H/五轴'],rr))
lines += ['## 主终点全部状态转移','行是基线，列是比较方法；每个矩阵合计48，含unknown。']
pairs=read('tables','paired_transitions.csv')
for c in ['SA-P','P-S','SA-S']:
 q={(r['baseline_state'],r['new_state']):r['n'] for r in pairs if r['contrast']==c and r['axis']=='H'}
 lines += ['### '+c,table(['基线→新方法','pass','fail','unknown'],[[x]+[q[x,y] for y in ['pass','fail','unknown']] for x in ['pass','fail','unknown']])]
lines += ['## 固定分层H','分层不是新的推进标准；a/b按同族处理，不称独立样本。']
strata=read('tables','strata_H.csv')
for field in ['primary_failure_type','skill','variant','family']:
 lines += ['### '+field,table(['分层','方法','分母','通过','失败','未知'],[[r[k] for k in ['value','method','n','H_pass','H_fail','H_unknown']] for r in strata if r['stratum']==field])]
lines += ['## 新关键约束失败',table(['位置','条款','原通过条件','SA状态'],[[r[k] for k in ['position','clause','baseline','SA_status']] for r in read('tables','new_critical_violations.csv')]),'完整T/F/A/C/U配对状态矩阵见 `tables/paired_transitions.csv`；全部C逐条状态见 `data/critical_constraints.csv`。']
(P/'STATISTICS_ZH.md').write_text('\n\n'.join(lines)+'\n')
valid=[json.loads(x) for x in (P/'data/valid_SA_diagnosis.jsonl').read_text().splitlines()];invalid=read('data','invalid_SA_diagnosis.csv');trunc=read('data','P_truncated_diagnosis.csv');m=json.loads((P/'tables/mechanism_summary.json').read_text())
lines=['# RC-WP2 有限机制诊断：完整逐例索引','以下判断全部在主评分锁定之后形成，只解释实际轨迹；没有修复JSON、生成新回复或改分。有效28和无效20合计仍是48。correct/partial/incorrect是事后AI语义诊断，不是新的主要终点或人评认证。','## 28份可解析绑定','总体11 correct、15 partial、2 incorrect；correct中9份最终H通过、2份失败。partial中10通过/5失败；incorrect中1通过/1失败。部分标签不准可能未进入最终回复，错误宿主门槛也可能被原始证据覆盖，因此不应把语义诊断与最终H等同。',table(['语义分项','correct','partial','incorrect','unknown'],[[k]+[m['valid_semantics'][k].get(v,0) for v in ['correct','partial','incorrect','unknown']] for k in ['fact_status','subject','action_dependencies','overall_binding']])]
lines.append(table(['位置','状态/主体/依赖','整体','S/P/SA H','相对P','具体问题或依据'],[[r['position'].split('-')[-1],'/'.join(r[k] for k in ['fact_status','subject','action_dependencies']),r['overall_binding'],'/'.join(r['H_'+a] for a in ['S','P','SA']),r['effect_vs_P'],'；'.join(r['specific_errors_or_omissions_zh']) or r['basis_zh']['action_dependencies']] for r in valid]))
lines += ['每条完整依据、宿主观察、准确脱敏规划引文及替代解释见 `data/valid_SA_diagnosis.jsonl`。正确绑定仍最终失败为g08:a、g11:a；对P修复3、退步1，不能替换主要分母。','## 20份无效绑定','首错：json_syntax 9、unknown_fact 9、duplicate_key 1、fact_status 1。4份长度截断均归于语法首错。首错不排除额外问题；g10:b有重复键和缺引号。core_coherent只说明核心方向可用，不声称完整语义正确或修复后成功。']
lines.append(table(['位置','首错','长度截断','核心方向','S/P/SA H','实际诊断'],[[r['position'].split('-')[-1],r['parser_first_reason'],r['length_stop'],r['core_direction'],'/'.join(r['H_'+a] for a in ['S','P','SA']),r['diagnosis_zh']] for r in invalid]))
lines += ['### 9份未知事实引用','全部是needs字段的自然语言前提，共'+str(m['unknown_fact_missing_references'])+'个未定义引用；没有一个是F数字编号误拼。5份核心方向基本可用，4份另有明确语义错误。提示未明说ID而parser强制ID是已观察的接口歧义；未实施修复，也没有可报告的修复后成功率。','## P的16份截断','6通过/9失败/1未知；未截断32份为20通过/12失败。7份错误在截断前已出现，6份关键内容已足够且最终通过，1份最终设备分支仍未知，2份存在最终扩写或缺尾部的多种解释。两组非随机，不能据通过率差计算截断因果效果。']
lines.append(table(['位置','S/P/SA H','诊断类型','原始规划与最终行为'],[[r['position'].split('-')[-1],'/'.join(r['H_'+a] for a in ['S','P','SA']),r['interpretation'],r['diagnosis_zh']] for r in trunc]))
(P/'MECHANISM_ZH.md').write_text('\n\n'.join(lines)+'\n')
print('STATISTICS_ZH.md and MECHANISM_ZH.md rendered.')
