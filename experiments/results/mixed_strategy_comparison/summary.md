# 策略对照开发实验：mixed-original-designs-strategy-comparison-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 预算：`max_phases=384`，`max_actions=1000`，`max_effects=50000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-complete.1#1ce5cf7e66212ce74f46315f64a9b0133f526f7685c95cc2074481afa032727f;diy.user-design.dong-zhuo==snapshot-2026-12-19-complete.1#7e48100506faf3e558db586331afdfa05398134a65efcab8f84a148070ef80eb`
- 八席：曹操, 曹操, 曹操, 曹操, 董卓, 董卓, 董卓, 董卓

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| uniform | uniform@1 | 8 | 0 | 0 | 653/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| structured | structured-development@1 | 8 | 0 | 0 | 701/0 | 不可用 | 不可用 | {} | 不可用 | {} |
| belief_with_cognition | belief-structured@8+8@311af74b5198d895+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 8 | 0 | 0 | 669/0 | 0.347 | 0.653 | {'baseline_nullify_decline': 33, 'no_cognitive_contribution': 404} | 0.000 | {} |
| recommended_authors_without_cognition | diy.user-design.cao-cao.recommended@6+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:8e0281a69151, diy.user-design.dong-zhuo.recommended@4+8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:8e0281a69151 | 8 | 0 | 0 | 639/0 | 0.355 | 0.645 | {'baseline_nullify_decline': 21, 'no_cognitive_contribution': 391} | 0.000 | {} |
| recommended_authors | diy.user-design.cao-cao.recommended@6+8+8@5322d632fcc98fde+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:311af74b5198, diy.user-design.dong-zhuo.recommended@4+8+8@5322d632fcc98fde+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18+bundle:311af74b5198 | 8 | 0 | 0 | 669/0 | 0.347 | 0.653 | {'baseline_nullify_decline': 33, 'no_cognitive_contribution': 404} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `belief_with_cognition`

- 已关联 telemetry/轨迹决策：669/669；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 117 | 117/0.000 | 发动【暴袭】×117 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 117 | 0/不可用 | 「闪」♦7×6；「贯石斧」♦5×3；「闪」♦J×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 88 | 37/49.459 | 结束出牌×51；使用「酒」♦9×3；使用「古锭刀」♠A×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 52 | 52/9.019 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3；使用「火杀」♥10 → 曹操×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 33 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 33 | 1/0.000 | 使用「无懈可击」♠K×2；使用「无懈可击」♣Q×2；使用「无懈可击」♣K×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 23 | 23/6.522 | 使用「南蛮入侵」♠K → 曹操×2；使用「桃」♥7×2；使用「万箭齐发」♥A → 曹操、曹操、董卓×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 19 | 14/9.286 | 「乐不思蜀」♣6×1；「南蛮入侵」♠7×1；「方天画戟」♦Q×1 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 16 | 8/0.000 | 是×8；董卓的八卦阵×2；董卓的麒麟弓×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 16 | 0/不可用 | 使用「无懈可击」♠K×1；使用「无懈可击」♣K×1；使用「无懈可击」♥K×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 5，decision `2`，seq `227`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/activate` 选择「发动【暴袭】」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。
  - 种子 `1`，玩家 5，decision `3`，seq `230`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/discard` 选择「「无中生有」♥9」；来源 无；fallback no_cognitive_contribution。

### `recommended_authors_without_cognition`

- 已关联 telemetry/轨迹决策：639/639；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 112 | 112/0.000 | 发动【暴袭】×112 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 112 | 0/不可用 | 「闪」♦7×4；「贯石斧」♦5×3；「酒」♣3×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 88 | 41/43.659 | 结束出牌×47；使用「桃」♥3×3；使用「爪黄飞电」♥K×3 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 65 | 65/10.385 | 使用「桃」♦2×3；谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×3；使用「无中生有」♥9×2 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 51 | 51/8.000 | 使用「乐不思蜀」♠6 → 曹操×2；使用「乐不思蜀」♣6 → 董卓×2；使用「杀」♠10 → 董卓×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 40 | 1/0.000 | 使用「无懈可击」♠K×3；使用「无懈可击」♣K×2；使用「无懈可击」♣Q×2 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 21 | 0/不可用 | — |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 16 | 12/7.917 | 「乐不思蜀」♣6×1；「南蛮入侵」♠7×1；「无懈可击」♠K×1 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 14 | 7/0.000 | 是×7；董卓的爪黄飞电×2；董卓的藤甲×2 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee` | 无 | 13 | 13/26.385 | 使用「五谷丰登」♥4 → 曹操、曹操、董卓、董卓×1；使用「五谷丰登」♥4 → 董卓、曹操×1；使用「杀」♣3 → 董卓×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 103 / 次优 103，边际 0（比较 25 项）。
  - 种子 `1`，玩家 5，decision `2`，seq `227`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/activate` 选择「发动【暴袭】」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。
  - 种子 `1`，玩家 5，decision `3`，seq `230`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/discard` 选择「「无中生有」♥9」；来源 无；fallback no_cognitive_contribution。

### `recommended_authors`

- 已关联 telemetry/轨迹决策：669/669；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 117 | 117/0.000 | 发动【暴袭】×117 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 117 | 0/不可用 | 「闪」♦7×6；「贯石斧」♦5×3；「闪」♦J×3 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 88 | 37/49.459 | 结束出牌×51；使用「酒」♦9×3；使用「古锭刀」♠A×2 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 52 | 52/9.019 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 曹操×4；使用「杀」♣9 → 曹操×3；使用「火杀」♥10 → 曹操×3 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 33 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 33 | 1/0.000 | 使用「无懈可击」♠K×2；使用「无懈可击」♣Q×2；使用「无懈可击」♣K×1 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 23 | 23/6.522 | 使用「南蛮入侵」♠K → 曹操×2；使用「桃」♥7×2；使用「万箭齐发」♥A → 曹操、曹操、董卓×1 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 19 | 14/9.286 | 「乐不思蜀」♣6×1；「南蛮入侵」♠7×1；「方天画戟」♦Q×1 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 16 | 8/0.000 | 是×8；董卓的八卦阵×2；董卓的麒麟弓×2 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 16 | 0/不可用 | 使用「无懈可击」♠K×1；使用「无懈可击」♣K×1；使用「无懈可击」♥K×1 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 115 / 次优 115，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.800（置信 0.550）：谋刺可见但当前没有可见装备材料，保留较低的潜在威胁估计；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 5，decision `2`，seq `227`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/activate` 选择「发动【暴袭】」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。
  - 种子 `1`，玩家 5，decision `3`，seq `230`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/discard` 选择「「无中生有」♥9」；来源 无；fallback no_cognitive_contribution。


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

- `uniform` 的边际胜率基线：30/64 = 0.469。
- `structured` 的边际胜率基线：32/64 = 0.500。
- `belief_with_cognition` 的边际胜率基线：29/64 = 0.453。
- `recommended_authors_without_cognition` 的边际胜率基线：32/64 = 0.500。
- `recommended_authors` 的边际胜率基线：29/64 = 0.453。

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
| uniform | general | diy.user_design.cao_cao | 12 | 32 | 0.375 | -0.094 | 0.229–0.547 | 0 |
| uniform | general | diy.user_design.dong_zhuo | 18 | 32 | 0.562 | +0.094 | 0.393–0.718 | 0 |
| structured | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| structured | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| structured | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| structured | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| structured | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| structured | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| structured | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| structured | general | diy.user_design.cao_cao | 8 | 32 | 0.250 | -0.250 | 0.133–0.421 | 0 |
| structured | general | diy.user_design.dong_zhuo | 24 | 32 | 0.750 | +0.250 | 0.579–0.867 | 0 |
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
| belief_with_cognition | general | diy.user_design.cao_cao | 7 | 32 | 0.219 | -0.234 | 0.110–0.388 | 0 |
| belief_with_cognition | general | diy.user_design.dong_zhuo | 22 | 32 | 0.688 | +0.234 | 0.514–0.820 | 0 |
| recommended_authors_without_cognition | role | lord | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | role | loyalist | 0 | 16 | 0.000 | -0.500 | 0.000–0.194 | 0 |
| recommended_authors_without_cognition | role | rebel | 32 | 32 | 1.000 | +0.500 | 0.893–1.000 | 0 |
| recommended_authors_without_cognition | role | renegade | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 1 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 2 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 3 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | seat | 4 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_authors_without_cognition | seat | 5 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_authors_without_cognition | seat | 6 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_authors_without_cognition | seat | 7 | 8 | 8 | 1.000 | +0.500 | 0.676–1.000 | 0 |
| recommended_authors_without_cognition | seat | 8 | 0 | 8 | 0.000 | -0.500 | 0.000–0.324 | 0 |
| recommended_authors_without_cognition | general | diy.user_design.cao_cao | 8 | 32 | 0.250 | -0.250 | 0.133–0.421 | 0 |
| recommended_authors_without_cognition | general | diy.user_design.dong_zhuo | 24 | 32 | 0.750 | +0.250 | 0.579–0.867 | 0 |
| recommended_authors | role | lord | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | role | loyalist | 0 | 16 | 0.000 | -0.453 | 0.000–0.194 | 0 |
| recommended_authors | role | rebel | 28 | 32 | 0.875 | +0.422 | 0.719–0.950 | 0 |
| recommended_authors | role | renegade | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| recommended_authors | seat | 1 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | seat | 2 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | seat | 3 | 0 | 8 | 0.000 | -0.453 | 0.000–0.324 | 0 |
| recommended_authors | seat | 4 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_authors | seat | 5 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_authors | seat | 6 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_authors | seat | 7 | 7 | 8 | 0.875 | +0.422 | 0.529–0.978 | 0 |
| recommended_authors | seat | 8 | 1 | 8 | 0.125 | -0.328 | 0.022–0.471 | 0 |
| recommended_authors | general | diy.user_design.cao_cao | 7 | 32 | 0.219 | -0.234 | 0.110–0.388 | 0 |
| recommended_authors | general | diy.user_design.dong_zhuo | 22 | 32 | 0.688 | +0.234 | 0.514–0.820 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 0 | 67 | 67 | 482 | 35 | 35/33/2 | 0/0 | 0/0 |
| structured | 0 | 40 | 40 | 256 | 24 | 24/24/0 | 0/0 | 0/0 |
| belief_with_cognition | 0 | 32 | 32 | 178 | 28 | 28/27/1 | 1/0 | 0/0 |
| recommended_authors_without_cognition | 0 | 54 | 54 | 302 | 30 | 30/29/1 | 0/0 | 0/0 |
| recommended_authors | 0 | 32 | 32 | 178 | 28 | 28/27/1 | 1/0 | 0/0 |
### `diy.user_design.dong_zhuo.bao_xi`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 176 | 0 | 0 | 0 | 0 | 0/0/0 | 5/96 | 95/0 |
| structured | 130 | 0 | 0 | 0 | 0 | 0/0/0 | 10/130 | 123/0 |
| belief_with_cognition | 117 | 0 | 0 | 0 | 0 | 0/0/0 | 5/117 | 109/0 |
| recommended_authors_without_cognition | 112 | 0 | 0 | 0 | 0 | 0/0/0 | 5/112 | 105/0 |
| recommended_authors | 117 | 0 | 0 | 0 | 0 | 0/0/0 | 5/117 | 109/0 |
### `diy.user_design.dong_zhuo.beng_huai`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 6 | 0 | 0 | 0 | 0 | 0/0/0 | 0/3 | 0/3 |
| structured | 5 | 0 | 0 | 0 | 0 | 0/0/0 | 0/5 | 0/0 |
| belief_with_cognition | 7 | 0 | 0 | 0 | 0 | 0/0/0 | 0/6 | 0/1 |
| recommended_authors_without_cognition | 7 | 0 | 0 | 0 | 0 | 0/0/0 | 0/7 | 0/0 |
| recommended_authors | 7 | 0 | 0 | 0 | 0 | 0/0/0 | 0/6 | 0/1 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 16 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| structured | 13 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| belief_with_cognition | 31 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| recommended_authors_without_cognition | 30 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| recommended_authors | 31 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `diy.user_design.dong_zhuo.ru_jing`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| uniform | 7 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| structured | 3 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| belief_with_cognition | 6 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| recommended_authors_without_cognition | 7 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| recommended_authors | 6 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 46.250/8.250/20.250；牌移动 1165，摸牌 495，其他目标选择 170，响应接受率 0.459，平均决策 81.625，平均嵌套 resolution 深度 5.875。
- `structured`：平均阶段/回合/行动 45.125/8.125/21.750；牌移动 1232，摸牌 487，其他目标选择 156，响应接受率 0.285，平均决策 87.625，平均嵌套 resolution 深度 5.375。
- `belief_with_cognition`：平均阶段/回合/行动 46.750/8.375/23.750；牌移动 1271，摸牌 512，其他目标选择 170，响应接受率 0.382，平均决策 83.625，平均嵌套 resolution 深度 5.000。
- `recommended_authors_without_cognition`：平均阶段/回合/行动 43.625/7.875/23.375；牌移动 1250，摸牌 513，其他目标选择 160，响应接受率 0.440，平均决策 79.875，平均嵌套 resolution 深度 5.000。
- `recommended_authors`：平均阶段/回合/行动 46.750/8.375/23.750；牌移动 1271，摸牌 512，其他目标选择 170，响应接受率 0.382，平均决策 83.625，平均嵌套 resolution 深度 5.000。

### `structured` → `uniform`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：6/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 8, '3': -28, '4': -18, '5': 12, '6': 2, '7': 14, '8': -2}, 'sum': -12, 'positive_seeds': 4, 'zero_seeds': 1, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 -67，摸牌 8，伤害 2，治疗 -20，其他目标 14，接受响应 2（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 27，虚拟牌提交配对差合计 11。
- `diy.user_design.dong_zhuo.bao_xi` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.beng_huai` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.ru_jing` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：7/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 9, '2': 7, '3': -1, '4': 11, '5': 14, '6': -12, '7': -3, '8': -9}, 'sum': 16, 'positive_seeds': 4, 'zero_seeds': 0, 'negative_seeds': 4}
- 资源/行为配对差合计：牌移动 39，摸牌 25，伤害 -1，治疗 4，其他目标 14，接受响应 4（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -8，虚拟牌提交配对差合计 4。
- `diy.user_design.dong_zhuo.bao_xi` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.beng_huai` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.ru_jing` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors_without_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：8/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 9, '2': 4, '3': 1, '4': 11, '5': 7, '6': -7, '7': -3, '8': -9}, 'sum': 13, 'positive_seeds': 5, 'zero_seeds': 0, 'negative_seeds': 3}
- 资源/行为配对差合计：牌移动 18，摸牌 26，伤害 -9，治疗 -2，其他目标 4，接受响应 8（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 14，虚拟牌提交配对差合计 6。
- `diy.user_design.dong_zhuo.bao_xi` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.beng_huai` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.ru_jing` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

### `structured` → `recommended_authors`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8]；同终局胜者：7/8。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 9, '2': 7, '3': -1, '4': 11, '5': 14, '6': -12, '7': -3, '8': -9}, 'sum': 16, 'positive_seeds': 4, 'zero_seeds': 0, 'negative_seeds': 4}
- 资源/行为配对差合计：牌移动 39，摸牌 25，伤害 -1，治疗 4，其他目标 14，接受响应 4（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -8，虚拟牌提交配对差合计 4。
- `diy.user_design.dong_zhuo.bao_xi` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.beng_huai` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.ru_jing` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `structured` | `belief_with_cognition` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 16 | 无 |
| `structured` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 16 | 无 |
| `recommended_authors_without_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 7/8 | 3 | 无 |
| `belief_with_cognition` | `recommended_authors` | [1, 2, 3, 4, 5, 6, 7, 8] | [1, 2, 3, 4, 5, 6, 7, 8] | 8/8 | 0 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, belief_with_cognition=True, recommended_authors_without_cognition=True, recommended_authors=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
