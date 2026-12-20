# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算（max_phases/max_actions×轨迹数）：192/600×8
- 声明内置策略：{'structured': 8}
- 状态分布：{'capped': 1, 'development-terminal': 7}
- 轨迹声明模式：{'development-not-admitted': 8}
- 规则/内容版本：diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;bahamut-2018.3-16;development-not-admitted
- 已分析（正常终局+capped）：8；失败：0

## 预算与截断诊断

- 停止原因：{'capped': {'max_phases': 1}, 'development-terminal': {'identity_victory': 7}}
- capped 对局数：1
- 范围：资源、目标、响应与技能漏斗聚合正常终局和 capped 轨迹；失败轨迹单列排除，capped 终局指标仍按删失处理。

| seed | 对局 | stop_reason | 阶段/预算 | 行动/预算 | 存活 | 距最后交互阶段 | 最后交互 | 之后决策 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 4 | `cao-cao-mou-ci-development-design-4` | max_phases | 192/192 (1.000) | 88/600 (0.147) | 2 | 3 | turn 32 `card_committed` seq 2402 | 2 |
- 口径：descriptive cutoff-tail facts only; not a stalled-strategy verdict or a replacement for resolving capped endpoints

## 身份与座次胜率（仅正常终局；Wilson 95%）

- 边际胜率基线：pooled seat-level win rate across decisive terminal runs; each seat in a decisive terminal run contributes one win or loss observation；基线值 0.375。

| 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | 95% 区间 | capped 排除 | 平局排除 |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| 身份 | lord | 4 | 7 | 0.571 | +0.196 | 0.250–0.842 | 1 | 0 |
| 身份 | loyalist | 8 | 14 | 0.571 | +0.196 | 0.326–0.786 | 2 | 0 |
| 身份 | rebel | 8 | 28 | 0.286 | -0.089 | 0.153–0.471 | 4 | 0 |
| 身份 | renegade | 1 | 7 | 0.143 | -0.232 | 0.026–0.513 | 1 | 0 |
| 座次 | 1 | 4 | 7 | 0.571 | +0.196 | 0.250–0.842 | 1 | 0 |
| 座次 | 2 | 4 | 7 | 0.571 | +0.196 | 0.250–0.842 | 1 | 0 |
| 座次 | 3 | 4 | 7 | 0.571 | +0.196 | 0.250–0.842 | 1 | 0 |
| 座次 | 4 | 2 | 7 | 0.286 | -0.089 | 0.082–0.641 | 1 | 0 |
| 座次 | 5 | 2 | 7 | 0.286 | -0.089 | 0.082–0.641 | 1 | 0 |
| 座次 | 6 | 2 | 7 | 0.286 | -0.089 | 0.082–0.641 | 1 | 0 |
| 座次 | 7 | 2 | 7 | 0.286 | -0.089 | 0.082–0.641 | 1 | 0 |
| 座次 | 8 | 1 | 7 | 0.143 | -0.232 | 0.026–0.513 | 1 | 0 |
| 武将/实例 | 曹操 | 21 | 56 | 0.375 | +0.000 | 0.260–0.506 | 8 | 0 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：101；转化决策：101；转化用牌：98
- committed/completed/failed/declined：0/0/0/0
- 派生比率（描述性，非因果）：触发提交 不可用（requires_uniform_trigger_mode）；主动技被选 不可用（requires_uniform_active_mode）；处理完成 不可用（zero_started）；处理失败 不可用（zero_started）
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_recovered': 0}；规则效果：{'applied': 98, 'revoked': 94, 'active_at_end': 4}
- 证据定位：提供 seed=1 seq=236 invocation=None；规则效果 seed=1 seq=241 invocation=None
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

## 资源流与生存代理

- 牌移动总数：2194；洗牌回收移动：0
- 牌移动来源（按事件行为者）：{'1': 491, '2': 147, '3': 208, '4': 146, '5': 370, '6': 243, '7': 243, '8': 259, 'unattributed': 87}；按原因：{'standard_military.basic/dying rescue settled': 19, 'standard_military.basic/dying-rescue': 19, 'standard_military.basic/play-Evade': 48, 'standard_military.basic/use-Peach': 24, 'standard_military.basic/use-Slash:杀': 171, 'standard_military.basic/use-Slash:火杀': 12, 'standard_military.basic/use-Slash:雷杀': 22, 'standard_military.basic/use-Wine': 16, 'standard_military.delayed/Indulgence placed in judge zone': 11, 'standard_military.delayed/Indulgence settled to discard': 5, 'standard_military.delayed/Lightning moved to next legal judge zone': 14, 'standard_military.delayed/Lightning placed in judge zone': 7, 'standard_military.delayed/Supply-Shortage placed in judge zone': 7, 'standard_military.delayed/Supply-Shortage settled to discard': 3, 'standard_military.delayed/use-Indulgence': 11, 'standard_military.delayed/use-Lightning': 7, 'standard_military.delayed/use-Supply-Shortage': 7, 'standard_military.equipment/Bagua equipped': 3, 'standard_military.equipment/CixiongSwords equipped': 7, 'standard_military.equipment/FangtianHalberd equipped': 3, 'standard_military.equipment/GuDingDao equipped': 6, 'standard_military.equipment/GuanShiAxe equipped': 3, 'standard_military.equipment/IceSword equipped': 5, 'standard_military.equipment/QilinBow equipped': 4, 'standard_military.equipment/QinggangSword equipped': 2, 'standard_military.equipment/QinglongBlade equipped': 4, 'standard_military.equipment/RenwangShield equipped': 5, 'standard_military.equipment/SilverLion equipped': 7, 'standard_military.equipment/VineArmor equipped': 7, 'standard_military.equipment/ZhugeCrossbow equipped': 6, 'standard_military.equipment/ZhuqueFan equipped': 5, 'standard_military.equipment/defensive_mount equipped': 14, 'standard_military.equipment/offensive_mount equipped': 17, 'standard_military.equipment/use-Bagua': 3, 'standard_military.equipment/use-CixiongSwords': 7, 'standard_military.equipment/use-FangtianHalberd': 3, 'standard_military.equipment/use-GuDingDao': 6, 'standard_military.equipment/use-GuanShiAxe': 3, 'standard_military.equipment/use-IceSword': 5, 'standard_military.equipment/use-QilinBow': 4, 'standard_military.equipment/use-QinggangSword': 2, 'standard_military.equipment/use-QinglongBlade': 4, 'standard_military.equipment/use-RenwangShield': 5, 'standard_military.equipment/use-SilverLion': 7, 'standard_military.equipment/use-VineArmor': 7, 'standard_military.equipment/use-ZhugeCrossbow': 6, 'standard_military.equipment/use-ZhuqueFan': 5, 'standard_military.equipment/use-defensive_mount': 14, 'standard_military.equipment/use-offensive_mount': 17, 'standard_military.identity/lord killed a loyalist; discard hand and equipment': 7, 'standard_military.identity/rebel kill reward': 81, 'standard_military.identity/setup initial hand': 256, 'standard_military.phases/Archery Attack Evade played; settled to discard': 11, 'standard_military.phases/Archery Attack resolved; settled to discard': 5, 'standard_military.phases/Dismantle discards chosen target hand card': 17, 'standard_military.phases/Dismantle discards chosen target judge card': 3, 'standard_military.phases/Dismantle resolved; settled to discard': 20, 'standard_military.phases/Duel Slash played; settled to discard': 7, 'standard_military.phases/Duel resolved; settled to discard': 10, 'standard_military.phases/Evade settled to discard': 48, 'standard_military.phases/Fire Attack discarded matching-suit card': 5, 'standard_military.phases/Fire Attack resolved; settled to discard': 13, 'standard_military.phases/Harvest resolved; settled to discard': 7, 'standard_military.phases/Insight resolved; settled to discard': 15, 'standard_military.phases/Iron Chain resolved; settled to discard': 26, 'standard_military.phases/Peach Garden resolved; settled to discard': 4, 'standard_military.phases/Peach recovery settled; card to discard': 24, 'standard_military.phases/Savage Assault Slash played; settled to discard': 34, 'standard_military.phases/Savage Assault resolved; settled to discard': 14, 'standard_military.phases/Slash damage settled; card to discard': 150, 'standard_military.phases/Slash evaded and settled to discard': 48, 'standard_military.phases/Snatch resolved; settled to discard': 19, 'standard_military.phases/Wine used; next Slash base damage +1': 16, 'standard_military.phases/discard': 56, 'standard_military.phases/draw': 294, 'standard_military.tricks/Dismantle-use': 20, 'standard_military.tricks/Harvest gains chosen revealed card': 31, 'standard_military.tricks/Harvest reveals top cards': 31, 'standard_military.tricks/Insight draws two': 30, 'standard_military.tricks/Snatch gains chosen target hand card': 19, 'standard_military.tricks/Snatch-use': 19, 'standard_military.tricks/archery-play-Evade': 11, 'standard_military.tricks/duel-play-Slash': 7, 'standard_military.tricks/savage-play-Slash': 34, 'standard_military.tricks/use-Archery': 5, 'standard_military.tricks/use-Duel': 10, 'standard_military.tricks/use-Fire-Attack': 13, 'standard_military.tricks/use-Harvest': 7, 'standard_military.tricks/use-Insight': 15, 'standard_military.tricks/use-Iron-Chain': 26, 'standard_military.tricks/use-Peach-Garden': 4, 'standard_military.tricks/use-Savage': 14, '判定牌进入弃牌堆': 22, '判定：【乐不思蜀】判定': 5, '判定：【兵粮寸断】判定': 3, '判定：【闪电】判定': 14, '死亡角色弃置手牌、装备区与判定区牌': 65}
- 摸牌：661 张 / 253 次事件，各座次：{'1': 151, '2': 53, '3': 66, '4': 48, '5': 109, '6': 79, '7': 71, '8': 84}；按来源技能：{'unattributed': 661}
- 伤害制造（按来源角色）：{'1': 53, '2': 10, '3': 33, '4': 17, '5': 42, '6': 16, '7': 21, '8': 27}；承受（按目标角色）：{'1': 23, '2': 34, '3': 30, '4': 29, '5': 27, '6': 31, '7': 26, '8': 19}；按来源技能：{'unattributed': 219}；无来源伤害：0
- 治疗恢复（按受益目标）：{'1': 10, '2': 10, '3': 6, '4': 7, '5': 7, '6': 8, '7': 5, '8': 2}；治疗来源（按行为者）：{'1': 9, '2': 5, '3': 2, '4': 7, '5': 11, '6': 12, '7': 4, '8': 5}；按来源技能：{'unattributed': 55}
- 体力/上限净变化：{'1': -9, '2': -24, '3': -24, '4': -22, '5': -21, '6': -23, '7': -21, '8': -20} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：423
- 各角色被选为目标次数：{'1': 48, '2': 54, '3': 53, '4': 48, '5': 58, '6': 61, '7': 47, '8': 54}
- 目标份额（描述性嘲讽代理）：{'1': 0.11347517730496454, '2': 0.1276595744680851, '3': 0.12529550827423167, '4': 0.11347517730496454, '5': 0.13711583924349882, '6': 0.14420803782505912, '7': 0.1111111111111111, '8': 0.1276595744680851}
- 响应窗口 558；接受 119；放弃/未采用 439；接受率 0.2132616487455197
- 响应分类：{'accepted:dying_rescue': 19, 'accepted:evade': 59, 'accepted:slash_play': 41, 'declined_or_not_taken': 439, 'offered:dying_rescue': 21, 'offered:evade': 70, 'offered:nullify': 476, 'offered:slash_play': 61, 'total_windows': 558}
- 各回应者响应统计：1 接受 16/215（接受率 0.07441860465116279）；2 接受 12/32（接受率 0.375）；3 接受 7/24（接受率 0.2916666666666667）；4 接受 10/27（接受率 0.37037037037037035）；5 接受 20/99（接受率 0.20202020202020202）；6 接受 20/53（接受率 0.37735849056603776）；7 接受 14/36（接受率 0.3888888888888889）；8 接受 20/72（接受率 0.2777777777777778）

## 决策参与与拒绝定位

- 决策总数：1344；接受：1344；拒绝：0；接受率：1.0
- 各玩家决策参与：{'1': {'total': 414, 'accepted': 414, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 9, 'standard_military.phases/discard_choice': 4, 'standard_military.play_action': 168, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 6, 'standard_military.tricks/fire_attack_discard': 3, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 7, 'standard_military.tricks/iron_chain_choice': 7, 'standard_military.tricks/nullify': 199, 'standard_military.tricks/savage_slash': 4, 'standard_military.tricks/snatch_choice': 3}}, '2': {'total': 78, 'accepted': 78, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 1, 'standard_military.basic/evade': 8, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 32, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 2, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 2, 'standard_military.tricks/harvest': 2, 'standard_military.tricks/iron_chain_choice': 2, 'standard_military.tricks/nullify': 20, 'standard_military.tricks/savage_slash': 1, 'standard_military.tricks/snatch_choice': 1}}, '3': {'total': 107, 'accepted': 107, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/evade': 4, 'standard_military.phases/discard_choice': 3, 'standard_military.play_action': 68, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 2, 'standard_military.tricks/fire_attack_reveal': 4, 'standard_military.tricks/harvest': 2, 'standard_military.tricks/iron_chain_choice': 2, 'standard_military.tricks/nullify': 17, 'standard_military.tricks/savage_slash': 1, 'standard_military.tricks/snatch_choice': 3}}, '4': {'total': 80, 'accepted': 80, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 1, 'standard_military.basic/evade': 4, 'standard_military.phases/discard_choice': 1, 'standard_military.play_action': 42, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 3, 'standard_military.tricks/iron_chain_choice': 1, 'standard_military.tricks/nullify': 17, 'standard_military.tricks/savage_slash': 2, 'standard_military.tricks/snatch_choice': 3}}, '5': {'total': 241, 'accepted': 241, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 7, 'standard_military.basic/evade': 5, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 117, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_reveal': 2, 'standard_military.tricks/harvest': 5, 'standard_military.tricks/iron_chain_choice': 6, 'standard_military.tricks/nullify': 79, 'standard_military.tricks/savage_slash': 6, 'standard_military.tricks/snatch_choice': 4}}, '6': {'total': 130, 'accepted': 130, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 4, 'standard_military.basic/evade': 8, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 63, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/fire_attack_reveal': 2, 'standard_military.tricks/harvest': 4, 'standard_military.tricks/nullify': 33, 'standard_military.tricks/savage_slash': 6, 'standard_military.tricks/snatch_choice': 1}}, '7': {'total': 130, 'accepted': 130, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 1, 'standard_military.basic/evade': 4, 'standard_military.phases/discard_choice': 3, 'standard_military.play_action': 74, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 4, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/harvest': 4, 'standard_military.tricks/iron_chain_choice': 5, 'standard_military.tricks/nullify': 22, 'standard_military.tricks/savage_slash': 6, 'standard_military.tricks/snatch_choice': 3}}, '8': {'total': 164, 'accepted': 164, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 6, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 75, 'standard_military.tricks/archery_evade': 3, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 4, 'standard_military.tricks/iron_chain_choice': 3, 'standard_military.tricks/nullify': 52, 'standard_military.tricks/savage_slash': 8, 'standard_military.tricks/snatch_choice': 1}}}
- 拒绝原因：无
- 可见选项规模（合法选择空间代理）：平均 4.075148809523809，最大 51；按上下文见 JSON

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 168.0, 'max': 237.0, 'median': 170.0}, 'events': {'mean': 650.125, 'max': 961.0, 'median': 616.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 6.625, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 138.375, 'max': 181.0, 'median': 148.0}, 'records': {'mean': 1817.75, 'max': 2439.0, 'median': 1820.0}, 'resolutions': {'mean': 413.0, 'max': 548.0, 'median': 418.0}, 'rule_effect_records': {'mean': 24.0, 'max': 34.0, 'median': 26.0}, 'state_records': {'mean': 402.625, 'max': 574.0, 'median': 386.0}}
- 墙钟时间：不可用（semantic traces do not record implementation-dependent wall-clock time）
- 异常数量：0

## 限制

- trace-first report does not re-simulate or infer counterfactual marginal returns
- capped runs have censored endpoints and are excluded from win-rate denominators
- failed runs are reported separately and never counted as wins or losses
- target share, alive rates and response rates are descriptive proxies, not design verdicts
- wall-clock time is not present in semantic traces
- formal admission cannot be inferred from trace headers or status labels; non-development declarations remain unverified and are reported as unadmitted
