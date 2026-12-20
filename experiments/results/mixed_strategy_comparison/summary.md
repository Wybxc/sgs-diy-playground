# 策略对照开发实验：mixed-original-designs-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-partial.5#c2410f8cf37ae2425dc00f50920025614edab7fb2d941b8b58c7ee8c2b1b3f10`
- 八席：曹操, 曹操, 曹操, 曹操, 董卓, 董卓, 董卓, 董卓

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 672/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 546/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| belief_with_cognition | belief-structured@8+8@c3d0c02b0e09fe9c+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 601/0 | 0.348 | 0.652 | {'baseline_nullify_decline': 23, 'no_cognitive_contribution': 369} | 0.000 | {} |
| recommended_authors_without_cognition | diy.user-design.cao-cao.recommended@5+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:56f271fe7a56, diy.user-design.dong-zhuo.recommended@4+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:56f271fe7a56 | 8 | 0 | 0 | 575/0 | 0.348 | 0.652 | {'baseline_nullify_decline': 18, 'no_cognitive_contribution': 357} | 0.000 | {} |
| recommended_authors | diy.user-design.cao-cao.recommended@5+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:c3d0c02b0e09, diy.user-design.dong-zhuo.recommended@4+8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:c3d0c02b0e09 | 8 | 0 | 0 | 601/0 | 0.348 | 0.652 | {'baseline_nullify_decline': 23, 'no_cognitive_contribution': 369} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：601/601；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 100 | 100/0.000 | 发动【暴袭】×100 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 100 | 0/不可用 | 「贯石斧」♦5×3；「酒」♣3×3；「闪」♦7×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 92 | 53/31.132 | 结束出牌×39；使用「寒冰剑」♠2×4；使用「爪黄飞电」♥K×4 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 36 | 1/0.000 | 使用「无懈可击」♣K×2；使用「无懈可击」♥K×2；使用「无懈可击」♦Q×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 30 | 30/10.167 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 董卓×2；使用「乐不思蜀」♣6 → 曹操×1；使用「兵粮寸断」♣4 → 董卓×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 24 | 24/12.500 | 使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操×1；使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操、曹操×1；使用「乐不思蜀」♥6 → 曹操×1 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 23 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 21 | 1/0.000 | 使用「无懈可击」♠K×3；使用「无懈可击」♣Q×2；使用「无懈可击」♠J×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 20 | 20/16.550 | 使用「乐不思蜀」♣6 → 曹操×2；使用「兵粮寸断」♠10 → 曹操×2；使用「桃」♥7×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 16 | 11/10.909 | 「无懈可击」♠K×2；「乐不思蜀」♣6×1；「南蛮入侵」♠7×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `218`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `225`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_authors_without_cognition`

- 已关联 telemetry/轨迹决策：575/575；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 99 | 99/0.000 | 发动【暴袭】×99 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 99 | 0/不可用 | 「贯石斧」♦5×3；「酒」♣3×3；「闪」♦7×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 88 | 50/31.800 | 结束出牌×38；使用「寒冰剑」♠2×4；使用「爪黄飞电」♥K×4 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 64 | 64/12.922 | 使用「桃」♥7×3；使用「乐不思蜀」♣6 → 曹操×2；使用「兵粮寸断」♠10 → 曹操×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 33 | 1/0.000 | 使用「无懈可击」♣K×2；使用「无懈可击」♥K×2；使用「无懈可击」♦Q×2 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 31 | 31/14.484 | 使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操×1；使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操、曹操×1；使用「乐不思蜀」♥6 → 曹操×1 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 21 | 1/0.000 | 使用「无懈可击」♠K×3；使用「无懈可击」♣Q×2；使用「无懈可击」♠J×1 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 18 | 0/不可用 | — |
| `standard_military.basic/evade` | False | 无 | no_cognitive_contribution | 12 | 5/0.000 | 打出「闪」♦J×4；打出「闪」♥K×2；打出「闪」♦2×2 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-evidence:sgs.public-behavior.supports-lord@1#1362c8a53adb`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 12 | 12/29.333 | 使用「万箭齐发」♥A → 董卓、曹操×1；使用「杀」♠9 → 董卓×1；使用「杀」♣9 → 董卓×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
  - 种子 `1`，玩家 1，decision `2`，seq `218`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `225`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。

### `recommended_authors`

- 已关联 telemetry/轨迹决策：601/601；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 100 | 100/0.000 | 发动【暴袭】×100 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 100 | 0/不可用 | 「贯石斧」♦5×3；「酒」♣3×3；「闪」♦7×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 92 | 53/31.132 | 结束出牌×39；使用「寒冰剑」♠2×4；使用「爪黄飞电」♥K×4 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 36 | 1/0.000 | 使用「无懈可击」♣K×2；使用「无懈可击」♥K×2；使用「无懈可击」♦Q×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 30 | 30/10.167 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 董卓×2；使用「乐不思蜀」♣6 → 曹操×1；使用「兵粮寸断」♣4 → 董卓×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 24 | 24/12.500 | 使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操×1；使用「万箭齐发」♥A → 曹操、董卓、董卓、董卓、董卓、曹操、曹操×1；使用「乐不思蜀」♥6 → 曹操×1 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 23 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 21 | 1/0.000 | 使用「无懈可击」♠K×3；使用「无懈可击」♣Q×2；使用「无懈可击」♠J×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 20 | 20/16.550 | 使用「乐不思蜀」♣6 → 曹操×2；使用「兵粮寸断」♠10 → 曹操×2；使用「桃」♥7×2 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 16 | 11/10.909 | 「无懈可击」♠K×2；「乐不思蜀」♣6×1；「南蛮入侵」♠7×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `211`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `218`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `225`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。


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

- `uniform` 的边际胜率基线：31/64 = 0.484。
- `structured` 的边际胜率基线：29/64 = 0.453。
- `belief_with_cognition` 的边际胜率基线：28/64 = 0.438。
- `recommended_authors_without_cognition` 的边际胜率基线：31/64 = 0.484。
- `recommended_authors` 的边际胜率基线：28/64 = 0.438。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| uniform | role | lord | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| uniform | role | loyalist | 2 | 16 | 0.125 | -0.359 | 0.035–0.360 | 0 |
| uniform | role | rebel | 28 | 32 | 0.875 | +0.391 | 0.719–0.950 | 0 |
| uniform | role | renegade | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| uniform | seat | 1 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| uniform | seat | 2 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| uniform | seat | 3 | 1 | 8 | 0.125 | -0.359 | 0.022–0.471 | 0 |
| uniform | seat | 4 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| uniform | seat | 5 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| uniform | seat | 6 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| uniform | seat | 7 | 7 | 8 | 0.875 | +0.391 | 0.529–0.978 | 0 |
| uniform | seat | 8 | 0 | 8 | 0.000 | -0.484 | 0.000–0.324 | 0 |
| uniform | general | 曹操 | 10 | 32 | 0.312 | -0.172 | 0.180–0.486 | 0 |
| uniform | general | 董卓 | 21 | 32 | 0.656 | +0.172 | 0.483–0.796 | 0 |
| structured | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| structured | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| structured | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| structured | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| structured | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| structured | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| structured | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| structured | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| structured | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| structured | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| structured | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| structured | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| structured | general | 曹操 | 7 | 32 | 0.219 | -0.234 | 0.110–0.388 | 0 |
| structured | general | 董卓 | 22 | 32 | 0.688 | +0.234 | 0.514–0.820 | 0 |
| belief_with_cognition | role | lord | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | role | loyalist | 2 | 16 | 0.125 | -0.312 | 0.035–0.360 | 0 |
| belief_with_cognition | role | rebel | 24 | 32 | 0.750 | +0.312 | 0.579–0.867 | 0 |
| belief_with_cognition | role | renegade | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | seat | 1 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | seat | 2 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | seat | 3 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | seat | 4 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 5 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 6 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 7 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| belief_with_cognition | seat | 8 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| belief_with_cognition | general | 曹操 | 9 | 32 | 0.281 | -0.156 | 0.156–0.454 | 0 |
| belief_with_cognition | general | 董卓 | 19 | 32 | 0.594 | +0.156 | 0.423–0.745 | 0 |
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
| recommended_authors | role | lord | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | role | loyalist | 2 | 16 | 0.125 | -0.312 | 0.035–0.360 | 0 |
| recommended_authors | role | rebel | 24 | 32 | 0.750 | +0.312 | 0.579–0.867 | 0 |
| recommended_authors | role | renegade | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | seat | 1 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | seat | 2 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | seat | 3 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | seat | 4 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| recommended_authors | seat | 5 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| recommended_authors | seat | 6 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| recommended_authors | seat | 7 | 6 | 8 | 0.750 | +0.312 | 0.409–0.929 | 0 |
| recommended_authors | seat | 8 | 1 | 8 | 0.125 | -0.312 | 0.022–0.471 | 0 |
| recommended_authors | general | 曹操 | 9 | 32 | 0.281 | -0.156 | 0.156–0.454 | 0 |
| recommended_authors | general | 董卓 | 19 | 32 | 0.594 | +0.156 | 0.423–0.745 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 36 | 36 | 220 | 20 | 20/20/0 |
| structured | 0 | 16 | 16 | 79 | 14 | 14/14/0 |
| belief_with_cognition | 0 | 22 | 22 | 97 | 22 | 22/22/0 |
| recommended_authors_without_cognition | 0 | 21 | 21 | 95 | 21 | 21/21/0 |
| recommended_authors | 0 | 22 | 22 | 97 | 22 | 22/22/0 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| structured | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| belief_with_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors_without_cognition | 0 | 0 | 0 | 0 | 0 | 0/0/0 |
| recommended_authors | 0 | 0 | 0 | 0 | 0 | 0/0/0 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 49.625/8.750/20.500；牌移动 1119，摸牌 458，其他目标选择 166，响应接受率 0.388，平均决策 84.000，平均嵌套 resolution 深度 6.250。
- `structured`：平均阶段/回合/行动 30.125/5.500/18.625；牌移动 986，摸牌 404，其他目标选择 126，响应接受率 0.236，平均决策 68.250，平均嵌套 resolution 深度 5.125。
- `belief_with_cognition`：平均阶段/回合/行动 36.250/6.625/22.500；牌移动 1164，摸牌 447，其他目标选择 154，响应接受率 0.444，平均决策 75.125，平均嵌套 resolution 深度 5.250。
- `recommended_authors_without_cognition`：平均阶段/回合/行动 36.125/6.625/21.625；牌移动 1135，摸牌 445，其他目标选择 148，响应接受率 0.465，平均决策 71.875，平均嵌套 resolution 深度 5.250。
- `recommended_authors`：平均阶段/回合/行动 36.250/6.625/22.500；牌移动 1164，摸牌 447，其他目标选择 154，响应接受率 0.444，平均决策 75.125，平均嵌套 resolution 深度 5.250。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 15, '2': 13, '3': -31, '4': 12, '5': -19, '6': 6, '7': 3, '8': 16}, 'sum': 15, 'positive_seeds': 6, 'zero_seeds': 0, 'negative_seeds': 2}
- 资源/行为配对差合计：牌移动 133，摸牌 54，伤害 28，治疗 -3，其他目标 40，接受响应 3（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 20，虚拟牌提交配对差合计 6。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：5/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 10, '2': 37, '3': -26, '4': -6, '5': 4, '6': 11, '7': -1, '8': 2}, 'sum': 31, 'positive_seeds': 5, 'zero_seeds': 0, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 178，摸牌 43，伤害 10，治疗 -2，其他目标 28，接受响应 25（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 6，虚拟牌提交配对差合计 8。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 10, '2': 37, '3': -26, '4': -6, '5': -4, '6': 12, '7': -1, '8': 2}, 'sum': 24, 'positive_seeds': 4, 'zero_seeds': 0, 'negative_seeds': 4}
- 资源/行为配对差合计：牌移动 149，摸牌 41，伤害 7，治疗 -1，其他目标 22，接受响应 23（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 5，虚拟牌提交配对差合计 7。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：5/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 10, '2': 37, '3': -26, '4': -6, '5': 4, '6': 11, '7': -1, '8': 2}, 'sum': 31, 'positive_seeds': 5, 'zero_seeds': 0, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 178，摸牌 43，伤害 10，治疗 -2，其他目标 28，接受响应 25（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 6，虚拟牌提交配对差合计 8。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `structured` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 5/8 | 31 | 无 |
| `structured` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 5/8 | 31 | 无 |
| `recommended_authors_without_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 7 | 无 |
| `belief_with_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, belief_with_cognition=True, recommended_authors_without_cognition=True, recommended_authors=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
