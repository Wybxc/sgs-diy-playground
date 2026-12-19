# 策略对照预算敏感性探针

> 开发模式、未准入。该探针只检查终局样本是否被预算截断，不把 capped 当作输赢，也不据此得出强度结论。

基准代码为 `8372ef1`，使用 `experiments/run_strategy_comparison.py` 的同一批
8 个固定种子、8 个策略变体、内容版本、身份座次和行为配置，仅调整预算：

```sh
uv run python experiments/run_strategy_comparison.py \
  --seeds 1 2 3 4 5 6 7 8 --max-phases <PHASES> --max-actions <ACTIONS> \
  --output-dir /tmp/sgs-budget-probe-<PHASES>
```

| `max_phases` | `max_actions` | 正常开发终局 | capped | 停止原因 |
| ---: | ---: | ---: | ---: | --- |
| 96 | 300 | 40 / 64 | 24 / 64 | 全部 `max_phases` |
| 192 | 600 | 61 / 64 | 3 / 64 | 全部 `max_phases`：uniform seed 3、structured/cognitive_no_cognition seed 4 |
| 384 | 1000 | 64 / 64 | 0 / 64 | 全部 `identity_victory` |

`max_actions` 在三档预算下都不是实际停止原因。96 阶段约等于 16 回合，会过早截断仍有
2–5 名角色存活的开发对局；因此当前样例报告默认使用 `384/1000`。正式实验仍须等待
规则冻结与准入，报告中出现 capped 时仍排除于胜率分母并单列原因。
