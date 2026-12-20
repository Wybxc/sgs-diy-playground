# 策略对照开发实验：cao-cao-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial#facf946cd4dc12e9cb560fd051e084766b89bfcc4f18faed8f54a6528863417d`
- 八席：曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 795/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 1367/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| cognitive_no_cognition | cognitive-structured@7@7f32703b95b373d0+resource:none+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1367/0 | 0.000 | 1.000 | {'baseline_nullify_decline': 440, 'no_cognitive_contribution': 927} | 0.000 | {} |
| cognitive_without_resource | cognitive-structured@7@d575977ebb37b348+resource:none+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1408/0 | 0.243 | 0.757 | {'baseline_nullify_decline': 463, 'no_cognitive_contribution': 603} | 0.000 | {} |
| cognitive_with_cognition | cognitive-structured@7@d575977ebb37b348+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35 | 8 | 0 | 0 | 1203/0 | 0.336 | 0.664 | {'baseline_nullify_decline': 212, 'no_cognitive_contribution': 587} | 0.000 | {} |
| belief_no_behavior | belief-structured@8+7@d575977ebb37b348+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:e3b0c44298fc+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 563/0 | 0.465 | 0.535 | {'baseline_nullify_decline': 36, 'no_cognitive_contribution': 265} | 0.000 | {} |
| belief_no_threat | belief-structured@8+7@d575977ebb37b348+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:none+identity_weight:18 | 8 | 0 | 0 | 609/0 | 0.458 | 0.542 | {'baseline_nullify_decline': 39, 'no_cognitive_contribution': 291} | 0.000 | {} |
| belief_no_pressure_floor | belief-structured@8+7@d575977ebb37b348+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#378c038999e5+identity_weight:18 | 8 | 0 | 0 | 574/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 39, 'no_cognitive_contribution': 270} | 0.000 | {} |
| belief_with_cognition | belief-structured@8+7@d575977ebb37b348+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 574/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 39, 'no_cognitive_contribution': 270} | 0.000 | {} |
| recommended_cao_cao_without_cognition | diy.user-design.cao-cao.recommended@3+8+7@e3b0c44298fc1c14+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:7f32703b95b3 | 8 | 0 | 0 | 574/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 39, 'no_cognitive_contribution': 270} | 0.000 | {} |
| recommended_cao_cao | diy.user-design.cao-cao.recommended@3+8+7@1781f24b9bc88cca+resource:sgs.public-resources@1#e806806ac439+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:d575977ebb37 | 8 | 0 | 0 | 574/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 39, 'no_cognitive_contribution': 270} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `cognitive_no_cognition`

- 已关联 telemetry/轨迹决策：1367/1367；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 655 | 510/20.367 | 结束出牌×145；使用「杀」♠8 → 曹操×8；使用「杀」♣J → 曹操×7 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 440 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 52 | 7/0.000 | 打出「闪」♦J×7；打出「闪」♥2×5；打出「闪」♦7×5 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 34 | 0/不可用 | 「无懈可击」♠J×2；「无懈可击」♣K×2；「无懈可击」♥K×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 14/0.000 | 打出「杀」♣2×2；打出「杀」♣5×2；打出「杀」♣8×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 31 | 24/6.250 | 「杀」♣6×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 26 | 26/0.000 | 横置（进入连环状态）×26 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 21 | 14/1.429 | 目标的一张暗置手牌×18；判定区：「乐不思蜀」♣6×2；判定区：「乐不思蜀」♥6×1 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 19 | 2/0.000 | 使用「桃」♥6×4；使用「桃」♥Q×3；使用「桃」♥7×2 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 19 | 15/0.000 | 目标的一张暗置手牌×19 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 无；fallback no_cognitive_contribution；策略评分 选中 76 / 次优 76，边际 0（比较 11 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution；策略评分 选中 25 / 次优 25，边际 0（比较 4 项）。

### `cognitive_without_resource`

- 已关联 telemetry/轨迹决策：1408/1408；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 463 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1` | 无 | 342 | 342/13.439 | 使用「杀」♠8 → 曹操×8；使用「杀」♣J → 曹操×7；谋刺：将「赤兔」♥5当【杀】使用 → 曹操×7 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 311 | 171/32.865 | 结束出牌×140；使用「赤兔」♥5×7；使用「雌雄双股剑」♠2×7 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 49 | 12/0.000 | 打出「闪」♦J×6；打出「闪」♦10×5；打出「闪」♦7×5 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 40 | 0/不可用 | 「无懈可击」♣K×3；「无懈可击」♥K×3；「借刀杀人」♣K×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 40 | 31/6.613 | 「朱雀羽扇」♦A×2；「杀」♣10×2；「杀」♣6×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 38 | 15/0.000 | 打出「杀」♣4×3；打出「杀」♠9×2；打出「杀」♣5×2 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 28 | 28/0.000 | 横置（进入连环状态）×28 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 21 | 2/0.000 | 使用「桃」♥6×4；使用「桃」♥Q×4；使用「桃」♥4×2 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 21 | 15/2.667 | 目标的一张暗置手牌×18；判定区：「乐不思蜀」♣6×1；判定区：「乐不思蜀」♥6×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`；fallback 无；策略评分 选中 76 / 次优 76，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution；策略评分 选中 25 / 次优 25，边际 0（比较 4 项）。

### `cognitive_with_cognition`

- 已关联 telemetry/轨迹决策：1203/1203；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `sgs.public-resources@1#e806806ac439` | 无 | 337 | 337/14.071 | 使用「杀」♠8 → 曹操×9；使用「杀」♣J → 曹操×7；使用「乐不思蜀」♠6 → 曹操×6 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 335 | 181/33.619 | 结束出牌×154；使用「闪电」♠A×7；使用「仁王盾」♣2×6 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 212 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 56 | 20/0.000 | 打出「闪」♦J×9；打出「闪」♦4×5；打出「闪」♦7×5 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 37 | 29/8.793 | 「朱雀羽扇」♦A×2；「过河拆桥」♠3×2；「闪」♥K×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 33 | 14/0.000 | 打出「雷杀」♣7×3；打出「杀」♣4×2；打出「杀」♣5×2 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 28 | 28/0.000 | 横置（进入连环状态）×28 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 25 | 2/0.000 | 使用「桃」♥6×5；使用「桃」♦2×4；使用「桃」♥Q×3 |
| `standard_military.phases/discard_choice` | True | `sgs.public-resources@1#e806806ac439` | 无 | 25 | 0/不可用 | 「借刀杀人」♣K×2；「木牛流马」♦5×2；「杀」♠9×2 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@1#e806806ac439` | 无 | 25 | 0/不可用 | 使用「无懈可击」♣Q×5；使用「无懈可击」♥K×5；使用「无懈可击」♠K×4 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`；fallback 无；策略评分 选中 76 / 次优 76，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution；策略评分 选中 25 / 次优 25，边际 0（比较 4 项）。

### `belief_no_behavior`

- 已关联 telemetry/轨迹决策：563/563；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 164 | 164/11.506 | 使用「杀」♠8 → 曹操×5；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×5；使用「兵粮寸断」♠10 → 曹操×4 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 135 | 78/28.910 | 结束出牌×57；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 58 | 1/0.000 | 使用「无懈可击」♠K×4；使用「无懈可击」♣Q×4；使用「无懈可击」♣K×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 36 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 26 | 10/0.000 | 打出「闪」♥8×4；打出「闪」♦J×4；打出「闪」♥2×3 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 13 | 13/18.077 | 使用「顺手牵羊」♦4 → 曹操×2；使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「无中生有」♥J×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 12 | 9/2.222 | 目标的一张暗置手牌×11；判定区：「兵粮寸断」♠10×1 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 11 | 11/0.000 | 横置（进入连环状态）×11 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `belief_no_threat`

- 已关联 telemetry/轨迹决策：609/609；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 154 | 86/30.523 | 结束出牌×68；使用「寒冰剑」♠2×5；使用「的卢」♣5×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 95 | 95/9.137 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♠8 → 曹操×3；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 60 | 60/11.083 | 使用「乐不思蜀」♠6 → 曹操×3；使用「兵粮寸断」♠10 → 曹操×3；使用「决斗」♦A → 曹操×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 51 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 39 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 28 | 10/0.000 | 打出「闪」♦J×6；打出「闪」♥8×3；打出「闪」♥K×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 20 | 20/13.700 | 使用「决斗」♠A → 曹操×2；谋刺：将「的卢」♣5当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 14 | 9/2.222 | 目标的一张暗置手牌×13；判定区：「兵粮寸断」♠10×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`；fallback 无；策略评分 选中 81 / 次优 81，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `belief_no_pressure_floor`

- 已关联 telemetry/轨迹决策：574/574；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 138 | 80/30.062 | 结束出牌×58；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#378c038999e5` | 无 | 96 | 96/10.906 | 使用「杀」♠8 → 曹操×4；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#378c038999e5` | 无 | 51 | 51/14.118 | 使用「兵粮寸断」♠10 → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 51 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 39 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 26 | 9/0.000 | 打出「闪」♦J×5；打出「闪」♦7×4；打出「闪」♥8×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#378c038999e5` | 无 | 20 | 20/15.650 | 使用「决斗」♠A → 曹操×2；谋刺：将「的卢」♣5当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 14 | 9/2.222 | 目标的一张暗置手牌×13；判定区：「兵粮寸断」♠10×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#378c038999e5`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：574/574；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 138 | 80/30.062 | 结束出牌×58；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 96 | 96/10.906 | 使用「杀」♠8 → 曹操×4；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 51 | 51/14.118 | 使用「兵粮寸断」♠10 → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 51 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 39 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 26 | 9/0.000 | 打出「闪」♦J×5；打出「闪」♦7×4；打出「闪」♥8×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 20 | 20/15.650 | 使用「决斗」♠A → 曹操×2；谋刺：将「的卢」♣5当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 14 | 9/2.222 | 目标的一张暗置手牌×13；判定区：「兵粮寸断」♠10×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_cao_cao_without_cognition`

- 已关联 telemetry/轨迹决策：574/574；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 138 | 80/30.062 | 结束出牌×58；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 96 | 96/10.677 | 使用「杀」♠8 → 曹操×4；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 51 | 51/14.118 | 使用「兵粮寸断」♠10 → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 51 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 39 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 26 | 9/0.000 | 打出「闪」♦J×5；打出「闪」♦7×4；打出「闪」♥8×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 20 | 20/15.650 | 使用「决斗」♠A → 曹操×2；谋刺：将「的卢」♣5当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 18 | 18/24.444 | 使用「顺手牵羊」♦4 → 曹操×2；使用「万箭齐发」♥A → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1；使用「五谷丰登」♥4 → 曹操、曹操、曹操、曹操、曹操、曹操、曹操×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_cao_cao`

- 已关联 telemetry/轨迹决策：574/574；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 138 | 80/30.062 | 结束出牌×58；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 96 | 96/10.906 | 使用「杀」♠8 → 曹操×4；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 51 | 51/14.118 | 使用「兵粮寸断」♠10 → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3；使用「乐不思蜀」♠6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439` | 无 | 51 | 0/不可用 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 39 | 0/不可用 | — |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 13/0.000 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 26 | 9/0.000 | 打出「闪」♦J×5；打出「闪」♦7×4；打出「闪」♥8×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`, `sgs.public-threat@2#48be502191ee` | 无 | 20 | 20/15.650 | 使用「决斗」♠A → 曹操×2；谋刺：将「的卢」♣5当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 13/5.385 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 14 | 9/2.222 | 目标的一张暗置手牌×13；判定区：「兵粮寸断」♠10×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@1` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1#e806806ac439`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。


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

- `uniform` 的边际胜率基线：30/64 = 0.469。
- `structured` 的边际胜率基线：24/64 = 0.375。
- `cognitive_no_cognition` 的边际胜率基线：24/64 = 0.375。
- `cognitive_without_resource` 的边际胜率基线：24/64 = 0.375。
- `cognitive_with_cognition` 的边际胜率基线：27/64 = 0.422。
- `belief_no_behavior` 的边际胜率基线：32/64 = 0.500。
- `belief_no_threat` 的边际胜率基线：32/64 = 0.500。
- `belief_no_pressure_floor` 的边际胜率基线：32/64 = 0.500。
- `belief_with_cognition` 的边际胜率基线：32/64 = 0.500。
- `recommended_cao_cao_without_cognition` 的边际胜率基线：32/64 = 0.500。
- `recommended_cao_cao` 的边际胜率基线：32/64 = 0.500。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| uniform | role | lord | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| uniform | role | loyalist | 4 | 16 | 0.250 | -0.219 | 0.102–0.495 | 0 |
| uniform | role | rebel | 24 | 32 | 0.750 | +0.281 | 0.579–0.867 | 0 |
| uniform | role | renegade | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| uniform | seat | 1 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| uniform | seat | 2 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| uniform | seat | 3 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| uniform | seat | 4 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| uniform | seat | 5 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| uniform | seat | 6 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| uniform | seat | 7 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| uniform | seat | 8 | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| structured | role | lord | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| structured | role | loyalist | 10 | 16 | 0.625 | +0.250 | 0.386–0.815 | 0 |
| structured | role | rebel | 8 | 32 | 0.250 | -0.125 | 0.133–0.421 | 0 |
| structured | role | renegade | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| structured | seat | 1 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| structured | seat | 2 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| structured | seat | 3 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| structured | seat | 4 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| structured | seat | 5 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| structured | seat | 6 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| structured | seat | 7 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| structured | seat | 8 | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| cognitive_no_cognition | role | lord | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_no_cognition | role | loyalist | 10 | 16 | 0.625 | +0.250 | 0.386–0.815 | 0 |
| cognitive_no_cognition | role | rebel | 8 | 32 | 0.250 | -0.125 | 0.133–0.421 | 0 |
| cognitive_no_cognition | role | renegade | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| cognitive_no_cognition | seat | 1 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_no_cognition | seat | 2 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_no_cognition | seat | 3 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_no_cognition | seat | 4 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 5 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 6 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 7 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_no_cognition | seat | 8 | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| cognitive_without_resource | role | lord | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_without_resource | role | loyalist | 10 | 16 | 0.625 | +0.250 | 0.386–0.815 | 0 |
| cognitive_without_resource | role | rebel | 8 | 32 | 0.250 | -0.125 | 0.133–0.421 | 0 |
| cognitive_without_resource | role | renegade | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| cognitive_without_resource | seat | 1 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 2 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 3 | 5 | 8 | 0.625 | +0.250 | 0.306–0.863 | 0 |
| cognitive_without_resource | seat | 4 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_without_resource | seat | 5 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_without_resource | seat | 6 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_without_resource | seat | 7 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| cognitive_without_resource | seat | 8 | 1 | 8 | 0.125 | -0.250 | 0.022–0.471 | 0 |
| cognitive_with_cognition | role | lord | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_with_cognition | role | loyalist | 10 | 16 | 0.625 | +0.203 | 0.386–0.815 | 0 |
| cognitive_with_cognition | role | rebel | 12 | 32 | 0.375 | -0.047 | 0.229–0.547 | 0 |
| cognitive_with_cognition | role | renegade | 0 | 8 | 0.000 | -0.422 | 0.000–0.324 | 0 |
| cognitive_with_cognition | seat | 1 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_with_cognition | seat | 2 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_with_cognition | seat | 3 | 5 | 8 | 0.625 | +0.203 | 0.306–0.863 | 0 |
| cognitive_with_cognition | seat | 4 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_with_cognition | seat | 5 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_with_cognition | seat | 6 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_with_cognition | seat | 7 | 3 | 8 | 0.375 | -0.047 | 0.137–0.694 | 0 |
| cognitive_with_cognition | seat | 8 | 0 | 8 | 0.000 | -0.422 | 0.000–0.324 | 0 |
| belief_no_behavior | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_behavior | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| belief_no_behavior | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| belief_no_behavior | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_behavior | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_behavior | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_behavior | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_behavior | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_behavior | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| belief_no_threat | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| belief_no_threat | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_threat | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_threat | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_threat | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_threat | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_threat | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| belief_no_pressure_floor | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| belief_no_pressure_floor | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_no_pressure_floor | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_pressure_floor | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_pressure_floor | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_pressure_floor | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_no_pressure_floor | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| belief_with_cognition | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| belief_with_cognition | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_with_cognition | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_with_cognition | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_with_cognition | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| belief_with_cognition | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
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
| recommended_cao_cao | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| recommended_cao_cao | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| recommended_cao_cao | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_cao_cao | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_cao_cao | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 81 | 81 | 488 | 49 | 49/48/1 |
| structured | 0 | 101 | 101 | 462 | 98 | 98/94/4 |
| cognitive_no_cognition | 0 | 101 | 101 | 462 | 98 | 98/94/4 |
| cognitive_without_resource | 0 | 101 | 101 | 447 | 101 | 101/97/4 |
| cognitive_with_cognition | 0 | 101 | 101 | 467 | 101 | 101/98/3 |
| belief_no_behavior | 0 | 52 | 52 | 311 | 52 | 52/45/7 |
| belief_no_threat | 0 | 55 | 55 | 319 | 55 | 55/49/6 |
| belief_no_pressure_floor | 0 | 52 | 52 | 310 | 52 | 52/45/7 |
| belief_with_cognition | 0 | 52 | 52 | 310 | 52 | 52/45/7 |
| recommended_cao_cao_without_cognition | 0 | 52 | 52 | 310 | 52 | 52/45/7 |
| recommended_cao_cao | 0 | 52 | 52 | 310 | 52 | 52/45/7 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 100.875/17.500/41.375；牌移动 1679，摸牌 577，其他目标选择 332，响应接受率 0.474，平均决策 99.375，平均嵌套 resolution 深度 6.250。
- `structured`：平均阶段/回合/行动 115.000/19.625/63.750；牌移动 2237，摸牌 677，其他目标选择 431，响应接受率 0.218，平均决策 170.875，平均嵌套 resolution 深度 6.625。
- `cognitive_no_cognition`：平均阶段/回合/行动 115.000/19.625/63.750；牌移动 2237，摸牌 677，其他目标选择 431，响应接受率 0.218，平均决策 170.875，平均嵌套 resolution 深度 6.625。
- `cognitive_without_resource`：平均阶段/回合/行动 111.875/19.125/64.125；牌移动 2267，摸牌 675，其他目标选择 441，响应接受率 0.213，平均决策 176.000，平均嵌套 resolution 深度 7.000。
- `cognitive_with_cognition`：平均阶段/回合/行动 121.500/20.750/66.750；牌移动 2322，摸牌 688，其他目标选择 446，响应接受率 0.418，平均决策 150.375，平均嵌套 resolution 深度 7.000。
- `belief_no_behavior`：平均阶段/回合/行动 50.875/9.000/32.875；牌移动 1243，摸牌 429，其他目标选择 247，响应接受率 0.528，平均决策 70.375，平均嵌套 resolution 深度 4.750。
- `belief_no_threat`：平均阶段/回合/行动 58.250/10.250/35.250；牌移动 1346，摸牌 450，其他目标选择 266，响应接受率 0.508，平均决策 76.125，平均嵌套 resolution 深度 4.750。
- `belief_no_pressure_floor`：平均阶段/回合/行动 51.500/9.125/33.500；牌移动 1255，摸牌 429，其他目标选择 250，响应接受率 0.506，平均决策 71.750，平均嵌套 resolution 深度 4.750。
- `belief_with_cognition`：平均阶段/回合/行动 51.500/9.125/33.500；牌移动 1255，摸牌 429，其他目标选择 250，响应接受率 0.506，平均决策 71.750，平均嵌套 resolution 深度 4.750。
- `recommended_cao_cao_without_cognition`：平均阶段/回合/行动 51.500/9.125/33.500；牌移动 1255，摸牌 429，其他目标选择 250，响应接受率 0.506，平均决策 71.750，平均嵌套 resolution 深度 4.750。
- `recommended_cao_cao`：平均阶段/回合/行动 51.500/9.125/33.500；牌移动 1255，摸牌 429，其他目标选择 250，响应接受率 0.506，平均决策 71.750，平均嵌套 resolution 深度 4.750。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：4/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -14, '2': -31, '3': -11, '4': -68, '5': -17, '6': -21, '7': 3, '8': -20}, 'sum': -179, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- 资源/行为配对差合计：牌移动 -558，摸牌 -100，伤害 -56，治疗 -22，其他目标 -99，接受响应 -50（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -20，虚拟牌提交配对差合计 -49。

### `structured` → `cognitive_no_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：8/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0, '6': 0, '7': 0, '8': 0}, 'sum': 0, 'positive_seeds': 0, 'zero_seeds': 8, 'negative_seeds': 0}
- 资源/行为配对差合计：牌移动 0，摸牌 0，伤害 0，治疗 0，其他目标 0，接受响应 0（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `cognitive_without_resource`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：8/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 0, '4': -10, '5': 0, '6': 0, '7': 13, '8': 0}, 'sum': 3, 'positive_seeds': 1, 'zero_seeds': 6, 'negative_seeds': 1}
- 资源/行为配对差合计：牌移动 30，摸牌 -2，伤害 4，治疗 0，其他目标 10，接受响应 2（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 0，虚拟牌提交配对差合计 3。

### `structured` → `cognitive_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：5/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 9, '2': 2, '3': 0, '4': -7, '5': -22, '6': 1, '7': 52, '8': -11}, 'sum': 24, 'positive_seeds': 4, 'zero_seeds': 1, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 85，摸牌 11，伤害 -4，治疗 4，其他目标 15，接受响应 30（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 0，虚拟牌提交配对差合计 3。

### `structured` → `belief_no_behavior`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -9, '2': -42, '3': -24, '4': -68, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -247, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -994，摸牌 -248，伤害 -117，治疗 -39，其他目标 -184，接受响应 -30（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -49，虚拟牌提交配对差合计 -46。

### `structured` → `belief_no_threat`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 6, '2': -41, '3': -19, '4': -69, '5': -22, '6': -35, '7': -9, '8': -39}, 'sum': -228, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- 资源/行为配对差合计：牌移动 -891，摸牌 -227，伤害 -109，治疗 -36，其他目标 -165，接受响应 -29（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -46，虚拟牌提交配对差合计 -43。

### `structured` → `belief_no_pressure_floor`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -9, '2': -41, '3': -19, '4': -69, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -242, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -982，摸牌 -248，伤害 -117，治疗 -38，其他目标 -181，接受响应 -33（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -49，虚拟牌提交配对差合计 -46。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -9, '2': -41, '3': -19, '4': -69, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -242, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -982，摸牌 -248，伤害 -117，治疗 -38，其他目标 -181，接受响应 -33（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -49，虚拟牌提交配对差合计 -46。

### `structured` → `recommended_cao_cao_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -9, '2': -41, '3': -19, '4': -69, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -242, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -982，摸牌 -248，伤害 -117，治疗 -38，其他目标 -181，接受响应 -33（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -49，虚拟牌提交配对差合计 -46。

### `structured` → `recommended_cao_cao`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -9, '2': -41, '3': -19, '4': -69, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -242, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- 资源/行为配对差合计：牌移动 -982，摸牌 -248，伤害 -117，治疗 -38，其他目标 -181，接受响应 -33（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -49，虚拟牌提交配对差合计 -46。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `cognitive_no_cognition` | `cognitive_without_resource` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 3 | 无 |
| `cognitive_without_resource` | `cognitive_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 5/8 | 21 | 无 |
| `belief_no_threat` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | -14 | 无 |
| `belief_no_pressure_floor` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
| `belief_no_behavior` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 5 | 无 |
| `recommended_cao_cao_without_cognition` | `recommended_cao_cao` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
- 各配对仅在相同种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, cognitive_no_cognition=True, cognitive_without_resource=True, cognitive_with_cognition=True, belief_no_behavior=True, belief_no_threat=True, belief_no_pressure_floor=True, belief_with_cognition=True, recommended_cao_cao_without_cognition=True, recommended_cao_cao=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
