# 策略对照开发实验：mixed-original-designs-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial.4#fb24fd9d950a2c143c2b4616f41488e8c5bb4b0e86a4077d3c22e8e4ae109512`
- 八席：曹操, 曹操, 曹操, 曹操, 董卓, 董卓, 董卓, 董卓

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 1315/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 1509/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| belief_with_cognition | belief-structured@8+8@1f274cf191149737+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 1115/0 | 0.401 | 0.599 | {'baseline_nullify_decline': 55, 'no_cognitive_contribution': 613} | 0.000 | {} |
| recommended_authors_without_cognition | diy.user-design.cao-cao.recommended@5+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:2c8af78ad2f9, diy.user-design.dong-zhuo.recommended@4+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:2c8af78ad2f9 | 8 | 0 | 0 | 918/0 | 0.408 | 0.592 | {'baseline_nullify_decline': 41, 'no_cognitive_contribution': 502} | 0.000 | {} |
| recommended_authors | diy.user-design.cao-cao.recommended@5+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:1f274cf19114, diy.user-design.dong-zhuo.recommended@4+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:1f274cf19114 | 8 | 0 | 0 | 1115/0 | 0.401 | 0.599 | {'baseline_nullify_decline': 55, 'no_cognitive_contribution': 613} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：1115/1115；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 323 | 175/33.171 | 结束出牌×148；使用「仁王盾」♣2×8；使用「的卢」♣5×8 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 135 | 135/15.081 | 使用「乐不思蜀」♠6 → 曹操×3；使用「决斗」♦A → 曹操×3；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 86 | 86/11.674 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「顺手牵羊」♠3 → 曹操×3 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 58 | 29/0.000 | 是×29；董卓的的卢×5；董卓的藤甲×4 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 55 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 52 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 50 | 8/0.000 | 打出「闪」♦J×7；打出「闪」♦7×6；打出「闪」♥K×4 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 46 | 21/0.000 | 打出「雷杀」♣5×4；打出「杀」♣7×3；打出「杀」♣J×3 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 40 | 33/6.970 | 「无懈可击」♠K×2；「朱雀羽扇」♦A×2；「闪」♥K×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 33 | 33/9.242 | 谋刺：将「的卢」♣5当【杀】使用 → 董卓×3；使用「杀」♣J → 曹操×2；使用「火攻」♦Q → 曹操×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_authors_without_cognition`

- 已关联 telemetry/轨迹决策：918/918；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 260 | 149/32.349 | 结束出牌×111；使用「古锭刀」♠A×7；使用「寒冰剑」♠2×7 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 109 | 109/12.633 | 使用「乐不思蜀」♠6 → 曹操×3；使用「决斗」♦A → 曹操×3；使用「无中生有」♥8×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 87 | 87/11.483 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「顺手牵羊」♠3 → 曹操×3 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 52 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 48 | 24/0.000 | 是×24；董卓的的卢×3；董卓的藤甲×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 46 | 46/10.087 | 使用「兵粮寸断」♠10 → 董卓×2；使用「杀」♦9 → 董卓×2；使用「桃」♥3×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 42 | 18/0.000 | 打出「雷杀」♣5×4；打出「杀」♣7×3；打出「杀」♣J×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 41 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 37 | 7/0.000 | 打出「闪」♦J×6；打出「闪」♦10×4；打出「闪」♥2×3 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 31 | 26/6.154 | 「无懈可击」♠K×2；「朱雀羽扇」♦A×2；「闪」♥K×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_authors`

- 已关联 telemetry/轨迹决策：1115/1115；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 323 | 175/33.171 | 结束出牌×148；使用「仁王盾」♣2×8；使用「的卢」♣5×8 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 135 | 135/15.081 | 使用「乐不思蜀」♠6 → 曹操×3；使用「决斗」♦A → 曹操×3；使用「杀」♣9 → 曹操×3 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 86 | 86/11.674 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「顺手牵羊」♠3 → 曹操×3 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 58 | 29/0.000 | 是×29；董卓的的卢×5；董卓的藤甲×4 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 55 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 52 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 50 | 8/0.000 | 打出「闪」♦J×7；打出「闪」♦7×6；打出「闪」♥K×4 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 46 | 21/0.000 | 打出「雷杀」♣5×4；打出「杀」♣7×3；打出「杀」♣J×3 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 40 | 33/6.970 | 「无懈可击」♠K×2；「朱雀羽扇」♦A×2；「闪」♥K×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 33 | 33/9.242 | 谋刺：将「的卢」♣5当【杀】使用 → 董卓×3；使用「杀」♣J → 曹操×2；使用「火攻」♦Q → 曹操×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `224`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| uniform | development-terminal:identity_victory=8 | 无 capped |
| structured | development-terminal:identity_victory=8 | 无 capped |
| belief_with_cognition | development-terminal:identity_victory=8 | 无 capped |
| recommended_authors_without_cognition | development-terminal:identity_victory=8 | 无 capped |
| recommended_authors | development-terminal:identity_victory=8 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `uniform` 的边际胜率基线：24/64 = 0.375。
- `structured` 的边际胜率基线：30/64 = 0.469。
- `belief_with_cognition` 的边际胜率基线：30/64 = 0.469。
- `recommended_authors_without_cognition` 的边际胜率基线：31/64 = 0.484。
- `recommended_authors` 的边际胜率基线：30/64 = 0.469。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| uniform | role | lord | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | role | loyalist | 4 | 16 | 0.250 | -0.125 | 0.102–0.495 | 0 |
| uniform | role | rebel | 16 | 32 | 0.500 | +0.125 | 0.336–0.664 | 0 |
| uniform | role | renegade | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | seat | 1 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | seat | 2 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | seat | 3 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | seat | 4 | 4 | 8 | 0.500 | +0.125 | 0.215–0.785 | 0 |
| uniform | seat | 5 | 4 | 8 | 0.500 | +0.125 | 0.215–0.785 | 0 |
| uniform | seat | 6 | 4 | 8 | 0.500 | +0.125 | 0.215–0.785 | 0 |
| uniform | seat | 7 | 4 | 8 | 0.500 | +0.125 | 0.215–0.785 | 0 |
| uniform | seat | 8 | 2 | 8 | 0.250 | -0.125 | 0.071–0.591 | 0 |
| uniform | general | 曹操 | 10 | 32 | 0.312 | -0.062 | 0.180–0.486 | 0 |
| uniform | general | 董卓 | 14 | 32 | 0.438 | +0.062 | 0.282–0.607 | 0 |
| structured | role | lord | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| structured | role | loyalist | 4 | 16 | 0.250 | -0.219 | 0.102–0.495 | 0 |
| structured | role | rebel | 24 | 32 | 0.750 | +0.281 | 0.579–0.867 | 0 |
| structured | role | renegade | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| structured | seat | 1 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| structured | seat | 2 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| structured | seat | 3 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| structured | seat | 4 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| structured | seat | 5 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| structured | seat | 6 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| structured | seat | 7 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| structured | seat | 8 | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| structured | general | 曹操 | 12 | 32 | 0.375 | -0.094 | 0.229–0.547 | 0 |
| structured | general | 董卓 | 18 | 32 | 0.562 | +0.094 | 0.393–0.718 | 0 |
| belief_with_cognition | role | lord | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| belief_with_cognition | role | loyalist | 4 | 16 | 0.250 | -0.219 | 0.102–0.495 | 0 |
| belief_with_cognition | role | rebel | 24 | 32 | 0.750 | +0.281 | 0.579–0.867 | 0 |
| belief_with_cognition | role | renegade | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 1 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| belief_with_cognition | seat | 2 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| belief_with_cognition | seat | 3 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| belief_with_cognition | seat | 4 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 5 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 6 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 7 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 8 | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| belief_with_cognition | general | 曹操 | 12 | 32 | 0.375 | -0.094 | 0.229–0.547 | 0 |
| belief_with_cognition | general | 董卓 | 18 | 32 | 0.562 | +0.094 | 0.393–0.718 | 0 |
| recommended_authors_without_cognition | role | lord | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| recommended_authors_without_cognition | role | loyalist | 2 | 16 | 0.125 | -0.359 | 0.035–0.360 | 0 |
| recommended_authors_without_cognition | role | rebel | 28 | 32 | 0.875 | +0.391 | 0.719–0.950 | 0 |
| recommended_authors_without_cognition | role | renegade | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 1 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| recommended_authors_without_cognition | seat | 2 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| recommended_authors_without_cognition | seat | 3 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| recommended_authors_without_cognition | seat | 4 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| recommended_authors_without_cognition | seat | 5 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| recommended_authors_without_cognition | seat | 6 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| recommended_authors_without_cognition | seat | 7 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| recommended_authors_without_cognition | seat | 8 | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | general | 曹操 | 10 | 32 | 0.312 | -0.172 | 0.180–0.486 | 0 |
| recommended_authors_without_cognition | general | 董卓 | 21 | 32 | 0.656 | +0.172 | 0.483–0.796 | 0 |
| recommended_authors | role | lord | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors | role | loyalist | 4 | 16 | 0.250 | -0.219 | 0.102–0.495 | 0 |
| recommended_authors | role | rebel | 24 | 32 | 0.750 | +0.281 | 0.579–0.867 | 0 |
| recommended_authors | role | renegade | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| recommended_authors | seat | 1 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors | seat | 2 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors | seat | 3 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors | seat | 4 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors | seat | 5 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors | seat | 6 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors | seat | 7 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors | seat | 8 | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| recommended_authors | general | 曹操 | 12 | 32 | 0.375 | -0.094 | 0.229–0.547 | 0 |
| recommended_authors | general | 董卓 | 18 | 32 | 0.562 | +0.094 | 0.393–0.718 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 84 | 84 | 494 | 48 | 48/47/1 |
| structured | 0 | 73 | 73 | 359 | 70 | 70/67/3 |
| belief_with_cognition | 0 | 71 | 71 | 372 | 71 | 71/69/2 |
| recommended_authors_without_cognition | 0 | 61 | 61 | 340 | 59 | 59/55/4 |
| recommended_authors | 0 | 71 | 71 | 372 | 71 | 71/69/2 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| structured | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| belief_with_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors_without_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 174.500/30.000/63.000；牌移动 2623，摸牌 799，其他目标选择 505，响应接受率 0.498，平均决策 164.375，平均嵌套 resolution 深度 6.500。
- `structured`：平均阶段/回合/行动 113.250/19.500/63.000；牌移动 2219，摸牌 638，其他目标选择 424，响应接受率 0.184，平均决策 188.625，平均嵌套 resolution 深度 6.250。
- `belief_with_cognition`：平均阶段/回合/行动 119.750/20.750/63.875；牌移动 2248，摸牌 641，其他目标选择 438，响应接受率 0.571，平均决策 139.375，平均嵌套 resolution 深度 6.250。
- `recommended_authors_without_cognition`：平均阶段/回合/行动 91.750/15.875/53.125；牌移动 1899，摸牌 558，其他目标选择 374，响应接受率 0.584，平均决策 114.750，平均嵌套 resolution 深度 6.250。
- `recommended_authors`：平均阶段/回合/行动 119.750/20.750/63.875；牌移动 2248，摸牌 641，其他目标选择 438，响应接受率 0.571，平均决策 139.375，平均嵌套 resolution 深度 6.250。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：2/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 12, '2': -70, '3': -10, '4': 19, '5': -6, '6': -2, '7': 40, '8': 17}, 'sum': 0, 'positive_seeds': 4, 'zero_seeds': 0, 'negative_seeds': 4}
- 资源/行为配对差合计：牌移动 404，摸牌 161，伤害 30，治疗 8，其他目标 81，接受响应 -7（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 11，虚拟牌提交配对差合计 -22。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 1, '2': -46, '3': 13, '4': 28, '5': -4, '6': -13, '7': 17, '8': 11}, 'sum': 7, 'positive_seeds': 5, 'zero_seeds': 0, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 29，摸牌 3，伤害 0，治疗 1，其他目标 14，接受响应 28（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -2，虚拟牌提交配对差合计 1。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：7/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 1, '2': -46, '3': 13, '4': -33, '5': -4, '6': -13, '7': -8, '8': 11}, 'sum': -79, 'positive_seeds': 3, 'zero_seeds': 0, 'negative_seeds': 5}
- 资源/行为配对差合计：牌移动 -320，摸牌 -80，伤害 -26，治疗 -12，其他目标 -50，接受响应 8（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -12，虚拟牌提交配对差合计 -11。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 1, '2': -46, '3': 13, '4': 28, '5': -4, '6': -13, '7': 17, '8': 11}, 'sum': 7, 'positive_seeds': 5, 'zero_seeds': 0, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 29，摸牌 3，伤害 0，治疗 1，其他目标 14，接受响应 28（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -2，虚拟牌提交配对差合计 1。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `structured` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 6/8 | 7 | 无 |
| `structured` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 6/8 | 7 | 无 |
| `recommended_authors_without_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 86 | 无 |
| `belief_with_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, belief_with_cognition=True, recommended_authors_without_cognition=True, recommended_authors=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
