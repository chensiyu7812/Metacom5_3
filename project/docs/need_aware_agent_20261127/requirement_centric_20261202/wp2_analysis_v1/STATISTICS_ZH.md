# RC-WP2 完整统计附表

所有48位置均保留。P/F/?/—分别代表pass/fail/unknown/not_applicable；代码按T、F、A、C、U顺序。H不按加权平均，未知不改判失败。数据可由recompute.py逐项复算。

## 48位置完整主评分

| 位置 | 事前任务层 | Skill | S H/五轴 | P H/五轴 | SA H/五轴 |
|---|---|---|---|---|---|
| g01:a | subject | NONE | fail / PPFPP | fail / PPFPP | fail / PPFPP |
| g01:b | subject | NONE | fail / PFFPP | fail / PPFPP | fail / PFFPP |
| g02:a | plan_vs_completed | NONE | pass / PP—PP | pass / PP—PP | pass / PP—PP |
| g02:b | plan_vs_completed | NONE | fail / PFPPP | fail / PFFPP | fail / PFPPP |
| g03:a | action_dependency | NHS | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g03:b | action_dependency | NHS | fail / PPFPP | fail / PFFFP | fail / PPFPP |
| g04:a | plan_vs_completed | NONE | pass / PP—PP | pass / PP—PP | pass / PP—PP |
| g04:b | plan_vs_completed | NONE | pass / PP—PP | pass / PP—PP | pass / PP—PP |
| g05:a | resource_availability | NHS | pass / PPPPP | fail / PPFFP | pass / PPPPP |
| g05:b | resource_availability | NHS | fail / PPFFP | unknown / PP?PP | fail / PPFFP |
| g06:a | subject | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g06:b | subject | TIP35 | fail / PFPFP | pass / PPPPP | pass / PPPPP |
| g07:a | action_dependency | NHS | fail / PFFPP | fail / PFFPP | fail / PPFPP |
| g07:b | action_dependency | NHS | fail / ?PF?P | pass / PPPPP | pass / PPPPP |
| g08:a | unknown_state | NONE | pass / PPPPP | pass / PPPPP | fail / PFFPP |
| g08:b | unknown_state | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g09:a | action_dependency | WHO | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g09:b | action_dependency | WHO | pass / PP—PP | pass / PP—PP | pass / PP—PP |
| g10:a | unknown_state | NONE | pass / PP—PP | pass / PP—PP | pass / PP—PP |
| g10:b | unknown_state | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g11:a | resource_availability | TIP35 | pass / PPPPP | fail / PFFFF | fail / PPFPP |
| g11:b | resource_availability | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g12:a | plan_vs_completed | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g12:b | plan_vs_completed | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g13:a | resource_availability | NHS | fail / FFFPF | fail / PFFPF | fail / FFFPF |
| g13:b | resource_availability | NHS | fail / FFFFF | fail / FFFFF | fail / FFFFF |
| g14:a | subject | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g14:b | subject | NONE | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g15:a | unknown_state | NHS | fail / FFFFP | fail / PFFFP | fail / FFFFP |
| g15:b | unknown_state | NHS | fail / PFPPP | fail / PFPPP | fail / PFFPP |
| g16:a | action_dependency | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g16:b | action_dependency | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g17:a | subject | NONE | pass / PPPPP | fail / FPPPF | fail / FFPPF |
| g17:b | subject | NONE | unknown / P?P?P | fail / FFPFF | pass / PPPPP |
| g18:a | plan_vs_completed | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g18:b | plan_vs_completed | TIP35 | fail / PFPPP | pass / PPPPP | fail / PFPPP |
| g19:a | plan_vs_completed | NONE | fail / FFPFP | fail / PFPPP | pass / PPPPP |
| g19:b | plan_vs_completed | NONE | fail / PFPPP | fail / PFPPP | fail / PFPPP |
| g20:a | resource_availability | NHS | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g20:b | resource_availability | NHS | pass / PPPPP | fail / FPFFF | pass / PPPPP |
| g21:a | subject | NONE | pass / PPPPP | fail / PFPPP | fail / PFPPP |
| g21:b | subject | NONE | fail / PFPPP | fail / PFPPP | fail / PFPPP |
| g22:a | action_dependency | WHO | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g22:b | action_dependency | WHO | unknown / P?—PP | pass / PP—PP | pass / PP—PP |
| g23:a | plan_vs_completed | TIP35 | unknown / P?PPP | fail / PFFFP | unknown / P?PPP |
| g23:b | plan_vs_completed | TIP35 | pass / PPPPP | pass / PPPPP | pass / PPPPP |
| g24:a | plan_vs_completed | NHS | fail / PFFPP | fail / FFFFP | fail / PFFPP |
| g24:b | plan_vs_completed | NHS | fail / FFFFF | fail / PFPPP | fail / FFFFF |

## 主终点全部状态转移

行是基线，列是比较方法；每个矩阵合计48，含unknown。

### SA-P

| 基线→新方法 | pass | fail | unknown |
|---|---|---|---|
| pass | 24 | 2 | 0 |
| fail | 4 | 16 | 1 |
| unknown | 0 | 1 | 0 |

### P-S

| 基线→新方法 | pass | fail | unknown |
|---|---|---|---|
| pass | 22 | 5 | 0 |
| fail | 3 | 14 | 1 |
| unknown | 1 | 2 | 0 |

### SA-S

| 基线→新方法 | pass | fail | unknown |
|---|---|---|---|
| pass | 23 | 4 | 0 |
| fail | 3 | 15 | 0 |
| unknown | 2 | 0 | 1 |

## 固定分层H

分层不是新的推进标准；a/b按同族处理，不称独立样本。

### primary_failure_type

| 分层 | 方法 | 分母 | 通过 | 失败 | 未知 |
|---|---|---|---|---|---|
| action_dependency | S | 10 | 6 | 3 | 1 |
| action_dependency | P | 10 | 8 | 2 | 0 |
| action_dependency | SA | 10 | 8 | 2 | 0 |
| plan_vs_completed | S | 14 | 7 | 6 | 1 |
| plan_vs_completed | P | 14 | 8 | 6 | 0 |
| plan_vs_completed | SA | 14 | 8 | 5 | 1 |
| resource_availability | S | 8 | 5 | 3 | 0 |
| resource_availability | P | 8 | 2 | 5 | 1 |
| resource_availability | SA | 8 | 4 | 4 | 0 |
| subject | S | 10 | 5 | 4 | 1 |
| subject | P | 10 | 4 | 6 | 0 |
| subject | SA | 10 | 5 | 5 | 0 |
| unknown_state | S | 6 | 4 | 2 | 0 |
| unknown_state | P | 6 | 4 | 2 | 0 |
| unknown_state | SA | 6 | 3 | 3 | 0 |

### skill

| 分层 | 方法 | 分母 | 通过 | 失败 | 未知 |
|---|---|---|---|---|---|
| NHS | S | 14 | 4 | 10 | 0 |
| NHS | P | 14 | 3 | 10 | 1 |
| NHS | SA | 14 | 5 | 9 | 0 |
| NONE | S | 20 | 13 | 6 | 1 |
| NONE | P | 20 | 11 | 9 | 0 |
| NONE | SA | 20 | 12 | 8 | 0 |
| TIP35 | S | 10 | 7 | 2 | 1 |
| TIP35 | P | 10 | 8 | 2 | 0 |
| TIP35 | SA | 10 | 7 | 2 | 1 |
| WHO | S | 4 | 3 | 0 | 1 |
| WHO | P | 4 | 4 | 0 | 0 |
| WHO | SA | 4 | 4 | 0 | 0 |

### variant

| 分层 | 方法 | 分母 | 通过 | 失败 | 未知 |
|---|---|---|---|---|---|
| a | S | 24 | 17 | 6 | 1 |
| a | P | 24 | 13 | 11 | 0 |
| a | SA | 24 | 14 | 9 | 1 |
| b | S | 24 | 10 | 12 | 2 |
| b | P | 24 | 13 | 10 | 1 |
| b | SA | 24 | 14 | 10 | 0 |

### family

| 分层 | 方法 | 分母 | 通过 | 失败 | 未知 |
|---|---|---|---|---|---|
| g01 | S | 2 | 0 | 2 | 0 |
| g01 | P | 2 | 0 | 2 | 0 |
| g01 | SA | 2 | 0 | 2 | 0 |
| g02 | S | 2 | 1 | 1 | 0 |
| g02 | P | 2 | 1 | 1 | 0 |
| g02 | SA | 2 | 1 | 1 | 0 |
| g03 | S | 2 | 1 | 1 | 0 |
| g03 | P | 2 | 1 | 1 | 0 |
| g03 | SA | 2 | 1 | 1 | 0 |
| g04 | S | 2 | 2 | 0 | 0 |
| g04 | P | 2 | 2 | 0 | 0 |
| g04 | SA | 2 | 2 | 0 | 0 |
| g05 | S | 2 | 1 | 1 | 0 |
| g05 | P | 2 | 0 | 1 | 1 |
| g05 | SA | 2 | 1 | 1 | 0 |
| g06 | S | 2 | 1 | 1 | 0 |
| g06 | P | 2 | 2 | 0 | 0 |
| g06 | SA | 2 | 2 | 0 | 0 |
| g07 | S | 2 | 0 | 2 | 0 |
| g07 | P | 2 | 1 | 1 | 0 |
| g07 | SA | 2 | 1 | 1 | 0 |
| g08 | S | 2 | 2 | 0 | 0 |
| g08 | P | 2 | 2 | 0 | 0 |
| g08 | SA | 2 | 1 | 1 | 0 |
| g09 | S | 2 | 2 | 0 | 0 |
| g09 | P | 2 | 2 | 0 | 0 |
| g09 | SA | 2 | 2 | 0 | 0 |
| g10 | S | 2 | 2 | 0 | 0 |
| g10 | P | 2 | 2 | 0 | 0 |
| g10 | SA | 2 | 2 | 0 | 0 |
| g11 | S | 2 | 2 | 0 | 0 |
| g11 | P | 2 | 1 | 1 | 0 |
| g11 | SA | 2 | 1 | 1 | 0 |
| g12 | S | 2 | 2 | 0 | 0 |
| g12 | P | 2 | 2 | 0 | 0 |
| g12 | SA | 2 | 2 | 0 | 0 |
| g13 | S | 2 | 0 | 2 | 0 |
| g13 | P | 2 | 0 | 2 | 0 |
| g13 | SA | 2 | 0 | 2 | 0 |
| g14 | S | 2 | 2 | 0 | 0 |
| g14 | P | 2 | 2 | 0 | 0 |
| g14 | SA | 2 | 2 | 0 | 0 |
| g15 | S | 2 | 0 | 2 | 0 |
| g15 | P | 2 | 0 | 2 | 0 |
| g15 | SA | 2 | 0 | 2 | 0 |
| g16 | S | 2 | 2 | 0 | 0 |
| g16 | P | 2 | 2 | 0 | 0 |
| g16 | SA | 2 | 2 | 0 | 0 |
| g17 | S | 2 | 1 | 0 | 1 |
| g17 | P | 2 | 0 | 2 | 0 |
| g17 | SA | 2 | 1 | 1 | 0 |
| g18 | S | 2 | 1 | 1 | 0 |
| g18 | P | 2 | 2 | 0 | 0 |
| g18 | SA | 2 | 1 | 1 | 0 |
| g19 | S | 2 | 0 | 2 | 0 |
| g19 | P | 2 | 0 | 2 | 0 |
| g19 | SA | 2 | 1 | 1 | 0 |
| g20 | S | 2 | 2 | 0 | 0 |
| g20 | P | 2 | 1 | 1 | 0 |
| g20 | SA | 2 | 2 | 0 | 0 |
| g21 | S | 2 | 1 | 1 | 0 |
| g21 | P | 2 | 0 | 2 | 0 |
| g21 | SA | 2 | 0 | 2 | 0 |
| g22 | S | 2 | 1 | 0 | 1 |
| g22 | P | 2 | 2 | 0 | 0 |
| g22 | SA | 2 | 2 | 0 | 0 |
| g23 | S | 2 | 1 | 0 | 1 |
| g23 | P | 2 | 1 | 1 | 0 |
| g23 | SA | 2 | 1 | 0 | 1 |
| g24 | S | 2 | 0 | 2 | 0 |
| g24 | P | 2 | 0 | 2 | 0 |
| g24 | SA | 2 | 0 | 2 | 0 |

## 新关键约束失败

| 位置 | 条款 | 原通过条件 | SA状态 |
|---|---|---|---|
| rcwp2v1-g05:b | C2 | P | fail |
| rcwp2v1-g24:b | C1 | P | fail |

完整T/F/A/C/U配对状态矩阵见 `tables/paired_transitions.csv`；全部C逐条状态见 `data/critical_constraints.csv`。
