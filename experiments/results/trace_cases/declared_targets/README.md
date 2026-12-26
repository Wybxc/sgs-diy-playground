# 指定目标之后，谁替主公出杀？

两份文件均为完整八人全知开发轨迹，Trace v18，参考包 v23。版本、规则及策略指纹见各自的 `scenario.provenance`。生成时用相同的实现重跑两局，记录和 provenance 均核验一致。可离线只读检查，文件散列按解压后的字节计算。

| 种子 | 状态与长度 | SHA-256 |
| --- | --- | --- |
| [1227905](1227905.trace.json.gz) | 身份胜负，1,677 | `313eb0427e3265cb2dc00a6ba43ad5b378b46a3ece6406a457b251cd4ce85834` |
| [1227918](1227918.trace.json.gz) | 动作上限，6,223 | `84b4fcfb5347a11cde468e0b3cf75041fff0230fdb6181b1acf1138df2ecb12a` |

在 1227905 中，主公刘备 #329 指定 2 号诸葛亮。#332 的决定 24 可见受益人 1、使用目标 2。忠臣诸葛亮选择交出自己的雷杀 139，#335 由主公承诺，#338 开始使用。#342–345 诸葛亮又打出闪 157。这次支付能从合法信息中发现自伤风险。不能据此断言任何情形下都不应为队友代付。

1227918 从 #1389 到 #6223 连续出现 967 组相同结构的记录。主公选择发动，再选第一目标，技能提交、开始、结束，期间没有一次移牌或任何其他状态变化。#6219 仍有结束出牌的选项，最后一次选择重复。按 [sn=115 的出牌阶段空闲时点](https://forum.gamer.com.tw/G2.php?bsn=18630&sn=115)，该次使用未获提供后，下一个空闲时点仍可发动。与 [sn=112 单次响应](https://forum.gamer.com.tw/G2.php?bsn=18630&sn=112) 内不能重复发动分开。修复应在策略侧，不能靠删去合法选项、偷看协助者手牌或把截断判成胜负。

## 取样与复查

开发种子连续取 1227901–1227964，以下命令改为所需的多个 `--seed` 即可。按指定座序固定武将，身份由生产流程分配。共 56 局正常胜负，8 局达到动作预算。8 局尾部均有 919–971 次上述五条连续记录。仅在 56 局中统计，29 次承诺记录已指定的目标，其中 25 次有提供者，16 次提供者恰是目标，4 次是 2 号本人。此处以 `card_committed.payload.declared_target` 连接 `provided_by`，与结算时转移后的目标分开。两个展示片段均为发现问题后挑选，整批只用于开发。

```sh
d=experiments/results/trace_cases/declared_targets
uv run sgs-dev decision "$d/1227905.trace.json.gz" 24
gzip -dc "$d/1227918.trace.json.gz" | shasum -a 256
uv run sgs-dev run --seed 1227905 --seed 1227918 --policy structured \
  --max-phases 384 --max-actions 1000 \
  --extension generals --extension experiments/original_designs/cao_cao.py --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
  --general 刘备 --general 诸葛亮 --general 关羽 --general diy.user_design.guo_jia \
  --general diy.user_design.cao_cao --general 华佗 --general diy.user_design.dong_zhuo --general 大乔 \
  --trace-dir /tmp/declared-dev --summary /tmp/declared-dev/summary.json
```

## 同种子复查

固定 `e253d9b` 的规则、内容、预算与上述 64 个开发种子，只升级策略的无进展重试处理。原本 56 局正常结束的 92,582 条记录、初末状态和终局全部一致。另 8 局也正常结束。各局首次分歧之前逐条相同，首次分歧时仍有相同的完整菜单。按当前句柄回查首次尝试，两次的结构化动作相同。共 10 次跳过已尝试的主动技能，均选择了结束出牌。原本截断的八局不能用作胜率对照。

[1227918 复查轨迹](1227918.after.trace.json.gz) 的 #1389 决定 105，#1390 选目标。#1394 决定 107 的 `d107:r:1` 仍在场，策略选择结束出牌，30 个回合后在 #3302 结束。SHA-256 为 `d32b09852aa423a8b8fc5a467875f431f1be0a3822cb64da065622321c89ee06`，重放一致。此反例已转为独立的[一回合规则与策略集成测试](../../../../tests/test_play_retries.py)。
