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

## 复核方法

在生成存档的提交运行。汇总保留每份原始轨迹解压后的 SHA-256、局号、状态、版本和决定、移牌、承诺定位。仓库只保留文中选中的完整对局，磁盘文件在索引相对路径后追加 `.gz`。局号相同的两条轨迹必须按各自的摘要区分。分析命令不重新模拟对局。

```sh
d=experiments/results/defensive_assistance
uv run sgs-dev analyze "$d/development/traces/planned/1227634.trace.json.gz" --defensive-assistance
uv run sgs-dev decision "$d/development/traces/planned/1227634.trace.json.gz" 134
uv run pytest tests/test_assistance_evidence.py tests/test_defensive_assistance.py
out=$(mktemp -d)
uv run python -m experiments.run_defensive_assistance --stage development --output-dir "$out/dev"
```

实验命令保存全部未压缩轨迹和 `summary.json`。有排除的配对时写入汇总后返回 1，检查 `status_totals`、逐对 `included` 及两侧状态。不要只保留正常的一侧。
