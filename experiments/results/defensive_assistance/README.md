# 防御协助的身份条件对照

[预先约定](../../plans/defensive_assistance.md) · [最初反例](../trace_cases/assisted_response/README.md) · [策略依据与已知限制](../../../docs/authoring.md#给其他角色出牌)

目标是判断策略是否理解“替谁出牌”。两侧使用同一规则与资源模型 v4。只切换 `plan_defensive_assistance`，全部座位同步切换。每个种子是一个独立配对单位。一次调用可能先后询问多人，每位仅在真的收到询问后才进入分母。选择了材料仍要核对同一调用的实际移牌和承诺，才能算支付。胜负和资源流取自保存的全知轨迹，策略只收到合法观察。

## 开发样本

[24 对逐局索引](development/summary.json)沿用发现问题时的阵容和种子。47 局自然结束。1227649 的关闭侧达到预算，整对不进入以下计数。另 23 对中 18 对发生选择分歧，6 对胜方不同。分歧后的手牌、后续询问及局长可以改变。

| 提供者 | 关闭时实际支付 / 被询问 | 启用时实际支付 / 被询问 |
| --- | ---: | ---: |
| 反贼 | 25 / 25 | 0 / 36 |
| 忠臣 | 13 / 13 | 15 / 15 |
| 内奸 | 11 / 11 | 2 / 15 |

- [1227634 关闭](development/traces/baseline/1227634.trace.json.gz)和[启用](development/traces/planned/1227634.trace.json.gz)的首次分歧都在 #1653。启用后 4 号司马懿拒绝，5 号甄姬在 #1657 实际承诺 45。到 #1837，4 号又拒绝替自己攻击的主公防御，5 号在 #1841 提供 83。两次都改变了付款人。只查主公是否获得闪会漏掉这个差别。
- [1227651 启用](development/traces/planned/1227651.trace.json.gz)暴露了主动出牌与防御选择间的矛盾。场上还有 7 人，主公仅 1 点体力，5 号内奸在 #2151 对主公使用雷杀，却又在 #2159 同意协助防御，于 #2162 交出 92。应复核内奸主动目标估值和终局风险。这是后续发现，不能据此回调本批策略。[同种子关闭](development/traces/baseline/1227651.trace.json.gz)供核对分歧前的共同状态。
- 原开发样本参与了问题发现。上述计数只用于回归。未解决的发动者菜单默认行为、未校准的支付意愿、固定主公和阵容均限制外推。

## 留出评估

在提交 `196bb64` 以原配置运行[全部 64 对](evaluation/summary.json)。128 局中 117 局自然结束，关闭侧 8 局、启用侧 3 局达到预算，其中 2 对两侧均截断。[1227808 关闭](evaluation/traces/baseline/1227808.trace.json.gz)和[启用](evaluation/traces/planned/1227808.trace.json.gz)展示单侧截断。9 对整体排除，以下估计只描述余下 55 对，截断随策略改变可能造成选择偏差。

| 提供者 | 关闭时实际支付 / 被询问 | 启用时实际支付 / 被询问 |
| --- | ---: | ---: |
| 反贼 | 88 / 88 | 0 / 129 |
| 忠臣 | 29 / 29 | 47 / 47 |
| 内奸 | 41 / 41 | 14 / 50 |

- 反贼向主公实际支付的每局差值均值为 **−1.60**，95% 配对自助区间 [−2.02, −1.20]。39 对下降，16 对持平。仅看来源也是付款人的反贼，由 33 次降至 0 次，均差 −0.60，区间 [−0.85, −0.36]。忠臣仍接受到达自己的全部询问，其支付意愿是否过高有待检验。
- 46 对发生选择分歧，12 对胜方不同。启用后有 17 次拒绝后同一调用由别人支付。例如 [1227818 关闭](evaluation/traces/baseline/1227818.trace.json.gz)中，2 号原创郭嘉在 #359 为自己打出的杀选择支付，在 #362 交出 66。[启用](evaluation/traces/planned/1227818.trace.json.gz)后 #359 拒绝，4 号忠臣在 #360 选择，在 #363 交出 58。分支会改变谁还有牌、后面能询问谁。比较询问总量不能单独说明意愿。
- “攻击来源也是付款人”无法证明主动选错目标。启用后忠臣和内奸各有 7 次。[1227863 启用](evaluation/traces/planned/1227863.trace.json.gz)中，5 号忠臣在 #3742 对 8 号使用雷杀，#3752 流离才将目标从 8 号转给主公，#3763 由 5 号承诺闪。[同局关闭](evaluation/traces/baseline/1227863.trace.json.gz)可查共同前缀。而 [1227836 启用](evaluation/traces/planned/1227836.trace.json.gz)中，5 号内奸在 #1423、#1787 开始使用时的唯一目标已是主公，后于 #1432、#1796 代付。[关闭](evaluation/traces/baseline/1227836.trace.json.gz)首次分歧在 #960，不能把之后的两局当作相同局面。

全部 128 份原始轨迹均离线核对摘要、种子、provenance、首个分歧、各次支付与配对统计。留出种子现已观察，后续策略须另取独立区间。此处只检验固定主公、固定阵容下的协助选择，尚不能评价主动攻击动机或武将强度。

## 复核方法

在生成存档的提交运行。汇总保留每份原始轨迹解压后的 SHA-256、局号、状态、版本和决定、移牌、承诺定位。仓库只保留文中选中的完整对局，磁盘文件在索引相对路径后追加 `.gz`。局号相同的两条轨迹必须按各自的摘要区分。分析命令不重新模拟对局。

```sh
d=experiments/results/defensive_assistance
uv run sgs-dev analyze "$d/development/traces/planned/1227634.trace.json.gz" --defensive-assistance
uv run sgs-dev decision "$d/development/traces/planned/1227634.trace.json.gz" 134
uv run pytest tests/test_assistance_evidence.py tests/test_defensive_assistance.py
out=$(mktemp -d)
uv run python -m experiments.run_defensive_assistance --stage development --output-dir "$out/dev"
uv run python -m experiments.run_defensive_assistance --stage evaluation --output-dir "$out/eval"
```

实验命令保存全部未压缩轨迹和 `summary.json`。有排除的配对时写入汇总后返回 1，检查 `status_totals`、逐对 `included` 及两侧状态。不要只保留正常的一侧。
