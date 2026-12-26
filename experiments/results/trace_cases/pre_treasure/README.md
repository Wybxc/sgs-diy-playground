# 铁骑、濒死救援与谋刺用牌

[完整八人局](match.trace.json.gz) · [原始策略摘要](summary.json.gz) · [独立读档断言](../../../../tests/test_historical_trace.py)

这是一局固定八席、随机发身份与洗牌的自然开发局。规则与扩展取自 [7615608](https://github.com/Wybxc/sgs-diy-playground/tree/76156085d15a5892f2860442831796f8a70de70f)，种子 1227004，schema 12。14 回合内主公死亡，反贼胜，2,182 条记录，157 次决策。仅供离线分析，包含全知数据。这个种子已用于调试，不能再算独立评估样本。

## 哪些判断经得起逐帧核对

| 问题 | 原始 seq | 观察 |
| --- | --- | --- |
| 防止使用闪是否阻碍濒死救援？ | 1018–1061 | 用牌 25 的效果 34 触发铁骑，1027 红判，1031 挂入限制。1037 郭嘉体力从 1 到 0，角色仍在场。华佗用牌 26 救援，1050 体力恢复到 1。1061 对应限制撤销。 |
| 拿到装备后的下一张杀是否消耗该装备？ | 1559–1601 | 曹操谋刺在 1565 从董卓处取得实体 #27。1572 的逻辑杀使用 #161，1601 的下一张逻辑杀才使用 #27。靠相邻事件或技能名归因会错配。 |
| 这局能否说明谋刺的收益？ | 942、1567、1572、1601 | #161 为木牛流马，#27 为爪黄飞电，牌名依照该提交锁定的牌堆。此版本能将宝物作为装备材料，尚不能正常装备和操作木牛流马。策略的合法替代项缺失。88 次决策没有认知贡献，不能据此断定转化最优，或认定武将过强。 |

## 复核

按原始记录读档可在当前版本执行 `uv run pytest tests/test_historical_trace.py`。完整重执行要在上方指定的历史版本中进行。以下命令使用相对路径，策略摘要内的路径是生成时的本地位置。压缩包只对原始字节做 gzip 压缩。

```sh
uv run python -m sgs.simulation.development_cli run --seed 1227004 \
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
  --general 黄月英 \
  --general 华佗 \
  --trace-dir experiments/results/trace_cases/pre_treasure \
  --summary /tmp/sgs-case-summary.json
uv run python -m sgs.simulation.development_cli replay \
  experiments/results/trace_cases/pre_treasure/standard-military-development-1227004.trace.json \
  --extension generals \
  --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py \
  --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py \
  --strategy-policy belief
```

同一提交的两次独立输出按字节比较一致。解压后的轨迹 SHA-256 为 `729b132951267d655319388890f09a1bade78903dcda8fb5ab7b827fe29540f8`。策略摘要 SHA-256 为 `55b829557ea03355c136ee10811d4a39f702b03de76273ec35b4aa0e81c1227e`。摘要中的策略估值属于有限采样，缺失处不补写。
