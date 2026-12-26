# 三国杀 DIY Playground

面向 DIY 武将与卡牌设计的 **Agent-first 规则实验平台**。通过可编程的规则、策略和可复现的对局，研究原创设计的强度、可玩性与潜在机制缺陷。

项目不要求每次游戏决策都调用大模型。Agent 可以编写技能与策略、运行批量模拟，并围绕真实对局轨迹提出和验证设计假设。

> **[八人 MVP 核验与复现](docs/mvp-evidence.md)**　[历史八人身份规则包](docs/coverage-gate.md#正式版本)在 S0.1 版通过 131 项规则门禁。已有开发对局、重放和对照实验保留原证据级别。规则通过不保证特定策略足够强，也不使 DIY 扩展自动准入。见 [当前进度](rulesets/standard-military/ROADMAP.md)。

## 项目能力

- **[观弈 · 离线回放](docs/replay.md)** 可以从原始语义轨迹还原八席牌桌。沿诊断报告回查技能实例、所选候选、实际支付和嵌套结算。
- **[武将包与对局环境](docs/experiment-environments.md)** 使用 `sgs-env` 锁定多个武将池、身份与座次、抽样权重和策略，分别检验自然选将与受控分配。[试读两局归档](experiments/results/trace_cases/shared_name/README.md#从同一批统计跳入回放)。
- **规则 SDK**：使用 Python 定义技能、牌面转化、规则修正和动态效果；统一领域 Effect 解释器负责结算。
- **策略 SDK**：在合法观察与行动空间中实现通用或武将专属策略；支持可组合、可消融的技能及武将认知。
- **对局模拟**：固定种子、版本和预算，批量运行并保存可确定性重放的语义轨迹。
- **实验与诊断**：以同一批轨迹分析胜负、技能发动、资源流、存活和结算复杂度，支持追加指标及配对/消融实验。
- **规则验证**：以历史规则基线、独立规范和生产路径测试建立覆盖证据，由正式准入门禁控制实验结论的适用范围。

## 快速开始

需要 Python 3.12+ 和 [uv](https://docs.astral.sh/uv/)。

```sh
git clone https://github.com/Wybxc/sgs-diy-playground.git
cd sgs-diy-playground
uv sync
```

先看一局已保存的原创混合开发实战。生成后直接用浏览器打开 HTML。全知分析包含隐藏信息。[操作与定位示例](docs/replay.md)从郭嘉使用两张手牌追踪到曹操使用获授技能。

```sh
uv run sgs-replay --demo -o /tmp/guanyi.html
```

在已审版本下运行完整参考池，重演后用同一份数据检查八席的首次出牌机会。使用新的输出目录。

```sh
uv run sgs-study run --seed 1228201 --output-dir /tmp/sgs-study
uv run sgs-study replay /tmp/sgs-study/1228201.trace.json
uv run sgs-study analyze /tmp/sgs-study --output-dir /tmp/sgs-report --metric experiments/metrics/first_play.py
```

[参考池说明](docs/experiments.md#受检参考池)包括适用版本、选将方式、证据范围与失败处理。自定义内容和策略请走开发入口。

从参考池私下选将，运行八人开发对局并保存轨迹。省略 `--draft --extension generals` 可保留无武将的调试模式。

```sh
uv run python -m sgs.simulation.development_cli run \
  --seed 7 --seed 8 --extension generals --draft --policy belief \
  --max-phases 384 --max-actions 1000 \
  --trace-dir traces --summary traces/summary.json
```

从已有轨迹生成分析报告，无需重新模拟：

```sh
uv run python -m sgs.simulation.development_cli analyze traces \
  --json-out traces/analysis.json --markdown-out traces/analysis.md
```

确定性重放一局：

```sh
uv run python -m sgs.simulation.development_cli replay \
  traces/standard-military-development-7.trace.json --extension generals
```

[第一批选将记录](experiments/results/reference_draft/README.md)说明如何发现菜单顺序对样本的影响。更多用法（加载扩展、策略、指标、配对实验与决策检查）见 [实验使用指南](docs/experiments.md)。

[防御协助的配对实验](experiments/results/defensive_assistance/README.md)从一局反常支付出发，提供预先约定、64 对留出结果、原始轨迹和逐步定位。

## 原创武将示例

原创武将扩展可以同时发布规则定义、推荐策略，以及供其他策略理解该武将的公共认知。规则与策略分别加载、独立版本化。

以下为用户原创设计的开发示例，技能实现范围以各文件与[设计快照](docs/references/user-diy-designs.md)为准：

| 武将 | 机制示例 | 程序 |
| --- | --- | --- |
| 曹操 | 装备获取、视为用牌、临时技能授予、一次性受伤回复 | [规则](experiments/original_designs/cao_cao.py) · [策略](experiments/original_designs/cao_cao_strategy.py) |
| 董卓 | 觉醒、技能替换、响应限制 | [规则](experiments/original_designs/dong_zhuo.py) · [策略](experiments/original_designs/dong_zhuo_strategy.py) |
| 郭嘉 | 牌名限次、双牌转化、技能授予、额外回合 | [规则](experiments/original_designs/guo_jia.py) · [策略](experiments/original_designs/guo_jia_strategy.py) |

编写扩展请阅读 [规则与策略作者指南](docs/authoring.md)。扩展以受信 Python 代码在进程内运行，不是不可信代码的安全沙箱。

## 架构

```text
规则扩展 → 作者 SDK → 统一领域 Effect 解释器
                              ↕
策略扩展 → Strategy SDK → 合法观察与选择
                              │
                        语义对局轨迹
                              │
                     重放 / 指标 / 对照实验
```

规则定义合法性与结算，策略决定如何行动，实验从轨迹中提取证据。三者独立扩展；策略不能修改规则结算，实验不能改变已经发生的对局。

详见 [统一领域效果解释器](docs/adr/0007-unified-effect-interpreter-cutover.md)。

## 开发与规则验证

```sh
uv run python -m experiments.verify_rule_evidence --check
uv run ty check
uv run ruff check .
uv run ruff format --check .
uv run sgs-rules-audit --check
uv run sgs-gate
```

上述验证命令运行完整 pytest 套件并核对审查用例的实际执行。日常开发可用 `uv run pytest`。代码变更如何更新验证记录见[规则测试证据](docs/coverage-gate.md#运行证据)。

已审发布版的 `sgs-gate` 应返回 `admitted` 和 131/131。源码、审查依据或测试回执失配时会阻止正式使用。开发对局仍可运行。

## 文档

- [文档导航](docs/index.md)
- [项目目标与 MVP 验收](docs/goals.md)
- [当前进度与剩余工作](rulesets/standard-military/ROADMAP.md)
- [实验使用指南](docs/experiments.md)
- [从连续响应的配对结果回到原始八人局](experiments/results/consecutive_responses/README.md)
- [规则与策略作者指南](docs/authoring.md)
- [规则符合性与正式准入](docs/coverage-gate.md)
- [规则义务审阅台账](rulesets/standard-military/s0/obligation-audit.md)
