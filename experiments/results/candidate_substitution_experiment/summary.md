# 策略对照开发实验：candidate-general-substitution-blocked-development

> 开发模式、未准入。策略理由/认知覆盖属于策略侧估计，不是规则事实或正式强度结论。

## 固定配置

- 场景块：64 个独立合法身份/座次/阵容块；种子：1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64
- 预算：`max_phases=384`，`max_actions=1000`，`max_effects=50000`
- 内容版本：`diy.user-design.dong-zhuo==snapshot-2026-12-19-complete.1#7e48100506faf3e558db586331afdfa05398134a65efcab8f84a148070ef80eb;sgs.fixture.standard-skills==generals-as-classes-v15#4653d46c83dd1447ec9773976c1a891712219f8a8e4116839ab34a4a5c58d34d`
- 研究问题：focus-seat-user-cao-cao-vs-reference-general — 固定七席原创董卓、合法身份座次块、策略包与预算，仅将预声明焦点席位的曹操由标准参考曹操替换为作者原创曹操时，焦点座位正常终局宣胜概率是否变化？
- 处理因子：`focus_seat_general_definition`；主指标：`focus_seat_win`；配对键：`block_id+seed`；分析单位：independent scenario block with one predeclared focus-seat outcome
- 纳入规则：全部计划块纳入状态、终局概率及最坏/最好界；主配对仅使用两臂均为可分类非平局正常终局的块，不把同局八个座位当独立样本。
- 随机机制：independent SeededChanceOracle per game seeded from its block seed；共同随机数耦合：False；同一块配对共享身份/座次/阵容/种子与预算，但不保证不同决策后的随机路径一致。

## 策略版本、合法性与覆盖率

| 变体 | 实际策略版本 | 正常终局 | capped | 失败 | 接受/拒绝决策 | 认知覆盖 | 未覆盖 | fallback | 未知动作选择 | 未知动作类型 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| reference_standard_cao_cao | belief-structured@8+8@311af74b5198d895+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 4717/0 | 0.301 | 0.699 | {'baseline_nullify_decline': 115, 'no_cognitive_contribution': 3181} | 0.000 | {} |
| candidate_original_cao_cao | belief-structured@8+8@311af74b5198d895+resource:sgs.public-resources@2#fc3f178aad40+survival:30+response_gate:0.35+behavior:532df1ced6b6+threat:sgs.public-threat@2#48be502191ee+identity_weight:18 | 64 | 0 | 0 | 4422/0 | 0.284 | 0.716 | {'baseline_nullify_decline': 136, 'no_cognitive_contribution': 3029} | 0.000 | {} |

## 策略决策理由与证据定位

> 决策上下文、公开选择标签、合法性与轨迹定位符来自规则轨迹；来源贡献、覆盖、fallback、选项评分边际与策略评估理由是策略侧标注，不能当作规则事实。

### `reference_standard_cao_cao`

- 已关联 telemetry/轨迹决策：4717/4717；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 1018 | 1018/0.000 | 发动【暴袭】×1018 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 1018 | 0/不可用 | 「闪」♦J×22；「闪」♦7×20；「杀」♠9×17 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 688 | 393/31.031 | 结束出牌×295；使用「紫骍」♦K×18；使用「朱雀羽扇」♦A×16 |
| `standard_military.play_action` | True | `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 214 | 214/15.187 | 使用「决斗」♠A → 董卓×9；使用「决斗」♣A → 董卓×7；使用「杀」♠10 → 董卓×7 |
| `standard_military.play_action` | True | `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 143 | 143/3.937 | 使用「杀」♣9 → 董卓×5；使用「无中生有」♥7×4；使用「顺手牵羊」♠4 → 曹操×4 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 131 | 4/0.000 | 使用「桃」♥Q×8；使用「桃」♥5×7；使用「桃」♦Q×5 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 130 | 130/27.346 | 失去1点体力×82；减1点体力上限×48 |
| `standard_military.play_action` | True | `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 122 | 122/16.959 | 使用「决斗」♣A → 董卓×5；使用「桃」♥4×5；使用「无中生有」♥8×4 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 115 | 0/不可用 | — |
| `standard_military.tricks/nullify` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 86 | 3/0.000 | 使用「无懈可击」♠K×5；使用「无懈可击」♣Q×5；使用「无懈可击」♥A×5 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「过河拆桥」♥Q → 董卓」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 80 / 次优 80，边际 0（比较 11 项）。
  - 种子 `2`，玩家 1，decision `1`，seq `229`，event `None`，invocation `None`；`standard_military.play_action` 选择「使用「无中生有」♥J」；来源 `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 110 / 次优 103，边际 7（比较 10 项）。
    - 策略评估：`TargetResponseQuery`←`diy.user_design.dong_zhuo.jian_ji.cognition@2` 评分 0.000（置信 0.700）：僭极可见且目标体力上限不超过使用者：目标不可响应此牌，预期响应风险为零。
  - 种子 `1`，玩家 1，decision `2`，seq `225`，event `None`，invocation `None`；`standard_military.tricks/nullify` 选择「无」；来源 `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`；fallback 无；响应门槛：资源偏好 → 拒绝。

### `candidate_original_cao_cao`

- 已关联 telemetry/轨迹决策：4422/4422；缺失轨迹记录 0，轨迹决策无理由 0，选择标签不一致 0。

| 上下文 | 覆盖 | 策略来源 | fallback | 次数 | 有评分边际 / 平均边际 | 常见实际选择（标签×次数） |
| --- | --- | --- | --- | ---: | --- | --- |
| `diy.user_design.dong_zhuo.bao_xi/activate` | False | 无 | no_cognitive_contribution | 1011 | 1011/0.000 | 发动【暴袭】×1011 |
| `diy.user_design.dong_zhuo.bao_xi/discard` | False | 无 | no_cognitive_contribution | 1011 | 0/不可用 | 「闪」♦J×24；「闪」♦7×23；「闪」♦10×18 |
| `standard_military.play_action` | False | 无 | no_cognitive_contribution | 592 | 340/30.926 | 结束出牌×252；使用「紫骍」♦K×17；使用「寒冰剑」♠2×15 |
| `standard_military.basic/dying_rescue` | True | `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40` | 无 | 140 | 4/0.000 | 使用「桃」♥Q×8；使用「桃」♥5×7；使用「桃」♥3×4 |
| `standard_military.tricks/nullify` | False | 无 | baseline_nullify_decline | 136 | 0/不可用 | — |
| `standard_military.play_action` | True | `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 104 | 104/12.548 | 使用「杀」♠8 → 董卓×4；使用「杀」♣10 → 董卓×4；使用「杀」♣9 → 董卓×4 |
| `standard_military.play_action` | True | `diy.user_design.cao_cao.mou_ci.cognition@3`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 99 | 99/5.303 | 使用「乐不思蜀」♣6 → 曹操×4；使用「顺手牵羊」♠4 → 曹操×4；使用「兵粮寸断」♠10 → 曹操×3 |
| `diy.user_design.dong_zhuo.beng_huai/choose_one` | True | `sgs.public-resources@2#fc3f178aad40` | 无 | 94 | 94/25.213 | 失去1点体力×64；减1点体力上限×30 |
| `standard_military.play_action` | True | `diy.user_design.dong_zhuo.cross_skill.cognition@1`, `diy.user_design.dong_zhuo.jian_ji.cognition@2`, `identity-belief@1`, `identity-evidence:sgs.public-behavior.opposes-lord@1#698141ef928d`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee` | 无 | 89 | 89/18.494 | 使用「乐不思蜀」♣6 → 董卓×4；使用「杀」♠8 → 董卓×4；使用「杀」♣6 → 董卓×4 |
| `standard_military.tricks/harvest` | False | 无 | no_cognitive_contribution | 89 | 72/8.333 | 「杀」♥10×4；「闪」♦J×4；「杀」♠10×3 |

- 策略轨迹定位样例：
  - 种子 `1`，玩家 1，decision `1`，seq `217`，event `None`，invocation `None`；`standard_military.play_action` 选择「谋刺：将「白银狮子」♣A当【杀】使用 → 董卓」；来源 `diy.user_design.cao_cao.mou_ci.cognition@3`, `identity-belief@1`, `identity-relations@1`, `sgs.public-resources@2#fc3f178aad40`, `sgs.public-threat@2#48be502191ee`；fallback 无；策略评分 选中 112 / 次优 112，边际 0（比较 25 项）。
    - 策略评估：`CardValueQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 9.000（置信 0.850）：谋刺可见：可将公开装备材料转为额外攻击牌，本次转化估值提高；`TargetResponseQuery`←`diy.user_design.cao_cao.mou_ci.cognition@3` 评分 0.050（置信 0.900）：谋刺可见且本次【杀】由谋刺转化：公开装备攻击的预期响应风险显著降低。
  - 种子 `1`，玩家 2，decision `2`，seq `227`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/activate` 选择「发动【暴袭】」；来源 无；fallback no_cognitive_contribution；策略评分 选中 0 / 次优 0，边际 0（比较 2 项）。
  - 种子 `1`，玩家 2，decision `3`，seq `230`，event `36`，invocation `1`；`diy.user_design.dong_zhuo.bao_xi/discard` 选择「「骅骝」♦K」；来源 无；fallback no_cognitive_contribution。


## 预算与截断诊断

| 变体 | 停止原因 | capped 尾部事实（距最后交互阶段 / 之后决策） |
| --- | --- | --- |
| reference_standard_cao_cao | development-terminal:identity_victory=64 | 无 capped |
| candidate_original_cao_cao | development-terminal:identity_victory=64 | 无 capped |

- 截断尾段以固定交互事件集合衡量：`card_committed`, `damage.after`, `death`, `delayed_trick.resolved`, `healed`, `judgment`；只描述截止点附近的轨迹事实，不把 capped 当输赢，也不直接判定策略停滞。


## 身份与座次分层终局胜率（仅决胜终局；capped/平局/失败不计为输赢）

> 场景块实验的胜率表仅为轨迹描述的池化分层，不把同局多个座位当作独立样本；主指标推断见下方块级配对分析。

边际胜率以每个变体在所有决胜终局中的座次级池化胜率为基线；每个决胜终局的每个座位贡献一胜或一负观测，capped、平局和失败均不纳入。

- `reference_standard_cao_cao` 的边际胜率基线：250/512 = 0.488。
- `candidate_original_cao_cao` 的边际胜率基线：245/512 = 0.479。

| 变体 | 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 | Wilson 95% | capped 排除 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| reference_standard_cao_cao | role | lord | 3 | 64 | 0.047 | -0.441 | 0.016–0.129 | 0 |
| reference_standard_cao_cao | role | loyalist | 6 | 128 | 0.047 | -0.441 | 0.022–0.098 | 0 |
| reference_standard_cao_cao | role | rebel | 240 | 256 | 0.938 | +0.449 | 0.901–0.961 | 0 |
| reference_standard_cao_cao | role | renegade | 1 | 64 | 0.016 | -0.473 | 0.003–0.083 | 0 |
| reference_standard_cao_cao | seat | 1 | 3 | 64 | 0.047 | -0.441 | 0.016–0.129 | 0 |
| reference_standard_cao_cao | seat | 2 | 31 | 64 | 0.484 | -0.004 | 0.366–0.604 | 0 |
| reference_standard_cao_cao | seat | 3 | 30 | 64 | 0.469 | -0.020 | 0.352–0.589 | 0 |
| reference_standard_cao_cao | seat | 4 | 38 | 64 | 0.594 | +0.105 | 0.471–0.705 | 0 |
| reference_standard_cao_cao | seat | 5 | 37 | 64 | 0.578 | +0.090 | 0.456–0.691 | 0 |
| reference_standard_cao_cao | seat | 6 | 40 | 64 | 0.625 | +0.137 | 0.503–0.733 | 0 |
| reference_standard_cao_cao | seat | 7 | 40 | 64 | 0.625 | +0.137 | 0.503–0.733 | 0 |
| reference_standard_cao_cao | seat | 8 | 31 | 64 | 0.484 | -0.004 | 0.366–0.604 | 0 |
| reference_standard_cao_cao | general | diy.user_design.dong_zhuo | 219 | 448 | 0.489 | +0.001 | 0.443–0.535 | 0 |
| reference_standard_cao_cao | general | standard.cao_cao | 31 | 64 | 0.484 | -0.004 | 0.366–0.604 | 0 |
| candidate_original_cao_cao | role | lord | 8 | 64 | 0.125 | -0.354 | 0.065–0.228 | 0 |
| candidate_original_cao_cao | role | loyalist | 16 | 128 | 0.125 | -0.354 | 0.078–0.193 | 0 |
| candidate_original_cao_cao | role | rebel | 220 | 256 | 0.859 | +0.381 | 0.811–0.897 | 0 |
| candidate_original_cao_cao | role | renegade | 1 | 64 | 0.016 | -0.463 | 0.003–0.083 | 0 |
| candidate_original_cao_cao | seat | 1 | 8 | 64 | 0.125 | -0.354 | 0.065–0.228 | 0 |
| candidate_original_cao_cao | seat | 2 | 28 | 64 | 0.438 | -0.041 | 0.323–0.559 | 0 |
| candidate_original_cao_cao | seat | 3 | 28 | 64 | 0.438 | -0.041 | 0.323–0.559 | 0 |
| candidate_original_cao_cao | seat | 4 | 34 | 64 | 0.531 | +0.053 | 0.411–0.648 | 0 |
| candidate_original_cao_cao | seat | 5 | 37 | 64 | 0.578 | +0.100 | 0.456–0.691 | 0 |
| candidate_original_cao_cao | seat | 6 | 39 | 64 | 0.609 | +0.131 | 0.487–0.719 | 0 |
| candidate_original_cao_cao | seat | 7 | 41 | 64 | 0.641 | +0.162 | 0.518–0.747 | 0 |
| candidate_original_cao_cao | seat | 8 | 30 | 64 | 0.469 | -0.010 | 0.352–0.589 | 0 |
| candidate_original_cao_cao | general | diy.user_design.cao_cao | 34 | 64 | 0.531 | +0.053 | 0.411–0.648 | 0 |
| candidate_original_cao_cao | general | diy.user_design.dong_zhuo | 211 | 448 | 0.471 | -0.008 | 0.425–0.517 | 0 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 0 | 50 | 50 | 370 | 48 | 48/38/10 | 0/0 | 0/0 |
### `diy.user_design.cao_cao.xian_dao`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `diy.user_design.dong_zhuo.bao_xi`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 1018 | 0 | 0 | 0 | 0 | 0/0/0 | 134/1018 | 962/0 |
| candidate_original_cao_cao | 1011 | 0 | 0 | 0 | 0 | 0/0/0 | 123/1011 | 960/0 |
### `diy.user_design.dong_zhuo.beng_huai`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 130 | 0 | 0 | 0 | 0 | 0/0/0 | 0/83 | 0/48 |
| candidate_original_cao_cao | 94 | 0 | 0 | 0 | 0 | 0/0/0 | 0/64 | 0/30 |
### `diy.user_design.dong_zhuo.jian_ji`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 570 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 493 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `diy.user_design.dong_zhuo.ru_jing`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 78 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 73 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `standard.hujia`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
### `standard.jianxiong`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) | 当前体力增/减 | 体力上限增/减 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| reference_standard_cao_cao | 38 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |
| candidate_original_cao_cao | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0 | 0/0 |

## Trace-first 摘要与配对差异

- `reference_standard_cao_cao`：平均阶段/回合/行动 33.531/6.078/19.391；牌移动 9060，摸牌 3977，其他目标选择 931，响应接受率 0.469，平均决策 73.703，平均嵌套 resolution 深度 5.875。
- `candidate_original_cao_cao`：平均阶段/回合/行动 29.156/5.328/17.141；牌移动 8402，摸牌 3759，其他目标选择 873，响应接受率 0.410，平均决策 69.094，平均嵌套 resolution 深度 5.953。

### `reference_standard_cao_cao` → `candidate_original_cao_cao`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64]；双方正常终局配对：[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64]；同终局胜者：52/64。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 12, '2': 0, '3': -24, '4': 0, '5': -41, '6': 0, '7': 0, '8': -23, '9': -17, '10': -8, '11': -6, '12': -2, '13': -7, '14': 0, '15': 0, '16': 28, '17': -4, '18': 0, '19': -6, '20': 0, '21': 10, '22': 0, '23': -19, '24': 0, '25': -1, '26': 0, '27': -9, '28': 16, '29': 0, '30': 0, '31': 12, '32': 2, '33': 2, '34': -4, '35': 0, '36': -9, '37': 0, '38': 0, '39': -5, '40': -2, '41': 16, '42': 27, '43': 0, '44': 0, '45': 0, '46': 0, '47': 0, '48': 11, '49': -3, '50': -30, '51': -20, '52': 4, '53': -56, '54': -15, '55': -3, '56': -10, '57': 0, '58': 17, '59': 0, '60': -6, '61': 1, '62': 27, '63': 0, '64': 1}, 'sum': -144, 'positive_seeds': 15, 'zero_seeds': 24, 'negative_seeds': 25}
- 资源/行为配对差合计：牌移动 -658，摸牌 -218，伤害 -7，治疗 -26，其他目标 -58，接受响应 -50（仅观察时域，不作因果或终局结论）。
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 50，虚拟牌提交配对差合计 48。
- `diy.user_design.cao_cao.xian_dao` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.bao_xi` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.beng_huai` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.jian_ji` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `diy.user_design.dong_zhuo.ru_jing` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `standard.hujia` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。
- `standard.jianxiong` 转化决策配对差合计 0，虚拟牌提交配对差合计 0。

## 指定消融配对汇总

| 基线 | 对照 | 成功配对种子 | 双方终局配对 | 同终局胜者 | 行动数差合计 | 状态变化种子 |
| --- | --- | --- | --- | --- | ---: | --- |
| `reference_standard_cao_cao` | `candidate_original_cao_cao` | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64] | 52/64 | -144 | 无 |
- 各配对仅在相同场景块/种子、内容、角色座次和预算下比较；状态变化和差异只作开发诊断，不把 capped/failed 当胜负，也不构成正式强度结论。

## 场景块主指标配对分析

> 每个独立场景块只贡献一个焦点座位的主指标结果；区间为对完整配对块重采样的 bootstrap 95% 区间。capped、失败、平局与未分类终局不计为赢输，最坏/最好界覆盖全部计划块并只用于截断敏感性。

### `reference_standard_cao_cao` → `candidate_original_cao_cao`

- 计划块 64；完整主指标配对 64；平局块 0；capped 块 0；失败块 0；缺失/截断/失败敏感性块 0。
- 正常终局概率（以全部计划块为分母）：基线 64/64=1.000，处理 64/64=1.000；状态分布：基线 {'development-terminal': 64}，处理 {'development-terminal': 64}。
- 完整配对中，基线焦点座位胜 31，处理胜 34；处理独胜块 7，基线独胜块 4，同结果块 53。
- 平均配对差（处理 - 基线）：+0.047；块级 bootstrap 95% 区间 -0.062 至 +0.141；全部计划块最坏/最好界 +0.047 至 +0.047 （bootstrap seed 10584079713378668543，2000 次）。

| 分层 | 键 | 计划块 | 完整配对 | 基线胜 | 处理胜 | 平均配对差 | bootstrap 95% |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 焦点身份 | lord | 8 | 8 | 0 | 2 | +0.250 | +0.000 至 +0.500 |
| 焦点身份 | loyalist | 16 | 16 | 1 | 3 | +0.125 | -0.125 至 +0.375 |
| 焦点身份 | rebel | 32 | 32 | 30 | 29 | -0.031 | -0.188 至 +0.094 |
| 焦点身份 | renegade | 8 | 8 | 0 | 0 | +0.000 | +0.000 至 +0.000 |
| 焦点武将 | 曹操 | 64 | 64 | 31 | 34 | +0.047 | -0.047 至 +0.156 |

| 场景块 | Seed | 焦点座位/身份/武将 | 基线状态/值 | 处理状态/值 | 配对差 |
| --- | ---: | --- | --- | --- | ---: |
| `candidate-substitution-01-seed-1` | 1 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-02-seed-2` | 2 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-03-seed-3` | 3 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-04-seed-4` | 4 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-05-seed-5` | 5 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-06-seed-6` | 6 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-07-seed-7` | 7 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-08-seed-8` | 8 | 8/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-09-seed-9` | 9 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-10-seed-10` | 10 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-11-seed-11` | 11 | 3/rebel/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-12-seed-12` | 12 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-13-seed-13` | 13 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-14-seed-14` | 14 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-15-seed-15` | 15 | 7/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-16-seed-16` | 16 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-17-seed-17` | 17 | 1/lord/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-18-seed-18` | 18 | 2/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-19-seed-19` | 19 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-20-seed-20` | 20 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-21-seed-21` | 21 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-22-seed-22` | 22 | 6/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-23-seed-23` | 23 | 7/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-24-seed-24` | 24 | 8/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-25-seed-25` | 25 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-26-seed-26` | 26 | 2/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-27-seed-27` | 27 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-28-seed-28` | 28 | 4/rebel/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-29-seed-29` | 29 | 5/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-30-seed-30` | 30 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-31-seed-31` | 31 | 7/loyalist/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-32-seed-32` | 32 | 8/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `candidate-substitution-33-seed-33` | 33 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-34-seed-34` | 34 | 2/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `candidate-substitution-35-seed-35` | 35 | 3/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-36-seed-36` | 36 | 4/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-37-seed-37` | 37 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-38-seed-38` | 38 | 6/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-39-seed-39` | 39 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-40-seed-40` | 40 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-41-seed-41` | 41 | 1/lord/曹操 | development-terminal/0 | development-terminal/1 | +1.000 |
| `candidate-substitution-42-seed-42` | 42 | 2/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-43-seed-43` | 43 | 3/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-44-seed-44` | 44 | 4/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-45-seed-45` | 45 | 5/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-46-seed-46` | 46 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-47-seed-47` | 47 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-48-seed-48` | 48 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-49-seed-49` | 49 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-50-seed-50` | 50 | 2/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-51-seed-51` | 51 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-52-seed-52` | 52 | 4/loyalist/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `candidate-substitution-53-seed-53` | 53 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-54-seed-54` | 54 | 6/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-55-seed-55` | 55 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-56-seed-56` | 56 | 8/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-57-seed-57` | 57 | 1/lord/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-58-seed-58` | 58 | 2/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-59-seed-59` | 59 | 3/loyalist/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |
| `candidate-substitution-60-seed-60` | 60 | 4/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-61-seed-61` | 61 | 5/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-62-seed-62` | 62 | 6/rebel/曹操 | development-terminal/1 | development-terminal/0 | -1.000 |
| `candidate-substitution-63-seed-63` | 63 | 7/rebel/曹操 | development-terminal/1 | development-terminal/1 | +0.000 |
| `candidate-substitution-64-seed-64` | 64 | 8/renegade/曹操 | development-terminal/0 | development-terminal/0 | +0.000 |

- 每块的 `game_id`、`trace_path`、实际策略版本、原始主指标理由与 allocation 保留在 JSON 的 `block_primary_analysis.blocks` 中，可回查对应轨迹与 decision/event 定位符。

## 重放验证

- 种子 `1`（场景块 `candidate-substitution-01-seed-1`）：每个变体均从开局真实重执行并逐记录一致：reference_standard_cao_cao=True, candidate_original_cao_cao=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- scenario blocks are deterministic legal allocations rather than a random sample of all possible roles, seats, rosters and opponents
- paired arms share block id, seed, roles, roster and budget, but the runtime has no common-random-number coupling; a changed decision may alter subsequent draws
- pooled seat/general win rates in trace analysis are descriptive; the primary inference uses one focus-seat outcome per independent scenario block
