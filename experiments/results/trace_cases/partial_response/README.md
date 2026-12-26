# 连续闪避时的一次支付

[完整八人局](match.trace.json.gz) · [原始策略摘要](summary.json.gz) · [逐帧核对](../../../../tests/test_historical_trace.py)

固定八席、随机派发身份和洗牌的自然开发局，取自 [39eea82](https://github.com/Wybxc/sgs-diy-playground/tree/39eea82cdf4effcdbbf0f257c03b33c2ae9e8870)。种子 1227032，schema 12，2,836 条记录，211 次决策。含全知内容。木牛流马尚缺装备操作，不能用作正式强度证据。

## 一张闪是否值得

| seq | 可复核的观察 |
| --- | --- |
| 1988–1993 | 七号座指定雷杀的目标为一号座原创曹操。无双的生效记录绑定目标效果 69。 |
| 1996 | 决策 149 只有一项支付候选，实体 75。曹操手牌是 40、75，无装备。策略看到的是一次可选响应，没有所需次数。策略摘要显示无认知贡献，选中得分 40，只有一个参与计分的候选。弃权没有参与这次材料比较。 |
| 1999、2007、2013 | 实付闪 75，曹操体力仍从 4 降到 3。关联修正撤销。 |
| 终局 | 保留原始终局与决策，不能据此倒推该局换一种支付策略的结果。 |

设计问题是只出一张能否带来值得的联动，或只是策略看不见还要另一张。复查应固定内容、身份、牌堆和策略包，保持部分支付合法，只改变策略如何使用连续响应进度。分析还须区分可替代的技能转化、装备判定、协助、失去手牌触发与实际可支付组合。

## 复核

按原始记录读档可在当前版本执行 `uv run pytest tests/test_historical_trace.py`。完整重执行要在上方指定的历史版本中进行。以下命令使用相对路径，策略摘要内的路径是生成时的本地位置。压缩包只对原始字节做 gzip 压缩。

```sh
uv run python -m sgs.simulation.development_cli run --seed 1227032 \
  --policy structured --max-phases 384 --max-actions 1000 \
  --extension generals \
  --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py \
  --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py \
  --strategy-policy belief \
  --general diy.user_design.cao_cao \
  --general diy.user_design.dong_zhuo \
  --general diy.user_design.guo_jia \
  --general 刘备 \
  --general 马超 \
  --general 大乔 \
  --general 吕布 \
  --general 华佗 \
  --trace-dir experiments/results/trace_cases/partial_response \
  --summary /tmp/sgs-case-summary.json
uv run python -m sgs.simulation.development_cli replay \
  experiments/results/trace_cases/partial_response/standard-military-development-1227032.trace.json \
  --extension generals \
  --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py \
  --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py \
  --strategy-policy belief
```

同一提交、同一目录下两次独立生成的轨迹和摘要按字节比较一致。改变输出路径会改变摘要内的定位信息。解压后的轨迹 SHA-256 为 `28dcac9414966d3d53740cf80bbf442492ca5ea40ab092520da04d397896fcff`。策略摘要 SHA-256 为 `7e2ae18b94a8a9b44fb4815888680bb06b4c8b55ab06f1567fc3a5f8608b386d`。摘要中的策略估值属于有限采样，缺失处不补写。
