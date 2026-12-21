# 策略对照开发实验：cao-cao-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`，`max_effects=50000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-complete.1#1ce5cf7e66212ce74f46315f64a9b0133f526f7685c95cc2074481afa032727f`
- 八席：曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 648/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 1320/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| cognitive_no_cognition | cognitive-structured@8@3f930aed22e05e36+resource:none+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1320/0 | 0.000 | 1.000 | {'baseline_nullify_decline': 467, 'no_cognitive_contribution': 853} | 0.000 | {} |
| cognitive_without_resource | cognitive-structured@8@bc41277f3f55f04a+resource:none+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1185/0 | 0.273 | 0.727 | {'baseline_nullify_decline': 437, 'no_cognitive_contribution': 424} | 0.000 | {} |
| cognitive_with_cognition | cognitive-structured@8@bc41277f3f55f04a+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1080/0 | 0.415 | 0.585 | {'baseline_nullify_decline': 177, 'no_cognitive_contribution': 455} | 0.000 | {} |
| belief_no_behavior | belief-structured@8+8@bc41277f3f55f04a+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:e3b0c44298fc+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 438/0 | 0.532 | 0.468 | {'baseline_nullify_decline': 32, 'no_cognitive_contribution': 173} | 0.000 | {} |
| belief_no_threat | belief-structured@8+8@bc41277f3f55f04a+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:none+identity_weight:18 | 8 | 0 | 0 | 493/0 | 0.521 | 0.479 | {'baseline_nullify_decline': 29, 'no_cognitive_contribution': 207} | 0.000 | {} |
| belief_no_pressure_floor | belief-structured@8+8@bc41277f3f55f04a+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#378c038999e5+identity_weight:18 | 8 | 0 | 0 | 438/0 | 0.527 | 0.473 | {'baseline_nullify_decline': 32, 'no_cognitive_contribution': 175} | 0.000 | {} |
| belief_with_cognition | belief-structured@8+8@bc41277f3f55f04a+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 438/0 | 0.527 | 0.473 | {'baseline_nullify_decline': 32, 'no_cognitive_contribution': 175} | 0.000 | {} |
| recommended_cao_cao_without_cognition | diy.user-design.cao-cao.recommended@6+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:3f930aed22e0 | 8 | 0 | 0 | 441/0 | 0.540 | 0.460 | {'baseline_nullify_decline': 32, 'no_cognitive_contribution': 171} | 0.000 | {} |
| recommended_cao_cao | diy.user-design.cao-cao.recommended@6+8+8@67b29e375656a4dd+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:bc41277f3f55 | 8 | 0 | 0 | 438/0 | 0.527 | 0.473 | {'baseline_nullify_decline': 32, 'no_cognitive_contribution': 175} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `cognitive_no_cognition`

- 已关联 telemetry/轨迹决策：1320/1320；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 582 | 437/14.181 | 结束出牌×145；使用「闪电」♠A×9；使用「杀」♠10 → 曹操×8 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 467 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 57 | 11/0.000 | 打出「闪」♦J×7；打出「闪」♦10×6；打出「闪」♦7×6 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 43 | 33/8.939 | 「杀」♣10×3；「过河拆桥」♥Q×2；「闪」♥K×2 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 37 | 0/不可用 | 「无懈可击」♣Q×3；「借刀杀人」♣K×2；「借刀杀人」♣Q×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 37 | 15/0.000 | 打出「杀」♠9×4；打出「杀」♣J×3；打出「杀」♣4×2 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 26 | 2/0.000 | 使用「桃」♥7×4；使用「桃」♥8×4；使用「桃」♥6×3 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 21 | 18/1.111 | 目标的一张暗置手牌×16；判定区：「闪电」♠A×4；判定区：「闪电」♥Q×1 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 20 | 13/3.077 | 目标的一张暗置手牌×16；判定区：「乐不思蜀」♣6×2；判定区：「兵粮寸断」♠10×1 |
| `standard_military.tricks/fire_attack_reveal` | False | 无 | no_cognitive_contribution | 11 | 8/12.500 | 「丈八蛇矛」♠Q×1；「借刀杀人」♣Q×1；「决斗」♦A×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 无；fallback no_cognitive_contribution；策略评分 选中 96 / 次优 96，边际 0（比较 25 项）。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `6`，seq `267`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution；策略评分 选中 25 / 次优 25，边际 0（比较 4 项）。

### `cognitive_without_resource`

- 已关联 telemetry/轨迹决策：1185/1185；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 437 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3` | 无 | 320 | 320/10.963 | 使用「杀」♠10 → 曹操×7；使用「杀」♠8 → 曹操×7；谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×7 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 186 | 64/17.422 | 结束出牌×122；使用「铁索连环」♠Q×6；使用「闪电」♠A×6 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 42 | 9/0.000 | 打出「闪」♦10×5；打出「闪」♦J×5；打出「闪」♥2×4 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 40 | 31/6.935 | 「杀」♣10×3；「过河拆桥」♥Q×2；「闪」♥K×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 35 | 15/0.000 | 打出「杀」♠9×3；打出「杀」♣J×3；打出「杀」♣4×2 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 31 | 0/不可用 | 「无懈可击」♣Q×4；「无懈可击」♥K×3；「借刀杀人」♣K×2 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 24 | 2/0.000 | 使用「桃」♥7×4；使用「桃」♥8×4；使用「桃」♥6×3 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 19 | 17/0.000 | 目标的一张暗置手牌×16；判定区：「闪电」♠A×2；判定区：「闪电」♥Q×1 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 18 | 12/3.333 | 目标的一张暗置手牌×14；判定区：「乐不思蜀」♣6×2；判定区：「兵粮寸断」♠10×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`；fallback 无；策略评分 选中 105 / 次优 105，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `6`，seq `267`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution；策略评分 选中 25 / 次优 25，边际 0（比较 4 项）。

### `cognitive_with_cognition`

- 已关联 telemetry/轨迹决策：1080/1080；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `sgs.public-resources@2#fc3f178aad40` | 无 | 376 | 376/13.130 | 使用「杀」♠8 → 曹操×8；使用「杀」♠10 → 曹操×7；使用「杀」♣8 → 曹操×7 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 232 | 64/23.906 | 结束出牌×168；使用「闪电」♠A×7；使用「铁索连环」♣Q×6 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 177 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 59 | 12/0.000 | 打出「闪」♦J×8；打出「闪」♦10×6；打出「闪」♦7×6 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 36 | 15/0.000 | 打出「雷杀」♠6×3；打出「雷杀」♣7×3；打出「杀」♠9×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 34 | 28/7.321 | 「无懈可击」♠K×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 31 | 1/0.000 | 使用「无懈可击」♠K×5；使用「无懈可击」♣K×5；使用「无懈可击」♥K×5 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 25 | 4/0.000 | 使用「桃」♥8×4；使用「桃」♥6×3；使用「桃」♥7×3 |
| `standard_military.phases/discard_choice` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 25 | 0/不可用 | 「借刀杀人」♣K×3；「借刀杀人」♣Q×2；「杀」♥10×2 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 18 | 11/5.455 | 目标的一张暗置手牌×14；判定区：「乐不思蜀」♣6×2；判定区：「闪电」♠A×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；策略评分 选中 108 / 次优 108，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`；fallback 无；策略评分 选中 82 / 次优 76，边际 6（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `belief_no_behavior`

- 已关联 telemetry/轨迹决策：438/438；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 133 | 133/9.820 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×5；谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×4；使用「乐不思蜀」♣6 → 曹操×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 73 | 23/16.304 | 结束出牌×50；使用「酒」♣9×5；使用「铁索连环」♣K×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 58 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣Q×4；使用「无懈可击」♣K×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 32 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 28 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 17 | 0/不可用 | 使用「桃」♥6×1；使用「桃」♥7×1 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 16 | 4/0.000 | 打出「闪」♦J×4；打出「闪」♦10×3；打出「闪」♥2×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 12 | 12/19.167 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1；使用「杀」♠7 → 曹操×1 |
| `standard_military.tricks/archery_evade` | False | 无 | no_cognitive_contribution | 8 | 2/0.000 | 打出「闪」♦9×2；打出「闪」♥2×1；打出「闪」♥8×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 88 / 次优 83，边际 5（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。

### `belief_no_threat`

- 已关联 telemetry/轨迹决策：493/493；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 91 | 30/16.167 | 结束出牌×61；使用「酒」♣9×6；使用「铁索连环」♣K×4 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 81 | 81/9.778 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「火攻」♥3 → 曹操×3；谋刺：将「白银狮子」♣A当【杀】使用 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 71 | 71/10.056 | 使用「杀」♠8 → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 53 | 0/不可用 | 使用「无懈可击」♣Q×4；使用「无懈可击」♠K×3；使用「无懈可击」♣K×3 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「雷杀」♣5×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 29 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 23 | 4/0.000 | 打出「闪」♦J×5；打出「闪」♦10×3；打出「闪」♥2×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1` | 无 | 12 | 12/17.917 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1；使用「杀」♠7 → 曹操×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 11 | 9/0.000 | 目标的一张暗置手牌×11 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；策略评分 选中 113 / 次优 113，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`；fallback 无；策略评分 选中 87 / 次优 81，边际 6（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。

### `belief_no_pressure_floor`

- 已关联 telemetry/轨迹决策：438/438；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#378c038999e5` | 无 | 84 | 84/8.190 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「火攻」♥3 → 曹操×3；使用「过河拆桥」♣4 → 曹操×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 74 | 24/15.625 | 结束出牌×50；使用「酒」♣9×5；使用「铁索连环」♣K×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 54 | 0/不可用 | 使用「无懈可击」♣Q×4；使用「无懈可击」♠K×3；使用「无懈可击」♣K×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#378c038999e5` | 无 | 45 | 45/11.356 | 谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2；使用「乐不思蜀」♣6 → 曹操×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 32 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 28 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 17 | 4/0.000 | 打出「闪」♦J×5；打出「闪」♦10×3；打出「闪」♥2×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 12 | 0/不可用 | 使用「桃」♥7×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#378c038999e5` | 无 | 12 | 12/19.167 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1；使用「杀」♠7 → 曹操×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#378c038999e5`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#378c038999e5`；fallback 无；策略评分 选中 88 / 次优 83，边际 5（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：438/438；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 84 | 84/8.190 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「火攻」♥3 → 曹操×3；使用「过河拆桥」♣4 → 曹操×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 74 | 24/15.625 | 结束出牌×50；使用「酒」♣9×5；使用「铁索连环」♣K×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 54 | 0/不可用 | 使用「无懈可击」♣Q×4；使用「无懈可击」♠K×3；使用「无懈可击」♣K×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 45 | 45/11.356 | 谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2；使用「乐不思蜀」♣6 → 曹操×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 32 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 28 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 17 | 4/0.000 | 打出「闪」♦J×5；打出「闪」♦10×3；打出「闪」♥2×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 12 | 0/不可用 | 使用「桃」♥7×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 12 | 12/19.167 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1；使用「杀」♠7 → 曹操×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 88 / 次优 83，边际 5（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。

### `recommended_cao_cao_without_cognition`

- 已关联 telemetry/轨迹决策：441/441；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 96 | 96/9.177 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×4；使用「火攻」♥3 → 曹操×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 72 | 23/19.130 | 结束出牌×49；使用「酒」♣9×4；使用「闪电」♠A×4 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 53 | 1/0.000 | 使用「无懈可击」♣Q×5；使用「无懈可击」♠K×3；使用「无懈可击」♣K×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 39 | 39/8.359 | 使用「乐不思蜀」♣6 → 曹操×2；使用「杀」♦K → 曹操×2；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 32 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 27 | 11/0.000 | 打出「杀」♣J×3；打出「杀」♣5×2；打出「杀」♣7×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 18 | 5/0.000 | 打出「闪」♦J×5；打出「闪」♥2×2；打出「闪」♥8×2 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 16 | 16/11.500 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「五谷丰登」♥4 → 曹操、曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 12 | 0/不可用 | 使用「桃」♥7×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 25 项）。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `6`，seq `273`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_cao_cao`

- 已关联 telemetry/轨迹决策：438/438；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 84 | 84/8.190 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「火攻」♥3 → 曹操×3；使用「过河拆桥」♣4 → 曹操×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 74 | 24/15.625 | 结束出牌×50；使用「酒」♣9×5；使用「铁索连环」♣K×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 54 | 0/不可用 | 使用「无懈可击」♣Q×4；使用「无懈可击」♠K×3；使用「无懈可击」♣K×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 45 | 45/11.356 | 谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2；使用「乐不思蜀」♣6 → 曹操×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 32 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 28 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 17 | 4/0.000 | 打出「闪」♦J×5；打出「闪」♦10×3；打出「闪」♥2×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 12 | 0/不可用 | 使用「桃」♥7×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 12 | 12/19.167 | 使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1；使用「杀」♠7 → 曹操×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 1，decision `3`，seq `257`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 88 / 次优 83，边际 5（比较 9 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `4`，seq `265`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| uniform | development-terminal:identity_victory=8 | 无 capped |
| structured | development-terminal:identity_victory=8 | 无 capped |
| cognitive_no_cognition | development-terminal:identity_victory=8 | 无 capped |
| cognitive_without_resource | development-terminal:identity_victory=8 | 无 capped |
| cognitive_with_cognition | development-terminal:identity_victory=8 | 无 capped |
| belief_no_behavior | development-terminal:identity_victory=8 | 无 capped |
| belief_no_threat | development-terminal:identity_victory=8 | 无 capped |
| belief_no_pressure_floor | development-terminal:identity_victory=8 | 无 capped |
| belief_with_cognition | development-terminal:identity_victory=8 | 无 capped |
| recommended_cao_cao_without_cognition | development-terminal:identity_victory=8 | 无 capped |
| recommended_cao_cao | development-terminal:identity_victory=8 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `uniform` 的边际胜率基线：28/64 = 0.438。
- `structured` 的边际胜率基线：26/64 = 0.406。
- `cognitive_no_cognition` 的边际胜率基线：26/64 = 0.406。
- `cognitive_without_resource` 的边际胜率基线：27/64 = 0.422。
- `cognitive_with_cognition` 的边际胜率基线：25/64 = 0.391。
- `belief_no_behavior` 的边际胜率基线：29/64 = 0.453。
- `belief_no_threat` 的边际胜率基线：31/64 = 0.484。
- `belief_no_pressure_floor` 的边际胜率基线：29/64 = 0.453。
- `belief_with_cognition` 的边际胜率基线：29/64 = 0.453。
- `recommended_cao_cao_without_cognition` 的边际胜率基线：32/64 = 0.500。
- `recommended_cao_cao` 的边际胜率基线：29/64 = 0.453。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| uniform | role | lord | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | role | loyalist | 8 | 16 | 0.500 | +0.062 | 0.280–0.720 | 0 |
| uniform | role | rebel | 16 | 32 | 0.500 | +0.062 | 0.336–0.664 | 0 |
| uniform | role | renegade | 0 | 8 | 0.000 | -0.438 | 0.000–0.324 | 0 |
| uniform | seat | 1 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 2 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 3 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 4 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 5 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 6 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 7 | 4 | 8 | 0.500 | +0.062 | 0.215–0.785 | 0 |
| uniform | seat | 8 | 0 | 8 | 0.000 | -0.438 | 0.000–0.324 | 0 |
| structured | role | lord | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| structured | role | loyalist | 12 | 16 | 0.750 | +0.344 | 0.505–0.898 | 0 |
| structured | role | rebel | 8 | 32 | 0.250 | -0.156 | 0.133–0.421 | 0 |
| structured | role | renegade | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 |
| structured | seat | 1 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| structured | seat | 2 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| structured | seat | 3 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| structured | seat | 4 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| structured | seat | 5 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| structured | seat | 6 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| structured | seat | 7 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| structured | seat | 8 | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 |
| cognitive_no_cognition | role | lord | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| cognitive_no_cognition | role | loyalist | 12 | 16 | 0.750 | +0.344 | 0.505–0.898 | 0 |
| cognitive_no_cognition | role | rebel | 8 | 32 | 0.250 | -0.156 | 0.133–0.421 | 0 |
| cognitive_no_cognition | role | renegade | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 |
| cognitive_no_cognition | seat | 1 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| cognitive_no_cognition | seat | 2 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| cognitive_no_cognition | seat | 3 | 6 | 8 | 0.750 | +0.344 | 0.409–0.929 | 0 |
| cognitive_no_cognition | seat | 4 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 5 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 6 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 7 | 2 | 8 | 0.250 | -0.156 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 8 | 0 | 8 | 0.000 | -0.406 | 0.000–0.324 | 0 |
| cognitive_without_resource | role | lord | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_without_resource | role | loyalist | 10 | 16 | 0.625 | +0.203 | 0.386–0.815 | 0 |
| cognitive_without_resource | role | rebel | 12 | 32 | 0.375 | -0.047 | 0.229–0.547 | 0 |
| cognitive_without_resource | role | renegade | 0 | 8 | 0.000 | -0.422 | 0.000–0.324 | 0 |
| cognitive_without_resource | seat | 1 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 2 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 3 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 4 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_without_resource | seat | 5 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_without_resource | seat | 6 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_without_resource | seat | 7 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_without_resource | seat | 8 | 0 | 8 | 0.000 | -0.422 | 0.000–0.324 | 0 |
| cognitive_with_cognition | role | lord | 7 | 8 | 0.875 | +0.484 | 0.529–0.978 | 0 |
| cognitive_with_cognition | role | loyalist | 14 | 16 | 0.875 | +0.484 | 0.640–0.965 | 0 |
| cognitive_with_cognition | role | rebel | 4 | 32 | 0.125 | -0.266 | 0.050–0.281 | 0 |
| cognitive_with_cognition | role | renegade | 0 | 8 | 0.000 | -0.391 | 0.000–0.324 | 0 |
| cognitive_with_cognition | seat | 1 | 7 | 8 | 0.875 | +0.484 | 0.529–0.978 | 0 |
| cognitive_with_cognition | seat | 2 | 7 | 8 | 0.875 | +0.484 | 0.529–0.978 | 0 |
| cognitive_with_cognition | seat | 3 | 7 | 8 | 0.875 | +0.484 | 0.529–0.978 | 0 |
| cognitive_with_cognition | seat | 4 | 1 | 8 | 0.125 | -0.266 | 0.022–0.471 | 0 |
| cognitive_with_cognition | seat | 5 | 1 | 8 | 0.125 | -0.266 | 0.022–0.471 | 0 |
| cognitive_with_cognition | seat | 6 | 1 | 8 | 0.125 | -0.266 | 0.022–0.471 | 0 |
| cognitive_with_cognition | seat | 7 | 1 | 8 | 0.125 | -0.266 | 0.022–0.471 | 0 |
| cognitive_with_cognition | seat | 8 | 0 | 8 | 0.000 | -0.391 | 0.000–0.324 | 0 |
| belief_no_behavior | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_behavior | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| belief_no_behavior | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| belief_no_behavior | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| belief_no_behavior | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_behavior | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_behavior | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_behavior | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_behavior | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| belief_no_threat | role | lord | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| belief_no_threat | role | loyalist | 2 | 16 | 0.125 | -0.359 | 0.035–0.360 | 0 |
| belief_no_threat | role | rebel | 28 | 32 | 0.875 | +0.391 | 0.719–0.950 | 0 |
| belief_no_threat | role | renegade | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| belief_no_threat | seat | 1 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| belief_no_threat | seat | 2 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| belief_no_threat | seat | 3 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| belief_no_threat | seat | 4 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| belief_no_threat | seat | 5 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| belief_no_threat | seat | 6 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| belief_no_threat | seat | 7 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| belief_no_threat | seat | 8 | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| belief_no_pressure_floor | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| belief_no_pressure_floor | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| belief_no_pressure_floor | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_pressure_floor | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_pressure_floor | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_pressure_floor | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_no_pressure_floor | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| belief_with_cognition | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| belief_with_cognition | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| belief_with_cognition | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| belief_with_cognition | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_with_cognition | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_with_cognition | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_with_cognition | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| belief_with_cognition | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| recommended_cao_cao_without_cognition | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao_without_cognition | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| recommended_cao_cao_without_cognition | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| recommended_cao_cao_without_cognition | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao_without_cognition | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao_without_cognition | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao_without_cognition | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao_without_cognition | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao_without_cognition | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao_without_cognition | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao_without_cognition | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao_without_cognition | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_cao_cao | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| recommended_cao_cao | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| recommended_cao_cao | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| recommended_cao_cao | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_cao_cao | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_cao_cao | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_cao_cao | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_cao_cao | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 0 | 157 | 157 | 1160 | 73 | 73/69/4 | 0/0 | 0/0 |
| structured | 0 | 149 | 149 | 949 | 101 | 101/98/3 | 0/0 | 0/0 |
| cognitive_no_cognition | 0 | 149 | 149 | 949 | 101 | 101/98/3 | 0/0 | 0/0 |
| cognitive_without_resource | 0 | 108 | 108 | 741 | 94 | 94/91/3 | 0/0 | 0/0 |
| cognitive_with_cognition | 0 | 135 | 135 | 786 | 119 | 119/116/3 | 0/0 | 0/0 |
| belief_no_behavior | 0 | 51 | 51 | 416 | 49 | 49/42/7 | 0/0 | 0/0 |
| belief_no_threat | 0 | 63 | 63 | 465 | 59 | 59/51/8 | 0/0 | 0/0 |
| belief_no_pressure_floor | 0 | 51 | 51 | 417 | 49 | 49/42/7 | 0/0 | 0/0 |
| belief_with_cognition | 0 | 51 | 51 | 417 | 49 | 49/42/7 | 0/0 | 0/0 |
| recommended_cao_cao_without_cognition | 0 | 68 | 68 | 568 | 52 | 52/45/7 | 0/0 | 0/0 |
| recommended_cao_cao | 0 | 51 | 51 | 417 | 49 | 49/42/7 | 0/0 | 0/0 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 75.375/13.125/33.750；牌移动 1479，摸牌 522，其他目标选择 332，响应接受率 0.443，平均决策 81.000，平均嵌套 resolution 深度 6.250。
- `structured`：平均阶段/回合/行动 118.000/20.375/54.625；牌移动 2169，摸牌 682，其他目标选择 449，响应接受率 0.223，平均决策 165.000，平均嵌套 resolution 深度 7.000。
- `cognitive_no_cognition`：平均阶段/回合/行动 118.000/20.375/54.625；牌移动 2169，摸牌 682，其他目标选择 449，响应接受率 0.223，平均决策 165.000，平均嵌套 resolution 深度 7.000。
- `cognitive_without_resource`：平均阶段/回合/行动 99.500/17.250/48.000；牌移动 1933，摸牌 625，其他目标选择 412，响应接受率 0.211，平均决策 148.125，平均嵌套 resolution 深度 6.625。
- `cognitive_with_cognition`：平均阶段/回合/行动 133.750/23.000/56.375；牌移动 2257，摸牌 716，其他目标选择 474，响应接受率 0.469，平均决策 135.000，平均嵌套 resolution 深度 6.625。
- `belief_no_behavior`：平均阶段/回合/行动 43.250/7.625/21.500；牌移动 994，摸牌 401，其他目标选择 215，响应接受率 0.461，平均决策 54.750，平均嵌套 resolution 深度 4.750。
- `belief_no_threat`：平均阶段/回合/行动 52.250/9.125/25.375；牌移动 1119，摸牌 435，其他目标选择 243，响应接受率 0.529，平均决策 61.625，平均嵌套 resolution 深度 4.750。
- `belief_no_pressure_floor`：平均阶段/回合/行动 43.250/7.625/21.625；牌移动 994，摸牌 398，其他目标选择 215，响应接受率 0.467，平均决策 54.750，平均嵌套 resolution 深度 4.750。
- `belief_with_cognition`：平均阶段/回合/行动 43.250/7.625/21.625；牌移动 994，摸牌 398，其他目标选择 215，响应接受率 0.467，平均决策 54.750，平均嵌套 resolution 深度 4.750。
- `recommended_cao_cao_without_cognition`：平均阶段/回合/行动 43.375/7.625/22.750；牌移动 1013，摸牌 402，其他目标选择 221，响应接受率 0.491，平均决策 55.125，平均嵌套 resolution 深度 5.125。
- `recommended_cao_cao`：平均阶段/回合/行动 43.250/7.625/21.625；牌移动 994，摸牌 398，其他目标选择 215，响应接受率 0.467，平均决策 54.750，平均嵌套 resolution 深度 4.750。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：4/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -6, '2': -17, '3': -24, '4': -12, '5': -7, '6': -28, '7': -46, '8': -27}, 'sum': -167, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -690，摸牌 -160，伤害 -40，治疗 -22，其他目标 -117，接受响应 -56（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 8，虚拟牌提交配对差合计 -28。

### `structured` → `cognitive_no_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：8/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0, '6': 0, '7': 0, '8': 0}, 'sum': 0, 'positive_seeds': 0, 'zero_seeds': 8, 'negative_seeds': 0}
- 资源/行为配对差合计：牌移动 0，摸牌 0，伤害 0，治疗 0，其他目标 0，接受响应 0（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `cognitive_without_resource`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：7/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0, '6': -1, '7': -43, '8': -9}, 'sum': -53, 'positive_seeds': 0, 'zero_seeds': 5, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 -236，摸牌 -57，伤害 -14，治疗 -9，其他目标 -37，接受响应 -17（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -41，虚拟牌提交配对差合计 -7。

### `structured` → `cognitive_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：7/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 11, '2': -2, '3': 2, '4': 0, '5': 8, '6': -14, '7': 5, '8': 4}, 'sum': 14, 'positive_seeds': 5, 'zero_seeds': 1, 'negative_seeds': 2}
- 资源/行为配对差合计：牌移动 88，摸牌 34，伤害 4，治疗 -6，其他目标 25，接受响应 27（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -14，虚拟牌提交配对差合计 18。

### `structured` → `belief_no_behavior`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -17, '2': -39, '3': -27, '4': -32, '5': -12, '6': -43, '7': -56, '8': -39}, 'sum': -265, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -1175，摸牌 -281，伤害 -133，治疗 -46，其他目标 -234，接受响应 -58（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -98，虚拟牌提交配对差合计 -52。

### `structured` → `belief_no_threat`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：3/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 1, '2': -39, '3': -14, '4': -31, '5': -12, '6': -43, '7': -56, '8': -40}, 'sum': -234, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- 资源/行为配对差合计：牌移动 -1050，摸牌 -247，伤害 -123，治疗 -40，其他目标 -206，接受响应 -44（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -86，虚拟牌提交配对差合计 -42。

### `structured` → `belief_no_pressure_floor`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -17, '2': -39, '3': -27, '4': -31, '5': -12, '6': -43, '7': -56, '8': -39}, 'sum': -264, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -1175，摸牌 -284，伤害 -134，治疗 -46，其他目标 -234，接受响应 -57（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -98，虚拟牌提交配对差合计 -52。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -17, '2': -39, '3': -27, '4': -31, '5': -12, '6': -43, '7': -56, '8': -39}, 'sum': -264, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -1175，摸牌 -284，伤害 -134，治疗 -46，其他目标 -234，接受响应 -57（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -98，虚拟牌提交配对差合计 -52。

### `structured` → `recommended_cao_cao_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -17, '2': -34, '3': -26, '4': -31, '5': -9, '6': -43, '7': -56, '8': -39}, 'sum': -255, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -1156，摸牌 -280，伤害 -133，治疗 -44，其他目标 -228，接受响应 -54（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -81，虚拟牌提交配对差合计 -49。

### `structured` → `recommended_cao_cao`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -17, '2': -39, '3': -27, '4': -31, '5': -12, '6': -43, '7': -56, '8': -39}, 'sum': -264, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -1175，摸牌 -284，伤害 -134，治疗 -46，其他目标 -234，接受响应 -57（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -98，虚拟牌提交配对差合计 -52。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `cognitive_no_cognition` | `cognitive_without_resource` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | -53 | 无 |
| `cognitive_without_resource` | `cognitive_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 6/8 | 67 | 无 |
| `belief_no_threat` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | -30 | 无 |
| `belief_no_pressure_floor` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
| `belief_no_behavior` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 1 | 无 |
| `recommended_cao_cao_without_cognition` | `recommended_cao_cao` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | -9 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, cognitive_no_cognition=True, cognitive_without_resource=True, cognitive_with_cognition=True, belief_no_behavior=True, belief_no_threat=True, belief_no_pressure_floor=True, belief_with_cognition=True, recommended_cao_cao_without_cognition=True, recommended_cao_cao=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
