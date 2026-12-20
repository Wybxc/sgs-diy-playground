# 策略对照开发实验：mixed-roster-cognition-completion-blocked-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 场景块：64 个独立合法身份/座次/阵容块；种子：1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial.4#fb24fd9d950a2c143c2b4616f41488e8c5bb4b0e86a4077d3c22e8e4ae109512`
- 研究问题：mixed-roster-other-seat-cognition-completion — 在固定四曹操四董卓混合阵容与预定义合法身份/座次块中，保持焦点座位公共认知环境完整，仅为其余七席补全两位作者发布的公开认知启发式时，焦点座位终局宣胜概率是否变化？
- 处理因子：`other_seat_authored_public_cognition`；主指标：`focus_seat_win`；配对键：`block_id+seed`；分析单位：independent scenario block with one predeclared focus-seat outcome
- 纳入规则：所有预定义场景块均纳入状态、终局概率与最坏/最好界；主配对估计仅使用两臂均为可分类非平局正常终局的块。每个块为独立分析单位，不把同局八个座位当独立样本；另按焦点身份与焦点武将分层描述。
- 随机机制：independent SeededChanceOracle per game seeded from its block seed；共同随机数耦合：False；同一块配对共享身份/座次/阵容/种子与预算，但不保证不同决策后的随机路径一致。

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| other_seats_without_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18, belief-structured@8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 7330/0 | 0.425 | 0.575 | {'baseline_nullify_decline': 364, 'no_cognitive_contribution': 3851} | 0.000 | {} |
| other_seats_full_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 7851/0 | 0.423 | 0.577 | {'baseline_nullify_decline': 391, 'no_cognitive_contribution': 4136} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `other_seats_without_authored_cognition`

- 已关联 telemetry/轨迹决策：7330/7330；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 2008 | 1176/32.749 | 结束出牌×832；使用「紫骍」♦K×48；使用「藤甲」♠2×48 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 700 | 700/13.107 | 使用「过河拆桥」♣3 → 曹操×11；谋刺：将「的卢」♣5当【杀】使用 → 董卓×11；使用「杀」♠9 → 曹操×9 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 500 | 500/10.098 | 使用「顺手牵羊」♠3 → 曹操×10；使用「顺手牵羊」♠J → 曹操×9；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×8 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 424 | 212/0.000 | 是×212；董卓的藤甲×24；董卓的八卦阵×18 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 413 | 413/13.111 | 使用「杀」♠9 → 董卓×8；使用「决斗」♠A → 曹操×6；使用「杀」♣10 → 董卓×6 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 364 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 278 | 74/0.000 | 打出「闪」♦J×40；打出「闪」♦7×27；打出「闪」♦10×26 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 243 | 206/6.748 | 「杀」♠10×6；「仁王盾」♣2×5；「无懈可击」♠K×5 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 239 | 4/0.000 | 使用「无懈可击」♥A×15；使用「无懈可击」♠K×12；使用「无懈可击」♠J×11 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 232 | 90/0.000 | 打出「杀」♠8×14；打出「雷杀」♣7×13；打出「杀」♣10×12 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `33`，玩家 1，decision `1`，seq `222`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「火杀」♥4 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 106 / 次优 106，边际 0（比较 14 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `41`，玩家 1，decision `1`，seq `222`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「杀」♣6 → 董卓」；来源 `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 6 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零。

### `other_seats_full_authored_cognition`

- 已关联 telemetry/轨迹决策：7851/7851；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 2191 | 1272/33.196 | 结束出牌×919；使用「紫骍」♦K×52；使用「的卢」♣5×49 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 581 | 581/13.398 | 使用「过河拆桥」♣3 → 曹操×12；谋刺：将「的卢」♣5当【杀】使用 → 董卓×12；使用「乐不思蜀」♣6 → 曹操×8 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 446 | 223/0.000 | 是×223；董卓的藤甲×25；董卓的八卦阵×22 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 391 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 309 | 309/11.605 | 使用「杀」♣J → 曹操×6；使用「火攻」♥2 → 曹操×5；使用「火攻」♦Q → 曹操×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 300 | 300/9.687 | 使用「顺手牵羊」♠J → 曹操×8；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×8；使用「决斗」♦A → 曹操×6 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 290 | 69/0.000 | 打出「闪」♦J×44；打出「闪」♦7×31；打出「闪」♦2×28 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 263 | 222/6.734 | 「杀」♠10×8；「仁王盾」♣2×5；「无懈可击」♠K×5 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 242 | 5/0.000 | 使用「无懈可击」♥A×15；使用「无懈可击」♠J×12；使用「无懈可击」♠K×12 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 234 | 97/0.000 | 打出「杀」♠8×13；打出「雷杀」♣7×13；打出「杀」♠9×12 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `33`，玩家 1，decision `1`，seq `222`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「火杀」♥4 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 106 / 次优 106，边际 0（比较 14 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `41`，玩家 1，decision `1`，seq `222`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「杀」♣6 → 董卓」；来源 `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 6 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| other_seats_without_authored_cognition | development-terminal:identity_victory=64 | 无 capped |
| other_seats_full_authored_cognition | development-terminal:identity_victory=64 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；主指标推断见下方块级配对分析。

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `other_seats_without_authored_cognition` 的边际胜率基线：242/512 = 0.473。
- `other_seats_full_authored_cognition` 的边际胜率基线：242/512 = 0.473。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| other_seats_without_authored_cognition | role | lord | 8 | 64 | 0.125 | -0.348 | 0.065–0.228 | 0 |
| other_seats_without_authored_cognition | role | loyalist | 16 | 128 | 0.125 | -0.348 | 0.078–0.193 | 0 |
| other_seats_without_authored_cognition | role | rebel | 216 | 256 | 0.844 | +0.371 | 0.794–0.883 | 0 |
| other_seats_without_authored_cognition | role | renegade | 2 | 64 | 0.031 | -0.441 | 0.009–0.107 | 0 |
| other_seats_without_authored_cognition | seat | 1 | 8 | 64 | 0.125 | -0.348 | 0.065–0.228 | 0 |
| other_seats_without_authored_cognition | seat | 2 | 28 | 64 | 0.438 | -0.035 | 0.323–0.559 | 0 |
| other_seats_without_authored_cognition | seat | 3 | 24 | 64 | 0.375 | -0.098 | 0.267–0.497 | 0 |
| other_seats_without_authored_cognition | seat | 4 | 31 | 64 | 0.484 | +0.012 | 0.366–0.604 | 0 |
| other_seats_without_authored_cognition | seat | 5 | 36 | 64 | 0.562 | +0.090 | 0.441–0.677 | 0 |
| other_seats_without_authored_cognition | seat | 6 | 41 | 64 | 0.641 | +0.168 | 0.518–0.747 | 0 |
| other_seats_without_authored_cognition | seat | 7 | 42 | 64 | 0.656 | +0.184 | 0.534–0.761 | 0 |
| other_seats_without_authored_cognition | seat | 8 | 32 | 64 | 0.500 | +0.027 | 0.381–0.619 | 0 |
| other_seats_without_authored_cognition | general | 曹操 | 108 | 256 | 0.422 | -0.051 | 0.363–0.483 | 0 |
| other_seats_without_authored_cognition | general | 董卓 | 134 | 256 | 0.523 | +0.051 | 0.462–0.584 | 0 |
| other_seats_full_authored_cognition | role | lord | 11 | 64 | 0.172 | -0.301 | 0.099–0.282 | 0 |
| other_seats_full_authored_cognition | role | loyalist | 22 | 128 | 0.172 | -0.301 | 0.116–0.247 | 0 |
| other_seats_full_authored_cognition | role | rebel | 208 | 256 | 0.812 | +0.340 | 0.760–0.856 | 0 |
| other_seats_full_authored_cognition | role | renegade | 1 | 64 | 0.016 | -0.457 | 0.003–0.083 | 0 |
| other_seats_full_authored_cognition | seat | 1 | 11 | 64 | 0.172 | -0.301 | 0.099–0.282 | 0 |
| other_seats_full_authored_cognition | seat | 2 | 31 | 64 | 0.484 | +0.012 | 0.366–0.604 | 0 |
| other_seats_full_authored_cognition | seat | 3 | 28 | 64 | 0.438 | -0.035 | 0.323–0.559 | 0 |
| other_seats_full_authored_cognition | seat | 4 | 30 | 64 | 0.469 | -0.004 | 0.352–0.589 | 0 |
| other_seats_full_authored_cognition | seat | 5 | 31 | 64 | 0.484 | +0.012 | 0.366–0.604 | 0 |
| other_seats_full_authored_cognition | seat | 6 | 38 | 64 | 0.594 | +0.121 | 0.471–0.705 | 0 |
| other_seats_full_authored_cognition | seat | 7 | 41 | 64 | 0.641 | +0.168 | 0.518–0.747 | 0 |
| other_seats_full_authored_cognition | seat | 8 | 32 | 64 | 0.500 | +0.027 | 0.381–0.619 | 0 |
| other_seats_full_authored_cognition | general | 曹操 | 113 | 256 | 0.441 | -0.031 | 0.382–0.503 | 0 |
| other_seats_full_authored_cognition | general | 董卓 | 129 | 256 | 0.504 | +0.031 | 0.443–0.565 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 530 | 530 | 3067 | 523 | 523/504/19 |
| other_seats_full_authored_cognition | 0 | 556 | 556 | 3160 | 556 | 556/533/23 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| other_seats_full_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `other_seats_without_authored_cognition`：平均阶段/回合/行动 84.984/14.734/52.766；牌移动 14673，摸牌 4277，其他目标选择 2819，响应接受率 0.509，平均决策 114.531，平均嵌套 resolution 深度 6.531。
- `other_seats_full_authored_cognition`：平均阶段/回合/行动 93.438/16.172/56.359；牌移动 15642，摸牌 4522，其他目标选择 2969，响应接受率 0.504，平均决策 122.672，平均嵌套 resolution 深度 6.453。
- 未指定基线，无配对差异。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `other_seats_without_authored_cognition` | `other_seats_full_authored_cognition` | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | 59/64 | 230 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 场景块主指标配对分析

> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，最坏/最好界覆盖全部计划块并只用于截断敏感性。

### `other_seats_without_authored_cognition` → `other_seats_full_authored_cognition`

- 计划块 64；完整主指标配对 64；平局块 0；capped 块 0；失败块 0；缺失/截断/失败敏感性块 0。
- 正常终局概率（以全部计划块为分母）：基线 64/64=1.000，处理 64/64=1.000；状态分布：基线 {'development-terminal': 64}，处理 {'development-terminal': 64}。
- 完整配对中，基线焦点座位胜 32，处理胜 31；处理独胜块 2，基线独胜块 3，同结果块 59。
- 平均配对差（处理 - 基线）：-0.016；块级 bootstrap 95% 区间 -0.078 至 +0.047；全部计划块最坏/最好界 -0.016 至 -0.016 （bootstrap seed 6122742092084516742，2000 次）。

| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | bootstrap 95% |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 焦点身份 | lord | 8 | 8 | 1 | 0 | -0.125 | -0.375 至 +0.000 |
| 焦点身份 | loyalist | 16 | 16 | 2 | 4 | +0.125 | +0.000 至 +0.312 |
| 焦点身份 | rebel | 32 | 32 | 28 | 26 | -0.062 | -0.156 至 +0.000 |
| 焦点身份 | renegade | 8 | 8 | 1 | 1 | +0.000 | +0.000 至 +0.000 |
| 焦点武将 | 曹操 | 32 | 32 | 14 | 15 | +0.031 | -0.062 至 +0.125 |
| 焦点武将 | 董卓 | 32 | 32 | 18 | 16 | -0.062 | -0.156 至 +0.000 |

| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |
| --- | ---: | --- | --- | --- | ---: |
| `mixed-cognition-01-seed-1` | 1 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-02-seed-2` | 2 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-03-seed-3` | 3 | 3/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-04-seed-4` | 4 | 4/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-05-seed-5` | 5 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-06-seed-6` | 6 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-07-seed-7` | 7 | 7/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-08-seed-8` | 8 | 8/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-09-seed-9` | 9 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-10-seed-10` | 10 | 2/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-11-seed-11` | 11 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-12-seed-12` | 12 | 4/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-13-seed-13` | 13 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-14-seed-14` | 14 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-15-seed-15` | 15 | 7/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-16-seed-16` | 16 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-17-seed-17` | 17 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-18-seed-18` | 18 | 2/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-19-seed-19` | 19 | 3/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-20-seed-20` | 20 | 4/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-21-seed-21` | 21 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-22-seed-22` | 22 | 6/renegade/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-23-seed-23` | 23 | 7/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-24-seed-24` | 24 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-25-seed-25` | 25 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-26-seed-26` | 26 | 2/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-27-seed-27` | 27 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-28-seed-28` | 28 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-29-seed-29` | 29 | 5/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-30-seed-30` | 30 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-31-seed-31` | 31 | 7/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-32-seed-32` | 32 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-33-seed-33` | 33 | 1/lord/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-34-seed-34` | 34 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-35-seed-35` | 35 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-36-seed-36` | 36 | 4/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-37-seed-37` | 37 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-38-seed-38` | 38 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-39-seed-39` | 39 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-40-seed-40` | 40 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-41-seed-41` | 41 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-42-seed-42` | 42 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-43-seed-43` | 43 | 3/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-44-seed-44` | 44 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-45-seed-45` | 45 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-46-seed-46` | 46 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-47-seed-47` | 47 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-48-seed-48` | 48 | 8/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-49-seed-49` | 49 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-50-seed-50` | 50 | 2/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-51-seed-51` | 51 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-52-seed-52` | 52 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-53-seed-53` | 53 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-54-seed-54` | 54 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-55-seed-55` | 55 | 7/rebel/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-56-seed-56` | 56 | 8/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-57-seed-57` | 57 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-58-seed-58` | 58 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-59-seed-59` | 59 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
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
