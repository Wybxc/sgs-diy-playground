# 三国杀 DIY Playground

面向三国杀 DIY 武将和卡牌的规则、策略与轨迹实验平台。完整目标、MVP 边界和验收口径见 [docs/goals.md](docs/goals.md)。当前仓库实现的是**核心运行时纵切片**和规则扩展内容层，不是完整 MVP，也不能用于正式强度结论。

## 现在能做什么

- 无事件循环的 one-shot Effect 驱动：`src/sgs/effects`。规则与策略使用不同的处理器，未知效果显式报错。
- 规则侧 `Choice`／公开 `ChoiceView` 分离：选项句柄按决策签发，不含内部值或谓词；策略返回纯数据 `Selection`，规则再次校验。
- 私有状态、原子批量移牌、嵌套事件与父事件链、调度器、修正器确定性组合、技能授予实例。
- 观察投影、集中记录、JSON 轨迹、从开局逐条校验的确定性重放；随机数使用跨解释器一致的整数流，不依赖 `random` 实现或哈希顺序。
- 一份自然对局轨迹可以离线统计结果、判定、主动技、决策漏斗和移牌记录；同一进程不重新模拟即可反复分析。
- 动态扩展装载：`ExtensionLoader` 用 `importlib` 加载可信 Python 扩展，生成内容摘要和不可变 `ContentBundle`；`RuleBook` 只能从快照构建。

## 夹具内容

夹具是**非官方的双人运行时测试环境**，只用于验证引擎机制：

- 牌面来自标准版真实牌：杀、闪、桃、无中生有的 57 张实际花色点数副本；实现了出牌阶段使用杀、闪响应、桃回复与濒死救援、无中生有摸牌、基础弃牌和死亡。
- 武将和技能是标准版真实内容：关羽「武圣」、张飞「咆哮」、孙权「制衡」、夏侯惇「刚烈」。版本文本记录在 `src/sgs/rules/fixture/skills.py`。
- 没有装备、判定区延时锦囊、无懈可击、身份局、军争篇牌堆或其余武将。夹具不是标准模式／1v1 规则包，不输出正式强度报告。

## 架构

| 层 | 位置 | 约束 |
| --- | --- | --- |
| 效果与公共契约 | `sgs.effects`、`sgs.contracts` | 不依赖游戏内部状态 |
| 规则无关内核 | `sgs.engine` | 只依赖 `effects`、`contracts`，不导入规则、策略或轨迹 |
| 规则 SDK 与内容快照 | `sgs.rules.sdk` | 技能定义、武将定义、扩展包、依赖校验与不可变 `RuleBook` |
| 可信扩展装载 | `sgs.extensions` | 按源码 SHA-256 隔离模块名；不提供安全沙箱 |
| 策略 | `sgs.strategy` | 只能用 `contracts` 与自身 SDK，禁止导入 `engine`、`rules` |
| 轨迹与重放 | `sgs.trace` | 只依赖公共记录类型，不读取引擎状态 |
| 组装 | `sgs.simulation` | 唯一同时知道规则、策略、记录和内核的组装层 |

层方向由 `tests/test_imports.py` 检查。

### 一个扩展包

包目录的 `__init__.py` 导出 `SGS_EXTENSION: ExtensionPackage`。扩展声明技能、武将和已实现的牌名，并可精确依赖其他包的内容摘要。装载器计算该目录全部 `.py` 的 SHA-256，在唯一模块名下导入，再由 `ContentRegistry.resolve()` 检查缺失依赖、摘要不符、重复技能 ID、重复武将及引用未实现技能。完整示例见 `tests/extension_examples/two_generals`。

目前扩展回调仍直接使用公开的引擎运行时操作，规则 SDK 的受控上下文与完整覆盖门禁尚未完成；不能把进程内加载当作不可信代码隔离。完整开发边界见 [docs/architecture.md](docs/architecture.md)；持续目标、当前基线和逐项状态见 [docs/adr/0001-complete-mvp-goal.md](docs/adr/0001-complete-mvp-goal.md) 与 [MVP 推进表](rulesets/standard-military/ROADMAP.md)。

## 运行

需要 uv 和 Python 3.12+ 或 PyPy3.12。

```sh
uv sync
uv run pytest
uv run ty check
uv run ruff check
uv run ruff format --check

# 跑一局真实武将技能的夹具对局并保存轨迹，然后只凭日志重放
uv run sgs-demo --seed 7 --first 孙权 --second 夏侯惇 --trace-out demo.trace.json
uv run sgs-demo --replay demo.trace.json
```

篡改日志中的决策、随机结果或最终快照，重放会报告不一致；规则与内容摘要不匹配时拒绝重放。
