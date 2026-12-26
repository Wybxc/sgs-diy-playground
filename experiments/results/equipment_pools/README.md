# 装备转化的环境敏感性

[预声明](../../plans/equipment_pools.md)固定两个观察席子池、六名等权背景、焦点替换和三阶段种子。采用[自定义开发环境](../../../docs/experiment-environments.md)，身份与座次受控，发牌和局内行动自然进行。此组数据不能代替自由选将或正式强度报告。

## 开发核对

在仓库根目录执行以下命令。每个阶段使用一个空目录。`--workers` 只控制并发子进程数。对局出现触顶或失败时，运行命令会返回 1。保留所有已写出的状态，再运行只读核验。缺批次或不完整索引会阻止核验。

```sh
uv run python -m experiments.equipment_pools development --workers 2 --output-dir /tmp/sgs-pool-dev
uv run python -m experiments.equipment_training /tmp/sgs-pool-dev -o /tmp/sgs-dev-verified.json
uv run sgs-env analyze /tmp/sgs-pool-dev/original-evasion-belief \
  --output-dir /tmp/sgs-pool-watch --replay 1228602 --metric experiments/metrics/first_play.py
```

[设计和锁摘要](development.design.json.gz)与[逐局核对结果](development.json.gz)来自 1228601–1228608 共 8 个开发块。各臂逐个核对选择计划、身份、真实阵容、相同席位策略、观察席票号、初手与余牌顺序、开局随机记录和生产重演。再次从试跑改用上述入口时，64 局的未压缩原始摘要、8 份批次索引均逐项一致，不作重复样本。这里保存核对结果和可独立打开的[装备选择原局](../trace_cases/pool_equipment/README.md)。完整批次可用对应实现重新产生。

| 焦点 | 同场七席策略 | evasion 决胜 / 触顶 | equipment 决胜 / 触顶 |
| --- | --- | --- | --- |
| 原创 | belief | 7 / 1 | 6 / 2 |
| 参考 | belief | 6 / 2 | 5 / 3 |
| 原创 | cognitive | 8 / 0 | 8 / 0 |
| 参考 | cognitive | 7 / 1 | 8 / 0 |

共 199,920 条记录、14,179 次决定。9 局达到阶段预算，没有平局、异常或中途补样。对手与队友策略改变时，观察到的删失分布也改变。只比较两边都打完的对局可能选出不同局型。开发段不做策略挑选或效果推断。

## 从实战提出的策略问题

```sh
base=experiments/results/equipment_pools/development/equipment
uv run sgs-replay "$base/1228601.trace.json.gz" --index "$base/environment.json.gz" \
  --seq 1492 -o /tmp/sgs-armor.html
```

同一张谋刺材料在 #1492 可以指定 4、5、6、7、8 号。1 号选择有藤甲 123 的 5 号，在 #1497 使用方天画戟 78 转化的普通杀。#1504–1505 结算原因记录为防具无效，材料离开处理区。#1508 再次选择同一目标，#1513 消耗诸葛连弩 55，#1520–1521 仍被防具阻挡。一次用牌的禁止响应修正不等于绕过防具，也不能从两次选人断定存在更好的获胜路线。

| 同场七席为 belief | 开用位置 | 核查点 |
| --- | --- | --- |
| [equipment · 1228601](development/equipment/1228601.trace.json.gz) | #1497、#1513 | 目标 5 的藤甲在两次支付前均可见 |
| [evasion · 1228601](development/evasion/1228601.trace.json.gz) | #1707 | 目标 8 的仁王盾与梅花材料 122。前后两臂已走到不同局面，不能直接按序号配对 |
| [equipment · 1228608](development/equipment/1228608.trace.json.gz) | #1351、#1396 | 目标 7 的藤甲。该局触顶，仅保留前缀事实 |

[equipment 索引](development/equipment/environment.json.gz)与 [evasion 索引](development/evasion/environment.json.gz)各自保存对应的八局信息。此处只附上述三局轨迹。诊断优先问策略如何识别可见防具、有效花色、忽略防具和消耗当前装备的交互。已有策略、主效应定义及留出范围不随这次发现更改。策略校准应另立对照，不能用修改后的个别对局替换这些样本。

## 等预算的参数选择

```sh
uv run python -m experiments.equipment_pools training --workers 2 --output-dir /tmp/sgs-pool-train
uv run python -m experiments.equipment_training /tmp/sgs-pool-train -o /tmp/sgs-training.json
```

训练网格有 2 名候选 × 2 个观察池 × 3 档焦点权重 × 56 个块。每个武将与池只用三档均决胜的相同种子选取权重，并列优先保留 18，再看 0 和 36。`choices` 逐项列出索引、共同分母和胜场。`outcomes` 按种子顺序保留各配置的焦点胜负，缺项为 `null`。`evidence` 列出各环境的摘要及每局状态、阵容和记录定位。解释时先核对样本筛选，再看选出的配置。
