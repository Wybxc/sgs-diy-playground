# 谁替主公挡了自己的杀？

[完整全知开发轨迹 1227634](1227634.trace.json.gz) 在 2854 条记录后正常结束。这里聚焦策略错误。4 号司马懿的反贼身份对自己可见，1 号曹操是公开主公。受助人、协助者和威胁来源在此次询问时均可合法判断。

| 记录 | 发生的事 |
| --- | --- |
| #1653 | 决定 121，4 号给出 157，回应来自 7 号的杀。 |
| #1829–1830 | 4 号支付实体 101，使用 59 以主公为目标。 |
| #1834–1835 | 主公的护驾实例 2 进入调用 21。 |
| #1836 | 决定 133，4 号替主公打出自己手里的红桃 9 闪 117。选项明确标出受益人 1、攻击来源 4。 |
| #1839 | `card_committed` 记下主公 1、提供者 4、材料 117、协助技能及实例。 |

```sh
d=experiments/results/trace_cases/assisted_response
uv run sgs-dev decision "$d/1227634.trace.json.gz" 133
gzip -dc "$d/1227634.trace.json.gz" | shasum -a 256
```

解压后 SHA-256 为 `2e65387e4bdedda5d3758eb6d716a19ffc7c8bd460bf0fe3066506527049538d`。按现象选留此局，开发批次的阵容、版本和预算见[对照方案](../../../plans/defensive_assistance.md)。在首次提交此目录的版本按以下参数复跑，种子可重复传入。

```sh
out=$(mktemp -d)
uv run sgs-dev run --seed 1227634 --max-phases 384 --max-actions 1000 --policy structured \
  --extension generals --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
  --general standard.cao_cao --general diy.user_design.guo_jia --general 吕布 --general 司马懿 \
  --general 甄姬 --general diy.user_design.dong_zhuo --general 华佗 --general 大乔 \
  --trace-dir "$out" --summary "$out/summary.json"
```

开发种子 1227633–1227656 中，23 局正常结束，协助询问 49 次，反贼 25 次、忠臣 13 次、内奸 11 次。1227649 在预算内未结束，另有反贼 14 次。全部 63 次都选择支付，且全部有提供者承诺记录。累计 39 次由反贼支付，其中 20 次在回应自己的攻击。原策略发起护驾 105 次，未轮到协助者选择或没有候选不能解释为拒绝。反贼应当知道自己的胜利条件，这种无差别支付会混淆护驾的实际价值。个别支付也可能出于其他联动，需从轨迹单独复查。
