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
| cognitive_no_cognition | cognitive-structured@1@5a420cdf077b83a9 | 3 | 5 | 0 | 1182/0 | 0.000 | 1.000 | {'baseline_nullify_decline': 429, 'no_cognitive_contribution': 753} |
| cognitive_with_cognition | cognitive-structured@1@a05616c7130a66b3 | 3 | 5 | 0 | 1306/0 | 0.261 | 0.739 | {'baseline_nullify_decline': 482, 'no_cognitive_contribution': 483} |
| belief_no_behavior | belief-structured@2+1@a05616c7130a66b3+behavior:e3b0c44298fc | 7 | 1 | 0 | 789/0 | 0.260 | 0.740 | {'baseline_nullify_decline': 312, 'no_cognitive_contribution': 272} |
| belief_with_cognition | belief-structured@2+1@a05616c7130a66b3+behavior:818361e30e17 | 7 | 1 | 0 | 750/0 | 0.249 | 0.751 | {'baseline_nullify_decline': 304, 'no_cognitive_contribution': 259} |
| recommended_cao_cao | diy.user-design.cao-cao.recommended@1 | 3 | 5 | 0 | 1306/0 | 0.261 | 0.739 | {'baseline_nullify_decline': 482, 'no_cognitive_contribution': 483} |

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
| cognitive_with_cognition | lord | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| cognitive_with_cognition | loyalist | 2 | 6 | 0.333 | 0.097–0.700 | 10 |
| cognitive_with_cognition | rebel | 4 | 12 | 0.333 | 0.138–0.609 | 20 |
| cognitive_with_cognition | renegade | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| belief_no_behavior | lord | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_no_behavior | loyalist | 0 | 14 | 0.000 | 0.000–0.215 | 2 |
| belief_no_behavior | rebel | 28 | 28 | 1.000 | 0.879–1.000 | 4 |
| belief_no_behavior | renegade | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_with_cognition | lord | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| belief_with_cognition | loyalist | 0 | 14 | 0.000 | 0.000–0.215 | 2 |
| belief_with_cognition | rebel | 28 | 28 | 1.000 | 0.879–1.000 | 4 |
| belief_with_cognition | renegade | 0 | 7 | 0.000 | 0.000–0.354 | 1 |
| recommended_cao_cao | lord | 1 | 3 | 0.333 | 0.061–0.792 | 5 |
| recommended_cao_cao | loyalist | 2 | 6 | 0.333 | 0.097–0.700 | 10 |
| recommended_cao_cao | rebel | 4 | 12 | 0.333 | 0.138–0.609 | 20 |
| recommended_cao_cao | renegade | 1 | 3 | 0.333 | 0.061–0.792 | 5 |

## 技能与认知使用观测

### `diy.user_design.cao_cao.mou_ci`

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | 虚拟提交 | 规则效果(应用/撤销/终存) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| uniform | 0 | 63 | 63 | 414 | 40 | 40/40/0 |
| structured | 0 | 87 | 87 | 441 | 84 | 84/82/2 |
| cognitive_no_cognition | 0 | 87 | 87 | 441 | 84 | 84/82/2 |
| cognitive_with_cognition | 0 | 84 | 84 | 410 | 84 | 84/82/2 |
| belief_no_behavior | 0 | 51 | 51 | 331 | 51 | 51/46/5 |
| belief_with_cognition | 0 | 47 | 47 | 309 | 47 | 47/42/5 |
| recommended_cao_cao | 0 | 84 | 84 | 410 | 84 | 84/82/2 |

## Trace-first 摘要与配对差异

- `uniform`：平均阶段/回合/行动 82.875/14.375/35.875；牌移动 1492，摸牌 516，其他目标选择 304，响应接受率 0.466，平均决策 87.125，平均嵌套 resolution 深度 6.250。
- `structured`：平均阶段/回合/行动 83.125/14.375/52.625；牌移动 1891，摸牌 573，其他目标选择 372，响应接受率 0.195，平均决策 147.750，平均嵌套 resolution 深度 6.625。
- `cognitive_no_cognition`：平均阶段/回合/行动 83.125/14.375/52.625；牌移动 1891，摸牌 573，其他目标选择 372，响应接受率 0.195，平均决策 147.750，平均嵌套 resolution 深度 6.625。
- `cognitive_with_cognition`：平均阶段/回合/行动 87.500/15.125/54.250；牌移动 2003，摸牌 595，其他目标选择 430，响应接受率 0.194，平均决策 163.250，平均嵌套 resolution 深度 7.000。
- `belief_no_behavior`：平均阶段/回合/行动 46.125/8.125/32.250；牌移动 1200，摸牌 414，其他目标选择 273，响应接受率 0.216，平均决策 98.625，平均嵌套 resolution 深度 6.625。
- `belief_with_cognition`：平均阶段/回合/行动 43.125/7.625/29.625；牌移动 1123，摸牌 397，其他目标选择 255，响应接受率 0.208，平均决策 93.750，平均嵌套 resolution 深度 6.625。
- `recommended_cao_cao`：平均阶段/回合/行动 87.500/15.125/54.250；牌移动 2003，摸牌 595，其他目标选择 430，响应接受率 0.194，平均决策 163.250，平均嵌套 resolution 深度 7.000。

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

### `structured` → `cognitive_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：3/3。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 1, '4': -1, '5': 0, '6': 0, '7': 13, '8': 0}, 'sum': 13, 'positive_seeds': 2, 'zero_seeds': 5, 'negative_seeds': 1}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -3，虚拟牌提交配对差合计 0。

### `structured` → `belief_no_behavior`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'1': {'baseline': 'capped', 'treatment': 'development-terminal'}, '2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -8, '2': -20, '3': -7, '4': -24, '5': -27, '6': -30, '7': -10, '8': -37}, 'sum': -163, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -36，虚拟牌提交配对差合计 -33。

### `structured` → `belief_with_cognition`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：1/3。
- 状态变化：{'1': {'baseline': 'capped', 'treatment': 'development-terminal'}, '2': {'baseline': 'capped', 'treatment': 'development-terminal'}, '4': {'baseline': 'capped', 'treatment': 'development-terminal'}, '8': {'baseline': 'capped', 'treatment': 'development-terminal'}}
- 行动数差异：{'paired_differences': {'1': -22, '2': -20, '3': -7, '4': -24, '5': -27, '6': -37, '7': -10, '8': -37}, 'sum': -184, 'positive_seeds': 0, 'zero_seeds': 0, 'negative_seeds': 8}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -40，虚拟牌提交配对差合计 -37。

### `structured` → `recommended_cao_cao`

- 成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；双方正常终局配对：[5, 6, 7]；同终局胜者：3/3。
- 状态变化：无
- 行动数差异：{'paired_differences': {'1': 0, '2': 0, '3': 1, '4': -1, '5': 0, '6': 0, '7': 13, '8': 0}, 'sum': 13, 'positive_seeds': 2, 'zero_seeds': 5, 'negative_seeds': 1}
- `diy.user_design.cao_cao.mou_ci` 转化决策配对差合计 -3，虚拟牌提交配对差合计 0。

## 重放验证

- 种子 `1`：每个变体均从开局真实重执行并逐记录一致：uniform=True, structured=True, cognitive_no_cognition=True, cognitive_with_cognition=True, belief_no_behavior=True, belief_with_cognition=True, recommended_cao_cao=True

## 限制

- development-only policy comparison; not admitted for formal strength conclusions
- capped runs have censored endpoints and failed runs are excluded from win rates
- policy fallback/coverage counts are policy telemetry, not rule correctness evidence
- one fixed role/seat layout and bounded seeds cannot establish general game-theoretic value
