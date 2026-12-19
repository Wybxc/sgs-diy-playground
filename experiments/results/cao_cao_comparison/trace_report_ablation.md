# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 状态分布：{'capped': 5, 'development-terminal': 3}
- 规则/内容版本：diy.user-design.cao-cao-ablation==ablation-no-skills#11be89222d0550cbad1177208e558eadf12754914c720914cc96efba4e5a8171;bahamut-2018.3-16;development-not-admitted
- 已分析（正常终局+capped）：8；失败：0

## 身份与座次胜率（仅正常终局；Wilson 95%）

| 分层 | 键 | 胜场 | 终局样本 | 胜率 | 95% 区间 | capped 排除 |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| 身份 | lord | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 身份 | loyalist | 0 | 6 | 0.000 | 0.000–0.390 | 10 |
| 身份 | rebel | 12 | 12 | 1.000 | 0.758–1.000 | 20 |
| 身份 | renegade | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 座次 | 1 | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 座次 | 2 | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 座次 | 3 | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 座次 | 4 | 3 | 3 | 1.000 | 0.439–1.000 | 5 |
| 座次 | 5 | 3 | 3 | 1.000 | 0.439–1.000 | 5 |
| 座次 | 6 | 3 | 3 | 1.000 | 0.439–1.000 | 5 |
| 座次 | 7 | 3 | 3 | 1.000 | 0.439–1.000 | 5 |
| 座次 | 8 | 0 | 3 | 0.000 | 0.000–0.561 | 5 |
| 武将/实例 | 曹操 | 12 | 24 | 0.500 | 0.314–0.686 | 40 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：0；转化决策：0；转化用牌：0
- committed/completed/failed/declined：0/0/0/0
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_recovered': 0}；规则效果：{'applied': 0, 'revoked': 0, 'active_at_end': 0}
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

## 资源流与生存代理

- 牌移动总数：2499；洗牌回收移动：0
- 摸牌：723 张 / 294 次事件，各座次：{'1': 128, '2': 68, '3': 84, '4': 106, '5': 81, '6': 89, '7': 74, '8': 93}
- 伤害制造：{'1': 31, '2': 16, '3': 23, '4': 16, '5': 15, '6': 22, '7': 14, '8': 37}；承受：{'1': 18, '2': 35, '3': 29, '4': 24, '5': 20, '6': 26, '7': 26, '8': 16}；治疗：{'1': 6, '2': 14, '3': 10, '4': 8, '5': 5, '6': 9, '7': 7, '8': 7}
- 体力/上限净变化：{'1': -7, '2': -21, '3': -19, '4': -15, '5': -12, '6': -14, '7': -16, '8': -7} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：456
- 各角色被选为目标次数：{'1': 61, '2': 80, '3': 51, '4': 61, '5': 48, '6': 58, '7': 52, '8': 45}
- 目标份额（描述性嘲讽代理）：{'1': 0.1337719298245614, '2': 0.17543859649122806, '3': 0.1118421052631579, '4': 0.1337719298245614, '5': 0.10526315789473684, '6': 0.12719298245614036, '7': 0.11403508771929824, '8': 0.09868421052631579}
- 响应窗口 914；接受 145；放弃/未采用 769；接受率 0.1586433260393873
- 响应分类：{'accepted:dying_rescue': 22, 'accepted:evade': 68, 'accepted:slash_play': 55, 'declined_or_not_taken': 769, 'offered:dying_rescue': 23, 'offered:evade': 87, 'offered:nullify': 861, 'offered:slash_play': 78, 'total_windows': 914}

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 227.75, 'max': 333.0, 'median': 238.0}, 'events': {'mean': 767.5, 'max': 903.0, 'median': 884.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 7.0, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 144.25, 'max': 174.0, 'median': 159.0}, 'records': {'mean': 2082.75, 'max': 2503.0, 'median': 2300.0}, 'resolutions': {'mean': 441.25, 'max': 532.0, 'median': 486.0}, 'rule_effect_records': {'mean': 1.25, 'max': 10.0, 'median': 0.0}, 'state_records': {'mean': 485.0, 'max': 575.0, 'median': 558.0}}
- 墙钟时间：不可用（semantic traces do not record implementation-dependent wall-clock time）
- 异常数量：0

## 限制

- trace-first report does not re-simulate or infer counterfactual marginal returns
- capped runs have censored endpoints and are excluded from win-rate denominators
- failed runs are reported separately and never counted as wins or losses
- target share, alive rates and response rates are descriptive proxies, not design verdicts
- wall-clock time is not present in semantic traces
