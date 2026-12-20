# 策略对照开发实验：mixed-roster-cognition-completion-blocked-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 场景块：64 个独立合法身份/座次/阵容块；种子：1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64
- 预算：`max_phases=384`，`max_actions=1000`
- 内容版本：`diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9;diy.user-design.dong-zhuo==snapshot-2026-12-19-complete.1#7e48100506faf3e558db586331afdfa05398134a65efcab8f84a148070ef80eb`
- 研究问题：mixed-roster-other-seat-cognition-completion — 在固定四曹操四董卓混合阵容与预定义合法身份/座次块中，保持焦点座位公共认知环境完整，仅为其余七席补全两位作者发布的公开认知启发式时，焦点座位终局宣胜概率是否变化？
- 处理因子：`other_seat_authored_public_cognition`；主指标：`focus_seat_win`；配对键：`block_id+seed`；分析单位：independent scenario block with one predeclared focus-seat outcome
- 纳入规则：所有预定义场景块均纳入状态、终局概率与最坏/最好界；主配对估计仅使用两臂均为可分类非平局正常终局的块。每个块为独立分析单位，不把同局八个座位当独立样本；另按焦点身份与焦点武将分层描述。
- 随机机制：independent SeededChanceOracle per game seeded from its block seed；共同随机数耦合：False；同一块配对共享身份/座次/阵容/种子与预算，但不保证不同决策后的随机路径一致。

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| other_seats_without_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18, belief-structured@8+8@e3b0c44298fc1c14+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 5190/0 | 0.354 | 0.646 | {'baseline_nullify_decline': 250, 'no_cognitive_contribution': 3104} | 0.000 | {} |
| other_seats_full_authored_cognition | belief-structured@8+8@17c9ace9716f7421+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 5392/0 | 0.355 | 0.645 | {'baseline_nullify_decline': 258, 'no_cognitive_contribution': 3222} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `other_seats_without_authored_cognition`

- 已关联 telemetry/轨迹决策：5190/5190；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 919 | 561/33.164 | 结束出牌×358；使用「雌雄双股剑」♠2×21；使用「朱雀羽扇」♦A×19 |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 714 | 714/0.000 | 发动【暴袭】×714 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 714 | 0/不可用 | 「闪」♦J×16；「木牛流马」♦5×14；「闪」♦7×13 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 427 | 427/11.185 | 使用「火攻」♦Q → 董卓×8；谋刺：将「寒冰剑」♠2当【杀】使用 → 董卓×8；使用「杀」♣2 → 董卓×7 |
| `standard_military.play_action` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 308 | 308/9.610 | 使用「乐不思蜀」♥6 → 曹操×7；使用「火攻」♥3 → 曹操×7；使用「决斗」♣A → 董卓×6 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 250 | 0/不可用 | — |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 150 | 125/7.840 | 「杀」♠10×5；「乐不思蜀」♣6×3；「无懈可击」♠K×3 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 138 | 69/0.000 | 是×69；董卓的藤甲×7；董卓的八卦阵×6 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 132 | 2/0.000 | 使用「无懈可击」♠J×8；使用「无懈可击」♠K×8；使用「无懈可击」♣Q×7 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 129 | 3/0.000 | 使用「桃」♥5×7；使用「桃」♥Q×7；使用「桃」♦Q×6 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `213`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `2`，玩家 1，decision `1`，seq `213`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「无中生有」♥J」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 110 / 次优 103，边际 7（比较 8 项）。
  - 种子 `33`，玩家 1，decision `1`，seq `224`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「火杀」♥4 → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 106 / 次优 106，边际 0（比较 14 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零；`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。

### `other_seats_full_authored_cognition`

- 已关联 telemetry/轨迹决策：5392/5392；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 964 | 581/33.270 | 结束出牌×383；使用「雌雄双股剑」♠2×22；使用「白银狮子」♣A×21 |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 720 | 720/0.000 | 发动【暴袭】×720 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 720 | 0/不可用 | 「闪」♦J×16；「木牛流马」♦5×15；「闪」♥2×13 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 258 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 244 | 244/13.869 | 使用「火攻」♦Q → 董卓×6；使用「过河拆桥」♥Q → 董卓×5；谋刺：将「白银狮子」♣A当【杀】使用 → 董卓×5 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 170 | 140/8.607 | 「乐不思蜀」♣6×4；「无懈可击」♠K×4；「杀」♠10×4 |
| `diy.user_design.cao_cao.mou_ci/take_equipment` | False | 无 | no_cognitive_contribution | 152 | 76/0.000 | 是×76；董卓的藤甲×7；董卓的八卦阵×6 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 136 | 136/10.081 | 谋刺：将「寒冰剑」♠2当【杀】使用 → 董卓×4；使用「杀」♣10 → 曹操×3；使用「杀」♣9 → 董卓×3 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 130 | 3/0.000 | 使用「桃」♥5×7；使用「桃」♥Q×7；使用「桃」♦Q×6 |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 130 | 2/0.000 | 使用「无懈可击」♠K×9；使用「无懈可击」♠J×8；使用「无懈可击」♣Q×7 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `213`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 曹操」；来源 `diy.user_design.cao_cao.mou_ci.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 83 / 次优 83，边际 0（比较 11 项）。
    - 策略评估：`PlayerAssessmentQuery`←`diy.user_design.cao_cao.mou_ci.cognition@2` 评分 0.800（置信 0.550）：谋刺可见但当前没有公开装备材料，保留较低的潜在威胁估计。
  - 种子 `1`，玩家 1，decision `2`，seq `220`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。
  - 种子 `1`，玩家 1，decision `4`，seq `227`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 无；fallback baseline_nullify_decline。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| other_seats_without_authored_cognition | development-terminal:identity_victory=64 | 无 capped |
| other_seats_full_authored_cognition | development-terminal:identity_victory=64 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；主指标推断见下方块级配对分析。

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `other_seats_without_authored_cognition` 的边际胜率基线：238/512 = 0.465。
- `other_seats_full_authored_cognition` 的边际胜率基线：236/512 = 0.461。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| other_seats_without_authored_cognition | role | lord | 6 | 64 | 0.094 | -0.371 | 0.044–0.190 | 0 |
| other_seats_without_authored_cognition | role | loyalist | 12 | 128 | 0.094 | -0.371 | 0.054–0.157 | 0 |
| other_seats_without_authored_cognition | role | rebel | 216 | 256 | 0.844 | +0.379 | 0.794–0.883 | 0 |
| other_seats_without_authored_cognition | role | renegade | 4 | 64 | 0.062 | -0.402 | 0.025–0.150 | 0 |
| other_seats_without_authored_cognition | seat | 1 | 6 | 64 | 0.094 | -0.371 | 0.044–0.190 | 0 |
| other_seats_without_authored_cognition | seat | 2 | 27 | 64 | 0.422 | -0.043 | 0.309–0.544 | 0 |
| other_seats_without_authored_cognition | seat | 3 | 32 | 64 | 0.500 | +0.035 | 0.381–0.619 | 0 |
| other_seats_without_authored_cognition | seat | 4 | 40 | 64 | 0.625 | +0.160 | 0.503–0.733 | 0 |
| other_seats_without_authored_cognition | seat | 5 | 39 | 64 | 0.609 | +0.145 | 0.487–0.719 | 0 |
| other_seats_without_authored_cognition | seat | 6 | 36 | 64 | 0.562 | +0.098 | 0.441–0.677 | 0 |
| other_seats_without_authored_cognition | seat | 7 | 33 | 64 | 0.516 | +0.051 | 0.396–0.634 | 0 |
| other_seats_without_authored_cognition | seat | 8 | 25 | 64 | 0.391 | -0.074 | 0.281–0.513 | 0 |
| other_seats_without_authored_cognition | general | 曹操 | 91 | 256 | 0.355 | -0.109 | 0.299–0.416 | 0 |
| other_seats_without_authored_cognition | general | 董卓 | 147 | 256 | 0.574 | +0.109 | 0.513–0.633 | 0 |
| other_seats_full_authored_cognition | role | lord | 8 | 64 | 0.125 | -0.336 | 0.065–0.228 | 0 |
| other_seats_full_authored_cognition | role | loyalist | 16 | 128 | 0.125 | -0.336 | 0.078–0.193 | 0 |
| other_seats_full_authored_cognition | role | rebel | 208 | 256 | 0.812 | +0.352 | 0.760–0.856 | 0 |
| other_seats_full_authored_cognition | role | renegade | 4 | 64 | 0.062 | -0.398 | 0.025–0.150 | 0 |
| other_seats_full_authored_cognition | seat | 1 | 8 | 64 | 0.125 | -0.336 | 0.065–0.228 | 0 |
| other_seats_full_authored_cognition | seat | 2 | 27 | 64 | 0.422 | -0.039 | 0.309–0.544 | 0 |
| other_seats_full_authored_cognition | seat | 3 | 33 | 64 | 0.516 | +0.055 | 0.396–0.634 | 0 |
| other_seats_full_authored_cognition | seat | 4 | 40 | 64 | 0.625 | +0.164 | 0.503–0.733 | 0 |
| other_seats_full_authored_cognition | seat | 5 | 35 | 64 | 0.547 | +0.086 | 0.426–0.663 | 0 |
| other_seats_full_authored_cognition | seat | 6 | 34 | 64 | 0.531 | +0.070 | 0.411–0.648 | 0 |
| other_seats_full_authored_cognition | seat | 7 | 32 | 64 | 0.500 | +0.039 | 0.381–0.619 | 0 |
| other_seats_full_authored_cognition | seat | 8 | 27 | 64 | 0.422 | -0.039 | 0.309–0.544 | 0 |
| other_seats_full_authored_cognition | general | 曹操 | 93 | 256 | 0.363 | -0.098 | 0.307–0.424 | 0 |
| other_seats_full_authored_cognition | general | 董卓 | 143 | 256 | 0.559 | +0.098 | 0.497–0.618 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| other_seats_without_authored_cognition | 0 | 216 | 216 | 1011 | 207 | 207/193/14 | 2/0 | 0/0 |
| other_seats_full_authored_cognition | 0 | 218 | 218 | 995 | 215 | 215/198/17 | 2/0 | 0/0 |
### `diy.user_design.dong_zhuo.bao_xi`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| other_seats_without_authored_cognition | 714 | 0 | 0 | 0 | 0 | 0/0/0 | 81/714 | 684/0 |
| other_seats_full_authored_cognition | 720 | 0 | 0 | 0 | 0 | 0/0/0 | 85/720 | 691/0 |
### `diy.user_design.dong_zhuo.beng_huai`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| other_seats_without_authored_cognition | 101 | 0 | 0 | 0 | 0 | 0/0/0 | 0/62 | 0/39 |
| other_seats_full_authored_cognition | 113 | 0 | 0 | 0 | 0 | 0/0/0 | 0/69 | 0/44 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| other_seats_without_authored_cognition | 366 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| other_seats_full_authored_cognition | 396 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `diy.user_design.dong_zhuo.ru_jing`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| other_seats_without_authored_cognition | 58 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| other_seats_full_authored_cognition | 58 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |

## Trace-first 摘要与配对差异

- `other_seats_without_authored_cognition`：平均阶段/回合/行动 39.625/7.094/26.969；牌移动 10239，摸牌 3951，其他目标选择 1334，响应接受率 0.420，平均决策 81.094，平均嵌套 resolution 深度 6.266。
- `other_seats_full_authored_cognition`：平均阶段/回合/行动 41.594/7.422/28.031；牌移动 10591，摸牌 4026，其他目标选择 1400，响应接受率 0.425，平均决策 84.250，平均嵌套 resolution 深度 6.266。
- 未指定基线，无配对差异。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `other_seats_without_authored_cognition` | `other_seats_full_authored_cognition` | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | 60/64 | 68 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 场景块主指标配对分析

> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，最坏/最好界覆盖全部计划块并只用于截断敏感性。

### `other_seats_without_authored_cognition` → `other_seats_full_authored_cognition`

- 计划块 64；完整主指标配对 64；平局块 0；capped 块 0；失败块 0；缺失/截断/失败敏感性块 0。
- 正常终局概率（以全部计划块为分母）：基线 64/64=1.000，处理 64/64=1.000；状态分布：基线 {'development-terminal': 64}，处理 {'development-terminal': 64}。
- 完整配对中，基线焦点座位胜 31，处理胜 29；处理独胜块 1，基线独胜块 3，同结果块 60。
- 平均配对差（处理 - 基线）：-0.031；块级 bootstrap 95% 区间 -0.094 至 +0.031；全部计划块最坏/最好界 -0.031 至 -0.031 （bootstrap seed 6122742092084516742，2000 次）。

| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | bootstrap 95% |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 焦点身份 | lord | 8 | 8 | 0 | 0 | +0.000 | +0.000 至 +0.000 |
| 焦点身份 | loyalist | 16 | 16 | 4 | 4 | +0.000 | +0.000 至 +0.000 |
| 焦点身份 | rebel | 32 | 32 | 27 | 25 | -0.062 | -0.188 至 +0.062 |
| 焦点身份 | renegade | 8 | 8 | 0 | 0 | +0.000 | +0.000 至 +0.000 |
| 焦点武将 | 曹操 | 32 | 32 | 15 | 13 | -0.062 | -0.156 至 +0.000 |
| 焦点武将 | 董卓 | 32 | 32 | 16 | 16 | +0.000 | -0.094 至 +0.094 |

| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |
| --- | ---: | --- | --- | --- | ---: |
| `mixed-cognition-01-seed-1` | 1 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-02-seed-2` | 2 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-03-seed-3` | 3 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-04-seed-4` | 4 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-05-seed-5` | 5 | 5/rebel/董卓 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-06-seed-6` | 6 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-07-seed-7` | 7 | 7/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-08-seed-8` | 8 | 8/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-09-seed-9` | 9 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-10-seed-10` | 10 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-11-seed-11` | 11 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-12-seed-12` | 12 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-13-seed-13` | 13 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-14-seed-14` | 14 | 6/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-15-seed-15` | 15 | 7/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-16-seed-16` | 16 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-17-seed-17` | 17 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-18-seed-18` | 18 | 2/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-19-seed-19` | 19 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-20-seed-20` | 20 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-21-seed-21` | 21 | 5/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-22-seed-22` | 22 | 6/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-23-seed-23` | 23 | 7/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-24-seed-24` | 24 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-25-seed-25` | 25 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-26-seed-26` | 26 | 2/rebel/董卓 | development-terminal/0 | development-terminal/1 | +1.000 |
| `mixed-cognition-27-seed-27` | 27 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-28-seed-28` | 28 | 4/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-29-seed-29` | 29 | 5/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-30-seed-30` | 30 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-31-seed-31` | 31 | 7/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-32-seed-32` | 32 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-33-seed-33` | 33 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-34-seed-34` | 34 | 2/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-35-seed-35` | 35 | 3/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-36-seed-36` | 36 | 4/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-37-seed-37` | 37 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-38-seed-38` | 38 | 6/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-39-seed-39` | 39 | 7/rebel/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-40-seed-40` | 40 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-41-seed-41` | 41 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-42-seed-42` | 42 | 2/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-43-seed-43` | 43 | 3/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-44-seed-44` | 44 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-45-seed-45` | 45 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-46-seed-46` | 46 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-47-seed-47` | 47 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-48-seed-48` | 48 | 8/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-49-seed-49` | 49 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-50-seed-50` | 50 | 2/renegade/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-51-seed-51` | 51 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-52-seed-52` | 52 | 4/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-53-seed-53` | 53 | 5/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `mixed-cognition-54-seed-54` | 54 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-55-seed-55` | 55 | 7/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-56-seed-56` | 56 | 8/rebel/董卓 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-57-seed-57` | 57 | 1/lord/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-58-seed-58` | 58 | 2/loyalist/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-59-seed-59` | 59 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `mixed-cognition-60-seed-60` | 60 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-61-seed-61` | 61 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `mixed-cognition-62-seed-62` | 62 | 6/rebel/董卓 | development-terminal/0 | development-terminal/0 | +0.000 |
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
