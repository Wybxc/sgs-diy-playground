# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 状态分布：{'capped': 1, 'development-terminal': 7}
- 规则/内容版本：diy.user-design.cao-cao==snapshot-2026-12-19-partial#facf946cd4dc12e9cb560fd051e084766b89bfcc4f18faed8f54a6528863417d;bahamut-2018.3-16;development-not-admitted
- 已分析（正常终局+capped）：8；失败：0

## 身份与座次胜率（仅正常终局；Wilson 95%）

| 分层 | 键 | 胜场 | 终局样本 | 胜率 | 95% 区间 | capped 排除 |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| 身份 | lord | 4 | 7 | 0.571 | 0.250–0.842 | 1 |
| 身份 | loyalist | 8 | 14 | 0.571 | 0.326–0.786 | 2 |
| 身份 | rebel | 8 | 28 | 0.286 | 0.153–0.471 | 4 |
| 身份 | renegade | 1 | 7 | 0.143 | 0.026–0.513 | 1 |
| 座次 | 1 | 4 | 7 | 0.571 | 0.250–0.842 | 1 |
| 座次 | 2 | 4 | 7 | 0.571 | 0.250–0.842 | 1 |
| 座次 | 3 | 4 | 7 | 0.571 | 0.250–0.842 | 1 |
| 座次 | 4 | 2 | 7 | 0.286 | 0.082–0.641 | 1 |
| 座次 | 5 | 2 | 7 | 0.286 | 0.082–0.641 | 1 |
| 座次 | 6 | 2 | 7 | 0.286 | 0.082–0.641 | 1 |
| 座次 | 7 | 2 | 7 | 0.286 | 0.082–0.641 | 1 |
| 座次 | 8 | 1 | 7 | 0.143 | 0.026–0.513 | 1 |
| 武将/实例 | 曹操 | 21 | 56 | 0.375 | 0.260–0.506 | 8 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：101；转化决策：101；转化用牌：98
- committed/completed/failed/declined：0/0/0/0
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_recovered': 0}；规则效果：{'applied': 98, 'revoked': 94, 'active_at_end': 4}
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

## 资源流与生存代理

- 牌移动总数：2194；洗牌回收移动：0
- 摸牌：661 张 / 253 次事件，各座次：{'1': 151, '2': 53, '3': 66, '4': 48, '5': 109, '6': 79, '7': 71, '8': 84}
- 伤害制造：{'1': 53, '2': 10, '3': 33, '4': 17, '5': 42, '6': 16, '7': 21, '8': 27}；承受：{'1': 23, '2': 34, '3': 30, '4': 29, '5': 27, '6': 31, '7': 26, '8': 19}；治疗：{'1': 10, '2': 10, '3': 6, '4': 7, '5': 7, '6': 8, '7': 5, '8': 2}
- 体力/上限净变化：{'1': -9, '2': -24, '3': -24, '4': -22, '5': -21, '6': -23, '7': -21, '8': -20} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：423
- 各角色被选为目标次数：{'1': 48, '2': 54, '3': 53, '4': 48, '5': 58, '6': 61, '7': 47, '8': 54}
- 目标份额（描述性嘲讽代理）：{'1': 0.11347517730496454, '2': 0.1276595744680851, '3': 0.12529550827423167, '4': 0.11347517730496454, '5': 0.13711583924349882, '6': 0.14420803782505912, '7': 0.1111111111111111, '8': 0.1276595744680851}
- 响应窗口 558；接受 119；放弃/未采用 439；接受率 0.2132616487455197
- 响应分类：{'accepted:dying_rescue': 19, 'accepted:evade': 59, 'accepted:slash_play': 41, 'declined_or_not_taken': 439, 'offered:dying_rescue': 21, 'offered:evade': 70, 'offered:nullify': 476, 'offered:slash_play': 61, 'total_windows': 558}

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 168.0, 'max': 237.0, 'median': 170.0}, 'events': {'mean': 632.375, 'max': 929.0, 'median': 600.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 6.625, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 138.375, 'max': 181.0, 'median': 148.0}, 'records': {'mean': 1800.0, 'max': 2410.0, 'median': 1804.0}, 'resolutions': {'mean': 413.0, 'max': 548.0, 'median': 418.0}, 'rule_effect_records': {'mean': 24.0, 'max': 34.0, 'median': 26.0}, 'state_records': {'mean': 402.625, 'max': 574.0, 'median': 386.0}}
- 墙钟时间：不可用（semantic traces do not record implementation-dependent wall-clock time）
- 异常数量：0

## 限制

- trace-first report does not re-simulate or infer counterfactual marginal returns
- capped runs have censored endpoints and are excluded from win-rate denominators
- failed runs are reported separately and never counted as wins or losses
- target share, alive rates and response rates are descriptive proxies, not design verdicts
- wall-clock time is not present in semantic traces
