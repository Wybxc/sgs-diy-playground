# Trace-first 开发分析报告

> 仅基于已保存语义轨迹的只读分析；不重新模拟。开发数据不构成正式准入或强度结论。

## 数据集与状态

- 轨迹数：8
- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算（max_phases/max_actions/max_effects×轨迹数）：192/600/50000×8
- 声明内置策略：{'structured': 8}
- 状态分布：{'development-terminal': 8}
- 轨迹声明模式：{'development-not-admitted': 8}
- 规则/内容版本：diy.user-design.cao-cao==snapshot-2026-12-19-complete.1#1ce5cf7e66212ce74f46315f64a9b0133f526f7685c95cc2074481afa032727f;bahamut-2018.3-16;development-not-admitted
- 实现 provenance：{'engine_digests': {'06ac1fdc77d60c076dd9b8b90c92d0556c9048760ddcf006b51178a813be6a6b': 8}, 'standard_rules_digests': {'ae1f2d8cdf26cae08c8471f9e61f5834655c8b23fc9715e42e561f0820c8973f': 8}, 'strategy_runtime_digests': {'cd927b856984bf3dc9ad44decf2612046fa7314750e73cf0fb15cc40971fa2e3': 8}, 'target_deck_digests': {'c174b93baec29442d6e3e86b94e38658ea1367f570e9de696cb4e2a13b93dccf': 8}, 'target_manifest_digests': {'f780ccda658d8f0dd475f9be60581c7c78a2abd22d89ba351e7ec49cfe5e2e79': 8}, 'target_manifest_statuses': {'structure-locked-effects-pending': 8}, 'schema_versions': {'{"observation": "sgs.observation/2", "trace": 11}': 8}}
- 已分析（正常终局+capped）：8；失败：0

## 预算与截断诊断

- 停止原因：{'development-terminal': {'identity_victory': 8}}
- capped 对局数：0
- 范围：资源、目标、响应与技能漏斗聚合正常终局和 capped 轨迹；失败轨迹单列排除，capped 终局指标仍按删失处理。
- 本批轨迹没有 capped 对局。
- 口径：descriptive cutoff-tail facts only; not a stalled-strategy verdict or a replacement for resolving capped endpoints

## 身份与座次胜率（仅正常终局；Wilson 95%）

- 边际胜率基线：pooled seat-level win rate across decisive terminal runs; each seat in a decisive terminal run contributes one win or loss observation；基线值 0.40625。

| 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | 95% 区间 | capped 排除 | 平局排除 |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| 身份 | lord | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 | 0 |
| 身份 | loyalist | 12 | 16 | 0.750 | +0.344 | 0.505–0.898 | 0 | 0 |
| 身份 | rebel | 8 | 32 | 0.250 | -0.156 | 0.133–0.421 | 0 | 0 |
| 身份 | renegade | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 | 0 |
| 座次 | 1 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 | 0 |
| 座次 | 2 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 | 0 |
| 座次 | 3 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 | 0 |
| 座次 | 4 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 | 0 |
| 座次 | 5 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 | 0 |
| 座次 | 6 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 | 0 |
| 座次 | 7 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 | 0 |
| 座次 | 8 | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 | 0 |
| 武将/实例 | diy.user_design.cao_cao | 26 | 64 | 0.406 | +0.000 | 0.295–0.529 | 0 | 0 |

## 技能漏斗

### `diy.user_design.cao_cao.mou_ci`

- 模式：{'other': 8}；机会定义：无单一总计
- 机会：0；提供决策：149；转化决策：149；转化用牌：101
- committed/completed/failed/declined：0/0/0/0
- 派生比率（描述性，非因果）：触发提交 不可用（requires_uniform_trigger_mode）；主动技被选 不可用（requires_uniform_active_mode）；处理完成 不可用（zero_started）；处理失败 不可用（zero_started）
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_gained': 0, 'health_lost': 0, 'health_recovered': 0, 'max_health_gained': 0, 'max_health_lost': 0}；规则效果：{'applied': 101, 'revoked': 98, 'active_at_end': 3}
- 证据定位：提供 seed=1 seq=217 invocation=None；规则效果 seed=1 seq=223 invocation=None
- 缺失观测：{"skill mode 'other' combines capability kinds; use capability-level observations instead of one total opportunity count": 8}

### `diy.user_design.cao_cao.xian_dao`

- 模式：{'unknown': 8}；机会定义：无单一总计
- 机会：0；提供决策：0；转化决策：0；转化用牌：0
- committed/completed/failed/declined：0/0/0/0
- 派生比率（描述性，非因果）：触发提交 不可用（requires_uniform_trigger_mode）；主动技被选 不可用（requires_uniform_active_mode）；处理完成 不可用（zero_started）；处理失败 不可用（zero_started）
- 直接效果：{'cards_drawn': 0, 'cards_moved_to_discard': 0, 'heal_events': 0, 'health_gained': 0, 'health_lost': 0, 'health_recovered': 0, 'max_health_gained': 0, 'max_health_lost': 0}；规则效果：{'applied': 0, 'revoked': 0, 'active_at_end': 0}
- 证据定位：无
- 缺失观测：{'skill mode was not supplied and could not be inferred': 8}

## 资源流与生存代理

- 牌移动总数：2169；洗牌回收移动：0
- 牌移动来源（按事件行为者）：{'1': 454, '2': 170, '3': 217, '4': 175, '5': 311, '6': 229, '7': 268, '8': 256, 'unattributed': 89}；按原因：{'standard_military.basic/dying rescue settled': 26, 'standard_military.basic/dying-rescue': 26, 'standard_military.basic/play-Evade': 57, 'standard_military.basic/use-Peach': 23, 'standard_military.basic/use-Slash:杀': 180, 'standard_military.basic/use-Slash:火杀': 10, 'standard_military.basic/use-Slash:雷杀': 26, 'standard_military.basic/use-Wine': 18, 'standard_military.delayed/Indulgence placed in judge zone': 15, 'standard_military.delayed/Indulgence settled to discard': 12, 'standard_military.delayed/Lightning moved to next legal judge zone': 14, 'standard_military.delayed/Lightning placed in judge zone': 14, 'standard_military.delayed/Lightning resolved to discard': 2, 'standard_military.delayed/Supply-Shortage placed in judge zone': 8, 'standard_military.delayed/Supply-Shortage settled to discard': 3, 'standard_military.delayed/use-Indulgence': 15, 'standard_military.delayed/use-Lightning': 14, 'standard_military.delayed/use-Supply-Shortage': 8, 'standard_military.identity/lord killed a loyalist; discard all character-area cards': 8, 'standard_military.identity/rebel kill reward': 78, 'standard_military.identity/setup initial hand': 256, 'standard_military.phases/Archery Attack Evade played; settled to discard': 10, 'standard_military.phases/Archery Attack resolved; settled to discard': 5, 'standard_military.phases/Dismantle discards chosen target hand card': 16, 'standard_military.phases/Dismantle discards chosen target judge card': 4, 'standard_military.phases/Dismantle resolved; settled to discard': 20, 'standard_military.phases/Duel Slash played; settled to discard': 4, 'standard_military.phases/Duel resolved; settled to discard': 10, 'standard_military.phases/Evade settled to discard': 57, 'standard_military.phases/Fire Attack discarded matching-suit card': 5, 'standard_military.phases/Fire Attack resolved; settled to discard': 11, 'standard_military.phases/Harvest resolved; settled to discard': 10, 'standard_military.phases/Insight resolved; settled to discard': 16, 'standard_military.phases/Iron Chain resolved; settled to discard': 29, 'standard_military.phases/Peach Garden resolved; settled to discard': 5, 'standard_military.phases/Peach recovery settled; card to discard': 23, 'standard_military.phases/Savage Assault Slash played; settled to discard': 37, 'standard_military.phases/Savage Assault resolved; settled to discard': 16, 'standard_military.phases/Slash damage settled; card to discard': 152, 'standard_military.phases/Slash evaded and settled to discard': 57, 'standard_military.phases/Snatch resolved; settled to discard': 21, 'standard_military.phases/Wine used; next Slash base damage +1': 18, 'standard_military.phases/discard': 59, 'standard_military.phases/draw': 316, 'standard_military.tricks/Dismantle-use': 20, 'standard_military.tricks/Harvest gains chosen revealed card': 43, 'standard_military.tricks/Harvest reveals top cards': 43, 'standard_military.tricks/Insight draws two': 32, 'standard_military.tricks/Snatch gains chosen target hand card': 16, 'standard_military.tricks/Snatch gains chosen target judge card': 5, 'standard_military.tricks/Snatch-use': 21, 'standard_military.tricks/archery-play-Evade': 10, 'standard_military.tricks/duel-play-Slash': 4, 'standard_military.tricks/savage-play-Slash': 37, 'standard_military.tricks/use-Archery': 5, 'standard_military.tricks/use-Duel': 10, 'standard_military.tricks/use-Fire-Attack': 11, 'standard_military.tricks/use-Harvest': 10, 'standard_military.tricks/use-Insight': 16, 'standard_military.tricks/use-Iron-Chain': 29, 'standard_military.tricks/use-Peach-Garden': 5, 'standard_military.tricks/use-Savage': 16, '判定牌进入弃牌堆': 33, '判定：【乐不思蜀】判定': 12, '判定：【兵粮寸断】判定': 3, '判定：【闪电】判定': 18, '死亡角色弃置手牌、装备区与判定区牌': 56}
- 摸牌：682 张 / 264 次事件，各座次：{'1': 146, '2': 64, '3': 78, '4': 57, '5': 102, '6': 77, '7': 76, '8': 82}；按来源技能：{'unattributed': 682}
- 伤害制造（按来源角色）：{'1': 48, '2': 16, '3': 33, '4': 15, '5': 37, '6': 17, '7': 22, '8': 26}；承受（按目标角色）：{'1': 21, '2': 30, '3': 29, '4': 29, '5': 29, '6': 33, '7': 28, '8': 26}；按来源技能：{'unattributed': 225}；无来源伤害：11
- 治疗恢复（按受益目标）：{'1': 9, '2': 9, '3': 8, '4': 5, '5': 6, '6': 10, '7': 6, '8': 7}；治疗来源（按行为者）：{'1': 11, '2': 5, '3': 5, '4': 6, '5': 10, '6': 11, '7': 7, '8': 5}；按来源技能：{'unattributed': 60}
- 体力/上限净变化：{'1': -8, '2': -21, '3': -21, '4': -24, '5': -22, '6': -24, '7': -23, '8': -22} / {'1': 8}

## 目标选择、响应与嘲讽代理

- 非自身目标选择总数：449
- 各角色被选为目标次数：{'1': 53, '2': 49, '3': 58, '4': 50, '5': 60, '6': 58, '7': 56, '8': 65}
- 目标份额（描述性嘲讽代理）：{'1': 0.11804008908685969, '2': 0.1091314031180401, '3': 0.1291759465478842, '4': 0.111358574610245, '5': 0.133630289532294, '6': 0.1291759465478842, '7': 0.12472160356347439, '8': 0.1447661469933185}
- 响应窗口 601；接受 134；放弃/未采用 467；接受率 0.22296173044925124
- 响应分类：{'accepted:dying_rescue': 26, 'accepted:evade': 67, 'accepted:slash_play': 41, 'declined_or_not_taken': 467, 'offered:dying_rescue': 28, 'offered:evade': 83, 'offered:nullify': 504, 'offered:slash_play': 62, 'total_windows': 601}
- 各回应者响应统计：1 接受 18/195（接受率 0.09230769230769231）；2 接受 12/35（接受率 0.34285714285714286）；3 接受 10/30（接受率 0.3333333333333333）；4 接受 16/33（接受率 0.48484848484848486）；5 接受 23/122（接受率 0.1885245901639344）；6 接受 14/56（接受率 0.25）；7 接受 19/53（接受率 0.3584905660377358）；8 接受 22/77（接受率 0.2857142857142857）

## 决策参与与拒绝定位

- 决策总数：1320；接受：1320；拒绝：0；接受率：1.0
- 各玩家决策参与：{'1': {'total': 370, 'accepted': 370, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 6, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 148, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 5, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 3, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 10, 'standard_military.tricks/nullify': 177, 'standard_military.tricks/savage_slash': 7, 'standard_military.tricks/snatch_choice': 3}}, '2': {'total': 91, 'accepted': 91, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 7, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 43, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/fire_attack_reveal': 2, 'standard_military.tricks/harvest': 1, 'standard_military.tricks/nullify': 23, 'standard_military.tricks/savage_slash': 2, 'standard_military.tricks/snatch_choice': 2}}, '3': {'total': 109, 'accepted': 109, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 2, 'standard_military.basic/evade': 6, 'standard_military.phases/discard_choice': 2, 'standard_military.play_action': 64, 'standard_military.tricks/dismantle_choice': 1, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/fire_attack_reveal': 4, 'standard_military.tricks/harvest': 4, 'standard_military.tricks/nullify': 20, 'standard_military.tricks/savage_slash': 1, 'standard_military.tricks/snatch_choice': 4}}, '4': {'total': 90, 'accepted': 90, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 7, 'standard_military.phases/discard_choice': 4, 'standard_military.play_action': 43, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/fire_attack_discard': 1, 'standard_military.tricks/harvest': 4, 'standard_military.tricks/nullify': 17, 'standard_military.tricks/savage_slash': 4, 'standard_military.tricks/snatch_choice': 3}}, '5': {'total': 228, 'accepted': 228, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 6, 'standard_military.basic/evade': 8, 'standard_military.phases/discard_choice': 7, 'standard_military.play_action': 87, 'standard_military.tricks/archery_evade': 3, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/duel_slash': 1, 'standard_military.tricks/harvest': 5, 'standard_military.tricks/nullify': 99, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 5}}, '6': {'total': 135, 'accepted': 135, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 5, 'standard_military.phases/discard_choice': 2, 'standard_military.play_action': 67, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 3, 'standard_military.tricks/fire_attack_reveal': 1, 'standard_military.tricks/harvest': 5, 'standard_military.tricks/nullify': 42, 'standard_military.tricks/savage_slash': 5, 'standard_military.tricks/snatch_choice': 1}}, '7': {'total': 137, 'accepted': 137, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 4, 'standard_military.basic/evade': 8, 'standard_military.phases/discard_choice': 5, 'standard_military.play_action': 67, 'standard_military.tricks/archery_evade': 1, 'standard_military.tricks/dismantle_choice': 3, 'standard_military.tricks/harvest': 6, 'standard_military.tricks/nullify': 34, 'standard_military.tricks/savage_slash': 6, 'standard_military.tricks/snatch_choice': 3}}, '8': {'total': 160, 'accepted': 160, 'rejected': 0, 'accept_rate': 1.0, 'by_context': {'standard_military.basic/dying_rescue': 3, 'standard_military.basic/evade': 10, 'standard_military.phases/discard_choice': 7, 'standard_military.play_action': 63, 'standard_military.tricks/archery_evade': 2, 'standard_military.tricks/dismantle_choice': 2, 'standard_military.tricks/fire_attack_reveal': 3, 'standard_military.tricks/harvest': 8, 'standard_military.tricks/nullify': 55, 'standard_military.tricks/savage_slash': 7}}}
- 拒绝原因：无
- 可见选项规模（合法选择空间代理）：平均 4.943181818181818，最大 64；按上下文见 JSON

## 复杂度与异常定位

- 概括：{'chances': {'mean': 160.0, 'max': 160.0, 'median': 160.0}, 'decisions': {'mean': 165.0, 'max': 226.0, 'median': 186.0}, 'events': {'mean': 964.5, 'max': 1267.0, 'median': 1021.0}, 'invocations': {'mean': 0.0, 'max': 0.0, 'median': 0.0}, 'max_resolution_depth': {'mean': 7.0, 'max': 7.0, 'median': 7.0}, 'nested_resolutions': {'mean': 135.5, 'max': 165.0, 'median': 139.0}, 'records': {'mean': 2123.375, 'max': 2711.0, 'median': 2205.0}, 'resolution_nodes': {'mean': 199.0, 'max': 248.0, 'median': 197.0}, 'resolutions': {'mean': 398.0, 'max': 496.0, 'median': 394.0}, 'rule_effect_records': {'mean': 24.875, 'max': 29.0, 'median': 28.0}, 'state_records': {'mean': 411.0, 'max': 540.0, 'median': 429.0}}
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
