# 策略对照开发实验：mixed-original-designs-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial.3#bc76237246e280676a3bd2bb4480a8454913da24666a023a8b8741d555b89921`
- 八席：曹操, 曹操, 曹操, 曹操, 董卓, 董卓, 董卓, 董卓

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 994/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 1058/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| belief_with_cognition | belief-structured@8+8@1f274cf191149737+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 850/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 36, 'no_cognitive_contribution': 421} | 0.000 | {} |
| recommended_authors_without_cognition | diy.user-design.cao-cao.recommended@5+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:2c8af78ad2f9, diy.user-design.dong-zhuo.recommended@4+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:2c8af78ad2f9 | 8 | 0 | 0 | 853/0 | 0.469 | 0.531 | {'baseline_nullify_decline': 27, 'no_cognitive_contribution': 426} | 0.000 | {} |
| recommended_authors | diy.user-design.cao-cao.recommended@5+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:1f274cf19114, diy.user-design.dong-zhuo.recommended@4+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:1f274cf19114 | 8 | 0 | 0 | 850/0 | 0.462 | 0.538 | {'baseline_nullify_decline': 36, 'no_cognitive_contribution': 421} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：850/850；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 223 | 136/31.507 | 结束出牌×87；使用「寒冰剑」♠2×7；使用「大宛」♠K×6 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 97 | 97/12.361 | 使用「乐不思蜀」♠6 → 曹操×3；使用「桃」♦2×3；使用「乐不思蜀」♣6 → 董卓×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 76 | 76/11.895 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「乐不思蜀」♣6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 48 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 44 | 42/23.690 | 失去1点体力×32；减1点体力上限×12 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 36 | 0/不可用 | — |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 34 | 17/0.000 | 是×17；董卓的朱雀羽扇×2；董卓的爪黄飞电×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 32 | 27/7.037 | 「无懈可击」♠K×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 31 | 11/0.000 | 打出「杀」♣J×3；打出「杀」♣5×2；打出「杀」♣7×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 22 | 5/0.000 | 打出「闪」♥Q×3；打出「闪」♥2×2；打出「闪」♥8×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `232`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「白银狮子」♣A」；来源 无；fallback no_cognitive_contribution；策略评分 选中 65 / 次优 65，边际 0（比较 4 项）。

### `recommended_authors_without_cognition`

- 已关联 telemetry/轨迹决策：853/853；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 221 | 131/35.191 | 结束出牌×90；使用「雌雄双股剑」♠2×7；使用「寒冰剑」♠2×6 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 117 | 117/13.786 | 使用「乐不思蜀」♠6 → 曹操×3；使用「无中生有」♥8×3；使用「桃」♦2×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 91 | 91/12.264 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「顺手牵羊」♠3 → 曹操×3 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 48 | 48/23.958 | 失去1点体力×31；减1点体力上限×17 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 48 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 41 | 34/7.647 | 「无懈可击」♠K×2；「朱雀羽扇」♦A×2；「杀」♣J×2 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 36 | 18/0.000 | 是×18；董卓的朱雀羽扇×2；董卓的爪黄飞电×2 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 32 | 11/0.000 | 打出「杀」♣J×3；打出「杀」♣4×2；打出「杀」♣5×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 27 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 25 | 7/0.000 | 打出「闪」♥Q×3；打出「闪」♦7×3；打出「闪」♥2×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `232`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「白银狮子」♣A」；来源 无；fallback no_cognitive_contribution；策略评分 选中 65 / 次优 65，边际 0（比较 4 项）。

### `recommended_authors`

- 已关联 telemetry/轨迹决策：850/850；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 223 | 136/31.507 | 结束出牌×87；使用「寒冰剑」♠2×7；使用「大宛」♠K×6 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 97 | 97/12.361 | 使用「乐不思蜀」♠6 → 曹操×3；使用「桃」♦2×3；使用「乐不思蜀」♣6 → 董卓×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 76 | 76/11.895 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「过河拆桥」♣4 → 曹操×3；使用「乐不思蜀」♣6 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 48 | 0/不可用 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×3；使用「无懈可击」♣Q×3 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 44 | 42/23.690 | 失去1点体力×32；减1点体力上限×12 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 36 | 0/不可用 | — |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 34 | 17/0.000 | 是×17；董卓的朱雀羽扇×2；董卓的爪黄飞电×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 32 | 27/7.037 | 「无懈可击」♠K×2；「闪」♥K×2；「万箭齐发」♥A×1 |
| `standard_military.tricks/savage_slash` | False | 无 | no_cognitive_contribution | 31 | 11/0.000 | 打出「杀」♣J×3；打出「杀」♣5×2；打出「杀」♣7×2 |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 22 | 5/0.000 | 打出「闪」♥Q×3；打出「闪」♥2×2；打出「闪」♥8×2 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 3.900（置信 0.650）：僭极可见：7 名存活对手体力上限不超过持有者，其用牌时的响应压制提高威胁估计；`PlayerAssessmentQuery`←`diy.user_design.dong_zhuo.cross_skill.cognition@1` 评分 -0.800（置信 0.550）：崩坏与僭极同时公开：觉醒后的持续体力消耗降低后续成长估计。
  - 种子 `1`，玩家 1，decision `2`，seq `217`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `232`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「白银狮子」♣A」；来源 无；fallback no_cognitive_contribution；策略评分 选中 65 / 次优 65，边际 0（比较 4 项）。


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

- `uniform` 的边际胜率基线：29/64 = 0.453。
- `structured` 的边际胜率基线：26/64 = 0.406。
- `belief_with_cognition` 的边际胜率基线：29/64 = 0.453。
- `recommended_authors_without_cognition` 的边际胜率基线：30/64 = 0.469。
- `recommended_authors` 的边际胜率基线：29/64 = 0.453。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| uniform | role | lord | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| uniform | role | loyalist | 6 | 16 | 0.375 | -0.078 | 0.185–0.614 | 0 |
| uniform | role | rebel | 20 | 32 | 0.625 | +0.172 | 0.453–0.771 | 0 |
| uniform | role | renegade | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| uniform | seat | 1 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| uniform | seat | 2 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| uniform | seat | 3 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| uniform | seat | 4 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| uniform | seat | 5 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| uniform | seat | 6 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| uniform | seat | 7 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| uniform | seat | 8 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| uniform | general | 曹操 | 14 | 32 | 0.438 | -0.016 | 0.282–0.607 | 0 |
| uniform | general | 董卓 | 15 | 32 | 0.469 | +0.016 | 0.309–0.636 | 0 |
| structured | role | lord | 3 | 8 | 0.375 | -0.031 | 0.137–0.694 | 0 |
| structured | role | loyalist | 6 | 16 | 0.375 | -0.031 | 0.185–0.614 | 0 |
| structured | role | rebel | 16 | 32 | 0.500 | +0.094 | 0.336–0.664 | 0 |
| structured | role | renegade | 1 | 8 | 0.125 | -0.281 | 0.022–0.471 | 0 |
| structured | seat | 1 | 3 | 8 | 0.375 | -0.031 | 0.137–0.694 | 0 |
| structured | seat | 2 | 3 | 8 | 0.375 | -0.031 | 0.137–0.694 | 0 |
| structured | seat | 3 | 3 | 8 | 0.375 | -0.031 | 0.137–0.694 | 0 |
| structured | seat | 4 | 4 | 8 | 0.500 | +0.094 | 0.215–0.785 | 0 |
| structured | seat | 5 | 4 | 8 | 0.500 | +0.094 | 0.215–0.785 | 0 |
| structured | seat | 6 | 4 | 8 | 0.500 | +0.094 | 0.215–0.785 | 0 |
| structured | seat | 7 | 4 | 8 | 0.500 | +0.094 | 0.215–0.785 | 0 |
| structured | seat | 8 | 1 | 8 | 0.125 | -0.281 | 0.022–0.471 | 0 |
| structured | general | 曹操 | 13 | 32 | 0.406 | +0.000 | 0.255–0.577 | 0 |
| structured | general | 董卓 | 13 | 32 | 0.406 | +0.000 | 0.255–0.577 | 0 |
| belief_with_cognition | role | lord | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| belief_with_cognition | role | loyalist | 6 | 16 | 0.375 | -0.078 | 0.185–0.614 | 0 |
| belief_with_cognition | role | rebel | 20 | 32 | 0.625 | +0.172 | 0.453–0.771 | 0 |
| belief_with_cognition | role | renegade | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | seat | 1 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| belief_with_cognition | seat | 2 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| belief_with_cognition | seat | 3 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| belief_with_cognition | seat | 4 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| belief_with_cognition | seat | 5 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| belief_with_cognition | seat | 6 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| belief_with_cognition | seat | 7 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| belief_with_cognition | seat | 8 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| belief_with_cognition | general | 曹操 | 14 | 32 | 0.438 | -0.016 | 0.282–0.607 | 0 |
| belief_with_cognition | general | 董卓 | 15 | 32 | 0.469 | +0.016 | 0.309–0.636 | 0 |
| recommended_authors_without_cognition | role | lord | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors_without_cognition | role | loyalist | 4 | 16 | 0.250 | -0.219 | 0.102–0.495 | 0 |
| recommended_authors_without_cognition | role | rebel | 24 | 32 | 0.750 | +0.281 | 0.579–0.867 | 0 |
| recommended_authors_without_cognition | role | renegade | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 1 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors_without_cognition | seat | 2 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors_without_cognition | seat | 3 | 2 | 8 | 0.250 | -0.219 | 0.071–0.591 | 0 |
| recommended_authors_without_cognition | seat | 4 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors_without_cognition | seat | 5 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors_without_cognition | seat | 6 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors_without_cognition | seat | 7 | 6 | 8 | 0.750 | +0.281 | 0.409–0.929 | 0 |
| recommended_authors_without_cognition | seat | 8 | 0 | 8 | 0.000 | -0.469 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | general | 曹操 | 12 | 32 | 0.375 | -0.094 | 0.229–0.547 | 0 |
| recommended_authors_without_cognition | general | 董卓 | 18 | 32 | 0.562 | +0.094 | 0.393–0.718 | 0 |
| recommended_authors | role | lord | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| recommended_authors | role | loyalist | 6 | 16 | 0.375 | -0.078 | 0.185–0.614 | 0 |
| recommended_authors | role | rebel | 20 | 32 | 0.625 | +0.172 | 0.453–0.771 | 0 |
| recommended_authors | role | renegade | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | seat | 1 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| recommended_authors | seat | 2 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| recommended_authors | seat | 3 | 3 | 8 | 0.375 | -0.078 | 0.137–0.694 | 0 |
| recommended_authors | seat | 4 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| recommended_authors | seat | 5 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| recommended_authors | seat | 6 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| recommended_authors | seat | 7 | 5 | 8 | 0.625 | +0.172 | 0.306–0.863 | 0 |
| recommended_authors | seat | 8 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | general | 曹操 | 14 | 32 | 0.438 | -0.016 | 0.282–0.607 | 0 |
| recommended_authors | general | 董卓 | 15 | 32 | 0.469 | +0.016 | 0.309–0.636 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 61 | 61 | 337 | 39 | 39/36/3 |
| structured | 0 | 57 | 57 | 288 | 54 | 54/51/3 |
| belief_with_cognition | 0 | 54 | 54 | 276 | 54 | 54/52/2 |
| recommended_authors_without_cognition | 0 | 52 | 52 | 282 | 50 | 50/48/2 |
| recommended_authors | 0 | 54 | 54 | 276 | 54 | 54/52/2 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| structured | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| belief_with_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors_without_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 119.500/20.625/47.750；牌移动 2027，摸牌 634，其他目标选择 382，响应接受率 0.492，平均决策 124.250，平均嵌套 resolution 深度 6.750。
- `structured`：平均阶段/回合/行动 73.125/12.625/49.875；牌移动 1760，摸牌 534，其他目标选择 346，响应接受率 0.198，平均决策 132.250，平均嵌套 resolution 深度 6.250。
- `belief_with_cognition`：平均阶段/回合/行动 72.125/12.500/48.875；牌移动 1725，摸牌 526，其他目标选择 355，响应接受率 0.508，平均决策 106.250，平均嵌套 resolution 深度 5.875。
- `recommended_authors_without_cognition`：平均阶段/回合/行动 73.625/12.875/48.875；牌移动 1742，摸牌 504，其他目标选择 360，响应接受率 0.528，平均决策 106.625，平均嵌套 resolution 深度 5.875。
- `recommended_authors`：平均阶段/回合/行动 72.125/12.500/48.875；牌移动 1725，摸牌 526，其他目标选择 355，响应接受率 0.508，平均决策 106.250，平均嵌套 resolution 深度 5.875。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：4/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 7, '2': 7, '3': 18, '4': -35, '5': -4, '6': 9, '7': -13, '8': -6}, 'sum': -17, 'positive_seeds': 4, 'zero_seeds': 0, 'negative_seeds': 4}
- 资源/行为配对差合计：牌移动 267，摸牌 100，伤害 13，治疗 -2，其他目标 36，接受响应 -9（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 4，虚拟牌提交配对差合计 -15。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：5/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 6, '2': -8, '3': 23, '4': -16, '5': 9, '6': -5, '7': -9, '8': -8}, 'sum': -8, 'positive_seeds': 3, 'zero_seeds': 0, 'negative_seeds': 5}
- 资源/行为配对差合计：牌移动 -35，摸牌 -8，伤害 -6，治疗 -1，其他目标 9，接受响应 20（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -3，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': -7, '2': -8, '3': 23, '4': 19, '5': 9, '6': -22, '7': -14, '8': -8}, 'sum': -8, 'positive_seeds': 3, 'zero_seeds': 0, 'negative_seeds': 5}
- 资源/行为配对差合计：牌移动 -18，摸牌 -30，伤害 -18，治疗 -4，其他目标 14，接受响应 22（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -5，虚拟牌提交配对差合计 -4。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：5/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 6, '2': -8, '3': 23, '4': -16, '5': 9, '6': -5, '7': -9, '8': -8}, 'sum': -8, 'positive_seeds': 3, 'zero_seeds': 0, 'negative_seeds': 5}
- 资源/行为配对差合计：牌移动 -35，摸牌 -8，伤害 -6，治疗 -1，其他目标 9，接受响应 20（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -3，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `structured` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 5/8 | -8 | 无 |
| `structured` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 5/8 | -8 | 无 |
| `recommended_authors_without_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 0 | 无 |
| `belief_with_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, belief_with_cognition=True, recommended_authors_without_cognition=True, recommended_authors=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
