# 策略对照开发实验：mixed-roster-cognition-completion-blocked-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 场景块：64 个独立合法身份/座次/阵容块；种子：1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial#facf946cd4dc12e9cb560fd051e084766b89bfcc4f18faed8f54a6528863417d;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial#3e9928bea9150fccc56683dd3730e2b11e1dcfbb09a65179710cf1ca1ae082e1`
- 研究问题：mixed-roster-other-seat-cognition-completion — 在固定四曹操四董卓混合阵容与预定义合法身份/座次块中，保持焦点座位公共认知环境完整，仅为其余七席补全两位作者发布的公开认知启发式时，焦点座位终局宣胜概率是否变化？
- 处理因子：`other_seat_authored_public_cognition`；主指标：`focus_seat_win`；配对键：`block_id+seed`；分析单位：independent scenario block with one predeclared focus-seat outcome
- 纳入规则：所有预定义场景块均纳入状态、终局概率与最坏/最好界；主配对估计仅使用两臂均为可分类非平局正常终局的块。每个块为独立分析单位，不把同局八个座位当独立样本；另按焦点身份与焦点武将分层描述。
- 随机机制：independent SeededChanceOracle per game seeded from its block seed；共同随机数耦合：False；同一块配对共享身份/座次/阵容/种子与预算，但不保证不同决策后的随机路径一致。

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| other_seats_without_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18, belief-structured@8+8@e3b0c44298fc1c14+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 5813/0 | 0.430 | 0.570 | {'baseline_nullify_decline': 257, 'no_cognitive_contribution': 3059} | 0.000 | {} |
| other_seats_full_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 5908/0 | 0.425 | 0.575 | {'baseline_nullify_decline': 279, 'no_cognitive_contribution': 3117} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `other_seats_without_authored_cognition`

- 已关联 telemetry/轨迹决策：5813/5813；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 1444 | 895/30.017 | 结束出牌×549；使用「雌雄双股剑」♠2×36；使用「的卢」♣5×35 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 511 | 511/12.237 | 使用「杀」♠9 → 董卓×10；使用「决斗」♣A → 董卓×7；使用「决斗」♦A → 董卓×7 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 486 | 486/9.802 | 使用「顺手牵羊」♠J → 曹操×9；使用「顺手牵羊」♠3 → 曹操×8；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×8 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | False | 无 | no_cognitive_contribution | 334 | 334/0.000 | 失去1点体力×334 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 260 | 260/12.658 | 使用「过河拆桥」♥Q → 董卓×7；使用「兵粮寸断」♠10 → 董卓×5；使用「杀」♥10 → 曹操×5 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 257 | 0/不可用 | — |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 242 | 121/0.000 | 是×121；董卓的藤甲×15；董卓的的卢×12 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 210 | 4/0.000 | 使用「无懈可击」♥A×15；使用「无懈可击」♠J×10；使用「无懈可击」♠K×10 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 200 | 200/13.565 | 使用「顺手牵羊」♠4 → 曹操×5；结束出牌×5；使用「无中生有」♥7×4 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 198 | 169/7.308 | 「杀」♠10×7；「仁王盾」♣2×5；「无懈可击」♠K×5 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `9`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「杀」♣5 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 5 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `33`，玩家 1，decision `1`，seq `201`，event `18`，invocation `1`；`diy.user_design.dong_zhuo.ru_jing/awaken` 选择「发动入京」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。

### `other_seats_full_authored_cognition`

- 已关联 telemetry/轨迹决策：5908/5908；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 1462 | 919/29.973 | 结束出牌×543；使用「紫骍」♦K×36；使用「雌雄双股剑」♠2×35 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 547 | 547/9.311 | 使用「顺手牵羊」♠3 → 曹操×11；使用「杀」♣9 → 曹操×9；使用「火攻」♥2 → 曹操×9 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 476 | 476/11.284 | 使用「决斗」♣A → 董卓×9；使用「过河拆桥」♥Q → 董卓×9；使用「杀」♠9 → 董卓×8 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | False | 无 | no_cognitive_contribution | 332 | 332/0.000 | 失去1点体力×332 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 279 | 0/不可用 | — |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 272 | 136/0.000 | 是×136；董卓的藤甲×16；董卓的的卢×11 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 263 | 263/10.920 | 谋刺：将「的卢」♣5当【杀】使用 → 董卓×6；使用「乐不思蜀」♣6 → 董卓×5；使用「杀」♣9 → 董卓×5 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 229 | 5/0.000 | 使用「无懈可击」♥A×14；使用「无懈可击」♠J×13；使用「无懈可击」♠K×10 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 185 | 158/7.025 | 「杀」♠10×7；「仁王盾」♣2×5；「无懈可击」♠K×5 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 128 | 29/0.000 | 打出「闪」♦J×19；打出「闪」♥2×13；打出「闪」♦8×13 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `33`，玩家 1，decision `1`，seq `201`，event `18`，invocation `1`；`diy.user_design.dong_zhuo.ru_jing/awaken` 选择「发动入京」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| other_seats_without_authored_cognition | development-terminal:identity_victory=64 | 无 capped |
| other_seats_full_authored_cognition | development-terminal:identity_victory=64 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；主指标推断见下方块级配对分析。

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `other_seats_without_authored_cognition` 的边际胜率基线：234/512 = 0.457。
- `other_seats_full_authored_cognition` 的边际胜率基线：237/512 = 0.463。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| other_seats_without_authored_cognition | role | lord | 16 | 64 | 0.250 | -0.207 | 0.160–0.368 | 0 |
| other_seats_without_authored_cognition | role | loyalist | 32 | 128 | 0.250 | -0.207 | 0.183–0.332 | 0 |
| other_seats_without_authored_cognition | role | rebel | 184 | 256 | 0.719 | +0.262 | 0.661–0.770 | 0 |
| other_seats_without_authored_cognition | role | renegade | 2 | 64 | 0.031 | -0.426 | 0.009–0.107 | 0 |
| other_seats_without_authored_cognition | seat | 1 | 16 | 64 | 0.250 | -0.207 | 0.160–0.368 | 0 |
| other_seats_without_authored_cognition | seat | 2 | 23 | 64 | 0.359 | -0.098 | 0.253–0.482 | 0 |
| other_seats_without_authored_cognition | seat | 3 | 22 | 64 | 0.344 | -0.113 | 0.239–0.466 | 0 |
| other_seats_without_authored_cognition | seat | 4 | 28 | 64 | 0.438 | -0.020 | 0.323–0.559 | 0 |
| other_seats_without_authored_cognition | seat | 5 | 31 | 64 | 0.484 | +0.027 | 0.366–0.604 | 0 |
| other_seats_without_authored_cognition | seat | 6 | 38 | 64 | 0.594 | +0.137 | 0.471–0.705 | 0 |
| other_seats_without_authored_cognition | seat | 7 | 43 | 64 | 0.672 | +0.215 | 0.550–0.774 | 0 |
| other_seats_without_authored_cognition | seat | 8 | 33 | 64 | 0.516 | +0.059 | 0.396–0.634 | 0 |
| other_seats_without_authored_cognition | general | 曹操 | 118 | 256 | 0.461 | +0.004 | 0.401–0.522 | 0 |
| other_seats_without_authored_cognition | general | 董卓 | 116 | 256 | 0.453 | -0.004 | 0.393–0.514 | 0 |
| other_seats_full_authored_cognition | role | lord | 16 | 64 | 0.250 | -0.213 | 0.160–0.368 | 0 |
| other_seats_full_authored_cognition | role | loyalist | 32 | 128 | 0.250 | -0.213 | 0.183–0.332 | 0 |
| other_seats_full_authored_cognition | role | rebel | 188 | 256 | 0.734 | +0.271 | 0.677–0.785 | 0 |
| other_seats_full_authored_cognition | role | renegade | 1 | 64 | 0.016 | -0.447 | 0.003–0.083 | 0 |
| other_seats_full_authored_cognition | seat | 1 | 16 | 64 | 0.250 | -0.213 | 0.160–0.368 | 0 |
| other_seats_full_authored_cognition | seat | 2 | 30 | 64 | 0.469 | +0.006 | 0.352–0.589 | 0 |
| other_seats_full_authored_cognition | seat | 3 | 24 | 64 | 0.375 | -0.088 | 0.267–0.497 | 0 |
| other_seats_full_authored_cognition | seat | 4 | 23 | 64 | 0.359 | -0.104 | 0.253–0.482 | 0 |
| other_seats_full_authored_cognition | seat | 5 | 27 | 64 | 0.422 | -0.041 | 0.309–0.544 | 0 |
| other_seats_full_authored_cognition | seat | 6 | 36 | 64 | 0.562 | +0.100 | 0.441–0.677 | 0 |
| other_seats_full_authored_cognition | seat | 7 | 44 | 64 | 0.688 | +0.225 | 0.566–0.788 | 0 |
| other_seats_full_authored_cognition | seat | 8 | 37 | 64 | 0.578 | +0.115 | 0.456–0.691 | 0 |
| other_seats_full_authored_cognition | general | 曹操 | 125 | 256 | 0.488 | +0.025 | 0.428–0.549 | 0 |
| other_seats_full_authored_cognition | general | 董卓 | 112 | 256 | 0.438 | -0.025 | 0.378–0.499 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 403 | 403 | 2294 | 391 | 391/367/24 |
| other_seats_full_authored_cognition | 0 | 411 | 411 | 2389 | 411 | 411/383/28 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| other_seats_without_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| other_seats_full_authored_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `other_seats_without_authored_cognition`：平均阶段/回合/行动 56.859/9.891/41.859；牌移动 11718，摸牌 3722，其他目标选择 2295，响应接受率 0.444，平均决策 90.828，平均嵌套 resolution 深度 6.484。
- `other_seats_full_authored_cognition`：平均阶段/回合/行动 56.672/9.844/42.250；牌移动 11835，摸牌 3738，其他目标选择 2306，响应接受率 0.442，平均决策 92.312，平均嵌套 resolution 深度 6.578。
- 未指定基线，无配对差异。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `other_seats_without_authored_cognition` | `other_seats_full_authored_cognition` | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | 49/64 | 25 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 场景块主指标配对分析

> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，最坏/最好界覆盖全部计划块并只用于截断敏感性。

### `other_seats_without_authored_cognition` → `other_seats_full_authored_cognition`

- 计划块 64；完整主指标配对 64；平局块 0；capped 块 0；失败块 0；缺失/截断/失败敏感性块 0。
- 正常终局概率（以全部计划块为分母）：基线 64/64=1.000，处理 64/64=1.000；状态分布：基线 {'development-terminal': 64}，处理 {'development-terminal': 64}。
- 完整配对中，基线焦点座位胜 32，处理胜 35；处理独胜块 8，基线独胜块 5，同结果块 51。
- 平均配对差（处理 - 基线）：+0.047；块级 bootstrap 95% 区间 -0.062 至 +0.156；全部计划块最坏/最好界 +0.047 至 +0.047 （bootstrap seed 6122742092084516742，2000 次）。

| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | bootstrap 95% |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 焦点身份 | lord | 8 | 8 | 2 | 3 | +0.125 | -0.250 至 +0.500 |
| 焦点身份 | loyalist | 16 | 16 | 5 | 6 | +0.062 | -0.188 至 +0.312 |
| 焦点身份 | rebel | 32 | 32 | 25 | 26 | +0.031 | -0.094 至 +0.188 |
| 焦点身份 | renegade | 8 | 8 | 0 | 0 | +0.000 | +0.000 至 +0.000 |
| 焦点武将 | 曹操 | 32 | 32 | 16 | 19 | +0.094 | -0.062 至 +0.281 |
| 焦点武将 | 董卓 | 32 | 32 | 16 | 16 | +0.000 | -0.125 至 +0.125 |

| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |
| --- | ---: | --- | --- | --- | ---: |
| `mixed-cognition-01-seed-1` | 1 | 1/lord/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-02-seed-2` | 2 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-03-seed-3` | 3 | 3/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-04-seed-4` | 4 | 4/rebel/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-05-seed-5` | 5 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-06-seed-6` | 6 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-07-seed-7` | 7 | 7/rebel/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-08-seed-8` | 8 | 8/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-09-seed-9` | 9 | 1/lord/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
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
| `mixed-cognition-20-seed-20` | 20 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-21-seed-21` | 21 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-22-seed-22` | 22 | 6/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-23-seed-23` | 23 | 7/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-24-seed-24` | 24 | 8/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-25-seed-25` | 25 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-26-seed-26` | 26 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-27-seed-27` | 27 | 3/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-28-seed-28` | 28 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-29-seed-29` | 29 | 5/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-30-seed-30` | 30 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-31-seed-31` | 31 | 7/loyalist/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-32-seed-32` | 32 | 8/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-33-seed-33` | 33 | 1/lord/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-34-seed-34` | 34 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-35-seed-35` | 35 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-36-seed-36` | 36 | 4/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-37-seed-37` | 37 | 5/loyalist/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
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
| `mixed-cognition-48-seed-48` | 48 | 8/rebel/董卓 | development-terminal/0 | development-terminal/1 | +1.000 |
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
