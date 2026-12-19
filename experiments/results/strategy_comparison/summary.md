# 策略对照开发实验：cao-cao-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=96`，`max_actions=300`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial#facf946cd4dc12e9cb560fd051e084766b89bfcc4f18faed8f54a6528863417d`
- 八席：曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- |
| uniform | uniform@1 | 5 | 3 | 0 | 697/0 | 不可用 | 不可用 | {} |
| structured | structured-development@1 | 3 | 5 | 0 | 1182/0 | 不可用 | 不可用 | {} |
| cognitive_no_cognition | cognitive-structured@3@363ebad171be7751+resource:none | 3 | 5 | 0 | 1182/0 | 0.000 | 1.000 | {'baseline_nullify_decline': 429, 'no_cognitive_contribution': 753} |
| cognitive_without_resource | cognitive-structured@3@8828499ebeeae068+resource:none | 3 | 5 | 0 | 1306/0 | 0.261 | 0.739 | {'baseline_nullify_decline': 482, 'no_cognitive_contribution': 483} |
| cognitive_with_cognition | cognitive-structured@3@8828499ebeeae068+resource:sgs.public-resources@1 | 6 | 2 | 0 | 951/0 | 0.362 | 0.638 | {'baseline_nullify_decline': 219, 'no_cognitive_contribution': 388} |
| belief_no_behavior | belief-structured@3+3@8828499ebeeae068+resource:sgs.public-resources@1+behavior:e3b0c44298fc | 7 | 1 | 0 | 563/0 | 0.478 | 0.522 | {'baseline_nullify_decline': 49, 'no_cognitive_contribution': 245} |
| belief_with_cognition | belief-structured@3+3@8828499ebeeae068+resource:sgs.public-resources@1+behavior:818361e30e17 | 7 | 1 | 0 | 569/0 | 0.473 | 0.527 | {'baseline_nullify_decline': 52, 'no_cognitive_contribution': 248} |
| recommended_cao_cao | diy.user-design.cao-cao.recommended@2+3@1781f24b9bc88cca+resource:sgs.public-resources@1 | 6 | 2 | 0 | 951/0 | 0.362 | 0.638 | {'baseline_nullify_decline': 219, 'no_cognitive_contribution': 388} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖与 fallback 是策略侧标注，不能当作规则事实。

### `cognitive_no_cognition`

- 已关联 telemetry/轨迹决策：1182/1182；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 526 | 结束出牌×105；使用「白银狮子」♣A×7；使用「雌雄双股剑」♠2×7 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 429 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 37 | 打出「闪」♦10×4；打出「闪」♦4×4；打出「闪」♦6×4 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 33 | 打出「杀」♣5×2；打出「杀」♣8×2；打出「杀」♣9×2 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 28 | 「无懈可击」♠J×2；「无懈可击」♣K×2；「借刀杀人」♣K×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 27 | 「闪」♥K×2；「万箭齐发」♥A×1；「仁王盾」♣2×1 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 22 | 横置（进入连环状态）×22 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 17 | 使用「桃」♥6×3；使用「桃」♥Q×3；使用「桃」♥8×2 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 16 | 目标的一张暗置手牌×13；判定区：「乐不思蜀」♣6×2；判定区：「乐不思蜀」♥6×1 |
| `standard_military.tricks/snatch_choice` | False | 无 | no_cognitive_contribution | 15 | 目标的一张暗置手牌×15 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 无；fallback no_cognitive_contribution。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution。

### `cognitive_without_resource`

- 已关联 telemetry/轨迹决策：1306/1306；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 482 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1` | 无 | 341 | 使用「杀」♠8 → 曹操×7；谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×7；使用「杀」♠10 → 曹操×6 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 202 | 结束出牌×109；使用「古锭刀」♠A×6；使用「赤兔」♥5×6 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 43 | 打出「闪」♦7×5；打出「闪」♥8×4；打出「闪」♦10×4 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 42 | 横置（进入连环状态）×42 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 38 | 打出「杀」♣4×3；打出「杀」♠9×2；打出「杀」♣5×2 |
| `standard_military.phases/discard_choice` | False | 无 | no_cognitive_contribution | 37 | 「无懈可击」♣K×3；「借刀杀人」♣K×2；「无懈可击」♠J×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 37 | 「朱雀羽扇」♦A×2；「杀」♣6×2；「杀」♣8×2 |
| `standard_military.basic/dying_rescue` | False | 无 | no_cognitive_contribution | 19 | 使用「桃」♥Q×4；使用「桃」♥6×3；使用「桃」♥7×2 |
| `standard_military.tricks/dismantle_choice` | False | 无 | no_cognitive_contribution | 18 | 目标的一张暗置手牌×15；判定区：「乐不思蜀」♣6×2；判定区：「乐不思蜀」♥6×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution。

### `cognitive_with_cognition`

- 已关联 telemetry/轨迹决策：951/951；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `sgs.public-resources@1` | 无 | 240 | 谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×6；使用「乐不思蜀」♠6 → 曹操×5；使用「决斗」♦A → 曹操×5 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 219 | — |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 177 | 结束出牌×92；使用「寒冰剑」♠2×5；使用「赤兔」♥5×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1` | 无 | 62 | 使用「铁索连环」♣J → 曹操、曹操×4；使用「铁索连环」♣K → 曹操、曹操×4；使用「铁索连环」♠J → 曹操、曹操×3 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 39 | 横置（进入连环状态）×39 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 35 | 打出「闪」♦4×5；打出「闪」♥8×4；打出「闪」♦7×4 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 31 | 打出「雷杀」♣7×3；打出「杀」♣4×2；打出「杀」♣5×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 29 | 「朱雀羽扇」♦A×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@1` | 无 | 22 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×4；使用「无懈可击」♣Q×4 |
| `standard_military.phases/discard_choice` | True | `sgs.public-resources@1` | 无 | 18 | 「借刀杀人」♣K×2；「火杀」♦5×2；「借刀杀人」♣Q + 「木牛流马」♦5×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution。

### `belief_no_behavior`

- 已关联 telemetry/轨迹决策：563/563；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1` | 无 | 157 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×5；使用「兵粮寸断」♠10 → 曹操×4；使用「决斗」♦A → 曹操×4 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 111 | 结束出牌×57；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@1` | 无 | 57 | 使用「无懈可击」♠K×4；使用「无懈可击」♣Q×4；使用「无懈可击」♣K×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 49 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1` | 无 | 37 | 使用「诸葛连弩」♦A×2；使用「铁索连环」♠Q → 曹操、曹操×2；使用「铁索连环」♣10 → 曹操×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 23 | 打出「闪」♦7×4；打出「闪」♦J×4；打出「闪」♥8×3 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 18 | 横置（进入连环状态）×18 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 15 | 「万箭齐发」♥A×1；「仁王盾」♣2×1；「兵粮寸断」♣4×1 |
| `standard_military.basic/dying_rescue` | True | `sgs.public-resources@1` | 无 | 12 | 使用「桃」♥6×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `sgs.public-resources@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：569/569；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 113 | 结束出牌×57；使用「寒冰剑」♠2×5；使用「酒」♣9×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@1` | 无 | 96 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♠8 → 曹操×3；使用「杀」♣9 → 曹操×3 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@1` | 无 | 57 | 使用「无懈可击」♠K×4；使用「无懈可击」♣Q×4；使用「无懈可击」♣K×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 52 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1`, `identity-relations@1`, `sgs.public-resources@1` | 无 | 45 | 使用「兵粮寸断」♠10 → 曹操×3；使用「决斗」♦A → 曹操×3；谋刺：将「古锭刀」♠A当【杀】使用 → 曹操×3 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 34 | 打出「杀」♣7×3；打出「杀」♣J×3；打出「杀」♣5×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1` | 无 | 32 | 使用「铁索连环」♠Q → 曹操、曹操×2；使用「铁索连环」♣K → 曹操、曹操×2；使用「顺手牵羊」♦4 → 曹操×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 24 | 打出「闪」♦J×5；打出「闪」♥8×3；打出「闪」♥K×3 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 18 | 横置（进入连环状态）×18 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1`, `identity-evidence:sgs.public-behavior.supports-lord@1`, `identity-relations@1`, `sgs.public-resources@1` | 无 | 15 | 谋刺：将「爪黄飞电」♥K当【杀】使用 → 曹操×2；使用「乐不思蜀」♠6 → 曹操×1；使用「决斗」♠A → 曹操×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`, `identity-belief@1`, `identity-relations@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `sgs.public-resources@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_cao_cao`

- 已关联 telemetry/轨迹决策：951/951；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1`, `sgs.public-resources@1` | 无 | 240 | 谋刺：将「雌雄双股剑」♠2当【杀】使用 → 曹操×6；使用「乐不思蜀」♠6 → 曹操×5；使用「决斗」♦A → 曹操×5 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 219 | — |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 177 | 结束出牌×92；使用「寒冰剑」♠2×5；使用「赤兔」♥5×5 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@1` | 无 | 62 | 使用「铁索连环」♣J → 曹操、曹操×4；使用「铁索连环」♣K → 曹操、曹操×4；使用「铁索连环」♠J → 曹操、曹操×3 |
| `standard_military.tricks/iron_chain_choice` | False | 无 | no_cognitive_contribution | 39 | 横置（进入连环状态）×39 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 35 | 打出「闪」♦4×5；打出「闪」♥8×4；打出「闪」♦7×4 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 31 | 打出「雷杀」♣7×3；打出「杀」♣4×2；打出「杀」♣5×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 29 | 「朱雀羽扇」♦A×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/nullify` | True | `sgs.public-resources@1` | 无 | 22 | 使用「无懈可击」♠K×4；使用「无懈可击」♣K×4；使用「无懈可击」♣Q×4 |
| `standard_military.phases/discard_choice` | True | `sgs.public-resources@1` | 无 | 18 | 「借刀杀人」♣K×2；「火杀」♦5×2；「借刀杀人」♣Q + 「木牛流马」♦5×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@1`；fallback 无。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。
  - 种子 `1`，玩家 1，decision `4`，seq `219`，event `None`，invocation `None`；`standard_military.tricks/dismantle_choice` 选择「目标的一张暗置手牌」；来源 无；fallback no_cognitive_contribution。


## 身份分层终局胜率（capped/失败不计为输赢）

| 变体 | 身份 | 胜场 | 终局样本 | 胜率 | Wilson 95% | capped 排除 |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| uniform | lord | 0 | 5 | 0.000 | 0.000–0.434 | 3 |
| uniform | loyalist | 0 | 10 | 0.000 | 0.000–0.278 | 6 |
| uniform | rebel | 20 | 20 | 1.000 | 0.839–1.000 | 12 |
| uniform | renegade | 0 | 5 | 0.000 | 0.000–0.434 | 3 |
| structured | lord | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| structured | loyalist | 2 | 6 | 0.333 | 0.097–0.700 | 10 |
| structured | rebel | 4 | 12 | 0.333 | 0.138–0.609 | 20 |
| structured | renegade | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_no_cognition | lord | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_no_cognition | loyalist | 2 | 6 | 0.333 | 0.097–0.700 | 10 |
| cognitive_no_cognition | rebel | 4 | 12 | 0.333 | 0.138–0.609 | 20 |
| cognitive_no_cognition | renegade | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_without_resource | lord | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_without_resource | loyalist | 2 | 6 | 0.333 | 0.097–0.700 | 10 |
| cognitive_without_resource | rebel | 4 | 12 | 0.333 | 0.138–0.609 | 20 |
| cognitive_without_resource | renegade | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_with_cognition | lord | 2 | 6 | 0.333 | 0.097–0.700 | 2 |
| cognitive_with_cognition | loyalist | 4 | 12 | 0.333 | 0.138–0.609 | 4 |
| cognitive_with_cognition | rebel | 16 | 24 | 0.667 | 0.467–0.820 | 8 |
| cognitive_with_cognition | renegade | 0 | 6 | 0.000 | 0.000–0.390 | 2 |
| belief_no_behavior | lord | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_no_behavior | loyalist | 0 | 14 | 0.000 | 0.000–0.215 | 2 |
| belief_no_behavior | rebel | 28 | 28 | 1.000 | 0.879–1.000 | 4 |
| belief_no_behavior | renegade | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_with_cognition | lord | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_with_cognition | loyalist | 0 | 14 | 0.000 | 0.000–0.215 | 2 |
| belief_with_cognition | rebel | 28 | 28 | 1.000 | 0.879–1.000 | 4 |
| belief_with_cognition | renegade | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| recommended_cao_cao | lord | 2 | 6 | 0.333 | 0.097–0.700 | 2 |
| recommended_cao_cao | loyalist | 4 | 12 | 0.333 | 0.138–0.609 | 4 |
| recommended_cao_cao | rebel | 16 | 24 | 0.667 | 0.467–0.820 | 8 |
| recommended_cao_cao | renegade | 0 | 6 | 0.000 | 0.000–0.390 | 2 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 63 | 63 | 414 | 40 | 40/40/0 |
| structured | 0 | 87 | 87 | 441 | 84 | 84/82/2 |
| cognitive_no_cognition | 0 | 87 | 87 | 441 | 84 | 84/82/2 |
| cognitive_without_resource | 0 | 84 | 84 | 410 | 84 | 84/82/2 |
| cognitive_with_cognition | 0 | 78 | 78 | 405 | 78 | 78/76/2 |
| belief_no_behavior | 0 | 48 | 48 | 300 | 48 | 48/42/6 |
| belief_with_cognition | 0 | 48 | 48 | 298 | 48 | 48/42/6 |
| recommended_cao_cao | 0 | 78 | 78 | 405 | 78 | 78/76/2 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 82.875/14.375/35.875；牌移动 1492，摸牌 516，其他目标选择 304，响应接受率 0.466，平均决策 87.125，平均嵌套 resolution 深度 6.250。
- `structured`：平均阶段/回合/行动 83.125/14.375/52.625；牌移动 1891，摸牌 573，其他目标选择 372，响应接受率 0.195，平均决策 147.750，平均嵌套 resolution 深度 6.625。
- `cognitive_no_cognition`：平均阶段/回合/行动 83.125/14.375/52.625；牌移动 1891，摸牌 573，其他目标选择 372，响应接受率 0.195，平均决策 147.750，平均嵌套 resolution 深度 6.625。
- `cognitive_without_resource`：平均阶段/回合/行动 87.500/15.125/54.250；牌移动 2003，摸牌 595，其他目标选择 430，响应接受率 0.194，平均决策 163.250，平均嵌套 resolution 深度 7.000。
- `cognitive_with_cognition`：平均阶段/回合/行动 73.125/12.625/48.375；牌移动 1739，摸牌 531，其他目标选择 385，响应接受率 0.353，平均决策 118.875，平均嵌套 resolution 深度 7.000。
- `belief_no_behavior`：平均阶段/回合/行动 49.125/8.750/31.000；牌移动 1191，摸牌 418，其他目标选择 266，响应接受率 0.479，平均决策 70.375，平均嵌套 resolution 深度 4.750。
- `belief_with_cognition`：平均阶段/回合/行动 49.000/8.750/31.125；牌移动 1193，摸牌 416，其他目标选择 266，响应接受率 0.461，平均决策 71.125，平均嵌套 resolution 深度 4.750。
- `recommended_cao_cao`：平均阶段/回合/行动 73.125/12.625/48.375；牌移动 1739，摸牌 531，其他目标选择 385，响应接受率 0.353，平均决策 118.875，平均嵌套 resolution 深度 7.000。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -17, '2': -19, '3': -14, '4': -25, '5': -17, '6': -21, '7': 3, '8': -24}, 'sum': -134, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -24，虚拟牌提交配对差合计 -44。

### `structured` → `cognitive_no_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：3/3。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0, '6': 0, '7': 0, '8': 0}, 'sum': 0, 'positive_seeds': 0, 'zero_seeds': 8, 'negative_seeds': 0}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `cognitive_without_resource`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：3/3。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 1, '4': -1, '5': 0, '6': 0, '7': 13, '8': 0}, 'sum': 13, 'positive_seeds': 2, 'zero_seeds': 5, 'negative_seeds': 1}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -3，虚拟牌提交配对差合计 0。

### `structured` → `cognitive_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -3, '2': -1, '3': -5, '4': -10, '5': -22, '6': -4, '7': 21, '8': -10}, 'sum': -34, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -9，虚拟牌提交配对差合计 -6。

### `structured` → `belief_no_behavior`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'1': {'baseline': 'capped', 'treatment': 'development-terminal'}, '2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -7, '2': -30, '3': -7, '4': -25, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -173, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -39，虚拟牌提交配对差合计 -36。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'1': {'baseline': 'capped', 'treatment': 'development-terminal'}, '2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -7, '2': -29, '3': -6, '4': -26, '5': -22, '6': -35, '7': -9, '8': -38}, 'sum': -172, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -39，虚拟牌提交配对差合计 -36。

### `structured` → `recommended_cao_cao`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -3, '2': -1, '3': -5, '4': -10, '5': -22, '6': -4, '7': 21, '8': -10}, 'sum': -34, 'positive_seeds': 1, 'zero_seeds': 0, 'negative_seeds': 7}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -9，虚拟牌提交配对差合计 -6。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, cognitive_no_cognition=True, cognitive_without_resource=True, cognitive_with_cognition=True, belief_no_behavior=True, belief_with_cognition=True, recommended_cao_cao=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
