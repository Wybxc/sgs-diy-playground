# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算（max_phases/max_actions/max_effects×轨迹数）：192/600/50000×8
- 声明内置策略：{'structured': 8}
- 状态分布：{'capped': 5, 'development-terminal': 3}
- 轨迹声明模式：{'development-not-admitted': 8}
- 规则/内容版本：diy.user-design.cao-cao-ablation==ablation-no-skills#11be89222d0550cbad1177208e558eadf12754914c720914cc96efba4e5a8171;bahamut-2018.3-16;development-not-admitted
- 实现 provenance：{'engine_digests': {'06ac1fdc77d60c076dd9b8b90c92d0556c9048760ddcf006b51178a813be6a6b': 8}, 'standard_rules_digests': {'ae1f2d8cdf26cae08c8471f9e61f5834655c8b23fc9715e42e561f0820c8973f': 8}, 'strategy_runtime_digests': {'cd927b856984bf3dc9ad44decf2612046fa7314750e73cf0fb15cc40971fa2e3': 8}, 'target_deck_digests': {'c174b93baec29442d6e3e86b94e38658ea1367f570e9de696cb4e2a13b93dccf': 8}, 'target_manifest_digests': {'f780ccda658d8f0dd475f9be60581c7c78a2abd22d89ba351e7ec49cfe5e2e79': 8}, 'target_manifest_statuses': {'structure-locked-effects-pending': 8}, 'schema_versions': {'{"observation": "sgs.observation/2", "trace": 11}': 8}}
- 已分析（正常终局+capped）：8；失败：0

## 预算与截断诊断

- 停止原因：{'capped': {'max_phases': 5}, 'development-terminal': {'identity_victory': 3}}
- capped 对局数：5
- 范围：资源、目标、响应与技能漏斗聚合正常终局和 capped 轨迹；失败轨迹单列排除，capped 终局指标仍按删失处理。

| seed | 对局 | stop_reason | 阶段/预算 | 行动/预算 | Effect/预算 | 存活 | 距最后交互阶段 | 最后交互 | 之后决策 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 1 | `cao-cao-mou-ci-development-ablation-1` | max_phases | 192/192 (1.000) | 71/600 (0.118) | None/50000 (不可用) | 4 | 0 | turn 33 `delayed_trick.resolved` seq 2954 | 0 |
| 2 | `cao-cao-mou-ci-development-ablation-2` | max_phases | 192/192 (1.000) | 76/600 (0.127) | None/50000 (不可用) | 7 | 4 | turn 32 `card_committed` seq 2908 | 3 |
| 3 | `cao-cao-mou-ci-development-ablation-3` | max_phases | 192/192 (1.000) | 63/600 (0.105) | None/50000 (不可用) | 6 | 2 | turn 33 `damage.after` seq 2717 | 2 |
| 5 | `cao-cao-mou-ci-development-ablation-5` | max_phases | 192/192 (1.000) | 73/600 (0.122) | None/50000 (不可用) | 2 | 4 | turn 33 `card_committed` seq 2852 | 1 |
| 6 | `cao-cao-mou-ci-development-ablation-6` | max_phases | 192/192 (1.000) | 74/600 (0.123) | None/50000 (不可用) | 2 | 4 | turn 32 `card_committed` seq 2734 | 1 |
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
| 武将/实例 | diy.user_design.cao_cao | 12 | 24 | 0.500 | +0.000 | 0.314–0.686 | 40 | 0 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：0；转化决策：0；转化用牌：0
- committed/completed/failed/declined：0/0/0/0
- 派生比率（描述性，非因果）：触发提交 不可用（requires_uniform_trigger_mode）；主动技被选 不可用（requires_uniform_active_mode）；处理完成 不可用（zero_started）；处理失败 不可用（zero_started）
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_gained': 0, 'health_lost': 0, 'health_recovered': 0, 'max_health_gained': 0, 'max_health_lost': 0}；规则效果：{'applied': 0, 'revoked': 0, 'active_at_end': 0}
- 证据定位：无
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

## 资源流与生存代理

- 牌移动总数：2593；洗牌回收移动：0
- 牌移动来源（按事件行为者）：{'1': 464, '2': 212, '3': 295, '4': 361, '5': 275, '6': 282, '7': 262, '8': 333, 'unattributed': 109}；按原因：{'standard_military.basic/dying rescue settled': 20, 'standard_military.basic/dying-rescue': 20, 'standard_military.basic/play-Evade': 59, 'standard_military.basic/use-Peach': 30, 'standard_military.basic/use-Slash:杀': 109, 'standard_military.basic/use-Slash:火杀': 17, 'standard_military.basic/use-Slash:雷杀': 29, 'standard_military.basic/use-Wine': 22, 'standard_military.delayed/Indulgence placed in judge zone': 13, 'standard_military.delayed/Indulgence settled to discard': 10, 'standard_military.delayed/Lightning moved to next legal judge zone': 29, 'standard_military.delayed/Lightning placed in judge zone': 9, 'standard_military.delayed/Supply-Shortage placed in judge zone': 12, 'standard_military.delayed/Supply-Shortage settled to discard': 11, 'standard_military.delayed/use-Indulgence': 13, 'standard_military.delayed/use-Lightning': 9, 'standard_military.delayed/use-Supply-Shortage': 12, 'standard_military.equipment/Bagua equipped': 5, 'standard_military.equipment/CixiongSwords equipped': 8, 'standard_military.equipment/FangtianHalberd equipped': 6, 'standard_military.equipment/GuDingDao equipped': 7, 'standard_military.equipment/GuanShiAxe equipped': 5, 'standard_military.equipment/IceSword equipped': 8, 'standard_military.equipment/QilinBow equipped': 10, 'standard_military.equipment/QinggangSword equipped': 4, 'standard_military.equipment/QinglongBlade equipped': 5, 'standard_military.equipment/RenwangShield equipped': 7, 'standard_military.equipment/SilverLion equipped': 4, 'standard_military.equipment/VineArmor equipped': 8, 'standard_military.equipment/ZhangbaSnakeSpear equipped': 5, 'standard_military.equipment/ZhugeCrossbow equipped': 8, 'standard_military.equipment/ZhuqueFan equipped': 5, 'standard_military.equipment/defensive_mount equipped': 17, 'standard_military.equipment/offensive_mount equipped': 16, 'standard_military.equipment/replaced-armor': 5, 'standard_military.equipment/replaced-defensive_mount': 2, 'standard_military.equipment/replaced-offensive_mount': 2, 'standard_military.equipment/replaced-weapon': 20, 'standard_military.equipment/use-Bagua': 5, 'standard_military.equipment/use-CixiongSwords': 8, 'standard_military.equipment/use-FangtianHalberd': 6, 'standard_military.equipment/use-GuDingDao': 7, 'standard_military.equipment/use-GuanShiAxe': 5, 'standard_military.equipment/use-IceSword': 8, 'standard_military.equipment/use-QilinBow': 10, 'standard_military.equipment/use-QinggangSword': 4, 'standard_military.equipment/use-QinglongBlade': 5, 'standard_military.equipment/use-RenwangShield': 7, 'standard_military.equipment/use-SilverLion': 4, 'standard_military.equipment/use-VineArmor': 8, 'standard_military.equipment/use-ZhangbaSnakeSpear': 5, 'standard_military.equipment/use-ZhugeCrossbow': 8, 'standard_military.equipment/use-ZhuqueFan': 5, 'standard_military.equipment/use-defensive_mount': 17, 'standard_military.equipment/use-offensive_mount': 16, 'standard_military.identity/lord killed a loyalist; discard all character-area cards': 12, 'standard_military.identity/rebel kill reward': 27, 'standard_military.identity/setup initial hand': 256, 'standard_military.phases/Archery Attack Evade played; settled to discard': 12, 'standard_military.phases/Archery Attack resolved; settled to discard': 4, 'standard_military.phases/Borrow Sword resolved; settled to discard': 9, 'standard_military.phases/Dismantle discards chosen target equipment card': 4, 'standard_military.phases/Dismantle discards chosen target hand card': 13, 'standard_military.phases/Dismantle discards chosen target judge card': 2, 'standard_military.phases/Dismantle resolved; settled to discard': 19, 'standard_military.phases/Duel Slash played; settled to discard': 10, 'standard_military.phases/Duel resolved; settled to discard': 13, 'standard_military.phases/Evade settled to discard': 59, 'standard_military.phases/Fire Attack discarded matching-suit card': 6, 'standard_military.phases/Fire Attack resolved; settled to discard': 13, 'standard_military.phases/Harvest resolved; settled to discard': 10, 'standard_military.phases/Insight resolved; settled to discard': 15, 'standard_military.phases/Iron Chain resolved; settled to discard': 29, 'standard_military.phases/Peach Garden resolved; settled to discard': 5, 'standard_military.phases/Peach recovery settled; card to discard': 30, 'standard_military.phases/Savage Assault Slash played; settled to discard': 45, 'standard_military.phases/Savage Assault resolved; settled to discard': 16, 'standard_military.phases/Slash damage prevented and settled to discard': 1, 'standard_military.phases/Slash damage settled; card to discard': 76, 'standard_military.phases/Slash evaded and settled to discard': 69, 'standard_military.phases/Slash invalidated by armor and settled to discard': 7, 'standard_military.phases/Snatch resolved; settled to discard': 23, 'standard_military.phases/Wine used; next Slash base damage +1': 22, 'standard_military.phases/discard': 62, 'standard_military.phases/draw': 426, 'standard_military.tricks/Borrow-Sword weapon transferred': 9, 'standard_military.tricks/Dismantle-use': 19, 'standard_military.tricks/Harvest gains chosen revealed card': 66, 'standard_military.tricks/Harvest reveals top cards': 66, 'standard_military.tricks/Insight draws two': 30, 'standard_military.tricks/Snatch gains chosen target equipment card': 13, 'standard_military.tricks/Snatch gains chosen target hand card': 9, 'standard_military.tricks/Snatch gains chosen target judge card': 1, 'standard_military.tricks/Snatch-use': 23, 'standard_military.tricks/archery-play-Evade': 12, 'standard_military.tricks/duel-play-Slash': 10, 'standard_military.tricks/savage-play-Slash': 45, 'standard_military.tricks/use-Archery': 4, 'standard_military.tricks/use-Borrow-Sword': 9, 'standard_military.tricks/use-Duel': 13, 'standard_military.tricks/use-Fire-Attack': 13, 'standard_military.tricks/use-Harvest': 10, 'standard_military.tricks/use-Insight': 15, 'standard_military.tricks/use-Iron-Chain': 29, 'standard_military.tricks/use-Peach-Garden': 5, 'standard_military.tricks/use-Savage': 17, 'standard_military.weapon/Ice Sword discards target card': 1, '判定牌进入弃牌堆': 61, '判定：【乐不思蜀】判定': 10, '判定：【兵粮寸断】判定': 11, '判定：【闪电】判定': 34, '判定：八卦阵': 6, '死亡角色弃置手牌、装备区与判定区牌': 48}
- 摸牌：739 张 / 301 次事件，各座次：{'1': 138, '2': 68, '3': 86, '4': 108, '5': 81, '6': 85, '7': 76, '8': 97}；按来源技能：{'unattributed': 739}
- 伤害制造（按来源角色）：{'1': 35, '2': 16, '3': 23, '4': 16, '5': 15, '6': 23, '7': 14, '8': 34}；承受（按目标角色）：{'1': 18, '2': 35, '3': 27, '4': 21, '5': 20, '6': 24, '7': 26, '8': 22}；按来源技能：{'unattributed': 193}；无来源伤害：17
- 治疗恢复（按受益目标）：{'1': 7, '2': 14, '3': 10, '4': 9, '5': 5, '6': 6, '7': 7, '8': 7}；治疗来源（按行为者）：{'1': 9, '2': 6, '3': 5, '4': 12, '5': 6, '6': 5, '7': 7, '8': 15}；按来源技能：{'unattributed': 65}
- 体力/上限净变化：{'1': -6, '2': -21, '3': -17, '4': -12, '5': -12, '6': -16, '7': -16, '8': -13} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：466
- 各角色被选为目标次数：{'1': 64, '2': 80, '3': 51, '4': 66, '5': 49, '6': 56, '7': 51, '8': 49}
- 目标份额（描述性嘲讽代理）：{'1': 0.13733905579399142, '2': 0.17167381974248927, '3': 0.10944206008583691, '4': 0.14163090128755365, '5': 0.10515021459227468, '6': 0.12017167381974249, '7': 0.10944206008583691, '8': 0.10515021459227468}
- 响应窗口 879；接受 146；放弃/未采用 733；接受率 0.16609783845278725
- 响应分类：{'accepted:dying_rescue': 20, 'accepted:evade': 71, 'accepted:slash_play': 55, 'declined_or_not_taken': 733, 'offered:dying_rescue': 21, 'offered:evade': 89, 'offered:nullify': 822, 'offered:slash_play': 78, 'total_windows': 879}
- 各回应者响应统计：1 接受 16/271（接受率 0.05904059040590406）；2 接受 22/80（接受率 0.275）；3 接受 8/74（接受率 0.10810810810810811）；4 接受 26/66（接受率 0.3939393939393939）；5 接受 15/98（接受率 0.15306122448979592）；6 接受 21/81（接受率 0.25925925925925924）；7 接受 15/111（接受率 0.13513513513513514）；8 接受 23/98（接受率 0.23469387755102042）

## 决策参与与拒绝定位

- 决策总数：1788；接受：1788；拒绝：0；接受率：1.0
- 各玩家决策参与：{'1': {'total': 455, 'accepted': 455, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 4, 'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 8, 'standard_military.phases/discard_choice': 10, 'standard_military.play_action': 146, 'standard_military.tricks/dismantle_choice': 3, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 2, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/nullify': 255, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 5, 'standard_military.weapon/hanbing_sword': 1, 'standard_military.weapon/hanbing_sword_choice': 1, 'standard_military.weapon/zhuque_fan': 1}}, '2': {'total': 150, 'accepted': 150, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 1, 'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 11, 'standard_military.phases/discard_choice': 6, 'standard_military.play_action': 49, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 4, 'standard_military.tricks/harvest': 5, 'standard_military.tricks/nullify': 58, 'standard_military.tricks/savage_slash': 3, 'standard_military.tricks/snatch_choice': 2}}, '3': {'total': 189, 'accepted': 189, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/evade': 3, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 93, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 2, 'standard_military.tricks/fire_attack_reveal': 5, 'standard_military.tricks/harvest': 7, 'standard_military.tricks/nullify': 66, 'standard_military.tricks/savage_slash': 3, 'standard_military.tricks/snatch_choice': 3}}, '4': {'total': 201, 'accepted': 201, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 13, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 114, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 9, 'standard_military.tricks/nullify': 40, 'standard_military.tricks/savage_slash': 7, 'standard_military.tricks/snatch_choice': 3}}, '5': {'total': 195, 'accepted': 195, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.armor/bagua': 1, 'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 5, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 77, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 7, 'standard_military.tricks/nullify': 83, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 5}}, '6': {'total': 174, 'accepted': 174, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 10, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 75, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/nullify': 60, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 2}}, '7': {'total': 211, 'accepted': 211, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 3, 'standard_military.phases/discard_choice': 3, 'standard_military.play_action': 80, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 8, 'standard_military.tricks/nullify': 96, 'standard_military.tricks/savage_slash': 7, 'standard_military.tricks/snatch_choice': 2, 'standard_military.weapon/zhuque_fan': 1}}, '8': {'total': 213, 'accepted': 213, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 4, 'standard_military.basic/evade': 6, 'standard_military.phases/discard_choice': 1, 'standard_military.play_action': 98, 'standard_military.tricks/archery_evade': 3, 'standard_military.tricks/dismantle_choice': 4, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/nullify': 75, 'standard_military.tricks/savage_slash': 10, 'standard_military.tricks/snatch_choice': 1}}}
- 拒绝原因：无
- 可见选项规模（合法选择空间代理）：平均 4.136465324384788，最大 83；按上下文见 JSON

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 223.5, 'max': 308.0, 'median': 233.0}, 'events': {'mean': 1186.75, 'max': 1398.0, 'median': 1353.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 7.0, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 147.5, 'max': 174.0, 'median': 160.0}, 'records': {'mean': 2526.875, 'max': 2955.0, 'median': 2760.0}, 'resolution_nodes': {'mean': 227.25, 'max': 272.0, 'median': 247.0}, 'resolutions': {'mean': 454.5, 'max': 544.0, 'median': 494.0}, 'rule_effect_records': {'mean': 1.25, 'max': 10.0, 'median': 0.0}, 'state_records': {'mean': 500.875, 'max': 589.0, 'median': 571.0}}
- 口径：`resolution_nodes` 为无条件记录的语义结算帧（按 `frame_kind` 细分），不受仅观察/空监听技能影响；`events`、`invocations` 和 `records` 为已落迹的调度/轨迹量，稀疏时机仅在存在监听器时派发，跨安装内容比较时须固定仪表口径。
- 墙钟时间：不可用（semantic traces do not record implementation-dependent wall-clock time）
- 异常数量：0

## 限制

- trace-first report does not re-simulate or infer counterfactual marginal returns
- capped runs have censored endpoints and are excluded from win-rate denominators
- failed runs are reported separately and never counted as wins or losses
- target share, alive rates and response rates are descriptive proxies, not design verdicts
- recorded events and skill invocations include selectively dispatched sparse windows and no-effect listeners; compare them only under the same installed content/instrumentation, while opened resolution frames are unconditional
- wall-clock time is not present in semantic traces
- formal admission cannot be inferred from trace headers or status labels; non-development declarations remain unverified and are reported as unadmitted
