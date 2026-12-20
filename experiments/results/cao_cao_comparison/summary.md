# 开发实验摘要：cao-cao-mou-ci-development

> 开发模拟结果，未通过正式规则覆盖门禁；不是正式强度结论。发现与直接效果不等同于反事实边际收益。

## 实验配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 策略：`structured`
- 预算：`max_phases=192`，`max_actions=600`
- 八席武将：曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操, 曹操

## 内容版本与运行状态

| 变体 | 内容版本 | capped | terminal | invalid-policy | rule-violation | simulation-error |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| design | `diy.user-design.cao-cao==snapshot-2026-12-19-partial.2#ceed4fda622d74312de72c83554024f60b8e6d27c3d813a2d6d9d982db713ab9` | 1 | 7 | 0 | 0 | 0 |
| ablation | `diy.user-design.cao-cao-ablation==ablation-no-skills#11be89222d0550cbad1177208e558eadf12754914c720914cc96efba4e5a8171` | 5 | 3 | 0 | 0 | 0 |

## 能力观测与直接效果

### `diy.user_design.cao_cao.mou_ci`（other）

| 变体 | 机会 | 提供决策 | 转化决策 | 转化用牌 | committed | completed | failed | 拒绝决策 | 规则效果(应用/撤销/终存) | 弃置牌 | 摸牌 | 治疗次数 | 回复体力 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| design | 0 | 101 | 101 | 462 | 0 | 0 | 0 | 0 | 98/94/4 | 0 | 0 | 0 | 0 |
| ablation | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0 | 0 | 0 | 0 |

## 对照差异

基线：`design`；处理：`ablation`。成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；其中端点截断种子：[1, 2, 3, 4, 5, 6]。

| 技能 | 指标 | 配对差值合计 | 正/零/负种子数 |
| --- | --- | ---: | --- |
| `diy.user_design.cao_cao.mou_ci` | `opportunities` | 不可用 | 0/0/0 |
| `diy.user_design.cao_cao.mou_ci` | `offer_decisions` | -101 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `conversion_offer_decisions` | -101 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `conversion_actions_offered` | -462 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `virtual_card_commits` | -98 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `committed` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `declined` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `completed` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `failed` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `decision_rejections` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `rule_effects_applied` | -98 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `rule_effects_revoked` | -94 | 0/0/8 |
| `diy.user_design.cao_cao.mou_ci` | `rule_effects_active_at_end` | -4 | 0/4/4 |
| `diy.user_design.cao_cao.mou_ci` | `cards_moved_to_discard` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `cards_drawn` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `heal_events` | 0 | 0/8/0 |
| `diy.user_design.cao_cao.mou_ci` | `health_recovered` | 0 | 0/8/0 |

端点指标（capped 时被预算截断）：

| 端点指标 | 平均配对差 | 配对数 |
| --- | ---: | ---: |
| `owner_final_alive_rate` | 不可用 | 0 |
| `owner_final_mean_health` | 不可用 | 0 |
| `owner_final_mean_hand_count` | 不可用 | 0 |
| `owner_final_mean_equipment_count` | 不可用 | 0 |

## 终局与限制

- `design`：正常终局 7 局，身份胜利 7 局，终局身份胜率 1.000；capped 1 局（停止原因：max_phases=1）不计作输赢；已分析对局平均执行 109.375 阶段、18.750 回合、62.625 行动。
- `ablation`：正常终局 3 局，身份胜利 3 局，终局身份胜率 1.000；capped 5 局（停止原因：max_phases=5）不计作输赢；已分析对局平均执行 161.250 阶段、28.000 回合、62.375 行动。

- development-only experiment; not admitted by the formal rules coverage gate
- direct effects and paired deltas are observed associations within these scenarios, not proof of formal correctness or optimized strength
- 6 run(s) stopped at the configured budget; their final health/alive/victory endpoints are censored and excluded from the terminal identity-victory rate
- 4 skill-attributed persistent rule effect(s) remained active in final snapshots; closed settlement cannot match them again

## 运行与重放

- 重新运行实验：`uv run python experiments/run_cao_cao_experiment.py`
- 复现单个异常种子：`uv run python experiments/run_cao_cao_experiment.py --seeds <seed> --output-dir /tmp/cao-cao-check`
- `design` 扩展：`experiments/original_designs/cao_cao.py`
  重放示例：`uv run python -m sgs.simulation.development_cli replay experiments/results/cao_cao_comparison/traces/design/1.trace.json --extension experiments/original_designs/cao_cao.py`
- `ablation` 扩展：`experiments/controls/cao_cao_ablation.py`
  重放示例：`uv run python -m sgs.simulation.development_cli replay experiments/results/cao_cao_comparison/traces/ablation/1.trace.json --extension experiments/controls/cao_cao_ablation.py`
