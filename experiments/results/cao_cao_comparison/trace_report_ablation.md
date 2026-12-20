# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算（max_phases/max_actions×轨迹数）：192/600×8
- 声明内置策略：{'structured': 8}
- 状态分布：{'capped': 5, 'development-terminal': 3}
- 轨迹声明模式：{'development-not-admitted': 8}
- 规则/内容版本：diy.user-design.cao-cao-ablation==ablation-no-skills#11be89222d0550cbad1177208e558eadf12754914c720914cc96efba4e5a8171;bahamut-2018.3-16;development-not-admitted
- 已分析（正常终局+capped）：8；失败：0

## 预算与截断诊断

- 停止原因：{'capped': {'max_phases': 5}, 'development-terminal': {'identity_victory': 3}}
- capped 对局数：5
- 范围：资源、目标、响应与技能漏斗聚合正常终局和 capped 轨迹；失败轨迹单列排除，capped 终局指标仍按删失处理。

| seed | 对局 | stop_reason | 阶段/预算 | 行动/预算 | 存活 | 距最后交互阶段 | 最后交互 | 之后决策 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 1 | `cao-cao-mou-ci-development-ablation-1` | max_phases | 192/192 (1.000) | 63/600 (0.105) | 4 | 2 | turn 33 `damage.after` seq 2417 | 2 |
| 2 | `cao-cao-mou-ci-development-ablation-2` | max_phases | 192/192 (1.000) | 76/600 (0.127) | 7 | 4 | turn 32 `card_committed` seq 2511 | 3 |
| 3 | `cao-cao-mou-ci-development-ablation-3` | max_phases | 192/192 (1.000) | 62/600 (0.103) | 6 | 2 | turn 33 `damage.after` seq 2316 | 2 |
| 5 | `cao-cao-mou-ci-development-ablation-5` | max_phases | 192/192 (1.000) | 73/600 (0.122) | 2 | 4 | turn 33 `card_committed` seq 2443 | 1 |
| 6 | `cao-cao-mou-ci-development-ablation-6` | max_phases | 192/192 (1.000) | 72/600 (0.120) | 3 | 4 | turn 32 `card_committed` seq 2268 | 1 |
- 口径：descriptive cutoff-tail facts only; not a stalled-strategy verdict or a replacement for resolving capped endpoints

## 身份与座次胜率（仅正常终局；Wilson 95%）

- 边际胜率基线：pooled seat-level win rate across decisive terminal runs; each seat in a decisive terminal run contributes one win or loss observation；基线值 0.5。

| 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | 95% 区间 | capped 排除 | 平局排除 |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| 身份 | lord | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 身份 | loyalist | 0 | 6 | 0.000 | -0.500 | 0.000–0.390 | 10 | 0 |
| 身份 | rebel | 12 | 12 | 1.000 | +0.500 | 0.758–1.000 | 20 | 0 |
| 身份 | renegade | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 座次 | 1 | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 座次 | 2 | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 座次 | 3 | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 座次 | 4 | 3 | 3 | 1.000 | +0.500 | 0.439–1.000 | 5 | 0 |
| 座次 | 5 | 3 | 3 | 1.000 | +0.500 | 0.439–1.000 | 5 | 0 |
| 座次 | 6 | 3 | 3 | 1.000 | +0.500 | 0.439–1.000 | 5 | 0 |
| 座次 | 7 | 3 | 3 | 1.000 | +0.500 | 0.439–1.000 | 5 | 0 |
| 座次 | 8 | 0 | 3 | 0.000 | -0.500 | 0.000–0.561 | 5 | 0 |
| 武将/实例 | 曹操 | 12 | 24 | 0.500 | +0.000 | 0.314–0.686 | 40 | 0 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：0；转化决策：0；转化用牌：0
- committed/completed/failed/declined：0/0/0/0
- 派生比率（描述性，非因果）：触发提交 不可用（requires_uniform_trigger_mode）；主动技被选 不可用（requires_uniform_active_mode）；处理完成 不可用（zero_started）；处理失败 不可用（zero_started）
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_recovered': 0}；规则效果：{'applied': 0, 'revoked': 0, 'active_at_end': 0}
- 证据定位：无
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

## 资源流与生存代理

- 牌移动总数：2499；洗牌回收移动：0
- 牌移动来源（按事件行为者）：{'1': 428, '2': 212, '3': 283, '4': 344, '5': 267, '6': 289, '7': 258, '8': 312, 'unattributed': 106}；按原因：{'standard_military.basic/dying rescue settled': 22, 'standard_military.basic/dying-rescue': 22, 'standard_military.basic/play-Evade': 56, 'standard_military.basic/use-Peach': 29, 'standard_military.basic/use-Slash:杀': 93, 'standard_military.basic/use-Slash:火杀': 17, 'standard_military.basic/use-Slash:雷杀': 29, 'standard_military.basic/use-Wine': 20, 'standard_military.delayed/Indulgence placed in judge zone': 13, 'standard_military.delayed/Indulgence settled to discard': 10, 'standard_military.delayed/Lightning moved to next legal judge zone': 26, 'standard_military.delayed/Lightning placed in judge zone': 9, 'standard_military.delayed/Supply-Shortage placed in judge zone': 12, 'standard_military.delayed/Supply-Shortage settled to discard': 11, 'standard_military.delayed/use-Indulgence': 13, 'standard_military.delayed/use-Lightning': 9, 'standard_military.delayed/use-Supply-Shortage': 12, 'standard_military.equipment/Bagua equipped': 3, 'standard_military.equipment/CixiongSwords equipped': 8, 'standard_military.equipment/FangtianHalberd equipped': 7, 'standard_military.equipment/GuDingDao equipped': 7, 'standard_military.equipment/GuanShiAxe equipped': 5, 'standard_military.equipment/IceSword equipped': 8, 'standard_military.equipment/QilinBow equipped': 10, 'standard_military.equipment/QinggangSword equipped': 4, 'standard_military.equipment/QinglongBlade equipped': 5, 'standard_military.equipment/RenwangShield equipped': 7, 'standard_military.equipment/SilverLion equipped': 4, 'standard_military.equipment/VineArmor equipped': 8, 'standard_military.equipment/ZhugeCrossbow equipped': 8, 'standard_military.equipment/ZhuqueFan equipped': 5, 'standard_military.equipment/defensive_mount equipped': 17, 'standard_military.equipment/offensive_mount equipped': 16, 'standard_military.equipment/replaced-armor': 4, 'standard_military.equipment/replaced-defensive_mount': 1, 'standard_military.equipment/replaced-offensive_mount': 2, 'standard_military.equipment/replaced-weapon': 18, 'standard_military.equipment/use-Bagua': 3, 'standard_military.equipment/use-CixiongSwords': 8, 'standard_military.equipment/use-FangtianHalberd': 7, 'standard_military.equipment/use-GuDingDao': 7, 'standard_military.equipment/use-GuanShiAxe': 5, 'standard_military.equipment/use-IceSword': 8, 'standard_military.equipment/use-QilinBow': 10, 'standard_military.equipment/use-QinggangSword': 4, 'standard_military.equipment/use-QinglongBlade': 5, 'standard_military.equipment/use-RenwangShield': 7, 'standard_military.equipment/use-SilverLion': 4, 'standard_military.equipment/use-VineArmor': 8, 'standard_military.equipment/use-ZhugeCrossbow': 8, 'standard_military.equipment/use-ZhuqueFan': 5, 'standard_military.equipment/use-defensive_mount': 17, 'standard_military.equipment/use-offensive_mount': 16, 'standard_military.identity/lord killed a loyalist; discard hand and equipment': 9, 'standard_military.identity/rebel kill reward': 21, 'standard_military.identity/setup initial hand': 256, 'standard_military.phases/Archery Attack Evade played; settled to discard': 12, 'standard_military.phases/Archery Attack resolved; settled to discard': 4, 'standard_military.phases/Borrow Sword resolved; settled to discard': 8, 'standard_military.phases/Dismantle discards chosen target equipment card': 4, 'standard_military.phases/Dismantle discards chosen target hand card': 13, 'standard_military.phases/Dismantle discards chosen target judge card': 2, 'standard_military.phases/Dismantle resolved; settled to discard': 19, 'standard_military.phases/Duel Slash played; settled to discard': 10, 'standard_military.phases/Duel resolved; settled to discard': 13, 'standard_military.phases/Evade settled to discard': 56, 'standard_military.phases/Fire Attack discarded matching-suit card': 6, 'standard_military.phases/Fire Attack resolved; settled to discard': 13, 'standard_military.phases/Harvest resolved; settled to discard': 10, 'standard_military.phases/Insight resolved; settled to discard': 15, 'standard_military.phases/Iron Chain resolved; settled to discard': 30, 'standard_military.phases/Peach Garden resolved; settled to discard': 5, 'standard_military.phases/Peach recovery settled; card to discard': 29, 'standard_military.phases/Savage Assault Slash played; settled to discard': 45, 'standard_military.phases/Savage Assault resolved; settled to discard': 16, 'standard_military.phases/Slash damage prevented and settled to discard': 1, 'standard_military.phases/Slash damage settled; card to discard': 72, 'standard_military.phases/Slash evaded and settled to discard': 60, 'standard_military.phases/Slash invalidated by armor and settled to discard': 5, 'standard_military.phases/Snatch resolved; settled to discard': 20, 'standard_military.phases/Wine used; next Slash base damage +1': 20, 'standard_military.phases/discard': 61, 'standard_military.phases/draw': 416, 'standard_military.tricks/Borrow-Sword weapon transferred': 8, 'standard_military.tricks/Dismantle-use': 19, 'standard_military.tricks/Harvest gains chosen revealed card': 66, 'standard_military.tricks/Harvest reveals top cards': 66, 'standard_military.tricks/Insight draws two': 30, 'standard_military.tricks/Snatch gains chosen target equipment card': 10, 'standard_military.tricks/Snatch gains chosen target hand card': 9, 'standard_military.tricks/Snatch gains chosen target judge card': 1, 'standard_military.tricks/Snatch-use': 20, 'standard_military.tricks/archery-play-Evade': 12, 'standard_military.tricks/duel-play-Slash': 10, 'standard_military.tricks/savage-play-Slash': 45, 'standard_military.tricks/use-Archery': 4, 'standard_military.tricks/use-Borrow-Sword': 8, 'standard_military.tricks/use-Duel': 13, 'standard_military.tricks/use-Fire-Attack': 13, 'standard_military.tricks/use-Harvest': 10, 'standard_military.tricks/use-Insight': 15, 'standard_military.tricks/use-Iron-Chain': 30, 'standard_military.tricks/use-Peach-Garden': 5, 'standard_military.tricks/use-Savage': 18, 'standard_military.weapon/Ice Sword discards target card': 1, '判定牌进入弃牌堆': 57, '判定：【乐不思蜀】判定': 10, '判定：【兵粮寸断】判定': 11, '判定：【闪电】判定': 31, '判定：八卦阵': 5, '死亡角色弃置手牌、装备区与判定区牌': 49}
- 摸牌：723 张 / 294 次事件，各座次：{'1': 128, '2': 68, '3': 84, '4': 106, '5': 81, '6': 89, '7': 74, '8': 93}；按来源技能：{'unattributed': 723}
- 伤害制造（按来源角色）：{'1': 31, '2': 16, '3': 23, '4': 16, '5': 15, '6': 22, '7': 14, '8': 37}；承受（按目标角色）：{'1': 18, '2': 35, '3': 29, '4': 24, '5': 20, '6': 26, '7': 26, '8': 16}；按来源技能：{'unattributed': 194}；无来源伤害：20
- 治疗恢复（按受益目标）：{'1': 6, '2': 14, '3': 10, '4': 8, '5': 5, '6': 9, '7': 7, '8': 7}；治疗来源（按行为者）：{'1': 8, '2': 6, '3': 6, '4': 11, '5': 7, '6': 6, '7': 7, '8': 15}；按来源技能：{'unattributed': 66}
- 体力/上限净变化：{'1': -7, '2': -21, '3': -19, '4': -15, '5': -12, '6': -14, '7': -16, '8': -7} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：456
- 各角色被选为目标次数：{'1': 61, '2': 80, '3': 51, '4': 61, '5': 48, '6': 58, '7': 52, '8': 45}
- 目标份额（描述性嘲讽代理）：{'1': 0.1337719298245614, '2': 0.17543859649122806, '3': 0.1118421052631579, '4': 0.1337719298245614, '5': 0.10526315789473684, '6': 0.12719298245614036, '7': 0.11403508771929824, '8': 0.09868421052631579}
- 响应窗口 914；接受 145；放弃/未采用 769；接受率 0.1586433260393873
- 响应分类：{'accepted:dying_rescue': 22, 'accepted:evade': 68, 'accepted:slash_play': 55, 'declined_or_not_taken': 769, 'offered:dying_rescue': 23, 'offered:evade': 87, 'offered:nullify': 861, 'offered:slash_play': 78, 'total_windows': 914}
- 各回应者响应统计：1 接受 15/282（接受率 0.05319148936170213）；2 接受 22/80（接受率 0.275）；3 接受 9/77（接受率 0.11688311688311688）；4 接受 24/66（接受率 0.36363636363636365）；5 接受 16/114（接受率 0.14035087719298245）；6 接受 21/84（接受率 0.25）；7 接受 15/113（接受率 0.13274336283185842）；8 接受 23/98（接受率 0.23469387755102042）

## 决策参与与拒绝定位

- 决策总数：1822；接受：1822；拒绝：0；接受率：1.0
- 各玩家决策参与：{'1': {'total': 458, 'accepted': 458, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 3, 'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 7, 'standard_military.phases/discard_choice': 10, 'standard_military.play_action': 137, 'standard_military.tricks/dismantle_choice': 3, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 2, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/iron_chain_choice': 4, 'standard_military.tricks/nullify': 267, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 4, 'standard_military.weapon/hanbing_sword': 1, 'standard_military.weapon/hanbing_sword_choice': 1}}, '2': {'total': 155, 'accepted': 155, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 1, 'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 11, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 49, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 4, 'standard_military.tricks/harvest': 5, 'standard_military.tricks/iron_chain_choice': 5, 'standard_military.tricks/nullify': 58, 'standard_military.tricks/savage_slash': 3, 'standard_military.tricks/snatch_choice': 2}}, '3': {'total': 191, 'accepted': 191, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 1, 'standard_military.basic/evade': 3, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 88, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 2, 'standard_military.tricks/fire_attack_reveal': 5, 'standard_military.tricks/harvest': 7, 'standard_military.tricks/iron_chain_choice': 4, 'standard_military.tricks/nullify': 68, 'standard_military.tricks/savage_slash': 3, 'standard_military.tricks/snatch_choice': 3}}, '4': {'total': 202, 'accepted': 202, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 11, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 108, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 9, 'standard_military.tricks/iron_chain_choice': 6, 'standard_military.tricks/nullify': 42, 'standard_military.tricks/savage_slash': 7, 'standard_military.tricks/snatch_choice': 3}}, '5': {'total': 209, 'accepted': 209, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 1, 'standard_military.basic/dying_rescue': 4, 'standard_military.basic/evade': 5, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 74, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 7, 'standard_military.tricks/iron_chain_choice': 1, 'standard_military.tricks/nullify': 98, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 4}}, '6': {'total': 184, 'accepted': 184, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 10, 'standard_military.phases/discard_choice': 4, 'standard_military.play_action': 80, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/iron_chain_choice': 3, 'standard_military.tricks/nullify': 63, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 2}}, '7': {'total': 215, 'accepted': 215, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 3, 'standard_military.phases/discard_choice': 3, 'standard_military.play_action': 78, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 8, 'standard_military.tricks/iron_chain_choice': 4, 'standard_military.tricks/nullify': 98, 'standard_military.tricks/savage_slash': 7, 'standard_military.tricks/snatch_choice': 2, 'standard_military.weapon/zhuque_fan': 1}}, '8': {'total': 208, 'accepted': 208, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 4, 'standard_military.basic/evade': 6, 'standard_military.phases/discard_choice': 1, 'standard_military.play_action': 91, 'standard_military.tricks/archery_evade': 3, 'standard_military.tricks/dismantle_choice': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/iron_chain_choice': 3, 'standard_military.tricks/nullify': 75, 'standard_military.tricks/savage_slash': 10}}}
- 拒绝原因：无
- 可见选项规模（合法选择空间代理）：平均 3.9785949506037324，最大 83；按上下文见 JSON

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 227.75, 'max': 333.0, 'median': 238.0}, 'events': {'mean': 794.75, 'max': 936.0, 'median': 916.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 7.0, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 144.25, 'max': 174.0, 'median': 159.0}, 'records': {'mean': 2110.0, 'max': 2535.0, 'median': 2333.0}, 'resolutions': {'mean': 441.25, 'max': 532.0, 'median': 486.0}, 'rule_effect_records': {'mean': 1.25, 'max': 10.0, 'median': 0.0}, 'state_records': {'mean': 485.0, 'max': 575.0, 'median': 558.0}}
- 墙钟时间：不可用（semantic traces do not record implementation-dependent wall-clock time）
- 异常数量：0

## 限制

- trace-first report does not re-simulate or infer counterfactual marginal returns
- capped runs have censored endpoints and are excluded from win-rate denominators
- failed runs are reported separately and never counted as wins or losses
- target share, alive rates and response rates are descriptive proxies, not design verdicts
- wall-clock time is not present in semantic traces
- formal admission cannot be inferred from trace headers or status labels; non-development declarations remain unverified and are reported as unadmitted
