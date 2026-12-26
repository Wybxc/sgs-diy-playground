# 剩一点体力仍反复支付的原因

[完整开发轨迹 1228001](1228001.trace.json.gz)，1,146 条记录，规则重放一致。全知分析视角。4 号黄盖第一次降到一点体力后，仍可以合法主动失去体力。决定 72 的动作只有发动者、技能、实例和入口，资源模型虽然能判断独立失去体力动作，却看不到这笔代价。策略通过固定的主动技基础分选中它。

| 记录 | 规则事实 |
| --- | --- |
| #955 | 体力降至 1。 |
| #960–986 | 决定 72 选 `d72:r:3`，调用 13 失去体力至 0，2 号救援，随后摸两张。 |
| #988–1014 | 决定 74 再付 1，调用 14 由同一座位救援，随后再摸两张。 |
| #1032–1045 | 决定 78 第三次冒险，调用 15 进入濒死并死亡，没有后续摸牌。 |

只展示挑出的诊断案例。2 号和 4 号在此局恰好都是反贼，此事由分析端读取，不可作为策略输入。解压后 SHA-256 为 `1c8a935cecaf8f08c9a7655948b4186be0ae98bd923c91055898a1293d815d0d`。生成时用相同实现重新模拟，记录与 provenance 均一致。

```sh
d=experiments/results/trace_cases/voluntary_loss
uv run sgs-dev decision "$d/1228001.trace.json.gz" 72
uv run sgs-dev run --seed 1228001 --policy structured --max-phases 384 --max-actions 1000 \
  --extension generals --extension experiments/original_designs/cao_cao.py --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
  --general diy.user_design.cao_cao --general diy.user_design.dong_zhuo --general diy.user_design.guo_jia --general 黄盖 \
  --general 关羽 --general 大乔 --general 司马懿 --general 华佗 \
  --trace-dir /tmp/voluntary-loss --summary /tmp/voluntary-loss/summary.json
```

## 开发样本

固定上述八席、belief 通用策略和三个原创策略包。连续取 1228001–1228032，32 局全部正常结束。用 `33f3d35` 对照新扣减时序，初态、63,551 条记录、终态和结果一致。这些局没有声明新增时点的技能，时序本身另由[生产组合测试](../../../../tests/test_s0_health_deduction_evidence.py)检验。

从 `standard.kurou` 提交调用的 `invocation_id` 关联技能直接造成的 `health.changed`，按扣减前的体力分类。在调用内核对进入濒死、实际回复者、死亡和摸牌。30 局至少发动过一次，共 141 次提交和 113 次后续摸牌。以下按身份分开，每一行为多次同局相关机会，不能当作独立试验。

| 4 号身份 | 对局数 | 提交数 | 仅余 1 点仍提交 | 同次死亡 | 自救 | 其他角色救援 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 忠臣 | 10 | 43 | 16 | 9 | 2 | 5 |
| 反贼 | 19 | 88 | 31 | 18 | 3 | 10 |
| 内奸 | 3 | 10 | 2 | 1 | 0 | 1 |

这批数据只用于发现策略问题。用同一声明生成可见动作和实际支付，再[分离迁移及估值实验](../../../plans/voluntary_loss.md)。不改作者技能，不禁止濒死风险，也不据此评价技能强弱。

## 只迁移声明

参考包 v24 先保持旧评分不动。按上述开发段重跑 32 局，296 份 `use_active` 菜单增加 `steps`。每项均为 `standard.kurou` 的先失去 1 点体力、再摸 2 张。移除该字段后 63,551 条记录逐条一致，含 4,188 次决定，初末状态和终局均未变。1228001 重新生成的 1,146 条记录另经确定性重放。策略增益检验从此处起步，留出段另计。
