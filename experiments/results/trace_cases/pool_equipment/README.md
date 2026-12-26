# 从谁手上拿走了哪件装备

[观察池计划](../../../plans/equipment_pools.md)中，原创曹操在 evasion 环境对阵同场信念策略，开发种子 1228602。用 2404be7 的环境锁和批量接口。完整八局索引供绑定解释样本，此处只附第二局原始记录，不能单独当成完整批次分析。

```sh
base=experiments/results/trace_cases/pool_equipment
uv run sgs-replay "$base/1228602.trace.json.gz" --index "$base/environment.json.gz" \
  --seq 1467 -o /tmp/sgs-take-equipment.html
```

2 号是忠臣。#1465 确认发动，#1467 选择第一项。两个合法候选为主公黄月英的诸葛连弩和反贼赵云的白银狮子。这里记录的身份来自全知分析，策略对另一人的真实身份没有同等信息。#1469 看到 55 从主公装备区进入 2 号手牌。#1471 选择将它转化，#1474–1476 实际支付，目标是 3 号，同为忠臣。

索引中 `diy.user_design.cao_cao.mou_ci/take_equipment` 的 6 次询问都归入 `no_cognitive_contribution`，包含是否发动与选装备两个步骤。前者不能代替后者的解释。局内拿走主公装备的代价、对其他角色的判断和后续收益需要分别检查。本例不能证明人物过强或过弱。

原始 JSON SHA-256 为 `6e527ab9ebd689f345a2abd8e692b17475b088c919d5b7b1b20d18e315d9d8b4`。
