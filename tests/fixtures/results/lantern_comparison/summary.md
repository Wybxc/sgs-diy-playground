# 开发实验摘要：lantern-covenant-development

> 开发模拟结果，未通过正式规则覆盖门禁；不是正式强度结论。发现与直接效果不等同于反事实边际收益。

## 实验配置

- 种子：1, 2, 3, 4, 5, 6, 7, 8
- 策略：`structured`
- 预算：`max_phases=384`，`max_actions=2000`
- 八席武将：灯契师, 灯契师, 灯契师, 灯契师, 灯契师, 灯契师, 灯契师, 灯契师

## 内容版本与运行状态

| 变体 | 内容版本 | capped | terminal | invalid-policy | rule-violation | simulation-error |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| full | `diy.original.lantern.full==1#643d0d61b6ee1128f4f64f465b67eab98d34d69501e32e2590aba1e0981141e7` | 8 | 0 | 0 | 0 | 0 |
| control | `diy.original.lantern.control==1#e0159b8d2ab7f56ab9a0e19a5329bf423bec090b30b1581acb62ebf2bd8fe242` | 5 | 3 | 0 | 0 | 0 |

## 能力观测与直接效果

### `diy.original.lantern_warden.lantern_covenant`（active）

| 变体 | 机会 | 提供决策 | committed | completed | failed | 拒绝决策 | 弃置牌 | 摸牌 | 治疗次数 | 回复体力 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 491 | 972 | 473 | 473 | 0 | 0 | 473 | 473 | 48 | 48 |
| control | 449 | 896 | 431 | 431 | 0 | 0 | 431 | 431 | 0 | 0 |

## 对照差异

基线：`full`；处理：`control`。成功配对种子：[1, 2, 3, 4, 5, 6, 7, 8]；其中端点截断种子：[1, 2, 3, 4, 5, 6, 7, 8]。

| 技能 | 指标 | 配对差值合计 | 正/零/负种子数 |
| --- | --- | ---: | --- |
| `diy.original.lantern_warden.lantern_covenant` | `opportunities` | -42 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `offer_decisions` | -76 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `committed` | -42 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `declined` | 0 | 0/8/0 |
| `diy.original.lantern_warden.lantern_covenant` | `completed` | -42 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `failed` | 0 | 0/8/0 |
| `diy.original.lantern_warden.lantern_covenant` | `decision_rejections` | 0 | 0/8/0 |
| `diy.original.lantern_warden.lantern_covenant` | `cards_moved_to_discard` | -42 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `cards_drawn` | -42 | 2/0/6 |
| `diy.original.lantern_warden.lantern_covenant` | `heal_events` | -48 | 0/0/8 |
| `diy.original.lantern_warden.lantern_covenant` | `health_recovered` | -48 | 0/0/8 |

端点指标（capped 时被预算截断）：

| 端点指标 | 平均配对差 | 配对数 |
| --- | ---: | ---: |
| `owner_final_alive_rate` | -0.078 | 8 |
| `owner_final_mean_health` | -0.312 | 8 |
| `owner_final_mean_hand_count` | 0.031 | 8 |
| `owner_final_mean_equipment_count` | -0.062 | 8 |

## 终局与限制

- `full`：正常终局 0 局，身份胜利 0 局，终局身份胜率 不可用；capped 8 局（停止原因：max_phases=8）不计作输赢；已分析对局平均执行 384.000 阶段、65.000 回合、197.000 行动。
- `control`：正常终局 3 局，身份胜利 3 局，终局身份胜率 1.000；capped 5 局（停止原因：max_phases=5）不计作输赢；已分析对局平均执行 349.250 阶段、59.250 回合、178.875 行动。

- development-only experiment; not admitted by the formal rules coverage gate
- direct effects and paired deltas are observed associations within these scenarios, not proof of formal correctness or optimized strength
- 13 run(s) stopped at the configured budget; their final health/alive/victory endpoints are censored and excluded from the terminal identity-victory rate

## 运行与重放

- 重新运行实验：`uv run python experiments/run_lantern_experiment.py`
- 复现单个异常种子：`uv run python experiments/run_lantern_experiment.py --seeds <seed> --output-dir /tmp/lantern-check`
- `full` 扩展：`experiments/original_designs/lantern_warden_full.py`
  重放示例：`uv run python -m sgs.simulation.development_cli replay experiments/results/lantern_comparison/traces/full/1.trace.json --extension experiments/original_designs/lantern_warden_full.py`
- `control` 扩展：`experiments/original_designs/lantern_warden_control.py`
  重放示例：`uv run python -m sgs.simulation.development_cli replay experiments/results/lantern_comparison/traces/control/1.trace.json --extension experiments/original_designs/lantern_warden_control.py`
