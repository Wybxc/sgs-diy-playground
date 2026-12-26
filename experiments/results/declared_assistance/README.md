# 攻击目标拒绝代付以后

[预先约定](../../plans/declared_assistance.md)依据[八人自然对局发现的反例](../trace_cases/declared_targets/README.md)，验证协助者是否会替指向自己的攻击付款，以及拒绝后其他人是否接手。方法只使用付款者的合法选择、请求目的、受益人及已声明目标，不按显示名解析界面。其他人的隐藏身份、手牌仅用于事后核对。两臂不改变合法性、规则及可选目标。

八席从主公开始依次为刘备、诸葛亮、关羽、原创郭嘉、原创曹操、华佗、原创董卓、大乔。非主公身份由游戏分配。规则使用生产路径，含未单独准入的扩展，因此保留开发实验标记。开始时固定阵容，局内自主行动。未强制代付、救援、预设手牌或挑选有协助的对局。

## 开发对照

[64 对逐局记录](development/summary.json)的两个版本均有完整胜负。关闭开关的基线与上次[重试修复](../trace_cases/declared_targets/README.md#同种子复查)的开发数据相比，115,019 条记录、初态、终态和结果均一致。开启开关后，15 对在指向协助者自己的菜单产生首次分歧，其余 49 对行为一致。协助者对自己付款从 20 次降至 0 次。18 次拒绝后，有 6 次出现下一人付款，整个样本的协助材料从 29 张降至 14 张。处理后可见的 32 次邀请与基线的 29 次不再是同一组机会。

**1227905** 的首次分歧发生在 #332。[基线](development/traces/baseline/1227905.trace.json.gz)中，2 号为指向自己的攻击支付 139，#335 主公承诺，#338 开始使用，#345 目标再出闪 157。[处理臂](development/traces/planned/1227905.trace.json.gz)中，2 号拒绝，3 号在 #333 接手，#336 承诺 80，#339 开始使用，#346 目标仍出闪 157。全知视角下 3 号是反贼，目标是忠臣。不能把这个事后身份标签视为策略知道的信息，也不能由此推断 3 号理解了敌我。

**1227935** 是开发段唯一获胜方改变的配对。[基线](development/traces/baseline/1227935.trace.json.gz)与[处理臂](development/traces/planned/1227935.trace.json.gz)在 #318 分歧。后续机会随牌序和选择变化。孤立个案不足以归因，其他 63 局获胜方相同也不表示过程等效。

## 复核

```sh
uv run python -m experiments.run_declared_assistance --stage development --output-dir /tmp/sgs-self-development
uv run pytest -q tests/test_declared_assistance.py
```

[对照程序](../../run_declared_assistance.py)对两臂统一加载同版本的原创策略包，并验证只有一个资源策略开关不同。按局配对，保留零机会的完整局。逐局摘要中由 `locator.seq` 到 `move_seq`、`commit.seq` 和 `opened.seq` 追踪选择、移牌、承诺和开用。拒绝后同一次发动中另有支付时看 `later_payment_seq`。比较指定目标和开用时目标，不声称最终一定结算、命中或造成伤害。首个分歧前的菜单及行为须完全一致。
