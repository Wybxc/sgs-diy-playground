# 策略对照开发实验：mixed-roster-cognition-completion-blocked-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 场景块：64 个独立合法身份/座次/阵容块；种子：1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial.3#bc76237246e280676a3bd2bb4480a8454913da24666a023a8b8741d555b89921`
- 研究问题：mixed-roster-other-seat-cognition-completion — 在固定四曹操四董卓混合阵容与预定义合法身份/座次块中，保持焦点座位公共认知环境完整，仅为其余七席补全两位作者发布的公开认知启发式时，焦点座位终局宣胜概率是否变化？
- 处理因子：`other_seat_authored_public_cognition`；主指标：`focus_seat_win`；配对键：`block_id+seed`；分析单位：independent scenario block with one predeclared focus-seat outcome
- 纳入规则：所有预定义场景块均纳入状态、终局概率与最坏/最好界；主配对估计仅使用两臂均为可分类非平局正常终局的块。每个块为独立分析单位，不把同局八个座位当独立样本；另按焦点身份与焦点武将分层描述。
- 随机机制：independent SeededChanceOracle per game seeded from its block seed；共同随机数耦合：False；同一块配对共享身份/座次/阵容/种子与预算，但不保证不同决策后的随机路径一致。

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| other_seats_without_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18, belief-structured@8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 6366/0 | 0.485 | 0.515 | {'baseline_nullify_decline': 281, 'no_cognitive_contribution': 2996} | 0.000 | {} |
| other_seats_full_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 6577/0 | 0.480 | 0.520 | {'baseline_nullify_decline': 313, 'no_cognitive_contribution': 3109} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `other_seats_without_authored_cognition`

- 已关联 telemetry/轨迹决策：6366/6366；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 1611 | 991/30.913 | 结束出牌×620；使用「雌雄双股剑」♠2×39；使用「紫骍」♦K×37 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 594 | 594/11.184 | 使用「杀」♠9 → 董卓×10；使用「杀」♠10 → 董卓×9；谋刺：将「方天画戟」♦Q当【杀】使用 → 董卓×9 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 489 | 489/9.771 | 使用「顺手牵羊」♠J → 曹操×9；使用「顺手牵羊」♠3 → 曹操×8；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×8 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 383 | 383/21.384 | 失去1点体力×264；减1点体力上限×119 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 302 | 151/0.000 | 是×151；董卓的藤甲×17；董卓的八卦阵×14 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 298 | 298/12.087 | 使用「兵粮寸断」♠10 → 董卓×6；使用「过河拆桥」♥Q → 董卓×6；使用「桃」♥Q×5 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 281 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 217 | 4/0.000 | 使用「无懈可击」♥A×15；使用「无懈可击」♠J×11；使用「无懈可击」♠K×10 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 211 | 180/7.306 | 「杀」♠10×7；「仁王盾」♣2×5；「无懈可击」♠K×5 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 203 | 203/13.478 | 使用「顺手牵羊」♠4 → 曹操×5；结束出牌×5；使用「无中生有」♥7×4 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `9`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「杀」♣5 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 5 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `41`，玩家 1，decision `1`，seq `222`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「杀」♣6 → 董卓」；来源 `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 105 / 次优 105，边际 0（比较 6 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：6 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计；`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零。

### `other_seats_full_authored_cognition`

- 已关联 telemetry/轨迹决策：6577/6577；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 1676 | 1037/30.979 | 结束出牌×639；使用「的卢」♣5×37；使用「紫骍」♦K×37 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 564 | 564/11.014 | 使用「决斗」♣A → 董卓×10；使用「过河拆桥」♥Q → 董卓×10；使用「杀」♠9 → 董卓×9 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 552 | 552/9.333 | 使用「顺手牵羊」♠3 → 曹操×11；使用「过河拆桥」♣4 → 曹操×9；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×9 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 391 | 389/22.571 | 失去1点体力×279；减1点体力上限×112 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 326 | 163/0.000 | 是×163；董卓的藤甲×19；董卓的八卦阵×13 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 313 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 303 | 303/10.700 | 使用「杀」♣10 → 董卓×7；谋刺：将「青龙偃月刀」♠5当【杀】使用 → 董卓×7；使用「杀」♣9 → 董卓×6 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 238 | 5/0.000 | 使用「无懈可击」♠J×14；使用「无懈可击」♥A×14；使用「无懈可击」♠K×10 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 203 | 174/7.069 | 「杀」♠10×6；「仁王盾」♣2×5；「无懈可击」♠K×5 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 152 | 31/0.000 | 打出「闪」♦J×24；打出「闪」♦7×15；打出「闪」♦8×14 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `232`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「白银狮子」♣A」；来源 无；fallback no_cognitive_contribution；策略评分 选中 65 / 次优 65，边际 0（比较 4 项）。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| other_seats_without_authored_cognition | development-terminal:identity_victory=64 | 无 capped |
| other_seats_full_authored_cognition | development-terminal:identity_victory=64 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；主指标推断见下方块级配对分析。

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `other_seats_without_authored_cognition` 的边际胜率基线：240/512 = 0.469。
- `other_seats_full_authored_cognition` 的边际胜率基线：235/512 = 0.459。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| other_seats_without_authored_cognition | role | lord | 13 | 64 | 0.203 | -0.266 | 0.123–0.317 | 0 |
| other_seats_without_authored_cognition | role | loyalist | 26 | 128 | 0.203 | -0.266 | 0.143–0.281 | 0 |
| other_seats_without_authored_cognition | role | rebel | 200 | 256 | 0.781 | +0.312 | 0.727–0.828 | 0 |
| other_seats_without_authored_cognition | role | renegade | 1 | 64 | 0.016 | -0.453 | 0.003–0.083 | 0 |
| other_seats_without_authored_cognition | seat | 1 | 13 | 64 | 0.203 | -0.266 | 0.123–0.317 | 0 |
| other_seats_without_authored_cognition | seat | 2 | 26 | 64 | 0.406 | -0.062 | 0.295–0.529 | 0 |
| other_seats_without_authored_cognition | seat | 3 | 24 | 64 | 0.375 | -0.094 | 0.267–0.497 | 0 |
| other_seats_without_authored_cognition | seat | 4 | 29 | 64 | 0.453 | -0.016 | 0.337–0.574 | 0 |
| other_seats_without_authored_cognition | seat | 5 | 30 | 64 | 0.469 | +0.000 | 0.352–0.589 | 0 |
| other_seats_without_authored_cognition | seat | 6 | 38 | 64 | 0.594 | +0.125 | 0.471–0.705 | 0 |
| other_seats_without_authored_cognition | seat | 7 | 45 | 64 | 0.703 | +0.234 | 0.582–0.801 | 0 |
| other_seats_without_authored_cognition | seat | 8 | 35 | 64 | 0.547 | +0.078 | 0.426–0.663 | 0 |
| other_seats_without_authored_cognition | general | 曹操 | 117 | 256 | 0.457 | -0.012 | 0.397–0.518 | 0 |
| other_seats_without_authored_cognition | general | 董卓 | 123 | 256 | 0.480 | +0.012 | 0.420–0.542 | 0 |
| other_seats_full_authored_cognition | role | lord | 18 | 64 | 0.281 | -0.178 | 0.186–0.401 | 0 |
| other_seats_full_authored_cognition | role | loyalist | 36 | 128 | 0.281 | -0.178 | 0.211–0.365 | 0 |
| other_seats_full_authored_cognition | role | rebel | 180 | 256 | 0.703 | +0.244 | 0.644–0.756 | 0 |
| other_seats_full_authored_cognition | role | renegade | 1 | 64 | 0.016 | -0.443 | 0.003–0.083 | 0 |
| other_seats_full_authored_cognition | seat | 1 | 18 | 64 | 0.281 | -0.178 | 0.186–0.401 | 0 |
| other_seats_full_authored_cognition | seat | 2 | 23 | 64 | 0.359 | -0.100 | 0.253–0.482 | 0 |
| other_seats_full_authored_cognition | seat | 3 | 20 | 64 | 0.312 | -0.146 | 0.212–0.434 | 0 |
| other_seats_full_authored_cognition | seat | 4 | 24 | 64 | 0.375 | -0.084 | 0.267–0.497 | 0 |
| other_seats_full_authored_cognition | seat | 5 | 30 | 64 | 0.469 | +0.010 | 0.352–0.589 | 0 |
| other_seats_full_authored_cognition | seat | 6 | 38 | 64 | 0.594 | +0.135 | 0.471–0.705 | 0 |
| other_seats_full_authored_cognition | seat | 7 | 46 | 64 | 0.719 | +0.260 | 0.599–0.814 | 0 |
| other_seats_full_authored_cognition | seat | 8 | 36 | 64 | 0.562 | +0.104 | 0.441–0.677 | 0 |
| other_seats_full_authored_cognition | general | 曹操 | 127 | 256 | 0.496 | +0.037 | 0.435–0.557 | 0 |
| other_seats_full_authored_cognition | general | 董卓 | 108 | 256 | 0.422 | -0.037 | 0.363–0.483 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 453 | 453 | 2544 | 441 | 441/414/27 |
| other_seats_full_authored_cognition | 0 | 457 | 457 | 2593 | 457 | 457/428/29 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| other_seats_full_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `other_seats_without_authored_cognition`：平均阶段/回合/行动 64.672/11.281/45.891；牌移动 12716，摸牌 3961，其他目标选择 2486，响应接受率 0.456，平均决策 99.469，平均嵌套 resolution 深度 6.578。
- `other_seats_full_authored_cognition`：平均阶段/回合/行动 66.734/11.641/47.078；牌移动 13010，摸牌 4033，其他目标选择 2514，响应接受率 0.444，平均决策 102.766，平均嵌套 resolution 深度 6.625。
- 未指定基线，无配对差异。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `other_seats_without_authored_cognition` | `other_seats_full_authored_cognition` | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | 52/64 | 76 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 场景块主指标配对分析

> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，最坏/最好界覆盖全部计划块并只用于截断敏感性。

### `other_seats_without_authored_cognition` → `other_seats_full_authored_cognition`

- 计划块 64；完整主指标配对 64；平局块 0；capped 块 0；失败块 0；缺失/截断/失败敏感性块 0。
- 正常终局概率（以全部计划块为分母）：基线 64/64=1.000，处理 64/64=1.000；状态分布：基线 {'development-terminal': 64}，处理 {'development-terminal': 64}。
- 完整配对中，基线焦点座位胜 33，处理胜 32；处理独胜块 5，基线独胜块 6，同结果块 53。
- 平均配对差（处理 - 基线）：-0.016；块级 bootstrap 95% 区间 -0.109 至 +0.078；全部计划块最坏/最好界 -0.016 至 -0.016 （bootstrap seed 6122742092084516742，2000 次）。

| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | bootstrap 95% |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 焦点身份 | lord | 8 | 8 | 3 | 3 | +0.000 | -0.375 至 +0.375 |
| 焦点身份 | loyalist | 16 | 16 | 4 | 5 | +0.062 | -0.125 至 +0.250 |
| 焦点身份 | rebel | 32 | 32 | 26 | 23 | -0.094 | -0.250 至 +0.031 |
| 焦点身份 | renegade | 8 | 8 | 0 | 1 | +0.125 | +0.000 至 +0.375 |
| 焦点武将 | 曹操 | 32 | 32 | 17 | 17 | +0.000 | -0.156 至 +0.156 |
| 焦点武将 | 董卓 | 32 | 32 | 16 | 15 | -0.031 | -0.156 至 +0.094 |

| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |
| --- | ---: | --- | --- | --- | ---: |
| `mixed-cognition-01-seed-1` | 1 | 1/lord/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-02-seed-2` | 2 | 2/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-03-seed-3` | 3 | 3/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-04-seed-4` | 4 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-05-seed-5` | 5 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-06-seed-6` | 6 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-07-seed-7` | 7 | 7/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-08-seed-8` | 8 | 8/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-09-seed-9` | 9 | 1/lord/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-10-seed-10` | 10 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-11-seed-11` | 11 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-12-seed-12` | 12 | 4/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-13-seed-13` | 13 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-14-seed-14` | 14 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-15-seed-15` | 15 | 7/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-16-seed-16` | 16 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-17-seed-17` | 17 | 1/lord/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-18-seed-18` | 18 | 2/rebel/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-19-seed-19` | 19 | 3/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-20-seed-20` | 20 | 4/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-21-seed-21` | 21 | 5/rebel/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-22-seed-22` | 22 | 6/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-23-seed-23` | 23 | 7/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-24-seed-24` | 24 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-25-seed-25` | 25 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-26-seed-26` | 26 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-27-seed-27` | 27 | 3/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-28-seed-28` | 28 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-29-seed-29` | 29 | 5/renegade/董卓 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-30-seed-30` | 30 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-31-seed-31` | 31 | 7/loyalist/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-32-seed-32` | 32 | 8/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-33-seed-33` | 33 | 1/lord/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-34-seed-34` | 34 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-35-seed-35` | 35 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-36-seed-36` | 36 | 4/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-37-seed-37` | 37 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-38-seed-38` | 38 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-39-seed-39` | 39 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-40-seed-40` | 40 | 8/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-41-seed-41` | 41 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-42-seed-42` | 42 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-43-seed-43` | 43 | 3/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-44-seed-44` | 44 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-45-seed-45` | 45 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-46-seed-46` | 46 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-47-seed-47` | 47 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-48-seed-48` | 48 | 8/rebel/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-49-seed-49` | 49 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-50-seed-50` | 50 | 2/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-51-seed-51` | 51 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-52-seed-52` | 52 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-53-seed-53` | 53 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-54-seed-54` | 54 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-55-seed-55` | 55 | 7/rebel/董卓 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-56-seed-56` | 56 | 8/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-57-seed-57` | 57 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-58-seed-58` | 58 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-59-seed-59` | 59 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-60-seed-60` | 60 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-61-seed-61` | 61 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-62-seed-62` | 62 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-63-seed-63` | 63 | 7/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-64-seed-64` | 64 | 8/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |

- 每块的 `game_id`、`trace_path`、实际策略版本、原始主指标理由与 allocation 保留在 JSON 的 `block_primary_analysis.blocks` 中，可回查对应轨迹与 decision/event 定位符。

## 重放验证

- 种子 `1`（场景块 `mixed-cognition-01-seed-1`）：每个变体均从开局真实重执行并逐记录一致：other_seats_without_authored_cognition=True, other_seats_full_authored_cognition=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- scenario blocks are deterministic legal allocations rather than a random sample of all possible roles, seats, rosters and opponents
- paired arms share block id, seed, roles, roster and budget, but the runtime has no common-random-number coupling; a changed decision may alter subsequent draws
- pooled seat/general win rates in trace analysis are descriptive; the primary inference uses one focus-seat outcome per independent scenario block
